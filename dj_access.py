import os
import stat
from pathlib import Path

from gdo.base.Application import Application


def audio_control_setting(env_key: str, config_key: str) -> str:
    if env_key in os.environ:
        return os.environ[env_key]
    loader = getattr(Application, 'LOADER', None)
    audio = loader.get_module('audio') if loader is not None else None
    return (audio.get_config_val(config_key) if audio is not None else None) or ''


def control_gid() -> int | None:
    value = audio_control_setting('DJ_CONTROL_GID', 'audio_dj_control_gid')
    if not value:
        return None
    if not value.isascii() or not value.isdecimal() or len(value) > 10:
        raise PermissionError('DJ_CONTROL_GID must be a numeric Unix group ID')
    gid = int(value)
    if gid == 0xFFFFFFFF or gid not in {os.getegid(), *os.getgroups()}:
        raise PermissionError('DJ_CONTROL_GID must belong to this process')
    return gid


def check_control_directory(path: Path, gid: int | None) -> None:
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode):
        raise PermissionError('DJ control directory must be a directory, not a symlink')
    if gid is None:
        allowed = info.st_uid == os.geteuid() and not info.st_mode & 0o077
    else:
        allowed = info.st_gid == gid and info.st_mode & 0o2077 == 0o2070
    if not allowed:
        raise PermissionError('DJ control directory must be private or explicitly shared with mode 2770')


def permitted_control_file(info: os.stat_result, gid: int | None) -> bool:
    if gid is None:
        return info.st_uid == os.geteuid() and not info.st_mode & 0o077
    return info.st_gid == gid and not info.st_mode & 0o017 and info.st_mode & 0o040 != 0
