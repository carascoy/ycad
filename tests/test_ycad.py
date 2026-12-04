import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from ycad import (
    ARROW,
    GREEN,
    RED,
    RESET,
    ftm,
    git_version,
    main,
    read_file,
    read_model,
    read_properties,
    show_changes,
)

FIXTURES = Path(__file__).parent / "fixtures"


def test_finds_the_circle():
    path = "tests/fixtures/bracket-v1.FCStd"
    model = read_file(path)
    assert "Circle 1" in model["shapes"]["Sketch001"]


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

    old = read_file(git_version("bracket.FCStd"))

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


def test_ftm_formats_values():
    assert ftm(None) == "?"
    assert ftm("3") == "3"
    assert ftm("10.0000000000000000") == "10", "same as CAD apps: no .00"
    assert ftm("10") == ftm("10.0"), "one number, one way of writing it"
    assert ftm("6.5000") == "6.5"
    assert ftm("11.0876859999999997") == "11.09"
    assert ftm("-0.0000000000000000") == "0", "minus zero is noise"
    assert ftm("true") == "yes"
    assert ftm("Pad") == "Pad"


def test_reads_pad_length_with_its_unit():
    props = read_file(str(FIXTURES / "bracket-v1.FCStd"))

    value, unit = props["props"]["Pad"]["Length"]

    assert ftm(value) == "10"
    assert unit == "mm"


def test_constraint_change_is_reported(capsys):
    show_changes(
        read_file(str(FIXTURES / "bracket-v1.FCStd")),
        read_file(str(FIXTURES / "bracket-v2.FCStd")),
    )

    printed = capsys.readouterr().out
    assert "        Sketch001\n" in printed
    assert f"            Constraints: {RED}1{RESET} {ARROW} {GREEN}0{RESET}" in printed


def test_minus_zero_is_not_a_change(capsys):
    # Pocket's Direction goes from 0.0 to -0.0 between v1 and v2: same number.
    show_changes(
        read_file(str(FIXTURES / "bracket-v1.FCStd")),
        read_file(str(FIXTURES / "bracket-v2.FCStd")),
    )

    # Pocket still shows up as a folder (its sketch changed), but not its
    # own Direction value.
    assert "Direction" not in capsys.readouterr().out


def make_sketch(z: str, angle: str = "0.0") -> list[ET.Element]:
    """Build a tiny fake object with just a Placement, for placement tests."""
    xml = (
        '<Object name="Sketch001"><Properties>'
        '<Property name="Placement" type="App::PropertyPlacement">'
        f'<PropertyPlacement Px="0.0" Py="0.0" Pz="{z}" Q0="0.0" Q1="0.0"'
        f' Q2="0.0" Q3="1.0" A="{angle}" Ox="0.0" Oy="0.0" Oz="1.0"/>'
        "</Property></Properties></Object>"
    )
    return [ET.fromstring(xml)]


def test_placement_shows_only_the_part_that_moved(capsys):
    old = read_model(make_sketch("10.0"))
    new = read_model(make_sketch("40.0"))
    show_changes(old, new)
    printed = capsys.readouterr().out
    assert f"Placement z: {RED}10{RESET} {ARROW} {GREEN}40{RESET} mm" in printed
    assert "Placement x" not in printed


def test_placement_angle_is_shown_in_degrees():
    props = read_properties(make_sketch("0.0", angle="2.0943951023931953"))
    value, unit = props["Sketch001"]["Placement angle"]
    assert ftm(value) == "120"
    assert unit == "°"


def test_tree_follows_freecad_nesting(capsys):
    show_changes(
        read_file(str(FIXTURES / "bracket-v1.FCStd")),
        read_file(str(FIXTURES / "bracket-v2.FCStd")),
    )
    lines = capsys.readouterr().out.splitlines()
    # Body > Pocket > the sketch it is built from, each one level deeper.
    assert lines[:3] == ["Body", "    Pocket", "        Sketch001"]


def make_doc(*objects: str) -> list[ET.Element]:
    """Build fake objects from short XML snippets, for tree tests."""
    return [ET.fromstring(xml) for xml in objects]


def obj(name: str, label: str, extra: str = "") -> str:
    return (
        f'<Object name="{name}"><Properties>'
        f'<Property name="Label" type="App::PropertyString"><String value="{label}"/>'
        f"</Property>{extra}</Properties></Object>"
    )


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


def test_circle_without_id_is_labelled_question_mark():
    xml = obj(
        "Sketch",
        "Sketch",
        '<Property name="Geometry" type="Part::PropertyGeometryList">'
        '<GeometryList count="1"><Geometry><GeoExtensions count="1">'
        '<GeoExtension type="x"/></GeoExtensions>'
        '<Circle CenterX="0" CenterY="0" Radius="1"/></Geometry>'
        "</GeometryList></Property>",
    )
    assert "Circle ?" in read_model(make_doc(xml))["shapes"]["Sketch"]


def make_sketch_with(*shapes: str) -> list[ET.Element]:
    """A fake sketch holding the given shape tags (with ids 1, 2, ...)."""
    geoms = "".join(
        f'<Geometry><GeoExtensions count="1"><GeoExtension id="{i}"/>'
        f'</GeoExtensions>{shape}<Construction value="0"/></Geometry>'
        for i, shape in enumerate(shapes, start=1)
    )
    return make_doc(
        obj(
            "Sketch",
            "Sketch",
            '<Property name="Geometry" type="Part::PropertyGeometryList">'
            f"<GeometryList>{geoms}</GeometryList></Property>",
        )
    )


LINE = '<LineSegment StartX="0" StartY="0" EndX="{x}" EndY="0"/>'
ARC = '<ArcOfCircle CenterX="0" CenterY="0" Radius="5" StartAngle="0" EndAngle="{a}"/>'


def test_moved_line_is_reported(capsys):
    old = read_model(make_sketch_with(LINE.format(x="10")))
    new = read_model(make_sketch_with(LINE.format(x="25")))
    show_changes(old, new)
    printed = capsys.readouterr().out
    assert "    Line 1\n" in printed
    assert f"End x: {RED}10{RESET} {ARROW} {GREEN}25{RESET} mm" in printed


def test_added_arc_is_described_in_degrees(capsys):
    old = read_model(make_sketch_with(LINE.format(x="10")))
    new = read_model(make_sketch_with(LINE.format(x="10"), ARC.format(a="1.5708")))
    show_changes(old, new)
    assert "+ Arc 2: radius 5 mm at (0, 0), from 0° to 90°" in capsys.readouterr().out


def test_geometry_count_is_not_shown(capsys):
    old = read_model(make_sketch_with(LINE.format(x="10")))
    new = read_model(make_sketch_with(LINE.format(x="10"), LINE.format(x="5")))
    show_changes(old, new)
    printed = capsys.readouterr().out
    assert "Geometry" not in printed, "the shapes are listed one by one instead"
    assert "+ Line 2" in printed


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
