import asyncio
import json
import os
import stat
from bisect import bisect_right
from contextlib import aclosing
from dataclasses import dataclass
from pathlib import Path
from statistics import median_low

from gdo.audio.mixxx_socket import mixxx_visual_events


MAX_ANALYSIS_BYTES = 16 * 1024 * 1024
MAX_TIME_US = 360_000_000_000
NAMES = ('C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B')


class MelodyError(ValueError):
    pass


@dataclass(frozen=True)
class MelodyPhrase:
    deck: int
    start_us: int
    track: str
    steps: tuple
    estimated_grid: bool

    def midi_text(self):
        return _groups('-' if note is None else str(note) for note in self.steps)

    def acid_pattern(self):
        center = median_low(note for note in self.steps if note is not None)
        transpose = 12 * (3 - center // 12)  # put the median in MIDI 36–47
        steps = []
        for note in self.steps:
            if note is None:
                steps.append('0')
                continue
            pitch = note + transpose
            while pitch < 24:
                pitch += 12
            while pitch > 71:
                pitch -= 12
            steps.append(f'{NAMES[pitch % 12]}{pitch // 12 - 2}')
        return _groups(steps, ' - ')


def _groups(steps, delimiter=' | '):
    steps = list(steps)
    return delimiter.join(' '.join(steps[i:i + 4]) for i in range(0, 16, 4))


def select_deck(state, requested=None):
    decks = [deck for deck in state['decks'] if isinstance(deck, dict)
             and type(deck.get('deck')) is int and 1 <= deck['deck'] <= 4
             and deck.get('loaded') is True]
    if requested is not None:
        candidates = [deck for deck in decks if deck['deck'] == requested]
    else:
        candidates = [deck for deck in decks if deck.get('playing') is True] or decks
    if not candidates:
        raise MelodyError('err_audio_mixxx_melody_deck')
    if len(candidates) != 1:
        raise MelodyError('err_audio_mixxx_melody_choose_deck')
    return candidates[0]


def _load_analysis(track):
    if not isinstance(track, str) or not Path(track).is_absolute() or '\0' in track:
        raise MelodyError('err_audio_mixxx_melody_deck')
    try:
        fd = os.open(track + '.mixxx.json', os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'rb') as stream:
            st = os.fstat(stream.fileno())
            if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_ANALYSIS_BYTES:
                raise ValueError('invalid analysis file')
            raw = stream.read(MAX_ANALYSIS_BYTES + 1)
        if len(raw) > MAX_ANALYSIS_BYTES:
            raise ValueError('analysis too large')
        data = json.loads(raw)
    except FileNotFoundError as ex:
        raise MelodyError('err_audio_mixxx_melody_missing') from ex
    except (OSError, ValueError, RecursionError) as ex:
        raise MelodyError('err_audio_mixxx_melody_invalid') from ex
    if not isinstance(data, dict) or type(data.get('version')) is not int or data['version'] != 1:
        raise MelodyError('err_audio_mixxx_melody_invalid')
    return data


def _time_us(value):
    if type(value) not in (int, float) or not 0 <= value <= MAX_TIME_US / 1_000_000:
        raise MelodyError('err_audio_mixxx_melody_invalid')
    return round(value * 1_000_000)


def phrase_at_playhead(deck, data):
    position = deck.get('position_us')
    if type(position) is not int or not 0 <= position <= MAX_TIME_US:
        raise MelodyError('err_audio_mixxx_melody_deck')
    notes = []
    raw_notes = data.get('notes')
    if not isinstance(raw_notes, list):
        raise MelodyError('err_audio_mixxx_melody_invalid')
    for note in raw_notes:
        if not isinstance(note, dict):
            raise MelodyError('err_audio_mixxx_melody_invalid')
        start, end = _time_us(note.get('start_s')), _time_us(note.get('end_s'))
        pitch = note.get('midi_note')
        if end <= start or type(pitch) is not int or not 0 <= pitch <= 127:
            raise MelodyError('err_audio_mixxx_melody_invalid')
        if start <= position:
            notes.append((start, end, pitch))
    if not notes:
        raise MelodyError('err_audio_mixxx_melody_no_notes')
    # Use the bar containing the last observed onset, even during a breakdown.
    anchor = max(notes)[0]
    grid = data.get('bar_grid', {})
    if not isinstance(grid, dict):
        raise MelodyError('err_audio_mixxx_melody_invalid')
    beats = grid.get('beat_timestamps_us', [])
    if (not isinstance(beats, list)
            or any(type(beat) is not int or not 0 <= beat <= MAX_TIME_US for beat in beats)
            or any(a >= b for a, b in zip(beats, beats[1:]))):
        raise MelodyError('err_audio_mixxx_melody_invalid')
    index = bisect_right(beats, anchor) - 1
    bar = index - index % 4
    if grid.get('beats_per_bar', 4) == 4 and 0 <= bar and bar + 4 < len(beats):
        edges = [a + (b - a) * step / 4
                 for a, b in zip(beats[bar:bar + 4], beats[bar + 1:bar + 5])
                 for step in range(4)] + [beats[bar + 4]]
        estimated = str(grid.get('source', '')).startswith('estimated')
    else:
        bpm = deck.get('track_bpm')
        if type(bpm) not in (int, float) or not 1 <= bpm <= 1_000:
            raise MelodyError('err_audio_mixxx_melody_grid')
        duration = 240_000_000 / bpm
        origin = beats[0] if beats and anchor >= beats[0] else 0
        start = origin + ((anchor - origin) // duration) * duration
        edges = [start + duration * step / 16 for step in range(17)]
        estimated = True
    notes = [(a, b, p) for a, b, p in notes if b > edges[0] and a < edges[-1]]
    steps = []
    for start, end in zip(edges, edges[1:]):
        overlap, pitch = max(((min(end, b) - max(start, a), p) for a, b, p in notes),
                             default=(0, None))
        steps.append(pitch if overlap > 0 else None)
    title = deck.get('title')
    return MelodyPhrase(deck['deck'], round(edges[0]), title if isinstance(title, str) else '',
                        tuple(steps), estimated)


async def current_melody(path, requested=None):
    try:
        async with aclosing(mixxx_visual_events(path)) as updates:
            state = await anext(updates)
    except (StopAsyncIteration, ValueError, OSError) as ex:
        raise MelodyError('err_audio_mixxx_unavailable') from ex
    deck = select_deck(state, requested)
    return await asyncio.to_thread(lambda: phrase_at_playhead(deck, _load_analysis(deck.get('path'))))
