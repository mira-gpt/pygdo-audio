import os
import re
import stat
import tempfile
import uuid
from pathlib import Path

from gdo.audio.dj_access import audio_control_setting, check_control_directory, control_gid, permitted_control_file

_NOTE = re.compile(r'[XY]?([A-G])(#?)([0-9]?)([~!]{0,2})')
_SLOT = re.compile(r'[A-Z](?:[1-9]|1[0-6])')
_VOLUME = re.compile(r'(?:0(?:\.[0-9]{1,6})?|1(?:\.0{1,6})?)')
MAX_PATTERN_TEXT = 256
PATTERN_BANKS = 'ABCD'
PATTERN_BANK_SIZE = 8
MAX_CHAIN_SLOTS = 16


def valid_pattern(pattern: str) -> bool:
    if not 1 <= len(pattern) <= MAX_PATTERN_TEXT:
        return False
    pitches = {'C': 0, 'D': 2, 'E': 4, 'F': 5, 'G': 7, 'A': 9, 'B': 11}
    position = steps = 0
    octave = 3
    while position < len(pattern):
        symbol = pattern[position]
        if symbol in ' \t-':
            position += 1
            if symbol == '-':
                steps = (steps + 3) // 4 * 4
            continue
        if steps == 16:
            return False
        steps += 1
        if symbol == '0':
            position += 1
            continue
        match = _NOTE.match(pattern, position)
        if not match:
            return False
        note, sharp, explicit_octave, flags = match.groups()
        if explicit_octave:
            octave = int(explicit_octave)
        if len(set(flags)) != len(flags) or 24 + 12 * octave + pitches[note] + bool(sharp) > 127:
            return False
        position = match.end()
    return steps > 0


def _replace(path: Path, content: str) -> None:
    gid = control_gid()
    fd, temporary = tempfile.mkstemp(prefix='.pattern-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='ascii') as handle:
            handle.write(content)
            if gid is not None:
                if os.fstat(handle.fileno()).st_gid != gid:
                    raise PermissionError('DJ control directory did not pass on its group')
                handle.flush()
                os.fchmod(handle.fileno(), 0o660)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def _inbox() -> Path:
    directory = Path(audio_control_setting('JC303_PATTERN_DIR', 'audio_jc303_pattern_dir'))
    if not directory.is_absolute():
        raise PermissionError('JC303_PATTERN_DIR must be an absolute path')
    check_control_directory(directory, control_gid())
    return directory


def _request(path: Path, payload: str) -> None:
    _replace(path, f'{uuid.uuid4().hex} {payload}\n')


def _stem(instance: int) -> str:
    if not 1 <= instance <= 16:
        raise ValueError('invalid JC303 instance')
    return f'instance-{instance}'


def _read_slot(directory: Path, stem: str, slot: str) -> str | None:
    if not _SLOT.fullmatch(slot):
        raise ValueError('invalid JC303 slot')
    path = directory / f'{stem}-{slot}.pattern'
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, 'rb') as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode) or not permitted_control_file(info, control_gid()):
            raise PermissionError('JC303 slot must be private or assigned to DJ_CONTROL_GID')
        pattern = handle.read(MAX_PATTERN_TEXT + 2).decode('ascii').removesuffix('\n')
    if not valid_pattern(pattern):
        raise ValueError('invalid saved JC303 pattern')
    return pattern


def read_patterns(instance: int, selection: str | None) -> list[tuple[str, str | None]]:
    stem = _stem(instance)
    if selection is None:
        slots = [f'{bank}{number}' for bank in PATTERN_BANKS for number in range(1, PATTERN_BANK_SIZE + 1)]
    elif len(selection) == 1 and selection in PATTERN_BANKS:
        slots = [f'{selection}{number}' for number in range(1, PATTERN_BANK_SIZE + 1)]
    else:
        slots = [selection]
    directory = _inbox()
    return [(slot, _read_slot(directory, stem, slot)) for slot in slots]


def load_pattern(instance: int, slot: str) -> bool:
    stem, directory = _stem(instance), _inbox()
    pattern = _read_slot(directory, stem, slot)
    if pattern is None:
        return False
    _request(directory / f'{stem}.current', pattern)
    return True


def read_chain(instance: int, slots: list[str]) -> list[str]:
    if not 1 <= len(slots) <= MAX_CHAIN_SLOTS or any(not _SLOT.fullmatch(slot) for slot in slots):
        raise ValueError('invalid JC303 chain')
    stem, directory = _stem(instance), _inbox()
    patterns = []
    for slot in slots:
        pattern = _read_slot(directory, stem, slot)
        if pattern is None:
            raise KeyError(slot)
        patterns.append(pattern)
    return patterns


def queue_pattern(instance: int, slot: str, pattern: str) -> None:
    stem = _stem(instance)
    if (len(slot) != 2 or slot[0] not in PATTERN_BANKS or slot[1] not in '12345678'
            or not valid_pattern(pattern)):
        raise ValueError('invalid JC303 pattern')
    directory = _inbox()
    _replace(directory / f'{stem}-{slot}.pattern', pattern + '\n')
    _request(directory / f'{stem}.current', pattern)


def queue_play(state: str) -> None:
    if state not in ('0', '1'):
        raise ValueError('invalid JC303 playback state')
    _request(_inbox() / 'instance-1.play', state)


def queue_volume(level: str) -> None:
    if not _VOLUME.fullmatch(level):
        raise ValueError('invalid JC303 volume')
    _request(_inbox() / 'instance-1.vol', level)
