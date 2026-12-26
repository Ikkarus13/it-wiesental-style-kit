"""Regressionen aus der Prüfung der Oberfläche vom 25.12.2026 (grosse Ordner, OneDrive
„nur online“, hängende Laufwerke, Adresszeile, Tasten im Navigationsbereich …) – nur
auf dem Test-Bildschirm:

    python3 dev/testbildschirm.py :99 &
    DISPLAY=:99 FILEFENSTER_CONFIG_DIR=<scratch>/cfg python3 dev/test_oberflaeche.py OUTDIR

OneDrive und das langsame Laufwerk sind nachgestellt; Löschen und Öffnen sind ersetzt.
"""
import os
import shutil
import sys
import threading
import time

if os.environ.get("DISPLAY") in (None, "", ":0", ":0.0"):
    sys.exit("Nur auf dem Test-Bildschirm starten (DISPLAY=:99)")
os.environ.setdefault("FILEFENSTER_NO_UNIQUE", "1")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import gi  # noqa: E402
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk  # noqa: E402

from filefenster import cloudstatus, fileops, folderview, places  # noqa: E402
from filefenster.app import FileFensterApp  # noqa: E402

T = os.path.join(os.path.abspath(sys.argv[1]), "oberflaeche")
shutil.rmtree(T, ignore_errors=True)
ok = total = 0
geloescht = []
fileops.delete = lambda files, **_k: geloescht.append([f.get_basename() for f in files])


def check(name, ist, soll=True):
    global ok, total
    total += 1
    ok += ist == soll
    print(f"OK   {name}" if ist == soll else f"FAIL {name}: {ist} statt {soll}", flush=True)


def spin(sec):
    end = time.monotonic() + sec
    while time.monotonic() < end:
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        time.sleep(0.004)


def ordner(name, dateien=()):
    d = os.path.join(T, name)
    os.makedirs(d)
    for f in dateien:
        with open(os.path.join(d, f), "w") as fh:
            fh.write("x" * 100)
    return d


def bild(pfad):
    pb = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 300, 200)
    pb.fill(0x336699ff)
    pb.savev(pfad, "png", [], [])


def oeffne(win, d):
    win.current.navigate(places.uri_for_path(d))
    fv = win.current.folder_view()
    ende = time.monotonic() + 30
    spin(0.1)
    while fv.is_loading() and time.monotonic() < ende:
        spin(0.02)
    spin(0.3)
    return fv


def grosser_ordner(win):
    """Dauert ein Neuaufbau länger als der Abstand der Zwischenstände (sehr grosse
    Ordner, langsamer Rechner), folgte früher nach jedem Block der nächste."""
    d = ordner("gross")
    for i in range(10000):
        open(os.path.join(d, f"{i}.txt"), "w").close()
    fv = win.current.folder_view()
    anzahl, orig = [], fv._rebuild

    def rebuild(*a, **k):
        time.sleep(0.45)
        anzahl.append(1)
        orig(*a, **k)
    fv._rebuild = rebuild
    oeffne(win, d)
    del fv._rebuild
    check("10'000 Dateien: alle da", fv.item_count(), 10000)
    check("10'000 Dateien: Neuaufbau nur gelegentlich", len(anzahl) <= 3)


def nur_online(win):
    d = ordner("wolke")
    for i in range(4):
        bild(os.path.join(d, f"{i}.png"))
    alt = cloudstatus.in_cloud, cloudstatus.state
    cloudstatus.in_cloud = lambda p: bool(p) and p.startswith(d)
    cloudstatus.state = lambda p, _dir: "cloud" if p and p.startswith(d + "/") else None
    fv = win.current.folder_view()
    fv.set_view_mode("large")
    gelesen, orig = [], fv._thumbs.want
    fv._thumbs.want = lambda jobs: gelesen.extend(job["path"] for _ckey, job in jobs)
    win.config.set("view_mode", "large")
    fv = oeffne(win, d)
    check("Symbolansicht", fv.view_mode, "large")
    check("nur online: keine Vorschaubilder angefordert", gelesen, [])
    cloudstatus.state = lambda p, _dir: "local" if p and p.startswith(d + "/") else None
    fv._cloud = {}
    fv._visible_thumbs()
    check("lokal vorhanden: Vorschaubilder angefordert", len(gelesen), 4)
    fv._thumbs.want = orig
    win.config.set("view_mode", "details")
    cloudstatus.in_cloud, cloudstatus.state = alt


