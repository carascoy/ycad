import io
import os
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import pytest

import ycad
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


@pytest.fixture(autouse=True)
def plain_git_config(monkeypatch):
    """Ignore the computer's own git settings (like a global ycad.decimals),
    and put DECIMALS back after each test, so every test starts the same."""
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setattr(ycad, "DECIMALS", 2)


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
    # v2 lost the constraint pinning the circle's center to the origin.
    assert f"{RED}- Coincident (Circle 1 center, Origin){RESET}" in printed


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


# --- Tests on a file saved by real FreeCAD 1.1.4 with niche features -------
# (spreadsheet, formula, threaded Hole, Revolution, Mirrored, Fillet, datum
# plane, ellipse, B-spline, radius constraint, material, rotated Body).

NICHE = FIXTURES / "bracket-v3-niche.FCStd"


def niche_with(edit) -> dict:
    """Read the niche file after changing its Document.xml in memory."""
    with zipfile.ZipFile(NICHE) as z:
        root = ET.fromstring(z.read("Document.xml"))
    edit(root.find("ObjectData"))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("Document.xml", ET.tostring(root))
    out.seek(0)
    return read_file(out)


def tag_of(data: ET.Element, obj: str, prop: str) -> ET.Element:
    found = data.find(f"Object[@name='{obj}']/Properties/Property[@name='{prop}']/*")
    assert found is not None, f"{obj}.{prop} not in the fixture"
    return found


def diff_niche(capsys, edit) -> str:
    show_changes(read_file(str(NICHE)), niche_with(edit))
    return capsys.readouterr().out


def test_dimension_change_is_shown(capsys):
    def edit(data):
        for c in tag_of(data, "Sketch001", "Constraints").findall("Constrain"):
            if c.get("Type") == "11":  # Radius
                c.set("Value", "8.0")
                break

    printed = diff_niche(capsys, edit)
    assert "            Radius (Circle 1)\n" in printed
    assert f"Value: {RED}6.5{RESET} {ARROW} {GREEN}8{RESET} mm" in printed


def test_formula_change_shows_the_formula(capsys):
    def edit(data):
        formula = tag_of(data, "Pad", "ExpressionEngine").find("Expression")
        assert formula is not None
        formula.set("expression", "Params.plate_t * 2")

    printed = diff_niche(capsys, edit)
    assert (
        f"Length (formula): {RED}Params.plate_t{RESET} {ARROW} "
        f"{GREEN}Params.plate_t * 2{RESET}"
    ) in printed


def test_spreadsheet_cell_change(capsys):
    def edit(data):
        for cell in tag_of(data, "Params", "cells").findall("Cell"):
            if cell.get("address") == "B1":
                cell.set("content", "=14 mm")

    printed = diff_niche(capsys, edit)
    assert (
        f"Cell B1 (plate_t): {RED}12 mm{RESET} {ARROW} {GREEN}14 mm{RESET}" in printed
    )


def test_fillet_edges_are_shown(capsys):
    def edit(data):
        base = tag_of(data, "Fillet", "Base")
        for sub in base.findall("Sub")[2:]:
            base.remove(sub)

    printed = diff_niche(capsys, edit)
    assert "Revolution (Edge1, Edge2, Edge5, Edge8)" in printed
    assert "Revolution (Edge1, Edge2)" in printed


def test_dropdown_shows_the_option_name(capsys):
    def edit(data):
        tag_of(data, "Pocket", "Type").set("value", "0")

    printed = diff_niche(capsys, edit)
    assert f"Type: {RED}ThroughAll{RESET} {ARROW} {GREEN}Length{RESET}" in printed


def test_links_show_your_names(capsys):
    def edit(data):
        tag_of(data, "RingProfile", "Label").set("value", "Ring sketch")
        tag_of(data, "Revolution", "Angle").set("value", "180.0")

    printed = diff_niche(capsys, edit)
    assert "Ring sketch [Sketch] (renamed from RingProfile)" in printed
    assert f"Angle: {RED}360{RESET} {ARROW} {GREEN}180{RESET} °" in printed


