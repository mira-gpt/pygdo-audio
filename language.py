VOICES = {'en': 'en-us+f3', 'de': 'de+f3', 'ko': 'ko', 'vi': 'vi', 'ja': 'ja', 'sq': 'sq', 'ru': 'ru', 'ar': 'ar', 'sv': 'sv', 'fr': 'fr', 'pl': 'pl', 'it': 'it'}
LANGUAGES = {'en': 'English', 'de': 'Deutsch', 'ko': '한국어', 'vi': 'Tiếng Việt', 'ja': '日本語', 'sq': 'Shqip', 'ru': 'Русский', 'ar': 'العربية', 'sv': 'Svenska', 'fr': 'Français', 'pl': 'Polski', 'it': 'Italiano'}

COMMIT_PHRASES = {
    'en': 'a commit',
    'de': 'ein Commit',
    'ko': '커밋 하나',
    'vi': 'một commit',
    'ja': 'コミット一件',
    'sq': 'një komit',
    'ru': 'один коммит',
    'ar': 'تثبيت في غِت',
    'sv': 'en commit',
    'fr': 'un commit',
    'pl': 'jeden komit',
    'it': 'un commit',
}


def whisper_languages():
    """Return the language codes supported by the installed Whisper version."""
    from whisper.tokenizer import LANGUAGES as supported
    return supported


def speech_language(method, explicit=None):
    """Explicit choice, user preference, channel, server, then English."""
    if explicit:
        return explicit
    for name in ('_env_user', '_env_channel', '_env_server'):
        entity = getattr(method, name, None)
        if entity:
            language = entity.get_lang_iso()
            if language:
                return language
    return 'en'


