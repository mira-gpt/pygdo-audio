import json

from gdo.audio.mixxx_socket import MIXXX_COMMANDS, mixxx_request, socket_path
from gdo.audio.module_audio import module_audio
from gdo.base.Method import Method
from gdo.core.GDT_Enum import GDT_Enum


class mixxx(Method):
    @classmethod
    def gdo_trig(cls):
        return 'mixxx'

    def gdo_connectors(self):
        return 'tcp,bash'

    def gdo_needs_authentication(self):
        return True

    def gdo_user_permission(self):
        return 'owner'

    def gdo_parameters(self):
        return [GDT_Enum('command').choices(MIXXX_COMMANDS).not_null().initial('status').positional()]

    async def gdo_execute(self):
        try:
            configured = module_audio.instance().get_config_val('audio_mixxx_socket')
            response = await mixxx_request(self.param_val('command'), socket_path(configured))
        except (OSError, ValueError):
            return self.err('err_audio_mixxx_unavailable')
        return self.gdt_string()('reply').val(json.dumps(response, ensure_ascii=True, separators=(',', ':')))
