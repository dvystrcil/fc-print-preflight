# The workbench in a real FreeCAD window, driven as a person would. Needs FreeCAD and Xvfb; not in CI. Uses its own empty
# FreeCAD settings (FREECAD_USER_HOME), never yours:
#
# From a checkout (test_copy.sh runs it in a plain copy instead):
#   D=$(mktemp -d); FREECAD_USER_HOME=$D WB_SHOTS=$D xvfb-run -a -s "-screen 0 1312x860x24" $APP -M $PWD \
#       $PWD/tests/test_workbench_gui.py        # result in $D/result.txt, screenshots beside it. Clicks need libXtst
import ctypes, hashlib, json, os, re, shutil, sys, tempfile, time, traceback, unittest

import FreeCAD as App, FreeCADGui as Gui, Part
from PySide import QtCore, QtWidgets as W

SHOTS = os.environ["WB_SHOTS"]; OUT = open(os.path.join(SHOTS, "result.txt"), "w")
from print_preflight import where, checkpanel, notepanel, layerspanel, sizespanel, exportpanel, applypanel, platepanel, printerpanel, marks, noteform, printer as pr
PROFILE = where.profile()
EX = os.path.join(os.path.dirname(where.HERE), "example")
V = App.Vector


def spin(n=30):
    for _ in range(n): W.QApplication.processEvents(); QtCore.QThread.msleep(10)


X11 = ctypes.CDLL("libX11.so.6"); XT = ctypes.CDLL("libXtst.so.6"); X11.XOpenDisplay.restype = ctypes.c_void_p; DISPLAY = ctypes.c_void_p(X11.XOpenDisplay(None))


def click(point):
    """a real mouse click on a point of the model: the X server's own mouse, so it takes the same way as a hand's"""
    v = Gui.activeDocument().activeView(); s = v.getPointOnScreen(V(*point)); g = max((w for w in widgets() if "OpenGLWidget" in w.metaObject().className()), key=lambda w: w.width())
    at = g.mapToGlobal(QtCore.QPoint(s[0], g.height() - s[1]))
    for d in (4, 0): XT.XTestFakeMotionEvent(DISPLAY, -1, at.x() - d, at.y() - d, 0); X11.XFlush(DISPLAY); spin(12)
    for down in (1, 0): XT.XTestFakeButtonEvent(DISPLAY, 1, down, 0); X11.XFlush(DISPLAY); spin(6)
    spin(30)


def widgets():
    """every widget in the window. PySide can still hand out a 3D view whose project is closed; that one is left out"""
    def alive(w):
        try: w.isVisible(); return True
        except RuntimeError: return False
    return [w for w in Gui.getMainWindow().findChildren(W.QWidget) if alive(w)]


def key(w, code, more=QtCore.Qt.NoModifier, text=""):
    """press a key in a field, and let go. True: the field used it"""
    from PySide import QtGui
    k = QtGui.QKeyEvent(QtCore.QEvent.KeyPress, code, more, text); w.event(k); W.QApplication.sendEvent(w, QtGui.QKeyEvent(QtCore.QEvent.KeyRelease, code, more, text)); return k.isAccepted()


def keys(w, words):
    for c in words: key(w, QtCore.Qt.Key(ord(c.upper())), text=c)


def shot(name): spin(); Gui.getMainWindow().grab().save(os.path.join(SHOTS, name + ".png"))


