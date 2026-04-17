from __future__ import annotations

import pytest
from pydantic import ValidationError

from backup_agent.config.schema import ExcludeRules


def test_empty_rules_exclude_nothing() -> None:
    from backup_agent.engine.exclusion import Excluder

    excluder = Excluder(ExcludeRules())

    assert excluder.match_dir(b"logs") is False
    assert excluder.match_file(b"logs/app.log") is False


def test_prefix_auto_appends_trailing_slash() -> None:
    from backup_agent.engine.exclusion import Excluder

    rules = ExcludeRules(path_prefixes=["logs"])
    excluder = Excluder(rules)

    assert excluder.match_dir(b"logs") is True
    assert excluder.match_file(b"logs/app.log") is True
    assert excluder.match_file(b"logs2/app.log") is False


def test_double_star_glob_matches_any_depth() -> None:
    from backup_agent.engine.exclusion import Excluder

    excluder = Excluder(ExcludeRules(file_globs=["**/*.log"]))

    assert excluder.match_file(b"app.log") is True
    assert excluder.match_file(b"nested/path/app.log") is True
    assert excluder.match_file(b"nested/path/app.txt") is False


def test_dir_glob_prunes_subtree_without_affecting_files() -> None:
    from backup_agent.engine.exclusion import Excluder

    excluder = Excluder(ExcludeRules(dir_globs=["**/node_modules"]))

    assert excluder.match_dir(b"frontend/node_modules") is True
    assert excluder.match_file(b"frontend/node_modules/file.js") is False


def test_regex_is_applied_to_raw_bytes_without_utf8_crash() -> None:
    from backup_agent.engine.exclusion import Excluder

    excluder = Excluder(ExcludeRules(regexes=[r"^foo/"]))

    assert excluder.match_file(b"foo/\xff\xfe.bin") is True
    assert excluder.match_file(b"bar/\xff\xfe.bin") is False


def test_invalid_glob_is_rejected() -> None:
    with pytest.raises(ValidationError, match="invalid glob pattern"):
        ExcludeRules(file_globs=["[broken"])


def test_invalid_regex_is_rejected() -> None:
    with pytest.raises(ValidationError):
        ExcludeRules(regexes=["("])


def test_duplicate_matches_count_once() -> None:
    from backup_agent.engine.exclusion import Excluder

    excluder = Excluder(ExcludeRules(file_globs=["**/*.log"], path_prefixes=["logs/"]))

    assert excluder.match_file(b"logs/app.log") is True
    assert excluder.stats()["matched_paths"] == 1
