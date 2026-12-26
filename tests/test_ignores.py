from pathlib import Path

from dev_tools._core.ignores import is_secret_env_file, load_ignore_patterns


def test_secret_env_detection():
    assert is_secret_env_file(".env") is True
    assert is_secret_env_file(".env.local") is True
    assert is_secret_env_file(".env.example") is False
    assert is_secret_env_file(".env.template") is False


def test_load_ignore_patterns(tmp_path: Path):
    (tmp_path / ".ctxignore").write_text("# comment\nlogs/\nsecret.txt\n", encoding="utf-8")
    patterns = load_ignore_patterns(tmp_path)
    assert patterns == {"logs", "secret.txt"}
