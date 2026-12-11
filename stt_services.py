"""The two Audio-owned speech recognition services shared by clients."""
import asyncio
import json
import os
from pathlib import Path

from gdo.audio.qwen_asr import default_model_path
from gdo.audio.stt_profiles import fast_qwen_model_path

PROFILES = ('fast', 'slow')
USABLE = {'ready', 'busy', 'listening'}


def service_socket(profile):
    if profile not in PROFILES:
        raise ValueError('Unknown Audio transcription service.')
    override = os.environ.get(f'MIRA_STT_{profile.upper()}_SOCKET')
    if profile == 'fast' and not override:
        override = os.environ.get('MIRA_QWEN_SOCKET')  # former shared endpoint override
    if override:
        return Path(override).expanduser()
    runtime = Path(os.environ.get('XDG_RUNTIME_DIR') or f'/run/user/{os.getuid()}')
    if not runtime.is_dir():
        runtime = Path.home() / '.local' / 'run'
    return runtime / f'pygdo-stt-{profile}' / 'stt.sock'


def service_model(profile):
    if profile == 'fast':
        return fast_qwen_model_path()
    if profile == 'slow':
        return default_model_path()
    raise ValueError('Unknown Audio transcription service.')


async def inspect_socket(path):
    try:
        async with asyncio.timeout(1):
            reader, writer = await asyncio.open_unix_connection(path, limit=1024)
            try:
                # The supervised service answers with JSON. The legacy Qwen
                # socket rejects this header (no inference) or reports busy.
                writer.write(b'STAT?\n')
                await writer.drain()
                header = await reader.readexactly(4)
                if header == b'\xff\xff\xff\xff':
                    return {'state': 'listening'}
                if header == b'\xfe\xff\xff\xff':
                    return {'state': 'busy'}
                report = json.loads(header + await reader.readline())
                if isinstance(report, dict) and report.get('state') in ('loading', 'ready', 'busy', 'failed'):
                    return report
            finally:
                writer.close()
    except (OSError, EOFError, ValueError):
        pass
    return {'state': 'unavailable'}


async def probe_socket(path):
    return (await inspect_socket(path))['state']


async def probe_services():
    paths = {profile: service_socket(profile) for profile in PROFILES}
    distinct = list(dict.fromkeys(paths.values()))
    states = dict(zip(distinct, await asyncio.gather(*(probe_socket(path) for path in distinct))))
    report = {name: states[path] for name, path in paths.items()}
    chosen = next((profile for profile in PROFILES if report[profile] in USABLE), None)
    return report, paths[chosen] if chosen else None


async def service_backend(profile, language):
    from gdo.audio.qwen_socket import QwenSocketBackend
    path = service_socket(profile)
    if await probe_socket(path) not in USABLE:
        raise RuntimeError(f'Audio {profile} transcription service is not ready.')
    return QwenSocketBackend(path, language)
