"""How the diff is printed: the tree, names, renames, colours, and what
stays quiet.
"""

from helpers import FIXTURES, make_doc, make_sketch, obj

from ycad.fcstd import read_file, read_model
from ycad.output import ARROW, GREEN, RED, RESET, show_changes


def test_show_radius_change(capsys):
    old = read_file("tests/fixtures/bracket-v1.FCStd")
    new = read_file("tests/fixtures/bracket-v2.FCStd")
    show_changes(old, new)

    printed = capsys.readouterr().out

    assert "            Circle 1\n" in printed
    assert (
        f"                Radius: {RED}11.09{RESET} {ARROW} {GREEN}5.32{RESET} mm"
        in printed
    )


def test_same_file_reports_nothing(capsys):
    old = read_file("tests/fixtures/bracket-v1.FCStd")
    new = read_file("tests/fixtures/bracket-v1.FCStd")
    show_changes(old, new)

    printed = capsys.readouterr().out

    assert printed == "", "Nothing should be displayed for identical versions"


def test_unchanged_values_are_hidden_circle(capsys):
    old = read_file("tests/fixtures/bracket-v1.FCStd")
    new = read_file("tests/fixtures/bracket-v2.FCStd")
    show_changes(old, new)

    printed = capsys.readouterr().out

    assert "Center x" not in printed
    assert "Center y" not in printed


def test_minus_zero_is_not_a_change(capsys):
    # Pocket's Direction goes from 0.0 to -0.0 between v1 and v2: same number.
    show_changes(
        read_file(str(FIXTURES / "bracket-v1.FCStd")),
        read_file(str(FIXTURES / "bracket-v2.FCStd")),
    )

    # Pocket still shows up as a folder (its sketch changed), but not its
    # own Direction value.
    assert "Direction" not in capsys.readouterr().out


def test_placement_shows_only_the_part_that_moved(capsys):
    old = read_model(make_sketch("10.0"))
    new = read_model(make_sketch("40.0"))
    show_changes(old, new)
    printed = capsys.readouterr().out
    assert f"Placement z: {RED}10{RESET} {ARROW} {GREEN}40{RESET} mm" in printed
    assert "Placement x" not in printed


def test_tree_follows_freecad_nesting(capsys):
    show_changes(
        read_file(str(FIXTURES / "bracket-v1.FCStd")),
        read_file(str(FIXTURES / "bracket-v2.FCStd")),
    )
    lines = capsys.readouterr().out.splitlines()
    # Body > Pocket > the sketch it is built from, each one level deeper.
    assert lines[:3] == ["Body", "    Pocket", "        Sketch001"]


def test_renamed_object_shows_both_names(capsys):
    old = read_model(make_doc(obj("Pocket", "Pocket")))
    new = read_model(make_doc(obj("Pocket", "Mounting hole")))
    show_changes(old, new)
    printed = capsys.readouterr().out
    assert printed.startswith("Mounting hole (renamed from Pocket)\n")
    assert "Label" not in printed, "the rename is on the object's line"


def test_added_and_removed_objects(capsys):
    old = read_model(make_doc(obj("Pad", "Pad")))
    new = read_model(make_doc(obj("Pocket", "Pocket")))
    show_changes(old, new)
    printed = capsys.readouterr().out
    assert f"{GREEN}+ Pocket{RESET}" in printed
    assert f"{RED}- Pad{RESET}" in printed


def test_twin_labels_are_told_apart(capsys):
    old = read_model(make_doc(obj("Body", "Body")))
    new = read_model(make_doc(obj("Body", "Body"), obj("Body001", "Body")))
    show_changes(old, new)
    assert f"{GREEN}+ Body (Body001){RESET}" in capsys.readouterr().out


def test_renamed_feature_keeps_its_type():
    model = read_file(str(FIXTURES / "bracket-v1.FCStd"))
    assert model["types"]["Pad"] == "Pad"
    assert model["types"]["Sketch001"] == "Sketch"


def test_header_leads_with_type_when_renamed(capsys):
    old = read_model(make_doc(obj("Pad", "Pad")))
    new = read_model(make_doc(obj("Pad", "Base plate")))
    for model in (old, new):
        model["types"]["Pad"] = "Pad"
    show_changes(old, new)
    assert capsys.readouterr().out.startswith("Base plate [Pad] (renamed from Pad)")
