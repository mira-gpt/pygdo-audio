import json
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, call, patch

from gdo.audio.SpeechPlayback import SpeechPlayback
from gdo.audio.live_speech_volume import SPEECH_ID_PROPERTY, set_live_speech_volume
from gdo.audio.module_audio import module_audio
from gdo.base.Application import Application


class LiveSpeechVolumeTest(IsolatedAsyncioTestCase):
    async def test_volume_targets_only_active_owned_stream(self):
        streams = [
            {'index': 3, 'properties': {'media.name': 'Music'}},
            {'index': 4, 'properties': {'media.name': 'mira-voice', SPEECH_ID_PROPERTY: 'old'}},
            {'index': 5, 'properties': {'media.name': 'mira-voice', SPEECH_ID_PROPERTY: 'current'}},
        ]
        SpeechPlayback.start('current')
        self.addCleanup(SpeechPlayback.end, 'current')
        with patch('gdo.audio.live_speech_volume.pactl', new_callable=AsyncMock,
                   side_effect=[json.dumps(streams), b'']) as pactl:
            await set_live_speech_volume(32768, 'desktop')
        self.assertEqual([
            call('desktop', '--format=json', 'list', 'sink-inputs'),
            call('desktop', 'set-sink-input-volume', '5', '32768'),
        ], pactl.await_args_list)

    async def test_without_active_speech_no_mixer_command_is_run(self):
        with patch('gdo.audio.live_speech_volume.pactl', new_callable=AsyncMock) as pactl:
            await set_live_speech_volume(32768, None)
            pactl.assert_not_awaited()

    async def test_config_event_adjusts_playback_only_in_dog(self):
        module = module_audio()
        module.get_config_val = Mock(return_value='desktop')
        field = Mock(get_val=lambda: '50')
        with patch('gdo.audio.live_speech_volume.set_live_speech_volume', new_callable=AsyncMock) as adjust:
            with patch.object(Application, 'IS_DOG', False):
                await module.on_speech_volume_changed(module, field)
            adjust.assert_not_awaited()
            with patch.object(Application, 'IS_DOG', True):
                await module.on_speech_volume_changed(module, field)
            adjust.assert_awaited_once_with(32768, 'desktop')
