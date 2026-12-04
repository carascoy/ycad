"""ycad ("why-cad"): see exactly what changed in a FreeCAD design, in plain language.

How the code is split, following a file's journey:

    fcstd.py          opens a .FCStd and reads its objects and model tree
    values.py         turns each stored value into readable text
    sketch.py         reads the shapes and constraints inside sketches
    freecad_lists.py  option lists copied from FreeCAD (dropdowns, constraints)
    materials.py      material names by ID
    output.py         prints the diff as a tree
    cli.py            the `git ycad` command that ties it together
"""

from ycad.cli import main

__all__ = ["main"]
