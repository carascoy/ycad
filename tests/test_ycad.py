from ycad import ARROW, GREEN, RED, RESET, read_circles, show_changes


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
