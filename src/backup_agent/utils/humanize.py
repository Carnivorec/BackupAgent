from __future__ import annotations

UNITS = ["B", "KiB", "MiB", "GiB", "TiB", "PiB"]


def humanize_bytes(value: int) -> str:
    size = float(value)
    for unit in UNITS:
        if size < 1024 or unit == UNITS[-1]:
            if unit == "B":
                return f"{int(size)} {unit}"
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{value} B"
