"""Adjust only this Dog's active PulseAudio speech streams."""

import asyncio
import json

from gdo.audio.SpeechPlayback import SpeechPlayback
from gdo.audio.session import audio_session_command

SPEECH_ID_PROPERTY = 'mira.speech.id'


async def pactl(session_user, *args):
    process = await asyncio.create_subprocess_exec(
        *audio_session_command(['pactl', *args], session_user),
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    try:
        output, _ = await asyncio.wait_for(process.communicate(), 2)
        return output if process.returncode == 0 else None
    finally:
        if process.returncode is None:
            try:
                process.kill()
            except ProcessLookupError:
                pass
            await process.wait()


async def set_live_speech_volume(volume: int, session_user: str | None):
    if not SpeechPlayback.is_playing():
        return
    output = await pactl(session_user, '--format=json', 'list', 'sink-inputs')
    if output is None:
        return
    streams = json.loads(output)
    for stream in streams:
        index = stream.get('index')
        speech_id = (stream.get('properties') or {}).get(SPEECH_ID_PROPERTY)
        if type(index) is int and index >= 0 and SpeechPlayback.has(speech_id):
            await pactl(session_user, 'set-sink-input-volume', str(index), str(volume))
