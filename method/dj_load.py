from pathlib import Path

from gdo.audio.mixxx_socket import MixxxLoadError, mixxx_load, socket_path
from gdo.audio.module_audio import module_audio
from gdo.base.Method import Method
from gdo.core.GDT_RestOfText import GDT_RestOfText


class dj_load(Method):
    @classmethod
    def gdo_trig(cls):
        return 'dj.load'

    def gdo_connectors(self):
        return 'tcp,bash'

    def gdo_needs_authentication(self):
        return True

    def gdo_user_permission(self):
        return 'owner'

    def gdo_parameters(self):
        return [GDT_RestOfText('song').not_null().minlen(1).maxlen(4096)]

    async def gdo_execute(self):
        song = self.param_val('song')
        try:
            configured = module_audio.instance().get_config_val('audio_mixxx_socket')
            deck = await mixxx_load(song, socket_path(configured))
        except MixxxLoadError as error:
            key = {
                'invalid_file': 'err_audio_dj_invalid_file',
                'deck_playing': 'err_audio_dj_deck_playing',
                'load_pending': 'err_audio_dj_load_pending',
            }.get(str(error), 'err_audio_dj_load_failed')
            return self.err(key)
        except (OSError, ValueError, RuntimeError):
            return self.err('err_audio_mixxx_unavailable')
        return self.msg('msg_audio_dj_loaded', (Path(song).name, deck))
