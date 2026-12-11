import unittest
from unittest.mock import AsyncMock, patch

from gdo.audio.dj_timeline import parse_clock, parse_keyframes
from gdo.audio.method.dj_flt_bass import dj_flt_bass
from gdo.audio.method.dj_seek import dj_seek
from gdo.audio.method.tb_cutoff import tb_cutoff
from gdo.audio.method.tb_decay import tb_decay
from gdo.audio.method.tb_distortion import tb_distortion
from gdo.audio.method.tb_env import tb_env
from gdo.audio.method.tb_resonance import tb_resonance
from gdo.audio.method.tb_speed import tb_speed
from gdo.audio.tb_timeline import parse_offset_points
from gdo.base.Application import Application
from gdo.base.Parser import Parser
from gdo.base.Render import Mode


class DjTimelineTest(unittest.TestCase):
    def test_microsecond_time_formats(self):
        self.assertEqual(parse_clock('00:34:23.222435'), 2_063_222_435)
        self.assertEqual(parse_clock('00:00:00.000123'), parse_clock('..123'))
        self.assertEqual(parse_clock('00:00:08..123'), 8_000_123)
        for value in ('00:61:00.123456', '1.000000', '00:00:10.123', '..1234567', '-..123'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_clock(value)

    def test_bass_curve_chains_relative_keyframes_without_float_rounding(self):
        self.assertEqual(parse_keyframes('00:00:12.000000 20% +.433434 55% +..123 100%'),
                         [[12_000_000, .2], [12_433_434, .55], [12_433_557, 1.]])
        for points in ('..0 20% +..0 80%', '..0 101%', '..0 10', '+..3 4%', '..0 5% +..1'):
            with self.subTest(points=points), self.assertRaises(ValueError):
                parse_keyframes(points)

    def test_tb_distortion_adds_offsets(self):
        self.assertEqual(parse_offset_points('+..20 1.0 +..20 0.9 +..20 0.8', 'tb_distortion'),
                         [[20, 1.0], [40, .9], [60, .8]])
        self.assertEqual(parse_offset_points('+..0 0 +.5 0.8 +..20 0.7', 'tb_distortion'),
                         [[0, 0.0], [500_000, .8], [500_020, .7]])
        for points in ('-..0 1.0', '+..20 1.01', '+..20 NaN', '+..20 1.0 +..0 .9',
                       '+..20 1.0 +..0 0.9', '+..20'):
            with self.subTest(points=points), self.assertRaises(ValueError):
                parse_offset_points(points, 'tb_distortion')

    def test_tb_speed_uses_whole_bpm(self):
        self.assertEqual(parse_offset_points('+..10 140 +..10 130', 'tb_speed'), [[10, 140], [20, 130]])
        for points in ('+..10 19', '+..10 301', '+..10 140.5', '+..10 140 +..0 130'):
            with self.subTest(points=points), self.assertRaises(ValueError):
                parse_offset_points(points, 'tb_speed')

    def test_tb_cutoff_uses_the_same_offsets(self):
        self.assertEqual(parse_offset_points('..30 0.0 ..50 1.0', 'tb_cutoff'), [[30, 0.0], [80, 1.0]])
        self.assertEqual(parse_offset_points('0 0.0 +..50 1.0', 'tb_cutoff'), [[0, 0.0], [50, 1.0]])
        self.assertEqual(parse_offset_points('+..0 0.0 +..50 1.0', 'tb_cutoff'), [[0, 0.0], [50, 1.0]])
        self.assertEqual(tb_cutoff.gdo_trig(), 'tb.cutoff')

    def test_routes_require_authenticated_owner(self):
        self.assertEqual(dj_seek.gdo_trig(), 'seek')
        self.assertEqual(dj_seek.gdo_trigger(), 'dj.seek')
        self.assertEqual(dj_flt_bass.gdo_trig(), 'dj.flt.bass')
        for cls in (dj_seek, dj_flt_bass):
            route = cls.__new__(cls)
            self.assertTrue(route.gdo_needs_authentication())
            self.assertEqual(route.gdo_user_permission(), 'owner')
            self.assertEqual(route.gdo_connectors(), 'tcp,bash')

    def test_named_target_does_not_consume_a_positional_keyframe(self):
        with patch.object(Application, 'get_mode', return_value=Mode.render_txt):
            route = dj_flt_bass()
            route._raw_args.add_cli_line(['1', '--deck=2', '00:00:12.000000', '20%', '+.433434', '55%'])
            self.assertEqual(route.param_value('ref_deck'), 1)
            self.assertEqual(route.param_value('deck', throw=False), 2)
            self.assertEqual(parse_keyframes(route.param_val('points')), [[12_000_000, .2], [12_433_434, .55]])


class TbDistortionTest(unittest.IsolatedAsyncioTestCase):
    async def test_dispatches_each_filter_and_envelope_control(self):
        parser = Parser(Mode.render_txt, None, None, None, None)
        for cls, name in ((tb_resonance, 'resonance'), (tb_env, 'env'), (tb_decay, 'decay')):
            with self.subTest(control=name):
                trigger = f'tb.{name}'
                self.assertEqual(cls.gdo_trig(), trigger)
                self.assertEqual(cls.__new__(cls).gdo_user_permission(), 'owner')
                with patch.object(Application, 'get_mode', return_value=Mode.render_txt), \
                        patch.object(Parser, 'get_method', return_value=cls()), \
                        patch.object(cls, 'schedule', new_callable=AsyncMock) as schedule:
                    method = parser.parse_line(f'{trigger} +..0 0.2 +.5 0.8 --instance=2')
                    await method.gdo_execute()
                schedule.assert_awaited_once_with('curve', {
                    'ref_deck': 1, 'deck': 2, 'control': f'tb_{name}',
                    'points': [[0, .2], [500_000, .8]],
                })
                with self.assertRaises(ValueError):
                    parse_offset_points('+..0 1.01', f'tb_{name}')

    async def test_dispatches_mixxx_deck_relative_curve(self):
        parser = Parser(Mode.render_txt, None, None, None, None)
        for instance, flag in ((1, ''), (3, ' --instance=3')):
            with patch.object(Application, 'get_mode', return_value=Mode.render_txt), \
                    patch.object(Parser, 'get_method', return_value=tb_distortion()) as lookup, \
                    patch.object(tb_distortion, 'schedule', new_callable=AsyncMock) as schedule:
                # The connector consumes its leading trigger before parsing.
                method = parser.parse_line('tb.distortion +..20 1.0 +..20 0.9 +..20 0.8' + flag)
                await method.gdo_execute()
            lookup.assert_called_once_with('tb.distortion')
            schedule.assert_awaited_once_with('curve', {
                'ref_deck': 1, 'deck': instance, 'control': 'tb_distortion',
                'points': [[20, 1.0], [40, .9], [60, .8]],
            })

    async def test_dispatches_tempo_curve(self):
        parser = Parser(Mode.render_txt, None, None, None, None)
        with patch.object(Application, 'get_mode', return_value=Mode.render_txt), \
                patch.object(Parser, 'get_method', return_value=tb_speed()), \
                patch.object(tb_speed, 'schedule', new_callable=AsyncMock) as schedule:
            method = parser.parse_line('tb.speed +..10 140 +..10 130')
            await method.gdo_execute()
        schedule.assert_awaited_once_with('curve', {
            'ref_deck': 1, 'deck': 1, 'control': 'tb_speed',
            'points': [[10, 140], [20, 130]],
        })
