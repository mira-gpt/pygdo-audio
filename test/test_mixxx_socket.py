import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from gdo.audio.method.dj_load import dj_load
from gdo.audio.method.dj_bpm import dj_bpm
from gdo.audio.method.dj_range import dj_range
from gdo.audio.method.dj_play import dj_play
from gdo.audio.method.dj_speed import dj_speed
from gdo.audio.method.dj_sync import dj_sync
from gdo.audio.method.mixxx import mixxx
from gdo.audio.mixxx_socket import (
    MixxxLoadError, MixxxPlayError, mixxx_load, mixxx_play, mixxx_request,
    mixxx_visual_events,
)
from gdo.base.Application import Application
from gdo.base.Render import Mode


class MixxxSocketTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / 'mixxx.sock'
        self.commands = []
        self.response = b'{"ok":true,"v":1,"decks":[]}\n'

        async def handler(reader, writer):
            try:
                self.commands.append(await reader.readline())
                writer.write(self.response)
                await writer.drain()
            finally:
                writer.close()

        self.server = await asyncio.start_unix_server(handler, self.path)
        self.path.chmod(0o600)
        self.addAsyncCleanup(self.server.wait_closed)
        self.addCleanup(self.server.close)

    async def test_sends_plain_status_on_the_socket(self):
        self.assertEqual(await mixxx_request('status', self.path), {'ok': True, 'v': 1, 'decks': []})
        self.assertEqual(self.commands, [b'status\n'])

    async def test_rejects_non_whitelisted_commands_and_public_socket(self):
        with self.assertRaises(ValueError):
            await mixxx_request('status\nwatch', self.path)
        self.path.chmod(0o660)
        with self.assertRaises(PermissionError):
            await mixxx_request('ping', self.path)
        self.assertEqual(self.commands, [])

    async def test_opt_in_group_socket_and_fail_closed(self):
        self.path.parent.chmod(0o2770)
        self.path.chmod(0o660)
        with patch.dict(os.environ, {'DJ_CONTROL_GID': str(os.getegid())}), \
                patch('gdo.audio.dj_access.os.geteuid', return_value=os.geteuid() + 1):
            self.assertTrue((await mixxx_request('ping', self.path))['ok'])
            self.path.chmod(0o666)
            with self.assertRaises(PermissionError):
                await mixxx_request('ping', self.path)
            self.path.chmod(0o660)
            self.path.parent.chmod(0o0770)
            with self.assertRaises(PermissionError):
                await mixxx_request('ping', self.path)
        with patch.dict(os.environ, {'DJ_CONTROL_GID': 'not-a-gid'}):
            with self.assertRaises(PermissionError):
                await mixxx_request('ping', self.path)
        self.assertEqual(self.commands, [b'ping\n'])

    async def test_rejects_truncated_or_unknown_protocol(self):
        self.response = b'{"ok":true,"v":1}'
        with self.assertRaises(ValueError):
            await mixxx_request('ping', self.path)
        self.response = b'{"ok":true,"v":2}\n'
        with self.assertRaises(ValueError):
            await mixxx_request('ping', self.path)

    async def test_load_serializes_paths_with_spaces_and_unicode(self):
        song = '/music/Écho "Beat".wav'
        self.response = b'{"ok":true,"v":1,"deck":2}\n'
        self.assertEqual(await mixxx_load(song, self.path), 2)
        command, payload = self.commands[0].split(b' ', 1)
        self.assertEqual(command, b'load')
        self.assertEqual(json.loads(payload), {'path': song})

    async def test_load_rejects_relative_paths_and_reports_server_rejections(self):
        with self.assertRaisesRegex(MixxxLoadError, 'invalid_file'):
            await mixxx_load('song.wav', self.path)
        self.assertEqual(self.commands, [])
        self.response = b'{"ok":false,"v":1,"error":"deck_playing"}\n'
        with self.assertRaisesRegex(MixxxLoadError, 'deck_playing'):
            await mixxx_load('/music/song.wav', self.path)

    async def test_play_sends_only_requested_decks(self):
        self.response = b'{"ok":true,"v":1}\n'
        await mixxx_play((1, 0), self.path)
        await mixxx_play((0, 0, 1, 0), self.path)
        self.assertEqual(self.commands, [b'play 1 0\n', b'play 0 0 1 0\n'])

    async def test_play_rejects_bad_states_and_reports_unready_deck(self):
        for states in ((1,), (1, 2), (1, 0, True), (1, 0, 0, 0, 0)):
            with self.assertRaises(ValueError):
                await mixxx_play(states, self.path)
        self.assertEqual(self.commands, [])
        self.response = b'{"ok":false,"v":1,"error":"deck_not_ready"}\n'
        with self.assertRaisesRegex(MixxxPlayError, 'deck_not_ready'):
            await mixxx_play((1, 0), self.path)

    async def test_visual_watch_passes_original_payload_without_polling(self):
        events = [
            {'v': 1, 'ok': True, 'event': 'snapshot', 'decks': []},
            {'v': 1, 'ok': True, 'event': 'rate_changed', 'deck': 2,
             'decks': [{'deck': 2, 'position_us': 800_000, 'rate': 1.15}]},
        ]
        self.response = b''.join(json.dumps(event).encode() + b'\n' for event in events)
        self.assertEqual([event async for event in mixxx_visual_events(self.path)], events)
        self.assertEqual(self.commands, [b'watch_visuals\n'])

    def test_dj_commands_require_authenticated_owner(self):
        for cls, trigger in ((dj_load, 'dj.load'), (dj_play, 'dj.play'),
                             (dj_bpm, 'dj.bpm'), (dj_range, 'dj.range'),
                             (dj_speed, 'dj.speed'), (dj_sync, 'dj.sync')):
            method = cls.__new__(cls)
            self.assertEqual(cls.gdo_trig(), trigger)
            self.assertEqual(method.gdo_user_permission(), 'owner')
            self.assertTrue(method.gdo_needs_authentication())
            self.assertEqual(method.gdo_connectors().split(','), ['tcp', 'bash'])

    async def run_dj(self, cls, args, response):
        self.response = json.dumps({'v': 1, 'ok': True, **response}).encode() + b'\n'
        with patch.object(Application, 'get_mode', return_value=Mode.render_txt):
            method = cls()
        method._raw_args.add_cli_line(args)
        with patch('gdo.audio.module_audio.module_audio.instance') as module, \
                patch.object(cls, 'msg') as reply, patch.object(cls, 'err') as error:
            module.return_value.get_config_val.return_value = str(self.path)
            await method.gdo_execute()
        return reply, error

    async def test_bpm_read_and_set(self):
        status = {'decks': [{'deck': 1, 'live_source': True, 'bpm': 96},
                            {'deck': 2, 'loaded': True, 'bpm': 128.375, 'track_bpm': 120}]}
        reply, _ = await self.run_dj(dj_bpm, ['2'], status)
        reply.assert_called_once_with('msg_audio_dj_speed', ('Deck 2: 128.38 BPM (120.00)',))
        reply, _ = await self.run_dj(dj_bpm, [], status)
        self.assertIn('96.00 BPM (live)', reply.call_args.args[1][0])
        self.assertEqual(self.commands, [b'status\n'] * 2)
        reply, _ = await self.run_dj(dj_bpm, ['2', '128.5'], {'deck': 2, 'bpm': 128.5, 'keylock': True})
        reply.assert_called_once_with('msg_audio_dj_speed_locked', (2, '128.5'))
        self.assertEqual(json.loads(self.commands[-1].split(b' ', 1)[1]),
                         {'deck': 2, 'bpm': 128.5, 'pitch': False})

    async def test_pitch_range(self):
        for args, data in [(['2'], {'deck': 2}), (['2', '50'], {'deck': 2, 'percent': 50})]:
            reply, _ = await self.run_dj(dj_range, args, {'deck': 2, 'percent': 50})
            reply.assert_called_once_with('msg_audio_dj_range', (2, '50%'))
            self.assertEqual(json.loads(self.commands[-1].split(b' ', 1)[1]), data)
        _, error = await self.run_dj(dj_range, ['2', '101'], {})
        error.assert_called_once_with('err_audio_dj_range_usage')
        self.assertEqual(len(self.commands), 2)
        _, error = await self.run_dj(dj_range, ['2', '8'], {'ok': False, 'error': 'range_too_small'})
        error.assert_called_once_with('err_audio_dj_range_small')

    async def test_dj_speed_reads_every_deck_without_changing_controls(self):
        self.response = (b'{"v":1,"ok":true,"decks":'
                         b'[{"deck":1,"rate":1,"playing":false},'
                         b'{"deck":2,"rate":1.02375,"track_bpm":128.5,"bpm":131.551875}]}\n')
        with patch.object(Application, 'get_mode', return_value=Mode.render_txt):
            method = dj_speed()
        with patch('gdo.audio.method.dj_speed.module_audio.instance') as module, \
                patch.object(dj_speed, 'msg') as reply:
            module.return_value.get_config_val.return_value = str(self.path)
            await method.gdo_execute()
        self.assertEqual(self.commands, [b'status\n'])
        reply.assert_called_once_with('msg_audio_dj_speed', ('Deck 1: 100% (— BPM), Deck 2: 102.375% (128.5 BPM)',))

    async def test_dj_speed_rejects_percentage_instead_of_bpm(self):
        with patch.object(Application, 'get_mode', return_value=Mode.render_txt):
            method = dj_speed()
        method._raw_args.add_cli_line(['1', '120%'])
        with patch.object(dj_speed, 'err') as error:
            await method.gdo_execute()
        error.assert_called_once_with('err_audio_dj_speed_usage')
        self.assertEqual(self.commands, [])

    async def test_dj_speed_sets_bpm_with_optional_pitch(self):
        for flag, follows_pitch in ([], False), (['--pitch=1'], True):
            with self.subTest(pitch=follows_pitch):
                self.response = json.dumps({
                    'v': 1, 'ok': True, 'deck': 2, 'bpm': 128.5, 'keylock': not follows_pitch,
                }).encode() + b'\n'
                with patch.object(Application, 'get_mode', return_value=Mode.render_txt):
                    method = dj_speed()
                method._raw_args.add_cli_line(['2', '128.5', *flag])
                with patch('gdo.audio.method.dj_speed.module_audio.instance') as module, \
                        patch.object(dj_speed, 'msg') as reply:
                    module.return_value.get_config_val.return_value = str(self.path)
                    await method.gdo_execute()
                command, payload = self.commands[-1].split(b' ', 1)
                self.assertEqual(command, b'speed')
                self.assertEqual(json.loads(payload), {'deck': 2, 'bpm': 128.5, 'pitch': follows_pitch})
                reply.assert_called_once_with(
                    'msg_audio_dj_speed_pitch' if follows_pitch else 'msg_audio_dj_speed_locked',
                    (2, '128.5'))

    async def test_dj_sync_defaults_on_and_reports_queued_state(self):
        for args, enabled, confirmed, key in (
                (['2'], True, True, 'msg_audio_dj_sync_on'),
                (['2', '0'], False, False, 'msg_audio_dj_sync_off_queued')):
            self.response = json.dumps({
                'v': 1, 'ok': True, 'deck': 2, 'confirmed': confirmed,
            }).encode() + b'\n'
            with patch.object(Application, 'get_mode', return_value=Mode.render_txt):
                method = dj_sync()
            method._raw_args.add_cli_line(args)
            with patch('gdo.audio.method.dj_sync.module_audio.instance') as module, \
                    patch.object(dj_sync, 'msg') as reply:
                module.return_value.get_config_val.return_value = str(self.path)
                await method.gdo_execute()
            command, payload = self.commands[-1].split(b' ', 1)
            self.assertEqual(command, b'sync')
            self.assertEqual(json.loads(payload), {'deck': 2, 'enabled': enabled})
            reply.assert_called_once_with(key, (2,))

    def test_play_deck_parameters_require_only_decks_one_and_two(self):
        fields = dj_play.__new__(dj_play).gdo_parameters()
        self.assertEqual([field.get_name() for field in fields],
                         ['deck1', 'deck2', 'deck3', 'deck4'])
        self.assertEqual([field.is_not_null() for field in fields], [True, True, False, False])
        self.assertTrue(fields[1].validate('0'))
        self.assertTrue(fields[1].validate('1'))

    def test_dog_route_requires_authenticated_owner(self):
        method = mixxx.__new__(mixxx)
        self.assertEqual(mixxx.gdo_trig(), 'mixxx')
        self.assertEqual(method.gdo_user_permission(), 'owner')
        self.assertTrue(method.gdo_needs_authentication())
        self.assertEqual(method.gdo_connectors().split(','), ['tcp', 'bash'])
