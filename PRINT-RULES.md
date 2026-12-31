# Rules for a printed part

How to shape a part so that it prints well and holds. They work for any FDM printer and need no AI: read the rule,
model the part, run the check. Every size comes from your printer's own data file, so change the numbers there, not here.

- **Your printer's numbers** are in one JSON file, the *print profile*. Print Preflight
  makes it from its **Printer Settings** panel, or with `print_preflight/printer.py`. [The VT350's](https://github.com/dvystrcil/vt350/blob/main/cad/data/print-profile.json) is an example.
- **The helpers** are FreeCAD Python: [`printchamfer.py`](print_preflight/chain/printchamfer.py),
  [`teardrop.py`](print_preflight/chain/teardrop.py), [`floating.py`](print_preflight/chain/floating.py) and [`brace.py`](print_preflight/chain/brace.py) here, and
  [`builtin_support.py`](print_preflight/chain/builtin_support.py).
- **The check** is one command, [`printcheck.sh`](printcheck.sh) (rule 10).

## The order

Do these in order. Each step can make the next one unnecessary.

1. **Position the part for strength**, with its loads ([rule 1](#1-choose-the-print-direction-first)). Many overhangs go away here.
2. **Then the treatments, in that position only:** places for pads, when you ask for them ([rule 6](#6-clearances-and-fits)), points on lying holes ([rule 4](#4-bores-never-assume-one-prints-round)), slopes under
   what still hangs ([rule 9](#9-overhangs-build-up-first-break-off-support-last)), then the chamfers
   ([rule 2](#2-first-layer-edges-one-small-chamfer) and [rule 3](#3-top-edges)). A screw head's recess needs a floor that closes in
   steps, not a slope.
3. **Look again at what still hangs**, or was left as it is because the space must stay free. If nothing hangs, you are done.
4. **Only then think about supports** ([rule 9](#9-overhangs-build-up-first-break-off-support-last)): one you draw, or your slicer's.

[Print Preflight](README.md) suggests the position in step 1, and does the places for pads, pointed reliefs, slopes and chamfers of step 2 in this
order. Slopes come before chamfers because a slope makes new edges, and changes old ones.

## 1. Choose the print direction first

Everything below depends on it. A print is weakest where one layer sits on the next, so a load must not pull the
layers apart.

1. List the loads on the part: what pulls, bends, snaps or clamps it.
2. For each load, find the direction in which it **stretches** the plastic. A bent arm stretches along its length, on
   the outside of the bend. A hook stretches along its shank.
3. Turn the part until each stretch runs **along** the layers, not across them.
4. If one load must cross the layers, keep it small. Make the section there thicker, or carry the load with a screw.
5. Then choose the direction with the fewest overhangs, among those that hold.

The **About Your Part** button of [Print Preflight](README.md), our FreeCAD workbench, suggests a direction by these steps, and draws its
layers on the model. Check the suggestion: it only knows the loads you gave it.

Example: a clip that snaps over an edge is printed lying on its side. Its profile is then drawn in every layer, and the
jaw flexes along the layers. Printed standing up, the same jaw splits between two layers.

**Consider FEM for every part, and write down the answer**, also when it is no. FreeCAD brings the tools (gmsh and
CalculiX), and [`solid.py`](https://github.com/dvystrcil/vt350/blob/main/platform/fem/solid.py) in vt350 runs them.

- **Run it** when a load must cross the layers, when two print directions both look possible, or when a break would
  damage something or hurt someone.
- **Skip it** when nothing much pushes on the part, or when every load clearly runs along the layers in a thick section.
- **What it tells you:** how hard a load pulls the layers apart, and which print direction is better for that load.
- **What it can't tell you:** whether you forgot a load, guessed its size wrong, or chose a bad fit. It also treats the
  part as solid plastic, so a part with infill is weaker than it says.
- **It can rank two directions, but not promise that a part holds**, until the layer strength of your own filament and
  settings has been measured ([#448](https://github.com/dvystrcil/vt350/issues/448), which also makes this one command).
  Until then, start from [the dock end bracket's script](https://github.com/dvystrcil/vt350/blob/main/cad/studies/dock_end_bracket/endbracket_fem_fc.py).

**See the rules in one finished part:** [the CYD desk stand](WORKED-EXAMPLE.md), with the reason for each shape.

## 2. First-layer edges: one small chamfer

- Chamfer the outside edges of the face on the bed by `chamfer.first_layer`. The first layer is squeezed and spreads
  (elephant's foot), and the chamfer gives it room.
- It is one tuned size. Don't step it, and don't round it to whole layers.
- Never put a fillet on a bed edge: its first layers are almost flat overhangs.
- Leave holes sharp, unless a flat-head screw needs its countersink.
- Leave an edge sharp where two printed halves are clamped face to face.
- An edge beside a face too narrow for the chamfer stays sharp. **Look at each one**: the helper skips it.

## 3. Top edges

**Leave them as drawn.** A top edge prints well without a chamfer: a chamfer there only makes the part less sharp to hold. On a face where
something is located or pushed in, it takes away the edge you need.

If a part should be less sharp, turn it on for the whole part. Choose it in the **About Your Part** panel, or write `top_chamfer` in its About
Your Part file (rule 8):

- `"printer"`: `chamfer.top`, or less on a narrow face, always in whole layers (`chamfer.top_step`).
- `"bed"`: exactly `chamfer.first_layer`, the same as the bed side. A face with no room for that gets less, in whole layers.

**One flat face gets one size all the way round:** the largest that every edge has room for. If one edge has no room at all, the whole face
stays sharp. A mix of sizes round one face looks like a mistake.

The VT350's own parts have them on, at `chamfer.top`. Their scripts ask for it, and give each edge its own size.

### What each treatment is for

| Treatment | For | Without it |
| --- | --- | --- |
| Bed chamfer (rule 2) | printing | the squeezed first layer spreads past the edge |
| Pointed relief on a bore lying flat (rule 4) | printing | the top of the bore sags |
| Cone over an upright bore's roof (rule 4) | printing | the roof prints as a bridge, which a small one can take |
| Slope under an overhang (rule 9) | printing | the overhang starts in mid-air |
| Top chamfer (this rule) | the hand | the edge is sharp, and prints well |

Only what is for printing is added without asking. A treatment with no room for it is left out, and Print Check says so.

## 4. Bores: never assume one prints round

The top of a bore lying flat is a bridge, and it sags.

- Draw the bore as a plain circle. Let `teardrop.py` add the point, at the size in the profile.
- **The point is shallow:** its tip stands only `teardrop.apex` above the circle. It gives the seam a place and breaks
  the bridge. It has no flat on top.
- **Never draw a point by hand, and never make it steeper to satisfy a slicer's support warning.** A steep 45° to 55°
  point leaves a tall notch over the hole. Look at how wide the gap is in that layer instead.
- A tilted bore gets the same point once its upper wall is flatter than `teardrop.overhang_deg`.
- The point runs out through an open end of the bore, also where that face leans out over it. A closed end stays as it is.
- An upright bore that ends in a roof gets a cone over it, at `teardrop.flank_deg`. That angle is for these cones only.
  The cone needs `wall.min_floor_layers` of plastic above its tip. Without that room the roof stays flat, and Print Check warns you. A small
  flat roof prints well. Make the part thicker above a large one.
- Keep a bore round where its roundness locates something: a magnet, a bearing, a press fit. Write it down as an
  exception.

## 5. Walls: count lines, not millimetres

A nozzle lays lines of a fixed width. A wall between two whole counts gets gaps or thin filler.

- Make a thin wall a whole number of lines. Lines overlap a little, so with 0.42 outer lines, 0.45 inner lines and 0.2
  layers:

  | Lines | 2 | 3 | 4 | 6 |
  |---|---|---|---|---|
  | Wall, mm | 0.80 | 1.20 | 1.61 | 2.43 |

- In FreeCAD, the **Printed Sizes** button of [Print Preflight](README.md) puts these in your project for your
  sketches to use. It rounds them up to the next 0.01 (1.21, 1.62), so a line is never dropped.
- `wall.min_lines` is the least that counts as a wall at all. A wall that carries a load needs more: start at 4 lines.
- Make floors, lips and pocket depths a whole number of layers. `wall.min_floor_layers` is the least.
- `partchain.sh` and the FreeCAD workbench find these ([`layers.py`](print_preflight/chain/layers.py)). They cut the part into layers, lay the wall
  lines as a slicer would, and warn about filler strips, faces between two layers, and strands in air (rule 9).
- Look for thin places **after** the holes, chamfers and clearances are cut. They are what makes a wall thin.
- Leave no slivers, ledges or grooves without a purpose: each one breaks up the tool path. If nothing moves through a
  gap, fill it.

## 6. Clearances and fits

- Every place where the part touches something needs a number **and a reason**: slides, turns, presses, or just clears.
- Take the number from a printed test piece on your own printer. Print the fit alone first, in three sizes.
- Cut a clearance only where something moves. Clearing all round for a motion that goes one way wastes the wall.
- After you add a clearance, measure the wall that is left (rule 5).

### Stick-on pads and feet

**A place for a pad is optional.** A pad also holds on a plain flat face. Ask for a place when the pad's position matters, or when it gets
pushed sideways. The shape of the place depends on where its face is in the print:

| The pad's face | What it gets | Why |
|---|---|---|
| Beside the bed, or looking up | A recess: 0.8 wider than the pad, and about 0.6 of its height deep. Beside the bed it gets the shallow point of rule 4 | It closes like a lying bore |
| On the bed | **No recess.** A V-shaped ring round the pad's place, 45° on both sides. The pad sits on the face inside it | The whole roof of a recess would be a bridge. The ring closes by itself |
| Hanging over the bed | Nothing. Stick the pad on the face as it is, or turn the part | A recess there would print in mid-air |

- Add the pads to the About Your Part file (rule 8). **Add Printing Treatments** and **Export for Printing** then cut the places, so your drawing stays clean.
- A place that is too near an edge, a hole or another pad, or too thin behind, isn't cut. Print Check says why.
- Keep the part steady. Print Check warns when the part's own weight lies outside its pads. It doesn't know what the part carries: put the pads far
  enough out for that too.
- **What was printed:** recesses of 8.5 x 1.0 for pads of 7.7 x 1.7, on a leg that prints on its side and on a test block. The block had a ring
  on its bed face too, for the same pad and 0.6 deep: it came out open all the way round and easy to see (2026-12-27).

## 7. Inside corners

A sharp inside corner is where a crack starts.

- Round it if nothing has to fit into it.
- If a square part has to fit, cut a small cylinder down the corner. It relieves the stress and clears the square edge.
- Then measure the wall behind the relief. Move or shrink the relief if the wall falls under rule 5.

## 8. The About Your Part file

It says how the part will be printed and used, because the geometry can't. It is a few lines beside the part, in
`<part>.print.json`. The **About Your Part** panel of the workbench writes it, or `printcheck.sh --init <part.step>` writes an empty one.

```json
{
  "up": [0, 0, 1],
  "why_up": "on its side: the jaw's profile is in every layer",
  "loads": [{"what": "the jaw flexes over the edge", "stretch": [0, 1, 0]}],
  "fits": [{"what": "M3 screw in its bore", "clearance": 0.4, "why": "free fit; the nut pulls it tight"}],
  "top_chamfer": "none",
  "exceptions": [{"rule": "bore", "at": [12, 0, 4], "why": "a magnet is pressed in: it must stay round"}]
}
```

- `up`: the print direction, in the part file's own axes.
- `stretch`: the direction from rule 1. A stretch within 45° of `up` fails, unless `"accepted"` says why it holds.
- `loads` and `fits` can be a sentence when there are none: `"none: a cover, nothing pushes on it"`.
- `slopes`, only to turn them off: `false` adds no slopes under what hangs (rule 9). Without it, they are added.
- `pads`, only when you want places for stick-on pads (rule 6): `[{"what": "silicone feet", "diameter": 7.7, "height": 1.7, "at": [[12, 12, 0], [48, 12, 0]]}]`.
  `at` is the middle of each pad, on the face it sticks to, in the part file's own axes.
- `top_chamfer`: `"none"`, or `"printer"` or `"bed"` for a chamfer on the top edges (rule 3). Without it, they get none. Files made before
  Print Preflight 0.2.0 meant `"printer"` when they left it out, so Print Check mentions it until you choose.
- `exceptions`: `rule` is `bed`, `bore`, `slope`, `wall`, `layer` or `air`; `at` is the place the check printed (for `slope`, the
  middle of the overhang's front edge). It covers 1 mm round it, or
  `"within"`.

## 9. Overhangs: build up first, break-off support last

Where a piece of the part starts off the bed, take the first of these that works:

1. **Turn the part, only if the loads allow it.** Strength chooses the position (rule 1); fewer overhangs only decide between
   positions that hold equally well.
2. **Build up to it.** Add permanent material under the overhang: a slope from the part's own wall out to its edge, **60° from
   horizontal and as wide as the whole feature it holds up**. At 60° a slicer that adds supports below 45° leaves it alone, and the full width
   saves tool head moves. [`slope.py`](print_preflight/chain/slope.py) adds it. Or draw a rib standing on the bed; or, over a screw
   head's recess, a floor that closes in steps, one layer each.
3. **Draw a break-off support, only where built-up material would interfere with how the part works:** a mating face, a
   moving part, a screw or a tool, airflow, a clearance. Write down which one.

Don't start with the slicer's automatic support: it fills every hole it finds, and is hard to get out. It is a choice only for what
still hangs after steps 1 and 2. Then write `"support": "slicer"` in the About Your Part file, or choose it in **Print Check**, which asks only when something
still hangs. The check lists every such place, as a warning. For a part of the VT350 it isn't enough: a place that starts in mid-air
needs an exception that says why it can't be built up to.

To see what really hangs, slice with automatic supports off and vt350's `slice-check.py --max-air 5`. It lists every strand with
nothing under it, by layer. A straight one of about 5 mm, held at both ends, prints. The curved edge of a lip sags sooner, and
the slicer calls it a wall, not a bridge.

**How one is made** (measured on the UBBI v91 connector by SilencedFrost, Printables, CC BY-NC-SA 4.0; the idea is
used here, none of its geometry):

- It is a **separate body**. It never touches the part.
- It stands on a **foot on the bed**, `support.foot_layers` thick and wider than the fins, so it sticks.
- Its top stops `support.gap_layers` **empty layers** under the part. That gap is what makes it snap off. Count whole layers.
- Under a **flat underside, close its top**: solid all the way across, or with openings of 1 mm at most. The part's first layer over the gap
  is laid on it. Over open walls that layer sinks into the hollows, and a free end then curls up. This happened to a hook 4 mm thick on a
  hollow support. Three arms of that size, printed on closed tops, came out well. Which closed top comes off most easily isn't known yet.
- Its walls are fins, `support.fin_lines` thick. The UBBI's are one line (0.4). **Slice yours to check:** with classic walls
  and no thin-wall detection, a one-line fin is left out of the print without a warning.
- It stays `support.side_clear` or more from the part at the sides, and more where there is room (the UBBI has 1.5 mm).
- The part has a **flat face** where the support meets it, not a curve or an edge.

**Which shape:**

| What is off the bed | Shape | `kind` |
|---|---|---|
| The edge of an arm, a hook or a round | Fins in a U, open to the side you pull from | `fins` |
| The small end of a finger or a lug | A small hollow cube | `cube` |
| A ledge or a floor inside a hole that opens on the bed | A tube with a web across it | `tube` |

A single straight fin falls over. Join two or more, or give it a round base, as below.

**How it comes out:** by finger, or with small needle-nose pliers. Leave a straight way out, and something to grip or to
push on. Push a tube out through the hole above it, with a hex key on its web.

[`builtin_support.py`](print_preflight/chain/builtin_support.py) draws all three on a parameter sheet, so they stay editable. It draws them
solid: the slicer fills them loosely and closes the top. For a curve or an edge, `closed=False` draws the bare walls of the table above.
Its `check()` measures the empty layers, an open top, the room at the sides and the way out. [The README](README.md#supports-that-break-off) shows how to use it.

### Fins with teeth: for a tall thin wall, or a side that leans out

A tall thin wall sways while it prints, and its top layers miss. A side that leans out at 45° may need a hold too. Here the support stands
**beside** the part, and small teeth hold on to it. Don't use one where a build-up can stay (step 2 above).

> **Before you slice:** in OrcaSlicer, set **Slice gap closing radius** to **0.01**. At its own 0.049 the slicer closes the gap, and every tooth is
> welded to the part. Another slicer may have the same setting under another name.

- **The fin** is four lines thick, stays 1 mm from the part, and gets less deep towards its top. A round base, 16 mm across, keeps it standing.
- **A tooth belongs to the fin's own outline** and gets narrower towards the part: two lines at its tip. So it breaks at the part. A tab
  that runs into the part, or a single line laid against it, breaks at the fin and leaves a stub on the part.
- **Only its top layer comes near**, and stops **0.06 mm** short. The layers below stay 0.35 mm or more away from an upright wall.
- **The seam goes on the fin's outer edge.** A small groove there draws it. Without it, seams landed on the teeth. Look at the seams
  in the slicer's preview, and keep the part's own seam away from the fins too.
- **Teeth stand 8 mm apart, and 4 mm in the upper half**, where the wall sways most.

**What was printed** (one printer, 0.4 mm nozzle, 0.2 mm layers):

| Print | Result |
|---|---|
| Four fins beside a 45° side | 0.06 mm short with a 0.8 mm tip held, and came off clean. 0.03 mm with a 1.2 mm tip nearly fell off by itself |
| A wall 0.8 thick and 60 high, one fin on each side, teeth 8 mm apart | Printed to the top, and both fins came off clean. The same wall without fins split near the top. A faint line crossed the held wall at one tooth |
| The same wall, teeth 4 mm apart in the upper half | Better than with 8 mm. Its base had bowed, so the faint line may come from the base lifting, and not only from the wall swaying |
| The same again, with mouse ears 0.15 mm from the wall's foot | The mouse ears worked. The printer stopped just below 50 mm for another reason, so this print doesn't show whether the faint line is gone |

**Not printed yet:** any other nozzle, layer height or wall.

**Hold the base down with mouse ears.** A long narrow foot curls up at its ends, and then everything above it moves. A mouse ear is a disc, one layer
thick, at each corner of the foot.

- **Leave a gap between the ear and the part: half a line or less.** The ear must not be joined to the part. The gap is small enough for the ear
  to hold the corner down, and the ear still pinches off by hand. 0.15 mm worked.
- **Draw the ears yourself, on the part only.** OrcaSlicer's own *Mouse ear* brim leaves a gap too, but it also puts ears at the foot of each fin,
  against the part, and they can tie the two together. Set **Brim type** to **No-brim**.
- **Set *Elephant foot compensation* to 0 when the ears are drawn.** It trims the first layer on both sides of the gap: at 0.1, a gap drawn
  0.05 wide was 0.25 in the G-code.

**A tall, thin part that rocks or has ripples: hold its base and print it slower.** One real part has shown this: a sleeve 128 x 26 mm on
the bed and 195 mm tall, with walls about 2 mm thick, in PETG. The first print rocked on a flat table and its walls had ripples. These settings
gave a flat base and clean walls, with no fins:

| Setting | First print | Second print |
|---|---|---|
| Mouse ears | none | round both ends, 0.15 mm from the part |
| Brim | 9 mm, outer only, 0.1 mm gap | the same, 0.15 mm gap |
| Elephant foot compensation | 0.1 | 0 |
| Bed | 75 °C | 80 °C |
| First layer | 150 to 200 mm/s | 50 mm/s |
| Walls and infill | 200 to 700 mm/s | 80 mm/s |
| Acceleration | 15150 mm/s² | 3000 mm/s² |

Everything changed at once, and the second part also had a window in its back wall. So this doesn't show which setting did it, or whether you need
them all. The print took 5 h 43 min instead of 3 h 26 min. The brim works here because there are no fins for it to tie to the part.

[`brace.py`](print_preflight/chain/brace.py) draws the fin for your part, and its `check()` measures every layer. [The README](README.md#fins-that-break-off) shows how to use it.

### Export and slice

Export the part twice: alone, for `printcheck.sh`, and together with its supports, to slice with automatic supports **off**.
`slice-check.py --max-air 5` counts a strand as held where a fin stands one empty layer under it.

## 10. Before you print

1. Run the check: `printcheck.sh <part.step>`. It fails on a missed bed chamfer, a bore with no point or
   a steep one, a thin wall or floor, and an incomplete About Your Part file. It warns about edges with no room for the chamfer, and
   about sharp inside corners. **It can't tell whether your loads and fits are right, or all there.**
2. Slice the part in its print direction. [`slice-check.py`](https://github.com/dvystrcil/vt350/blob/main/platform/parts/slice-check.py) reports supports, bridges and time.
3. Look at the layers through each thin wall, bore and joint.
4. Check that a support can come out: room for pliers, something to grip, and a straight way out.
5. Check that the parts can be put together, one after another. Fitting in the final place isn't enough.
