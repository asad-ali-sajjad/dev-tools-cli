from pathlib import Path

from dev_tools._core.safety import is_unsafe_root, is_within_root


def test_unsafe_roots():
    assert is_unsafe_root(Path.home()) is True
    assert is_unsafe_root(Path(Path.home().anchor)) is True


def test_within_root(tmp_path: Path):
    child = tmp_path / "src" / "app.py"
    child.parent.mkdir(parents=True)
    child.write_text("print('ok')", encoding="utf-8")
    assert is_within_root(child, tmp_path) is True
    assert is_within_root(tmp_path.parent, tmp_path) is False
