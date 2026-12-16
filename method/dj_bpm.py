import math

from gdo.audio.method.dj_speed import dj_speed
from gdo.audio.mixxx_socket import mixxx_request, socket_path
from gdo.audio.module_audio import module_audio


def display_bpm(value):
    if type(value) in (float, int) and math.isfinite(value) and value > 0:
        return f'{value:.2f}'
    return '—'


class dj_bpm(dj_speed):
    @classmethod
    def gdo_trig(cls):
        return 'dj.bpm'

    def gdo_parameters(self):
        return super().gdo_parameters()[:2]

    async def gdo_execute(self):
        args = self._raw_args.pargs
        if self._raw_args.args or len(args) > 2 or (args and args[0] not in ('1', '2', '3', '4')):
            return self.err('err_audio_dj_bpm_usage')
        if len(args) == 2:
            return await super().gdo_execute()
        try:
            configured = module_audio.instance().get_config_val('audio_mixxx_socket')
            status = await mixxx_request('status', socket_path(configured))
        except (OSError, ValueError):
            return self.err('err_audio_mixxx_unavailable')
        parts = []
        for deck in status.get('decks') or []:
            if not isinstance(deck, dict) or deck.get('deck') not in (1, 2, 3, 4):
                continue
            number = deck['deck']
            if args and number != int(args[0]):
                continue
            if not args and not (deck.get('loaded') or deck.get('live_source')):
                continue
            current = display_bpm(deck.get('bpm'))
            source = 'live' if deck.get('live_source') else display_bpm(deck.get('track_bpm'))
            parts.append(f'Deck {number}: {current} BPM ({source})')
        if not parts:
            return self.err('err_audio_dj_speed_unavailable')
        return self.msg('msg_audio_dj_speed', (', '.join(parts),))
