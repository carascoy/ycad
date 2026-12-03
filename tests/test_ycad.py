import shutil
import subprocess
import sys
from pathlib import Path

from ycad import (
    ARROW,
    GREEN,
    RED,
    RESET,
    ftm,
    git_version,
    main,
    read_circles,
    show_changes,
)

FIXTURES = Path(__file__).parent / "fixtures"


def test_finds_the_circle():
    path = "tests/fixtures/bracket-v1.FCStd"
    circles = read_circles(path)
    assert "Sketch001 > 1-Circle" in circles


def test_show_radius_change(capsys):
    old = read_circles("tests/fixtures/bracket-v1.FCStd")
    new = read_circles("tests/fixtures/bracket-v2.FCStd")
    show_changes(old, new)

    printed = capsys.readouterr().out

    assert "Sketch001 > 1-Circle: Changed" in printed
    assert f"radius: {RED}11.09{RESET} {ARROW} {GREEN}5.32{RESET} mm" in printed


def test_same_file_reports_nothing(capsys):
    old = read_circles("tests/fixtures/bracket-v1.FCStd")
    new = read_circles("tests/fixtures/bracket-v1.FCStd")
    show_changes(old, new)

    printed = capsys.readouterr().out

    assert printed == "", "Nothing should be displayed for identical versions"


def test_unchanged_values_are_hidden_circle(capsys):
    old = read_circles("tests/fixtures/bracket-v1.FCStd")
    new = read_circles("tests/fixtures/bracket-v2.FCStd")
    show_changes(old, new)

    printed = capsys.readouterr().out

    assert "x:" not in printed
    assert "y:" not in printed


def make_repo(folder: Path) -> None:
    """Make a throwaway git repo: bracket v1 committed, v2 on disk (uncommitted)."""

    def git(*args: str) -> None:
        subprocess.run(["git", *args], cwd=folder, check=True, capture_output=True)

    git("init")
    shutil.copy(FIXTURES / "bracket-v1.FCStd", folder / "bracket.FCStd")
    git("add", "bracket.FCStd")
    git(
        "-c",
        "user.name=test",
        "-c",
        "user.email=test@example.com",
        "commit",
        "-m",
        "v1",
    )
    shutil.copy(FIXTURES / "bracket-v2.FCStd", folder / "bracket.FCStd")


def test_git_version_returns_the_committed_file(tmp_path, monkeypatch):
    make_repo(tmp_path)
    monkeypatch.chdir(tmp_path)

    old = read_circles(git_version("bracket.FCStd"))

    assert ftm(old["Sketch001 > 1-Circle"]["radius"]) == "11.09"


def test_git_ycad_diff_compares_last_commit_with_disk(tmp_path, monkeypatch, capsys):
    make_repo(tmp_path)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["git-ycad", "diff", "bracket.FCStd"])

    main()

    printed = capsys.readouterr().out
    assert f"radius: {RED}11.09{RESET} {ARROW} {GREEN}5.32{RESET} mm" in printed


def test_two_files_still_compare_directly(monkeypatch, capsys):
    v1 = str(FIXTURES / "bracket-v1.FCStd")
    v2 = str(FIXTURES / "bracket-v2.FCStd")
    monkeypatch.setattr(sys, "argv", ["git-ycad", v1, v2])

    main()

    assert "Sketch001 > 1-Circle: Changed" in capsys.readouterr().out
