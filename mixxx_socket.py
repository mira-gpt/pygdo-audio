import asyncio
import json
import os
import stat
from pathlib import Path

from gdo.audio.dj_access import check_control_directory, control_gid, permitted_control_file

MIXXX_COMMANDS = {'ping': 'ping', 'status': 'status'}
MAX_RESPONSE_BYTES = 16 * 1024
MAX_COMMAND_BYTES = 8192


class MixxxLoadError(ValueError):
    pass


class MixxxPlayError(ValueError):
    pass


class MixxxTimingError(ValueError):
    pass


class MixxxSpeedError(ValueError):
    pass


class MixxxRangeError(ValueError):
    pass


class MixxxSyncError(ValueError):
    pass


def socket_path(configured=None):
    override = configured or os.environ.get('MIXXX_LOCAL_SOCKET')
    if override:
        return Path(override)
    runtime = os.environ.get('XDG_RUNTIME_DIR') or f'/run/user/{os.getuid()}'
    return Path(runtime) / 'mixxx.sock'


async def mixxx_request(command, path):
    if command not in MIXXX_COMMANDS:
        raise ValueError('unsupported Mixxx command')
    response = await _request(command.encode('ascii'), path, 2)
    if response.get('ok') is not True:
        raise ValueError('invalid Mixxx response')
    return response


async def mixxx_visual_events(path):
    async with asyncio.timeout(.5):
        reader, writer = await asyncio.open_unix_connection(_private_path(path), limit=MAX_RESPONSE_BYTES)
    try:
        async with asyncio.timeout(.5):
            writer.write(b'watch_visuals\n')
            await writer.drain()
            line = await reader.readline()
        while line:
            response = _decode(line)
            if response.get('ok') is not True or not isinstance(response.get('decks'), list):
                raise ValueError('invalid Mixxx visual response')
            yield response
            line = await reader.readline()
    finally:
        writer.close()


async def mixxx_load(song, path):
    song = Path(song).expanduser()
    if not song.is_absolute() or '\0' in str(song):
        raise MixxxLoadError('invalid_file')
    payload = b'load ' + json.dumps({'path': str(song)}, ensure_ascii=False).encode('utf-8')
    if len(payload) >= MAX_COMMAND_BYTES:
        raise MixxxLoadError('invalid_file')
    response = await _request(payload, path, 10)
    if response.get('ok') is False and isinstance(response.get('error'), str):
        raise MixxxLoadError(response['error'])
    deck = response.get('deck')
    if response.get('ok') is not True or type(deck) is not int or deck not in (1, 2):
        raise ValueError('invalid Mixxx load response')
    return deck


async def mixxx_play(states, path):
    if not 2 <= len(states) <= 4 or any(type(state) is not int or state not in (0, 1)
                                       for state in states):
        raise ValueError('expected two to four Mixxx deck states (0 or 1)')
    payload = ('play ' + ' '.join(map(str, states))).encode('ascii')
    response = await _request(payload, path, 2)
    if response.get('ok') is False and isinstance(response.get('error'), str):
        raise MixxxPlayError(response['error'])
    if response.get('ok') is not True:
        raise ValueError('invalid Mixxx play response')


async def mixxx_timing(command, data, path):
    if command not in ('seek', 'curve', 'chain'):
        raise ValueError('unknown timing command')
    payload = command.encode('ascii') + b' ' + json.dumps(
        data, separators=(',', ':'), allow_nan=False).encode('ascii')
    if len(payload) >= MAX_COMMAND_BYTES:
        raise ValueError('Mixxx request too long')
    response = await _request(payload, path, 2)
    if response.get('ok') is False and isinstance(response.get('error'), str):
        raise MixxxTimingError(response['error'])
    job = response.get('id')
    if response.get('ok') is not True or type(job) is not int or job <= 0:
        raise ValueError('invalid Mixxx timing response')
    return job


async def mixxx_range(deck, percent, path):
    if type(deck) is not int or not 1 <= deck <= 4:
        raise ValueError('invalid deck')
    data = {'deck': deck}
    if percent is not None:
        if type(percent) is not int or not 1 <= percent <= 100:
            raise ValueError('invalid pitch range')
        data['percent'] = percent
    response = await _request(b'range ' + json.dumps(data).encode('ascii'), path, 2)
    if response.get('ok') is False and isinstance(response.get('error'), str):
        raise MixxxRangeError(response['error'])
    actual = response.get('percent')
    if (response.get('ok') is not True or type(response.get('deck')) is not int or
            response['deck'] != deck or type(actual) not in (int, float) or not 0 < actual <= 400
            or (percent is not None and abs(actual - percent) > 1e-6)):
        raise ValueError('invalid Mixxx pitch range response')
    return actual


async def mixxx_set_speed(deck, bpm, pitch, path):
    if (type(deck) is not int or not 1 <= deck <= 4 or
            type(bpm) not in (int, float) or not 0 < bpm <= 10_000 or type(pitch) is not bool):
        raise ValueError('invalid Mixxx speed')
    payload = b'speed ' + json.dumps(
        {'deck': deck, 'bpm': bpm, 'pitch': pitch}, separators=(',', ':'), allow_nan=False).encode('ascii')
    response = await _request(payload, path, 2)
    if response.get('ok') is False and isinstance(response.get('error'), str):
        raise MixxxSpeedError(response['error'])
    actual, keylock = response.get('bpm'), response.get('keylock')
    if (response.get('ok') is not True or response.get('deck') != deck or
            type(actual) not in (int, float) or not 0 < actual <= 10_000 or type(keylock) is not bool):
        raise ValueError('invalid Mixxx speed response')
    return actual, keylock


async def mixxx_sync(deck, enabled, path):
    if type(deck) is not int or not 1 <= deck <= 4 or type(enabled) is not bool:
        raise ValueError('invalid Mixxx sync request')
    payload = b'sync ' + json.dumps(
        {'deck': deck, 'enabled': enabled}, separators=(',', ':')).encode('ascii')
    response = await _request(payload, path, 2)
    if response.get('ok') is False and isinstance(response.get('error'), str):
        raise MixxxSyncError(response['error'])
    confirmed = response.get('confirmed')
    if response.get('ok') is not True or response.get('deck') != deck or type(confirmed) is not bool:
        raise ValueError('invalid Mixxx sync response')
    return confirmed


def _private_path(path):
    path = Path(path)
    if not path.is_absolute():
        raise ValueError('Mixxx socket must be an absolute path')
    gid = control_gid()
    if gid is not None:
        check_control_directory(path.parent, gid)
    mode = path.lstat()
    if not stat.S_ISSOCK(mode.st_mode) or not permitted_control_file(mode, gid):
        raise PermissionError('Mixxx socket must be private or assigned to DJ_CONTROL_GID')
    return path


def _decode(line):
    if not line.endswith(b'\n') or len(line) > MAX_RESPONSE_BYTES:
        raise ValueError('incomplete Mixxx response')
    response = json.loads(line)
    if not isinstance(response, dict) or response.get('v') != 1:
        raise ValueError('invalid Mixxx response')
    return response


async def _request(payload, path, timeout):
    path = _private_path(path)
    async with asyncio.timeout(timeout):
        reader, writer = await asyncio.open_unix_connection(path, limit=MAX_RESPONSE_BYTES)
        try:
            writer.write(payload + b'\n')
            await writer.drain()
            return _decode(await reader.readline())
        finally:
            writer.close()