def test_new_features_list_their_settings(capsys):
    show_changes(read_file(str(FIXTURES / "bracket-v1.FCStd")), read_file(str(NICHE)))
    printed = capsys.readouterr().out
    assert "Thread Size: M1.2x0.25" in printed, "saved dropdown list is used"
    assert "Radius: 4 mm" in printed and "Base: Revolution (Edge1" in printed
    assert "Mirror Plane: YZ-plane" in printed, "links show your names"
    assert "Suppressed: yes" in printed
    assert "Cell B1 (plate_t): 12 mm" in printed
    assert "+ Ellipse 2: 6 × 3 mm at (28, 0)" in printed
    assert "+ B-spline 3: 3 control points, degree 2 (construction)" in printed
    assert "+ Radius (Circle 1): 6.5 mm" in printed
    assert "+ Radius (Circle 1) #2: 6.5 mm" in printed, "duplicates are numbered"


def test_material_named_and_shown_once(capsys):
    show_changes(read_file(str(FIXTURES / "bracket-v1.FCStd")), read_file(str(NICHE)))
    printed = capsys.readouterr().out
    assert (
        f"Shape Material: {RED}Default{RESET} {ARROW} {GREEN}Aluminum 6061-T6{RESET}"
        in printed
    )
    assert printed.count("Shape Material") == 1, "features inherit it from the Body"


def test_formula_added_and_empty_description(capsys):
    show_changes(read_file(str(FIXTURES / "bracket-v1.FCStd")), read_file(str(NICHE)))
    printed = capsys.readouterr().out
    assert (
        f"Length (formula): {RED}(none){RESET} {ARROW} {GREEN}Params.plate_t{RESET}"
        in printed
    )
    assert f"Description: {RED}(empty){RESET} {ARROW}" in printed


def test_moved_bspline_point_is_reported(capsys):
    def edit(data):
        geoms = tag_of(data, "Sketch001", "Geometry")
        for geom in geoms.findall("Geometry"):
            pole = geom.find("BSplineCurve/Pole")
            if pole is not None:
                pole.set("X", "-30.0")
                break

    printed = diff_niche(capsys, edit)
    assert "            B-spline 3\n" in printed
    assert f"Point 1 x: {RED}-36{RESET} {ARROW} {GREEN}-30{RESET} mm" in printed


# --- How many decimals ------------------------------------------------------


def test_more_decimals_show_more_detail(monkeypatch):
    monkeypatch.setattr(ycad, "DECIMALS", 4)
    assert ftm("11.0876859999999997") == "11.0877"
    assert ftm("10.0000") == "10"


def test_zero_decimals_keeps_whole_numbers():
    ycad.DECIMALS = 0
    assert ftm("10.0") == "10", "10 must not lose its zero"
    assert ftm("6.5") == "6", "rounds like Python: half to even"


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


# --- Broken input: always a plain message, never a Python traceback --------


def write_zip(path: Path, files: dict[str, str | bytes]) -> str:
    with zipfile.ZipFile(path, "w") as z:
        for name, content in files.items():
            z.writestr(name, content)
    return str(path)


@pytest.mark.parametrize(
    ("make", "message"),
    [
        (lambda p: p.write_bytes(b""), "isn't a zip archive"),
        (lambda p: p.write_text("hello"), "isn't a zip archive"),
        (
            lambda p: p.write_bytes(
                (FIXTURES / "bracket-v1.FCStd").read_bytes()[:5000]
            ),
            "isn't a zip archive",
        ),
        (lambda p: write_zip(p, {"GuiDocument.xml": "<x/>"}), "no Document.xml inside"),
        (
            lambda p: write_zip(p, {"Document.xml": "<Document><Obj"}),
            "Document.xml is damaged",
        ),
        (
            lambda p: write_zip(p, {"Document.xml": bytes(range(256))}),
            "Document.xml is damaged",
        ),
    ],
)
def test_broken_files_get_a_plain_message(tmp_path, monkeypatch, make, message):
    bad = tmp_path / "bad.FCStd"
    make(bad)
    good = str(FIXTURES / "bracket-v1.FCStd")
    monkeypatch.setattr(sys, "argv", ["git-ycad", good, str(bad)])
    with pytest.raises(SystemExit, match=message):
        main()


