"""Private local STT transport; the model still runs in Audio's Qwen worker."""

import argparse
import asyncio
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import socket
import stat
import struct
import sys

from gdo.audio.stt_services import PROFILES, service_model

STATUS = b'STAT?\n'
BUSY = struct.pack('<I', 0xfffffffe)
ERROR = struct.pack('<I', 0xffffffff)
MAX_REPLY = 32 * 1024
MAX_PCM = 640_000


class Supervisor:
    def __init__(self):
        self.worker = None
        self.state = 'loading'
        self.last_success = None
        self.failed = asyncio.Event()

    async def client(self, reader, writer):
        try:
            async with asyncio.timeout(2):
                header = await reader.readexactly(6)
                if header == STATUS:
                    report = dict(state=self.state, queued=0, last_success=self.last_success)
                    writer.write(json.dumps(report).encode('ascii') + b'\n')
                    await writer.drain()
                    return
                language, size = struct.unpack('<2sI', header)
                if not language.isalpha() or not language.islower() or not 0 < size <= MAX_PCM or size % 2:
                    return
                if self.state != 'ready':
                    writer.write(BUSY if self.state in ('loading', 'busy') else ERROR)
                    await writer.drain()
                    return
                self.state = 'busy'
                try:
                    body = await reader.readexactly(size)
                except BaseException:
                    self.state = 'ready'
                    raise
            try:
                async with asyncio.timeout(55):
                    self.worker.stdin.write(header + body)
                    await self.worker.stdin.drain()
                    reply = await self.worker.stdout.readexactly(4)
                    length, = struct.unpack('<I', reply)
                    if reply != ERROR:
                        if length > MAX_REPLY:
                            raise ValueError('invalid worker reply')
                        reply += await self.worker.stdout.readexactly(length)
                        self.last_success = datetime.now(timezone.utc).isoformat(timespec='seconds')
            except (OSError, EOFError, ValueError):
                self.state = 'failed'
                self.failed.set()
                reply = ERROR
            else:
                self.state = 'ready'
            writer.write(reply)
            async with asyncio.timeout(1):
                await writer.drain()
        except (OSError, EOFError):
            pass
        finally:
            writer.close()


async def serve(path, command):
    parent = path.parent.lstat()
    if not stat.S_ISDIR(parent.st_mode) or parent.st_uid != os.getuid() or stat.S_IMODE(parent.st_mode) != 0o700:
        raise PermissionError('STT socket requires an owned 0700 directory')
    supervisor = Supervisor()
    # asyncio may unlink an existing socket before binding. Bind explicitly so
    # a duplicate launcher cannot replace a live endpoint.
    with socket.socket(socket.AF_UNIX) as sock:
        sock.bind(str(path))
        try:
            path.chmod(0o600)
            server = await asyncio.start_unix_server(supervisor.client, sock=sock, cleanup_socket=False)
            async with server:
                worker = await asyncio.create_subprocess_exec(*command, stdin=asyncio.subprocess.PIPE,
                                                               stdout=asyncio.subprocess.PIPE)
                supervisor.worker = worker
                try:
                    async with asyncio.timeout(120):
                        if await worker.stdout.readexactly(4) != b'STT\n':
                            raise RuntimeError('STT worker readiness response invalid')
                    supervisor.state = 'ready'
                    tasks = [asyncio.create_task(worker.wait()), asyncio.create_task(supervisor.failed.wait())]
                    try:
                        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                    finally:
                        for task in tasks:
                            task.cancel()
                        await asyncio.gather(*tasks, return_exceptions=True)
                    raise RuntimeError('STT worker exited or lost protocol synchronization')
                finally:
                    if worker.returncode is None:
                        worker.kill()
                    await worker.wait()
        finally:
            path.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('socket', type=Path)
    parser.add_argument('--worker-python', default=sys.executable)
    parser.add_argument('--profile', required=True, choices=PROFILES)
    parser.add_argument('--model', type=Path, default=os.environ.get('MIRA_QWEN_ASR_MODEL'))
    args = parser.parse_args()
    command = [args.worker_python, '-m', 'gdo.audio.qwen_worker', '--model',
               str(args.model or service_model(args.profile))]
    asyncio.run(serve(args.socket, command))


if __name__ == '__main__':
    main()
