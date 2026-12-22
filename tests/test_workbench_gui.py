# The workbench in a real FreeCAD window, driven as a person would. Needs FreeCAD and Xvfb; not in CI. Uses its own empty
# FreeCAD settings (FREECAD_USER_HOME), never yours:
#
#   D=$(mktemp -d); FREECAD_USER_HOME=$D WB_SHOTS=$D xvfb-run -a -s "-screen 0 1312x860x24" $APP -M $PWD/platform/freecad-workbench \
#       $PWD/platform/freecad-workbench/tests/test_workbench_gui.py        # result in $D/result.txt, screenshots beside it. Clicks need libXtst
import ctypes, hashlib, os, shutil, sys, tempfile, traceback, unittest

import FreeCAD as App, FreeCADGui as Gui
from PySide import QtCore, QtWidgets as W

SHOTS = os.environ["WB_SHOTS"]; OUT = open(os.path.join(SHOTS, "result.txt"), "w")
from print_preflight import where, checkpanel, notepanel
EX = os.path.join(where.ROOT, "platform/chain/example")
V = App.Vector


def spin(n=30):
    for _ in range(n): W.QApplication.processEvents(); QtCore.QThread.msleep(10)


X11 = ctypes.CDLL("libX11.so.6"); XT = ctypes.CDLL("libXtst.so.6"); X11.XOpenDisplay.restype = ctypes.c_void_p; DISPLAY = ctypes.c_void_p(X11.XOpenDisplay(None))


def click(point):
    """a real mouse click on a point of the model: the X server's own mouse, so it takes the same way as a hand's"""
    v = Gui.activeDocument().activeView(); s = v.getPointOnScreen(V(*point)); g = max((w for w in Gui.getMainWindow().findChildren(W.QWidget) if "OpenGLWidget" in w.metaObject().className()), key=lambda w: w.width())
    at = g.mapToGlobal(QtCore.QPoint(s[0], g.height() - s[1]))
    for d in (4, 0): XT.XTestFakeMotionEvent(DISPLAY, -1, at.x() - d, at.y() - d, 0); X11.XFlush(DISPLAY); spin(12)
    for down in (1, 0): XT.XTestFakeButtonEvent(DISPLAY, 1, down, 0); X11.XFlush(DISPLAY); spin(6)
    spin(30)


def shot(name): spin(); Gui.getMainWindow().grab().save(os.path.join(SHOTS, name + ".png"))


