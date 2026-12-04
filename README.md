# ycad

git diff for FreeCAD: see exactly what changed in a design, in plain language.

[![CI](https://github.com/carascoy/ycad/actions/workflows/ci.yml/badge.svg)](https://github.com/carascoy/ycad/actions/workflows/ci.yml)

A FreeCAD file (`.FCStd`) is a zip archive, so plain `git diff` can only tell you `Binary files differ`. ycad ("why-cad") opens both versions and shows what actually changed: features, dimensions, sketch shapes, formulas and materials, laid out like FreeCAD's own model tree.

![ycad showing what changed in a bracket](docs/demo.svg)

## What it shows

- **The model tree, in build order.** Each Pad or Pocket holds the sketch it was built from, inside its Body, the way FreeCAD's tree panel shows it. Only what changed is printed.
- **Your names**, with FreeCAD's type in brackets (`Base plate [Pad]`), and renames called out.
- **Every sketch shape by name.** Lines, arcs, circles, ellipses, B-splines and points, tracked by FreeCAD's permanent geometry ids, so deleting one shape doesn't rename the others.
- **Dimensions and constraints**, named by what they hold together: `Radius (Circle 1)` with `Value: 6.5 → 8 mm` under it, or `Coincident (Line 1 end, Line 2 start)`.
- **Formulas and spreadsheets.** `Length (formula): Params.plate_t`, `Cell B1 (plate_t): 12 mm → 14 mm`.
- **Readable values.** Dropdowns by name (`ThroughAll`, `M5x0.8`), materials by name (`Aluminum 6061-T6`), colours as hex, angles in degrees, links as the faces and edges they point at.
- **What new features are set to.** A new Fillet shows its radius and edges, a new Hole its thread.
- **No noise.** Values are compared the way they're displayed, so `0.0` vs `-0.0` and settings FreeCAD flips on its own never show up.
- **New and deleted files work like git.** A file that isn't committed yet shows as all new, a deleted one as all removed.

## Tech stack

| | |
| --- | --- |
| **Language** | Python 3.14, standard library only (`zipfile`, `xml.etree`, `subprocess`), no dependencies |
| **Git integration** | a `git-ycad` command, which git runs as `git ycad` |
| **Tooling** | uv (packaging), Ruff (lint + format), Pyright (types), pytest |
| **CI** | GitHub Actions: lint, format check and tests on every push |
| **FreeCAD data** | dropdown lists, constraint types and material names taken from FreeCAD 1.1.4's source |

## How it fits together

```mermaid
flowchart LR
    A["git ycad diff part.FCStd"] --> B["cli.py<br/>last commit (git show)<br/>+ file on disk"]
    B --> C["fcstd.py<br/>unzip → Document.xml<br/>objects + model tree"]
    C --> D["values.py<br/>each value → readable text"]
    C --> E["sketch.py<br/>shapes + constraints"]
    D --> F["output.py<br/>compare + print the tree"]
    E --> F
```

An `.FCStd` file is a zip. Inside, `Document.xml` is the design recipe: every object, its properties, sketch geometry and constraints. The 3D shapes are stored separately and FreeCAD recomputes them, so ycad compares the recipe and ignores the shapes.

## Things worth a look

Some of the problems that were more interesting than they look:

- **Shapes keep their names when others are deleted.** A sketch stores its geometry as a list, so positions shift when you delete something. FreeCAD also writes a permanent id on each shape (an experiment confirmed it survives deletes), and ycad tracks shapes by that id. [`sketch.py: read_shapes`](src/ycad/sketch.py)
- **Constraints have no id at all.** So each one is named by what it is and what it connects: `Coincident (Line 1 end, Line 2 start)`. Adding or deleting one doesn't rename the rest, and true duplicates get numbered. [`sketch.py: read_constraints`](src/ycad/sketch.py)
- **Rebuilding FreeCAD's tree.** The file lists objects flat. ycad rebuilds the tree from links: what a Body holds (`Group`), and which sketch each feature is built from (`Profile`). [`fcstd.py: read_tree`](src/ycad/fcstd.py)
- **Comparing what you'd see, not raw text.** Real FreeCAD saves change things nobody touched: `-0.0` instead of `0.0`, an internal attachment setting. Comparing values the way they're displayed (and with the decimals you chose) removes that noise without hiding real changes. [`output.py: changed_lines`](src/ycad/output.py)
- **Dropdowns are stored as numbers.** Some dropdowns save their options in the file; the rest were copied from FreeCAD 1.1.4's source, matched to that exact version since the lists change between releases. Material ids map to about 200 names generated from FreeCAD's material library. [`freecad_lists.py`](src/ycad/freecad_lists.py), [`materials.py`](src/ycad/materials.py)
- **Bugs found by wrecking files on purpose.** Two private test tools: one changes every value in a file one at a time, the other piles dozens of random edits onto FreeCAD's own example models (engine block, assembly, architecture, FEM, Draft) and checks every touched object is reported. They caught colour changes hiding behind short scientific notation (`2.46e+09`), and lists that only compared their length. [`values.py: read_color, read_list`](src/ycad/values.py)
- **Never a traceback.** Empty files, half-downloaded files, files that aren't FreeCAD, damaged XML, a repo with no commits yet: each gets one plain line, like `not a FreeCAD file (no Document.xml inside)`. Values ycad doesn't recognise are shown as they are, never hidden. [`cli.py`](src/ycad/cli.py)

## Install

You need [uv](https://docs.astral.sh/uv/). It fetches the right Python by itself.

```bash
uv tool install git+https://github.com/carascoy/ycad
```

That installs `ycad` and `git-ycad`. Git finds `git-ycad` on its own, so `git ycad` works in any repository.

## Usage

| Command | What it does |
| --- | --- |
| `git ycad diff part.FCStd` | what changed since the last commit |
| `git ycad old.FCStd new.FCStd` | compare any two files |
| `git ycad diff --decimals 4 part.FCStd` | show more (or fewer) decimals this once |
| `git config ycad.decimals 3` | save a decimals setting for this repo (add `--global` for every repo) |

Numbers show 2 decimals by default, like FreeCAD's display.

**Tip:** FreeCAD writes a `.FCBak` backup next to every file it saves. Add `*.FCBak` to your `.gitignore`.

## Tests

```bash
uv sync
uv run pytest                                  # 58 tests
uv run ruff check . && uv run ruff format --check .
```

The tests cover the parts where a mistake would hide a real change: shapes and constraints, values and units, the tree output, the command and its settings, and broken input. Some run on a file saved by real FreeCAD 1.1.4 with uncommon features (a spreadsheet driving a formula, a threaded Hole, a Revolution, a suppressed Mirrored, a Fillet, an ellipse and a B-spline), edited in memory to check each kind of change. GitHub Actions runs lint, the format check and the tests on every push.

## Project layout

```
src/ycad/
    cli.py            the git ycad command, settings, error messages
    fcstd.py          opens a .FCStd: zip -> Document.xml -> objects + model tree
    values.py         turns each stored value into readable text
    sketch.py         shapes and constraints inside sketches
    output.py         prints the diff as a tree
    freecad_lists.py  dropdown + constraint lists from FreeCAD 1.1.4
    materials.py      material names by id
tests/
    conftest.py       shared setup for every test
    helpers.py        fake FreeCAD documents, a throwaway git repo
    fixtures/         real .FCStd files
    test_*.py         one file per topic
docs/demo.svg         the picture at the top
.github/workflows/ci.yml
```

## What's next

- [x] Readable diff of every property, shape and constraint
- [x] `--decimals` and `git config ycad.decimals`
- [x] Plain errors for broken files, git-style new and deleted files
- [ ] Compare against any commit, and `git ycad log` for a file's history
- [ ] Plain `git diff` / `git log -p` integration through git's textconv
- [ ] No colour codes when output goes to a file or pipe
- [ ] Stable edge names, so a fillet's edges don't seem to change when an earlier feature does

---

Built by [carascoy](https://github.com/carascoy). MIT licensed, see [LICENSE](LICENSE). Not affiliated with the FreeCAD project.
