import asyncio
import tempfile
import unittest
from pathlib import Path

from gdo.audio.method.mixxx import mixxx
from gdo.audio.mixxx_socket import mixxx_request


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

    async def test_rejects_truncated_or_unknown_protocol(self):
        self.response = b'{"ok":true,"v":1}'
        with self.assertRaises(ValueError):
            await mixxx_request('ping', self.path)
        self.response = b'{"ok":true,"v":2}\n'
        with self.assertRaises(ValueError):
            await mixxx_request('ping', self.path)

    def test_dog_route_requires_authenticated_owner(self):
        method = mixxx.__new__(mixxx)
        self.assertEqual(mixxx.gdo_trig(), 'mixxx')
        self.assertEqual(method.gdo_user_permission(), 'owner')
        self.assertTrue(method.gdo_needs_authentication())
        self.assertEqual(method.gdo_connectors().split(','), ['tcp', 'bash'])