def detailbereich(win):
    from filefenster import detailspane
    d = ordner("details", ["b.txt"])
    bild(os.path.join(d, "foto.png"))
    zustand, gelesen, orig = ["cloud"], [], detailspane._load_image
    alt = cloudstatus.state
    cloudstatus.state = lambda p, _dir: zustand[0] if p and p.startswith(d + "/") else None
    detailspane._load_image = lambda g, *a: gelesen.append(g.get_basename()) or orig(g, *a)
    fv = oeffne(win, d)
    win.set_right_pane("details")
    k = Gio.File.new_for_path(os.path.join(d, "foto.png")).get_uri()
    fv._select_keys([k], cursor_key=k)
    spin(0.6)
    check("Detailbereich: nur online nicht gelesen", gelesen, [])
    zustand[0] = "local"
    win.update_state()
    spin(0.6)
    check("Detailbereich: lokal gelesen", gelesen, ["foto.png"])
    for _ in range(5):
        win.update_state()
        spin(0.1)
    check("Detailbereich: gleiche Datei nicht neu geladen", gelesen, ["foto.png"])
    time.sleep(0.02)
    bild(os.path.join(d, "foto.png"))
    spin(1)
    check("Detailbereich: geänderte Datei neu geladen", len(gelesen) >= 2)
    fv.select_none()
    spin(0.5)
    zahl = win.detailspane._count_row
    check("Detailbereich: Anzahl", zahl.get_text(), "2 Elemente")
    open(os.path.join(d, "c.txt"), "w").close()
    spin(1)
    check("Detailbereich: Anzahl nach neuer Datei", win.detailspane._count_row.get_text(), "3 Elemente")
    win.set_right_pane(None)
    detailspane._load_image, cloudstatus.state = orig, alt


def langsames_laufwerk(win):
    """Abfragen und Umbenennen auf einem eingehängten Laufwerk nie im Hauptthread."""
    from filefenster import mounts, propsdialog
    d = ordner("fuse", ["a.txt", "b.txt"])
    os.symlink(d, os.path.join(T, "bibliothek"))
    tabelle, mounts._table = mounts._table, lambda: {"/": "ext4", "/tmp": "tmpfs", d: "fuse.rclone"}
    check("mounts: auf dem Laufwerk", mounts.slow(os.path.join(d, "x/y")))
    check("mounts: über eine Verknüpfung", mounts.slow(os.path.join(T, "bibliothek", "x")))
    check("mounts: daneben", mounts.slow(os.path.join(T, "start")), False)
    check("mounts: ..", mounts.slow(d + "/../start"), True)      # Umweg übers Laufwerk
    faeden = []

    def merke(orig):
        def f(*a, **k):
            faeden.append(threading.current_thread() is threading.main_thread())
            time.sleep(0.3)
            return orig(*a, **k)
        return f
    fv = oeffne(win, d)
    check("langsam erkannt", fv._slow_location())
    exists, rename = fileops._exists, fileops.rename
    fileops._exists, fileops.rename = merke(exists), merke(rename)
    k = Gio.File.new_for_path(os.path.join(d, "a.txt")).get_uri()
    fv._select_keys([k], cursor_key=k)
    t = time.monotonic()
    fv._commit_rename(k, "neu.txt")
    check("Umbenennen blockiert nicht", time.monotonic() - t < 0.2)
    spin(1.5)
    check("Umbenennen im Hilfsthread", faeden, [False, False])
    check("umbenannt und markiert", (sorted(os.listdir(d)), [g.get_basename() for g in fv.get_selected()]),
          (["b.txt", "neu.txt"], ["neu.txt"]))
    from filefenster import undo
    check("Umbenennen lässt sich rückgängig machen", undo.can_undo())
    # Name schon vergeben: Hinweis statt Umbenennen
    hinweise, info = [], fileops.info_dialog
    fileops.info_dialog = lambda *a, **_k: hinweise.append(a[2])
    fv._rename_again = lambda _k: False
    fv._commit_rename(Gio.File.new_for_path(os.path.join(d, "neu.txt")).get_uri(), "b.txt")
    spin(0.8)
    check("Name vergeben", (len(hinweise), sorted(os.listdir(d))), (1, ["b.txt", "neu.txt"]))
    del fv._rename_again
    # inzwischen in einen anderen Ordner gewechselt: dort nichts einmischen
    fv._commit_rename(Gio.File.new_for_path(os.path.join(d, "neu.txt")).get_uri(), "neu2.txt")
    oeffne(win, T)
    spin(1)
    check("weggegangen: nichts Fremdes in der Liste",
          [k for k in fv._entries if k.endswith("neu2.txt")], [])
    fileops._exists, fileops.rename, fileops.info_dialog = exists, rename, info
    # Eigenschaften: Dialog kommt nach der Abfrage
    dlg = propsdialog.show_properties(win, [Gio.File.new_for_path(os.path.join(d, "b.txt"))])
    check("Eigenschaften: nicht sofort", dlg, None)
    spin(0.6)
    offen = [w for w in Gtk.Window.list_toplevels() if isinstance(w, propsdialog.PropertiesDialog)]
    check("Eigenschaften: Dialog da", len(offen), 1)
    for w in offen:
        w.destroy()
    mounts._table = tabelle


