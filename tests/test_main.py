import sys

from healer.__main__ import main


def test_checking_a_file_that_is_not_there_prints_one_line(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["healer", "check", str(tmp_path / "missing.yaml")])
    assert main() == 2
    shown = capsys.readouterr()
    assert shown.out == ""
    assert shown.err.startswith("Can't read") and shown.err.count("\n") == 1
