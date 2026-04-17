from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from backup_agent.storage.base import ArchiveInfo


def test_local_storage_open_finalize_and_list_archives(tmp_path: Path) -> None:
    from backup_agent.storage.local import LocalStorage

    storage = LocalStorage(tmp_path)
    handle, final_path = storage.open_write("demo-20260417T010203.tar.zst")
    handle.write(b"payload")
    handle.flush()
    storage.fsync(handle)
    handle.close()

    tmp_pathname = Path(handle.name)
    assert tmp_pathname.name.endswith(".part")

    storage.finalize(tmp_pathname, final_path)

    archives = storage.list_archives(storage.build_name_pattern("demo-{timestamp}.tar.zst"))

    assert final_path.exists()
    assert len(archives) == 1
    assert archives[0].path == final_path
    assert archives[0].size == 7


def test_local_storage_delete_archive_moves_files_into_delete_folder(tmp_path: Path) -> None:
    from backup_agent.storage.local import LocalStorage

    storage = LocalStorage(tmp_path)
    archive = tmp_path / "demo-20260417T010203.tar.zst"
    archive.write_bytes(b"payload")
    archive.with_suffix(archive.suffix + ".sha256").write_text("sha", encoding="utf-8")
    archive.with_suffix(archive.suffix + ".manifest.json").write_text("{}", encoding="utf-8")

    info = ArchiveInfo(path=archive, mtime=datetime.now(tz=UTC), size=archive.stat().st_size)
    storage.delete_archive(info)

    delete_dir = tmp_path / ".delete"
    assert not archive.exists()
    assert (delete_dir / archive.name).exists()
    assert (delete_dir / f"{archive.name}.sha256").exists()
    assert (delete_dir / f"{archive.name}.manifest.json").exists()
