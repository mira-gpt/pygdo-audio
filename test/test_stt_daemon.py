import asyncio
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

from gdo.audio.pcm import PCMChunk
from gdo.audio.qwen_socket import QwenSocketBackend
from gdo.audio.stt import WhisperPCMBackend
from gdo.audio.stt_daemon import serve
from gdo.audio.stt_services import inspect_socket


WORKER = """
import struct, sys, time
i, o = sys.stdin.buffer, sys.stdout.buffer
o.write(b'STT\\n')
o.flush()
while header := i.read(6):
    lang, size = struct.unpack('<2sI', header)
    if i.read(size) == b'xx':
        sys.exit(1)
    time.sleep(.15)
    o.write(struct.pack('<I', len(lang)) + lang)
    o.flush()
"""


class DaemonTest(unittest.IsolatedAsyncioTestCase):
    async def test_real_socket_readiness_busy_reply_and_worker_failure(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'stt.sock'
            self.assertEqual('unavailable', (await inspect_socket(path))['state'])
            command = [sys.executable, '-u', '-c', WORKER]
            task = asyncio.create_task(serve(path, command))
            try:
                await self.wait_state(path, 'ready')
                self.assertEqual(0o600, path.stat().st_mode & 0o777)
                self.assertIsNone((await inspect_socket(path))['last_success'])
                with self.assertRaises(OSError):
                    await serve(path, command)
                backend = QwenSocketBackend(path, 'de')
                chunk = PCMChunk(WhisperPCMBackend.FORMAT, 0, b'\x00' * 320)
                first = asyncio.create_task(backend.transcribe(chunk))
                busy = await self.wait_state(path, 'busy')
                self.assertEqual(0, busy['queued'])
                self.assertEqual('', await backend.transcribe(chunk))
                self.assertEqual('de', await first)
                self.assertIsNotNone((await inspect_socket(path))['last_success'])
                with self.assertRaises((RuntimeError, EOFError, OSError)):
                    await backend.transcribe(PCMChunk(WhisperPCMBackend.FORMAT, 1, b'xx'))
                with self.assertRaisesRegex(RuntimeError, 'worker exited'):
                    await asyncio.wait_for(task, 2)
                self.assertFalse(path.exists())
            finally:
                if not task.done():
                    task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    async def wait_state(self, path, state):
        async with asyncio.timeout(2):
            while True:
                report = await inspect_socket(path)
                if report['state'] == state:
                    return report
                await asyncio.sleep(.01)
