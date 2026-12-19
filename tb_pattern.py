import os
import re
import socket
import stat
import tempfile
import uuid
from pathlib import Path

from gdo.audio.dj_access import audio_control_setting, check_control_directory, control_gid, permitted_control_file

_NOTE = re.compile(r'[XY]?([A-G])(#?)([0-9]?)([~!]{0,2})')
_SLOT = re.compile(r'[A-Z](?:[1-9]|1[0-6])')
_VOLUME = re.compile(r'(?:0(?:\.[0-9]{1,6})?|1(?:\.0{1,6})?)')
MAX_PATTERN_TEXT = 256
STEPS_PER_ROW = 16
PATTERN_ROWS = 8
SNAPSHOT_BYTES = 3 + 4 * STEPS_PER_ROW * PATTERN_ROWS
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
        if steps == STEPS_PER_ROW:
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


def format_snapshot(packet: bytes) -> tuple[int, str]:
    limit = {b'P1': STEPS_PER_ROW, b'P2': STEPS_PER_ROW * 4,
             b'P3': STEPS_PER_ROW * PATTERN_ROWS}.get(packet[:2])
    if limit is None or len(packet) != 3 + 4 * limit or not 1 <= packet[2] <= limit:
        raise ValueError('invalid JC-303 snapshot')
    names = ('C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B')
    steps = []
    stored = limit if packet[:2] == b'P3' else packet[2]
    for offset in range(3, 3 + 4 * stored, 4):
        note, flags, waveform, drive = packet[offset:offset + 4]
        if note > 127 or flags & 0x80 or waveform > 2 or drive > 2:
            raise ValueError('invalid JC-303 step')
        name = f'{names[note % 12]}{note // 12 - 2}'
        if flags & 1:
            step = '0'
        else:
            step = ('', 'X', 'Y')[waveform] + name
        if flags & 2:
            step += '!'
        if drive == 2:
            step += '~'
        labels = [label for mask, label in ((4, 'slide'), (8, 'tie'), (16, 'mute'),
                                          (32, 'hammer'), (64, 'reverse')) if flags & mask]
        if drive == 1 and not flags & 1:
            labels.append('drive-off')
        steps.append(step + (f'({",".join(labels)})' if labels else ''))
    rows = (steps[start:start + STEPS_PER_ROW] for start in range(0, len(steps), STEPS_PER_ROW))
    return packet[2], ' | '.join(' - '.join(' '.join(row[i:i + 4])
                                             for i in range(0, len(row), 4)) for row in rows)


def _read_socket(instance: int, request: bytes, limit: int) -> tuple[Path, bytes]:
    directory = _inbox()
    gid = control_gid()
    target = directory / f'{_stem(instance)}.timeline.sock'
    endpoint = target.lstat()
    if not stat.S_ISSOCK(endpoint.st_mode) or not permitted_control_file(endpoint, gid):
        raise PermissionError('untrusted JC-303 socket')
    local = directory / f'.snapshot-{uuid.uuid4().hex[:12]}.sock'
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as client:
        client.settimeout(1)
        client.bind(str(local))
        try:
            local.chmod(0o660 if gid is not None else 0o600)
            client.connect(str(target))
            client.sendall(request)
            return target, client.recv(limit)
        finally:
            local.unlink(missing_ok=True)


def read_playing(instance: int) -> bool:
    state = _read_socket(instance, b's?', 2)[1]
    if state not in (b'0', b'1'):
        raise ValueError('invalid JC303 playback state')
    return state == b'1'


def read_current_pattern(instance: int) -> tuple[int, str]:
    return format_snapshot(_read_socket(instance, b'p?', SNAPSHOT_BYTES + 1)[1])


def decode_music_events(packet: bytes) -> tuple[str, int, list[tuple[str, str]]]:
    header, separator, body = packet.partition(b'\n')
    match = re.fullmatch(rb'E([123]) ([a-f0-9]{32}) ([0-9]{1,20}) ([0-9]{1,2})', header)
    if not separator or match is None:
        raise ValueError('invalid JC-303 event header')
    record_bytes = {b'1': 68, b'2': 260, b'3': SNAPSHOT_BYTES + 1}[match[1]]
    session = match[2].decode('ascii')
    revision, total = int(match[3]), int(match[4])
    if total != min(revision, 16) or len(body) != total * record_bytes:
        raise ValueError('invalid JC-303 event count')
    events = []
    for offset in range(0, len(body), record_bytes):
        record = body[offset:offset + record_bytes]
        if record[:1] == b's':
            events.append(('lifecycle', 'start'))
        elif record[:1] == b'p':
            events.append(('pattern', format_snapshot(record[1:])[1]))
        elif record[:1] == b'd' and record[1] in (0, 1):
            events.append(('distortion', 'on' if record[1] else 'off'))
        elif record[:1] in (b'v', b'k'):
            value = int.from_bytes(record[1:3], 'little')
            name = b'drive' if record[:1] == b'v' else record[3:].rstrip(b'\x00')
            if value > 1000 or not re.fullmatch(rb'[A-Za-z][A-Za-z0-9_-]{0,63}', name):
                raise ValueError('invalid JC-303 knob event')
            events.append((name.decode('ascii'), f'{value / 1000:g}'))
        else:
            raise ValueError('invalid JC-303 event')
    return session, revision, events


def read_music_events(instance: int) -> tuple[Path, str, int, list[tuple[str, str]]]:
    path, packet = _read_socket(instance, b'e?', 80 + 16 * (SNAPSHOT_BYTES + 1))
    session, revision, events = decode_music_events(packet)
    return path, session, revision, events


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


def queue_current_pattern(instance: int, pattern: str) -> None:
    queue_pattern_row(instance, 1, pattern)


def queue_pattern_row(instance: int, row: int, pattern: str) -> None:
    stem = _stem(instance)
    if type(row) is not int or not 1 <= row <= PATTERN_ROWS or not valid_pattern(pattern):
        raise ValueError('invalid JC303 row or pattern')
    _request(_inbox() / f'{stem}.row-{row}', pattern)


def queue_play(state: str) -> None:
    if state not in ('0', '1'):
        raise ValueError('invalid JC303 playback state')
    _request(_inbox() / 'instance-1.play', state)


def queue_volume(level: str) -> None:
    if not _VOLUME.fullmatch(level):
        raise ValueError('invalid JC303 volume')
    _request(_inbox() / 'instance-1.vol', level)
