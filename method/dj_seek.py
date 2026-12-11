from gdo.audio.dj_timeline import DjTimelineMethod, parse_clock
from gdo.core.GDT_String import GDT_String
from gdo.core.GDT_UInt import GDT_UInt


class dj_seek(DjTimelineMethod):
    @classmethod
    def gdo_trigger(cls):
        return 'dj.seek'

    @classmethod
    def gdo_trig(cls):
        return 'seek'

    def gdo_parameters(self):
        return [
            GDT_UInt('deck').min(2).max(4).not_null().positional(),
            GDT_UInt('ref_deck').min(1).max(1).not_null().positional(),
            GDT_String('ref_time').maxlen(16).not_null().positional(),
            GDT_String('target_time').maxlen(16).not_null().positional(),
        ]

    async def gdo_execute(self):
        try:
            ref_time = parse_clock(self.param_val('ref_time'))
            target_time = parse_clock(self.param_val('target_time'))
        except ValueError:
            return self.err('err_audio_dj_seek_usage')
        return await self.schedule('seek', {
            'deck': self.param_value('deck'),
            'ref_deck': self.param_value('ref_deck'),
            'ref_us': ref_time,
            'target_us': target_time,
        })
