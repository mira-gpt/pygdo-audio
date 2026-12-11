import re

from gdo.audio.dj_timeline import DjTimelineMethod, parse_relative_time
from gdo.core.GDT_RestOfText import GDT_RestOfText
from gdo.core.GDT_UInt import GDT_UInt


_LEVEL = re.compile(r'(?:0(?:\.[0-9]{1,6})?|1(?:\.0{1,6})?)', re.ASCII)
_TEMPO = re.compile(r'[0-9]{1,3}', re.ASCII)
_LEVEL_CONTROLS = frozenset(('tb_distortion', 'tb_cutoff', 'tb_resonance', 'tb_env', 'tb_decay'))


def parse_offset_points(text, control):
    words = text.split()
    if not 2 <= len(words) <= 64 or len(words) % 2:
        raise ValueError('expected 1–32 offset/value pairs')
    offset = 0
    points = []
    for when, value in zip(words[::2], words[1::2]):
        if control in _LEVEL_CONTROLS and _LEVEL.fullmatch(value):
            number = float(value)
        elif control == 'tb_speed' and _TEMPO.fullmatch(value) and 20 <= int(value) <= 300:
            number = int(value)
        else:
            raise ValueError('invalid JC-303 control value')
        duration = when.removeprefix('+')
        # A plain 0 is also useful for "now"; the documented shorthand is +..0.
        delta = 0 if duration == '0' else parse_relative_time(duration)
        if delta < 0 or (points and delta == 0):
            raise ValueError('offsets must increase')
        offset += delta
        if offset >= 360_000_000_000:
            raise ValueError('offset exceeds 100 hours')
        points.append([offset, number])
    return points


class TbCurveMethod(DjTimelineMethod):
    control = None

    def gdo_parameters(self):
        return [
            GDT_UInt('instance').min(1).max(16).not_null().initial('1'),
            GDT_RestOfText('points').not_null().maxlen(2048),
        ]

    async def gdo_execute(self):
        try:
            points = parse_offset_points(self.param_val('points'), self.control)
        except ValueError:
            return self.err(f'err_audio_{self.control}_usage')
        return await self.schedule('curve', {
            'ref_deck': 1,
            'deck': self.param_value('instance'),
            'control': self.control,
            'points': points,
        })
