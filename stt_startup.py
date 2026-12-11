"""Probe and start missing Audio STT supervisors from Dog, without audio capture."""

import asyncio
import fcntl
import os
from pathlib import Path
import stat
import sys
import time

from gdo.audio.stt_services import PROFILES, USABLE, probe_socket, service_socket
from gdo.base.Application import Application
from gdo.base.Logger import Logger


def worker_python():
    if configured := os.environ.get('PYGDO_STT_PYTHON'):
        return str(Path(configured).expanduser())
    venv = Path.home() / '.local/venvs/pygdo-qwen-asr/bin/python'
    return str(venv) if venv.is_file() else sys.executable


async def socket_is_free(path):
    """Only retire an owned socket after an explicit connection refusal."""
    try:
        before = path.lstat()
    except FileNotFoundError:
        return True
    if not stat.S_ISSOCK(before.st_mode) or before.st_uid != os.getuid():
        raise PermissionError('unexpected STT socket path')
    try:
        async with asyncio.timeout(1):
            _, writer = await asyncio.open_unix_connection(path)
    except ConnectionRefusedError:
        after = path.lstat()
        if (before.st_dev, before.st_ino) != (after.st_dev, after.st_ino):
            return False
        path.rename(path.with_name(f'{path.name}.stale-{time.time_ns()}'))
        return True
    except FileNotFoundError:
        return True
    else:
        writer.close()
        return False


async def start_supervisor(profile, path):
    log_path = path.with_name('startup.log')
    flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW | os.O_NONBLOCK
    fd = os.open(log_path, flags, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise PermissionError('unexpected STT log path')
        return await asyncio.create_subprocess_exec(
            sys.executable, '-m', 'gdo.audio.stt_daemon', str(path), '--profile', profile,
            '--worker-python', worker_python(), cwd=Application.file_path(),
            stdin=asyncio.subprocess.DEVNULL, stdout=fd, stderr=fd, start_new_session=True,
        )
    finally:
        os.close(fd)


async def wait_ready(profile, path, process):
    for _ in range(125):
        if process.returncode is not None:
            Logger.warning(f'Audio STT {profile}: startup failed (exit {process.returncode}; see the private startup.log).')
            return
        if (state := await probe_socket(path)) in USABLE:
            Logger.message(f'Audio STT {profile}: {state}.')
            return
        await asyncio.sleep(1)
    Logger.warning(f'Audio STT {profile}: no ready response yet; see the private startup.log.')


async def ensure_service(profile, path):
    try:
        if (state := await probe_socket(path)) != 'unavailable':
            Logger.message(f'Audio STT {profile}: {state} (already running).')
            return
        path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        info = path.parent.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
            raise PermissionError('STT profile directory must be owned and private')
        lock_path = path.with_name(path.name + '.startup.lock')
        lock = os.open(lock_path, os.O_CREAT | os.O_RDWR | os.O_CLOEXEC | os.O_NOFOLLOW, 0o600)
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if not await socket_is_free(path):
                Logger.warning(f'Audio STT {profile}: an existing listener did not answer the status probe; left alone.')
                return
            process = await start_supervisor(profile, path)
            Logger.message(f'Audio STT {profile}: supervisor started, waiting for the model.')
            # Keep the startup lock until the child has bound its socket.
            for _ in range(40):
                if path.exists() or process.returncode is not None:
                    break
                await asyncio.sleep(.05)
        finally:
            os.close(lock)
        await wait_ready(profile, path, process)
    except BlockingIOError:
        Logger.message(f'Audio STT {profile}: another startup is in progress.')
    except (OSError, ValueError, RuntimeError) as error:
        Logger.warning(f'Audio STT {profile}: could not start ({type(error).__name__}).')


async def ensure_services():
    paths = {}
    for profile in PROFILES:
        paths.setdefault(service_socket(profile), profile)
    await asyncio.gather(*(ensure_service(profile, path) for path, profile in paths.items()))
