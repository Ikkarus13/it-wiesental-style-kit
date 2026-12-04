#!/usr/bin/env python3
"""Hängende FUSE-/Netzlaufwerke (z. B. OneDrive) dürfen das Menü nicht einfrieren.

    dev/test_fremdlaufwerk.py

Baut im Scratch-Ordner ein Schein-Home mit Verknüpfungen wie bei Sascha
(~/Dokumente → ~/OneDrive - … → Einhängepunkt) und einem „Laufwerk“, das jede
Abfrage mit einem Fehler quittiert. Braucht kein DISPLAY.
"""
import os
import sys
import tempfile
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
from gi.repository import GLib  # noqa: E402

from startklar import files  # noqa: E402

fails = 0


def check(name, cond):
    global fails
    print(("ok   " if cond else "FEHL ") + name)
    fails += 0 if cond else 1


base = tempfile.mkdtemp(prefix="sk-fremd-", dir=os.environ.get("STARTKLAR_SCRATCH"))
home = os.path.join(base, "home")
mnt = os.path.join(base, "mnt", "business")          # gilt als FUSE-Einhängepunkt
os.makedirs(os.path.join(mnt, "Dokumente"))
os.makedirs(home)
os.symlink(mnt, os.path.join(home, "OneDrive - Firma"))                    # absolut
os.symlink("OneDrive - Firma/Dokumente", os.path.join(home, "Dokumente"))  # relativ
os.symlink(os.path.join(home, "schleife-b"), os.path.join(home, "schleife-a"))
os.symlink(os.path.join(home, "schleife-a"), os.path.join(home, "schleife-b"))
local = os.path.join(home, "lokal.txt")
open(local, "w").write("x")
os.makedirs(os.path.join(home, "Ordner"))
MOUNTS = {mnt}

# Jede Abfrage AUF dem Schein-Laufwerk zählt als Fehler (dort würde es hängen)
touched = []
_lstat, _exists, _isdir, _stat = os.lstat, os.path.exists, os.path.isdir, os.stat


def guard(fn):
    def wrapped(p, *a, **k):
        if files._under(os.path.abspath(str(p)), MOUNTS):
            touched.append(str(p))
            raise OSError(5, "Laufwerk hängt (Test)")
        return fn(p, *a, **k)
    return wrapped


os.lstat, os.path.exists, os.path.isdir, os.stat = map(guard, (_lstat, _exists, _isdir, _stat))

# 1. is_foreign
doc = os.path.join(home, "Dokumente", "Bericht.docx")
check("über zwei Verknüpfungen als OneDrive erkannt", files.is_foreign(doc, MOUNTS))
check("direkt auf dem Laufwerk erkannt",
      files.is_foreign(os.path.join(mnt, "a.txt"), MOUNTS))
check("Verknüpfung selbst erkannt", files.is_foreign(os.path.join(home, "OneDrive - Firma"), MOUNTS))
check("lokale Datei nicht fremd", not files.is_foreign(local, MOUNTS))
check("fehlende lokale Datei nicht fremd",
      not files.is_foreign(os.path.join(home, "fehlt.txt"), MOUNTS))
t0 = time.monotonic()
check("Verknüpfungsschleife endet", not files.is_foreign(
    os.path.join(home, "schleife-a", "x"), MOUNTS) and time.monotonic() - t0 < 1)
check("Laufwerk dabei nie abgefragt", not touched)

# 2. check_recent: OneDrive-Einträge übernehmen statt prüfen, fehlende lokale weg
uri = lambda p: GLib.filename_to_uri(p, None)  # noqa: E731
raw = [(uri(doc), "application/msword", "Bericht.docx", 300),
       (uri(local), "text/plain", "lokal.txt", 200),
       (uri(os.path.join(home, "weg.txt")), "text/plain", "weg.txt", 150),
       (uri(os.path.join(home, "Ordner")), "", "Ordner", 100)]
touched.clear()
res = files.check_recent(raw, 60, MOUNTS)
names = [r.name for r in res]
check("OneDrive-Datei bleibt in der Liste", "Bericht.docx" in names)
check("lokale Datei bleibt", "lokal.txt" in names)
check("gelöschte lokale Datei fällt weg", "weg.txt" not in names)
check("lokaler Ordner als Ordner erkannt", any(r.name == "Ordner" and r.is_dir for r in res))
check("Laufwerk beim Prüfen nie abgefragt", not touched)

# 3. RecentFiles: Prüfung im Hintergrund, Oberfläche bleibt frei
gate = threading.Event()
real_check = files.check_recent


def slow_check(raw, limit=60, mounts=None):
    gate.wait(10)                      # wie ein hängendes Laufwerk
    return real_check(raw, limit, MOUNTS)


files._read_recent_raw = lambda: raw
files.check_recent = slow_check
rf = files.RecentFiles(60)
updates = []
rf.connect_updated(lambda: updates.append(len(rf.items)))
t0 = time.monotonic()
rf.refresh()
rf.refresh()                           # zweiter Aufruf während der erste hängt
took = time.monotonic() - t0
check(f"refresh kehrt sofort zurück ({took * 1000:.0f} ms)", took < 0.2)
check("solange: alte (leere) Liste sofort lesbar", rf.get() == [])
check("kein zweiter Thread, solange einer hängt",
      sum(t.name == "startklar-recent" for t in threading.enumerate()) == 1)
loop = GLib.MainLoop()
GLib.timeout_add(300, lambda: (gate.set(), False)[1])
GLib.timeout_add(3000, loop.quit)
GLib.timeout_add(50, lambda: (loop.quit() if len(updates) >= 1 and not rf._running else True))
loop.run()
check("nach dem Hängen kommt die neue Liste an", updates and rf.ready and len(rf.items) == 3)

os.lstat, os.path.exists, os.path.isdir, os.stat = _lstat, _exists, _isdir, _stat
import shutil  # noqa: E402
shutil.rmtree(base, ignore_errors=True)
print("Fehler:", fails)
sys.exit(1 if fails else 0)