class Window(unittest.TestCase):
    def setUp(self):
        where.set_profile(PROFILE)
        self.t = tempfile.TemporaryDirectory(); self.p = os.path.join(self.t.name, "hook.FCStd"); shutil.copy(os.path.join(EX, "wall-hook.FCStd"), self.p)
        self.doc = App.openDocument(self.p); Gui.activateWorkbench("PrintPreflightWorkbench"); Gui.activeDocument().activeView().viewIsometric(); Gui.SendMsgToActiveView("ViewFit"); spin()
        self.body = self.doc.getObject("Hook"); self.note = os.path.join(self.t.name, "hook.print.json")

    def tearDown(self):
        if Gui.Control.activeDialog(): Gui.Control.closeDialog()
        spin(5); App.closeDocument(self.doc.Name); self.t.cleanup()

    def face(self, way):
        i = next(i for i, f in enumerate(self.body.Shape.Faces, 1) if f.Surface.TypeId == "Part::GeomPlane" and f.normalAt(0, 0).isEqual(V(*way), 1e-6))
        Gui.Selection.clearSelection(); Gui.Selection.addSelection(self.body.Tip, f"Face{i}")

    def open(self, name): Gui.runCommand(name); spin(); self.assertTrue(Gui.Control.activeDialog(), name)

    def test_all_buttons_are_in_the_toolbar(self):
        self.assertIn("PrintPreflight_Check", Gui.listCommands()); bars = [b for b in Gui.getMainWindow().findChildren(W.QToolBar) if b.windowTitle() == "Print Preflight"]
        self.assertEqual(len([a for a in bars[0].actions() if not a.isSeparator()]), 7)

    def test_every_panel_shows_its_buttons_name_and_icon(self):
        """so a person sees which button a panel came from. Without an icon of its own, FreeCAD shows its own logo there"""
        from PySide import QtGui
        see = lambda icon: icon.pixmap(32, 32).toImage(); info = lambda n: Gui.Command.get("PrintPreflight_" + n).getInfo(); own = lambda n: see(QtGui.QIcon(info(n)["pixmap"])); self.noted()
        self.assertFalse(own("Check").isNull()); self.assertFalse(own("Check") == own("Layers"), "the test can tell two icons apart")
        panels = (sizespanel.SizesPanel, notepanel.NotePanel, layerspanel.LayersPanel, checkpanel.CheckPanel, applypanel.ApplyPanel, exportpanel.ExportPanel)
        for make, name in zip(panels, ("Sizes", "Note", "Layers", "Check", "Apply", "Export")):
            with self.subTest(name):
                p = make(self.doc); Gui.Control.showDialog(p); spin(); f = p.form
                try: self.assertEqual(f.windowTitle(), info(name)["menuText"]); self.assertFalse(f.windowIcon().isNull(), "no icon of its own"); self.assertTrue(see(f.windowIcon()) == own(name))
                finally: p.reject(); spin(5)
        p = printerpanel.PrinterPanel(self.doc, None); self.assertEqual(p.form.windowTitle(), "Printer Settings"); self.assertFalse(p.form.windowIcon().isNull()); self.assertTrue(see(p.form.windowIcon()) == own("Check"))      # it opens from Print Check

    def test_the_tooltips_say_what_a_button_does(self):
        """FreeCAD's rule (FEP-0007): 'Creates ...', and no full stop on a short one"""
        for n in ("Sizes", "Note", "Layers", "Check", "Apply", "Export"):
            t = Gui.Command.get("PrintPreflight_" + n).getInfo()["toolTip"]; self.assertRegex(t, r"^[A-Z][a-z]+s [^.]*[^.]$", n)

    # --- each panel leads to the next (the owner, 2026-12-24)
    def now(self):
        """the title of the one form that is open, or None"""
        got = {w.windowTitle() for w in widgets() if w.isVisible() and w.windowTitle() in ("Printed Sizes", "About Your Part", "Layers", "Print Check", "Add Printing Treatments", "Export for Printing", "Make a Plate", "Printer Settings")}
        self.assertLessEqual(len(got), 1, got); return next(iter(got), None)

    def nodes(self): return Gui.activeDocument().activeView().getSceneGraph().getNumChildren()
    def press(self, words): next(b for b in Gui.getMainWindow().findChildren(W.QPushButton) if b.isVisible() and b.text().replace("&", "") == words).click(); spin(80)
    def esc(self, w=None):
        from PySide import QtGui
        w = w or next(x for x in widgets() if x.isVisible() and x.windowTitle() == self.now()); w.setFocus(); spin(5)
        for kind in (QtCore.QEvent.KeyPress, QtCore.QEvent.KeyRelease):
            try: W.QApplication.sendEvent(w, QtGui.QKeyEvent(kind, QtCore.Qt.Key_Escape, QtCore.Qt.NoModifier))
            except RuntimeError: break                        # the form went with the key press
        spin(80)

    def arm(self):
        """a project with a beam that hangs 15 mm above the bed and a lip that starts in mid-air at 8 mm"""
        d = App.newDocument("arm"); self.addCleanup(lambda: App.closeDocument(d.Name)); note = os.path.join(self.t.name, "arm.print.json")
        s = Part.makeBox(10, 10, 30).fuse(Part.makeBox(10, 10, 5, V(10, 0, 15))).fuse(Part.makeBox(4, 10, 8, V(16, 0, 8))).removeSplitter(); d.addObject("Part::Feature", "Arm").Shape = s; d.recompute(); d.saveAs(os.path.join(self.t.name, "arm.FCStd"))
        noteform.save(note, {"up": [0, 0, 1], "why_up": "a test", "loads": "none: a test", "fits": "none: a test"}); Gui.activeDocument().activeView().viewIsometric(); spin(); return d, note

    def test_ok_goes_from_about_your_part_to_the_check_and_on_to_the_export(self):
        self.noted(); n = self.nodes(); self.open("PrintPreflight_Note"); self.assertGreater(self.nodes(), n); self.press("OK"); self.assertEqual(self.now(), "Print Check"); c = checkpanel.CheckPanel.shown; self.assertEqual([r["result"] for r in c.receipts], ["OK"])
        self.assertTrue(c.go.isVisible()); self.assertEqual(c.go.text(), "Export for Printing"); self.assertLess(c.go.y(), c.printer.y()); shot("40-check-leads-to-export"); self.press("Export for Printing"); self.assertEqual(self.now(), "Export for Printing"); self.assertEqual(self.nodes(), n)
        self.assertFalse(os.path.exists(os.path.join(self.t.name, "hook-print"))); self.press("Close"); self.assertIsNone(self.now()); self.assertFalse(Gui.Control.activeDialog())

    def test_cancel_and_esc_in_about_your_part_only_close(self):
        self.noted(); n = self.nodes(); before = open(self.note).read()
        def from_a_sentence(): self.esc(next(e for e in widgets() if isinstance(e, notepanel.Sentence) and e.isVisible()))
        for leave in (lambda: self.press("Cancel"), self.esc, from_a_sentence):
            self.open("PrintPreflight_Note"); leave(); self.assertIsNone(self.now()); self.assertFalse(Gui.Control.activeDialog()); self.assertEqual(self.nodes(), n); self.assertEqual(open(self.note).read(), before)

    def test_about_your_part_goes_back_to_the_panel_that_opened_it(self):
        for name, title in (("Check", "Print Check"), ("Apply", "Add Printing Treatments"), ("Export", "Export for Printing")):
            for leave in (lambda: self.press("OK"), lambda: self.press("Cancel"), self.esc):
                with self.subTest(title):
                    with open(self.note, "w") as f: f.write('{"up": [], "why_up": "", "loads": "", "fits": "", "exceptions": []}')
                    self.open("PrintPreflight_" + name); spin(40)
                    if name == "Export": self.press("Create the Files") if not Gui.getDocument(self.doc.Name).Modified else self.press("Save the Project and Create the Files")
                    self.press("Open the About Your Part Panel"); self.assertEqual(self.now(), "About Your Part"); leave(); self.assertEqual(self.now(), title); Gui.Control.closeDialog(); spin(10)

    def test_the_export_button_is_there_only_when_nothing_is_left_to_fix(self):
        self.noted(); c = checkpanel.CheckPanel(self.doc); Gui.Control.showDialog(c); spin(60); self.assertTrue(c.go.isVisible())
        noteform.save(self.note, dict(where.chain().pn.load(self.note), loads="")); c.run(); self.assertFalse(c.go.isVisible(), "an answer is missing"); self.noted(); c.run(); self.assertTrue(c.go.isVisible())
        self.doc.getObject("Params").set("SCREW_2", "47.2"); self.doc.recompute(); c.run(); self.assertIn("to fix", c.head.text()); self.assertFalse(c.go.isVisible())
        real = checkpanel.check; self.addCleanup(setattr, checkpanel, "check", real)
        def broken(*_): raise RuntimeError("a test")
        checkpanel.check = broken; c.run(); self.assertFalse(c.go.isVisible()); checkpanel.check = real; c.reject(); spin(5)
        d, note = self.arm(); noteform.save(note, dict(where.chain().pn.load(note), support="slicer")); c = checkpanel.CheckPanel(d); Gui.Control.showDialog(c); spin(60); self.assertIn("to review", c.head.text()); self.assertTrue(c.go.isVisible(), "findings to review don't hide it"); self.assertLess(c.go.y(), c.list.y(), "above the list, where it can be seen without scrolling"); c.reject()

    def leads(self):
        """the lines of the open panel that say where OK or Close goes; each must be in sight without scrolling"""
        f = next(x for x in widgets() if x.isVisible() and x.windowTitle() == self.now()); ls = [l for l in f.findChildren(W.QLabel) if l.isVisible() and l.text().startswith(("Click OK", "Click Close"))]
        for l in ls: self.assertEqual(l.visibleRegion().boundingRect().size(), l.size(), l.text())
        return [l.text() for l in ls]

    def test_a_panel_says_where_ok_and_close_go(self):
        """the owner, 2026-12-24: "I don't think people will expect the next panel" """
        self.open("PrintPreflight_Note"); self.assertEqual(self.leads(), ["Click OK to save and continue to Print Check."]); self.press("Cancel")
        self.noted(); self.open("PrintPreflight_Note"); self.assertEqual(self.leads(), ["Click OK to save and continue to Print Check."]); shot("43-note-says-what-ok-does"); self.press("Cancel")
        self.open("PrintPreflight_Layers"); self.assertEqual((self.now(), self.leads()), ("Layers", [])); self.press("Close")
        for name, title in (("Check", "Print Check"), ("Apply", "Add Printing Treatments"), ("Export", "Export for Printing")):
            with self.subTest(title):
                with open(self.note, "w") as f: f.write('{"up": [], "why_up": "", "loads": "", "fits": "", "exceptions": []}')
                self.open("PrintPreflight_" + name); spin(40)
                if name == "Export": self.press("Create the Files") if not Gui.getDocument(self.doc.Name).Modified else self.press("Save the Project and Create the Files")
                self.press("Open the About Your Part Panel"); self.assertEqual(self.leads(), [f"Click OK to save and go back to {title}."]); self.press("OK"); self.assertEqual(self.now(), title); Gui.Control.closeDialog(); spin(10)
        d, _ = self.arm(); self.open("PrintPreflight_Check"); spin(40); c = checkpanel.CheckPanel.shown; c.list.setCurrentRow(next(i for i, x in enumerate(c.found) if x.finding and x.finding["rule"] == "air")); spin(5)
        self.press("Show in Layers"); self.assertEqual((self.now(), self.leads()), ("Layers", ["Click Close to go back to Print Check."])); shot("44-layers-says-what-close-does"); self.press("Close"); self.assertEqual(self.now(), "Print Check"); self.press("Close")

    def test_a_finding_in_mid_air_is_shown_in_layers_and_closing_goes_back(self):
        d, _ = self.arm(); n = self.nodes(); self.open("PrintPreflight_Check"); spin(40); c = checkpanel.CheckPanel.shown; self.assertFalse(c.layers.isVisible(), "nothing is chosen"); fs = c.found; self.assertGreater(len(fs), 1); seen = 0
        for i in range(len(fs)):
            c = checkpanel.CheckPanel.shown; c.list.setCurrentRow(i); spin(5); f = c.found[i].finding; air = bool(f and f["rule"] == "air"); self.assertEqual(c.layers.isVisible(), air, c.list.item(i).text())
            if not air: continue
            if not seen: shot("41-check-show-in-layers")
            high = float(__import__("re").search(r"([\d.]+) above the bed", f["text"])[1]); self.press("Show in Layers"); self.assertEqual(self.now(), "Layers"); p = layerspanel.LayersPanel.shown; k = p.slider.value() - 1
            self.assertAlmostEqual(k * p.s.h, high, delta=0.06); self.assertTrue(p.s.air(k) or p.s.cut(k).difference(p.s.held(k)).area > 0, "the layer has a line in mid-air"); self.assertEqual(self.nodes(), n + 2)
            if not seen: shot("42-layers-from-check")
            self.press("Close") if seen % 2 else self.esc(); self.assertEqual(self.now(), "Print Check"); seen += 1
        self.assertGreater(seen, 1); self.press("Close"); self.assertIsNone(self.now()); self.assertEqual(self.nodes(), n)

    def test_layers_from_the_toolbar_just_closes(self):
        self.noted(); n = self.nodes()
        for leave in (lambda: self.press("Close"), self.esc): self.open("PrintPreflight_Layers"); leave(); self.assertIsNone(self.now()); self.assertFalse(Gui.Control.activeDialog()); self.assertEqual(self.nodes(), n)

    def test_with_two_parts_layers_opens_the_finding_s_own_part(self):
        d, note = self.arm(); o = d.addObject("Part::Feature", "Block"); o.Shape = Part.makeBox(10, 10, 10, V(40, 0, 0)); d.recompute(); d.save(); first = where.chain().pn.load(note)
        for part in ("Arm", "Block"): noteform.save(os.path.join(self.t.name, f"arm-{part}.print.json"), first)
        b = d.addObject("Part::Feature", "Last"); b.Shape = d.getObject("Arm").Shape.translated(V(80, 0, 0)); d.recompute(); d.save(); noteform.save(os.path.join(self.t.name, "arm-Last.print.json"), first)
        self.open("PrintPreflight_Check"); spin(60); c = checkpanel.CheckPanel.shown; self.assertFalse(c.go.isVisible()); parts = [x.part for x in c.found if x.finding and x.finding["rule"] == "air"]; self.assertEqual(set(parts), {"Arm", "Last"})
        i = next(i for i, x in enumerate(c.found) if x.finding and x.finding["rule"] == "air" and x.part == "Last"); c.list.setCurrentRow(i); spin(5); self.press("Show in Layers"); p = layerspanel.LayersPanel.shown; self.assertEqual(p.part.currentText(), "Last"); self.assertTrue(p.s.air(p.slider.value() - 1)); self.press("Close"); self.assertEqual(self.now(), "Print Check")

    def test_a_slow_check_says_that_it_is_busy(self):
        self.noted(); real = checkpanel.check; self.addCleanup(setattr, checkpanel, "check", real); seen = []
        class Painted(QtCore.QObject):
            n = 0
            def eventFilter(self, w, e): self.n += e.type() == QtCore.QEvent.Paint; return False
        eye = Painted()
        def slow(*a): c = checkpanel.CheckPanel.shown; seen.append((self.now(), c.head.text(), eye.n > 0, c.go.isVisible())); return real(*a)
        checkpanel.check = slow; c = checkpanel.CheckPanel(self.doc); c.head.installEventFilter(eye); Gui.Control.showDialog(c); spin(60); self.assertEqual(seen, [("Print Check", "Checking your part\u2026", True, False)]); self.assertEqual(c.head.text(), "No findings. Your part is ready to export.")
        eye.n = 0; self.press("Check Again"); self.assertEqual(seen[1:], seen[:1]); c.reject()

    def test_a_check_closed_before_it_began_does_nothing(self):
        self.noted(); n = self.nodes(); c = checkpanel.CheckPanel(self.doc); Gui.Control.showDialog(c); c.reject(); spin(40); self.assertEqual(c.receipts, []); self.assertEqual(self.nodes(), n); self.assertFalse(Gui.Control.activeDialog())

    def test_the_first_use_goes_from_the_printer_to_about_your_part_and_on(self):
        self.noted(); self.no_printer(); self.open("PrintPreflight_Note"); self.assertEqual(self.now(), "Printer Settings"); self.press("OK"); self.addCleanup(os.remove, where.profile()); self.assertEqual(self.now(), "About Your Part"); self.press("OK"); self.assertEqual(self.now(), "Print Check")

    def test_a_project_that_was_never_saved_is_told_to_save_and_unsaved_changes_are_checked(self):
        said = []; from print_preflight import commands; real = commands.tell; commands.tell = said.append; self.addCleanup(setattr, commands, "tell", real); d = App.newDocument("new"); self.addCleanup(lambda: App.closeDocument(d.Name)); d.addObject("Part::Feature", "B").Shape = Part.makeBox(9, 9, 9); d.recompute()
        Gui.runCommand("PrintPreflight_Note"); spin(); self.assertIn("Save your project first", said[0]); self.assertIsNone(self.now()); App.setActiveDocument(self.doc.Name); Gui.activateWorkbench("PrintPreflightWorkbench"); spin(5)
        self.noted(); self.doc.getObject("Params").set("SCREW_2", "47.2"); self.doc.recompute(); self.open("PrintPreflight_Note"); self.press("OK"); self.assertEqual(self.now(), "Print Check"); self.assertIn("to fix", checkpanel.CheckPanel.shown.head.text())

    def test_the_toolbar_and_the_menu_have_the_three_you_need_together(self):
        want = ["Printed Sizes", "", "About Your Part", "Print Check", "Layers", "Export for Printing", "", "Make a Plate", "Add Printing Treatments"]; words = lambda acts: ["" if a.isSeparator() else a.text().replace("&", "") for a in acts]
        bar = next(b for b in Gui.getMainWindow().findChildren(W.QToolBar) if b.windowTitle() == "Print Preflight"); self.assertEqual(words(bar.actions()), want)
        menu = next(a.menu() for a in Gui.getMainWindow().menuBar().actions() if a.text().replace("&", "") == "Print Preflight"); self.assertEqual(words(menu.actions()), want)

    def test_all_code_comes_from_the_copy(self):
        """test_copy.sh: with WB_COPY, nothing may be loaded from a checkout"""
        if not os.environ.get("WB_COPY"): return
        where.chain(); where.orient(); home = os.path.realpath(os.environ["WB_COPY"]) + os.sep; got = {n: os.path.realpath(m.__file__) for n, m in list(sys.modules.items()) if n.split(".")[0] == "print_preflight" and getattr(m, "__file__", None)}
        self.assertGreater(len(got), 15); self.assertEqual({n: f for n, f in got.items() if not f.startswith(home)}, {}); self.assertFalse(os.path.exists(where.CHECKOUT)); self.assertEqual(where.profile(), os.environ["PRINT_PROFILE"])

    def no_printer(self):
        """as in a new installation: nothing chosen, no PRINT_PROFILE, no checkout"""
        env, home = os.environ.pop("PRINT_PROFILE", None), where.CHECKOUT; where.CHECKOUT = "/nowhere/print-profile.json"; where.set_profile("")
        def back():
            where.CHECKOUT = home
            if env: os.environ["PRINT_PROFILE"] = env
        self.addCleanup(back)

    def panel(self): spin(10); return printerpanel.PrinterPanel.shown

    def test_the_first_click_asks_for_the_printer_and_goes_on(self):
        self.no_printer(); self.open("PrintPreflight_Check"); p = self.panel(); self.assertEqual(p.answers(), {q.key: q.start for q in pr.QUESTIONS}); self.assertIn("The other panels use these settings", p.head.text()); shot("20-your-printer")
        self.assertLessEqual(p.form.minimumSizeHint().width(), 330); p.fields["layer_height"].setText("0.9"); self.assertFalse(p.accept()); spin(5); self.assertTrue(p.wrong["layer_height"].isVisible()); self.assertFalse(p.wrong["nozzle"].isVisible()); shot("21-your-printer-wrong")
        p.fields["layer_height"].setText("0,16"); p.fields["bed_x"].setText("20"); p.fields["bed_x"].setText("256"); self.assertTrue(p.accept()); spin(60); f = where.profile(); self.addCleanup(os.remove, f)
        self.assertTrue(where.is_own(f)); self.assertTrue(f.startswith(App.getUserAppDataDir())); got = where.chain().rc.load(f); self.assertEqual((got["layer_height"], got["bed_mm"]), (0.16, [256.0, 220.0])); self.assertEqual(checkpanel.CheckPanel.shown.receipts[0]["profile"]["layer_height"], 0.16)
        Gui.Control.closeDialog(); spin(5); printerpanel.PrinterPanel.shown = None; self.open("PrintPreflight_Sizes"); self.assertIsNone(self.panel(), "asked twice")

    def test_cancel_at_the_first_question_opens_nothing_and_asks_again(self):
        self.no_printer(); self.open("PrintPreflight_Export"); p = self.panel(); p.reject(); spin(10); self.assertFalse(Gui.Control.activeDialog()); self.assertIsNone(where.printer()[0]); self.open("PrintPreflight_Export"); self.assertIsNotNone(self.panel())

    def test_every_button_asks_first(self):
        self.no_printer()
        for n in ("Sizes", "Note", "Layers", "Check", "Apply", "Export"): printerpanel.PrinterPanel.shown = None; self.open("PrintPreflight_" + n); self.assertIsNotNone(self.panel(), n); self.panel().reject(); spin(5)

    def test_a_linked_checkout_keeps_its_printer_and_is_never_asked(self):
        """the owner's setup: nothing chosen, the folder linked from the repository"""
        self.no_printer(); where.CHECKOUT = os.path.join(self.t.name, "print-profile.json"); shutil.copy(PROFILE, where.CHECKOUT); printerpanel.PrinterPanel.shown = None
        self.open("PrintPreflight_Check"); self.assertIsNone(self.panel()); self.assertEqual(where.profile(), where.CHECKOUT); kept = where.CHECKOUT; where.CHECKOUT = "/nowhere"; self.assertEqual(where.profile(), kept, "remembered")

    def test_changing_the_printer_makes_a_copy_and_comes_back(self):
        before = open(PROFILE, "rb").read(); self.open("PrintPreflight_Check"); checkpanel.CheckPanel.shown.choose(); spin(20); p = self.panel(); self.assertIn("stays as it is", p.head.text()); shot("22-change-printer"); p.reject(); spin(40); self.assertEqual(where.profile(), PROFILE)
        checkpanel.CheckPanel.shown.choose(); spin(20); self.panel().accept(); spin(40); self.assertEqual(where.profile(), PROFILE, "OK without a change keeps the file")
        checkpanel.CheckPanel.shown.choose(); spin(20); p = self.panel(); p.fields["bed_x"].setText("52"); p.fields["bed_y"].setText("52"); p.accept(); spin(40); f = where.profile(); self.addCleanup(os.remove, f); self.assertNotEqual(f, PROFILE); self.assertEqual(open(PROFILE, "rb").read(), before)
        self.assertEqual({k: v for k, v in where.chain().rc.load(f).items() if k != "bed_mm"}, {k: v for k, v in where.chain().rc.load(PROFILE).items() if k != "bed_mm"}); self.assertTrue(checkpanel.CheckPanel.shown.receipts)

    def test_a_new_nozzle_brings_its_lines_unless_you_typed_your_own(self):
        self.no_printer(); self.open("PrintPreflight_Check"); p = self.panel(); p.nozzle("0.6"); self.assertEqual((p.fields["line_outer"].text(), p.fields["line_inner"].text()), ("0.63", "0.68")); p.fields["line_outer"].setText("0.7"); p.nozzle("0.4"); self.assertEqual(p.fields["line_outer"].text(), "0.7")

    def test_a_printer_file_that_is_gone_or_wrong_is_said(self):
        self.no_printer(); where.set_profile(os.path.join(self.t.name, "gone.json")); self.open("PrintPreflight_Check"); p = self.panel(); self.assertIn("gone.json", p.head.text())
        bad = os.path.join(self.t.name, "bad.json"); open(bad, "w").write("{}"); p.use(bad); self.assertIn("bad.json", p.head.text()); self.assertTrue(Gui.Control.activeDialog()); p.use(PROFILE); spin(40); self.assertEqual(where.profile(), PROFILE); self.assertTrue(checkpanel.CheckPanel.shown.receipts)

    def form(self):
        p = notepanel.NotePanel(self.doc); Gui.Control.showDialog(p); spin(40); self.addCleanup(p.done); return p

    def test_it_suggests_the_side_and_says_what_is_missing(self):
        p = self.form(); self.assertIn(p.up.text(), ("1, 0, 0", "-1, 0, 0")); self.assertTrue(p.choice.currentText().startswith("Suggested: "), p.choice.currentText())
        self.assertIn("smallest layer", p.why.text()); self.assertIn("a bag hangs on the arm", p.state.text()); self.assertFalse(os.path.exists(self.note)); shot("1-suggested")

    def test_a_real_click_overrides_the_suggestion_and_shows_what_it_costs(self):
        p = self.form(); self.assertFalse(p.bed.isEnabled()); click((8, 0, 31)); self.assertIn("Selected: Face", p.picked.text()); self.assertTrue(p.bed.isEnabled())
        p.bed.click(); spin(); self.assertEqual(p.up.text(), "0, 1, 0"); self.assertIn("is on the bed", p.picked.text()); self.assertIn("front on the bed", p.choice.currentText())
        self.assertIn("In the suggested position", p.facts.text()); shot("2-front-on-the-bed"); p.choice.setCurrentIndex(0); p.choose(0); self.assertIn(p.up.text(), ("1, 0, 0", "-1, 0, 0"))

    def seen(self, up, p):
        """(up as it is on the screen, how much of the free part of the view the part takes on its tighter side, how far its middle is from the free part's)"""
        v = Gui.activeDocument().activeView(); q = v.getCameraNode().orientation.getValue().inverse().getValue(); w, h = v.getSize()
        P = [v.getPointOnScreen(V(*p)) for t in notepanel.where.orient().triangles(self.body.Shape) for p in t]; span = lambda i: max(p[i] for p in P) - min(p[i] for p in P); f0, f1 = p.layers.free(); g = marks.canvas(v); edge = p.form.mapToGlobal(QtCore.QPoint(0, 0)).x() - g.mapToGlobal(QtCore.QPoint(0, 0)).x()
        self.assertGreater(min(q[0] for q in P), 0); self.assertLess(max(q[0] for q in P), edge)          # the form covers the view's right side: nothing of the part is under it
        mid = lambda i: (max(p[i] for p in P) + min(p[i] for p in P)) / 2
        return App.Rotation(*q).multVec(V(*up).normalize()), max(span(0) / w / (f1 - f0), span(1) / h), max(abs(mid(0) / w - (f0 + f1) / 2), abs(mid(1) / h - 0.5))

    def test_the_view_stands_the_part_on_the_plate(self):
        """whichever way is up: up on the screen, 30 degrees above the plate, half of the view"""
        v = Gui.activeDocument().activeView()
        for kind in ("Orthographic", "Perspective"):
            v.setCameraType(kind); p = self.form()
            for up in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1), (1, 2, 3)):
                p.set_up(up); spin(5); s, part, off = self.seen(up, p); self.assertLess(off, 0.01 if kind == "Orthographic" else 0.08, (kind, up)); self.assertAlmostEqual(s.x, 0, 4, (kind, up)); self.assertAlmostEqual(s.y, 0.866, 3, (kind, up)); self.assertAlmostEqual(s.z, 0.5, 3, (kind, up)); self.assertTrue(0.49 < part < 0.51 if kind == "Orthographic" else 0.35 < part < 0.55, (kind, up, part))      # in perspective near and far sides differ: about half
            p.reject(); spin(5)

    def test_too_big_is_the_first_thing_the_note_says(self):
        """with what would fit; it goes away when that is chosen"""
        p = self.form(); p.profile = dict(p.profile, bed_mm=[45, 45], height_mm=60); p.load(); p.set_up((1, 0, 0)); spin(5)
        first = p.state.text().split("\n")[0]; self.assertIn("Too big for your bed in this print position. It fits ", first); self.assertNotIn("too big", p.facts.text())
        ok = next(m for m in p.found if m["fits"]); p.set_up(ok["up"]); spin(5); self.assertNotIn("Too big", p.state.text())
        p.profile = dict(p.profile, bed_mm=[5, 5]); p.load(); self.assertIn("on every flat side that was tried", p.state.text().split("\n")[0])

    def test_what_a_panel_leaves_free(self):
        """over the right side, over the left side, beside the view, hidden, and over nearly all of it"""
        v = Gui.activeDocument().activeView(); mw = Gui.getMainWindow(); g = marks.canvas(v); x0 = g.mapTo(mw, QtCore.QPoint(0, 0)).x(); n = g.width(); l = marks.Layers(self.doc); l.form = w = W.QWidget(mw); self.addCleanup(w.deleteLater)
        for x, wide, want in ((0.6 * n, 0.4 * n, (0, 0.6)), (0, 0.3 * n, (0.3, 1)), (-200, 200, (0, 1)), (0.05 * n, 0.95 * n, (0, 1))):
            w.setGeometry(round(x0 + x), 200, round(wide), 300); w.show(); spin(2); self.assertEqual([round(c, 2) for c in l.free()], [round(c, 2) for c in want], (x, wide))
        w.setGeometry(round(x0 + 0.6 * n), 200, 300, 300); w.hide(); self.assertEqual(l.free(), (0, 1))

    def test_a_view_the_person_changed_stays(self):
        v = Gui.activeDocument().activeView(); at = lambda c: (c.orientation.getValue().getValue(), c.position.getValue().getValue(), c.height.getValue()); v.setCameraType("Orthographic")
        def zoom(c): c.height = c.height.getValue() * 2
        def move(c): c.position = c.position.getValue() + type(c.position.getValue())(3, 0, 0)
        def turn(c): v.viewFront()
        for change in (zoom, move, turn):
            p = self.form(); change(v.getCameraNode()); spin(80); mine = at(v.getCameraNode()); p.set_up((0, 0, 1)); spin(); self.assertEqual(at(v.getCameraNode()), mine, change.__name__); p.reject(); spin(5); self.assertEqual(at(v.getCameraNode()), mine)
        p = self.form(); self.assertNotEqual(at(v.getCameraNode()), mine)                 # a new note begins with our view again

    def test_the_plate_is_the_bed_and_lies_as_exported(self):
        """its corners, moved as the export moves the part, are the bed's, round the middle"""
        from pivy import coin
        ch = where.chain(); p = self.form(); x, y = (c / 2 for c in p.profile["bed_mm"]); want = sorted((a, b) for a in (-x, x) for b in (-y, y))
        for up in ((1, 0, 0), (0, 0, -1), (1, 2, 3)):
            p.set_up(up); spin(3); find = coin.SoSearchAction(); find.setType(coin.SoCoordinate3.getClassTypeId()); find.apply(p.layers.root); to = ch.as_printed(self.body.Shape, V(*up).normalize())
            got = sorted((round(c.x, 1) + 0.0, round(c.y, 1) + 0.0) for c in (to.multVec(V(*q.getValue())) for q in find.getPath().getTail().point.getValues()[:4])); self.assertEqual(got, want, up)

    def test_fit_all_leaves_the_plate_out(self):
        v = Gui.activeDocument().activeView(); v.setCameraType("Orthographic"); p = self.form(); v.fitAll(); spin(80); a = v.getCameraNode().height.getValue(); p.layers.clear(); v.fitAll(); spin(80); self.assertAlmostEqual(v.getCameraNode().height.getValue(), a, delta=0.01 * a)      # with the plate it would be several times as high

    def test_every_panel_begins_with_what_it_is_good_for(self):
        """each panel names itself first, or asks its question (the owner, 2026-12-23). No sentence is there twice (but for the two lines of what is still to fill in: each can stand alone)"""
        for make, words in ((notepanel.NotePanel, "How will your part be printed and used?"), (checkpanel.CheckPanel, "Print Check finds"), (applypanel.ApplyPanel, "Add Printing Treatments adds"), (exportpanel.ExportPanel, "Export for Printing creates"),
                            (layerspanel.LayersPanel, "Layers shows"), (sizespanel.SizesPanel, "Printed sizes are"), (lambda d: printerpanel.PrinterPanel(d, None), "The other panels use these settings")):
            p = make(self.doc); Gui.Control.showDialog(p); spin(10); L = [l.text() for l in p.form.findChildren(W.QLabel) if l.text()]; self.assertIn(words, L[0]); S = [s.strip() for t in L for row in t.replace(noteform.LOADS, "").replace(noteform.FITS, "").split("\n") for s in row.split(". ") if len(s) > 25]; self.assertEqual(sorted(S), sorted(set(S)))
            if hasattr(p, "done"): p.done()
            Gui.Control.closeDialog(); spin(5)

    def test_a_curved_face_says_so(self):
        p = self.form(); Gui.Selection.clearSelection(); i = next(i for i, f in enumerate(self.body.Shape.Faces, 1) if f.Surface.TypeId == "Part::GeomCylinder"); Gui.Selection.addSelection(self.body.Tip, f"Face{i}"); spin(5)
        self.assertIn("isn't flat", p.picked.text()); self.assertFalse(p.bed.isEnabled())

    def test_loads_change_the_suggestion_but_not_a_choice(self):
        p = self.form(); chosen = p.up.text(); p.loads.add(("a push from the side", "1, 0, 0", "")); spin(5)
        self.assertEqual(p.up.text(), chosen); self.assertIn("'a push from the side' pulls the layers apart", p.state.text()); self.assertNotIn(p.found[0]["up"][0], (1.0, -1.0)); self.assertIn("pulls the layers apart", p.state.text())

    def test_the_note_is_saved_and_read_back(self):
        p = self.form(); p.why.setText("on its side: the hook's shape is in every layer"); e = p.loads.add(("a bag hangs on the arm", "", "")); spin(5)
        self.face((0, 1, 0)); p.pick_load(e[1]); self.assertEqual(p.loads.rows()[0][1], "0, 1, 0"); p.fits.add(("M4 screw", "0.5", "slides in")); self.assertEqual(p.state.text(), "Everything is filled in."); shot("3-complete")
        p.accept(); spin(60); Gui.Control.closeDialog(); spin(5); self.assertEqual(where.chain().pn.problems(where.chain().pn.load(self.note)), []); q = self.form(); self.assertEqual((q.why.text(), q.loads.rows()[0][1]), ("on its side: the hook's shape is in every layer", "0, 1, 0"))

    def test_a_direction_is_an_axis_by_its_letter_and_what_cannot_be_read_stays(self):
        """the owner typed Z, and the panel threw it away without a word (vt350#453)"""
        shutil.copy(os.path.join(EX, "wall-hook.print.json"), self.note); p = self.form(); p.loads.fill([("a push from the top", "sideways", "it presses the layers together")]); spin(5); self.assertIn("'sideways' isn't a direction", p.state.text()); p.accept(); spin(60); Gui.Control.closeDialog(); spin(5)
        q = self.form(); self.assertEqual(q.loads.rows()[0][1], "sideways"); q.loads.cards[0][1][1].setText("X"); spin(5); self.assertEqual(q.state.text(), "Everything is filled in."); shot("23-direction"); self.assertLessEqual(q.form.minimumSizeHint().width(), 320); q.accept(); spin(60); Gui.Control.closeDialog(); spin(5)
        self.assertEqual(where.chain().pn.load(self.note)["loads"], [dict(what="a push from the top", stretch=[1, 0, 0], accepted="it presses the layers together")])

    def test_the_top_edges_can_be_made_like_the_bed_side(self):
        shutil.copy(os.path.join(EX, "wall-hook.print.json"), self.note); p = self.form(); self.assertEqual([p.top.itemText(i) for i in range(p.top.count())], ["No chamfer", "The printer's size: 1 mm", "The same as the bed side: 0.5 mm"]); self.assertEqual(p.top.currentIndex(), 1)
        p.top.setCurrentIndex(2); spin(5); shot("14-top-edges"); self.assertLessEqual(p.form.minimumSizeHint().width(), 320); p.accept(); spin(60); Gui.Control.closeDialog(); spin(5); self.assertEqual(where.chain().pn.load(self.note)["top_chamfer"], "bed")
        q = self.form(); self.assertEqual(q.top.currentIndex(), 2); q.reject(); x = self.export(); x.go.click(); spin(); self.assertIn("The top edges have a chamfer of 0.5 mm, the same as the bed side.", x.state.text()); shot("15-export-top-edges")
        r = where.chain().rc.load(os.path.join(self.t.name, "hook-print", "hook.receipt.json")); self.assertEqual((r["result"], r["prepared"]["top_chamfer"]), ("OK", dict(choice="bed", size=0.5, smaller=0))); x.reject()

    def features(self): return [o.Label for o in self.body.Group if o.isDerivedFrom("PartDesign::Feature")]
    def noted(self): shutil.copy(os.path.join(EX, "wall-hook.print.json"), self.note)
    def applying(self): self.open("PrintPreflight_Apply"); return applypanel.ApplyPanel.shown

    def kit(self):
        """an assembly that links to the hook twice, in two views, and to a small block, which has no About Your Part file yet"""
        self.noted(); d = App.newDocument("block"); b = d.addObject("PartDesign::Body", "Body"); b.Label = "Block"; x = b.newObject("PartDesign::AdditiveBox", "Box"); x.Length = x.Width = x.Height = 20; d.recompute(); d.saveAs(os.path.join(self.t.name, "block.FCStd")); Gui.getDocument("block").Modified = False
        k = App.newDocument("kit"); k.saveAs(os.path.join(self.t.name, "kit.FCStd")); self.addCleanup(lambda: [App.closeDocument(n) for n in ("kit", "block") if n in App.listDocuments()])
        for t in ("In use", "Taken apart"):
            g = k.addObject("App::DocumentObjectGroup", "Group"); g.Label = t
            for i, o in enumerate((self.body, b)): l = k.addObject("App::Link", "Link"); l.LinkedObject = o; l.Placement.Base = V(80 * i, 0, 0); g.addObject(l)
        k.recompute(); k.save(); Gui.getDocument("kit").Modified = False; App.setActiveDocument("kit"); Gui.activeDocument().activeView().viewIsometric(); Gui.SendMsgToActiveView("ViewFit"); spin(); return k

    def rows(self): return {r.key[1]: r for r in platepanel.PlatePanel.shown.rows}

    def test_the_panel_names_the_slicer_and_opens_the_last_export_at_once(self):
        """the owner, 2026-12-25: "it does not remember the choice". It did, but nothing said so, and the button was gone until the next export"""
        self.addCleanup(where.set_slicer, ""); where.set_slicer(""); self.noted(); self.open("PrintPreflight_Export"); find = lambda t: [x for x in widgets() if isinstance(x, (W.QLabel, W.QPushButton)) and x.isVisible() and x.text().replace("&", "").startswith(t)]
        self.assertEqual(find("Your slicer:") + find("Open in My Slicer"), []); self.press("Create the Files"); self.assertEqual(find("Your slicer:"), []); fake = os.path.join(self.t.name, "my-slicer"); open(fake, "w").write("#!/bin/sh\n"); os.chmod(fake, 0o755)
        where.set_slicer(fake); self.press("Close"); self.open("PrintPreflight_Export"); self.assertEqual([l.text() for l in find("Your slicer:")], ["Your slicer: my-slicer"]); self.assertEqual(len(find("Open in My Slicer")), 1); shot("45-export-knows-the-slicer"); self.press("Open in My Slicer"); self.assertEqual(len(find("my-slicer is starting with hook.3mf")), 1); self.press("Close")
        self.doc.getObject("Params").set("SCREW_2", "36"); self.doc.recompute(); self.open("PrintPreflight_Export"); self.assertEqual(find("Open in My Slicer"), [], "the 3MF is older than the drawing"); self.assertEqual(len(find("Your slicer:")), 1); self.press("Close"); self.doc.save(); Gui.getDocument(self.doc.Name).Modified = False
        self.open("PrintPreflight_Export"); self.assertEqual(find("Open in My Slicer"), []); self.press("Close")

    def test_a_plate_from_an_assembly(self):
        k = self.kit(); hook = self.body.Label; self.open("PrintPreflight_Plate"); self.assertEqual(self.now(), "Make a Plate"); p = platepanel.PlatePanel.shown; r = self.rows(); self.assertEqual({n: x.n.value() for n, x in r.items()}, {hook: 1, "Block": 1})
        for x in r.values(): self.assertFalse(x.tick.isEnabled()); self.assertIn("Not exported yet", x.why.text())
        self.assertFalse(p.go.isEnabled()); self.assertEqual(p.again.text(), "Check and Export 2 Projects"); self.assertLessEqual(p.form.minimumSizeHint().width(), 320); shot("50-plate-nothing-exported")
        p.again.click(); spin(20); self.assertEqual(App.ActiveDocument.Name, "kit"); self.assertTrue(r[hook].tick.isEnabled() and r[hook].tick.isChecked()); self.assertFalse(r["Block"].tick.isEnabled()); self.assertIn("hook.FCStd: exported.", p.state.what); self.assertTrue(any("block.FCStd" in w for w in p.state.warn)); shot("51-plate-one-ready")
        noteform.save(os.path.join(self.t.name, "block.print.json"), {"up": [0, 0, 1], "why_up": "a test", "loads": "none: a test", "fits": "none: a test", "top_chamfer": "none"}); p.again.click(); spin(20); self.assertTrue(r["Block"].tick.isChecked(), (p.state.what, r["Block"].state)); self.assertFalse(p.again.isVisible())
        r["Block"].n.setValue(3); self.assertEqual(p.go.text(), "Make the Plate (4 parts)"); p.go.click(); spin(); self.assertEqual(p.state.warn, ()); self.assertTrue(os.path.isfile(p.plate())); self.assertTrue(p.open.isVisible()); self.assertIn("3 x Block", p.state.text()); shot("52-plate-made")
        self.press("Close"); self.open("PrintPreflight_Plate"); self.assertEqual({n: x.n.value() for n, x in self.rows().items()}, {hook: 1, "Block": 3}); self.assertEqual(App.ActiveDocument.Name, k.Name); p = platepanel.PlatePanel.shown; self.assertTrue(p.open.isVisible(), "the last plate still counts")
        self.rows()["Block"].n.setValue(2); self.assertFalse(p.open.isVisible(), "the list isn't what is in the 3MF any more"); self.rows()["Block"].n.setValue(3); self.assertTrue(p.open.isVisible())
        self.assertIn("On the plate:", (p.go.click(), spin(), p.state.text())[2]); self.rows()["Block"].n.setValue(99); p.go.click(); spin(); self.assertEqual(p.state.warn, ()); self.assertIn("These parts need 2 plates.", p.state.text()); self.assertIn("must have the same bed", p.state.text()); self.assertIn("Plate 2:", p.state.text()); self.assertTrue(p.open.isVisible()); self.assertLessEqual(p.form.minimumSizeHint().width(), 320); shot("53-two-plates")

    def test_an_assembly_opened_from_the_disk_has_no_unsaved_parts(self):
        """FreeCAD opens the part files with it"""
        k = self.kit(); path = k.FileName
        for n in ("kit", "block", self.doc.Name): App.closeDocument(n)
        App.openDocument(path); spin(); self.assertEqual(len(App.listDocuments()), 3); self.open("PrintPreflight_Plate"); self.assertEqual([r.why.text() for r in platepanel.PlatePanel.shown.rows], ["Not exported yet."] * 2); self.assertEqual(platepanel.PlatePanel.shown.go.text(), "Make the Plate")
        self.press("Close"); self.doc = App.listDocuments()["hook"]; self.doc.getObject("Params").set("SCREW_2", "36"); self.doc.recompute(); App.setActiveDocument("kit"); self.open("PrintPreflight_Plate"); self.assertIn("aren't saved", " ".join(r.why.text() for r in platepanel.PlatePanel.shown.rows)); self.assertEqual(platepanel.PlatePanel.shown.again.text(), "Check and Export 1 Project"); self.press("Close")

    def test_a_plate_takes_only_what_is_ready_and_ticked(self):
        k = self.kit(); hook = self.body.Label; self.open("PrintPreflight_Plate"); p = platepanel.PlatePanel.shown; p.again.click(); spin(20); r = self.rows(); r[hook].tick.click(); self.assertFalse(p.go.isEnabled()); r[hook].tick.click(); self.assertTrue(p.go.isEnabled())
        self.doc.getObject("Params").set("SCREW_2", "36"); self.doc.recompute(); p.look(); self.assertFalse(r[hook].tick.isEnabled()); self.assertIn("aren't saved", r[hook].why.text()); self.doc.save(); Gui.getDocument(self.doc.Name).Modified = False; p.look(); self.assertIn("changed since", r[hook].why.text()); self.assertTrue(p.again.isVisible())
        self.press("Close")

    def test_a_plate_from_projects_that_are_added_by_hand(self):
        self.kit(); k = App.newDocument("loose"); self.addCleanup(lambda: App.closeDocument("loose")); told = []; real = __import__("print_preflight.commands", fromlist=["x"]); keep = real.tell; real.tell = told.append; self.addCleanup(setattr, real, "tell", keep)
        Gui.runCommand("PrintPreflight_Plate"); spin(); self.assertIn("Save your project first", told[0]); self.assertFalse(Gui.Control.activeDialog()); k.saveAs(os.path.join(self.t.name, "loose.FCStd")); self.open("PrintPreflight_Plate"); p = platepanel.PlatePanel.shown; self.assertEqual(p.rows, []); self.assertIn("add the projects yourself", p.what.text())
        p.take([self.p, os.path.join(self.t.name, "block.FCStd"), self.p]); self.assertEqual(len(p.rows), 2); p.take([os.path.join(self.t.name, "kit.FCStd")]); self.assertIn("There is no part in kit.FCStd", p.state.what); p.take([os.path.join(self.t.name, "no.FCStd")]); self.assertIn("can't be opened", p.state.what); self.press("Close")

    def test_apply_puts_the_features_in_the_tree_and_one_undo_takes_them_out(self):
        self.noted(); raw = open(self.p, "rb").read(); before = self.features(); v = self.body.Shape.Volume; p = self.applying(); self.assertIn("aren't in your project yet", p.state.text()); self.assertFalse(p.out.isEnabled()); self.assertLessEqual(p.form.minimumSizeHint().width(), 320); n = self.doc.UndoCount
        p.go.click(); spin(); self.assertEqual(self.features(), before + ["Pointed relief", "Bed chamfer", "Top chamfer"]); self.assertIn("up to date", p.state.text()); self.assertIn("one undo", p.state.text()); self.assertIn("isn't saved", p.state.text()); self.assertEqual(self.doc.UndoCount, n + 1); self.assertEqual(open(self.p, "rb").read(), raw)
        self.assertEqual([o.Label for o in self.body.Group if o.ViewObject.Visibility], ["Top chamfer"]); Gui.Selection.clearSelection(); Gui.activeDocument().activeView().viewIsometric(); [i.setExpanded(True) for t in Gui.getMainWindow().findChildren(W.QTreeWidget) for i in t.findItems("Hook", QtCore.Qt.MatchExactly | QtCore.Qt.MatchRecursive)]; spin(); shot("16-applied")
        p.reject(); spin(); Gui.runCommand("Std_Undo"); spin(); self.assertEqual(self.features(), before); self.assertAlmostEqual(self.body.Shape.Volume, v, 6); self.assertTrue(self.body.Tip.ViewObject.Visibility); self.assertTrue(Gui.isCommandActive("PrintPreflight_Check"))

    def test_apply_keeps_a_hand_edit_until_the_button_that_says_so(self):
        self.noted(); p = self.applying(); p.go.click(); spin(); p.reject(); c = self.body.Tip; c.Size = 0.8; self.doc.recompute(); p = self.applying(); self.assertIn("Top chamfer was changed by hand", p.state.text()); self.assertEqual(p.go.text(), "Replace My Changes"); shot("17-by-hand")
        p.go.click(); spin(); self.assertEqual(self.body.Tip.Size.Value, 1.0); self.body.Tip.Size = 0.6; self.doc.recompute(); p.go.click(); spin(); self.assertEqual(self.body.Tip.Size.Value, 0.6); self.assertEqual(p.go.text(), "Replace My Changes")      # changed while the form was open: it asks first
        p.out.click(); spin(); self.assertEqual(self.features()[-1], "Screw_holes"); self.assertIn("aren't in your project yet", p.state.text()); p.reject()

    def test_apply_needs_a_direction_and_a_body(self):
        p = self.applying(); self.assertIn("choose a print position", p.state.text()); self.assertFalse(p.go.isEnabled()); self.assertTrue(p.note.isVisible()); p.reject(); d = App.newDocument("s"); s = d.addObject("Part::Feature", "Solid"); s.Shape = self.body.Shape; d.recompute(); q = os.path.join(self.t.name, "s.FCStd"); d.saveAs(q)
        shutil.copy(self.note if os.path.exists(self.note) else os.path.join(EX, "wall-hook.print.json"), q[:-6] + ".print.json"); spin(); self.open("PrintPreflight_Apply"); p = applypanel.ApplyPanel.shown; self.assertIn("without a Body", p.state.text()); self.assertFalse(p.go.isEnabled()); p.reject(); App.closeDocument(d.Name); App.setActiveDocument(self.doc.Name)

    def test_the_other_buttons_work_from_the_shape_without_them(self):
        self.noted(); l = layerspanel.LayersPanel(self.doc); Gui.Control.showDialog(l); spin(); a = [l.s.air(k) for k in (0, 40)]; w = l.s.count; l.reject(); f = self.form(); ups = [round(m["weakest"], 6) for m in f.found]; f.reject(); p = self.applying(); p.go.click(); spin(); p.reject()
        l = layerspanel.LayersPanel(self.doc); Gui.Control.showDialog(l); spin(); self.assertEqual(l.s.count, w); self.assertEqual([round(sum(x.length for x in l.s.air(k)), 6) for k in (0, 40)], [round(sum(x.length for x in y), 6) for y in a]); l.reject(); f = self.form(); self.assertEqual([round(m["weakest"], 6) for m in f.found], ups); f.reject(); self.assertEqual(App.ActiveDocument.Name, self.doc.Name)
        next(o for o in self.body.Group if o.Label == "Top chamfer").Suppressed = True; self.doc.recompute(); c = checkpanel.CheckPanel(self.doc); Gui.Control.showDialog(c); spin(); self.assertIn("Top chamfer is switched off", "\n".join(c.list.item(i).text() for i in range(c.list.count()))); shot("18-check-off"); c.reject()
        x = self.export(); x.go.click(); spin(); self.assertIn("Top chamfer is switched off", x.state.text()); self.assertIn("The top edges have no chamfer, because it is switched off in your project.", x.state.text()); x.reject()

    def test_it_fits_a_narrow_panel(self):
        p = self.form(); p.loads.add(("a", "0, 1, 0", "")); p.fits.add(("b", "0.5", "c")); spin(); self.assertLessEqual(p.form.minimumSizeHint().width(), 320)
        p.reject(); c = checkpanel.CheckPanel(self.doc); Gui.Control.showDialog(c); spin(); self.assertLessEqual(c.form.minimumSizeHint().width(), 320); c.reject()

    def test_closing_takes_the_drawing_away(self):
        g = Gui.activeDocument().activeView().getSceneGraph(); n = g.getNumChildren(); p = self.form(); self.assertEqual(g.getNumChildren(), n + 1); p.reject(); self.assertEqual(g.getNumChildren(), n)

    def test_a_good_part_passes_and_the_project_is_left_alone(self):
        shutil.copy(os.path.join(EX, "wall-hook.print.json"), self.note); sha = lambda: hashlib.sha256(open(self.p, "rb").read()).hexdigest(); before, n = sha(), len(self.doc.Objects)
        p = checkpanel.CheckPanel(self.doc); Gui.Control.showDialog(p); spin(); self.assertEqual([r["result"] for r in p.receipts], ["OK"], p.head.text())
        self.assertEqual((sha(), len(self.doc.Objects), App.ActiveDocument.Name, len(App.listDocuments())), (before, n, self.doc.Name, 1)); shot("4-check-ok"); p.reject()
        want = where.chain().rc.load(os.path.join(EX, "wall-hook.receipt.json")); self.assertEqual(where.chain().rc.differences(want, p.receipts[0]), [])

    def test_an_unsaved_change_is_checked_and_its_place_is_marked(self):
        shutil.copy(os.path.join(EX, "wall-hook.print.json"), self.note); self.doc.getObject("Params").set("SCREW_2", "47.2"); self.doc.recompute(); Gui.SendMsgToActiveView("ViewFit")
        g = Gui.activeDocument().activeView().getSceneGraph(); before = g.getNumChildren()
        p = checkpanel.CheckPanel(self.doc); Gui.Control.showDialog(p); spin(); walls = [f for f in p.receipts[0]["fails"] if f["rule"] == "wall"]; self.assertTrue(walls, p.head.text())
        self.assertAlmostEqual(walls[0]["at"][2], 49.7, delta=1.0); self.assertEqual(g.getNumChildren(), before + 1)
        self.assertIn("to fix", p.head.text()); self.assertFalse(p.note.isVisible()); p.list.setCurrentRow(0); Gui.SendMsgToActiveView("ViewFit"); shot("5-check-found"); self.all_can_be_read(p); p.reject(); self.assertEqual(g.getNumChildren(), before)

    def all_can_be_read(self, p):
        """no text cut off, and no table heading: those can't be read in every theme"""
        self.assertEqual([h for h in p.form.findChildren(W.QHeaderView)], [])
        for i in range(p.list.count()):
            item = p.list.item(i); r = p.list.visualItemRect(item); need = p.list.fontMetrics().boundingRect(QtCore.QRect(0, 0, r.width() - p.list.iconSize().width() - 24, 9999), QtCore.Qt.TextWordWrap, item.text()); self.assertGreaterEqual(r.height() + 2, need.height(), item.text())
        for l in p.form.findChildren(W.QLabel):
            if l.isVisible() and l.text(): self.assertTrue(l.wordWrap()); self.assertGreaterEqual(l.height() + 2, l.heightForWidth(l.width()), l.text())

    def test_a_theme_with_space_round_its_lines_cuts_nothing_off(self):
        """OpenTheme gives every line of a list a margin, a padding and a border, and draws it in a heavier font than Qt measures it in. The texts of the findings ended in "..." there (2026-12-24)"""
        app = W.QApplication.instance(); had = app.styleSheet(); self.addCleanup(app.setStyleSheet, had); app.setStyleSheet(had + "\nQListView::item { margin: 2px 0px; padding: 1px 2px; border: 1px solid transparent; }\nQListView { font-weight: 700; }")
        d = App.newDocument("arm"); self.addCleanup(lambda: App.closeDocument(d.Name)); s = Part.makeBox(10, 10, 30).fuse(Part.makeBox(10, 10, 5, V(10, 0, 15))).fuse(Part.makeBox(4, 10, 8, V(16, 0, 8))).removeSplitter()
        d.addObject("Part::Feature", "Arm").Shape = s; d.recompute(); d.saveAs(os.path.join(self.t.name, "arm.FCStd")); noteform.save(os.path.join(self.t.name, "arm.print.json"), {"up": [0, 0, 1], "why_up": "a test", "loads": "none: a test", "fits": "none: a test"})
        p = checkpanel.CheckPanel(d); Gui.Control.showDialog(p); spin(); self.assertGreater(p.list.count(), 3); shot("19-check-spaced-theme")
        cut = []
        p.list.setFixedHeight(260)
        for wide in range(270, 431, 4):                        # a line that just fits, or just doesn't: it takes many widths to meet one
            p.list.setFixedWidth(wide); spin(3)
            for i in range(p.list.count()):
                p.list.scrollToItem(p.list.item(i)); spin(1); r = p.list.visualItemRect(p.list.item(i))
                have = self.lines(p, r); pic = p.list.viewport().grab(r)
                if have < self.lines_with_room(p, i, r): cut.append((wide, i)); pic.save(os.path.join(SHOTS, f"cut-{wide}-{i}.png"))
        shot("19-check-spaced-theme-narrow"); self.assertEqual(cut, [], "(width, line of the list)")
        p.reject()

    def lines(self, p, r):
        """how many lines of text stand in this part of the list"""
        i = p.list.viewport().grab(r.adjusted(24, 0, -2, 0)).toImage(); back = i.pixelColor(i.width() - 1, i.height() // 2).lightness(); full = [any(abs(i.pixelColor(x, y).lightness() - back) > 60 for x in range(i.width())) for y in range(i.height())]
        rows, y = 0, 0
        while y < len(full):
            if full[y]: rows += 1; y += p.list.fontMetrics().lineSpacing() - 3
            y += 1
        return rows

    def lines_with_room(self, p, i, r):
        """how many lines the same text takes when its row is higher than it can need"""
        it = p.list.item(i); it.setSizeHint(QtCore.QSize(r.width(), r.height() + 60)); spin(2); p.list.scrollToItem(it); spin(1); n = self.lines(p, p.list.visualItemRect(it)); it.setData(QtCore.Qt.SizeHintRole, None); spin(2); return n

    def contrast(self, p, row):
        """the WCAG contrast between a list line's background (its commonest colour) and its text; 4.5 is the least that reads well"""
        from collections import Counter
        r = p.list.visualItemRect(p.list.item(row)).adjusted(26, 4, -4, -4); i = p.list.viewport().grab(r).toImage(); px = Counter(i.pixelColor(x, y).getRgb()[:3] for x in range(i.width()) for y in range(i.height()))
        lum = lambda c: sum(w * (v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4) for w, v in zip((0.2126, 0.7152, 0.0722), (x / 255 for x in c))); back = lum(px.most_common(1)[0][0])
        return max((max(lum(c), back) + 0.05) / (min(lum(c), back) + 0.05) for c in px)

    def test_the_chosen_line_can_be_read(self):
        shutil.copy(os.path.join(EX, "wall-hook.print.json"), self.note); self.doc.getObject("Params").set("SCREW_2", "47.2"); self.doc.recompute(); p = checkpanel.CheckPanel(self.doc); Gui.Control.showDialog(p); spin(); p.list.setCurrentRow(0); spin()
        got = [self.contrast(p, 0), self.contrast(p, 1)]; print("contrast, chosen and not:", got, file=OUT); self.assertGreater(min(got), 4.5); p.reject()

    def test_an_unfinished_note_does_not_read_as_a_fault_in_the_part(self):
        """the owner's own part, 2026-12-22: a direction, no loads, no fits. It said "2 to fix" """
        with open(self.note, "w") as f: f.write('{"up": [1, 0, 0], "why_up": "no overhangs", "loads": "", "fits": "", "exceptions": []}')
        p = checkpanel.CheckPanel(self.doc); Gui.Control.showDialog(p); spin(); self.assertEqual(p.head.text(), "No findings so far."); self.assertFalse(p.list.isVisible()); self.assertIn("isn't a fault in your part", p.gaps.text()); self.assertIn("a bag hangs on the arm", p.gaps.text())
        self.all_can_be_read(p); shot("11-check-note-unfinished"); p.fill.click(); spin(); form = [w for w in widgets() if w.windowTitle() == "About Your Part" and w.isVisible()]; self.assertTrue(form)
        none = {e.placeholderText(): e for e in form[0].findChildren(W.QTextEdit)}; none["It's a cover, and nothing pushes on it"].setText("nothing pulls on it"); none["It's a solid block without holes"].setText("nothing goes in it"); spin(5)
        next(b for b in Gui.getMainWindow().findChildren(W.QPushButton) if b.isVisible() and b.text().replace("&", "") == "OK").click(); spin(60)
        heads = [l.text() for l in Gui.getMainWindow().findChildren(W.QLabel) if l.isVisible()]; self.assertIn("No findings. Your part is ready to export.", heads); self.assertFalse([b for b in Gui.getMainWindow().findChildren(W.QPushButton) if b.isVisible() and b.text() == "Open the About Your Part Panel"]); shot("12-back-in-check")

    LONG = "it shows an overhang, and screw holes that lie on their side, so that a person who tries the panels gets a finding in Print Check and a red line in Layers"

    def whole(self, e):
        """is the first and the last letter of a field in sight? One line or more"""
        at = []; one = isinstance(e, W.QLineEdit); keep = e.cursorPosition() if one else e.textCursor()
        if one: return e.cursorPosition() == 0 or e.fontMetrics().horizontalAdvance(e.text()) < e.width() - 12, e.fontMetrics().horizontalAdvance(e.text()) < e.width() - 12
        for end in (0, len(e.toPlainText())):
            c = e.textCursor(); c.setPosition(end); r = e.cursorRect(c); v = e.viewport().rect(); at.append(v.top() <= r.top() and r.bottom() <= v.bottom() and v.left() <= r.left() and r.right() <= v.right() + 2)
        return tuple(at)

    def sentences(self, p): return [p.why, p.loads_none, p.fits_none] + [e for rows in (p.loads, p.fits) for _, edits in rows.cards for i, e in enumerate(edits) if i != 1]

    def in_a_box(self, p, width):
        """the form at a width of its own: FreeCAD's task view keeps the width that its other boxes need"""
        a = W.QScrollArea(); a.setWidgetResizable(True); a.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff); a.setWidget(p.form); a.resize(width, 600); a.show(); spin(10); return a

    def test_a_long_answer_is_whole(self):
        """the owner, 2026-12-24: "the text starts scrolled to the right, we need to rethink that it doesn't work" """
        with open(self.note, "w") as f: json.dump(dict(up=[0, 0, -1], why_up=self.LONG, loads=[dict(what=self.LONG, stretch=[0, 0, 1], accepted=self.LONG)], fits=[dict(what=self.LONG, clearance=0.5, why=self.LONG)], exceptions=[]), f)
        p = self.form(); self.assertEqual({self.whole(e) for e in self.sentences(p) if e.isVisible()}, {(True, True)}); self.assertEqual(self.whole(p.up)[0], True); self.assertEqual(len([e for e in self.sentences(p) if e.isVisible()]), 5); shot("37-long-answers"); p.accept(); spin(10)
        got = where.chain().pn.load(self.note); self.assertEqual((got["why_up"], got["loads"][0]["what"], got["loads"][0]["accepted"], got["fits"][0]["why"]), (self.LONG,) * 4)
        p = notepanel.NotePanel(self.doc); self.addCleanup(p.done); a = self.in_a_box(p, 260); high = {}
        for width in (260, 700, 260):
            a.resize(width, 600); spin(10); self.assertEqual({self.whole(e) for e in self.sentences(p) if e.isVisible()}, {(True, True)}, width); high.setdefault(width, []).append(p.why.height()); self.assertLessEqual(p.form.width(), width); self.assertGreaterEqual(min(e.width() for e in self.sentences(p) if e.isVisible()), 150); a.verticalScrollBar().setValue(a.verticalScrollBar().maximum()); a.grab().save(os.path.join(SHOTS, f"38-long-answers-{width}.png"))
        self.assertLess(high[700][0], high[260][0]); self.assertEqual(*high[260])

    def test_another_part_shows_its_whole_answer(self):
        d = App.newDocument("two"); self.addCleanup(App.closeDocument, d.Name)
        for n, x, why in (("Arm", 0, "a test"), ("Block", 40, self.LONG)): d.addObject("Part::Feature", n).Shape = Part.makeBox(20, 20, 10, V(x, 0, 0)); noteform.save(os.path.join(self.t.name, f"two-{n}.print.json"), dict(up=[0, 0, 1], why_up=why, loads="none: " + why, fits="none: " + why))
        d.recompute(); d.saveAs(os.path.join(self.t.name, "two.FCStd")); p = notepanel.NotePanel(d); self.addCleanup(p.done); self.assertEqual(p.path(1), os.path.join(self.t.name, "two-Block.print.json")); Gui.Control.showDialog(p); spin(); low = p.why.height(); self.assertEqual(p.why.text(), "a test")
        p.part.setCurrentIndex(1); spin(5); self.assertEqual(p.why.text(), self.LONG); self.assertGreater(p.why.height(), low + 20); self.assertEqual({self.whole(e) for e in self.sentences(p)}, {(True, True)})
        p.part.setCurrentIndex(0); spin(5); self.assertEqual((p.why.text(), p.why.height()), ("a test", low)); Gui.Control.closeDialog(); spin(5)

    def test_a_field_is_as_high_as_its_text(self):
        p = self.form(); e = p.why; one = p.up.height(); e.setText("short"); spin(5); low = e.height(); self.assertLess(abs(low - one), 8); e.setText(self.LONG); spin(5); high = e.height(); self.assertGreater(high, low + 20); e.setText("short"); spin(5); self.assertEqual(e.height(), low)
        e.setText(""); p.loads.add(); p.changed(); spin(5); what = p.loads.cards[0][1][0]; self.assertLess(abs(what.height() - one), 8); what.setFocus(); spin(5)
        for _ in range(4): keys(what, "a bag hangs on the arm and "); spin(3); self.assertEqual(self.whole(what), (True, True))
        self.assertGreater(what.height(), low + 20); self.assertTrue(what.visibleRegion().contains(what.cursorRect().center()), "the panel follows the typing")
        key(what, QtCore.Qt.Key_Tab); spin(3); self.assertTrue(p.loads.cards[0][1][1].hasFocus(), "Tab goes to the next field"); self.assertNotIn("\t", what.text())

    def test_an_answer_stays_one_line_in_the_file(self):
        p = self.form(); p.loads.add(); e = p.loads.cards[0][1][0]; e.setFocus(); spin(5); keys(e, "a bag"); W.QApplication.clipboard().setText("  that\n hangs\r\non it\n"); key(e, QtCore.Qt.Key_V, QtCore.Qt.ControlModifier); spin(3); self.assertEqual(e.text(), "a bag  that hangs on it")
        for more in (QtCore.Qt.NoModifier, QtCore.Qt.ShiftModifier):       # Enter does what it does in a field of one line
            self.assertTrue(Gui.Control.activeDialog()); self.assertFalse(key(e, QtCore.Qt.Key_Return, more, "\r")); self.assertEqual(e.text(), "a bag  that hangs on it")
        e.setText("two\nlines"); self.assertEqual(e.text(), "two lines"); e.setText("1\u00a0kg <b>bag</b>"); self.assertEqual(e.text(), "1\u00a0kg <b>bag</b>"); self.assertEqual(e.toolTip(), e.text())

    def test_a_reason_for_no_loads_and_no_fits_says_what_it_is(self):
        """the owner, 2026-12-24: the hint in the field goes away with the first letter. The line above it stays, as long as there are no loads (or fits)"""
        with open(self.note, "w") as f: f.write('{"up": [1, 0, 0], "why_up": "a test", "loads": "none: a test", "fits": "none: a test", "exceptions": []}')
        p = notepanel.NotePanel(self.doc); Gui.Control.showDialog(p); spin()
        for rows, why, field, words in ((p.loads, "loads_why", p.loads_none, "If your part has no loads, explain why:"), (p.fits, "fits_why", p.fits_none, "If nothing goes in or on your part, explain why:")):
            l = getattr(p, why); self.assertEqual(l.text(), words); self.assertTrue(l.isVisible() and field.isVisible()); self.assertEqual(field.text(), "none: a test"); self.assertLess(l.y(), field.y())
            rows.b.click(); spin(5); self.assertFalse(l.isVisible() or field.isVisible()); rows.remove(rows.cards[0][0]); spin(5); self.assertTrue(l.isVisible() and field.isVisible()); self.assertEqual(field.text(), "none: a test")
        self.assertLessEqual(p.form.minimumSizeHint().width(), 320); next(x for x in Gui.getMainWindow().findChildren(W.QScrollArea) if x.isAncestorOf(p.form)).ensureWidgetVisible(p.fits_none); shot("36-no-loads-no-fits"); p.accept(); spin(60); got = where.chain().pn.load(self.note); self.assertEqual((got["loads"], got["fits"]), ("none: a test", "none: a test"))

    def test_the_slopes_are_a_choice_in_the_note(self):
        shutil.copy(os.path.join(EX, "wall-hook.print.json"), self.note); first = where.chain().pn.load(self.note); p = notepanel.NotePanel(self.doc); Gui.Control.showDialog(p); spin(); self.assertTrue(p.slopes.isChecked()); self.assertEqual(p.slopes.text(), "Add slopes under overhangs"); self.assertLessEqual(p.form.minimumSizeHint().width(), 320)
        p.slopes.click(); spin(5); shot("33-slopes-off"); p.accept(); spin(60); Gui.Control.closeDialog(); spin(5); self.assertIs(where.chain().pn.load(self.note)["slopes"], False)
        e = exportpanel.ExportPanel(self.doc); Gui.Control.showDialog(e); spin(5); self.assertIn("adds pointed reliefs and chamfers", e.what.text()); e.reject(); spin(5)
        with open(self.note, "w") as f: f.write("{")
        e = exportpanel.ExportPanel(self.doc); self.assertIn("slopes", e.what.text()); e.reject(); noteform.save(self.note, dict(first, slopes=False))
        p = notepanel.NotePanel(self.doc); Gui.Control.showDialog(p); spin(5); self.assertFalse(p.slopes.isChecked()); p.slopes.click(); p.accept(); spin(60); Gui.Control.closeDialog(); self.assertEqual(where.chain().pn.load(self.note), first)

    def test_the_support_question_is_there_only_when_something_hangs(self):
        shutil.copy(os.path.join(EX, "wall-hook.print.json"), self.note); c = checkpanel.CheckPanel(self.doc); Gui.Control.showDialog(c); spin(); self.assertFalse(c.hold.isVisible()); self.assertEqual(c.choices, {}); c.reject(); spin(5)
        d = App.newDocument("arm"); path = os.path.join(self.t.name, "arm.FCStd"); note = os.path.join(self.t.name, "arm.print.json"); out = os.path.join(self.t.name, "arm-print"); self.addCleanup(lambda: App.closeDocument(d.Name))
        s = Part.makeBox(10, 10, 30).fuse(Part.makeBox(10, 10, 5, V(10, 0, 15))).fuse(Part.makeBox(4, 10, 8, V(16, 0, 8))).removeSplitter(); d.addObject("Part::Feature", "Arm").Shape = s; d.recompute(); d.saveAs(path); first = {"up": [0, 0, 1], "why_up": "a test", "loads": "none: a test", "fits": "none: a test"}; noteform.save(note, first)
        Gui.activeDocument().activeView().viewIsometric(); Gui.SendMsgToActiveView("ViewFit"); c = checkpanel.CheckPanel(d); Gui.Control.showDialog(c); spin(); self.assertTrue(c.hold.isVisible()); self.assertIn("to fix", c.head.text()); lines = c.list.count(); box = c.choices["Arm"]; self.assertEqual([box.itemText(i) for i in range(box.count())], ["Not decided yet", "Use my slicer's supports"])
        self.assertLessEqual(c.form.minimumSizeHint().width(), 320); shot("30-support-question"); pick = lambda i: (c.choices["Arm"].setCurrentIndex(i), c.choices["Arm"].activated.emit(i), spin(60)); pick(1); self.assertIn("Nothing to fix", c.head.text()); self.assertEqual(c.list.count(), lines); self.assertEqual(where.chain().pn.load(note)["support"], "slicer")
        self.assertEqual(c.choices["Arm"].currentIndex(), 1); shot("31-support-slicer"); pick(0); self.assertEqual(where.chain().pn.load(note), first); self.assertIn("to fix", c.head.text()); pick(1); c.reject(); spin(5)
        e = exportpanel.ExportPanel(d); Gui.Control.showDialog(e); e.go.click(); spin(); self.assertIn("Turn on supports in your slicer", e.state.text()); self.assertTrue(os.path.isfile(os.path.join(out, "arm.stl"))); shot("32-support-export")
        d.getObject("Arm").Shape = Part.makeBox(10, 10, 30); d.recompute(); e.go.click(); spin(); self.assertNotIn("Turn on supports", e.state.text()); e.reject()

    def test_export_with_an_unfinished_note_offers_the_note_form(self):
        with open(self.note, "w") as f: f.write('{"up": [1, 0, 0], "why_up": "no overhangs", "loads": "", "fits": ""}')
        p = self.export(); p.go.click(); spin(); self.assertIn("No findings so far.", p.state.text()); self.assertNotIn("is ready to export", p.state.text()); self.assertNotIn("to fix", p.state.text()); self.assertNotIn("Open Print Check", p.state.text()); self.assertTrue(p.note.isVisible()); shot("13-export-note-unfinished"); p.reject()

    def test_no_note_yet_says_which_button_to_use(self):
        p = checkpanel.CheckPanel(self.doc); Gui.Control.showDialog(p); spin(5); self.assertIn("isn't checked yet", p.head.text()); self.assertTrue(p.fill.isVisible()); self.assertFalse(p.list.isVisible()); p.reject()

    def layers(self):
        p = layerspanel.LayersPanel(self.doc); Gui.Control.showDialog(p); self.addCleanup(p.marks.clear); spin(); return p

    def test_the_slider_shows_the_layer_the_note_asks_for(self):
        shutil.copy(os.path.join(EX, "wall-hook.print.json"), self.note); g = Gui.activeDocument().activeView().getSceneGraph(); before, n = g.getNumChildren(), len(self.doc.Objects); t = time.time()
        p = self.layers(); first = time.time() - t; self.assertIn("You chose this in the About Your Part panel", p.way.text()); self.assertEqual(p.slider.maximum(), p.s.count); self.assertEqual(g.getNumChildren(), before + 2)
        p.look_down(); shot("6-layers"); t = time.time(); steps = range(1, p.s.count + 1, max(1, p.s.count // 20))
        for k in steps: p.slider.setValue(k); self.assertIn(f"Layer {k} of", p.words.text()); self.assertEqual(p.box.value(), k)
        print(f"layers: open {first:.2f} s, a step {(time.time() - t) / len(steps):.3f} s", file=OUT); self.assertEqual(g.getNumChildren(), before + 2)
        self.assertLessEqual(p.form.minimumSizeHint().width(), 320); p.reject(); self.assertEqual((g.getNumChildren(), len(self.doc.Objects)), (before, n))

    def corners(self, root):
        """the bed's corners in what a panel draws: the first thing in it"""
        from pivy import coin
        find = coin.SoSearchAction(); find.setType(coin.SoCoordinate3.getClassTypeId()); find.apply(root); return sorted(tuple(round(c, 2) + 0.0 for c in q.getValue()) for q in find.getPath().getTail().point.getValues())

    def green(self):
        """how much of the view is the bed"""
        spin(30); i = marks.canvas(Gui.activeDocument().activeView()).grab().toImage(); return sum(1 for x in range(0, i.width(), 4) for y in range(0, i.height(), 4) if (lambda c: c.green() > c.red() + 15 and c.green() > c.blue() + 8)(i.pixelColor(x, y)))

    def test_the_bed_is_there_at_every_layer_and_goes_with_the_panel(self):
        """the owner, 2026-12-24: "for layers we should probably add the green print plate" """
        self.noted(); f = self.form(); want = self.corners(f.layers.root); f.reject(); spin(5); Gui.activeDocument().activeView().viewIsometric(); none = self.green(); back = []
        for leave_to in (None, lambda: back.append(1)):
            p = layerspanel.LayersPanel(self.doc, back=leave_to); Gui.Control.showDialog(p); spin()
            for k in (1, p.s.count // 2, p.s.count): p.slider.setValue(k); self.assertEqual(self.corners(p.marks.root), want, k); self.assertGreater(self.green(), none + 200, k); shot(f"45-bed-at-layer-{k}")
            p.reject(); spin(5); self.assertLess(self.green(), none + 20)
        self.assertEqual(back, [1])

    def test_the_bed_in_layers_is_the_bed_of_about_your_part(self):
        """as big, and turned the same when the part fits only turned"""
        seen = []
        for up in ((1, 0, 0), (0, 0, 1)):
            noteform.save(self.note, dict(up=list(up), why_up="a test", loads="none: a test", fits="none: a test"))
            for bed in ([235, 235], [30, 90], [90, 30], [66, 40]):
                f = notepanel.NotePanel(self.doc); f.profile = dict(f.profile, bed_mm=bed); f.load(); f.layers.show(f.tris, up, bed); want = self.corners(f.layers.root); f.done()
                p = layerspanel.LayersPanel(self.doc); p.profile = dict(p.profile, bed_mm=bed); p.load(0); self.assertEqual(self.corners(p.marks.root), want, (up, bed)); p.marks.clear(); seen.append(tuple(want))
        self.assertTrue(seen[1] == seen[2] or seen[5] == seen[6], "one of 30 x 90 and 90 x 30 is turned, so they lie the same"); self.assertGreater(len(set(seen)), 5)

    def test_a_part_that_fits_only_turned_lies_inside_the_drawn_bed(self):
        """as in the 3MF. 146 x 250 with its corners cut: the bed must turn the right way for it, and for its mirror image, and its middle isn't the part's"""
        from pivy import coin
        outline = [(0, 0), (30, 0), (146, 116), (146, 250), (116, 250), (0, 134)]
        for side in (1, -1):
            for up, at in (((0, 0, 1), lambda x, y, z: (x, y, z)), ((0, 0, -1), lambda x, y, z: (-x, y, -z))):
                P = [(side * x, y) for x, y in outline]; tris = [tuple(at(*q, z) for q in (P[0], P[i], P[i + 1])) for z in (0, 8) for i in range(1, 5)]
                root = marks.plate(tris, up, (235, 235)); find = coin.SoSearchAction(); find.setType(coin.SoCoordinate3.getClassTypeId()); find.apply(root); o, a, _, b = (V(*q.getValue()) for q in find.getPath().getTail().point.getValues())
                self.assertAlmostEqual((a - o).Length, 235, 2); self.assertAlmostEqual((b - o).Length, 235, 2)
                for q in {q for t in tris for q in t}:
                    for e in (a - o, b - o): self.assertTrue(-0.01 <= (V(*q) - o) * e.normalize() <= 235.01, (side, up, q))

    def strip(self, p, tris):
        """(is all of the part in what the panel leaves free, how much of that it takes on its tighter side)"""
        v = Gui.activeDocument().activeView(); w, h = v.getSize(); f0, f1 = p.marks.free(); P = [v.getPointOnScreen(V(*q)) for q in {tuple(round(c, 3) for c in q) for t in tris for q in t}]; x, y = [q[0] for q in P], [q[1] for q in P]
        return min(x) >= f0 * w - 2 and max(x) <= f1 * w + 2 and min(y) >= -2 and max(y) <= h + 2, max((max(x) - min(x)) / ((f1 - f0) * w), (max(y) - min(y)) / h)

    def test_from_above_the_part_is_beside_the_panel(self):
        """2026-12-24: half of the part was behind the panel, which FreeCAD lays over the view"""
        self.noted(); v = Gui.activeDocument().activeView(); tris = where.orient().triangles(self.body.Shape); mw = Gui.getMainWindow(); g = marks.canvas(v); x0 = g.mapTo(mw, QtCore.QPoint(0, 0)).x(); n = g.width()
        for camera in ("Orthographic", "Perspective"):
            v.setCameraType(camera); p = self.layers(); self.assertLess(p.marks.free()[1], 0.9, "the panel is over the view"); p.above.click(); spin(80); ok, much = self.strip(p, tris); shot("47-beside-the-panel-" + camera); self.assertTrue(ok, camera); self.assertGreater(much, 0.75)
            real = p.marks.form; p.marks.form = w = W.QWidget(mw); self.addCleanup(w.deleteLater)
            for x, wide in ((0.75 * n, 0.25 * n), (0.45 * n, 0.55 * n), (0, 0.4 * n), (-200, 200)):
                w.setGeometry(round(x0 + x), 200, round(wide), 300); w.show(); spin(2); p.above.click(); spin(40); ok, much = self.strip(p, tris); self.assertTrue(ok, (camera, x, wide)); self.assertGreater(much, 0.75, (camera, x, wide))
            w.hide(); p.marks.form = real; p.reject(); spin(5)

    def test_layers_that_turn_the_view_put_the_part_beside_the_panel(self):
        """opened from below. Then a view that the person chose stays, as the slider moves"""
        self.noted(); v = Gui.activeDocument().activeView(); v.setCameraType("Orthographic"); v.setViewDirection((1, 0, 0)); v.fitAll(); spin(80)
        p = self.layers(); spin(60); self.assertLess(sum(a * b for a, b in zip(v.getViewDirection(), p.up)), -0.9); ok, much = self.strip(p, where.orient().triangles(self.body.Shape)); self.assertTrue(ok); self.assertGreater(much, 0.75)
        c = v.getCameraNode(); c.height = c.height.getValue() * 2; mine = marks.Overlay.camera(c); p.slider.setValue(5); p.slider.setValue(p.s.count); spin(20); self.assertEqual(marks.Overlay.camera(c), mine)

    def test_from_below_the_bed_does_not_hide_the_part(self):
        """a red line behind the bed is still red. From above, the bed is as green as ever"""
        from PySide import QtGui
        with open(self.note, "w") as f: f.write('{"up": [0, 0, -1], "why_up": "a test", "loads": "none: a test", "fits": "none: a test"}')
        v = Gui.activeDocument().activeView(); p = self.layers(); hang = next(k for k in range(p.s.count) if max(p.hangs(k)[0], default=0) > 5); p.slider.setValue(hang + 1); tint = {}
        for name, way in (("above", (0, 0, 1)), ("below", (0.2, 0.3, -1))):                      # printed upside down: its bed is at the top of the project
            v.setViewDirection(way); v.fitAll(); spin(120); shot(f"46-bed-from-{name}"); with_bed = marks.canvas(v).grab().toImage(); bed = p.marks.bed; p.marks.root.removeChild(bed); v.redraw(); spin(20); without = marks.canvas(v).grab().toImage(); p.marks.root.addChild(bed); spin(5)
            x, y = 30, with_bed.height() // 2; a, b = with_bed.pixelColor(x, y), without.pixelColor(x, y); tint[name] = sum(abs(q) for q in (a.red() - b.red(), a.green() - b.green(), a.blue() - b.blue()))
        print("tint of the bed:", tint, file=OUT); self.assertGreater(tint["above"], 40); self.assertGreater(tint["below"], 5); self.assertLess(tint["below"], 0.45 * tint["above"])

    def test_look_from_above_the_bed_fits_the_part_and_not_the_bed(self):
        v = Gui.activeDocument().activeView(); v.setCameraType("Orthographic"); self.noted(); p = self.layers(); p.above.click(); spin(80); high = v.getCameraNode().height.getValue(); self.assertGreater(max(abs(a - b) for a, b in zip(*self.corners(p.marks.root)[::3])), 200)
        p.marks.clear(); p.look_down(); spin(80); self.assertAlmostEqual(v.getCameraNode().height.getValue(), high, delta=0.01 * high)

    def test_the_cut_hides_what_is_above_the_layer(self):
        """pixels, not nodes: a cut that doesn't cut would pass every other test"""
        def orange(): spin(20); i = Gui.getMainWindow().grab().toImage(); return sum(1 for x in range(400, i.width(), 3) for y in range(120, i.height() - 60, 3) if (lambda c: c.red() > 230 and 110 < c.green() < 170 and c.blue() < 60)(i.pixelColor(x, y)))
        p = self.layers(); p.look_down(); n = orange(); self.assertGreater(n, 30); p.marks.view.getSceneGraph().removeChild(p.marks.plane); self.assertLess(orange(), n / 4); p.marks.plane = None

    def test_a_cut_that_faces_away_turns_the_view_and_another_leaves_it(self):
        view = Gui.activeDocument().activeView(); see = lambda: tuple(view.getViewDirection()); old = see()
        with open(self.note, "w") as f: f.write('{"up": [0, 1, 0]}')
        p = self.layers(); self.assertLess(see()[1], -0.9); p.reject(); view.viewIsometric(); spin()
        with open(self.note, "w") as f: f.write('{"up": [0, 0, 1]}')
        self.layers(); self.assertTrue(V(*see()).isEqual(V(*old), 1e-3), (see(), old))

    def test_without_a_note_the_layers_say_the_direction_is_suggested(self):
        p = self.layers(); self.assertIn("a suggestion", p.way.text()); self.assertFalse(os.path.exists(self.note)); p.go_next(); self.assertIn("No layer has", p.words.text())

    def test_next_goes_to_the_layer_that_hangs(self):
        with open(self.note, "w") as f: f.write('{"up": [0, 1, 0]}')
        p = self.layers(); want = where.chain(); layers = want.layers; got = layers.check(want.prepare(self.body.Shape.copy().Solids[0], V(0, 1, 0), {}, p.profile)[0], (0, 1, 0), p.profile); hang = [f for f in got if f["rule"] == "air"]
        p.go_next(); spin(); print("hangs:", [f["text"] for f in hang], "|", p.words.text().replace("\n", " "), file=OUT); (self.assertIn("Change the drawing here", p.words.text()) if hang else self.assertIn("No layer has", p.words.text())); shot("7-hangs")

    def test_the_printed_sizes_drive_a_sketch(self):
        p = sizespanel.SizesPanel(self.doc); Gui.Control.showDialog(p); n = len(self.doc.Objects); spin(5); self.assertEqual(len(self.doc.Objects), n); p.b.click(); spin(); sh = sizespanel.sheet(self.doc)
        self.assertEqual(sh.WALL4, 1.62); self.assertFalse(p.b.isEnabled()); shot("8-sizes"); self.assertLessEqual(p.form.minimumSizeHint().width(), 320); b = self.doc.addObject("Part::Box", "B"); b.setExpression("Length", "Printed.WALL4 + 1"); self.doc.recompute(); self.assertAlmostEqual(b.Length.Value, 2.62)
        sh.set("WALL4", "9"); sh.set("A40", "mine"); self.doc.recompute(); p.look(); self.assertIn("WALL4", p.state.text()); p.b.click(); self.assertAlmostEqual(b.Length.Value, 2.62); self.assertEqual((sh.get("A40"), len(self.doc.Objects)), ("mine", n + 2)); p.reject()

    def test_adding_the_sizes_is_one_step_to_undo(self):
        self.doc.UndoMode = 1; n = len(self.doc.Objects); sizespanel.put(self.doc, dict(LAYER=0.2)); self.doc.undo(); self.assertEqual(len(self.doc.Objects), n)

    def export(self):
        p = exportpanel.ExportPanel(self.doc); Gui.Control.showDialog(p); spin(5); return p

    def test_open_in_my_slicer(self):
        """the first click asks for the program, the next ones don't; the slicer gets the 3MF"""
        shutil.copy(os.path.join(EX, "wall-hook.print.json"), self.note); had = where.slicer(); self.addCleanup(where.set_slicer, had); where.set_slicer(""); got = os.path.join(self.t.name, "got"); fake = os.path.join(self.t.name, "my-slicer")
        with open(fake, "w") as f: f.write(f'#!/bin/sh\nprintf "%s|%s" "$1" "$PYTHONHOME" >"{got}.new"; mv "{got}.new" "{got}"\n')
        os.chmod(fake, 0o755); asked = []; ask = W.QFileDialog.getOpenFileName; self.addCleanup(setattr, W.QFileDialog, "getOpenFileName", ask); answer = [""]
        W.QFileDialog.getOpenFileName = lambda *a, **k: (asked.append(a[1]), (answer[0], ""))[1]
        p = self.export(); self.assertFalse(p.open.isVisible()); p.go.click(); spin(); self.assertTrue(p.open.isVisible(), p.state.text()); self.assertFalse(p.other.isVisible())
        p.open.click(); spin(5); self.assertEqual(len(asked), 1); self.assertEqual(where.slicer(), ""); self.assertFalse(os.path.exists(got))      # cancelled: nothing starts
        answer[0] = fake; p.open.click(); spin(60); self.assertEqual(len(asked), 2); plate = os.path.join(self.t.name, "hook-print", "hook.3mf")
        with open(got) as f: self.assertEqual(f.read(), plate + "|")
        self.assertIn("my-slicer is starting with hook.3mf", p.sent.text()); self.assertTrue(p.other.isVisible()); self.assertLessEqual(p.form.minimumSizeHint().width(), 320); shot("41-open-in-my-slicer")
        os.remove(got); p.open.click(); spin(60); self.assertEqual(len(asked), 2); self.assertTrue(os.path.exists(got))
        os.remove(fake); p.open.click(); spin(5); self.assertIn("my-slicer isn't there any more", self.red(p.sent)[0][0]); p.other.click(); self.assertEqual(len(asked), 3)
        os.remove(plate); p.open.click(); spin(5); self.assertIn("Create the files again", p.sent.text()); p.reject()

    def test_export_writes_the_same_receipt_as_the_example(self):
        """the files go to WB_SHOTS/export too, to compare byte for byte with what partchain.sh writes"""
        shutil.copy(os.path.join(EX, "wall-hook.print.json"), self.note); out = os.path.join(self.t.name, "hook-print"); sha = lambda p: hashlib.sha256(open(p, "rb").read()).hexdigest(); before = sha(self.p)
        p = self.export(); self.assertFalse(os.path.exists(out)); p.go.click(); spin(); self.assertEqual(sorted(os.listdir(out)), ["hook.3mf", "hook.receipt.json", "hook.step", "hook.stl"], p.state.text()); rc = where.chain().rc; got = rc.load(os.path.join(out, "hook.receipt.json"))
        self.assertEqual(rc.differences(rc.load(os.path.join(EX, "wall-hook.receipt.json")), got), []); self.assertEqual((got["project_sha256"], got["stl_sha256"], sha(self.p)), (before, sha(os.path.join(out, "hook.stl")), before)); self.assertEqual(App.ActiveDocument, self.doc)
        self.assertTrue(p.folder.isEnabled()); self.assertLessEqual(p.form.minimumSizeHint().width(), 320); shot("9-export"); shutil.copytree(out, os.path.join(SHOTS, "export")); p.reject()

    def test_unsaved_changes_are_saved_first_so_the_receipt_fits_the_project(self):
        shutil.copy(os.path.join(EX, "wall-hook.print.json"), self.note); self.doc.getObject("Params").set("WIDE", "18"); self.doc.recompute(); spin(); p = self.export(); self.assertIn("Save", p.go.text()); p.go.click(); spin()
        got = where.chain().rc.load(os.path.join(self.t.name, "hook-print", "hook.receipt.json")); self.assertEqual(got["project_sha256"], hashlib.sha256(open(self.p, "rb").read()).hexdigest()); self.assertFalse(Gui.getDocument(self.doc.Name).Modified); p.reject()

    def test_a_part_that_breaks_a_rule_gets_no_files_unless_asked(self):
        out = os.path.join(self.t.name, "hook-print"); shutil.copy(os.path.join(EX, "wall-hook.print.json"), self.note); self.doc.getObject("Params").set("SCREW_2", "47.2"); self.doc.recompute(); self.doc.save()
        p = self.export(); self.assertFalse(p.anyway.isVisible()); p.go.click(); spin(); self.assertFalse(os.path.exists(out)); self.assertIn("Open Print Check", p.state.text()); shot("10-export-refused"); self.assertTrue(p.anyway.isVisible()); p.anyway.click(); spin()
        self.assertEqual(where.chain().rc.load(os.path.join(out, "hook.receipt.json"))["result"], "FAILED"); self.assertIn("receipt says FAILED", p.state.text()); p.reject()

    def red(self, l):
        """(the lines of a result drawn in red, that red's contrast with what is behind it), both measured in the window's own picture"""
        from collections import Counter
        spin(5); said = re.findall(r'<span style="color: #(\w{6})[^>]*>(.*?)</span>', l.text())
        if not said: return [], 0
        w = l.window(); i = w.grab(QtCore.QRect(l.mapTo(w, QtCore.QPoint(0, 0)), l.size())).toImage(); px = Counter(i.pixelColor(x, y).getRgb()[:3] for x in range(i.width()) for y in range(i.height())); c = tuple(bytes.fromhex(said[0][0]))
        lum = lambda c: sum(w * (v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4) for w, v in zip((0.2126, 0.7152, 0.0722), (x / 255 for x in c))); back = lum(px.most_common(1)[0][0])
        self.assertGreater(px[c], 20, "drawn in that colour"); self.assertTrue(c[0] > c[1] + 40 and c[0] > c[2] + 40, c); return [t for _, t in said], (max(lum(c), back) + 0.05) / (min(lum(c), back) + 0.05)

    def test_what_export_could_not_do_is_red_and_can_be_read_in_every_theme(self):
        """the owner, 2026-12-24: "Can we have the warning "Hook isn't ready to export..." in orange or red text?" Red: it needs a fix"""
        app = W.QApplication.instance(); had = app.styleSheet(); self.addCleanup(app.setStyleSheet, had); shutil.copy(os.path.join(EX, "wall-hook.print.json"), self.note); sh = self.doc.getObject("Params"); good = str(sh.get("SCREW_2")); make, keep = exportpanel.make, exportpanel.keep
        for name, css in (("freecad", ""), ("dark", "\nQWidget { background: #212529; color: #dee2e6; }"), ("light", "\nQWidget { background: #f8f9fa; color: #212529; }")):
            with self.subTest(theme=name):
                Gui.Control.closeDialog(); spin(5); app.setStyleSheet(had + css); shutil.rmtree(os.path.join(self.t.name, "hook-print"), ignore_errors=True); sh.set("SCREW_2", "47.2"); self.doc.recompute(); self.doc.save(); p = self.export(); p.go.click(); spin(); got = self.red(p.state); shot("34-export-red-" + name); print("red on", name, got, file=OUT)
                self.assertEqual(len(got[0]), 1); self.assertIn("Hook isn't ready to export.", got[0][0]); self.assertNotIn("No files were saved", got[0][0]); self.assertIn("No files were saved", p.state.text()); self.assertGreater(got[1], 4.5)
                p.anyway.click(); spin(); got = self.red(p.state); self.assertEqual(len(got[0]), 1); self.assertIn("Hook isn't ready to export.", got[0][0]); self.assertGreater(got[1], 4.5)
                sh.set("SCREW_2", good); self.doc.recompute(); self.doc.save(); p.go.click(); spin(); self.assertIn("follows the print rules", p.state.text()); self.assertEqual(self.red(p.state), ([], 0))
                def fail(*a): raise OSError("a test <b>")
                try:
                    exportpanel.keep = fail; p.go.click(); got = self.red(p.state); self.assertIn("The files can't be saved: a test &lt;b&gt;", got[0]); self.assertGreater(got[1], 4.5)
                    exportpanel.make = fail; p.go.click(); got = self.red(p.state); self.assertEqual(len(got[0]), 1); self.assertIn("Export for Printing stopped with an error", got[0][0]); self.assertGreater(got[1], 4.5)
                finally: exportpanel.make, exportpanel.keep = make, keep
                p.go.click(); spin(); self.assertEqual(self.red(p.state), ([], 0)); p.reject()

    def test_something_to_fix_is_red_at_the_top_of_print_check(self):
        """the owner, 2026-12-24. "nothing to fix" and a missing answer are not red; with more parts, only the part that needs a fix"""
        app = W.QApplication.instance(); had = app.styleSheet(); self.addCleanup(app.setStyleSheet, had); shutil.copy(os.path.join(EX, "wall-hook.print.json"), self.note); sh = self.doc.getObject("Params"); good = str(sh.get("SCREW_2")); chain = where.chain
        for name, css in (("freecad", ""), ("dark", "\nQWidget { background: #212529; color: #dee2e6; }"), ("light", "\nQWidget { background: #f8f9fa; color: #212529; }")):
            with self.subTest(theme=name):
                Gui.Control.closeDialog(); spin(5); app.setStyleSheet(had + css); sh.set("SCREW_2", "47.2"); self.doc.recompute(); p = checkpanel.CheckPanel(self.doc); Gui.Control.showDialog(p); spin(); got = self.red(p.head); shot("35-check-red-" + name); print("red on", name, got, file=OUT)
                self.assertEqual(len(got[0]), 1); self.assertRegex(got[0][0], r"^Findings: \d+ to fix"); self.assertGreater(got[1], 4.5); p.reject(); spin(5)
                sh.set("SCREW_2", good); self.doc.recompute(); p = checkpanel.CheckPanel(self.doc); Gui.Control.showDialog(p); spin(); self.assertEqual(self.red(p.head), ([], 0), p.head.text()); p.reject(); spin(5)
                def fail(): raise OSError("a test")
                where.chain = fail
                try: p = checkpanel.CheckPanel(self.doc); Gui.Control.showDialog(p); spin(); got = self.red(p.head); self.assertIn("Print Check stopped with an error", got[0][0]); self.assertGreater(got[1], 4.5); p.reject(); spin(5)
                finally: where.chain = chain
        app.setStyleSheet(had); d = App.newDocument("two"); self.addCleanup(lambda: App.closeDocument(d.Name)); d.addObject("Part::Feature", "Arm").Shape = Part.makeBox(10, 10, 30).fuse(Part.makeBox(10, 10, 5, V(10, 0, 15))).fuse(Part.makeBox(4, 10, 8, V(16, 0, 8))).removeSplitter()
        d.addObject("Part::Feature", "Block").Shape = Part.makeBox(10, 10, 10, V(40, 0, 0)); d.recompute(); d.saveAs(os.path.join(self.t.name, "two.FCStd"))
        for part in ("Arm", "Block"): noteform.save(os.path.join(self.t.name, f"two-{part}.print.json"), {"up": [0, 0, 1], "why_up": "a test", "loads": "none: a test", "fits": "none: a test"})
        p = checkpanel.CheckPanel(d); Gui.Control.showDialog(p); spin(); got = self.red(p.head)[0]; self.assertEqual(len(got), 1); self.assertRegex(got[0], r"^Arm\. Findings: \d+ to fix"); self.assertRegex(re.sub("<[^>]*>", "|", p.head.text()), r"Block\. (No findings|Nothing to fix, \d+ to review)\.$"); print("two parts", p.head.text(), file=OUT); p.reject()

    # --- the 3D view and PySide (vt350#491): a wrapper that outlives its view can crash FreeCAD when a later panel closes
    def views_in_the_map(self):
        """(the 3D views in Shiboken's map of C++ objects, those of them that are closed), by their wrappers' addresses. The map can only be printed, to stderr"""
        import shiboken6
        with tempfile.TemporaryFile("w+") as f:
            sys.stderr.flush(); keep = os.dup(2); os.dup2(f.fileno(), 2)
            try: shiboken6.Shiboken.dumpWrapperMap()
            finally: os.dup2(keep, 2); os.close(keep)
            f.seek(0); text = f.read()
        self.assertIn("WrapperMap size", text); live = {hex(shiboken6.getCppPointer(w)[0] + k) for w in Gui.getMainWindow().findChildren(W.QGraphicsView) for k in (0, 16)}      # 16: its second base, QPaintDevice
        got = re.findall(r"key: (0x[0-9a-f]+), value: (0x[0-9a-f]+) \(\S*QGraphicsView,", text); return {v for _, v in got}, {v for k, v in got if k not in live}

    def second(self):
        """a second project beside the first, and its window is the active one"""
        p = os.path.join(self.t.name, "second.FCStd"); shutil.copy(self.p, p); shutil.copy(os.path.join(EX, "wall-hook.print.json"), p[:-6] + ".print.json"); d = App.openDocument(p); d.Label = "Second"; spin(); return d

    def test_no_view_of_a_closed_project_stays_in_the_map(self):
        for make in (notepanel.NotePanel, layerspanel.LayersPanel, checkpanel.CheckPanel):
            with self.subTest(make.__name__):
                before = self.views_in_the_map()[1]; d = self.second(); p = make(d); Gui.Control.showDialog(p); spin(); widgets(); self.assertTrue(self.views_in_the_map()[0], "the test sees the view while it is open"); p.reject(); spin(5); App.closeDocument(d.Name); spin(5)
                self.assertEqual(self.views_in_the_map()[1] - before, set())

    def test_each_panel_gets_the_view_of_its_own_project(self):
        """also when another project is in front, and after the windows changed places"""
        d = self.second(); e = App.newDocument("Third"); spin(); view = lambda x: Gui.getDocument(x.Name).ActiveView; other = [x for x in (self.doc, d, e)]

        def window(g):
            while not isinstance(g, W.QMdiSubWindow): g = g.parentWidget()
            return g
        def title(g): return window(g).windowTitle()
        try:
            for front in (e, self.doc, d):
                App.setActiveDocument(front.Name); Gui.getMainWindow().setActiveWindow(view(front)); spin(5); self.assertTrue(marks.canvas(view(front)).isVisible())
                for x in other: self.assertTrue(title(marks.canvas(view(x))).startswith(x.Label + " :"), (front.Label, x.Label, title(marks.canvas(view(x)))))
            w = window(marks.canvas(view(self.doc))); w.hide(); spin(5); g = marks.canvas(view(self.doc)); self.assertFalse(g.isVisible()); self.assertTrue(title(g).startswith(self.doc.Label + " :"), "a hidden window"); w.show(); spin(5)
            App.closeDocument(d.Name); d = None; spin(5); self.assertTrue(title(marks.canvas(view(e))).startswith("Third :")); self.assertTrue(title(marks.canvas(view(self.doc))).startswith(self.doc.Label + " :"))
        finally:
            for x in (d, e):
                if x: App.closeDocument(x.Name)

    def test_a_panel_opens_when_its_view_is_not_found(self):
        """then the panel counts as covering nothing: the part is in the middle of the whole view"""
        find = marks.canvas; marks.canvas = lambda view: None; self.addCleanup(setattr, marks, "canvas", find)
        for name in ("Note", "Layers"): self.open("PrintPreflight_" + name); self.assertTrue(self.now()); Gui.Control.closeDialog(); spin(5)
        l = marks.Layers(self.doc); l.form = W.QWidget(); self.assertEqual(l.free(), (0, 1))

    def test_the_buttons_open_their_panels(self):
        
        for n in ("Note", "Check", "Layers", "Export", "Sizes"): self.open("PrintPreflight_" + n); self.assertEqual(App.ActiveDocument, self.doc, n); Gui.Control.closeDialog(); spin()


def go():
    Gui.getMainWindow().showMaximized(); Gui.getMainWindow().resize(1312, 860); spin(50)
    L = unittest.TestLoader(); L.testNamePatterns = [f"*{n}*" for n in os.environ.get("WB_ONLY", "").split()] or None      # WB_ONLY="buttons layers": only those
    try: unittest.TextTestRunner(stream=OUT, verbosity=2).run(L.loadTestsFromTestCase(Window))
    except Exception: traceback.print_exc(file=OUT)
    OUT.flush(); os._exit(0)


QtCore.QTimer.singleShot(1500, go)