def langsam_anlegen(win):
    """„Neuer Ordner“, „Neue Datei“ und „Übernehmen“ auf einem eingehängten Laufwerk."""
    from filefenster import mounts, propsdialog, undo
    d = ordner("fuse2", ["a.txt"])
    tabelle, mounts._table = mounts._table, lambda: {"/": "ext4", d: "fuse.rclone"}
    faeden = []

    def langsam(orig):
        def f(*a, **k):
            faeden.append(threading.current_thread() is threading.main_thread())
            time.sleep(0.3)
            return orig(*a, **k)
        return f

    def dauer(f, *a):
        t = time.monotonic()
        f(*a)
        return time.monotonic() - t
    numbered, fileops.numbered_child = fileops.numbered_child, langsam(fileops.numbered_child)
    ident, abfragen = undo._ident, []
    undo._ident = lambda g: (abfragen.append(threading.current_thread() is threading.main_thread())
                             or ident(g))
    fv = oeffne(win, d)
    undo._undo.clear()
    check("Neuer Ordner blockiert nicht", dauer(fv.new_folder) < 0.2)
    spin(1.2)
    check("Neuer Ordner im Hilfsthread", faeden, [False])
    check("Neuer Ordner markiert, wird umbenannt",
          ([g.get_basename() for g in fv.get_selected()], bool(fv._renaming)), (["Neuer Ordner"], True))
    fv._cancel_rename()
    check("Neue Datei blockiert nicht", dauer(fv.new_file) < 0.2)
    spin(1.2)
    fv._cancel_rename()
    check("Neue Datei angelegt", (faeden, sorted(os.listdir(d))),
          ([False, False], ["Neuer Ordner", "Neues Textdokument.txt", "a.txt"]))
    check("beides lässt sich rückgängig machen",
          [(op.kind, op.pairs[0][1].get_basename()) for op in undo._undo],
          [("new", "Neuer Ordner"), ("new", "Neues Textdokument.txt")])
    check("Kennungen für Rückgängig im Hilfsthread", (list(abfragen), [op.changed(True) for op in undo._undo]),
          ([False, False], [[], []]))
    undo._ident = ident
    # zweimal rasch hintereinander: beide Anfragen sehen denselben freien Namen
    fv.new_folder()
    fv.new_folder()
    spin(2)
    fv._cancel_rename()
    check("zweimal rasch: zwei Ordner", sorted(n for n in os.listdir(d) if n.startswith("Neuer")),
          ["Neuer Ordner", "Neuer Ordner (2)", "Neuer Ordner (3)"])
    # inzwischen weggegangen: angelegt und rückgängig zu machen, aber nicht hier eingemischt
    anzahl = len(undo._undo)
    fv.new_folder()
    oeffne(win, T)
    spin(1)
    check("weggegangen: angelegt, nichts eingemischt",
          (os.path.isdir(os.path.join(d, "Neuer Ordner (4)")), len(undo._undo) - anzahl,
           [k for k in fv._entries if "Neuer" in k], bool(fv._renaming)), (True, 1, [], False))
    # nicht möglich: Meldung, nichts aufgezeichnet
    fehler, zeigen = [], fileops.show_errors
    fileops.show_errors = lambda _p, text, liste: fehler.append((text, len(liste)))
    oeffne(win, d)
    os.chmod(d, 0o500)
    fv.new_folder()
    spin(1)
    os.chmod(d, 0o700)
    check("nicht möglich: gemeldet", (fehler, len(undo._undo) - anzahl),
          ([("Der Ordner konnte nicht erstellt werden.", 1)], 1))
    fileops.show_errors, fileops.numbered_child = zeigen, numbered

    # Eigenschaften: Übernehmen und OK
    def dialog(name):
        propsdialog.show_properties(win, [Gio.File.new_for_path(os.path.join(d, name))])
        spin(0.4)
        return [w for w in Gtk.Window.list_toplevels()
                if isinstance(w, propsdialog.PropertiesDialog) and not w._destroyed][0]
    change = propsdialog.PropertiesDialog._change
    propsdialog.PropertiesDialog._change = langsam(change)
    meldungen, message = [], propsdialog.message
    propsdialog.message = lambda _p, text, **_k: meldungen.append(text)
    del faeden[:]
    dlg = dialog("a.txt")
    dlg.name_entry.set_text("b.txt")
    dlg.chk_readonly.set_active(True)
    check("Übernehmen blockiert nicht", dauer(dlg._apply) < 0.2)
    check("solange gesperrt", (dlg.btn_ok.get_sensitive(), dlg.notebook.get_sensitive()), (False, False))
    spin(0.8)
    check("Übernehmen im Hilfsthread", faeden, [False])
    check("Name und Rechte geändert", os.stat(os.path.join(d, "b.txt")).st_mode & 0o200, 0)
    check("Dialog zeigt den neuen Stand",
          (dlg.name_entry.get_text(), dlg.chk_readonly.get_active(), dlg.btn_ok.get_sensitive(),
           dlg.btn_apply.get_sensitive()), ("b.txt", True, True, False))
    dlg.name_entry.set_text("Neues Textdokument.txt")
    dlg._on_ok()
    spin(0.8)
    check("OK, Name vergeben: gemeldet, Dialog bleibt", (len(meldungen), dlg._destroyed), (1, False))
    dlg.name_entry.set_text("c.txt")
    dlg._on_ok()
    check("OK: noch offen", dlg._destroyed, False)
    spin(0.8)
    check("OK: geschlossen, umbenannt", (dlg._destroyed, os.path.exists(os.path.join(d, "c.txt"))),
          (True, True))
    dlg = dialog("c.txt")
    dlg.name_entry.set_text("Neues Textdokument.txt")
    dlg._on_ok()
    dlg.destroy()
    spin(0.8)
    check("vorher geschlossen: Fehler trotzdem gemeldet", len(meldungen), 2)
    propsdialog.PropertiesDialog._change, propsdialog.message = change, message
    mounts._table = tabelle


