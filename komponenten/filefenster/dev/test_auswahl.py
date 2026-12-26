"""Auswahl nach Änderungen im Ordner: Es darf nie etwas markiert sein (und damit von
Entf, Ausschneiden … getroffen werden), was der Nutzer nicht selbst markiert hat.
Alle Ansichten, mit und ohne Gruppen, offenes Kontextmenü, Umbenennen, Neuladen –
nur auf dem Test-Bildschirm:

    python3 dev/testbildschirm.py :99 &
    DISPLAY=:99 FILEFENSTER_CONFIG_DIR=<scratch>/cfg python3 dev/test_auswahl.py OUTDIR

Dauert rund zehn Minuten; einzelne Teile (parallel, je mit eigenem OUTDIR und eigener
Konfiguration): … test_auswahl.py OUTDIR kurz | details | list | medium | …

Gelöscht wird nichts (fileops.delete ist ersetzt); Dateien nur in OUTDIR/auswahl.
"""
import os
import shutil
import sys
import time

if os.environ.get("DISPLAY") in (None, "", ":0", ":0.0"):
    sys.exit("Nur auf dem Test-Bildschirm starten (DISPLAY=:99)")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import gi  # noqa: E402
gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402

from filefenster import fileops, theme  # noqa: E402
from filefenster.config import get_config  # noqa: E402
from filefenster.folderview import VIEW_MODES, FolderView  # noqa: E402
from filefenster.host import FakeHost  # noqa: E402

T = os.path.join(os.path.abspath(sys.argv[1]), "auswahl")
ok = total = 0
geloescht = []
fileops.delete = lambda files, **_k: geloescht.append(sorted(f.get_basename() for f in files))


class Host(FakeHost):
    def _rec(self, *_a):
        pass


def check(name, ist, soll):
    global ok, total
    total += 1
    ok += ist == soll
    if ist != soll:
        print(f"FAIL {name}: {ist} statt {soll}", flush=True)


def spin(sec):
    end = time.monotonic() + sec
    while time.monotonic() < end:
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        time.sleep(0.004)


def ordner(namen="ABCDE"):
    shutil.rmtree(T, ignore_errors=True)
    os.makedirs(T)
    for i, n in enumerate(namen):
        p = os.path.join(T, f"{n}.txt")
        with open(p, "w") as fh:
            fh.write("x" * (i + 1) * 3000)
        os.utime(p, (1e9 + i * 86400,) * 2)


def pfad(n):
    return os.path.join(T, n + ".txt")


def key(n):
    return Gio.File.new_for_path(pfad(n)).get_uri()


def markiert(fv):
    return "".join(sorted(f.get_basename()[:-4] for f in fv.get_selected()))


def ansicht(mode="details", gruppe=None, sort="name"):
    cfg = get_config()
    uri = Gio.File.new_for_path(T).get_uri()
    cfg.set("view_mode", mode)
    cfg.set("folder_views", {})
    cfg.set("folder_sort", {uri: [sort, True]})
    cfg.set("folder_group", {uri: [gruppe, True]} if gruppe else {})
    win = Gtk.Window()
    win.set_default_size(900, 500)
    fv = FolderView(Host(window=win))
    win.add(fv)
    win.show_all()
    fv.load(uri)
    spin(0.35)
    fv.focus_view()
    return win, fv


def waehle(fv, namen):
    fv._select_keys([key(n) for n in namen], cursor_key=key(namen[0]))
    spin(0.05)


def modelle(modi):
    """Datei verschwindet / wandert / wird ersetzt – in jeder Ansicht."""
    for mode in modi:
        for gruppe in (None, "size"):
            for sort in ("name", "size"):
                for sel in ("B", "BD", "E", "ABCDE"):
                    for fall in ("weg", "waechst", "ersetzt", "umbenannt", "neu"):
                        ordner()
                        win, fv = ansicht(mode, gruppe, sort)
                        waehle(fv, sel)
                        ziel, soll = sel[0], sel
                        if fall == "weg":
                            os.unlink(pfad(ziel))
                            soll = sel[1:]
                        elif fall == "waechst":
                            with open(pfad(ziel), "a") as fh:
                                fh.write("x" * 90000)
                        elif fall == "ersetzt":     # Speichern über eine temporäre Datei
                            with open(pfad("tmp"), "w") as fh:
                                fh.write("y" * 50000)
                            os.rename(pfad("tmp"), pfad(ziel))
                        elif fall == "umbenannt":
                            os.rename(pfad(ziel), pfad("Z"))
                            soll = sel[1:]
                        else:
                            with open(pfad("AA"), "w") as fh:
                                fh.write("z" * 100)
                        spin(0.42)
                        check(f"{mode}/{gruppe}/{sort} {sel} {fall}", markiert(fv), soll)
                        win.destroy()
                        spin(0.02)


def eigenes_loeschen():
    ordner()
    win, fv = ansicht()
    waehle(fv, "B")
    os.unlink(pfad("B"))
    fv._after_delete([Gio.File.new_for_path(pfad("B"))])
    spin(0.4)
    check("nach eigenem Löschen", markiert(fv), "")
    geloescht.clear()
    fv.delete()
    check("zweites Entf", geloescht, [])
    win.destroy()


