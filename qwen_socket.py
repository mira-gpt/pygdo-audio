"""Client for the single, independently managed Qwen ASR daemon."""

import asyncio
import os
import struct
from pathlib import Path

from gdo.audio.stt import WhisperPCMBackend


def shared_qwen_socket():
    return Path(os.environ.get('MIRA_QWEN_SOCKET') or
                Path.home() / '.local/run/mira-qwen/stt.sock').expanduser()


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


def shared_qwen_backend(language):
    path = shared_qwen_socket()
    if not path.is_socket():
        raise RuntimeError('Shared Qwen daemon socket is missing.')
    return QwenSocketBackend(path, language)
