# pygdo-audio

A generic audio connector for the [PyGDO](https://github.com/gizmore/pygdo)
MTTV framework.

`pygdo-audio` treats an audio server as one deliberate audio route: it has one
active input and one active output. A route may represent physical hardware,
a PipeWire/PulseAudio virtual device, or a future telephony bridge.

## Model

Each configured `audio` server owns exactly these two endpoints:

```text
audio server
├─ input   source, such as a physical microphone
└─ output  target, such as speakers or a virtual microphone
```

An output can be a normal speaker sink, but it can also be a virtual sink
whose monitor is exposed to another application as a microphone. This lets
the same model support shared radio playback now and call/voice routing later.

An ordinary physical microphone is an input. It is not itself a speaker
output; a virtual audio device provides the loopback when that is needed.

The `audio_output_device` module setting names an explicit output sink for a
speech/effect output. An empty setting disables device output. Per-server
endpoint selection and a full programmable mixer remain planned.

## Install and test a virtual microphone (Linux)

Work in the intended PyGDO instance and desktop user's audio session; commands
below are examples, not automatic system changes. `provide` fetches modules;
installation is separate. Confirm the provider URLs and checked-out branches:
the tested audio code is `mira-gpt/pygdo-audio` branch `feature/pcm-io`, not
necessarily the branch selected by the local provider catalog. Do not switch
branches in a dirty checkout. On an isolated Test Dog configuration, for example:

```sh
./gdo_adm.sh provide audio,video
git -C gdo/audio status -sb
git -C gdo/audio log -1 --oneline
# Select feature/pcm-io only in a clean, intentionally isolated checkout.
python3 gdoadm.py --config protected/pygdo_tes.toml install audio
python3 gdoadm.py --config protected/pygdo_tes.toml install video
```

Use the normal installation workflow and configuration for other instances;
never install into production by accident. Install the Python dependencies in
the Dog interpreter from `gdo/audio/requirements.txt`; system FFmpeg,
`paplay` (PulseAudio utilities), and `espeak-ng` or configured Piper/model
files are separate. Local Whisper requires its own model and resources.

For offline clip tests on Mogwai, select the model per run with `whisper-cli -m`.
Use `ggml-base.bin` for the baseline or `ggml-large-v3-turbo-q5_0.bin` for an
optional Turbo comparison, both under `/opt/whisper.cpp/models/`:

```sh
whisper-cli -m /opt/whisper.cpp/models/ggml-large-v3-turbo-q5_0.bin -l de -f clip.wav
```

This selects only the model for that command, not the live microphone or SIP backend.

PipeWire's PulseAudio server or PulseAudio must be running in the desktop
user's session. First inspect devices and existing modules; don't duplicate
them, change the system default, or run `pactl` in the wrong Unix user's session:

```sh
pactl info
pactl list short sinks
pactl list short sources
pactl list short modules
```

For a temporary, isolated test, **only if these names don't already exist**:

```sh
pactl load-module module-null-sink sink_name=mira_stream sink_properties=device.description=Mira_Stream
pactl load-module module-remap-source master=mira_stream.monitor source_name=mira_virtual_mic source_properties=device.description=Mira_Virtual_Microphone
pactl list short sinks
pactl list short sources
```

Record the returned module IDs. These modules are session-scoped and may need
recreation after logout/restart; configure persistence separately for the audio
server in use. To remove only modules you created for this test, unload the
remap source first, then its sink with `pactl unload-module <module-id>`; do
not unload other users' modules. See [PipeWire's PulseAudio module docs](https://pipewire.pages.freedesktop.org/pipewire/page_pulse_modules.html).

Set Test Dog's `audio_output_device` to the **sink name** `mira_stream`
(not the microphone source), using its admin configuration, then queue a
short test:

```sh
pygdotest '$admin.conf audio audio_output_device mira_stream'
pygdotest '$spk --lang=en Test from Mira'
```

Select `Mira_Virtual_Microphone` in the receiving application's input settings
and use its own meter or a consenting listener to verify audio. A queued
response does not prove it was heard. This simple path routes generated audio;
it does **not** automatically add a physical microphone or system audio, nor
provide echo cancellation. Avoid routing the virtual sink's monitor back to
itself. Add monitoring/mixing only deliberately, and obtain participant consent
before recording or broadcasting. Stop or disable destinations when finished.

## Mixer (TODO)

A mixer combines selected sources, such as a microphone, video audio, and
`$audio.play <url>`, into a chosen output device. Multiple playback sources
can run together; each has an ID and can be stopped with `$audio.stop <id>`.
For SIP, a call's send mix must exclude that caller's own audio.

The stream mix includes selected video audio, effects, and the microphone. A
separate speaker mix excludes the microphone to avoid feedback. System output
can optionally be captured as a source;
the mixer's own output must be excluded to prevent a feedback loop. Callers'
audio must not be fed back to them; including it in a public stream requires
their consent. System-output routing into the mixer is TODO.

## PCM interface

`$audio.meter 1` starts an explicit microphone-level monitor without speech
recognition, recording, or chatstream events; `$audio.meter 0` stops it. It
requires the transcription listener to be off and captures the default input
only to calculate the live level. This does not confirm that a call participant
hears you; check the communication application's input and mute settings.

Other modules in the same Dog process can call `MicrophoneMeter.features()`
for `status`, normalized RMS `gain` and dominant `frequency_hz` (or `None`
for silence). Values expire after two seconds. This measures the selected
microphone input, not the system/music output; it does not start capture.

Plugins in the same Dog process can call `SpeechPlayback.is_playing()` from
`gdo.audio.SpeechPlayback` to check whether at least one `$spk` playback is
active. It excludes synthesis and unrelated audio; the existing
`audio_speech_start` and `audio_speech_end` events also identify each playback.

`PCMRoute` is the generic, device-independent boundary for raw PCM. It owns a
single fixed `PCMFormat` and two bounded queues:

```text
capture adapter -> feed_input() -> read_input() -> STT or other consumer
TTS or other producer -> write_output() -> read_output() -> playback adapter
```

`PCMFormat` defines sample rate, channel count, and sample width in bytes.
`PCMChunk` contains complete PCM frames, its format, and a sequence number.
These fields use strict integer and bytes types. A route permits one waiting
reader for input and one for output, so close can reliably wake each direction.
The route does not transcode, open an audio device, retain audio after it is
read, or create a network connection. A platform adapter owns those actions.

## Whisper file helper

`$audio.record start` queues an explicit private recording from the existing
microphone listener. `$audio.record stop`, or a recognized standalone “stop”
or “stopp”, ends it; it also ends after 30 seconds or if the listener stops.
WAV files are saved in a private temporary directory, not automatically shared.
Speech recognition can miss the spoken stop; use the manual command as backup.
A queued response does not confirm recording started. Only record with the
consent of everyone whose voice may be captured.

`transcribe_file()` transcribes one existing audio file with local Whisper and
passes one final event to an explicit async emitter:

```text
$chatstream <channel-id> --lang=de --call=<call-id> --seq=<number> --status=final
<transcript>
```

It loads Whisper only when called. The helper does not start a listener,
select an audio device, record audio, or send the event on its own. The caller
chooses the emitter that forwards the event into PyGDO.

## Local Qwen transcription

From the PyGDO checkout, use a Python environment with PyTorch, NumPy and
Transformers 5.13 or later, plus `ffmpeg` on PATH:

```sh
python -m pip install -r gdo/audio/requirements-qwen.txt
python -m gdo.audio.qwen_asr /path/to/clip.wav --language auto --show-language --threads 2
```

The command uses local Qwen3-ASR weights in
`~/models/Qwen3-ASR-1.7B-hf` by default (`--model` overrides the directory).
It prints the transcript without starting the microphone or sending chat
messages. `--language de` forces German; `auto` reports one language label
per clip and does not identify speakers.

### Audio transcription services: Fast and Slow

Audio provides two shared, supervised services. Fast defaults to Qwen3-ASR
0.6B (`~/models/Qwen3-ASR-0.6B-transformers`); Slow defaults to Qwen3-ASR
1.7B (`~/models/Qwen3-ASR-1.7B-hf`). SIP uses Fast when available and falls
back to Slow. It does not run a separate transcription service.

On Dog startup Audio checks both sockets and starts missing supervisors in
the background, under Dog's Unix account, without capturing any audio.
It leaves live/listening/loading endpoints alone and logs startup failures.
Set `PYGDO_STT_PYTHON` to the model environment's Python if needed; the
launcher otherwise uses `~/.local/venvs/pygdo-qwen-asr/bin/python` if present
or falls back to Dog's Python. A headless host without a runtime directory
uses `~/.local/run/pygdo-stt-<profile>/`, with a private `startup.log` per profile.

To supervise them independently, install Audio's `systemd/pygdo-stt@.service`
as a user unit and start the
`pygdo-stt@fast.service` and `pygdo-stt@slow.service` instances. Run these
under the same account as Dog. Set `PYTHONPATH` to the PyGDO root and
`PYGDO_STT_PYTHON` to the model environment's Python in
`~/.config/pygdo/stt-fast.env` and `stt-slow.env` if needed. Either file can
override its local model through `MIRA_QWEN_ASR_MODEL`. When migrating,
retire the old SIP and shared Qwen launchers instead of running them alongside
Fast and Slow. The two sockets are under
`$XDG_RUNTIME_DIR/pygdo-stt-<profile>/stt.sock`; clients can override them
with `MIRA_STT_FAST_SOCKET` or `MIRA_STT_SLOW_SOCKET`.

Use `$stt fast` (the default) or `$stt slow` for the microphone.
`accurate` and `qwen-rust` remain aliases for Slow and Fast respectively.
Explicit legacy local engine settings (`whisper`, `qwen`, `auto`) are still
available. Toggle capture separately with `$transcribe 0|1`. The optional
`stt.status` command reports both services. SIP does not launch a model
service as a side effect of connecting.

Each service accepts one inference request at a time (up to 20 seconds of
16 kHz mono s16le PCM). It refuses concurrent requests instead of queuing old
audio and stores neither audio nor transcripts. Status probes send no audio.

## Planned commands

`$audio.jingle v8` queues `jingles/v8.mp3` for playback on the configured
output sink. Jingle files are local and ignored by Git. FFmpeg and access to
the output's audio session are required.
`$audio.jingle hah` plays the short “Hah!” clip bundled with the Video module.
`$audio.say <text>` queues local speech using espeak-ng and the same sink.
The short trigger is `$spk <text>`.
One request accepts up to 4096 UTF-8 bytes. Long requests are transferred in
bounded IPC pieces, reassembled, and spoken in order in shorter segments using
the same selected language. A queued response does not confirm playback.

The owner-only `$audio.quiet` stops current speech and clears
queued speech, including live Thoughts and Read Along. It does not mute
future speech, change the microphone, or stop music and jingles.

Create one normal PyGDO audio connector server per independent input/output
pair:

```text
$add_server audio1 audio
```

Register devices for that server:

```text
$audio.add.device.in  usb-Microphone
$audio.add.device.out speakers
$audio.add.device.out virtual-mic
```

The short commands select an already registered device or explicitly disable
the endpoint:

```text
$audio.in  usb-Microphone
$audio.in  off

$audio.out speakers
$audio.out virtual-mic
$audio.out off
```

Only registered devices may be selected. Setting an input or output replaces
the active endpoint for that side of the current audio server.

## Safety boundaries

- Nothing plays through a speaker or virtual microphone unless explicitly
  started.
- Microphone capture is always explicit and can be disabled with
  `$audio.in off`.
- The first version does not implement phone calls, automatic recording, or
  automatic speech analysis.
- Playback and future analysis should use a bounded, named route rather than
  an implicit system-default device.

## Scope for the first version

1. Register and select input/output devices for an audio server.
2. Report the active route and its process state.
3. Start and stop an explicitly requested URL/file playback route.
4. Keep the backend implementation compatible with PipeWire/PulseAudio and
   `ffmpeg` without assuming a desktop audio session exists.

Telephony, mixing, microphone forwarding and transcription are separate
consumers of the same PCM boundary.

## Streaming speech-to-text

A consumer passes a `PCMRoute` input to an STT stream and receives ordered
transcript events with a stream ID, audio sequence and `partial` or `final`
status. Backends are replaceable; local Whisper initially produces final
chunks, not live partial words. Audio remains in memory and is not recorded by
the STT stream. Capture and delivery are separate, explicit choices.
The bounded PCM input queue rejects excess chunks with `QueueFull`; sequence gaps are reported
as `missing_chunks`, including an empty event when a gap precedes silence.
Whisper expects mono 16 kHz signed 16-bit little-endian PCM and an explicitly
loaded model. Closing the route drains queued input and ends the stream.
`capture_pulse()` supplies this PCM from an explicitly selected local source;
it starts only when called, reports dropped chunks, and stops on cancellation.
The caller owns the route and is responsible for closing it after capture.

`audio_microphone` defaults to `0`. When set to `1` with an `audio_operator`,
Dog continuously transcribes the default microphone with local Whisper and
sends speech to the operator's Bash channel as `$chatstream` events. Speech
turns are grouped around pauses. Quiet audio is suppressed; a threshold can
also miss very quiet speech. `audio_transcript_min_letters` defaults to four;
shorter fragments, including words such as "ja", are not sent. The
operator is attribution, not speaker verification: anyone near the microphone
may be interpreted as that user. The listener needs the cached Whisper base
model and access to the desktop audio session. Setting `audio_microphone` to
`0` stops capture; no raw audio is stored.
`$audio.microphone 0` disables it; `$audio.microphone 1` enables it. The
optional `audio_microphone_session_user` selects another Unix user's audio
session and requires appropriate non-interactive sudo permission.
SIP continues to use its own connector and call identities.

## Discussion

The running Dog publishes `audio_mic_enabled` or `audio_mic_disabled` on the
first known state and on changes of the default microphone source or its mute/
gain state. Disabled means the audio server reports mute or zero gain on all
channels; silence is not treated as mute. Unknown or unavailable source state
emits neither event. These events do not start capture or transcription and do
not detect hardware mute switches that the audio server does not report.

### ALs → ALs

On Mogwai, live Dog runs as `mira` while the desktop PipeWire session runs as
`gizmore`. The `audio_output_session_user` setting selects the desktop account
for speech and jingle playback; cross-user playback requires non-interactive
sudo permission. On 2026-11-07, live Dog used `gizmore` with the analog sink
`alsa_output.pci-0000_04_00.6.analog-stereo`, and Gizmore confirmed hearing a
speech test. `alsa_output.usb-SteelSeries_Arctis_Nova_7-00.analog-stereo`
is the headset output, not those speakers. Inspect the current devices before
changing routing; names and hardware can change.

The previous direct socket approach depended on ACLs under `/run/user/1000`;
the Pulse directory's ACL mask was reset, making the entry ineffective. Do not
assume a successful initial permission test remains valid. Session-user output
is implemented for speech and jingles; other playback paths must be checked
separately. The microphone session user and the output session user are
independent. A queued command is not proof of audible playback. Route audio
and microphone inputs deliberately to avoid feedback and unintended broadcast.

### ALs → Humans

Mira's text-to-speech should consistently use her voice across audio, video,
and future SIP integrations. The current local voice prototype uses
`espeak-ng` by default; the optional `piper` backend uses separately configured
Piper executable and language-specific ONNX model paths. Other speech paths
are not yet unified (TODO). Piper and each voice have their own licensing;
verify the selected model before distribution.

Installations that previously selected `edge` now use local eSpeak NG.
Swedish (`sv`) speech can use `audio_piper_model_sv`; the official
`sv_SE-nst-medium` voice model card identifies Swedish and lists its dataset as
CC0: https://huggingface.co/rhasspy/piper-voices/tree/main/sv/sv_SE/nst/medium.
Polish (`pl`) speech can use `audio_piper_model_pl`; install the ONNX
model and its adjacent `.onnx.json` from the
[Polish Piper voice](https://huggingface.co/rhasspy/piper-voices/tree/3ec800dafed75d43bbca3a82f2e67acddbcaf9ac/pl/pl_PL/darkman/medium).
Italian (`it`) can use `audio_piper_model_it` with the ONNX model and its
adjacent JSON from the [Paola Piper voice](https://huggingface.co/rhasspy/piper-voices/tree/7e394cbe8861b97c4b4bccbae60f2ce57dcd916f/it/it_IT/paola/medium).

Set `audio_output_device` to the intended PulseAudio/PipeWire sink, then use:

```sh
pygdotest '$spk "Hello from Mira!"'
```

This queues speech to Test Dog, which needs paplay, the selected speech backend,
and access to
the sink's audio session. Queued does not mean playback succeeded.
`$audio.stop` queues cancellation of GDO-owned speech, readalong, jingles,
remixes/SID playback and video-zap audio. It does not stop unrelated desktop
audio, microphone capture, or the visual video effect. A queued reply does not
confirm that all playback has already stopped.
`$audio.language de` selects German microphone transcription; `en`, `ko`, `vi`,
`ja`, `sq`, `ru`, `ar`, `sv`, `fr`, `pl`, and `it` select English, Korean,
Vietnamese, Japanese, Albanian, Russian, Arabic, Swedish, French, Polish, and Italian. The local Whisper
`base` model is multilingual; recognition quality depends on the language and
audio. This microphone setting is module-wide and defaults to English.

The code default for text-to-speech is eSpeak NG. On Mogwai's Test Dog, the
configuration inspected on 2026-11-07 selects **Piper**, with existing English
and German model files. On 2026-11-07, Korean `kss`, Vietnamese `vais1000`,
Japanese `hi_fi_captain`, and Albanian `edon` models were configured under
`files_tes/piper_voices/`. Their individual model-card and dataset licences
must be checked for the intended use: the Korean and Japanese datasets are
CC BY-NC-SA 4.0; the Vietnamese dataset is CC BY 4.0 and the Albanian dataset
is CC0. Generated test files were checked locally, not live playback. Japanese
also requires `pyopenjtalk`; the current test Piper installation is under `/tmp`
and is not durable across cleanup or reboot. Russian `ru_RU-denis-medium` is
configured for Test Dog under `files_tes/piper_voices/`; its model card lists
the voice dataset as CC0. Russian synthesis was checked locally, not as live
playback. Check all model and dataset rights for the intended use. eSpeak NG voices for the previous six codes
are installed locally, but switching backends changes the voice for the whole
module. Do not silently switch the live setup. For
speech, pass the routed chat event's language explicitly, for example
`pygdotest '$spk --lang=de "Hallo!"'`; otherwise the calling GDO channel's
language is used. Select destinations carefully before
speaking in a shared stream or call.

Use `$mic --lang=de 1` to request continuous Whisper microphone transcription,
or `$mic 0` to disable it; without `--lang`, enabling uses the caller's language,
falling back to the saved language if none is available. Disabling without an
override leaves the language unchanged. Supported
codes come from the installed Whisper version. The configured audio operator and
microphone session still apply. Anyone near the selected microphone can be
transcribed; a successful command requests a change but does not prove capture
or recognition is working. The microphone level meter is a separate feature.

## Local Mixxx control

For the live setup with Mixxx, JC-303 and Furnace, see the [DJ setup guide](DJSETUP.md).

`$mixxx status` and `$mixxx ping` are read-only commands for authenticated
owners on TCP and Bash. Start the compatible Mixxx build with
`MIXXX_LOCAL_SOCKET="$XDG_RUNTIME_DIR/mixxx.sock"` under the same Unix user
as Dog. Set `audio_mixxx_socket` if Dog should use a different absolute path.
Existing TCP authentication applies; Mixxx itself listens only on a private
Unix socket. For push events, connect directly to that socket and send
`watch` followed by Enter.

With `mira_music_events_enabled` set, Dog also listens on `watch_visuals`,
independently of the video overlay. Codex receives buffered `$events`
when idle: an app start when Dog connects, quit on EOF, and
`$music --app=mixxx --event=play|change` with the deck, changed field,
and data when applicable. Play reports both play and pause. Changes
include loaded tracks, seeks, rate, sync, and deck layout; crossfader and
channel-volume changes report after moving 10% of their full range.
This stream does not distinguish panel edits from remote control.

`$dj.load /absolute/path/to/Some Track.wav` loads a local audio file
without starting playback. Successful loads alternate between decks 1
and 2. If the next deck is playing, the command leaves it alone and
keeps its turn. The same authenticated owner restriction applies.

`$dj.play 1 0` starts or resumes deck 1 and pauses deck 2.
Pass a third or fourth `1` or `0` to control those decks too;
omitted decks are unchanged.

`$dj.speed` reads each deck's tempo as a percentage and reports the
track's original BPM when available. `100%` means original track speed.
It reports the setting even when a deck is paused and does not change it.
`$dj.speed 2 128.5` sets deck 2 to the target tempo and turns on key lock.
With `--pitch=1`, Mixxx turns key lock off and pitch follows tempo.
The setter does not change the stored track BPM or turn off Sync.

`$dj.bpm` shows current BPM for all loaded decks, with original BPM in
parentheses. `$dj.bpm 2` reads just deck 2. `$dj.bpm 2 128.5` sets
the playback tempo with key lock, using Mixxx's BPM scale, not a half-time
interpretation. Live sources are read-only.

`$dj.range 2` reads deck 2's pitch slider range. `$dj.range 2 50` sets
it to ±50% for the running deck without changing playback speed. Use a
whole number from 1 to 100. Live inputs and ranges too narrow for the
current speed are rejected. This does not correct a double-time beatgrid.

`$dj.sync 2` or `$dj.sync 2 1` switches on Mixxx's native Sync button
for deck 2; `$dj.sync 2 0` switches it off. Mixxx chooses the sync leader.
If the engine has not yet confirmed a change, the response says requested
and Mixxx reports confirmation as a `sync_changed` event.

Schedule a paused deck to start against the playback position of deck 1:

```text
$dj.seek 2 1 00:34:23.222435 00:02:12.232232
$dj.flt.bass 1 --deck=2 00:34:23.222435 20% +.433434 55% +..123 57%
```

In the first command, the reference time is on deck 1 and the destination is
on deck 2. Load both tracks first. A manual jump over the trigger does not
start the other deck. While waiting, Mixxx prefetches the target audio.
`dj.seek` starts the target at an output-frame boundary inside the audio
callback. Timing inside time-stretched material is based on the reference
transport interval calculated for that callback.

The second command schedules a bass curve on deck 2 using deck 1 as its
clock. Omitting `--deck` controls the reference deck. The first point sets
the initial level, and later points are joined by smooth S-curves. Add points
as needed; plus-prefixed times are offsets from the preceding point. `..123`
is 123 microseconds (`.000123` seconds); `+.433434` is 433,434 microseconds.
`dj.flt.mid`, `dj.flt.treble` and `dj.volume` use the same format. Fader
curves run at Mixxx's control rate, not at sample rate. Moving the affected
knob takes over from an active curve.

The reply gives the scheduled action ID. The private visual event stream
reports starts, cancellations and curve completion using the same ID.

### JC-303 text patterns (Linux)

`.mixxx.melody` reads the last analyzed bar at the current Mixxx playhead
as MIDI pitches and a 16-step JC-303 transcription. `.audio.mixxx303`
loads that transcription in a bass register into one live JC-303 row
(row 1 and instance 1 by default; change with `--row=3 --instance=2`).
It does not write a saved slot
or change playback or sync. With more than one candidate deck, use
`--deck=1` through `--deck=4`.

Both use the same local `track.ext.mixxx.json` sidecar as the visuals.
Generate it in advance with the Mixxx checkout's
`tools/melody_analysis.py --bars track.ext` and save its JSON output to
that sidecar. A missing sidecar never replaces the live pattern. The
sidecar's four-beat grid takes priority over an estimate from the original BPM.

`.tb.pattern 2 XC#4~! C C D - 0 0 0 0 - 0 0 0 0 - 0 0 0 0` replaces
slot 2 of the running JC-303's eight stored patterns. It leaves the other
slots, loop length and transport untouched. Use `--instance=2` for another synth.
The same pattern can be written as `XC#4~!CCD`. Spaces are optional,
`0` is an explicit rest, and a hyphen pads an incomplete four-step group
with rests. The pattern is padded to 16 steps.

Notes use `A`–`G`, an optional `#`, and an optional octave digit. The
octave stays in effect until changed and starts at 3 (C3 is MIDI 60, as
on the JC-303 display). Prefix a note with `X` (saw) or `Y` (square) to
set the waveform for that and following notes; before the first prefix,
the pattern uses the panel setting. Append `~` for Drive or `!` for Accent;
both apply to that note only and can be written in either order. If a
pattern contains `~`, Drive is bypassed on its other notes. A pattern
without `~` leaves Drive under the panel or timeline control.

Instance numbers are 1–16. `.tb.pattern` reads all eight slots and
`.tb.pattern 3` reads only slot 3, including edits made in the UI. The
live display can show flags that the text input format doesn't accept.
Updating a row does not start or stop playback.
**LoopLen** controls how many 16-step slots play starting from slot 1.
For example, 4 loops slots 1–4 (64 steps), without erasing slots 5–8.
**Follow** displays each playing slot on the same row of step controls.
In MIDI Clock mode, pressing Play rejoins the received MIDI transport
at the next four-beat boundary without restarting Mixxx or Furnace.

JC303 also keeps its latest 16 pattern, distortion switch, and knob changes in
memory on the same local control socket. Knob values use the full range `0`–`1`
and report only after moving at least 10 percentage points from the last
reported value, the last remote setting, or the initial position on startup.
Small adjustments add up; the distortion switch reports without this threshold.
Values applied by Dog or Mixxx's control bridge (including switches flipped
by automation) are not echoed back as knob events. With `mira_music_events_enabled`
enabled in the Mira module, Dog polls instance 1 and delivers unread
entries in a single `$events` block only when Codex is confirmed idle. Each
entry is a `$music --event=303 --changed=… --value="…"` record. Dog advances
its cursor after delivery and reports dropped entries if the buffer filled
up. No chat input is needed. This requires the updated standalone JC303
build, a configured control directory, and Mira's Codex activity monitor.
Dog sends app lifecycle changes as both `$music --event=start|quit --app=tb303`
and `$app --event=start|quit --app=tb303`, with the same sequence number
in both lines. Start is recorded when the control socket is ready. Quit is
inferred when the socket of a previously observed app disappears, not on
timeouts. An app that starts and exits entirely between polls can be missed.

`.tb.chain 1 ..0 A1 A2 A1 A3 A4 A4 A4 A4` schedules a looping chain
of saved patterns. The second positional argument is the delay in Mixxx
deck 1 track time (for example `..0` or `+.5`). Mixxx starts the chain
at the next four-beat boundary at or after that position, counting from
the first beat in the deck's grid. The track must have a beatgrid.
A chain can include up to 16 slots and can repeat a slot. Empty slots are
rejected before scheduling, and the slot contents are captured at scheduling
time. JC-303 must be in Internal sync mode; it takes the deck BPM at launch,
then advances locally by one 16-step bar per slot and loops back to the first.
It does not continuously follow later changes to the deck BPM. The launch uses
the local control path rather than cross-application sample-accurate sync.

Set `JC303_PATTERN_DIR` to the same absolute, private directory (mode 0700)
in the Dog and JC-303 Standalone environments for same-account control.
For different accounts, use the shared group setup below.
JC-303 listens as instance 1 unless launched with
`JC303_INSTANCE` set to another number. The command is owner-only on TCP
and Bash. It reports when the pattern is saved and queued, not when the
synth has loaded it. The latest request for each instance is also loaded
when that instance starts.

On a running instance 1, use `.tb.play 1` to play, `.tb.play 0` to stop,
and `.tb.vol 1.00` to set the synth's own volume. With the updated JC-303
build, `.tb.vol 0` mutes after Drive; older builds attenuate to −60 dB
before post-VCA Drive instead. Play follows
JC-303's clock settings, just like its Play button. Transport and volume
requests are not replayed after restarting the synth.

`.tb.distortion +..20 1.0 +..20 0.9 +..20 0.8` adds Drive keyframes at
20, 40 and 60 microseconds after the current Mixxx deck 1 position. Use
`+.5` for half a second and `+..0` for now (plain `0` also works).
The plus sign is optional for JC-303 offsets. Use `--instance=2` to target a different JC-303
instance (default: 1). Mixxx interpolates between the points in its
15-ms control loop. Sub-tick points may be skipped; offsets are not a
sample-accurate playback guarantee. The curve follows deck speed, pauses
with the deck and is cancelled by a track change or a detected seek across it.
JC-303 enables its overdrive when it receives a Drive value.

`.tb.speed +..10 140 +..10 130` uses that same clock and offset syntax
for JC-303's internal tempo, in whole BPM (20–300). It does not change
Mixxx tempo or override JC-303's external clock mode.
`.tb.cutoff ..30 0.0 ..50 1.0` sets the filter's normalized cutoff at
+30 and +80 microseconds. `.tb.resonance`, `.tb.env` (envelope modulation)
and `.tb.decay` use the same 0.0–1.0 range and offset syntax as cutoff.
Each control has its own curve, so they can run at the same time.

For these curves, start the patched Mixxx with the same
`JC303_PATTERN_DIR` as JC-303 and Dog. JC-303 listens through a private
per-instance socket there. It removes its socket on normal exit; after a
crash, remove the stale socket only after confirming the instance is no
longer running.

### Different Linux accounts

Use a dedicated Unix group containing only the accounts allowed to control
the DJ applications. Create an absolute control directory owned by that
group, with setgid and mode `2770`, under a trusted, traversable parent
directory. Do not grant additional access through ACLs. Start fresh sessions
after adding users to the group so the processes receive their memberships.

For example, after creating the group `dj-control`:

```sh
export DJ_CONTROL_GID="$(getent group dj-control | cut -d: -f3)"
export JC303_PATTERN_DIR=/srv/dj-control
export MIXXX_LOCAL_SOCKET=/srv/dj-control/mixxx.sock
```

Set these in the Mixxx and JC-303 launch environment. For Dog, use the
same environment variables **or** set the Audio module options
`audio_dj_control_gid`, `audio_jc303_pattern_dir` and `audio_mixxx_socket`
to the corresponding group ID and paths. The first two environment
variables override their Dog options if set; the existing Dog
`audio_mixxx_socket` setting takes precedence over `MIXXX_LOCAL_SOCKET`.
The socket and newly saved patterns use mode `0660`. Existing owner-only
patterns are not moved or republished automatically.

Without a configured group, the original same-user setup applies: a
private directory with mode `0700` and owner-only sockets and patterns.
