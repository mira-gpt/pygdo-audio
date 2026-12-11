import re

from gdo.audio.mixxx_socket import MixxxTimingError, mixxx_timing, socket_path
from gdo.audio.module_audio import module_audio
from gdo.base.Method import Method
from gdo.core.GDT_RestOfText import GDT_RestOfText
from gdo.core.GDT_UInt import GDT_UInt


_CLOCK = re.compile(r'([0-9]{2}):([0-5][0-9]):([0-5][0-9])(?:\.([0-9]{6})|\.\.([0-9]{1,6}))', re.ASCII)
_OFFSET = re.compile(r'([0-9]{0,6})\.([0-9]{1,6})', re.ASCII)
_MICROS = re.compile(r'\.\.([0-9]{1,6})', re.ASCII)
_LEVEL = re.compile(r'([0-9]{1,3}(?:\.[0-9]{1,3})?)%', re.ASCII)


def parse_clock(text):
    if match := _CLOCK.fullmatch(text):
        h, m, s = map(int, match.groups()[:3])
        return (h * 3600 + m * 60 + s) * 1_000_000 + int(match[4] or match[5])
    if match := _MICROS.fullmatch(text):
        return int(match[1])
    raise ValueError('expected HH:MM:SS.mmmmmm or ..microseconds')


def parse_relative_time(text):
    if match := _MICROS.fullmatch(text):
        return int(match[1])
    if match := _OFFSET.fullmatch(text):
        return int(match[1] or 0) * 1_000_000 + int(match[2].ljust(6, '0'))
    return parse_clock(text)


def parse_keyframes(text):
    words = text.split()
    if not 2 <= len(words) <= 64 or len(words) % 2:
        raise ValueError('expected at most 32 time/level pairs')
    time_us = None
    points = []
    for when, level in zip(words[::2], words[1::2]):
        if when.startswith('+') and time_us is not None:
            next_us = time_us + parse_relative_time(when[1:])
        else:
            next_us = parse_clock(when)
        amount = _LEVEL.fullmatch(level)
        if not amount or not 0 <= float(amount[1]) <= 100:
            raise ValueError('expected a percentage from 0% to 100%')
        if time_us is not None and next_us <= time_us:
            raise ValueError('times must increase strictly')
        points.append([next_us, float(amount[1]) / 100])
        time_us = next_us
    return points


class DjTimelineMethod(Method):
    def gdo_connectors(self):
        return 'tcp,bash'

    def gdo_needs_authentication(self):
        return True

    def gdo_user_permission(self):
        return 'owner'

    async def schedule(self, command, payload):
        try:
            configured = module_audio.instance().get_config_val('audio_mixxx_socket')
            job = await mixxx_timing(command, payload, socket_path(configured))
        except MixxxTimingError as error:
            key = {
                'deck_unavailable': 'err_audio_dj_play_deck_unavailable',
                'deck_not_ready': 'err_audio_dj_play_deck_not_ready',
                'deck_playing': 'err_audio_dj_target_playing',
                'invalid_seek': 'err_audio_dj_invalid_timeline',
                'invalid_curve': 'err_audio_dj_invalid_timeline',
                'queue_full': 'err_audio_dj_timeline_full',
                'tb_unavailable': 'err_audio_tb_distortion_unavailable',
                'tb_chain_grid': 'err_audio_tb_chain_grid',
                'invalid_chain': 'err_audio_tb_chain_usage',
            }.get(str(error), 'err_audio_dj_invalid_timeline')
            return self.err(key)
        except (OSError, ValueError):
            return self.err('err_audio_mixxx_unavailable')
        return self.msg('msg_audio_dj_timeline_scheduled', (job,))


class DjCurveMethod(DjTimelineMethod):
    control = None

    def gdo_parameters(self):
        return [
            GDT_UInt('ref_deck').min(1).max(4).not_null().positional(),
            GDT_UInt('deck').min(1).max(4).positional(False),
            GDT_RestOfText('points').not_null().maxlen(2048),
        ]

    async def gdo_execute(self):
        ref_deck = self.param_value('ref_deck')
        try:
            points = parse_keyframes(self.param_val('points'))
        except ValueError:
            return self.err('err_audio_dj_curve_usage')
        return await self.schedule('curve', {
            'ref_deck': ref_deck,
            'deck': self.param_value('deck', throw=False) or ref_deck,
            'control': self.control,
            'points': points,
        })
