import unittest
from importlib import import_module

from gdo.audio.method.sid import encode_request, sid


class SidTest(unittest.TestCase):
    def test_aliases_and_permissions(self):
        for action in 'status play stop next prev restart tune bpm sync'.split():
            cls = getattr(import_module(f'gdo.audio.method.sid_{action}'), f'sid_{action}')
            self.assertTrue(issubclass(cls, sid))
            self.assertEqual(cls.gdo_trig(), f'sid.{action}')
            method = cls.__new__(cls)
            self.assertEqual(method.gdo_user_permission(), 'owner')
            self.assertTrue(method.gdo_needs_authentication())
            self.assertEqual(method.gdo_connectors(), 'tcp,bash')

    def test_commands(self):
        self.assertEqual(encode_request(''), b'status')
        for cmd in ('play', 'stop', 'restart', 'next', 'prev', 'tune 256', 'sync off',
                    'sync follow', 'bpm 20', 'bpm 400', 'bpm 116.55'):
            self.assertEqual(encode_request(cmd), cmd.encode())
        self.assertEqual(encode_request('sync 1'), b'sync follow')
        self.assertEqual(encode_request('sync 0'), b'sync off')
        for cmd in ('play 1', 'sync lead', 'tune 0', 'tune 257', 'bpm nan', 'bpm 401',
                    'bpm 19.99', 'status\nstop', 'load /tmp/song.sid'):
            with self.assertRaises(ValueError):
                encode_request(cmd)
