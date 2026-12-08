import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from gdo.audio.language import LANGUAGES, VOICES
from gdo.audio.method.tts import tts
from gdo.base.Application import Application
from gdo.base.Render import Mode


class ItalianAudioTest(unittest.IsolatedAsyncioTestCase):
    async def test_supported_for_mic_and_speech_with_configurable_piper_voice(self):
        self.assertEqual('Italiano', LANGUAGES['it'])
        self.assertEqual('it', VOICES['it'])
        with patch.object(Application, 'get_mode', return_value=Mode.render_cli):
            method = tts().input('backend', 'piper').input('model_it', '/voices/it.onnx')
        method.reply = MagicMock()
        module = MagicMock(save_config_val=AsyncMock())
        with patch('gdo.audio.method.tts.module_audio.instance', return_value=module):
            await method.gdo_execute()
        self.assertIn(('audio_piper_model_it', '/voices/it.onnx'),
                      [entry.args for entry in module.save_config_val.await_args_list])
