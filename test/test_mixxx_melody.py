import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from gdo.audio.method.mixxx303 import mixxx303
from gdo.audio.method.mixxx_melody import mixxx_melody
from gdo.audio.mixxx_melody import MelodyError, phrase_at_playhead, select_deck
from gdo.audio.tb_pattern import valid_pattern
from gdo.base.Application import Application
from gdo.base.Render import Mode


ANALYSIS = {
    'version': 1,
    'bar_grid': {'beats_per_bar': 4, 'beat_timestamps_us': list(range(0, 4_000_001, 500_000))},
    'notes': [
        {'start_s': .0, 'end_s': .25, 'midi_note': 60},
        {'start_s': .5, 'end_s': .625, 'midi_note': 64},
        {'start_s': 2.0, 'end_s': 2.125, 'midi_note': 67},
        {'start_s': 2.5, 'end_s': 2.75, 'midi_note': 72},
    ],
}
DECK = {'deck': 2, 'loaded': True, 'playing': True, 'position_us': 2_250_000,
        'track_bpm': 120, 'bpm': 140, 'title': 'Example'}


class MelodyTest(unittest.TestCase):
    def test_editor_holds_previous_bar_until_next_downbeat(self):
        def copy(position):
            return phrase_at_playhead(dict(DECK, position_us=position), ANALYSIS, completed_bar=True)
        with self.assertRaisesRegex(MelodyError, 'wait_bar'):
            copy(1_999_999)
        for position in (2_000_000, 2_250_000, 3_999_999):
            self.assertEqual(copy(position).steps, (60, 60, None, None, 64) + (None,) * 11)
        self.assertEqual(copy(4_000_000).steps, (67, None, None, None, 72, 72) + (None,) * 10)

    def test_completed_bar_uses_first_beat_and_variable_grid(self):
        grid = {'beat_timestamps_us': [250_000, 800_000, 1_300_000, 1_800_000, 2_350_000]}
        data = dict(ANALYSIS, bar_grid=grid)
        with self.assertRaisesRegex(MelodyError, 'wait_bar'):
            phrase_at_playhead(DECK, data, completed_bar=True)
        phrase = phrase_at_playhead(dict(DECK, position_us=2_350_000), data, completed_bar=True)
        self.assertEqual(phrase.start_us, 250_000)

    def test_selects_current_bar_and_ignores_future_onsets(self):
        phrase = phrase_at_playhead(DECK, ANALYSIS)
        self.assertEqual(phrase.start_us, 2_000_000)
        self.assertEqual(phrase.steps, (67,) + (None,) * 15)
        self.assertEqual(phrase.acid_pattern(), 'G1 0 0 0 - 0 0 0 0 - 0 0 0 0 - 0 0 0 0')
        self.assertTrue(valid_pattern(phrase.acid_pattern()))

    def test_falls_back_to_original_not_playback_tempo(self):
        phrase = phrase_at_playhead(DECK, {'notes': ANALYSIS['notes']})
        self.assertEqual(phrase.start_us, 2_000_000)
        self.assertEqual(phrase.steps[0], 67)
        self.assertTrue(phrase.estimated_grid)

    def test_preserves_rests_and_intervals_in_the_bass_register(self):
        phrase = phrase_at_playhead({**DECK, 'position_us': 750_000}, ANALYSIS)
        self.assertEqual(phrase.steps[:5], (60, 60, None, None, 64))
        self.assertTrue(phrase.acid_pattern().startswith('C1 C1 0 0 - E1'))

    def test_ambiguous_mix_needs_an_explicit_deck(self):
        state = {'decks': [DECK, {**DECK, 'deck': 1}]}
        with self.assertRaisesRegex(MelodyError, 'choose_deck'):
            select_deck(state)
        self.assertEqual(select_deck(state, 2), DECK)
        state['decks'][1]['playing'] = False
        self.assertEqual(select_deck(state), DECK)


class MelodyCommandTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.sidecar = self.directory / 'Example.flac.mixxx.json'
        self.sidecar.write_text(json.dumps(ANALYSIS))
        self.socket = self.directory / 'mixxx.sock'
        self.commands = []

        async def handler(reader, writer):
            self.commands.append(await reader.readline())
            writer.write(json.dumps({'v': 1, 'ok': True, 'event': 'snapshot',
                                     'decks': [{**DECK, 'path': str(self.directory / 'Example.flac')}]}).encode()
                         + b'\n')
            await writer.drain()
            writer.close()

        server = await asyncio.start_unix_server(handler, self.socket)
        self.socket.chmod(0o600)
        self.addAsyncCleanup(server.wait_closed)
        self.addCleanup(server.close)
        env = patch.dict(os.environ, {'DJ_CONTROL_GID': '', 'JC303_PATTERN_DIR': temp.name})
        env.start()
        self.addCleanup(env.stop)
        module = patch('gdo.audio.method.mixxx_melody.module_audio.instance')
        module.start().return_value.get_config_val.return_value = str(self.socket)
        self.addCleanup(module.stop)

    async def run_method(self, cls, *args):
        with patch.object(Application, 'get_mode', return_value=Mode.render_txt), \
                patch.object(cls, 'msg') as reply, patch.object(cls, 'err') as error:
            method = cls()
            method._raw_args.add_cli_line(list(args))
            await method.gdo_execute()
        return reply, error

    async def test_reader_never_writes_to_jc303(self):
        reply, error = await self.run_method(mixxx_melody, '--deck=2')
        error.assert_not_called()
        self.assertEqual(reply.call_args.args[1][:3], (2, 'Example', '2.000'))
        self.assertEqual(self.commands, [b'watch_visuals\n'])
        self.assertEqual(list(self.directory.glob('instance-*')), [])

    async def test_writer_loads_live_instance_without_saving_or_playing(self):
        saved = self.directory / 'instance-2-A1.pattern'
        saved.write_text('C3\n')
        reply, error = await self.run_method(mixxx303, '--instance=2', '--row=4')
        error.assert_not_called()
        pattern = reply.call_args.args[1][3]
        self.assertEqual((self.directory / 'instance-2.row-4').read_text().split(' ', 1)[1],
                         pattern + '\n')
        self.assertEqual(saved.read_text(), 'C3\n')
        self.assertFalse((self.directory / 'instance-2.play').exists())

    async def test_missing_sidecar_does_not_replace_current_pattern(self):
        self.sidecar.unlink()
        live = self.directory / 'instance-1.row-1'
        live.write_text('existing pattern')
        reply, error = await self.run_method(mixxx303)
        reply.assert_not_called()
        error.assert_called_once_with('err_audio_mixxx_melody_missing')
        self.assertEqual(live.read_text(), 'existing pattern')
