"""PCM client for the Audio transcription services."""

import asyncio
import struct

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


class SharedQwenBackend:
    """Choose Audio's available shared endpoint for each speech turn."""

    def __init__(self, language):
        self.language = language

    async def transcribe(self, chunk):
        from gdo.audio.stt_services import probe_services

        _, path = await probe_services()
        if path is None:
            return ''
        return await QwenSocketBackend(path, self.language).transcribe(chunk)
