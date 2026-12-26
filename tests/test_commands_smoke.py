from pathlib import Path

from dev_tools import cli
from dev_tools.commands import ctx, todo, tree_md


def test_tree_md_writes_structure(tmp_path: Path, monkeypatch):
    (tmp_path / "app.py").write_text("x = 1\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    tree_md.main(["-o", "STRUCTURE.md"])
    out = (tmp_path / "STRUCTURE.md").read_text(encoding="utf-8")
    assert "app.py" in out


def test_ctx_writes_bundle_no_clip(tmp_path: Path, monkeypatch):
    (tmp_path / "main.py").write_text("print('hi')\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    ctx.main(["--no-clip", "-o", "CONTEXT.md"])
    out = (tmp_path / "CONTEXT.md").read_text(encoding="utf-8")
    assert "main.py" in out


def test_todo_strict_exit_code(tmp_path: Path, monkeypatch):
    (tmp_path / "buggy.py").write_text("# FIXME: broken auth\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    code = todo.main(["--strict"])
    assert code == 1


def test_unified_cli_help(capsys):
    rc = cli.main(["--help"])
    captured = capsys.readouterr()
    assert rc == 0
    assert "clean-repo" in captured.out
