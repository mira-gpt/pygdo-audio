import asyncio
import json
import os
import stat
from pathlib import Path


MIXXX_COMMANDS = {'ping': 'ping', 'status': 'status'}
MAX_RESPONSE_BYTES = 16 * 1024


def socket_path(configured=None):
    override = configured or os.environ.get('MIXXX_LOCAL_SOCKET')
    if override:
        return Path(override)
    runtime = os.environ.get('XDG_RUNTIME_DIR') or f'/run/user/{os.getuid()}'
    return Path(runtime) / 'mixxx.sock'


async def mixxx_request(command, path):
    if command not in MIXXX_COMMANDS:
        raise ValueError('unsupported Mixxx command')
    path = Path(path)
    if not path.is_absolute():
        raise ValueError('Mixxx socket must be an absolute path')
    mode = path.lstat()
    if not stat.S_ISSOCK(mode.st_mode) or mode.st_uid != os.geteuid() or mode.st_mode & 0o077:
        raise PermissionError('Mixxx socket must be private and owned by the Dog user')
    async with asyncio.timeout(2):
        reader, writer = await asyncio.open_unix_connection(path, limit=MAX_RESPONSE_BYTES)
        try:
            writer.write(command.encode('ascii') + b'\n')
            await writer.drain()
            line = await reader.readline()
            if not line.endswith(b'\n') or len(line) > MAX_RESPONSE_BYTES:
                raise ValueError('incomplete Mixxx response')
            response = json.loads(line)
            if not isinstance(response, dict) or response.get('v') != 1 or response.get('ok') is not True:
                raise ValueError('invalid Mixxx response')
            return response
        finally:
            writer.close()
