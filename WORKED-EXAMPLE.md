# A worked example: the CYD desk stand

One finished part that follows the [print rules](PRINT-RULES.md), and the reason for each shape. Copy the reasoning, not
the dimensions. The owner picked it as the pattern to follow: "there is strength (and elegance) in its simplicity".

It holds a small touch-screen board at a 15° lean, with four M3 screws and nuts.
[See it in 3D](https://fc-gallery.sirddail.net/#/m/cyd-stand/2). The source is
[`cyd_plate.py`](https://github.com/dvystrcil/cyd-media-remote/blob/main/cad/cyd_plate.py) and
[`stand_fc.py`](https://github.com/dvystrcil/cyd-media-remote/blob/main/cad/stand_fc.py) (models: CC BY-NC 4.0).

## The whole part is four simple shapes

A flat base, a 4 mm leaning plate, two triangular gussets behind it, and four round standoffs. Everything else either
removes material that does no work, or lets one of these four print cleanly.

## Each shape and its reason

| Shape | Why |
|---|---|
| **Stands on its base** | The largest flat face is on the bed, and the lean is only 15° from upright |
| **Two gussets at the plate's edges** | A tap on the screen bends the plate back. The gussets carry that into the base, and leave the middle open |
| **Two windows with pointed tops** | They remove material where nothing pushes, and keep the board's buttons and card slot in reach |
| **A chin under each standoff** | It fills the overhang with permanent material, so no support is needed |
| **Nut pockets with a pointed roof** | A flat-topped pocket would end in a bridge. The side flats still stop the nut turning |
| **Top corners concentric with the board's** | The plate follows the board's outline with an even margin |

### Cutting material away: the pointed window

- **Cut where no load passes.** A 6 mm frame stays around the windows and between them, so the load still has a way down
  from each standoff.
- **Point the top.** One flat-topped window would have been a 60 mm bridge. Two windows, each with a 50° roof, close
  gradually from both sides.
- **Cut downward through a leaning plate.** The window is cut 55° below horizontal. Cut straight through, the roof's
  ridge was too flat and the slicer supported it.
- **Bring the point back after rounding.** Rounding the inside corners turns the point into an arch, whose top is a bridge
  again. The last 5 mm is cut back to a point.
- **Expect to save material, not much time.** The windows take about a third out of the plate's face. But they add edges,
  and edges print slowly.

This 50° roof is for **windows and pockets**. A round screw bore keeps the shallow point of rule 4.

### Adding material: the chin

- Each standoff sticks out 6 mm from the plate, so its underside would hang in the air.
- The chin is as wide as the standoff. It slopes from the standoff's lowest front point back to the plate, 60° from
  horizontal. The usual limit is 45°, so there is margin.
- It sits where nothing else needs the space, behind the board. **If it had been in the way of something, that would be the
  place for a break-off support instead.**

## What it measures

| | |
|---|---|
| The print check (`printcheck.sh`) | OK: 0 fails, 12 sharp-inside-corner warnings, all where a standoff or chin meets the plate |
| Longest line laid across air | 3.8 mm, in the screw bores |
| Print | 59 min, 35 g (sliced on 2026-12-03 with automatic supports on, which added 0.3 cm³ the part doesn't need) |

## What to take from it

1. Start with the fewest shapes that carry the load to the bed.
2. Remove material only where no load passes, and shape the hole so it closes by itself.
3. Add material where something would hang in the air.
4. Stop. If a feature has no reason you can write in the table above, leave it out.

It is a small, lightly loaded part. It says nothing about moving parts, tight fits or heavy loads.