def kontextmenue():
    """Datei verschwindet bei offenem Menü; Befehle gelten nur den Dateien des Menüs."""
    for mode in ("details", "medium"):
        for sel, weg, danach, soll in (("B", "B", None, []), ("BD", "B", None, [["D.txt"]]),
                                       ("B", None, "D", [["B.txt"]])):
            ordner()
            win, fv = ansicht(mode)
            waehle(fv, sel)
            menues = []
            fv._popup = lambda m, _e, menues=menues: menues.append(m)
            fv._popup_item_menu(None)
            if weg:
                os.unlink(pfad(weg))
            if danach:
                waehle(fv, danach)
            spin(0.45)
            geloescht.clear()
            knopf = [c for c in menues[0].menu.get_children() if c.get_tooltip_text() == "Löschen"][0]
            knopf.activate()
            spin(0.05)
            check(f"Menü {mode} {sel} weg={weg} danach={danach}", geloescht, soll)
            win.destroy()
    zurueck = []
    fileops_restore, fileops.restore = fileops.restore, lambda files, **_k: zurueck.append(files)
    ordner()
    win, fv = ansicht()
    fv.restore_selected_or_all([key("weg")])
    check("Wiederherstellen aus dem Elementmenü nie alles", zurueck, [])
    fileops.restore = fileops_restore
    win.destroy()


def umbenennen():
    for mode in ("details", "medium", "list"):
        # Klick auf D beendet das Umbenennen von B: D bleibt markiert
        ordner()
        win, fv = ansicht(mode)
        waehle(fv, "B")
        fv.begin_rename()
        spin(0.1)
        check(f"Umbenennen {mode} läuft", bool(fv._renaming), True)
        os.unlink(pfad("A"))                    # währenddessen ändert sich der Ordner
        spin(0.4)
        fv._rename_entry.set_text("X.txt")
        fv._on_rename_canceled(None)            # Fokusverlust
        waehle(fv, "D")
        spin(0.8)
        check(f"Umbenennen {mode}, dann D geklickt", (markiert(fv), os.path.exists(pfad("X"))),
              ("D", True))
        # Eingabe: die umbenannte Datei bleibt markiert
        waehle(fv, "D")
        fv._commit_rename(key("D"), "Y.txt")
        spin(0.5)
        check(f"Umbenennen {mode} mit Eingabe", markiert(fv), "Y")
        # die Datei verschwindet, während man sie umbenennt
        waehle(fv, "C")
        fv.begin_rename()
        spin(0.1)
        os.unlink(pfad("C"))
        spin(0.4)
        fv._cancel_rename()
        spin(0.8)
        check(f"Umbenennen {mode}, Datei weg", markiert(fv), "")
        win.destroy()
    # F2 und Eingabe ohne Änderung: Leerzeichen am Rand bleiben
    ordner(["rand "])
    p = os.path.join(T, "ende ")
    os.rename(pfad("rand "), p)
    win, fv = ansicht()
    fv._commit_rename(Gio.File.new_for_path(p).get_uri(), "ende ")
    check("F2 ohne Änderung", os.listdir(T), ["ende "])
    win.destroy()


def laden():
    ordner()
    win, fv = ansicht()
    waehle(fv, "B")
    fv.reload()
    waehle(fv, "D")             # während des Neuladens etwas anderes markiert
    spin(0.4)
    check("Neuladen", markiert(fv), "D")
    waehle(fv, "B")
    fv._after_paste([Gio.File.new_for_path(pfad("E"))], fv._selected_keys())
    spin(0.1)
    check("Einfügen markiert das Eingefügte", markiert(fv), "E")
    waehle(fv, "D")
    fv._after_paste([Gio.File.new_for_path(pfad("A"))], [key("B")])
    spin(0.1)
    check("Einfügen, inzwischen D markiert", markiert(fv), "D")
    fv.reload()
    fv.reveal([key("C")])
    spin(0.4)
    check("Im Ordner anzeigen während des Neuladens", markiert(fv), "C")
    win.destroy()


def bildlauf():
    """Die markierte Datei wandert ans Ende: Ansicht bleibt stehen."""
    ordner([f"{i:04d}" for i in range(600)])
    for i in range(600):
        with open(pfad(f"{i:04d}"), "w") as fh:
            fh.write("x" * (i + 1))
    win, fv = ansicht(sort="size")
    waehle(fv, ["0005"])
    adj = fv._scroll_adj()
    vorher = adj.get_value()
    with open(pfad("0005"), "a") as fh:
        fh.write("x" * 5000)
    spin(0.8)
    check("Bildlauf", (markiert(fv), abs(adj.get_value() - vorher) < 40), ("0005", True))
    win.destroy()


theme.setup()
teile = sys.argv[2:] or ["kurz", *VIEW_MODES]
if "kurz" in teile:
    for teil in (eigenes_loeschen, kontextmenue, umbenennen, laden, bildlauf):
        teil()
modelle([m for m in VIEW_MODES if m in teile])
print(f"{ok}/{total} OK", flush=True)
shutil.rmtree(T, ignore_errors=True)
sys.exit(0 if ok == total else 1)
