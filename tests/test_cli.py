"""The command: git ycad diff, comparing two files, --decimals and git
config, new and deleted files, usage.
"""

import shutil
import subprocess
import sys

import pytest
from helpers import FIXTURES, make_repo

from ycad.cli import git_version, main
from ycad.fcstd import read_file
from ycad.output import ARROW, GREEN, RED, RESET
from ycad.values import ftm


def test_git_version_returns_the_committed_file(tmp_path, monkeypatch):
    make_repo(tmp_path)
    monkeypatch.chdir(tmp_path)

    committed = git_version("bracket.FCStd")
    assert committed is not None, "the file is in the last commit"
    old = read_file(committed)

    assert ftm(old["shapes"]["Sketch001"]["Circle 1"]["radius"][0]) == "11.09"


def test_git_ycad_diff_compares_last_commit_with_disk(tmp_path, monkeypatch, capsys):
    make_repo(tmp_path)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["git-ycad", "diff", "bracket.FCStd"])

    main()

    printed = capsys.readouterr().out
    assert f"Radius: {RED}11.09{RESET} {ARROW} {GREEN}5.32{RESET} mm" in printed


def test_two_files_still_compare_directly(monkeypatch, capsys):
    v1 = str(FIXTURES / "bracket-v1.FCStd")
    v2 = str(FIXTURES / "bracket-v2.FCStd")
    monkeypatch.setattr(sys, "argv", ["git-ycad", v1, v2])

    main()

    assert "Circle 1" in capsys.readouterr().out


def test_decimals_flag(monkeypatch, capsys):
    v1, v2 = str(FIXTURES / "bracket-v1.FCStd"), str(FIXTURES / "bracket-v2.FCStd")
    monkeypatch.setattr(sys, "argv", ["git-ycad", "--decimals", "4", v1, v2])
    main()
    printed = capsys.readouterr().out
    assert f"Radius: {RED}11.0877{RESET} {ARROW} {GREEN}5.3209{RESET} mm" in printed


def test_decimals_from_git_config(tmp_path, monkeypatch, capsys):
    make_repo(tmp_path)
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "config", "ycad.decimals", "3"], check=True)
    monkeypatch.setattr(sys, "argv", ["git-ycad", "diff", "bracket.FCStd"])
    main()
    assert "11.088" in capsys.readouterr().out


def test_flag_beats_git_config(tmp_path, monkeypatch, capsys):
    make_repo(tmp_path)
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "config", "ycad.decimals", "3"], check=True)
    monkeypatch.setattr(
        sys, "argv", ["git-ycad", "diff", "--decimals", "1", "bracket.FCStd"]
    )
    main()
    assert f"Radius: {RED}11.1{RESET}" in capsys.readouterr().out


@pytest.mark.parametrize("bad", ["abc", "-1", "99", ""])
def test_bad_decimals_value_explains_itself(monkeypatch, bad):
    monkeypatch.setattr(
        sys, "argv", ["git-ycad", "a.FCStd", "b.FCStd", "--decimals", bad]
    )
    with pytest.raises(SystemExit, match="whole number from 0 to 10"):
        main()


def test_new_file_shows_everything_added(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", "-q"], check=True)
    shutil.copy(FIXTURES / "bracket-v1.FCStd", "new.FCStd")
    monkeypatch.setattr(sys, "argv", ["git-ycad", "diff", "new.FCStd"])
    main()
    captured = capsys.readouterr()
    assert "isn't in the last commit yet" in captured.err
    assert f"{GREEN}+ Body{RESET}" in captured.out


def test_deleted_file_shows_everything_removed(tmp_path, monkeypatch, capsys):
    make_repo(tmp_path)
    monkeypatch.chdir(tmp_path)
    (tmp_path / "bracket.FCStd").unlink()
    monkeypatch.setattr(sys, "argv", ["git-ycad", "diff", "bracket.FCStd"])
    main()
    captured = capsys.readouterr()
    assert "was deleted" in captured.err
    assert f"{RED}- Body{RESET}" in captured.out


def test_outside_a_repo_explains_how_to_compare(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    shutil.copy(FIXTURES / "bracket-v1.FCStd", "b.FCStd")
    monkeypatch.setattr(sys, "argv", ["git-ycad", "diff", "b.FCStd"])
    with pytest.raises(SystemExit, match="not inside a git repository"):
        main()


def test_no_arguments_prints_usage(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["git-ycad"])
    main()
    assert "usage:" in capsys.readouterr().out
