from pathlib import Path


QWEN_FAST_MODEL = 'qwen-0.6b'

WHISPER_MODELS = {
    'tiny': 'Whisper tiny',
    'base': 'Whisper base',
    'small': 'Whisper small',
    'medium': 'Whisper medium',
    'turbo': 'Whisper large-v3-turbo',
}
PROFILE_MODELS = {**WHISPER_MODELS, QWEN_FAST_MODEL: 'Qwen3-ASR 0.6B'}

PROFILE_DEFAULTS = {'fast': QWEN_FAST_MODEL, 'accurate': 'small'}
STT_BACKENDS = {
    'whisper': 'Whisper base',
    'fast': 'Fast profile',
    'accurate': 'Accurate profile',
    'qwen': 'Qwen3-ASR',
    'qwen-rust': 'Qwen3-ASR (Rust socket)',
    'auto': 'Qwen3-ASR (Whisper fallback)',
}


def profile_model(backend, get_setting):
    if backend not in PROFILE_DEFAULTS:
        return None
    return get_setting(f'audio_stt_{backend}') or PROFILE_DEFAULTS[backend]


def fast_qwen_model_path():
    return Path.home() / 'models' / 'Qwen3-ASR-0.6B-transformers'