def eigenschaften(win):
    from filefenster import propsdialog
    d = ordner("namen").encode()
    for n in (b"caf\xe9.txt", b"gut.txt"):
        open(os.path.join(d, n), "w").close()
    for namen in ([b"caf\xe9.txt", b"gut.txt"], [b".caf\xe9.txt"]):
        dlg = propsdialog.show_properties(win, [Gio.File.new_for_path(os.fsdecode(os.path.join(d, n)))
                                                for n in namen])
        dlg.chk_hidden.set_active(not namen[0].startswith(b"."))
        dlg._apply()
        dlg.destroy()
        check(f"Versteckt umschalten ({len(namen)})", sorted(os.listdir(d)),
              [b".caf\xe9.txt", b".gut.txt"] if len(namen) == 2 else [b".gut.txt", b"caf\xe9.txt"])


def adresszeile(win):
    d = ordner("adresse", ["a.txt"])
    oeffne(win, d)
    nr = win.navrow
    nr.focus_address()
    nr.entry.set_text("/usr/sh")
    with open(os.path.join(d, "download.part"), "w") as fh:
        fh.write("x" * 5000)
    spin(0.8)
    check("Eingabe überlebt Änderungen im Ordner", (nr.is_editing(), nr.entry.get_text()), (True, "/usr/sh"))
    nr.entry.set_text("/gibt/es/nicht")
    spin(0.3)
    check("Vervollständigung in fehlendem Ordner", (nr.is_editing(), len(nr._compl_store)), (True, 0))
    win.new_tab(places.uri_for_path(d), select=True)
    spin(0.5)
    check("Tabwechsel beendet die Eingabe (gleicher Ort)", nr.is_editing(), False)
    nr.focus_address()
    oeffne(win, T)
    check("Ortswechsel beendet die Eingabe", nr.is_editing(), False)
    check("Brotkrumen zeigen den neuen Ort", nr._crumbs[-1][1], places.uri_for_path(T))
    win.close_tab(win.current)
    spin(0.3)


