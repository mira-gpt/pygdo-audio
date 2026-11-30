"""Dog's client and process lifetime for the Rust/Qwen helper."""

import asyncio
import os
import signal
import struct
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from gdo.audio.stt import WhisperPCMBackend


class QwenSocketBackend:
    def __init__(self, socket_path, language):
        self.socket_path = socket_path
        self.language = language.encode('ascii')
        if len(self.language) != 2 or not self.language.isalpha() or not self.language.islower():
            raise ValueError('Qwen Rust requires a two-letter language code.')

    async def transcribe(self, chunk):
        if (chunk.pcm_format != WhisperPCMBackend.FORMAT or
                not 0 < len(chunk.data) <= 640_000 or len(chunk.data) % 2):
            raise ValueError('Qwen Rust requires up to 20 seconds of 16 kHz mono s16le.')
        async with asyncio.timeout(60):
            reader, writer = await asyncio.open_unix_connection(self.socket_path)
            try:
                writer.write(struct.pack('<2sI', self.language, len(chunk.data)) + chunk.data)
                await writer.drain()
                length, = struct.unpack('<I', await reader.readexactly(4))
                if length == 0xfffffffe:
                    return ''
                if length > 32 * 1024:
                    raise RuntimeError('The local Qwen worker failed to transcribe.')
                return (await reader.readexactly(length)).decode()
            finally:
                writer.close()


@asynccontextmanager
async def _process(*argv, worker_group=False, **kwargs):
    process = await asyncio.create_subprocess_exec(*argv, start_new_session=True, **kwargs)
    try:
        yield process
    finally:
        # The Python child can outlive its Rust parent.
        if worker_group or process.returncode is None:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        await process.wait()


@asynccontextmanager
async def qwen_socket_backend(language, model_path=None):
    source = Path(__file__).resolve().parent / 'experimental/qwen_socket.rs'
    with TemporaryDirectory(prefix='pygdo-stt-') as directory:
        binary, socket_path = (Path(directory) / name for name in ('qwen_socket', 'stt.sock'))
        backend = QwenSocketBackend(socket_path, language)
        try:
            async with _process('rustc', '--edition=2021', source, '-o', binary) as compiler:
                if await asyncio.wait_for(compiler.wait(), 30):
                    raise RuntimeError('Could not build the local Qwen Rust helper.')
        except FileNotFoundError as error:
            raise RuntimeError('Install rustc to use the qwen-rust backend.') from error

        worker = [sys.executable, '-m', 'gdo.audio.qwen_worker']
        if model_path:
            worker.extend(('--model', Path(model_path).expanduser().resolve()))
        async with _process(binary, socket_path, *worker, worker_group=True,
                            cwd=source.parents[3]) as helper:
            async with asyncio.timeout(90):
                while not socket_path.is_socket():
                    if helper.returncode is not None:
                        raise RuntimeError('The local Qwen worker could not start.')
                    await asyncio.sleep(.05)
            yield backend
