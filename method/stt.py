from gdo.audio.module_audio import module_audio
from gdo.base.Method import Method
from gdo.core.GDT_Enum import GDT_Enum


class stt(Method):
    @classmethod
    def gdo_trig(cls):
        return 'stt'

    def gdo_user_permission(self):
        return 'owner'

    def gdo_parameters(self):
        return [GDT_Enum('backend').choices({'whisper': 'Whisper', 'qwen': 'Qwen3-ASR',
                                            'qwen-rust': 'Qwen3-ASR (Rust socket)'}).not_null().positional()]

    async def gdo_execute(self):
        backend = self.param_val('backend')
        await module_audio.instance().save_config_val('audio_stt_backend', backend)
        return self.reply('audio_stt_set', (backend,))
