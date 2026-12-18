"""Auswahlrahmen (Maus in freier Fläche drücken und über Dateien ziehen), echte
Maus per XTEST auf eigenem Bildschirm:

    DISPLAY=:99 FILEFENSTER_CONFIG_DIR=… python3 dev/test_rahmen.py OUTDIR
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("FILEFENSTER_NO_UNIQUE", "1")
import gi  # noqa: E402
gi.require_version("Gtk", "3.0")
from gi.repository import GLib  # noqa: E402
from Xlib import X, display  # noqa: E402
from Xlib.ext import xtest  # noqa: E402

from filefenster import places  # noqa: E402
from filefenster.app import FileFensterApp  # noqa: E402

if os.environ.get("DISPLAY") in (":0", ":0.0"):
    sys.exit("Nicht auf dem Arbeitsbildschirm testen (DISPLAY=:99 verwenden)")
T = os.path.join(os.path.abspath(sys.argv[1]), "rahmen")
import shutil  # noqa: E402
shutil.rmtree(T, ignore_errors=True)
os.makedirs(T, exist_ok=True)
for i in range(6):
    open(os.path.join(T, f"datei{i}.txt"), "w").close()
D = display.Display()
ok = total = 0


def check(name, cond):
    global ok, total
    total += 1
    ok += bool(cond)
    print(("OK   " if cond else "FAIL ") + name, flush=True)


class App(FileFensterApp):
    def do_activate(self):
        self._ensure_theme()
        from filefenster.window import ExplorerWindow
        self.win = ExplorerWindow(self, places.uri_for_path(T))
        self.win.move(0, 0)
        self.win.resize(1100, 650)
        self.win.present()
        self.steps = self.script()
        GLib.timeout_add(1500, self.tick)

    def tick(self):
        try:
            GLib.timeout_add(next(self.steps), self.tick)
        except StopIteration:
            self.quit()
        except Exception:
            import traceback
            traceback.print_exc()
            self.quit()
        return False

    def scr(self, widget, x, y):
        wx, wy = widget.translate_coordinates(self.win, x, y)
        _r, ox, oy = self.win.get_window().get_origin()
        return ox + wx, oy + wy

    def drag(self, x0, y0, x1, y1):
        xtest.fake_input(D, X.MotionNotify, x=int(x0), y=int(y0))
        D.sync()
        yield 250
        xtest.fake_input(D, X.ButtonPress, 1)
        D.sync()
        yield 120
        for i in range(1, 13):
            xtest.fake_input(D, X.MotionNotify, x=int(x0 + (x1 - x0) * i / 12),
                             y=int(y0 + (y1 - y0) * i / 12))
            D.sync()
            yield 50
        yield 200
        if getattr(self, "shot_name", None):  # optional Bild (SHOT=datei.png)
            from gi.repository import Gdk
            root = Gdk.get_default_root_window()
            pb = Gdk.pixbuf_get_from_window(root, 0, 0, 1150, 700)
            pb.savev(self.shot_name, "png", [], [])
            self.shot_name = None
        xtest.fake_input(D, X.ButtonRelease, 1)
        D.sync()
        yield 500

    def script(self):
        f = self.win.current.views["folder"]
        f.set_view_mode("details")
        yield 800
        tv = f.tree
        n = len(tv.get_model())
        last = tv.get_background_area(tv.get_model().get_path(tv.get_model().get_iter(n - 1)), f.col_name)
        first = tv.get_background_area(tv.get_model().get_path(tv.get_model().get_iter(0)), f.col_name)
        # 1) unter der letzten Zeile drücken, nach oben über die Zeilen ziehen (im Namensbereich)
        bx, by = tv.convert_bin_window_to_widget_coords(420, last.y + last.height + 60)
        ex, ey = tv.convert_bin_window_to_widget_coords(60, first.y + first.height + 5)
        self.shot_name = os.environ.get("SHOT")
        yield from self.drag(*self.scr(tv, bx, by), *self.scr(tv, ex, ey))
        check("Details: Rahmen aus freier Fläche unten markiert 5 Dateien", len(f.get_selected()) == 5)
        check("… Rahmen beendet (kein Rest)", f._band is None and not f._band_timer)
        # 1b) Strg + Rahmen fügt hinzu: erst nur datei0 wählen
        f._select_keys([k for k in f._entries if f._entries[k][0].get_basename() == "datei0.txt"])
        bx, by = tv.convert_bin_window_to_widget_coords(420, last.y + last.height + 60)
        ex, ey = tv.convert_bin_window_to_widget_coords(420, last.y + last.height // 2)
        xtest.fake_input(D, X.KeyPress, D.keysym_to_keycode(0xffe3))
        D.sync()
        yield from self.drag(*self.scr(tv, bx, by), *self.scr(tv, ex, ey))
        xtest.fake_input(D, X.KeyRelease, D.keysym_to_keycode(0xffe3))
        D.sync()
        yield 200
        names = sorted(g.get_basename() for g in f.get_selected())
        check("Strg + Rahmen fügt zur Auswahl hinzu", names == ["datei0.txt", "datei5.txt"])
        f.select_none()
        yield 200
        # 2) in Zeile 1 rechts neben dem Namen (Spalte „Typ“) drücken, nach unten ziehen
        tx = f.col_type.get_x_offset() + 30
        bx, by = tv.convert_bin_window_to_widget_coords(tx, first.y + first.height // 2)
        ex, ey = tv.convert_bin_window_to_widget_coords(tx, last.y + last.height // 2)
        yield from self.drag(*self.scr(tv, bx, by), *self.scr(tv, ex, ey))
        check("Details: Rahmen ab Spalte „Typ“ (GTK) markiert alle 6", len(f.get_selected()) == 6)
        f.select_none()
        f.set_view_mode("large")
        yield 1000
        iv = f.iv
        a = iv.get_allocation()
        yield from self.drag(*self.scr(iv, a.width - 20, a.height - 20), *self.scr(iv, 5, 5))
        check("Grosse Symbole: Rahmen aus freier Fläche markiert alle 6", len(f.get_selected()) == 6)


App().run([])
print(f"{ok}/{total} Prüfungen bestanden")
sys.exit(0 if ok == total else 1)
