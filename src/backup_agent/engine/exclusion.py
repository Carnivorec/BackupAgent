from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from backup_agent.errors import ConfigError

if TYPE_CHECKING:
    from backup_agent.config.schema import ExcludeRules


def glob_to_regex_bytes(pattern: bytes) -> bytes:
    result = bytearray(b"^")
    index = 0
    length = len(pattern)
    while index < length:
        if pattern[index : index + 3] == b"**/":
            result.extend(b"(?:.*/)?")
            index += 3
            continue
        if pattern[index : index + 3] == b"/**":
            result.extend(b"(?:/.*)?")
            index += 3
            continue
        token = pattern[index : index + 2]
        byte = pattern[index : index + 1]
        if token == b"**":
            result.extend(b".*")
            index += 2
            continue
        if byte == b"*":
            result.extend(b"[^/]*")
            index += 1
            continue
        if byte == b"?":
            result.extend(b"[^/]")
            index += 1
            continue
        if byte == b"[":
            end = index + 1
            if end < length and pattern[end : end + 1] in {b"!", b"^"}:
                end += 1
            while end < length and pattern[end : end + 1] != b"]":
                end += 1
            if end >= length:
                raise ValueError(f"invalid glob pattern: {pattern!r}")
            char_class = bytearray(b"[")
            inner = pattern[index + 1 : end]
            if inner[:1] == b"!":
                char_class.extend(b"^")
                inner = inner[1:]
            elif inner[:1] == b"^":
                char_class.extend(b"\\^")
                inner = inner[1:]
            char_class.extend(inner)
            char_class.extend(b"]")
            result.extend(char_class)
            index = end + 1
            continue
        result.extend(re.escape(byte))
        index += 1
    result.extend(b"$")
    return bytes(result)


def _compile_glob_list(patterns: list[str]) -> list[re.Pattern[bytes]]:
    compiled: list[re.Pattern[bytes]] = []
    for pattern in patterns:
        try:
            regex = glob_to_regex_bytes(pattern.encode("utf-8"))
            compiled.append(re.compile(regex, flags=re.DOTALL))
        except re.error as exc:
            raise ConfigError(f"invalid glob pattern: {pattern!r}") from exc
        except ValueError as exc:
            raise ConfigError(str(exc)) from exc
    return compiled


def _compile_regex_list(patterns: list[str]) -> list[re.Pattern[bytes]]:
    compiled: list[re.Pattern[bytes]] = []
    for pattern in patterns:
        try:
            compiled.append(re.compile(pattern.encode("utf-8"), flags=re.DOTALL))
        except re.error as exc:
            raise ConfigError(f"invalid regex pattern: {pattern!r}") from exc
    return compiled


@dataclass
class Excluder:
    rules: "ExcludeRules"
    _file_globs: list[re.Pattern[bytes]] = field(init=False)
    _dir_globs: list[re.Pattern[bytes]] = field(init=False)
    _regexes: list[re.Pattern[bytes]] = field(init=False)
    _prefixes: tuple[bytes, ...] = field(init=False)
    _matched_paths: set[bytes] = field(init=False, default_factory=set)

    def __post_init__(self) -> None:
        self._file_globs = _compile_glob_list(self.rules.file_globs)
        self._dir_globs = _compile_glob_list(self.rules.dir_globs)
        self._regexes = _compile_regex_list(self.rules.regexes)
        prefixes = [prefix.encode("utf-8") for prefix in self.rules.path_prefixes]
        self._prefixes = tuple(sorted(prefixes, key=len, reverse=True))
        self._matched_paths = set()

    def match_dir(self, rel_path: bytes) -> bool:
        return self._match(rel_path, is_dir=True)

    def match_file(self, rel_path: bytes) -> bool:
        return self._match(rel_path, is_dir=False)

    def stats(self) -> dict[str, int]:
        return {
            "file_globs": len(self._file_globs),
            "dir_globs": len(self._dir_globs),
            "regexes": len(self._regexes),
            "prefixes": len(self._prefixes),
            "matched_paths": len(self._matched_paths),
        }

    def _match(self, rel_path: bytes, *, is_dir: bool) -> bool:
        if self._matches_prefix(rel_path):
            self._matched_paths.add(rel_path)
            return True
        globs = self._dir_globs if is_dir else self._file_globs
        for pattern in globs:
            if pattern.match(rel_path):
                self._matched_paths.add(rel_path)
                return True
        for pattern in self._regexes:
            if pattern.search(rel_path):
                self._matched_paths.add(rel_path)
                return True
        return False

    def _matches_prefix(self, rel_path: bytes) -> bool:
        for prefix in self._prefixes:
            directory_name = prefix[:-1] if prefix.endswith(b"/") else prefix
            if rel_path == directory_name or rel_path.startswith(prefix):
                return True
        return False
