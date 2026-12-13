import asyncio

from gdo.audio.method.mixxx_melody import mixxx_melody
from gdo.audio.mixxx_melody import MelodyError
from gdo.audio.tb_pattern import PATTERN_ROWS, queue_pattern_row
from gdo.core.GDT_UInt import GDT_UInt


class mixxx303(mixxx_melody):
    @classmethod
    def gdo_trig(cls):
        return cls.gdo_trigger()

    def gdo_parameters(self):
        return [*super().gdo_parameters(), GDT_UInt('instance').min(1).max(16).not_null().initial('1'),
                GDT_UInt('row').min(1).max(PATTERN_ROWS).not_null().initial('1')]

    async def gdo_execute(self):
        try:
            phrase = await self.get_phrase()
        except MelodyError as ex:
            return self.err(str(ex))
        instance, row, pattern = self.param_value('instance'), self.param_value('row'), phrase.acid_pattern()
        try:
            await asyncio.to_thread(queue_pattern_row, instance, row, pattern)
        except (OSError, ValueError):
            return self.err('err_audio_tb_pattern_dir')
        return self.msg('msg_audio_mixxx303_row', (phrase.deck, instance, row, pattern))
