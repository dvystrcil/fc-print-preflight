# Print Chain: a FreeCAD workbench

Two buttons that get a part ready for 3D printing without leaving FreeCAD. They run [the print chain](../chain/README.md) on
your own computer, and need no AI.

| Button | What it does |
|---|---|
| **Print note** | A form for the print direction, the loads and the fits. Click a face, and say it goes on the bed |
| **Check** | Checks the part against [the print rules](../freecad/PRINT-RULES.md). Each problem is marked on the model |

![A wall that is too thin beside a screw hole, marked in red on the model](docs/check.png)

## Install

You need FreeCAD 26.3 and a checkout of this repository.

**Caution:** link the folder, don't copy it. The buttons run the chain from the checkout the folder is in.

1. In FreeCAD, open the Python console (View → Panels → Python console).
2. Type `App.getUserAppDataDir()`. It prints your FreeCAD data folder.
3. Close FreeCAD.
4. Make the link, with your own two paths:

   ```bash
   ln -s /path/to/vt350/platform/freecad-workbench "/path/to/FreeCAD data folder/Mod/PrintChain"
   ```

5. Start FreeCAD, and choose **Print Chain** in the workbench list.

To remove it, delete the link.

## Use it

![The print note form beside a hook, complete](docs/note.png)

1. Open your project, and save it. The note goes beside the file.
2. Click **Print note**.
3. Click the face that goes on the bed, then **Selected face goes on the bed**.
4. Write down the loads and the fits. The line at the top says what is still missing.
5. Click **OK**, then **Check**.
6. Click a line in the list to see its place. Red must be repaired. Orange is for you to look at.
7. Repair the sketches, and click **Check again**.

**Your own printer:** click **Printer...** and choose your copy of [`print-profile.json`](../../cad/data/print-profile.json).
Until you do, the check uses the VT350's numbers.

## Good to know

- The check works on a copy. Your project isn't changed, and changes you haven't saved are checked too.
- It doesn't write the STL yet. Use [`partchain.sh`](../chain/README.md) for that; it reads the same note.
- FreeCAD waits while the check runs: a second or two for a small part, longer for a complex one.
- Tested on Linux with FreeCAD 26.3. Windows and macOS haven't been tried.
