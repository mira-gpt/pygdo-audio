from gdo.audio.mixxx_socket import MixxxPlayError, mixxx_play, socket_path
from gdo.audio.module_audio import module_audio
from gdo.base.Method import Method
from gdo.core.GDT_Enum import GDT_Enum


class dj_play(Method):
    @classmethod
    def gdo_trig(cls):
        return 'dj.play'

    def gdo_connectors(self):
        return 'tcp,bash'

    def gdo_needs_authentication(self):
        return True

    def gdo_user_permission(self):
        return 'owner'

    def gdo_parameters(self):
        fields = [GDT_Enum(f'deck{i}').choices({'1': '1', '0': '0'}).positional()
                  for i in range(1, 5)]
        fields[0].not_null()
        fields[1].not_null()
        return fields

    async def gdo_execute(self):
        states = [self.param_val(f'deck{i}') for i in range(1, 5)]
        while states and states[-1] is None:
            states.pop()
        if len(states) < 2 or any(state not in ('0', '1') for state in states):
            return self.err('err_audio_dj_play_usage')
        try:
            configured = module_audio.instance().get_config_val('audio_mixxx_socket')
            await mixxx_play(tuple(int(state) for state in states), socket_path(configured))
        except MixxxPlayError as error:
            key = {
                'deck_unavailable': 'err_audio_dj_play_deck_unavailable',
                'deck_not_ready': 'err_audio_dj_play_deck_not_ready',
            }.get(str(error), 'err_audio_dj_play_failed')
            return self.err(key)
        except (OSError, ValueError):
            return self.err('err_audio_mixxx_unavailable')
        return self.msg('msg_audio_dj_play', (' '.join(states),))
