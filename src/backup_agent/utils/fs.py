from __future__ import annotations

import os
import shutil
from contextlib import suppress
from pathlib import Path

DELETE_DIRNAME = ".delete"


def ensure_dir(path: Path, mode: int = 0o750) -> None:
    path.mkdir(parents=True, exist_ok=True)
    with suppress(PermissionError):
        os.chmod(path, mode)


def get_disk_usage(path: Path) -> tuple[int, int]:
    usage = shutil.disk_usage(path)
    return usage.free, usage.total


def atomic_write_bytes(path: Path, data: bytes, mode: int = 0o640) -> None:
    ensure_dir(path.parent)
    tmp_path = path.with_name(f".{path.name}.tmp")
    with tmp_path.open("wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp_path, path)
    with suppress(PermissionError):
        os.chmod(path, mode)
    fsync_dir(path.parent)


def fsync_dir(path: Path) -> None:
    if os.name == "nt":
        return
    dir_fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(dir_fd)
    finally:
        os.close(dir_fd)


def is_within(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
    except ValueError:
        return False
    return True


def move_to_delete(path: Path) -> Path:
    delete_dir = path.parent / DELETE_DIRNAME
    ensure_dir(delete_dir)
    candidate = delete_dir / path.name
    if not candidate.exists():
        path.rename(candidate)
        return candidate
    stem = path.stem
    suffix = path.suffix
    for index in range(1, 1000):
        candidate = delete_dir / f"{stem}.{index}{suffix}"
        if not candidate.exists():
            path.rename(candidate)
            return candidate
    raise RuntimeError(f"cannot move {path} into {delete_dir}")
