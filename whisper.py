from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from functools import lru_cache
from pathlib import Path
import re
from threading import Lock
from typing import Protocol

from gdo.audio.stt_profiles import QWEN_FAST_MODEL, WHISPER_MODELS, fast_qwen_model_path


class WhisperModel(Protocol):

    def transcribe(self, audio: str, language: str) -> dict:
        ...


ChatStreamEmitter = Callable[[str], Awaitable[None]]
WhisperModelLoader = Callable[[str], WhisperModel]

CALL_ID_PATTERN = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$')
LANGUAGE_PATTERN = re.compile(r'^[a-z]{2}$')


def load_whisper_model(model_name: str) -> WhisperModel:
    try:
        import whisper
    except ImportError as error:
        raise RuntimeError('Whisper is not installed.') from error
    return whisper.load_model(model_name)


def load_local_whisper(model_name: str = 'base') -> WhisperModel:
    if model_name not in WHISPER_MODELS:
        raise ValueError(f'Unsupported Whisper model: {model_name}')
    import whisper
    filename = 'large-v3-turbo' if model_name == 'turbo' else model_name
    path = Path.home() / '.cache' / 'whisper' / f'{filename}.pt'
    if not path.is_file():
        raise RuntimeError(f'Local Whisper {model_name} model is missing; no download was attempted.')
    return whisper.load_model(str(path), device='cpu')


_profile_lock = Lock()


@lru_cache(maxsize=1)
def _call_model(model_name: str) -> WhisperModel:
    if model_name == QWEN_FAST_MODEL:
        from gdo.audio.qwen_asr import load_qwen_model
        return load_qwen_model(fast_qwen_model_path())
    return load_local_whisper(model_name)


def transcribe_profile_clip(path: str, language: str, model_name: str) -> dict:
    # Whisper installs temporary decoder hooks; do not share a model across
    # simultaneous calls without serializing their inference.
    with _profile_lock:
        return _call_model(model_name).transcribe(path, language=language, fp16=False)


def render_chatstream(channel_id: int, call_id: str, sequence: int, language: str, text: str) -> str:
    if channel_id < 1:
        raise ValueError('Chat stream channel id must be positive.')
    if not CALL_ID_PATTERN.fullmatch(call_id):
        raise ValueError('Chat stream call id is invalid.')
    if sequence < 0:
        raise ValueError('Chat stream sequence must not be negative.')
    if not LANGUAGE_PATTERN.fullmatch(language):
        raise ValueError('Chat stream language must be an ISO 639-1 code.')
    return f'$chatstream {channel_id} --lang={language} --call={call_id} --seq={sequence} --status=final\n{text}'


async def transcribe_file(
    audio_file: str | Path,
    channel_id: int,
    call_id: str,
    sequence: int,
    emit: ChatStreamEmitter,
    language: str = 'de',
    model_name: str = 'base',
    model_loader: WhisperModelLoader = load_whisper_model,
    profile: str | None = None,
) -> str:
    path = Path(audio_file)
    if not path.is_file():
        raise ValueError('Audio file does not exist.')
    if profile:
        result = await asyncio.to_thread(transcribe_profile_clip, str(path), language, profile)
    else:
        model = await asyncio.to_thread(model_loader, model_name)
        result = await asyncio.to_thread(model.transcribe, str(path), language=language)
    text = result.get('text', '')
    if not isinstance(text, str):
        raise ValueError('Whisper did not return transcript text.')
    event = render_chatstream(channel_id, call_id, sequence, language, text.strip())
    await emit(event)
    return event