def taste(win, keyval, state=0):
    ev = Gdk.Event.new(Gdk.EventType.KEY_PRESS)
    ev.window, ev.keyval, ev.state, ev.send_event = win.get_window(), keyval, Gdk.ModifierType(state), True
    win._on_key(win, ev.key if hasattr(ev, "key") else ev)
    spin(0.2)


def navigationsbereich(win):
    d = ordner("nav", ["a.txt"])
    os.makedirs(os.path.join(d, "Kunde B"))
    oeffne(win, os.path.join(d, "Kunde B"))
    fv = oeffne(win, d)
    check("Ordner markiert, aus dem man kommt", [g.get_basename() for g in fv.get_selected()], ["Kunde B"])
    win.navpane.tree.grab_focus()
    geloescht.clear()
    taste(win, Gdk.KEY_Delete)
    taste(win, Gdk.KEY_F2)
    taste(win, Gdk.KEY_x, Gdk.ModifierType.CONTROL_MASK)
    check("Entf/F2 im Navigationsbereich", (geloescht, fv._renaming), ([], None))
    check("nichts ausgeschnitten", len(fileops.cut_uris()), 0)
    fv.focus_view()
    taste(win, Gdk.KEY_Delete)
    check("Entf in der Dateiliste", geloescht, [["Kunde B"]])
    win.navpane.tree.grab_focus()
    geloescht.clear()
    taste(win, Gdk.KEY_a, Gdk.ModifierType.CONTROL_MASK)
    taste(win, Gdk.KEY_Delete)
    check("Strg+A, dann Entf", [sorted(x) for x in geloescht], [["Kunde B", "a.txt"]])


def viele_oeffnen(win):
    d = ordner("viele", [f"{i:02d}.txt" for i in range(20)])
    fv = oeffne(win, d)
    offen, fragen, frage = [], [], fileops.ask_yes_no
    fv._launch = lambda gf, _i=None: offen.append(gf)
    antwort = [False]
    fileops.ask_yes_no = lambda *a, **_k: fragen.append(a[2]) or antwort[0]
    fv.select_all()
    fv.open_selected()
    check("20 Dateien: Rückfrage, Nein", (len(fragen), len(offen)), (1, 0))
    antwort[0] = True
    fv.open_selected()
    check("20 Dateien: Ja", len(offen), 20)
    fv._select_keys(fv._rows[:3])
    fv.open_selected()
    check("3 Dateien ohne Rückfrage", (len(fragen), len(offen)), (2, 23))
    fileops.ask_yes_no = frage
    del fv._launch


def vorschau_speicher(_win):
    alt, folderview.THUMB_BYTES = folderview.THUMB_BYTES, 1_000_000
    mach, folderview._make_thumbnail = folderview._make_thumbnail, lambda _job: (
        GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, True, 8, 256, 256))
    lader = folderview._ThumbLoader(lambda *_a: False)
    for i in range(20):
        lader.want([((i, 256, 0), {})])
        spin(0.03)
    check("Vorschaubilder: Speicher begrenzt",
          (len(lader.cache), lader._bytes == sum(n for _p, n in lader.cache.values())), (3, True))
    check("Vorschaubilder: neueste bleiben", [k[0] for k in lader.cache], [17, 18, 19])
    lader.stop()
    folderview.THUMB_BYTES, folderview._make_thumbnail = alt, mach


TESTS = [grosser_ordner, nur_online, detailbereich, langsames_laufwerk, langsam_anlegen, eigenschaften,
         adresszeile, navigationsbereich, viele_oeffnen, vorschau_speicher]


class App(FileFensterApp):
    def do_activate(self):
        self._ensure_theme()
        from filefenster.window import ExplorerWindow
        win = ExplorerWindow(self, places.uri_for_path(ordner("start", ["a.txt"])))
        win.resize(1200, 800)
        win.present()

        def los():
            global total
            for t in TESTS:
                try:
                    t(win)
                except Exception:
                    import traceback
                    traceback.print_exc()
                    total += 1
            self.quit()
            return False
        GLib.timeout_add(1000, los)


App().run([sys.argv[0]])
shutil.rmtree(T, ignore_errors=True)
print(f"{ok}/{total} OK", flush=True)
sys.exit(0 if ok == total else 1)
