import asyncio
import re
import socket
import stat
from pathlib import Path

from gdo.audio.dj_access import audio_control_setting, check_control_directory, control_gid, permitted_control_file
from gdo.base.Method import Method
from gdo.core.GDT_RestOfText import GDT_RestOfText


def encode_request(text):
    args = (text or 'status').lower().split()
    if args == ['status'] or args == ['stop']:
        return b'status' if args[0] == 'status' else b'play 0'
    if args == ['play']:
        return b'play 1'
    if args in (['melody'], ['melody64']):
        return args[0].encode('ascii')
    if len(args) == 2 and args[0] in ('channel', 'melody', 'melody64', 'new', 'copy', 'prev', 'clear') and re.fullmatch('[1-9][0-9]{0,2}', args[1]):
        return ' '.join(args).encode('ascii')
    if args == ['sync', '2']:
        return b'sync 2'
    if len(args) == 2 and args[0] in ('play', 'sync') and args[1] in ('0', '1'):
        return ' '.join(args).encode('ascii')
    if len(args) == 2 and args[0] == 'vol' and re.fullmatch('[0-9]{1,3}', args[1]) and int(args[1]) <= 300:
        return f'vol {int(args[1])}'.encode('ascii')
    if len(args) == 3 and re.fullmatch('[1-9][0-9]{0,2}', args[1]):
        if args[0] == 'mute' and args[2] in ('0', '1'):
            return ' '.join(args).encode('ascii')
        if args[0] == 'pattern' and re.fullmatch('[0-9a-f]{1,2}', args[2]):
            return f'pattern {args[1]} {int(args[2], 16)}'.encode('ascii')
    raise ValueError('invalid command')


def _exchange(payload, directory, gid, socket_name, limit):
    if not directory.is_absolute():
        raise ValueError('absolute directory required')
    check_control_directory(directory, gid)
    path = directory / socket_name
    info = path.lstat()
    if not stat.S_ISSOCK(info.st_mode) or not permitted_control_file(info, gid):
        raise PermissionError('invalid socket')
    with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as client:
        client.settimeout(2)
        client.connect(str(path))
        client.sendall(payload)
        return client.recv(limit)


def playing_song(directory, gid):
    reply = _exchange(b'nowplaying', directory, gid, 'furnace.sock', 1600)
    if reply == b'stopped':
        return {}
    if not reply.startswith(b'playing ') or reply.count(b'\0') != 1 or len(reply) >= 1600:
        raise ValueError('invalid Furnace metadata')
    artist, title = reply[8:].decode('utf-8', 'replace').split('\0')
    return {'Furnace': (artist, title or 'Furnace')}


def request(payload, directory, gid, socket_name='furnace.sock'):
    reply = _exchange(payload, directory, gid, socket_name, 513).decode('ascii')
    if len(reply) > 512 or not re.fullmatch(r'(ok|error) [a-z0-9A-Z_= .-]+', reply):
        raise ValueError('invalid reply')
    return reply


class fur(Method):
    action = None

    @classmethod
    def gdo_trig(cls):
        return f'fur.{cls.action}' if cls.action else 'fur'

    def gdo_connectors(self):
        return 'tcp,bash'

    def gdo_needs_authentication(self):
        return True

    def gdo_user_permission(self):
        return 'owner'

    def gdo_parameters(self):
        return [GDT_RestOfText('command').maxlen(64)]

    async def gdo_execute(self):
        try:
            command = self.param_val('command') or ''
            payload = encode_request(f'{self.action} {command}' if self.action else command)
        except ValueError:
            return self.err('err_fur_usage')
        directory = audio_control_setting('FURNACE_CONTROL_DIR', 'audio_furnace_control_dir')
        if not directory:
            directory = audio_control_setting('JC303_PATTERN_DIR', 'audio_jc303_pattern_dir')
        try:
            reply = await asyncio.to_thread(request, payload, Path(directory), control_gid())
        except (ValueError, OSError):
            return self.err('err_fur_connection')
        if reply.startswith('error '):
            return self.err('err_fur_rejected', (reply[6:],))
        return self.gdt_string()('reply').val('Furnace: ' + reply[3:])