def test_missing_file_and_folder(monkeypatch, tmp_path):
    good = str(FIXTURES / "bracket-v1.FCStd")
    monkeypatch.setattr(sys, "argv", ["git-ycad", good, "nope.FCStd"])
    with pytest.raises(SystemExit, match="no such file"):
        main()
    monkeypatch.setattr(sys, "argv", ["git-ycad", good, str(tmp_path)])
    with pytest.raises(SystemExit, match="is a folder"):
        main()


def test_strange_values_are_shown_not_crashed_on(tmp_path, capsys):
    doc = """<Document><Objects><Object type="PartDesign::Pad" name="Pad"/></Objects>
    <ObjectData><Object name="Pad"><Properties>
    <Property name="Type" type="App::PropertyEnumeration"><Integer value="99"/></Property>
    <Property name="Placement" type="App::PropertyPlacement">
        <PropertyPlacement Px="abc" A="zz"/></Property>
    <Property name="Geometry" type="Part::PropertyGeometryList"><GeometryList>
        <Geometry><Circle Radius="x"/></Geometry><Geometry/></GeometryList></Property>
    <Property name="Constraints" type="Sketcher::PropertyConstraintList"><ConstraintList>
        <Constrain Type="11" Value="q" First="7" Second="x"/><Constrain Type="999"/>
    </ConstraintList></Property>
    <Property name="NoValue" type="App::PropertyFloat"/>
    </Properties></Object></ObjectData></Document>"""
    show_changes(
        read_model([]),
        read_file(write_zip(tmp_path / "odd.FCStd", {"Document.xml": doc})),
    )
    printed = capsys.readouterr().out
    assert "Type: 99" in printed, "an unknown dropdown option shows its number"
    assert "+ Circle ?: radius x mm" in printed
    assert "+ Constraint type 999" in printed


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


# --- Things the online example models taught us -----------------------------


def test_colours_show_as_hex_and_small_changes_count():
    assert ycad.read_color("2462569727") == "#92C7D4"
    assert ycad.read_color("2462569600") == "#92C7D480", "not opaque: alpha shown"
    assert ftm("2462569727") != ftm("2462569728"), "big numbers keep every digit"


def test_python_objects_show_what_they_are():
    tag = ET.fromstring(
        '<Python value="Ik1hdGVyaWFsIg==" encoded="yes" module="ArchMaterial" '
        'class="_ArchMaterial"/>'
    )
    assert ycad.read_python(tag) == "ArchMaterial._ArchMaterial: Material"


def test_cross_file_links_show_their_target():
    tag = ET.fromstring(
        '<XLink file="" stamp="" name="Assembly" count="1"><Sub value="Boom.Edge53"/></XLink>'
    )
    assert ycad.read_link(tag) == "Assembly (Boom.Edge53)"


def test_text_lists_and_maps_show_their_items():
    texts = ET.fromstring(
        '<StringList count="2"><String value="Kitchen"/><String value="2.50"/></StringList>'
    )
    assert ycad.read_value(texts) == "[Kitchen, 2.5]"
    table = ET.fromstring(
        '<Map count="1"><Item key="Density" value="2700 kg/m^3"/></Map>'
    )
    assert ycad.read_value(table) == "[Density: 2700 kg/m^3]"
    empty = ET.fromstring('<StringList count="0"></StringList>')
    assert ycad.read_value(empty) == "0"
