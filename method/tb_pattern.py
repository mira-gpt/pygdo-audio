import asyncio

from gdo.audio.tb_pattern import MAX_PATTERN_TEXT, PATTERN_BANK_SIZE, load_pattern, queue_pattern, read_current_pattern, read_patterns
from gdo.base.Method import Method
from gdo.core.GDT_Bool import GDT_Bool
from gdo.core.GDT_RestOfText import GDT_RestOfText
from gdo.core.GDT_String import GDT_String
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
            GDT_UInt('instance').min(1).max(16).not_null().initial('1').positional(),
            GDT_String('slot').maxlen(3).positional(),
            GDT_RestOfText('pattern').maxlen(MAX_PATTERN_TEXT),
            GDT_Bool('load').initial('0'),
            GDT_Bool('list').initial('0'),
        ]

    async def gdo_execute(self):
        instance = self.param_value('instance')
        slot = self.param_val('slot')
        pattern = self.param_val('pattern')
        load = self.param_value('load')
        list_slots = self.param_value('list')
        try:
            if list_slots and (load or slot is not None or pattern is not None):
                return self.err('err_audio_tb_pattern_usage')
            if load:
                if not slot or pattern is not None:
                    return self.err('err_audio_tb_pattern_load_usage')
                if not await asyncio.to_thread(load_pattern, instance, slot):
                    return self.err('err_audio_tb_pattern_empty', (slot, instance))
                return self.msg('msg_audio_tb_pattern_load', (slot, instance))
            if pattern is not None:
                if not slot:
                    return self.err('err_audio_tb_pattern_usage')
                await asyncio.to_thread(queue_pattern, instance, slot, pattern)
                return self.msg('msg_audio_tb_pattern_queued', (slot, instance))
            if slot is None and not list_slots:
                try:
                    count, current = await asyncio.to_thread(read_current_pattern, instance)
                except (FileNotFoundError, ConnectionError, TimeoutError, ValueError):
                    return self.err('err_audio_tb_pattern_current', (instance,))
                return self.msg('msg_audio_tb_pattern_current', (instance, count, current))
            slots = await asyncio.to_thread(read_patterns, instance, slot)
        except ValueError:
            return self.err('err_audio_tb_pattern_usage')
        except OSError:
            return self.err('err_audio_tb_pattern_dir')
        if len(slots) == 1:
            name, contents = slots[0]
            return self.msg('msg_audio_tb_pattern_slot', (instance, name, contents or '—'))
        for offset in range(0, len(slots), PATTERN_BANK_SIZE):
            bank = slots[offset:offset + PATTERN_BANK_SIZE]
            contents = ' | '.join(f'{name}: {text or "—"}' for name, text in bank)
            self.msg('msg_audio_tb_pattern_bank', (instance, bank[0][0][0], contents))
        return self