class Window(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory(); self.p = os.path.join(self.t.name, "hook.FCStd"); shutil.copy(os.path.join(EX, "wall-hook.FCStd"), self.p)
        self.doc = App.openDocument(self.p); Gui.activateWorkbench("PrintPreflightWorkbench"); Gui.activeDocument().activeView().viewIsometric(); Gui.SendMsgToActiveView("ViewFit"); spin()
        self.body = self.doc.getObject("Hook"); self.note = os.path.join(self.t.name, "hook.print.json")

    def tearDown(self):
        if Gui.Control.activeDialog(): Gui.Control.closeDialog()
        spin(5); App.closeDocument(self.doc.Name); self.t.cleanup()

    def face(self, way):
        i = next(i for i, f in enumerate(self.body.Shape.Faces, 1) if f.Surface.TypeId == "Part::GeomPlane" and f.normalAt(0, 0).isEqual(V(*way), 1e-6))
        Gui.Selection.clearSelection(); Gui.Selection.addSelection(self.body.Tip, f"Face{i}")

    def open(self, name): Gui.runCommand(name); spin(); self.assertTrue(Gui.Control.activeDialog())

    def test_both_buttons_are_in_the_toolbar(self):
        self.assertIn("PrintPreflight_Check", Gui.listCommands()); bars = [b for b in Gui.getMainWindow().findChildren(W.QToolBar) if b.windowTitle() == "Print Preflight"]
        self.assertEqual(len([a for a in bars[0].actions() if not a.isSeparator()]), 2)

    def form(self):
        p = notepanel.NotePanel(self.doc); Gui.Control.showDialog(p); spin(40); self.addCleanup(p.done); return p

    def test_it_suggests_the_side_and_says_what_is_missing(self):
        p = self.form(); self.assertIn(p.up.text(), ("1, 0, 0", "-1, 0, 0")); self.assertTrue(p.choice.currentText().startswith("Suggested: "), p.choice.currentText())
        self.assertIn("smallest layer", p.why.text()); self.assertIn("loads", p.state.text()); self.assertFalse(os.path.exists(self.note)); shot("1-suggested")

    def test_a_real_click_overrides_the_suggestion_and_shows_what_it_costs(self):
        p = self.form(); self.assertFalse(p.bed.isEnabled()); click((8, 0, 31)); self.assertIn("Selected: Face", p.picked.text()); self.assertTrue(p.bed.isEnabled())
        p.bed.click(); spin(); self.assertEqual(p.up.text(), "0, 1, 0"); self.assertIn("is on the bed", p.picked.text()); self.assertIn("front on the bed", p.choice.currentText())
        self.assertIn("(suggested:", p.facts.text()); shot("2-front-on-the-bed"); p.choice.setCurrentIndex(0); p.choose(0); self.assertIn(p.up.text(), ("1, 0, 0", "-1, 0, 0"))

    def test_a_curved_face_says_so(self):
        p = self.form(); Gui.Selection.clearSelection(); i = next(i for i, f in enumerate(self.body.Shape.Faces, 1) if f.Surface.TypeId == "Part::GeomCylinder"); Gui.Selection.addSelection(self.body.Tip, f"Face{i}"); spin(5)
        self.assertIn("isn't flat", p.picked.text()); self.assertFalse(p.bed.isEnabled())

    def test_loads_change_the_suggestion_but_not_a_choice(self):
        p = self.form(); chosen = p.up.text(); p.loads.add(("a push from the side", "1, 0, 0", "")); spin(5)
        self.assertEqual(p.up.text(), chosen); self.assertIn("pulls the layers apart", p.facts.text()); self.assertNotIn(p.found[0]["up"][0], (1.0, -1.0)); self.assertIn("across the layers", p.state.text())

    def test_the_note_is_saved_and_read_back(self):
        p = self.form(); p.why.setText("on its side: the hook's shape is in every layer"); e = p.loads.add(("a bag hangs on the arm", "", "")); spin(5)
        self.face((0, 1, 0)); p.pick_load(e[1]); self.assertEqual(p.loads.rows()[0][1], "0, 1, 0"); p.fits.add(("M4 screw", "0.5", "slides in")); self.assertEqual(p.state.text(), "The note is complete."); shot("3-complete")
        p.accept(); spin(); self.assertEqual(where.chain().pn.problems(where.chain().pn.load(self.note)), []); q = self.form(); self.assertEqual((q.why.text(), q.loads.rows()[0][1]), ("on its side: the hook's shape is in every layer", "0, 1, 0"))

    def test_it_fits_a_narrow_panel(self):
        p = self.form(); p.loads.add(("a", "0, 1, 0", "")); p.fits.add(("b", "0.5", "c")); spin(); self.assertLessEqual(p.form.minimumSizeHint().width(), 320)
        p.reject(); c = checkpanel.CheckPanel(self.doc); Gui.Control.showDialog(c); spin(); self.assertLessEqual(c.form.minimumSizeHint().width(), 320); c.reject()

    def test_closing_takes_the_drawing_away(self):
        g = Gui.activeDocument().activeView().getSceneGraph(); n = g.getNumChildren(); p = self.form(); self.assertEqual(g.getNumChildren(), n + 1); p.reject(); self.assertEqual(g.getNumChildren(), n)

    def test_a_good_part_passes_and_the_project_is_left_alone(self):
        shutil.copy(os.path.join(EX, "wall-hook.print.json"), self.note); sha = lambda: hashlib.sha256(open(self.p, "rb").read()).hexdigest(); before, n = sha(), len(self.doc.Objects)
        p = checkpanel.CheckPanel(self.doc); Gui.Control.showDialog(p); self.assertEqual([r["result"] for r in p.receipts], ["OK"], p.head.text())
        self.assertEqual((sha(), len(self.doc.Objects), App.ActiveDocument.Name, len(App.listDocuments())), (before, n, self.doc.Name, 1)); shot("4-check-ok"); p.reject()
        want = where.chain().rc.load(os.path.join(EX, "wall-hook.receipt.json")); self.assertEqual(where.chain().rc.differences(want, p.receipts[0]), [])

    def test_an_unsaved_change_is_checked_and_its_place_is_marked(self):
        shutil.copy(os.path.join(EX, "wall-hook.print.json"), self.note); self.doc.getObject("Params").set("SCREW_2", "47.2"); self.doc.recompute(); Gui.SendMsgToActiveView("ViewFit")
        g = Gui.activeDocument().activeView().getSceneGraph(); before = g.getNumChildren()
        p = checkpanel.CheckPanel(self.doc); Gui.Control.showDialog(p); walls = [f for f in p.receipts[0]["fails"] if f["rule"] == "wall"]; self.assertTrue(walls, p.head.text())
        self.assertAlmostEqual(walls[0]["at"][2], 49.7, delta=1.0); self.assertEqual(g.getNumChildren(), before + 1)
        p.list.setCurrentItem(p.list.topLevelItem(0)); Gui.SendMsgToActiveView("ViewFit"); shot("5-check-found"); p.reject(); self.assertEqual(g.getNumChildren(), before)

    def test_no_note_yet_says_which_button_to_use(self):
        p = checkpanel.CheckPanel(self.doc); self.assertIn("Print note button", p.head.text()); p.marks.clear()

    def test_the_buttons_open_their_panels(self):
        self.open("PrintPreflight_Note"); Gui.Control.closeDialog(); spin(); self.open("PrintPreflight_Check"); Gui.Control.closeDialog()


def go():
    Gui.getMainWindow().showMaximized(); Gui.getMainWindow().resize(1312, 860); spin(50)
    try: unittest.TextTestRunner(stream=OUT, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Window))
    except Exception: traceback.print_exc(file=OUT)
    OUT.flush(); os._exit(0)


QtCore.QTimer.singleShot(1500, go)
