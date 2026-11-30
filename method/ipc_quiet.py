from gdo.audio.PlaybackTasks import PlaybackTasks
from gdo.audio.method.ipc_say_chunk import ipc_say_chunk
from gdo.base.Application import Application
from gdo.base.Method import Method


class ipc_quiet(Method):
    @classmethod
    def gdo_trigger(cls):
        return ''

    async def gdo_execute(self):
        if Application.IS_DOG:
            ipc_say_chunk.buffer.pending.clear()
            events = getattr(Application, 'EVENTS', None)
            if events:
                await events.publish('audio_speech_flush')
            await PlaybackTasks.stop(speech_only=True)
        return self.empty()
