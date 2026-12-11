from gdo.audio.mixxx_socket import MixxxSyncError, mixxx_sync, socket_path
from gdo.audio.module_audio import module_audio
from gdo.base.Method import Method
from gdo.core.GDT_Bool import GDT_Bool
from gdo.core.GDT_UInt import GDT_UInt


class dj_sync(Method):
    @classmethod
    def gdo_trig(cls):
        return 'dj.sync'

    def gdo_connectors(self):
        return 'tcp,bash'

    def gdo_needs_authentication(self):
        return True

    def gdo_user_permission(self):
        return 'owner'

    def gdo_parameters(self):
        return [GDT_UInt('deck').min(1).max(4).positional(),
                GDT_Bool('enabled').initial('1').positional()]

    async def gdo_execute(self):
        args = self._raw_args.pargs
        if (len(args) not in (1, 2) or self._raw_args.args or args[0] not in ('1', '2', '3', '4') or
                (len(args) == 2 and args[1] not in ('0', '1'))):
            return self.err('err_audio_dj_sync_usage')
        deck = int(args[0])
        enabled = len(args) == 1 or args[1] == '1'
        try:
            configured = module_audio.instance().get_config_val('audio_mixxx_socket')
            confirmed = await mixxx_sync(deck, enabled, socket_path(configured))
        except MixxxSyncError as error:
            key = {
                'deck_unavailable': 'err_audio_dj_play_deck_unavailable',
                'sync_passthrough': 'err_audio_dj_sync_passthrough',
            }.get(str(error), 'err_audio_dj_sync_usage')
            return self.err(key)
        except (OSError, ValueError):
            return self.err('err_audio_mixxx_unavailable')
        if confirmed:
            return self.msg('msg_audio_dj_sync_on' if enabled else 'msg_audio_dj_sync_off', (deck,))
        return self.msg('msg_audio_dj_sync_on_queued' if enabled else 'msg_audio_dj_sync_off_queued', (deck,))
