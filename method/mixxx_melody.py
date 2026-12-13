from gdo.audio.mixxx_melody import MelodyError, current_melody
from gdo.audio.mixxx_socket import socket_path
from gdo.audio.module_audio import module_audio
from gdo.base.Method import Method
from gdo.core.GDT_UInt import GDT_UInt


class mixxx_melody(Method):
    @classmethod
    def gdo_trig(cls):
        return 'mixxx.melody'

    def gdo_connectors(self):
        return 'tcp,bash'

    def gdo_needs_authentication(self):
        return True

    def gdo_user_permission(self):
        return 'owner'

    def gdo_parameters(self):
        return [GDT_UInt('deck').min(0).max(4).not_null().initial('0')]

    async def get_phrase(self):
        configured = module_audio.instance().get_config_val('audio_mixxx_socket')
        return await current_melody(socket_path(configured), self.param_value('deck') or None)

    async def gdo_execute(self):
        try:
            phrase = await self.get_phrase()
        except MelodyError as ex:
            return self.err(str(ex))
        info = 'msg_audio_mixxx_melody_estimated' if phrase.estimated_grid else 'msg_audio_mixxx_melody'
        return self.msg(info, (phrase.deck, phrase.track, f'{phrase.start_us / 1_000_000:.3f}',
                               phrase.midi_text(), phrase.acid_pattern()))
