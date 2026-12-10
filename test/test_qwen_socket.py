import asyncio
import struct
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

from gdo.audio.microphone import run_microphone
from gdo.audio.pcm import PCMChunk
from gdo.audio.qwen_socket import QwenSocketBackend
from gdo.audio.stt import WhisperPCMBackend


class QwenSocketTest(IsolatedAsyncioTestCase):
    async def test_pcm_round_trip_and_worker_errors(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'test.sock'
            data = b'\x01\x00' * 10
            requests = []
            payload = '안녕'.encode()
            responses = iter((struct.pack('<I', len(payload)) + payload,
                              struct.pack('<I', 0xfffffffe), struct.pack('<I', 0xffffffff)))

            async def respond(reader, writer):
                try:
                    requests.append(await reader.readexactly(6 + len(data)))
                    writer.write(next(responses))
                    await writer.drain()
                finally:
                    writer.close()
                    await writer.wait_closed()

            async with await asyncio.start_unix_server(respond, path):
                backend = QwenSocketBackend(path, 'ko')
                chunk = PCMChunk(WhisperPCMBackend.FORMAT, 0, data)
                self.assertEqual(await backend.transcribe(chunk), '안녕')
                self.assertEqual(await backend.transcribe(chunk), '')
                with self.assertRaisesRegex(RuntimeError, 'failed to transcribe'):
                    await backend.transcribe(chunk)
            self.assertEqual(requests, [struct.pack('<2sI', b'ko', len(data)) + data] * 3)

    async def test_capture_attaches_without_loading_a_model(self):
        operator, channel, backend = Mock(), Mock(), Mock()
        for choice, profile in (('fast', 'fast'), ('slow', 'slow'), ('accurate', 'slow'), ('qwen-rust', 'fast')):
            with (
                self.subTest(choice=choice),
                patch('gdo.audio.microphone.Application.EVENTS',
                      Mock(_subscribers={'audio_chatstream': [Mock()]}), create=True),
                patch('gdo.audio.stt_services.service_backend', new_callable=AsyncMock, return_value=backend) as attach,
                patch('gdo.audio.microphone._capture_microphone', new_callable=AsyncMock) as capture,
                patch('gdo.audio.microphone.load_stt_model') as local_model,
            ):
                await run_microphone(operator, channel, 'mira', backend_name=choice, model_path='/model')
            attach.assert_awaited_once_with(profile, 'en')
            capture.assert_awaited_once_with(operator, channel, 'mira', 'en', 4, profile, backend)
            local_model.assert_not_called()
