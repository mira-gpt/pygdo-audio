from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

from gdo.audio import stt_services, stt_startup
from gdo.audio.module_audio import module_audio
from gdo.audio.qwen_socket import SharedQwenBackend
from gdo.base.Application import Application
from gdo.base.Events import Events


class SttStartupTest(IsolatedAsyncioTestCase):
    async def test_dog_start_schedules_one_background_probe(self):
        module = module_audio()
        events = Events()
        with (patch.object(Application, 'EVENTS', events, create=True), patch.object(Application, 'IS_DOG', True),
              patch.object(stt_startup, 'ensure_services', new_callable=AsyncMock) as ensure):
            module.gdo_subscribe_events()
            await events.publish('dog_started')
            await events.publish('dog_started')
            await module._stt_startup
            ensure.assert_awaited_once()

    async def test_missing_service_is_started_without_replacing_live_service(self):
        with (TemporaryDirectory() as root,
              patch.object(stt_startup, 'probe_socket', new_callable=AsyncMock) as probe,
              patch.object(stt_startup, 'start_supervisor', new_callable=AsyncMock) as start,
              patch.object(stt_startup, 'wait_ready', new_callable=AsyncMock) as wait):
            probe.side_effect = lambda path: 'loading' if path.parent.name == 'fast' else 'unavailable'
            start.return_value = Mock(returncode=1)
            await stt_startup.ensure_service('fast', Path(root) / 'fast' / 'stt.sock')
            slow = Path(root) / 'slow' / 'stt.sock'
            await stt_startup.ensure_service('slow', slow)
            start.assert_awaited_once_with('slow', slow)
            wait.assert_awaited_once_with('slow', slow, start.return_value)

    async def test_only_a_refused_owned_socket_can_be_moved_aside(self):
        with TemporaryDirectory() as root:
            path = Path(root) / 'stt.sock'
            with socket.socket(socket.AF_UNIX) as listener:
                listener.bind(str(path))
                listener.listen()
                self.assertFalse(await stt_startup.socket_is_free(path))
            self.assertTrue(await stt_startup.socket_is_free(path))
            self.assertFalse(path.exists())
            self.assertEqual(1, len(list(path.parent.glob('stt.sock.stale-*'))))

            path.write_text('leave me alone', encoding='ascii')
            with self.assertRaises(PermissionError):
                await stt_startup.socket_is_free(path)
            self.assertEqual('leave me alone', path.read_text(encoding='ascii'))

    async def test_service_can_become_available_after_a_call_starts(self):
        backend = SharedQwenBackend('de')
        pcm = object()
        with (patch.object(stt_services, 'probe_services', new_callable=AsyncMock,
                           side_effect=[({}, None), ({'slow': 'ready'}, Path('/fake/slow.sock'))]),
              patch('gdo.audio.qwen_socket.QwenSocketBackend') as client):
            client.return_value.transcribe = AsyncMock(return_value='Hallo')
            self.assertEqual('', await backend.transcribe(pcm))
            self.assertEqual('Hallo', await backend.transcribe(pcm))
            client.assert_called_once_with(Path('/fake/slow.sock'), 'de')
            client.return_value.transcribe.assert_awaited_once_with(pcm)

    def test_headless_default_and_explicit_socket_override(self):
        with TemporaryDirectory() as root:
            path = Path(root)
            with (patch.dict('os.environ', {'XDG_RUNTIME_DIR': str(path / 'absent')}, clear=True),
                  patch.object(Path, 'home', return_value=path)):
                self.assertEqual(path / '.local/run/pygdo-stt-fast/stt.sock',
                                 stt_services.service_socket('fast'))
                with patch.dict('os.environ', {'MIRA_STT_FAST_SOCKET': str(path / 'external.sock')}):
                    self.assertEqual(path / 'external.sock', stt_services.service_socket('fast'))
