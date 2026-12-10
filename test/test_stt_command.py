from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

from gdo.audio.method.microphone import microphone
from gdo.audio.method.stt import stt
from gdo.base.Application import Application
from gdo.base.Render import Mode


class STTCommandTest(IsolatedAsyncioTestCase):
    def setUp(self):
        Application.mode(Mode.render_cli)

    async def test_stt_saves_only_the_selected_backend(self):
        for backend in ('whisper', 'fast', 'slow', 'accurate', 'qwen', 'qwen-rust', 'auto'):
            with self.subTest(backend=backend):
                method = stt().input('backend', backend)
                method.reply = Mock()
                module = Mock(save_config_val=AsyncMock())
                with patch('gdo.audio.method.stt.module_audio.instance', return_value=module):
                    await method.gdo_execute()
                module.save_config_val.assert_awaited_once_with('audio_stt_backend', backend)
                method.reply.assert_called_once_with('audio_stt_set', (backend,))

    def test_short_commands_keep_owner_permission(self):
        self.assertEqual('stt', stt.gdo_trig())
        self.assertEqual('owner', stt().gdo_user_permission())
        self.assertEqual('transcribe', microphone.gdo_trig())
        self.assertEqual('owner', microphone().gdo_user_permission())
