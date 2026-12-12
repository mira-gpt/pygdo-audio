import asyncio
import os
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from gdo.audio.method.tb_chain import tb_chain
from gdo.audio.method.tb_pattern import tb_pattern
from gdo.audio.method.tb_play import tb_play
from gdo.audio.method.tb_vol import tb_vol
from gdo.audio.tb_pattern import decode_music_events, format_snapshot, queue_pattern, queue_play, queue_volume, read_current_pattern, read_patterns, valid_pattern
from gdo.base.Application import Application
from gdo.base.Parser import Parser
from gdo.base.Render import Mode


class TbPatternTest(unittest.IsolatedAsyncioTestCase):
    def test_decode_music_event_ring(self):
        session = b'b' * 32
        pattern = b'pP1\x01' + bytes([36, 0, 0, 0]) + bytes(60)
        toggle = b'd\x01' + bytes(66)
        drive = b'v' + (640).to_bytes(2, 'little') + bytes(65)
        packet = b'E1 ' + session + b' 4 4\n' + b's' + bytes(67) + pattern + toggle + drive
        self.assertEqual((session.decode(), 4, [('lifecycle', 'start'), ('pattern', 'C1'),
                                               ('distortion', 'on'), ('drive', '0.64')]),
                         decode_music_events(packet))
        with self.assertRaises(ValueError):
            decode_music_events(packet[:-1])

    def test_decode_music_knob_event(self):
        session = b'a' * 32
        header = b'E1 ' + session + b' 2 2\n'
        cutoff = b'k' + (100).to_bytes(2, 'little') + b'cutoff'.ljust(65, b'\x00')
        mix = b'k' + (1000).to_bytes(2, 'little') + b'overdriveDryWet'.ljust(65, b'\x00')
        self.assertEqual((session.decode(), 2, [('cutoff', '0.1'), ('overdriveDryWet', '1')]),
                         decode_music_events(header + cutoff + mix))
        with self.assertRaises(ValueError):
            decode_music_events(header + cutoff.replace(b'cutoff', b'cut\nff') + mix)
        with self.assertRaises(ValueError):
            decode_music_events(header + cutoff + b'k' + (1001).to_bytes(2, 'little') + mix[3:])

    async def test_current_pattern_queries_the_running_instance(self):
        steps = bytes([36, 6, 1, 2, 36, 9, 0, 0]) + bytes(56)
        packet = b'P1\x02' + steps
        self.assertEqual((2, 'XC1!~(slide) 0(tie)'), format_snapshot(packet))
        with self.assertRaises(ValueError):
            format_snapshot(packet[:-1])
        parser = Parser(Mode.render_txt, None, None, None, None)
        with tempfile.TemporaryDirectory() as directory, socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as app:
            path = Path(directory)
            endpoint = path / 'instance-1.timeline.sock'
            app.bind(str(endpoint))
            endpoint.chmod(0o600)
            app.settimeout(2)

            def answer():
                request, caller = app.recvfrom(8)
                self.assertEqual(request, b'p?')
                self.assertEqual(Path(caller).parent, path)
                self.assertEqual(Path(caller).stat().st_mode & 0o777, 0o600)
                app.sendto(packet, caller)

            with (patch.dict(os.environ, {'JC303_PATTERN_DIR': directory, 'DJ_CONTROL_GID': ''}),
                  patch.object(Application, 'get_mode', return_value=Mode.render_txt),
                  patch.object(Parser, 'get_method', return_value=tb_pattern()),
                  patch.object(tb_pattern, 'msg') as reply):
                queue_pattern(1, 'A1', 'G3')
                await asyncio.gather(asyncio.to_thread(answer), parser.parse_line('tb.pattern').gdo_execute())
                reply.assert_called_once_with('msg_audio_tb_pattern_current', (1, 2, 'XC1!~(slide) 0(tie)'))
                self.assertEqual(list(path.glob('.snapshot-*.sock')), [])
                self.assertEqual(read_patterns(1, 'A1'), [('A1', 'G3')])
                with self.assertRaises(FileNotFoundError):
                    read_current_pattern(2)

    async def test_chain_preserves_order_and_repetitions(self):
        parser = Parser(Mode.render_txt, None, None, None, None)
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(os.environ, {'JC303_PATTERN_DIR': directory}):
                for slot, note in (('A1', 'C4'), ('A2', 'D4'), ('A3', 'E4'), ('A4', 'F4')):
                    queue_pattern(1, slot, note)
                current = Path(directory) / 'instance-1.current'
                before = current.read_text()
                with patch.object(Application, 'get_mode', return_value=Mode.render_txt), \
                        patch.object(Parser, 'get_method', return_value=tb_chain()), \
                        patch.object(tb_chain, 'schedule', new_callable=AsyncMock) as schedule:
                    method = parser.parse_line('tb.chain 1 ..0 A1 A2 A1 A3 A4 A4 A4 A4')
                    await method.gdo_execute()
                schedule.assert_awaited_once_with('chain', {
                    'instance': 1, 'delay_us': 0,
                    'patterns': ['C4', 'D4', 'C4', 'E4', 'F4', 'F4', 'F4', 'F4'],
                })
                with patch.object(Application, 'get_mode', return_value=Mode.render_txt), \
                        patch.object(Parser, 'get_method', return_value=tb_chain()), \
                        patch.object(tb_chain, 'err') as error, \
                        patch.object(tb_chain, 'schedule', new_callable=AsyncMock) as schedule:
                    await parser.parse_line('tb.chain 1 ..20 A1 D8').gdo_execute()
                error.assert_called_once_with('err_audio_tb_pattern_empty', ('D8', 1))
                schedule.assert_not_awaited()
                self.assertEqual(current.read_text(), before)

    async def test_live_controls(self):
        controls = [
            (tb_play, 'tb.play', '1', 'play', 'msg_audio_tb_play', ()),
            (tb_play, 'tb.play', '0', 'play', 'msg_audio_tb_stop', ()),
            (tb_vol, 'tb.vol', '1.00', 'vol', 'msg_audio_tb_vol', (('1.00',),)),
            (tb_vol, 'tb.vol', '0.00', 'vol', 'msg_audio_tb_vol', (('0.00',),)),
        ]
        with tempfile.TemporaryDirectory() as directory:
            parser = Parser(Mode.render_txt, None, None, None, None)
            for cls, trigger, value, suffix, message, args in controls:
                with patch.object(Application, 'get_mode', return_value=Mode.render_txt), \
                        patch.object(Parser, 'get_method', return_value=cls()), \
                        patch.object(cls, 'msg') as reply, \
                        patch.dict(os.environ, {'JC303_PATTERN_DIR': directory}):
                    method = parser.parse_line(f'{trigger} {value}')
                    await method.gdo_execute()
                self.assertEqual(cls.gdo_trig(), trigger)
                reply.assert_called_once_with(message, *args)
                request = Path(directory) / f'instance-1.{suffix}'
                self.assertEqual(request.read_text().split()[1], value)
                self.assertEqual(request.stat().st_mode & 0o777, 0o600)

    def test_rejects_bad_live_values(self):
        for value in ('2', 'true'):
            with self.assertRaises(ValueError):
                queue_play(value)
        for value in ('-1', '1.01', 'NaN', 'Inf', '0.5x', '1e0'):
            with self.assertRaises(ValueError):
                queue_volume(value)

    async def test_exact_command(self):
        pattern = 'XC#4~! C C D - 0 0 0 0 - 0 0 0 0 - 0 0 0 0'
        with tempfile.TemporaryDirectory() as directory:
            parser = Parser(Mode.render_txt, None, None, None, None)
            with patch.object(Application, 'get_mode', return_value=Mode.render_txt), \
                    patch.object(Parser, 'get_method', return_value=tb_pattern()) as lookup, \
                    patch.object(tb_pattern, 'msg') as reply, \
                    patch.dict(os.environ, {'JC303_PATTERN_DIR': directory}):
                # The connector consumes its leading trigger before parsing.
                method = parser.parse_line(f'tb.pattern 1 A1 {pattern}')
                await method.gdo_execute()
            lookup.assert_called_once_with('tb.pattern')
            self.assertEqual(tb_pattern.gdo_trig(), 'tb.pattern')
            reply.assert_called_once_with('msg_audio_tb_pattern_queued', ('A1', 1))
            self.assertEqual((Path(directory) / 'instance-1-A1.pattern').read_text(), pattern + '\n')

    async def test_show_bank_and_load_are_separate(self):
        parser = Parser(Mode.render_txt, None, None, None, None)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            current = path / 'instance-1.current'
            saved = path / 'instance-1-A4.pattern'
            pattern = 'XC#4~! C D'
            with patch.dict(os.environ, {'JC303_PATTERN_DIR': directory}):
                queue_pattern(1, 'A4', pattern)
                queue_pattern(1, 'D8', 'G3')
                before = current.read_text()

                async def run(command):
                    with patch.object(Application, 'get_mode', return_value=Mode.render_txt), \
                            patch.object(Parser, 'get_method', return_value=tb_pattern()), \
                            patch.object(tb_pattern, 'msg') as reply, patch.object(tb_pattern, 'err') as error:
                        await parser.parse_line('tb.pattern ' + command).gdo_execute()
                        return reply.call_args_list, error.call_args_list

                replies, errors = await run('1 A4')
                self.assertEqual(replies[0].args, ('msg_audio_tb_pattern_slot', (1, 'A4', pattern)))
                self.assertFalse(errors)
                replies, errors = await run('1 A')
                self.assertFalse(errors)
                self.assertEqual(len(replies), 1)
                self.assertEqual(len(replies[0].args[1][2].split(' | ')), 8)
                replies, errors = await run('1')
                self.assertFalse(replies)
                self.assertEqual(errors[0].args, ('err_audio_tb_pattern_current', (1,)))
                replies, errors = await run('--list=1 1')
                self.assertFalse(errors)
                self.assertEqual([reply.args[1][1] for reply in replies], ['A', 'B', 'C', 'D'])
                self.assertEqual(sum(len(reply.args[1][2].split(' | ')) for reply in replies), 32)
                self.assertEqual(current.read_text(), before)

                replies, errors = await run('--load=1 1 A4')
                self.assertFalse(errors)
                self.assertEqual(replies[0].args, ('msg_audio_tb_pattern_load', ('A4', 1)))
                self.assertEqual(current.read_text().split(' ', 1)[1], pattern + '\n')
                self.assertEqual(saved.read_text(), pattern + '\n')

                before = current.read_text()
                replies, errors = await run('--load=1 1 A5')
                self.assertFalse(replies)
                self.assertEqual(errors[0].args, ('err_audio_tb_pattern_empty', ('A5', 1)))
                self.assertEqual(current.read_text(), before)

                legacy = path / 'instance-1-E1.pattern'
                legacy.write_text('D3\n')
                legacy.chmod(0o600)
                replies, errors = await run('--load=1 1 E1')
                self.assertFalse(errors)
                self.assertEqual(replies[0].args, ('msg_audio_tb_pattern_load', ('E1', 1)))
                self.assertTrue(current.read_text().endswith(' D3\n'))
                replies, errors = await run('1 E1 E3')
                self.assertFalse(replies)
                self.assertEqual(errors[0].args, ('err_audio_tb_pattern_usage',))
                self.assertEqual(legacy.read_text(), 'D3\n')

    def test_examples(self):
        self.assertTrue(valid_pattern('C#4000-0000-0000-0000'))
        self.assertTrue(valid_pattern('0000-0000-0000-0000'))
        self.assertTrue(valid_pattern('C0D0E0F0-G0A0B0C1-C#1D#1F#1G#1-A#100G8'))
        self.assertTrue(valid_pattern('C#400-0000-0000-0000'))
        self.assertTrue(valid_pattern('0000000000000000'))
        self.assertTrue(valid_pattern('XC#4!~CCD'))
        self.assertTrue(valid_pattern('XC#4~! C YC - D5 D'))
        self.assertTrue(valid_pattern('0'))
        for invalid in ('', ' - - ', 'X', 'Y0', '~C4', 'C4!!', 'C4~~', 'C#40000-0000-0000-0000',
                        'C#4000-0000-0000-000B9', 'C##4000-0000-0000-0000',
                        '00000000000000000', '0000-0000-0000-0000\n'):
            self.assertFalse(valid_pattern(invalid), invalid)

    def test_private_inbox_and_repeat(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            with patch.dict(os.environ, {'JC303_PATTERN_DIR': directory}):
                pattern = 'C#4000-0000-0000-0000'
                queue_pattern(1, 'A1', pattern)
                current = path / 'instance-1.current'
                first = current.read_text()
                self.assertEqual(first.split()[1], pattern)
                self.assertEqual((path / 'instance-1-A1.pattern').read_text(), pattern + '\n')
                self.assertEqual(current.stat().st_mode & 0o777, 0o600)
                queue_pattern(1, 'A1', pattern)
                self.assertNotEqual(first, current.read_text())
                with self.assertRaises(ValueError):
                    queue_pattern(1, '../', pattern)
                path.chmod(0o755)
                with self.assertRaises(PermissionError):
                    queue_pattern(1, 'A1', pattern)

    def test_group_files_use_setgid_and_dog_configuration(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            path.chmod(0o2770)
            values = {'audio_dj_control_gid': str(os.getegid()), 'audio_jc303_pattern_dir': directory}
            loader = Mock()
            loader.get_module.return_value.get_config_val.side_effect = values.__getitem__
            with patch.dict(os.environ, clear=True), patch.object(Application, 'LOADER', loader, create=True):
                queue_pattern(1, 'A1', 'C4')
                for name in ('instance-1-A1.pattern', 'instance-1.current'):
                    info = (path / name).stat()
                    self.assertEqual(info.st_mode & 0o777, 0o660)
                    self.assertEqual(info.st_gid, os.getegid())
                with patch('gdo.audio.dj_access.os.geteuid', return_value=os.geteuid() + 1):
                    self.assertEqual(read_patterns(1, 'A1'), [('A1', 'C4')])
                with patch.dict(os.environ, {'DJ_CONTROL_GID': ''}):
                    with self.assertRaises(PermissionError):
                        read_patterns(1, 'A1')
