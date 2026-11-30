from gdo.base.Application import Application
from gdo.base.IPC import IPC
from gdo.base.Method import Method


class quiet(Method):
    def gdo_user_permission(self):
        return 'owner'

    def gdo_execute(self):
        args = ('audio.ipc_quiet', [])
        if Application.db().is_in_transaction():
            Application.defer_after_commit(IPC.send_to_dog, *args)
        else:
            IPC.send_to_dog(*args)
        return self.reply('audio_quiet_queued')
