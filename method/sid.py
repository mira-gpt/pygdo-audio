import asyncio
import re
from pathlib import Path

from gdo.audio.dj_access import audio_control_setting, control_gid
from gdo.audio.method.fur import fur, request


def encode_request(text):
    args = (text or 'status').lower().split()
    if len(args) == 1 and args[0] in ('status', 'play', 'stop', 'restart', 'next', 'prev'):
        return args[0].encode('ascii')
    if len(args) == 2:
        key, value = args
        if key == 'sync' and value in ('0', '1', 'off', 'follow'):
            return b'sync follow' if value in ('1', 'follow') else b'sync off'
        if key == 'tune' and re.fullmatch('[1-9][0-9]{0,2}', value) and int(value) <= 256:
            return f'tune {value}'.encode('ascii')
        if key == 'bpm' and re.fullmatch(r'[0-9]{2,3}(?:\.[0-9]{1,2})?', value) and 20 <= float(value) <= 400:
            return f'bpm {value}'.encode('ascii')
    raise ValueError('invalid SID command')


class sid(fur):
    @classmethod
    def gdo_trig(cls):
        return f'sid.{cls.action}' if cls.action else 'sid'

    async def gdo_execute(self):
        try:
            command = self.param_val('command') or ''
            payload = encode_request(f'{self.action} {command}' if self.action else command)
        except ValueError:
            return self.err('err_sid_usage')
        directory = audio_control_setting('SID_CONTROL_DIR', 'audio_sid_control_dir')
        if not directory:
            directory = audio_control_setting('JC303_PATTERN_DIR', 'audio_jc303_pattern_dir')
        try:
            reply = await asyncio.to_thread(request, payload, Path(directory), control_gid(), 'sidplayfp.sock')
        except (ValueError, OSError):
            return self.err('err_sid_connection')
        if reply.startswith('error '):
            return self.err('err_sid_rejected', (reply[6:],))
        return self.gdt_string()('reply').val('SIDPlayFP: ' + reply[3:])
