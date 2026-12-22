# The workbench in a real FreeCAD window, driven as a person would. Needs FreeCAD and Xvfb; not in CI. Uses its own empty
# FreeCAD settings (FREECAD_USER_HOME), never yours:
#
#   D=$(mktemp -d); FREECAD_USER_HOME=$D WB_SHOTS=$D xvfb-run -a -s "-screen 0 1600x1000x24" $APP -M $PWD/platform/freecad-workbench \
#       $PWD/platform/freecad-workbench/tests/test_workbench_gui.py        # result in $D/result.txt, screenshots beside it
import hashlib, os, shutil, sys, tempfile, traceback, unittest

import FreeCAD as App, FreeCADGui as Gui
from PySide import QtCore, QtWidgets as W

SHOTS = os.environ["WB_SHOTS"]; OUT = open(os.path.join(SHOTS, "result.txt"), "w")
from printchain_wb import where, checkpanel, notepanel
EX = os.path.join(where.ROOT, "platform/chain/example")
V = App.Vector


def spin(n=30):
    for _ in range(n): W.QApplication.processEvents(); QtCore.QThread.msleep(10)


def shot(name): spin(); Gui.getMainWindow().grab().save(os.path.join(SHOTS, name + ".png"))


class Window(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory(); self.p = os.path.join(self.t.name, "hook.FCStd"); shutil.copy(os.path.join(EX, "wall-hook.FCStd"), self.p)
        self.doc = App.openDocument(self.p); Gui.activateWorkbench("PrintChainWorkbench"); Gui.activeDocument().activeView().viewIsometric(); Gui.SendMsgToActiveView("ViewFit"); spin()
        self.body = self.doc.getObject("Hook"); self.note = os.path.join(self.t.name, "hook.print.json")

    def tearDown(self):
        if Gui.Control.activeDialog(): Gui.Control.closeDialog()
        spin(5); App.closeDocument(self.doc.Name); self.t.cleanup()

    def face(self, way):
        i = next(i for i, f in enumerate(self.body.Shape.Faces, 1) if f.Surface.TypeId == "Part::GeomPlane" and f.normalAt(0, 0).isEqual(V(*way), 1e-6))
        Gui.Selection.clearSelection(); Gui.Selection.addSelection(self.body.Tip, f"Face{i}")

    def open(self, name): Gui.runCommand(name); spin(); self.assertTrue(Gui.Control.activeDialog())

    def test_both_buttons_are_in_the_toolbar(self):
        self.assertIn("PrintChain_Check", Gui.listCommands()); bars = [b for b in Gui.getMainWindow().findChildren(W.QToolBar) if b.windowTitle() == "Print Chain"]
        self.assertEqual(len([a for a in bars[0].actions() if not a.isSeparator()]), 2)

    def test_a_clicked_face_sets_the_direction_and_the_note_is_saved(self):
        p = notepanel.NotePanel(self.doc); Gui.Control.showDialog(p); self.assertIn("Still to do", p.state.text())
        self.face((-1, 0, 0)); p.on_bed(); self.assertEqual(p.up.text(), "1, 0, 0")
        p.why.setText("lies on its side, so the hook's shape is drawn in every layer")
        p.loads.add(("a bag hangs on the arm", "", "")); self.face((0, 1, 0)); p.pick_load(); self.assertEqual(p.loads.rows()[0][1], "0, 1, 0")
        p.fits.add(("M4 screw", "0.5", "slides in")); self.assertEqual(p.state.text(), "The note is complete."); shot("1-print-note")
        p.accept(); self.assertEqual(where.chain().pn.problems(where.chain().pn.load(self.note)), [])

    def test_a_good_part_passes_and_the_project_is_left_alone(self):
        shutil.copy(os.path.join(EX, "wall-hook.print.json"), self.note); sha = lambda: hashlib.sha256(open(self.p, "rb").read()).hexdigest(); before, n = sha(), len(self.doc.Objects)
        p = checkpanel.CheckPanel(self.doc); Gui.Control.showDialog(p); self.assertEqual([r["result"] for r in p.receipts], ["OK"], p.head.text())
        self.assertEqual((sha(), len(self.doc.Objects), App.ActiveDocument.Name, len(App.listDocuments())), (before, n, self.doc.Name, 1)); shot("2-check-ok"); p.reject()
        want = where.chain().rc.load(os.path.join(EX, "wall-hook.receipt.json")); self.assertEqual(where.chain().rc.differences(want, p.receipts[0]), [])

    def test_an_unsaved_change_is_checked_and_its_place_is_marked(self):
        shutil.copy(os.path.join(EX, "wall-hook.print.json"), self.note); self.doc.getObject("Params").set("SCREW_2", "47.2"); self.doc.recompute(); Gui.SendMsgToActiveView("ViewFit")
        g = Gui.activeDocument().activeView().getSceneGraph(); before = g.getNumChildren()
        p = checkpanel.CheckPanel(self.doc); Gui.Control.showDialog(p); walls = [f for f in p.receipts[0]["fails"] if f["rule"] == "wall"]; self.assertTrue(walls, p.head.text())
        self.assertAlmostEqual(walls[0]["at"][2], 49.7, delta=1.0); self.assertEqual(g.getNumChildren(), before + 1)
        p.list.setCurrentItem(p.list.topLevelItem(0)); Gui.SendMsgToActiveView("ViewFit"); shot("3-check-found"); p.reject(); self.assertEqual(g.getNumChildren(), before)

    def test_no_note_yet_says_which_button_to_use(self):
        p = checkpanel.CheckPanel(self.doc); self.assertIn("Print note button", p.head.text()); p.marks.clear()

    def test_the_buttons_open_their_panels(self):
        self.open("PrintChain_Note"); Gui.Control.closeDialog(); spin(); self.open("PrintChain_Check"); Gui.Control.closeDialog()


def go():
    try: unittest.TextTestRunner(stream=OUT, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Window))
    except Exception: traceback.print_exc(file=OUT)
    OUT.flush(); os._exit(0)


QtCore.QTimer.singleShot(1500, go)
