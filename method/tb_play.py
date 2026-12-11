import asyncio

from gdo.audio.tb_pattern import queue_play
from gdo.base.Method import Method
from gdo.core.GDT_Enum import GDT_Enum


class tb_play(Method):
    @classmethod
    def gdo_trig(cls):
        return 'tb.play'

    def gdo_connectors(self):
        return 'tcp,bash'

    def gdo_needs_authentication(self):
        return True

    def gdo_user_permission(self):
        return 'owner'

    def gdo_parameters(self):
        return [GDT_Enum('playing').choices({'1': '1', '0': '0'}).not_null().positional()]

    async def gdo_execute(self):
        state = self.param_val('playing')
        try:
            await asyncio.to_thread(queue_play, state)
        except OSError:
            return self.err('err_audio_tb_pattern_dir')
        return self.msg('msg_audio_tb_play' if state == '1' else 'msg_audio_tb_stop')
