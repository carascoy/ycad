"""Tests on a file saved by real FreeCAD 1.1.4 with niche features
(spreadsheet, formula, threaded Hole, Revolution, Mirrored, Fillet, datum
plane, ellipse, B-spline, radius constraint, material, rotated Body).
"""

from helpers import FIXTURES, NICHE, diff_niche, tag_of

from ycad.fcstd import read_file
from ycad.output import ARROW, GREEN, RED, RESET, show_changes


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
