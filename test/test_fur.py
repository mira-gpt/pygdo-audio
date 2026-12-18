import socket
import tempfile
import unittest
from importlib import import_module
from pathlib import Path

from gdo.audio.method.fur import encode_request, fur, request


class FurnaceTest(unittest.TestCase):
    def test_pattern_aliases(self):
        for action in ('new', 'copy', 'prev', 'clear'):
            cls = getattr(import_module(f'gdo.audio.method.fur_{action}'), f'fur_{action}')
            self.assertEqual(f'fur.{action}', cls.gdo_trig())
            self.assertTrue(issubclass(cls, fur))
            self.assertEqual(f'{action} 2'.encode(), encode_request(f'{action} 2'))
            for arg in ('', '0', '-1', '1 2', '1\nplay', '1000'):
                with self.assertRaises(ValueError):
                    encode_request(f'{action} {arg}')

    def test_owner_only(self):
        method = fur.__new__(fur)
        self.assertEqual('tcp,bash', method.gdo_connectors())
        self.assertTrue(method.gdo_needs_authentication())
        self.assertEqual('owner', method.gdo_user_permission())

    def test_commands(self):
        self.assertEqual(b'sync 2', encode_request('sync 2'))
        for invalid in ('sync 3', 'play 2'):
            with self.assertRaises(ValueError):
                encode_request(invalid)
        self.assertEqual(b'melody', encode_request('melody'))
        self.assertEqual(b'melody 2', encode_request('melody 2'))
        self.assertEqual(b'melody64 2', encode_request('melody64 2'))
        for invalid in ('melody 0', 'melody 1 play', 'melody -1'):
            with self.assertRaises(ValueError):
                encode_request(invalid)
        for text, payload in [(None, b'status'), ('play', b'play 1'), ('stop', b'play 0'),
                              ('sync 0', b'sync 0'), ('vol 300', b'vol 300'), ('channel 1', b'channel 1'),
                              ('mute 2 0', b'mute 2 0'), ('pattern 3 10', b'pattern 3 16'),
                              ('pattern 4 fF', b'pattern 4 255')]:
            self.assertEqual(payload, encode_request(text))

    def test_invalid(self):
        for text in ['vol -1', 'vol 301', 'play 2', 'sync', 'mute 0 1', 'mute 1 2',
                     'channel -1', 'pattern 0 01', 'pattern 1 100', 'status\nplay', 'load /tmp/x']:
            with self.assertRaises(ValueError):
                encode_request(text)

    def test_reject_exposed_socket(self):
        with tempfile.TemporaryDirectory() as tmp, socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as sock:
            path = Path(tmp) / 'furnace.sock'
            sock.bind(str(path))
            path.chmod(0o666)
            with self.assertRaises(PermissionError):
                request(b'status', Path(tmp), None)
