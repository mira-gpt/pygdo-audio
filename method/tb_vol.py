import asyncio

from gdo.audio.tb_pattern import queue_volume
from gdo.base.Method import Method
from gdo.core.GDT_String import GDT_String


class tb_vol(Method):
    @classmethod
    def gdo_trig(cls):
        return 'tb.vol'

    def gdo_connectors(self):
        return 'tcp,bash'

    def gdo_needs_authentication(self):
        return True

    def gdo_user_permission(self):
        return 'owner'

    def gdo_parameters(self):
        return [GDT_String('volume').maxlen(8).not_null().positional()]

    async def gdo_execute(self):
        level = self.param_val('volume')
        try:
            await asyncio.to_thread(queue_volume, level)
        except ValueError:
            return self.err('err_audio_tb_vol_usage')
        except OSError:
            return self.err('err_audio_tb_pattern_dir')
        return self.msg('msg_audio_tb_vol', (level,))
