import asyncio

from gdo.audio.tb_pattern import MAX_PATTERN_TEXT, PATTERN_ROWS, queue_pattern_row, read_current_pattern
from gdo.base.Method import Method
from gdo.core.GDT_RestOfText import GDT_RestOfText
from gdo.core.GDT_UInt import GDT_UInt


class tb_pattern(Method):
    @classmethod
    def gdo_trig(cls):
        return 'tb.pattern'

    def gdo_connectors(self):
        return 'tcp,bash'

    def gdo_needs_authentication(self):
        return True

    def gdo_user_permission(self):
        return 'owner'

    def gdo_parameters(self):
        return [
            GDT_UInt('row').min(0).max(PATTERN_ROWS).not_null().initial('0').positional(),
            GDT_RestOfText('pattern').maxlen(MAX_PATTERN_TEXT),
            GDT_UInt('instance').min(1).max(16).not_null().initial('1'),
        ]

    async def gdo_execute(self):
        instance = self.param_value('instance')
        row = self.param_value('row')
        pattern = self.param_val('pattern')
        if pattern is not None:
            try:
                await asyncio.to_thread(queue_pattern_row, instance, row, pattern)
            except ValueError:
                return self.err('err_audio_tb_pattern_usage')
            except OSError:
                return self.err('err_audio_tb_pattern_dir')
            return self.msg('msg_audio_tb_pattern_row_queued', (row, instance))
        try:
            _, current = await asyncio.to_thread(read_current_pattern, instance)
        except (OSError, ValueError):
            return self.err('err_audio_tb_pattern_current', (instance,))
        rows = current.split(' | ')
        if row:
            if row > len(rows):
                return self.err('err_audio_tb_pattern_current', (instance,))
            return self.msg('msg_audio_tb_pattern_row', (instance, row, rows[row - 1]))
        for index, contents in enumerate(rows, 1):
            self.msg('msg_audio_tb_pattern_row', (instance, index, contents))
        return self
