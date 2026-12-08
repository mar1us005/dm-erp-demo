import os

from config.envfile import load_env


def test_reads_values_and_skips_comments(tmp_path, monkeypatch):
    monkeypatch.delenv("ERP_TEST_VALUE", raising=False)
    path = tmp_path / ".env"
    path.write_text("# comentariu\n\nERP_TEST_VALUE=a=b\n", encoding="utf-8")
    load_env(path)
    assert os.environ["ERP_TEST_VALUE"] == "a=b"


def test_real_environment_wins(tmp_path, monkeypatch):
    monkeypatch.setenv("ERP_TEST_VALUE", "din-sistem")
    path = tmp_path / ".env"
    path.write_text("ERP_TEST_VALUE=din-fisier\n", encoding="utf-8")
    load_env(path)
    assert os.environ["ERP_TEST_VALUE"] == "din-sistem"


def test_missing_file_is_ignored(tmp_path):
    load_env(tmp_path / "lipsa.env")
