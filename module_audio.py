from __future__ import annotations

from gdo.base.GDO_Module import GDO_Module
from gdo.base.GDO import GDO
from gdo.base.GDT import GDT
from gdo.audio.stt_profiles import DEFAULT_STT_BACKEND, PROFILE_DEFAULTS, PROFILE_MODELS, STT_BACKENDS
from gdo.core.GDT_String import GDT_String
from gdo.core.GDT_User import GDT_User
from gdo.core.GDT_Bool import GDT_Bool
from gdo.core.GDT_Enum import GDT_Enum
from gdo.core.GDT_Path import GDT_Path
from gdo.core.GDT_UInt import GDT_UInt
from gdo.core.GDT_Percent import GDT_Percent

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from gdo.ui.GDT_Page import GDT_Page


class module_audio(GDO_Module):
    gdo_compact_text_help = True

    def gdo_classes(self) -> list[type[GDO]]:
        return []

    async def gdo_install(self):
        pass

    def gdo_module_config(self) -> list[GDT]:
        return [
            GDT_String('audio_output_device').maxlen(255).tooltip('tt_audio_output_device'),
            GDT_String('audio_mixxx_socket').maxlen(255).tooltip('tt_audio_mixxx_socket'),
            GDT_String('audio_furnace_control_dir').maxlen(512).tooltip('tt_audio_furnace_control_dir'),
            GDT_String('audio_sid_control_dir').maxlen(512).tooltip('tt_audio_sid_control_dir'),
            GDT_UInt('audio_dj_control_gid').max(4294967294).tooltip('tt_audio_dj_control_gid'),
            GDT_String('audio_jc303_pattern_dir').maxlen(512).tooltip('tt_audio_jc303_pattern_dir'),
            GDT_String('audio_output_session_user').ascii().maxlen(32).tooltip('tt_audio_output_session_user'),
            GDT_Percent('audio_speech_volume').label('cfg_audio_speech_volume').min(0).max(100).not_null().initial('80').tooltip('tt_audio_speech_volume'),
            GDT_Bool('audio_announce_songs').not_null().initial('0').tooltip('tt_audio_announce_songs'),
            GDT_Enum('audio_tts_backend').choices({'espeak': 'eSpeak NG', 'piper': 'Piper'}).not_null().initial('espeak').tooltip('tt_audio_tts_backend'),
            GDT_String('audio_piper_binary').maxlen(512).tooltip('tt_audio_piper_binary'),
            GDT_String('audio_piper_model_de').maxlen(512).tooltip('tt_audio_piper_model_de'),
            GDT_String('audio_piper_model_en').maxlen(512).tooltip('tt_audio_piper_model_en'),
            GDT_String('audio_piper_model_ko').maxlen(512).tooltip('tt_audio_piper_model_ko'),
            GDT_String('audio_piper_model_vi').maxlen(512).tooltip('tt_audio_piper_model_vi'),
            GDT_String('audio_piper_model_ja').maxlen(512).tooltip('tt_audio_piper_model_ja'),
            GDT_String('audio_piper_model_sq').maxlen(512).tooltip('tt_audio_piper_model_sq'),
            GDT_String('audio_piper_model_ru').maxlen(512).tooltip('tt_audio_piper_model_ru'),
            GDT_String('audio_piper_model_ar').maxlen(512).tooltip('tt_audio_piper_model_ar'),
            GDT_String('audio_piper_model_sv').maxlen(512).tooltip('tt_audio_piper_model_sv'),
            GDT_String('audio_piper_model_fr').maxlen(512).tooltip('tt_audio_piper_model_fr'),
            GDT_String('audio_piper_model_pl').maxlen(512).tooltip('tt_audio_piper_model_pl'),
            GDT_String('audio_piper_model_it').maxlen(512).tooltip('tt_audio_piper_model_it'),
            GDT_User('audio_operator').tooltip('tt_audio_operator'),
            GDT_Bool('audio_microphone').not_null().initial('0').tooltip('tt_audio_microphone'),
            GDT_Enum('audio_stt_backend').choices(STT_BACKENDS).not_null().initial(DEFAULT_STT_BACKEND).tooltip('tt_audio_stt_backend'),
            *(GDT_Enum(f'audio_stt_{profile}').choices(PROFILE_MODELS).not_null()
              .initial(model).tooltip(f'tt_audio_stt_{profile}') for profile, model in PROFILE_DEFAULTS.items()),
            GDT_Path('audio_qwen_model_path').tooltip('tt_audio_qwen_model_path'),
            GDT_String('audio_microphone_session_user').ascii().maxlen(32).tooltip('tt_audio_microphone_session_user'),
            GDT_String('audio_microphone_language').ascii().minlen(2).maxlen(3).pattern(r'^[a-z]{2,3}$').not_null().initial('en').tooltip('tt_audio_language'),
            GDT_UInt('audio_transcript_min_letters').min(0).max(50).not_null().initial('4').tooltip('tt_audio_transcript_min_letters'),
        ]

    def cfg_output_device(self) -> str | None:
        return self.get_config_val('audio_output_device') or None

    def cfg_audio_operator(self):
        return self.get_config_value('audio_operator')

    def gdo_user_config(self) -> list[GDT]:
        return []

    def gdo_user_settings(self) -> list[GDT]:
        return []

    def gdo_init(self):
        from gdo.audio.microphone import MicrophoneController
        from gdo.audio.meter_only import MeterOnly
        from gdo.audio.mic_gain import MicGainMonitor
        self.microphone = MicrophoneController(self)
        self.meter_only = MeterOnly(self)
        self.mic_gain_monitor = MicGainMonitor(self)

    def gdo_subscribe_events(self):
        from gdo.base.Application import Application
        Application.EVENTS.add_timer_async(2, self.microphone_timer, Application.EVENTS.FOREVER)
        Application.EVENTS.subscribe('dog_started', self.on_dog_started)
        Application.EVENTS.subscribe('module_audio_audio_speech_volume_changed', self.on_speech_volume_changed)

    async def on_dog_started(self):
        import asyncio
        from gdo.base.Application import Application
        from gdo.audio.stt_startup import ensure_services

        if Application.IS_DOG and not (getattr(self, '_stt_startup', None) and not self._stt_startup.done()):
            self._stt_startup = asyncio.create_task(ensure_services(), name='audio-stt-startup')

    async def on_speech_volume_changed(self, _module, field):
        from gdo.base.Application import Application
        if not Application.IS_DOG:
            return
        from gdo.audio.live_speech_volume import set_live_speech_volume
        from gdo.audio.method.ipc_say import speech_volume
        from gdo.base.Logger import Logger
        try:
            await set_live_speech_volume(speech_volume(field.get_val()),
                                         self.get_config_val('audio_output_session_user') or None)
        except (OSError, ValueError, TimeoutError) as error:
            Logger.warning(f'Could not adjust active Mira speech volume: {type(error).__name__}')

    async def microphone_timer(self):
        await self.microphone.reconcile()
        if self.microphone.is_running_dog():
            await self.mic_gain_monitor.reconcile()

    def gdo_load_scripts(self, page: 'GDT_Page'):
        self.add_js('js/pygdo-audio.js')
        self.add_css('css/pygdo-audio.css')
