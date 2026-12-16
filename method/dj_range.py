from gdo.audio.mixxx_socket import MixxxRangeError, mixxx_range, socket_path
from gdo.audio.module_audio import module_audio
from gdo.base.Method import Method
from gdo.core.GDT_UInt import GDT_UInt


class dj_range(Method):
    @classmethod
    def gdo_trig(cls):
        return 'dj.range'

    def gdo_connectors(self):
        return 'tcp,bash'

    def gdo_needs_authentication(self):
        return True

    def gdo_user_permission(self):
        return 'owner'

    def gdo_parameters(self):
        return [GDT_UInt('deck').min(1).max(4).positional(),
                GDT_UInt('percent').min(1).max(100).not_null(False).positional()]

    async def gdo_execute(self):
        args = self._raw_args.pargs
        if (len(args) not in (1, 2) or self._raw_args.args or args[0] not in ('1', '2', '3', '4')
                or (len(args) == 2 and not (1 <= len(args[1]) <= 3 and args[1].isascii()
                        and args[1].isdecimal() and 1 <= int(args[1]) <= 100))):
            return self.err('err_audio_dj_range_usage')
        deck = int(args[0])
        percent = int(args[1]) if len(args) == 2 else None
        try:
            configured = module_audio.instance().get_config_val('audio_mixxx_socket')
            actual = await mixxx_range(deck, percent, socket_path(configured))
        except MixxxRangeError as error:
            return self.err({
                'deck_unavailable': 'err_audio_dj_play_deck_unavailable',
                'range_passthrough': 'err_audio_dj_range_passthrough',
                'range_too_small': 'err_audio_dj_range_small',
            }.get(str(error), 'err_audio_dj_range_unknown'))
        except (OSError, ValueError):
            return self.err('err_audio_mixxx_unavailable')
        return self.msg('msg_audio_dj_range', (deck, f'{actual:g}%'))
