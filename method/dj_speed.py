import re

from gdo.audio.mixxx_socket import MixxxSpeedError, mixxx_request, mixxx_set_speed, socket_path
from gdo.audio.module_audio import module_audio
from gdo.base.Method import Method
from gdo.core.GDT_Bool import GDT_Bool
from gdo.core.GDT_Float import GDT_Float
from gdo.core.GDT_UInt import GDT_UInt


_BPM = re.compile(r'[0-9]{1,5}(?:[.,][0-9]{1,6})?')


class dj_speed(Method):
    @classmethod
    def gdo_trig(cls):
        return 'dj.speed'

    def gdo_connectors(self):
        return 'tcp,bash'

    def gdo_needs_authentication(self):
        return True

    def gdo_user_permission(self):
        return 'owner'

    def gdo_parameters(self):
        return [
            GDT_UInt('deck').min(1).max(4).not_null(False).positional(),
            GDT_Float('bpm').positional(),
            GDT_Bool('pitch').initial('0').positional(False),
        ]

    async def gdo_execute(self):
        positional, options = self._raw_args.pargs, self._raw_args.args
        setting = bool(positional or options)
        if setting:
            if (len(positional) != 2 or set(options) - {'pitch'} or
                    positional[0] not in ('1', '2', '3', '4') or
                    not isinstance(positional[1], str) or not _BPM.fullmatch(positional[1]) or
                    options.get('pitch', '0') not in ('0', '1')):
                return self.err('err_audio_dj_speed_usage')
            deck = int(positional[0])
            bpm = float(positional[1].replace(',', '.'))
            if not 0 < bpm <= 10_000:
                return self.err('err_audio_dj_speed_usage')
        try:
            configured = module_audio.instance().get_config_val('audio_mixxx_socket')
            path = socket_path(configured)
            if setting:
                actual, keylock = await mixxx_set_speed(deck, bpm, options.get('pitch') == '1', path)
                key = 'msg_audio_dj_speed_locked' if keylock else 'msg_audio_dj_speed_pitch'
                return self.msg(key, (deck, f'{actual:.3f}'.rstrip('0').rstrip('.')))
            response = await mixxx_request('status', path)
        except MixxxSpeedError as error:
            key = {
                'deck_unavailable': 'err_audio_dj_play_deck_unavailable',
                'deck_not_ready': 'err_audio_dj_play_deck_not_ready',
                'bpm_unknown': 'err_audio_dj_speed_bpm_unknown',
                'speed_synced': 'err_audio_dj_speed_synced',
                'speed_passthrough': 'err_audio_dj_range_passthrough',
                'speed_out_of_range': 'err_audio_dj_speed_out_of_range',
            }.get(str(error), 'err_audio_dj_speed_usage')
            return self.err(key)
        except (OSError, ValueError):
            return self.err('err_audio_mixxx_unavailable')

        parts = []
        decks = response.get('decks', [])
        if isinstance(decks, list):
            for deck in decks:
                if not isinstance(deck, dict):
                    continue
                number, rate = deck.get('deck'), deck.get('rate')
                if type(number) is int and type(rate) in (float, int) and 0 < rate <= 10:
                    speed = f'{rate * 100:.3f}'.rstrip('0').rstrip('.')
                    bpm = deck.get('track_bpm')
                    track = f'{bpm:.2f}'.rstrip('0').rstrip('.') if (
                        type(bpm) in (float, int) and 0 < bpm <= 10_000) else '—'
                    parts.append(f'Deck {number}: {speed}% ({track} BPM)')
        if not parts:
            return self.err('err_audio_dj_speed_unavailable')
        return self.msg('msg_audio_dj_speed', (', '.join(parts),))
