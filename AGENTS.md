# AGENTS.md: notes for people and AI tools that change this repository

Print Preflight is a FreeCAD workbench. `README.md` says what it does and how to install it.

## What's where

- `InitGui.py`, `print_preflight/`: the buttons and panels.
- `print_preflight/chain/`: the checks and treatments. They work without the window too.
- `partchain.sh`, `printcheck.sh`: the same checks from a terminal.
- `example/`: a hook to try it on. `tests/`: the tests. `tests/draw_projects.py` draws the hook and the tests' bracket again.
- [The print rules](PRINT-RULES.md) say how to shape a part, for people and for any AI tool. Change a rule and
  the code that follows it in the same pull request. [A finished part](WORKED-EXAMPLE.md) shows them in use.

## Tests

1. **Without FreeCAD:** `tests/run_plain.sh`. CI runs these.
2. **With FreeCAD, without its window:** `$APP freecadcmd $PWD/tests/test_partchain_fc.py`, and the same for the other `tests/*_fc.py`. `$APP` is a FreeCAD
   26.3 AppImage.
3. **The window tests, in a clean copy:** `WB_TIMEOUT=900 tests/test_copy.sh`. It needs `xvfb-run`, and takes about ten minutes.

CI has no FreeCAD, so say in the pull request which of 2 and 3 you ran.

## Rules

- **The folder stands on its own.** It uses only FreeCAD, Python, numpy and shapely, and nothing outside this folder. `tests/test_standalone.py` checks it.
- **Five modules in `chain/` are used by other projects by their bare name** (`SHARED` in that test). They import none of the others.
- **Part scripts in other projects** use `from print_preflight.chain import builtin_support, paramdoc`, with this folder on their path. Keep the names and arguments they use. `paramdoc` draws straight and slanted outlines (`outline`, `polygon`), pads, pockets, turned shapes (`groove`, `revolve`) and cuts with a second body (`boolean`).
- **One name for each button and panel,** in title case. `tests/test_names.py` keeps old names out.
- Write what a person reads in plain words, and say what to do next.
- Get a 3D view with `marks.canvas()`, never with `view.graphicsView()`: FreeCAD can crash later (vt350#491).

## Releases

This is the only copy. Other projects load it from a clone beside theirs, or from the folder that `PRINT_PREFLIGHT` names. The version is in `package.xml`, and the
tag is `v` and that version. vt350 names the oldest release it works with in `platform/chain/preflight-release.json` (`expects`), and its CI takes exactly that one. When a
script there needs something newer, make a release here, then change that line there.
