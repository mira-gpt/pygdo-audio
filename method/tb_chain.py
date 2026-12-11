import asyncio

from gdo.audio.dj_timeline import DjTimelineMethod, parse_relative_time
from gdo.audio.tb_pattern import read_chain
from gdo.core.GDT_RestOfText import GDT_RestOfText
from gdo.core.GDT_String import GDT_String
from gdo.core.GDT_UInt import GDT_UInt


class tb_chain(DjTimelineMethod):
    @classmethod
    def gdo_trig(cls):
        return 'tb.chain'

    def gdo_parameters(self):
        return [
            GDT_UInt('instance').min(1).max(16).not_null().positional(),
            GDT_String('offset').maxlen(20).not_null().positional(),
            GDT_RestOfText('slots').maxlen(64).not_null(),
        ]

    async def gdo_execute(self):
        instance = self.param_value('instance')
        offset = self.param_val('offset').removeprefix('+')
        try:
            delay = 0 if offset == '0' else parse_relative_time(offset)
            if not 0 <= delay < 360_000_000_000:
                raise ValueError('invalid start delay')
            slots = self.param_val('slots').split()
            patterns = await asyncio.to_thread(read_chain, instance, slots)
        except KeyError as error:
            return self.err('err_audio_tb_pattern_empty', (error.args[0], instance))
        except ValueError:
            return self.err('err_audio_tb_chain_usage')
        except OSError:
            return self.err('err_audio_tb_pattern_dir')
        return await self.schedule('chain', {
            'instance': instance,
            'delay_us': delay,
            'patterns': patterns,
        })
