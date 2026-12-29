# Print Preflight: a FreeCAD workbench

Six buttons that get a part ready for 3D printing without leaving FreeCAD. Most parts need three of them: **About Your Part**,
**Print Check** and **Export for Printing**, and each one leads to the next. They run [the print chain](https://github.com/dvystrcil/vt350/blob/main/platform/chain/README.md) on
your own computer, and need no AI.

Print shops call the check before printing the *preflight*. This is that check for a 3D part.

| Button | What it does |
|---|---|
| **Printed Sizes** | Adds this printer's own sizes to your project: a layer, a line, and walls of 2, 3, 4 and 6 whole lines. Your sketches can use them |
| **About Your Part** | Asks how your part will be printed and used. It suggests a print position and draws the layers on the model, and you decide. Then you write down the loads and the fits |
| **Print Check** | Finds places on your part that may not print well, by [the print rules](PRINT-RULES.md). Each finding is marked on the model |
| **Layers** | Cuts the model open at any layer, and draws the printed lines. Lines that will print in mid-air are red |
| **Export for Printing** | Makes the files for your slicer: a 3MF, the STL, the STEP and a receipt. It adds pointed reliefs, slopes and chamfers that help the part print, checks the part first, and can open it in your slicer |
| **Make a Plate** | Puts the parts of an assembly, or of several projects, together in one 3MF for your slicer |
| **Add Printing Treatments** | Adds printing treatments to your project: pointed reliefs, slopes and chamfers, as ordinary Part Design features. Use it when you share the project itself |

![Print Check in the dark and the light theme: a wall that is too thin beside a screw hole, marked in red on the model](docs/check.png)

## Install

You need FreeCAD 26.3. Everything else is in this folder.

1. In FreeCAD, open the Python console (View → Panels → Python console).
2. Type `App.getUserAppDataDir()`. It prints your FreeCAD data folder.
3. Close FreeCAD.
4. Download [the newest release](https://github.com/dvystrcil/fc-print-preflight/releases/latest) (**Source code (zip)**), and unpack it.
5. Rename the unpacked folder to `PrintPreflight`, and move it into the `Mod` folder in your FreeCAD data folder. Make the `Mod` folder if it isn't there.
6. Start FreeCAD, and choose **Print Preflight** in the workbench list.
7. Click any of its buttons. The first time, it asks for your printer settings (below).

To remove it, delete `Mod/PrintPreflight`.

**With git:** clone this repository, and make `Mod/PrintPreflight` a link to the clone. A `git pull` then updates the workbench. Restart FreeCAD after it.

**What was tried:** Linux with FreeCAD 26.3 (the AppImage). A copy in an empty FreeCAD user folder ran About Your Part, the check, the export
and Add Printing Treatments ([`tests/test_copy.sh`](tests/test_copy.sh)). **Not tried:** Windows, macOS, other FreeCAD versions, and FreeCAD
from a package manager, Flatpak or Snap.

## Use it

![The About Your Part panel beside a hook, with everything filled in](docs/note.png)

1. Open your project, and save it. Your answers go in the About Your Part file beside it (`<project>.print.json`).
2. Click **About Your Part**. The green sheet is your printer's bed, and the orange lines are layers.
3. Keep the suggested print position, or choose another one in the list. To use a face of your own, click it on the model, then
   click the button below it, for example **Put Face6 on the Bed**.
4. The top edges get no chamfer, because a part prints without one. If you want them less sharp, choose the printer's size or the
   same as the bed side. Each flat face then gets one size all the way round, the largest that every edge has room for, or none.
   If an area has to keep its shape, turn off **Add slopes under overhangs**.
5. Add the loads and the fits. For a direction, write `X`, `Y`, `Z` or `-Z`, or click a face or an edge. The lines at the top say what is still missing.
6. Click **OK**. **Print Check** opens.
7. Click a finding in the list to see it on the model. Red findings need a fix. Orange findings are for you to judge.
   If an answer is missing, **Print Check** says which, and **Open the About Your Part Panel** takes you there.
8. If a finding prints in mid-air, click **Show in Layers** to see its layer. Close **Layers** to come back.
9. Repair the sketches, and click **Check Again**.
10. When nothing is left to fix, click **Export for Printing**, then **Create the Files**. They go to `<project>-print` beside your project.
11. Click **Open in My Slicer**. The first time, choose your slicer's program file. FreeCAD remembers it.
12. Check the printer and the filament in your slicer. Slice the part as it lies, and look at the preview.

You can also open every panel by itself, from the toolbar. In **Layers**, move the slider to go through the part, or click
**Next Layer With a Line in Mid-Air**.

![Print Check with answers missing in About Your Part: it names the print position, the loads and the fits](docs/check-note.png)

![The hook with its front on the bed, cut open where its tip starts: the red line is printed in air](docs/layers.png)

**Walls that come out whole:** a wall prints cleanly when it is a whole number of lines wide.

1. Click **Printed Sizes**, then **Add Them to Your Project**. It adds a spreadsheet named *Printed*.
2. Edit a dimension in your sketch, and click its **f(x)** button.
3. Type `Printed.WALL4` for a wall of four lines, or `Printed.LAYER * 5` for a step of five layers.

The sizes have no unit: write `Printed.WALL4 + 1`, not `+ 1 mm`. If you choose another printer, click **Update Your Project**, and
the sketches follow. One undo takes the spreadsheet away again.

**Sharing the project itself:** the files from **Export for Printing** have the pointed reliefs, slopes and chamfers, but your project doesn't. If
others should get them too, click **Add Printing Treatments**. It adds *Pointed relief*, *Slope*, *Bed chamfer* and, if you chose one, *Top chamfer* at the end of
the body, those that the part needs.

![The hook with its pointed relief and chamfers as three features in the tree](docs/apply.png)

- They are plain Part Design features. Your file opens, and can be changed, in a FreeCAD without this workbench.
- One undo takes them all out. The project isn't saved until you save it. Your own features and sketches stay as they are.
- To switch one off, select it in the tree and set **Suppressed** to true. It stays off, also after a renewal. **Print Check** and
  **Export for Printing** follow it, and say that it is off.
- After a change to the shape, your answers or the printer, **Print Check** says they are out of date. The exported files are right either way.
  Click **Renew Them** to bring the project up to date. The old ones are replaced, never stacked.
- If you changed or moved one by hand, your version is used, also in the files. **Replace My Changes** starts again from fresh ones.
- A hole that ends in a flat roof gets a cone over it, so that it needs no support. If the cone would cut through the floor above, it is
  left out, and **Print Check** says so.
- An edge that FreeCAD can't chamfer cleanly inside the project stays sharp there, and the panel says how many.
- A part without a Body has no history to add to. Select the solid, and make a new Body in Part Design first.

**What it does about overhangs:** where a part hangs in air beside a wall, it adds a slope under it: 60 degrees, down to the wall, and as
wide as the part that hangs. Then no support is needed there. The slope is only in the exported files, until you click **Add Printing Treatments**.

- Some places get none: over or in front of a hole, the recess of a screw's head, a bridge held at both ends, or no whole wall beside
  it. If a line hangs too far there, **Print Check** says why it got no slope.
- To add none at all, turn off **Add slopes under overhangs** in the **About Your Part** panel. Pointed reliefs and chamfers stay. If the project already
  has slopes from **Add Printing Treatments**, they stay there until you click **Renew Them**. The exported files have none either way.
- It knows holes, but not every space that must stay free: a lead, a finger, a part that moves. Look at the exported part.
- To leave one out, click **Add Printing Treatments**, and set **Suppressed** to true for that *Slope*. Each place has its own.
- Or add an exception to the About Your Part file, with the front edge of the overhang as the place:
  `{"rule": "slope", "at": [13, 20, 25], "why": "a lead runs here"}`.

**Places for stick-on pads and feet** are optional, and there is no form for them yet. To get them, add a line to your About Your Part file
(`<project>.print.json`), with the middle of each pad in your project's own millimetres:

```json
"pads": [{"what": "silicone feet", "diameter": 7.7, "height": 1.7, "at": [[12, 12, 0], [48, 12, 0], [12, 38, 0], [48, 38, 0]]}]
```

- On a face beside the bed or on top, the pad gets a shallow recess. On the bed side it gets a thin V-shaped ring that marks its place, because
  the roof of a recess there would print in mid-air. [Rule 6](PRINT-RULES.md#6-clearances-and-fits) says why.
- **Export for Printing** cuts them into the files. **Add Printing Treatments** adds them to your project as *Pad recess* and *Pad ring*, and you can switch each one off.
- If a pad doesn't fit somewhere, that place stays as you drew it, and **Print Check** says why. It also warns when your part could tip over its pads.
- **Both were printed**, for pads of 7.7 x 1.7: the pad fits its recess, and the ring comes out open and easy to see. Other sizes haven't been tried.

**If something still hangs after that,** **Print Check** asks one more question below its list. Change the drawing if you can. If that place must
stay as it is, choose *Use my slicer's supports*. Then a place that starts in mid-air doesn't stop the export any more, and
**Export for Printing** reminds you to turn on supports in your slicer. If nothing hangs, there is no question, and the choice does nothing.

![The question in Print Check](docs/support.png)

**Open in My Slicer** starts your slicer with `<project>.3mf`. Every part of the project is in it, on your bed and the right way up,
on a second plate if they don't all fit on one.

- **OrcaSlicer 2.5 or newer** keeps the printer, filament and presets you chose there. It takes over the layer height the part was checked with. If
  you chose *Use my slicer's supports* and something hangs, it also turns supports on, for every part in the file.
- **Another slicer** should load the shapes alone, and those of a second plate may lie beside the bed. Set the layer height, and supports if you need them, yourself. This wasn't tried.
- The program file is what you would double-click to start the slicer, for example an AppImage. For a Flatpak it is in
  `/var/lib/flatpak/exports/bin`, or in `~/.local/share/flatpak/exports/bin`. On macOS it is the app itself.
- To use another slicer later, click **Choose Another Slicer…**.

**How it suggests a direction:** no load may pull the layers apart, and then the fewest overhangs win
([rule 1](PRINT-RULES.md)). Until you add the loads, it judges the shape alone: it leaves out the directions
whose smallest layer is under half of the best one's, because a print splits there first. It can't see which face must
look good, or which fit matters. Before any loads are given, its first choice matched the way 26 of 33 parts of
[the VT350](https://github.com/dvystrcil/vt350) are printed, and one of its first three matched 31.

**Your printer:** the first button you click opens **Printer Settings**. It starts with the usual values for a 0.4 mm nozzle, and says where to
find each one: the nozzle, the two line widths, the layer height, the bed and the print height. The print height may stay empty:
then nothing checks whether a part is too high.

![The Printer Settings panel with its starting values, and where to find each number](docs/printer.png)

- The chamfers and pointed reliefs follow from the layer height. Every other size is in the file it saves, for whoever wants to change it.
- To change the numbers later, click **Print Check**, then **Printer Settings**.
- **Use a Settings File…** takes a file somebody gave you. If you change its settings, you get your own copy.

### Several parts at once

Keep each part in a project of its own, and link the parts into an assembly (`App::Link`). The assembly then knows which parts it needs, and how many.

1. Open and save the assembly.
2. Click **Make a Plate**. It lists every part the assembly links to.
3. If a part isn't exported yet, or changed since, click **Check and Export**. A part with something to fix stays grey, and the panel says why.
4. Tick the parts you want, and set how many of each.
5. Click **Make the Plate**, then **Open in My Slicer**.

- The plate goes to `<assembly>-plate` beside the assembly: the 3MF, the receipt of each part, and a list of what is on it. Next time, the panel starts from that list.
- An assembly that shows itself twice, put together and taken apart, still counts each part once.
- A shape that was copied into the assembly, not linked, isn't found. Click **Add Project** and choose its project. That also works without an assembly.
- If the parts don't fit on your bed side by side, they go on as many plates as they need. The panel says what is on each. They are all in the one 3MF, and OrcaSlicer
  shows them as plates beside each other. Slice and print one after the other. The printer you choose there must have the same bed
  size as **Printer Settings**: OrcaSlicer spaces its plates by it, so with another size the parts lie beside the middle, or over the edge.
- A part that fits your bed only turned, for example from corner to corner, is turned. **Print Check** says so, and by how much. Its outline counts, not the box round it.
  The part's own STL isn't turned: if you open that one, turn it yourself.
- One slicer setting counts for the whole 3MF: when one part needs the slicer's supports, OrcaSlicer turns them on for all of them.

### Fins that break off

A tall thin wall sways while it prints. Fins beside it can hold it, and break off after the print. There is no button for them yet: you add them
from FreeCAD's Python console. [Rule 9](PRINT-RULES.md#fins-with-teeth-for-a-tall-thin-wall-or-a-side-that-leans-out) says when to use them, and what has been printed.

> **Before you slice:** in OrcaSlicer, set **Slice gap closing radius** to **0.01**. At its own 0.049 every tooth is welded to your part.

1. Turn the part the way it will print, and select it.
2. Paste this in the Python console. Change `at` to a point at the foot of the wall, and `out` to the direction away from it:

```python
import MeshPart, Part
from print_preflight import printer
from print_preflight.chain import brace
profile = printer.profile(printer.START)            # the usual numbers for a 0.4 mm nozzle and 0.2 mm layers
part = Gui.Selection.getSelection()[0].Shape
fins = [brace.fin(part, App.Vector(12, 0, 0), App.Vector(0, 1, 0), profile),
        brace.fin(part, App.Vector(-12, 0, 0), App.Vector(0, -1, 0), profile)]
print(brace.check(part, fins, profile) or "the fins are good")
both = brace.together(part, fins); Part.show(both, "Part with fins")
MeshPart.meshFromShape(Shape=both, LinearDeflection=0.02, AngularDeflection=0.1).write(App.getUserAppDataDir() + "part-with-fins.stl")
print("saved in", App.getUserAppDataDir())
```

3. Open that file in your slicer, and turn automatic supports off.

If a fin can't work in a place, it says why.

### Supports that break off

When a piece of your part starts in the air, and building up to it would get in the way, a small support can stand under it and break off after
the print. There is no button for it yet: you draw it from FreeCAD's Python console. [Rule 9](PRINT-RULES.md#9-overhangs-build-up-first-break-off-support-last) says
when to use one, and which of the three shapes fits: `fins`, `cube` or `tube`.

1. Turn the part the way it will print, with its bed side at Z = 0, and select it.
2. Paste this in the Python console. Change the place (`10, -6`), the height of the underside (`under`) and the size (`w`, `d`):

```python
from print_preflight import printer
from print_preflight.chain import builtin_support as bs, paramdoc as pd
doc = App.ActiveDocument; part = Gui.Selection.getSelection()[0].Shape
numbers = bs.profile(printer.profile(printer.START))            # the usual numbers for a 0.4 mm nozzle and 0.2 mm layers
sheet = pd.params(doc, bs.rows(numbers), "Supports")
leg = bs.support(doc, sheet, "Arm", "fins", 10, -6, under=6, w=4, d=3.4)
doc.recompute()
print(bs.check(part, [leg.Shape], numbers, out=(0, -1, 0)) or "the support is good")
```

3. Export the part and the support together, and turn automatic supports off in your slicer.

`out` is the direction you pull the support out. The sizes stay in the *Supports* sheet, so you can still change them there.

## Without the window

`partchain.sh` sends a project through the same chain from a terminal, and `printcheck.sh` checks a finished STEP. They find
your FreeCAD on the `PATH`, or as an AppImage in `~/FreeCAD`, `~/Applications`, `~/Downloads` or `/opt`, and say which one they took. To name
another, set `FREECAD_APPIMAGE`. Set `PRINT_PROFILE` to the file with your printer settings. `python3 print_preflight/printer.py my-printer.json`
makes one, and `--help` shows its options. `partchain.sh --help` says the rest.

## Good to know

- **Layers** works like a slicer with classic walls. It leaves out bridges, seams and infill, so slice the part before you print it.
- The 5 mm a line may hang in air is a first value. No test print has confirmed it yet.
- The check works on a copy. Your project isn't changed, and changes you haven't saved are checked too.
- **Export for Printing** works on the saved project, so the [receipt](https://github.com/dvystrcil/vt350/blob/main/platform/chain/README.md#the-receipt) names the file you have. With unsaved changes, its button saves
  the project first. It never changes your features or sketches.
- A part with something to fix gets no files, unless you click **Save the Files Anyway**. Its receipt then says `FAILED`.
- On the same computer it writes the same STL and receipt as [`partchain.sh`](partchain.sh), which reads the same About Your Part file. The two
  STEP files hold the same shape, written a little differently.
- FreeCAD waits while the check runs: a second or two for a small part, longer for a complex one.

## Where it comes from

Print Preflight was made for the parts of [the VT350](https://github.com/dvystrcil/vt350), a 3D printer. The description of the print chain is still there,
and the links above go to it. `vt350#453` in the code or the history is an issue in that repository.

## Change it

[`AGENTS.md`](AGENTS.md) says how to run the tests. The ones that need no FreeCAD also run on every pull request.

## License

GPL-3.0-or-later, see [`LICENSE`](LICENSE). Copyright 2026 Daniel Vystrcil.
