"""Shapes and constraints inside sketches."""

from helpers import ARC, FIXTURES, LINE, make_doc, make_sketch_with, obj

from ycad.fcstd import read_file, read_model
from ycad.output import ARROW, GREEN, RED, RESET, show_changes


def test_finds_the_circle():
    path = "tests/fixtures/bracket-v1.FCStd"
    model = read_file(path)
    assert "Circle 1" in model["shapes"]["Sketch001"]


def test_constraint_change_is_reported(capsys):
    show_changes(
        read_file(str(FIXTURES / "bracket-v1.FCStd")),
        read_file(str(FIXTURES / "bracket-v2.FCStd")),
    )

    printed = capsys.readouterr().out
    assert "        Sketch001\n" in printed
    # v2 lost the constraint pinning the circle's center to the origin.
    assert f"{RED}- Coincident (Circle 1 center, Origin){RESET}" in printed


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
