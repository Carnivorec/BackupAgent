from __future__ import annotations

import os
import tarfile
from contextlib import ExitStack
from typing import IO, Any

import zstandard

from backup_agent.engine.walker import FSEntry


class Archiver:
    def __init__(self, output: IO[bytes], level: int, threads: int) -> None:
        compressor = zstandard.ZstdCompressor(level=level, threads=threads)
        self._exit_stack = ExitStack()
        self._zstd_stream: Any = compressor.stream_writer(output, closefd=False)
        self._tar = self._exit_stack.enter_context(
            tarfile.open(  # noqa: SIM115
                fileobj=self._zstd_stream,
                mode="w|",
                format=tarfile.PAX_FORMAT,
                encoding="utf-8",
                errors="surrogateescape",
            )
        )

    def add(self, entry: FSEntry) -> int:
        arcname = os.fsdecode(entry.rel_path)
        abs_path = os.fsdecode(entry.abs_path)
        if entry.kind == "dir":
            tarinfo = self._tar.gettarinfo(abs_path, arcname=arcname)
            self._tar.addfile(tarinfo)
            return 0
        if entry.kind == "symlink":
            tarinfo = self._tar.gettarinfo(abs_path, arcname=arcname)
            self._tar.addfile(tarinfo)
            return 0
        if entry.kind == "file":
            tarinfo = self._tar.gettarinfo(abs_path, arcname=arcname)
            with open(abs_path, "rb") as handle:
                self._tar.addfile(tarinfo, fileobj=handle)
            return int(entry.stat_result.st_size if entry.stat_result is not None else tarinfo.size)
        return 0

    def close(self) -> None:
        self._tar.close()
        self._zstd_stream.flush(zstandard.FLUSH_FRAME)
        self._zstd_stream.close()
        self._exit_stack.close()
