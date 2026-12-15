from pathlib import Path

import pytest

from croft_python.navigation import find_next, parse_goto_line, quick_file_matches


def test_quick_file_search_ranks_filename_and_skips_vendor(tmp_path: Path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "map.py").write_text("one")
    (tmp_path / "src" / "make.py").write_text("two")
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "map.py").write_text("hidden")
    matched = quick_file_matches(tmp_path, "map.py")
    assert [path.relative_to(tmp_path).as_posix() for path in matched] == ["src/map.py"]
    assert quick_file_matches(tmp_path, "src/m")[:2]


def test_goto_line_one_based():
    assert parse_goto_line(":20:7") == (20, 7)
    assert parse_goto_line("3") == (3, 1)
    with pytest.raises(ValueError):
        parse_goto_line("abc")


def test_find_next_wraps_and_tracks_rows():
    text = "hello\nworld hello\n"
    first = find_next(text, "hello")
    assert (first.row, first.start) == (0, 0)
    second = find_next(text, "HELLO", 0, 1)
    assert (second.row, second.start) == (1, 6)
    assert find_next(text, "hello", 2, 0) == first
    assert find_next(text, "") is None
