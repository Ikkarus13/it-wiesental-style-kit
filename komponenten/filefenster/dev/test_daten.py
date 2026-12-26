#!/usr/bin/env python3
"""Regressionstests rund um Datenverlust: Ersetzen, Verschieben, Rückgängig,
ZIP, Papierkorb-Namen, Laufwerke. Läuft ohne Bildschirm (mit DISPLAY=:99 auch
die Knöpfe der Rückfrage) und öffnet nichts:

    FILEFENSTER_CONFIG_DIR=<scratch>/cfg python3 dev/test_daten.py

Arbeitet nur in einem Temp-Ordner und in /dev/shm (anderes Dateisystem).
"""
import errno
import io
import os
import resource
import shutil
import signal
import stat
import sys
import tarfile
import tempfile
import threading
import time
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import gi  # noqa: E402
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gio, GLib  # noqa: E402

from filefenster import archive, fileops, places, undo  # noqa: E402

F = Gio.File.new_for_path
T = tempfile.mkdtemp(prefix="filefenster-daten-")
X = tempfile.mkdtemp(prefix="filefenster-daten-", dir="/dev/shm")    # anderes Dateisystem
ok = fail = 0


def check(name, cond, extra=""):
    global ok, fail
    ok, fail = (ok + 1, fail) if cond else (ok, fail + 1)
    print("OK  " if cond else "FAIL", name, "" if cond else extra, flush=True)


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data if isinstance(data, bytes) else data.encode())
    return path


def read(path):
    try:
        with open(path, "rb") as fh:
            return fh.read()
    except OSError:
        return None


def transfer(srcs, dest, move=False, answer="replace", targets=None, before=None):
    """TransferJob im selben Thread, Rückfragen automatisch beantwortet."""
    job = fileops.TransferJob([F(s) for s in srcs], F(dest) if dest else None, move,
                              targets=[F(t) for t in targets] if targets else None)
    job.asked = 0

    def ask(*_a):
        job.asked += 1
        return answer, False
    job._ask = ask
    job._finish = lambda: False
    if before:
        before(job)
    job.run()
    return job


def parts(folder):
    return [n for n in os.listdir(folder) if n.endswith(".part")]


# ======================================================================
# Ersetzen: das Ziel ist immer entweder ganz alt oder ganz neu
# ======================================================================
def test_ersetzen():
    big = write(f"{X}/q/big", b"N" * (30 << 20))
    os.chmod(big, 0o640)
    os.utime(big, (1_600_000_000, 1_600_000_000))
    signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
    for move in (False, True):
        d = f"{T}/voll{move}"
        write(f"{d}/big", "ALT")
        soft, hard = resource.getrlimit(resource.RLIMIT_FSIZE)
        resource.setrlimit(resource.RLIMIT_FSIZE, (10 << 20, hard))   # wie „Platte voll“
        try:
            j = transfer([big], d, move)
        finally:
            resource.setrlimit(resource.RLIMIT_FSIZE, (soft, hard))
        check(f"Schreibfehler beim Ersetzen: altes Ziel bleibt (verschieben={move})",
              read(f"{d}/big") == b"ALT" and len(j.errors) == 1 and os.path.exists(big), j.errors)
        check(f"… keine Hilfsdatei übrig (verschieben={move})", not parts(d), os.listdir(d))

    d = f"{T}/abbruch"
    write(f"{d}/big", "ALT")

    def cancel_soon(job):
        real = job._replace_file

        def go(src, dst, cb):
            return real(src, dst, lambda c, t, *a: (job.cancel(), cb(c, t)))
        job._replace_file = go
    j = transfer([big], d, before=cancel_soon)
    check("Abbruch beim Ersetzen: altes Ziel bleibt, nichts übrig",
          j.is_cancelled() and read(f"{d}/big") == b"ALT" and os.listdir(d) == ["big"], os.listdir(d))

    d = f"{T}/gut"
    fremd = write(f"{d}/fremd", "FREMD")
    os.symlink("fremd", f"{d}/big")
    j = transfer([big], d, True)
    st = os.lstat(f"{d}/big")
    check("Ersetzen eines Symlinks: ersetzt den Link, nie sein Ziel",
          stat.S_ISREG(st.st_mode) and read(fremd) == b"FREMD" and not os.path.exists(big), j.errors)
    check("Rechte und Zeitstempel der Quelle übernommen",
          stat.S_IMODE(st.st_mode) == 0o640 and int(st.st_mtime) == 1_600_000_000, oct(st.st_mode))
    check("keine Hilfsdatei nach Erfolg", sorted(os.listdir(d)) == ["big", "fremd"], os.listdir(d))

    os.symlink("irgendwo", f"{X}/q/link")
    write(f"{d}/link", "ALT")
    transfer([f"{X}/q/link"], d)
    check("Symlink ersetzt Datei", os.path.islink(f"{d}/link") and not parts(d))

    # Netzorte: Umbenennen kann scheitern
    class Tmp:
        def __init__(self, g, code, remove=None):
            self.g, self.code, self.remove = g, code, remove

        def __getattr__(self, name):
            return getattr(self.g, name)

        def move(self, *_a):
            if self.remove:
                os.unlink(self.remove)
            raise fileops._io_error(self.code, "geht nicht")
    real_part = fileops._part_child
    for code, remove, want in ((Gio.IOErrorEnum.NOT_SUPPORTED, False, "neu"),
                               (Gio.IOErrorEnum.FAILED, False, "alt"),
                               (Gio.IOErrorEnum.FAILED, True, "part")):
        d = f"{T}/netz{int(code)}{remove}"
        src, dst = write(f"{X}/q/n.txt", "neu"), write(f"{d}/n.txt", "alt")

        class Src:      # copy() braucht das echte Gio.File der Hilfsdatei
            def __init__(self, g):
                self.g = g

            def __getattr__(self, name):
                return getattr(self.g, name)

            def copy(self, target, *a):
                return self.g.copy(getattr(target, "g", target), *a)
        fileops._part_child = lambda f, n, c=code, r=remove, p=dst: Tmp(real_part(f, n), c, p if r else None)
        job = fileops.TransferJob([], F(d))
        err = None
        try:
            job._replace_file(Src(F(src)), F(dst), lambda *_a: None)
        except GLib.Error as exc:
            err = exc.message
        finally:
            fileops._part_child = real_part
        if want == "part":
            p = parts(d)
            check("Server hat das Ziel schon entfernt: neue Datei bleibt und wird genannt",
                  len(p) == 1 and read(f"{d}/{p[0]}") == b"neu" and p[0] in (err or ""), (p, err))
        else:
            check(f"Umbenennen scheitert ({code.value_nick}): Inhalt „{want}“, nichts übrig",
                  read(dst) == want.encode() and not parts(d) and bool(err) == (want == "alt"), err)


def test_handy():
    """MTP: Verschieben geht nicht, Umbenennen im Ordner vielleicht."""
    real_part = fileops._part_child

    class Phone:
        def __init__(self, g, renames):
            self.g, self.renames = g, renames

        def __getattr__(self, name):
            return getattr(self.g, name)

        def move(self, *_a):
            raise fileops._io_error(Gio.IOErrorEnum.NOT_SUPPORTED, "geht nicht")

        def set_display_name(self, name, cancellable):
            if not self.renames:
                raise fileops._io_error(Gio.IOErrorEnum.FAILED, "geht nicht")
            return Phone(self.g.set_display_name(name, cancellable), self.renames - 1)
    for renames, copies, want in ((2, 1, b"neu"), (0, 2, b"neu"), (1, 1, None)):
        d = f"{T}/handy{renames}"
        src, dst = write(f"{X}/handy/n.txt", "neu"), write(f"{d}/n.txt", "alt")
        seen = []       # je Kopie: Stand des Ziels davor

        class Src:
            def __getattr__(self, name):
                return getattr(F(src), name)

            def copy(self, target, *a):
                seen.append(read(dst))
                return F(src).copy(getattr(target, "g", target), *a)
        fileops._part_child = lambda f, n, r=renames: Phone(real_part(f, n), r)
        err = ""
        try:
            fileops.TransferJob([], F(d))._replace_file(Src(), F(dst), lambda *_a: None)
        except GLib.Error as exc:
            err = exc.message
        finally:
            fileops._part_child = real_part
        p = parts(d)
        good = seen == [b"alt"] * copies and read(dst) == want
        if want is None:        # Ziel weg, Umbenennen scheitert: die Kopie bleibt und wird genannt
            good = good and len(p) == 1 and read(f"{d}/{p[0]}") == b"neu" and p[0] in err
        else:
            good = good and not p and not err
        check(f"Handy: {renames} Umbenennungen möglich", good, (seen, read(dst), p, err))


def test_hilfsname():
    names = ["x" + "ä" * 65 + ".txt", "ä" * 120, "€" * 85, "😀" * 60, "a" * 255, "kurz.txt",
             os.fsdecode(b"alt\xe4.txt")]
    out = [fileops.part_name(n) for n in names]
    check("Hilfsdatei: gültiges UTF-8, höchstens 143 Bytes",
          all(len(o.encode("utf-8")) <= 143 for o in out) and out[5].startswith(".kurz.txt."), out)
    d = f"{T}/lang"
    for n in names[1:]:
        write(f"{X}/lang/{n}", "neu")
        write(f"{d}/{n}", "alt")
    j = transfer([f"{X}/lang/{n}" for n in os.listdir(f"{X}/lang")], d)
    check("lange Namen mit Umlaut ersetzen", not j.errors and not parts(d)
          and all(read(f"{d}/{n}") == b"neu" for n in os.listdir(d)), j.errors)


def test_fremde_datei():
    """Scheitert das Kopieren, bevor GIO das Ziel anlegt, gehört das Ziel jemand anderem."""
    src, z = write(f"{X}/fremd/a", "neu"), f"{T}/fremd2"
    os.makedirs(z)
    real = fileops.TransferJob._copy_file

    def late(self, s, info, dst, overwrite):
        write(dst.get_path(), "anderes Programm")
        if self.stop:
            self.cancel()
        return real(self, s, info, dst, overwrite)
    fileops.TransferJob._copy_file = late
    try:
        for stop, mode in ((False, 0), (True, 0o644), (False, 0o644)):
            os.chmod(src, mode)
            j = transfer([src], z, before=lambda job, s=stop: setattr(job, "stop", s))
            check(f"fremde Datei am Ziel bleibt (abgebrochen={stop}, lesbar={bool(mode)})",
                  read(f"{z}/a") == b"anderes Programm" and (stop or len(j.errors) == 1), j.errors)
            os.unlink(f"{z}/a")
    finally:
        fileops.TransferJob._copy_file = real
    os.mkfifo(f"{X}/fremd/rohr")
    t = threading.Thread(target=lambda: transfer([f"{X}/fremd/rohr"], z), daemon=True)
    t.start()
    t.join(5)
    check("FIFO kopieren hängt nicht", not t.is_alive())


def test_geaendert():
    """Verschieben auf ein anderes Dateisystem, während jemand die Quelle speichert."""
    real = fileops.TransferJob._copy_file
    for when in ("vorher", "danach"):
        q, z = f"{X}/g{when}", f"{T}/g{when}"
        write(f"{q}/o/a", "alt")
        write(f"{q}/o/b", "b")
        write(f"{q}/c", "alt")
        os.makedirs(z)

        def edited(self, src, info, dst, overwrite, when=when):
            mine = src.get_basename() in "ac"
            if mine and when == "vorher":
                write(src.get_path(), "gespeichert")
            real(self, src, info, dst, overwrite)
            if mine and when == "danach":
                write(src.get_path(), "gespeichert")
        fileops.TransferJob._copy_file = edited
        try:
            j = transfer([f"{q}/o", f"{q}/c"], z, True)
        finally:
            fileops.TransferJob._copy_file = real
        check(f"Quelle {when} geändert: der neue Stand geht nie verloren",
              read(f"{q}/o/a") == read(f"{q}/c") == b"gespeichert" and not os.path.exists(f"{q}/o/b")
              and read(f"{z}/o/b") == b"b" and len(j.errors) == 2, (tree(q), tree(z), j.errors))
        check("… nicht als verschoben gemerkt", j.fixed
              and [a.get_basename() for a, _b in j.pairs] == ["o"], j.pairs)


def test_geaendert_genau():
    """Änderung in derselben Sekunde bei gleicher Grösse; gekürzte Zeiten sind keine."""
    p = write(f"{T}/genau", "alt")
    sec, info = 1_700_000_000 * 10**9, None

    def same(ns):
        os.utime(p, ns=(ns, ns))
        return fileops._unchanged(F(p), info)
    os.utime(p, ns=(sec + 123_456_000, sec + 123_456_000))
    info = F(p).query_info(fileops.SCAN_ATTRS, fileops.NOFOLLOW, None)
    check("Zeitstempel: Änderung in derselben Sekunde erkannt", not same(sec + 623_456_000))
    check("Zeitstempel: unverändert oder nur gekürzt (rclone)",
          same(sec + 123_456_000) and same(sec + 123_000_000) and same(sec))
    real = fileops.TransferJob._copy_file

    def edited(self, src, info, dst, overwrite):
        real(self, src, info, dst, overwrite)
        write(src.get_path(), "NEU")
        os.utime(src.get_path(), ns=(sec + 623_456_000,) * 2)
    q = write(f"{X}/genau/q", "alt")
    os.utime(q, ns=(sec + 123_456_000,) * 2)
    os.makedirs(f"{T}/genau-z")
    fileops.TransferJob._copy_file = edited
    try:
        j = transfer([q], f"{T}/genau-z", True)
    finally:
        fileops.TransferJob._copy_file = real
    check("… beim Verschieben bleibt der neue Stand", read(q) == b"NEU" and len(j.errors) == 1, j.errors)


# ======================================================================
# Quelle und Ziel sind dieselbe Datei
# ======================================================================
def test_selbe_datei():
    a = write(f"{T}/echt/d.txt", "wichtig")
    write(f"{T}/echt/ord/x", "1")
    os.makedirs(f"{T}/echt/ord/leer")
    os.symlink("echt", f"{T}/anders")
    for move in (False, True):
        j = transfer([a, f"{T}/echt/ord"], f"{T}/anders", move)
        check(f"dieselbe Datei über einen anderen Pfad bleibt (verschieben={move})",
              read(a) == b"wichtig" and os.path.isdir(f"{T}/echt/ord/leer") and len(j.errors) == 2
              and not j.asked, j.errors)

    # Netzort unter zwei Namen: keine Kennung, Umbenennen nicht möglich
    real = fileops._same_id
    fileops._same_id = lambda *_a: False
    try:
        job = fileops.TransferJob([F(a)], F(f"{T}/anders"), True)
        info = F(a).query_info(fileops.SCAN_ATTRS, fileops.NOFOLLOW, None)
        try:
            job._copy_file(F(a), info, F(f"{T}/anders/d.txt"), True)
            msg = ""
        except GLib.Error as exc:
            msg = exc.message
        check("ohne Kennung (Netzort): an der Hilfsdatei erkannt",
              msg == fileops._SAME and read(a) == b"wichtig" and not parts(f"{T}/echt"), msg)
    finally:
        fileops._same_id = real


def test_link_auf_ziel():
    """Eine Verknüpfung ersetzt nie die Datei, auf die sie zeigt."""
    for move in (False, True):
        r = f"{T}/lz{move}"
        write(f"{r}/Dok/b.txt", "WICHTIG")
        write(f"{r}/Dok/kette.txt", "WICHTIG")
        write(f"{r}/Dok/rel.txt", "WICHTIG")
        write(f"{r}/Dok/ord/x", "WICHTIG")
        write(f"{r}/Dok/frei.txt", "alt")
        write(f"{r}/sonst.txt", "s")
        write(f"{r}/fern/zwei.txt", "WICHTIG")
        os.makedirs(f"{r}/Desk/tief")
        os.symlink(f"{r}/Desk", f"{r}/Dsk")
        os.symlink(f"{r}/Dok/b.txt", f"{r}/Desk/b.txt")
        os.symlink(f"{r}/Dok/kette.txt", f"{r}/Desk/tief/eins")
        os.symlink("tief/eins", f"{r}/Desk/kette.txt")
        os.symlink("../Dok/rel.txt", f"{r}/Desk/rel.txt")
        os.symlink("../Dok/ord", f"{r}/Desk/ord")
        os.symlink("../fern/zwei.txt", f"{r}/Dok/zwei.txt")       # Ziel ist selbst eine Verknüpfung
        os.symlink("../Dok/zwei.txt", f"{r}/Desk/zwei.txt")
        os.symlink("../sonst.txt", f"{r}/Desk/frei.txt")
        names = ("b.txt", "kette.txt", "rel.txt", "ord", "zwei.txt")
        j = transfer([f"{r}/Dsk/{n}" for n in names + ("frei.txt",)], f"{r}/Dok", move)
        check(f"Verknüpfung auf ihr eigenes Ziel ersetzt es nie (verschieben={move})",
              all(read(f"{r}/Dok/{n}") == b"WICHTIG" for n in names if n != "ord")
              and read(f"{r}/Dok/ord/x") == b"WICHTIG"
              and [m for _n, m in j.errors] == [fileops._SAME] * 5
              and all(os.path.islink(f"{r}/Desk/{n}") for n in names), j.errors)
        check(f"andere Verknüpfungen ersetzen weiterhin (verschieben={move})",
              os.path.islink(f"{r}/Dok/frei.txt") and j.asked == 1, j.asked)


# ======================================================================
# Abfragefehler am Ziel, Namen
# ======================================================================
def test_ziel():
    q, z = write(f"{T}/i/q.txt", "quelle"), write(f"{T}/i/z/q.txt", "bestand")

    class Away:                 # Server antwortet gerade nicht
        def query_info(self, *_a):
            raise fileops._io_error(Gio.IOErrorEnum.TIMED_OUT, "Zeitüberschreitung")

    def away(job):
        real = job._resolve
        job._resolve = lambda src, info, _dst: real(src, info, Away())
    j = transfer([q], f"{T}/i/z", True, before=away)
    check("Abfragefehler am Ziel wird gemeldet, nichts angefasst",
          read(z) == b"bestand" and read(q) == b"quelle" and len(j.errors) == 1
          and "Zeit" in j.errors[0][1], j.errors)

    write(f"{T}/e/q/brief.2.txt", "papierkorb")
    write(f"{T}/e/z/brief.txt", "da")
    transfer([f"{T}/e/q/brief.2.txt"], None, True, "keep", [f"{T}/e/z/brief.txt"])
    check("„Beide behalten“ zählt vom Zielnamen aus",
          sorted(os.listdir(f"{T}/e/z")) == ["brief (2).txt", "brief.txt"], os.listdir(f"{T}/e/z"))


# ======================================================================
# Rückfrage: ein Klick beantwortet nur die angezeigte
# ======================================================================
def test_rueckfrage():
    for k in "12":
        write(f"{T}/d/q/{k}", "neu")
        write(f"{T}/d/z/{k}", "alt")
    j = fileops.TransferJob([F(f"{T}/d/q/1"), F(f"{T}/d/q/2")], F(f"{T}/d/z"))
    j._finish = lambda: False
    j.start()

    def wait(other=None):
        for _i in range(500):
            if j.conflict is not None and j.conflict is not other:
                return j.conflict
            time.sleep(0.01)
    first = wait()
    j.answer("replace", to=first)
    second = wait(first)
    j.answer("replace", to=first)       # zweiter Klick eines Doppelklicks
    time.sleep(0.1)
    check("Doppelklick beantwortet nicht die nächste Rückfrage", j.conflict is second)
    j.answer("skip", to=second)
    j.join(5)
    check("nur die bestätigte Datei ersetzt",
          read(f"{T}/d/z/1") == b"neu" and read(f"{T}/d/z/2") == b"alt")


def test_rueckfrage_fenster():
    """Die Knöpfe selbst (nur mit Bildschirm)."""
    from gi.repository import Gdk, Gtk
    if Gdk.Display.get_default() is None or os.environ.get("DISPLAY") in (":0", ":0.0"):
        print("--   übersprungen: kein Test-Bildschirm")
        return
    from filefenster import progress

    class Job(fileops._Job):
        kind = "copy"
        sources, dest = [F(f"{T}/d/q/1")], F(f"{T}/d/z")
        def __init__(self):
            super().__init__()
            self.got = []

        def answer(self, choice, for_all=False, to=None):
            self.got.append((choice, to["n"]))
            super().answer(choice, for_all, to)
    info = F(f"{T}/d/q/1").query_info(fileops.SCAN_ATTRS, fileops.NOFOLLOW, None)

    def req(n):
        return {"n": n, "sinfo": info, "dinfo": info, "can_replace": True,
                "event": threading.Event(), "answer": "skip", "all": False}
    win = progress.ProgressWindow()

    def spin(sec):
        end = time.monotonic() + sec
        while time.monotonic() < end:
            GLib.MainContext.default().iteration(False)
            time.sleep(0.005)
    job = Job()
    win.add_job(job, None)
    panel = win.panels[0]

    def click(panel=panel):        # wie ein Mausklick: ein gesperrter Knopf nimmt ihn nicht an
        b = [c for c in panel.conflict_box.get_children() if isinstance(c, Gtk.Button)
             and not isinstance(c, Gtk.CheckButton)][0]
        if b.is_sensitive():
            b.clicked()
    job.conflict = first = req(1)
    panel.update(False)
    click()
    job.conflict = req(2)
    click()                     # Takt noch nicht gelaufen: alte Knöpfe
    panel.update(False)
    click()                     # gerade erst gezeigt
    check("Fenster: Doppelklick trifft nur die gezeigte Rückfrage",
          job.got == [("replace", 1)] and first["event"].is_set()
          and not job.conflict["event"].is_set(), job.got)
    spin(1)
    check("Fenster kommt von selbst, ohne den Fokus zu nehmen", win.get_visible()
          and win.get_focus() is None and not win.get_focus_on_map(), win.get_focus())
    click()
    check("Fenster: danach geht der nächste Klick", job.got[1:] == [("replace", 2)], job.got)

    # Zwei Vorgänge: der erste endet, der zweite rutscht unter den Mauszeiger
    job.conflict = req(3)
    other = Job()
    win.add_job(other, None)
    below = win.panels[1]
    other.conflict = req(4)
    spin(1)
    click()
    win.remove_job(job)
    click(below)
    check("Fenster: Doppelklick trifft nicht den nachgerutschten Vorgang",
          job.got[2:] == [("replace", 3)] and not other.got, (job.got, other.got))
    spin(1)
    last = Job()
    win.add_job(last, None)
    last.conflict = req(5)
    spin(1)
    win.remove_job(other)       # von selbst fertig, ohne Klick zuvor
    click(win.panels[0])
    check("Fenster: auch nach dem Ende eines anderen Vorgangs kurz gesperrt", not last.got, last.got)
    spin(1)
    click(win.panels[0])
    check("Fenster: danach wieder bedienbar", last.got == [("replace", 5)], last.got)
    win.remove_job(last)
    win.destroy()


# ======================================================================
# Wechseldatenträger: Quellen erst löschen, wenn alles angekommen ist
# ======================================================================
def test_stick():
    real = fileops._sync_dir
    seen = []

    def run(name, sync, before=None):
        write(f"{X}/{name}/o/a", "1")
        write(f"{X}/{name}/o/u/b", "2")
        os.makedirs(f"{T}/{name}")
        fileops._sync_dir = sync

        def prep(job):
            job.flush_dir = f"{T}/{name}"
        return transfer([f"{X}/{name}/o"], f"{T}/{name}", True, before=prep)

    def good(_p):
        seen.append(os.path.exists(f"{X}/s1/o/u/b"))

    def bad(_p):
        raise OSError(5, "Eingabe-/Ausgabefehler")

    def edited(_p):
        write(f"{X}/s3/o/a", "inzwischen geändert")
    try:
        j = run("s1", good)
        check("Stick: Quelle beim Zurückschreiben noch da, danach weg",
              seen == [True] and not os.path.exists(f"{X}/s1/o") and not j.errors
              and read(f"{T}/s1/o/u/b") == b"2" and len(j.pairs) == 1, (seen, j.errors))
        j = run("s2", bad)
        check("Stick: Schreibfehler gemeldet, Quelle vollständig erhalten",
              read(f"{X}/s2/o/a") == b"1" and read(f"{X}/s2/o/u/b") == b"2"
              and len(j.errors) == 1 and not j.pairs, j.errors)
        j = run("s3", edited)
        check("Stick: inzwischen geänderte Quelle bleibt",
              read(f"{X}/s3/o/a") == b"inzwischen ge\xc3\xa4ndert" and len(j.errors) == 1, j.errors)
    finally:
        fileops._sync_dir = real
    try:
        fileops._sync_dir(T)
        check("syncfs auf echtem Ordner ohne Fehler", True)
    except OSError as exc:
        check("syncfs auf echtem Ordner ohne Fehler", False, exc)


# ======================================================================
# Rückgängig / Wiederholen
# ======================================================================
def tree(folder):
    return {os.path.relpath(os.path.join(a, f), folder): read(os.path.join(a, f)).decode()
            for a, _d, files in os.walk(folder) for f in files}


def test_rueckgaengig():
    answer, notes, trashed = ["replace"], [], []

    def start(job, _parent):        # ohne Fenster, erst nach der Rückgabe fertig
        job._ask = lambda *_a: (answer[0], False)
        job._finish = lambda: False
        job.run()
        GLib.idle_add(lambda: job._call_done() and False)
        return job

    def settle():
        while GLib.MainContext.default().iteration(False):
            pass

    def trash(files, parent=None, permanent=False, on_done=None, record=True):
        trashed.append([f.get_path() for f in files])
        on_done(list(files))
    old = (fileops._start, fileops.info_dialog, fileops.show_errors, fileops.delete)
    fileops._start = start
    fileops.info_dialog = lambda _p, title, text, secondary=None: notes.append(text)
    fileops.show_errors = lambda _p, title, errors: notes.append(title)
    try:
        r = f"{T}/r1"
        write(f"{r}/a/x", "meine")
        os.makedirs(f"{r}/b")
        fileops.transfer([F(f"{r}/a/x")], F(f"{r}/b"), move=True)
        settle()
        write(f"{r}/a/x", "FREMD")
        answer[0] = "keep"
        undo.undo()
        settle()
        check("Rückgängig mit „Beide behalten“", tree(r) == {"a/x": "FREMD", "a/x (2)": "meine"}, tree(r))
        undo.redo()
        settle()
        check("Wiederholen bewegt nur die eigene Datei",
              tree(r) == {"a/x": "FREMD", "b/x": "meine"}, tree(r))
        undo.undo()
        settle()
        check("… und wieder zurück", tree(r) == {"a/x": "FREMD", "a/x (2)": "meine"}, tree(r))

        undo.reset()
        r = f"{T}/r2"
        write(f"{r}/u/alt", "1")
        write(f"{r}/u/d", "o")
        write(f"{r}/q/d", "n")
        write(f"{r}/q/e", "e")
        fileops.rename(F(f"{r}/u/alt"), "neu")
        answer[0] = "replace"
        fileops.transfer([F(f"{r}/q/d"), F(f"{r}/q/e")], F(f"{r}/u"), move=True)
        settle()
        undo.undo()
        settle()
        check("gemischt: der umkehrbare Teil geht zurück",
              tree(r) == {"u/neu": "1", "u/d": "n", "q/e": "e"} and not notes, (tree(r), notes))
        undo.undo()
        settle()
        check("Ersetzen: Strg+Z meldet es, statt das Umbenennen davor zurückzunehmen",
              len(notes) == 1 and "u/neu" in tree(r), (notes, tree(r)))
        undo.undo()
        settle()
        check("danach geht der ältere Schritt", "u/alt" in tree(r), tree(r))

        undo.reset()
        notes.clear()
        r = f"{T}/r3"
        write(f"{r}/p/X/neu", "n")
        write(f"{r}/p/Y/y", "y")
        write(f"{r}/o/X/bestand", "b")
        done = []
        items = [(F(f"{r}/p/X"), f"{r}/o/X"), (F(f"{r}/p/Y"), f"{r}/o/Y")]

        class Item:         # Papierkorb-Eintrag mit ursprünglichem Ort
            def __init__(self, g, orig):
                self.g, self.orig = g, orig

            def query_info(self, *_a):
                return self

            def get_attribute_byte_string(self, _k):
                return self.orig
        ok_target, job_init = fileops._restore_target_ok, fileops.TransferJob.__init__
        fileops._restore_target_ok = lambda _i, orig: (True, orig)
        fileops.TransferJob.__init__ = lambda self, srcs, *a, **k: job_init(
            self, [getattr(s, "g", s) for s in srcs], *a, **k)
        try:
            fileops.restore([Item(*i) for i in items], on_done=done.append)
            settle()
        finally:
            fileops._restore_target_ok, fileops.TransferJob.__init__ = ok_target, job_init
        fileops.delete = trash
        undo.undo()
        settle()
        check("Wiederherstellen in vorhandenen Ordner: Rückgängig lässt den Bestand stehen",
              trashed == [[f"{r}/o/Y"]] and len(done) == 1, trashed)
        undo.undo()
        settle()
        check("… der zusammengeführte Teil wird gemeldet", len(notes) == 1 and len(trashed) == 1, notes)
    finally:
        (fileops._start, fileops.info_dialog, fileops.show_errors, fileops.delete) = old
        undo.reset()


# ======================================================================
# ZIP
# ======================================================================
def run_job(job):
    job._finish = lambda: False
    job.run()
    return job


def test_zip():
    write(f"{T}/z/doc.bin", os.urandom(5 << 20))
    write(f"{T}/z/ok.txt", "ok")
    j = archive.ZipJob([F(f"{T}/z/doc.bin"), F(f"{T}/z/ok.txt")], F(f"{T}/z/out.zip"), None)
    calls, real = [0], j._checkpoint

    def checkpoint():
        real()
        calls[0] += 1
        if calls[0] == 4:
            raise OSError(5, "Eingabe-/Ausgabefehler")
    j._checkpoint = checkpoint
    run_job(j)
    with zipfile.ZipFile(f"{T}/z/out.zip") as zf:
        check("Lesefehler beim Komprimieren: keine abgeschnittene Datei im ZIP",
              zf.namelist() == ["ok.txt"] and zf.testzip() is None and zf.read("ok.txt") == b"ok"
              and len(j.errors) == 1, (zf.namelist(), j.errors))

    write(f"{T}/l/o/ziel.txt", "inhalt")
    os.symlink("ziel.txt", f"{T}/l/o/link")
    os.makedirs(f"{T}/l/o/sub")
    os.symlink("../ziel.txt", f"{T}/l/o/sub/hoch")
    run_job(archive.ZipJob([F(f"{T}/l/o")], F(f"{T}/l/o.zip"), None))
    j = run_job(archive.ExtractJob(F(f"{T}/l/o.zip"), F(f"{T}/l/aus"), None))
    check("Verknüpfungen kommen als Verknüpfungen zurück",
          os.path.islink(f"{T}/l/aus/o/link") and read(f"{T}/l/aus/o/link") == b"inhalt"
          and read(f"{T}/l/aus/o/sub/hoch") == b"inhalt" and not j.errors, j.errors)

    secret = write(f"{T}/geheim", "GEHEIM")
    with zipfile.ZipFile(f"{T}/boese.zip", "w") as zf:
        for name, target in (("abs", secret), ("raus", "../geheim"), ("d", "."),
                             ("tief", "d/../../geheim"), ("d/u", "../../geheim"), ("leer", "")):
            zi = zipfile.ZipInfo(name)
            zi.create_system = 3
            zi.external_attr = (stat.S_IFLNK | 0o777) << 16
            zf.writestr(zi, target)
        zf.writestr("raus/geheim", "UEBERSCHRIEBEN")
        zf.writestr("gut.txt", "gut")
    j = run_job(archive.ExtractJob(F(f"{T}/boese.zip"), F(f"{T}/boese"), None))
    links = {n: os.readlink(f"{T}/boese/{n}") for n in os.listdir(f"{T}/boese")
             if os.path.islink(f"{T}/boese/{n}")}
    check("Verknüpfungen nach draussen werden nicht angelegt",
          links == {"d": "."} and read(secret) == b"GEHEIM" and read(f"{T}/boese/gut.txt") == b"gut",
          (links, j.errors))

    with zipfile.ZipFile(f"{T}/k.zip", "w") as zf:
        for n in "abc":
            zf.writestr(f"{n}.txt", n * 50)
    with open(f"{T}/k.zip", "r+b") as fh:
        data = fh.read()
        fh.seek(data.find(b"bbbb"))
        fh.write(b"X")
    j = run_job(archive.ExtractJob(F(f"{T}/k.zip"), F(f"{T}/k"), None))
    check("beschädigter Eintrag: die übrigen werden extrahiert",
          sorted(os.listdir(f"{T}/k")) == ["a.txt", "c.txt"] and len(j.errors) == 1, j.errors)

    data = bytearray(open(f"{T}/k.zip", "rb").read())
    pos = -1
    while (pos := data.find(b"PK\x01\x02", pos + 1)) >= 0:
        data[pos + 8] |= 1               # „verschlüsselt“ im Inhaltsverzeichnis
    write(f"{T}/pw.zip", bytes(data))
    j = run_job(archive.ExtractJob(F(f"{T}/pw.zip"), F(f"{T}/pw"), None))
    check("Passwort-ZIP: eine verständliche Meldung, kein leerer Ordner",
          len(j.errors) == 1 and "Passwort" in j.errors[0][1] and not os.path.exists(f"{T}/pw")
          and not j.created, j.errors)


def test_extrahieren():
    """Ein Eintrag, der sich nicht schreiben lässt, beendet nicht das Ganze."""
    long = "y" * 260 + ".txt"
    names = ("1.txt", long, "dok/", "dok/a.txt", "z.txt")
    with zipfile.ZipFile(f"{T}/e.zip", "w") as zf:
        for n in names:
            zf.writestr(n, n)
    with tarfile.open(f"{T}/e.tar.gz", "w:gz") as tf:
        for n in names:
            ti = tarfile.TarInfo(n.rstrip("/"))
            if n.endswith("/"):
                ti.type = tarfile.DIRTYPE
                tf.addfile(ti)
            else:
                ti.size = len(n)
                tf.addfile(ti, io.BytesIO(n.encode()))
    real = (os.chmod, os.utime, os.replace)

    def broken(*_a, **_k):
        raise PermissionError(errno.EPERM, "nicht erlaubt")
    for arc in ("e.zip", "e.tar.gz"):
        d = f"{T}/aus-{arc}"
        write(f"{d}/dok", "Datei")
        os.chmod = os.utime = broken        # Netzlaufwerk: keine Rechte/Zeiten
        try:
            j = run_job(archive.ExtractJob(F(f"{T}/{arc}"), F(d), None))
        finally:
            os.chmod, os.utime, os.replace = real
        check(f"{arc}: übrige Einträge kommen trotzdem", tree(d) == {
            "1.txt": "1.txt", "z.txt": "z.txt", "dok": "Datei"} and 2 <= len(j.errors) <= 3
            and not any("1.txt" == n or "z.txt" == n for n, _m in j.errors), (tree(d), j.errors))

        def full(a, b, arc=arc):
            raise OSError(errno.ENOSPC, "Kein Platz")
        os.replace = full
        try:
            j = run_job(archive.ExtractJob(F(f"{T}/{arc}"), F(f"{T}/voll-{arc}"), None))
        finally:
            os.chmod, os.utime, os.replace = real
        check(f"{arc}: Datenträger voll beendet es mit einer Meldung, kein Rest",
              len(j.errors) == 1 and "folgenden Elemente fehlen" in j.errors[0][1]
              and not os.path.exists(f"{T}/voll-{arc}"), j.errors)

    # abgeschnittene Datei bleibt nie unter ihrem richtigen Namen liegen
    big = write(f"{T}/gross.bin", b"G" * (3 << 20))
    with tarfile.open(f"{T}/g.tar", "w") as tf:
        tf.add(big, "gross.bin")
        tf.add(f"{T}/e.zip", "klein")
    soft, hard = resource.getrlimit(resource.RLIMIT_FSIZE)
    resource.setrlimit(resource.RLIMIT_FSIZE, (1 << 20, hard))
    try:
        j = run_job(archive.ExtractJob(F(f"{T}/g.tar"), F(f"{T}/g-aus"), None))
    finally:
        resource.setrlimit(resource.RLIMIT_FSIZE, (soft, hard))
    check("TAR: Schreibfehler hinterlässt keine abgeschnittene Datei",
          os.listdir(f"{T}/g-aus") == ["klein"] and len(j.errors) == 1, (os.listdir(f"{T}/g-aus"), j.errors))


def test_tar_links():
    """Feste Links im TAR bekommen nie den Inhalt einer Datei, die schon dort lag."""
    with tarfile.open(f"{T}/l.tar", "w") as tf:
        ti = tarfile.TarInfo("a")
        ti.size = 6
        tf.addfile(ti, io.BytesIO(b"Archiv"))
        for name, target in (("b", "a"), ("c", "b"), ("fehlt", "nirgends")):
            ti = tarfile.TarInfo(name)
            ti.type, ti.linkname = tarfile.LNKTYPE, target
            tf.addfile(ti)
    for answer in ("skip", "keep", "replace", None):
        d = f"{T}/l-{answer}"
        if answer:
            write(f"{d}/a", "fremd")
        job = archive.ExtractJob(F(f"{T}/l.tar"), F(d), None)
        job._ask = lambda *_a, answer=answer: (answer, False)
        run_job(job)
        got = tree(d)
        want = {"b": "Archiv", "c": "Archiv", "a": "fremd" if answer in ("skip", "keep") else "Archiv"}
        if answer == "keep":
            want["a (2)"] = "Archiv"
        check(f"TAR, fester Link ({answer or 'leerer Ordner'})",
              got == want and [n for n, _m in job.errors] == ["fehlt"], (got, job.errors))
        if answer in ("replace", None):
            check("… bleibt ein fester Link", os.stat(f"{d}/a").st_nlink == 3)


def test_zip_rueckgaengig():
    """Strg+Z nach Extrahieren mit Ersetzen bzw. Verschieben ins ZIP trifft nie den Vorgang davor."""
    def start(job, _parent):
        job._ask = lambda *_a: ("replace", False)
        job._finish = lambda: False
        job.run()
        GLib.idle_add(lambda: job._call_done() and False)
        return job

    def settle():
        while GLib.MainContext.default().iteration(False):
            pass
    old = fileops._start, fileops.info_dialog, archive.remount
    notes = []
    fileops._start = start
    fileops.info_dialog = lambda _p, title, text, secondary=None: notes.append((text, secondary))
    archive.remount = lambda root, then=None: then and then()
    r = f"{T}/zr"
    try:
        with zipfile.ZipFile(write(f"{r}/a.zip", ""), "w") as zf:
            zf.writestr("da.txt", "neu")
            zf.writestr("ord/neu.txt", "neu")
        for name, vor, kinds in (("ersetzt", ("da.txt",), ["rename", "fixed", "new"]),
                                 ("dazu", ("ord/x",), ["rename", "fixed", "new"]),
                                 ("beides", ("da.txt", "ord/x"), ["rename", "fixed"]),
                                 ("frei", ("y",), ["rename", "new"])):
            undo.reset()
            for n in vor:
                write(f"{r}/{name}/{n}", "alt")
            write(f"{r}/u-{name}/alt", "1")
            fileops.rename(F(f"{r}/u-{name}/alt"), "neu")
            archive.extract(F(f"{r}/a.zip"), F(f"{r}/{name}"))
            settle()
            check(f"Extrahieren ({name}) für Strg+Z gemerkt",
                  [op.kind for op in undo._undo] == kinds, [op.kind for op in undo._undo])
        undo.reset()
        write(f"{r}/u/alt", "1")
        fileops.rename(F(f"{r}/u/alt"), "neu")
        write(f"{r}/q/m.txt", "m")
        archive.zip_add([F(f"{r}/q/m.txt")], Gio.File.new_for_uri(places.archive_uri(F(f"{r}/a.zip"))),
                        move=True)
        settle()
        undo.undo()
        settle()
        check("Verschieben ins ZIP: Strg+Z meldet es", len(notes) == 1 and "ZIP" in notes[0][1]
              and os.path.exists(f"{r}/u/neu") and not os.path.exists(f"{r}/q/m.txt"), notes)

        root = Gio.File.new_for_uri(places.archive_uri(F(f"{r}/a.zip")))
        k = write(f"{r}/q/k.txt", "k")
        steps = (("Kopieren", lambda: archive.zip_add([F(k)], root)),
                 ("Umbenennen", lambda: archive.zip_rename(root.get_child("k.txt"), "l.txt")),
                 ("Neuer Ordner", lambda: archive.zip_mkdir(root.get_child("Neu"))),
                 ("Löschen", lambda: archive.zip_delete([root.get_child("l.txt")])))
        for label, step in steps:
            notes.clear()
            step()
            settle()
            undo.undo()
            settle()
            check(f"{label} im ZIP: Strg+Z meldet es", len(notes) == 1 and f"({label})" in notes[0][0]
                  and "ZIP" in notes[0][1] and os.path.exists(f"{r}/u/neu"), notes)

        # nichts geändert (Fehler, übersprungen, abgebrochen): nichts merken
        def answered(choice, cancel=False):
            def go(job, parent):
                job._ask = lambda *_a: (choice, False)
                if cancel:
                    job.cancel()
                job._finish = lambda: False
                job.run()
                GLib.idle_add(lambda: job._call_done() and False)
                return job
            return go
        before = read(f"{r}/a.zip")
        show, fileops.show_errors = fileops.show_errors, lambda *_a: None
        try:
            archive.zip_rename(root.get_child("fehlt.txt"), "x.txt")
            archive.zip_delete([root.get_child("fehlt.txt")])
            archive.zip_mkdir(root.get_child("Neu"))         # gibt es schon
            fileops._start = answered("skip")
            archive.zip_add([F(write(f"{r}/q/da.txt", "anders"))], root)
            fileops._start = answered("replace", cancel=True)
            archive.zip_add([F(k)], root)
            settle()
        finally:
            fileops.show_errors = show
        check("ZIP unverändert: nichts für Strg+Z gemerkt", read(f"{r}/a.zip") == before
              and [op.kind for op in undo._undo] == ["rename"], [op.kind for op in undo._undo])
    finally:
        fileops._start, fileops.info_dialog, archive.remount = old
        undo.reset()


def test_zip_stick():
    """Verschieben in ein ZIP auf einem Stick: Quellen erst löschen, wenn es dort angekommen ist."""
    real, seen = fileops._sync_dir, []
    r = f"{T}/zs"

    def run(sync, edit=None):
        write(f"{r}/q/o/a", "1")
        write(f"{r}/q/b", "2")
        with zipfile.ZipFile(write(f"{r}/s.zip", ""), "w") as zf:
            zf.writestr("x", "x")
        j = archive.ZipEditJob("add", Gio.File.new_for_uri(places.archive_uri(F(f"{r}/s.zip"))),
                               [F(f"{r}/q/o"), F(f"{r}/q/b")], move=True)
        j.flush_dir = r
        fileops._sync_dir = sync
        return run_job(j)

    def bad(_p):
        raise OSError(5, "Eingabe-/Ausgabefehler")
    try:
        j = run(bad)
        check("ZIP auf Stick: Schreibfehler einmal gemeldet, Quellen bleiben",
              tree(f"{r}/q") == {"o/a": "1", "b": "2"} and len(j.errors) == 1, j.errors)
        j = run(lambda _p: seen.append(os.path.exists(f"{r}/q/b")))
        check("ZIP auf Stick: Quellen beim Zurückschreiben noch da, danach weg",
              seen[0] is True and os.listdir(f"{r}/q") == [] and not j.errors, (seen, j.errors))
        j = run(lambda _p: write(f"{r}/q/b", "inzwischen geändert"))
        check("ZIP: inzwischen geänderte Quelle bleibt",
              tree(f"{r}/q") == {"b": "inzwischen geändert"} and len(j.errors) == 1, j.errors)
    finally:
        fileops._sync_dir = real


def test_zip_einhaengen():
    """Im ZIP kopiert, weggegangen (Archiv ausgehängt), eingefügt."""
    write(f"{T}/g/ziel/x", "")
    with zipfile.ZipFile(f"{T}/g/a.zip", "w") as zf:
        zf.writestr("ordner/datei.txt", "aus dem ZIP")
    root = places.archive_uri(F(f"{T}/g/a.zip"))
    f = Gio.File.new_for_uri(root)
    loop, state = GLib.MainLoop(), []

    def mounted(_f, res):
        try:
            _f.mount_enclosing_volume_finish(res)
            state.append(True)
        except GLib.Error as exc:
            state.append(exc.message)
        loop.quit()
    f.mount_enclosing_volume(Gio.MountMountFlags.NONE, None, None, mounted)
    loop.run()
    if state != [True]:
        print("--   übersprungen: gvfsd-archive nicht verfügbar", state)
        return

    def spin(until, sec):
        end = time.monotonic() + sec
        while not until() and time.monotonic() < end:
            GLib.MainContext.default().iteration(False)
            time.sleep(0.005)

    class View:
        pass
    view = View()
    archive._seen.add(root)
    archive.track(view, root)
    archive.track(view, "file:///")
    spin(lambda: not archive._mounted(root), 5)
    check("Archiv nach dem Weggehen ausgehängt", not archive._mounted(root))
    j = fileops.TransferJob([Gio.File.new_for_uri(root + "ordner")], F(f"{T}/g/ziel"))
    j._finish = lambda: False
    fileops._running.add(j)
    t = threading.Thread(target=j.run)
    t.start()
    spin(lambda: not t.is_alive(), 20)
    check("Einfügen hängt das Archiv wieder ein",
          read(f"{T}/g/ziel/ordner/datei.txt") == b"aus dem ZIP" and not j.errors, j.errors)
    j.phase = "run"          # noch beschäftigt: nicht aushängen
    spin(lambda: False, 2)
    check("während eines Vorgangs bleibt es eingehängt", archive._mounted(root))
    fileops._running.discard(j)
    spin(lambda: not archive._mounted(root), 5)
    check("danach wieder ausgehängt", not archive._mounted(root))


def test_gross_klein():
    a = write(f"{T}/gk/a.txt", "1")
    os.link(a, f"{T}/gk/A.txt")
    try:
        fileops.rename(F(a), "A.txt", record=False)
        failed = False
    except GLib.Error:
        failed = True
    check("fester Link: Name belegt, nichts verändert",
          failed and sorted(os.listdir(f"{T}/gk")) == ["A.txt", "a.txt"], os.listdir(f"{T}/gk"))

    class Fat:              # Laufwerk ohne Gross/klein: der neue Name „gibt“ es schon
        def __init__(self, g):
            self.g = g

        def __getattr__(self, name):
            return getattr(self.g, name)

        def set_display_name(self, new, _c):
            if new.casefold() == self.g.get_basename().casefold():
                raise fileops._io_error(Gio.IOErrorEnum.EXISTS, "existiert")
            return self.g.set_display_name(new, None)

        def get_parent(self):
            parent, g = self.g.get_parent(), self.g

            class Parent:
                get_child = staticmethod(parent.get_child)
                get_child_for_display_name = staticmethod(lambda _n: g)
            return Parent
    b = write(f"{T}/gk2/bericht.txt", "1")
    new = fileops.rename(Fat(F(b)), "Bericht.txt", record=False)
    check("nur Gross/klein geändert (FAT nachgestellt)",
          os.listdir(f"{T}/gk2") == ["Bericht.txt"] and new.get_basename() == "Bericht.txt",
          os.listdir(f"{T}/gk2"))


# ======================================================================
# Laufwerke
# ======================================================================
def test_laufwerke():
    class Mount:
        def __init__(self, path):
            self.path = path

        def get_root(self):
            return F(self.path)

        def is_shadowed(self):
            return False

        def get_name(self):
            return os.path.basename(self.path)

        def can_eject(self):
            return True

    class Monitor:
        get_mounts = staticmethod(lambda: [Mount(f"/media/u/{n}") for n in ("A", "B", "C", "D", "HAENGT")])
        get_volumes = staticmethod(lambda: [])

    class Stat:
        f_blocks, f_bfree, f_bavail, f_files, f_frsize = 1000, 999, 999, 0, 512
    release = threading.Event()

    def fake(path):
        if path.endswith("HAENGT"):
            release.wait(10)
        return Stat if path.startswith("/media/u/") else real[0](path)

    class Dev:
        def __init__(self, n):
            self.st_dev = n
    devs = {f"/media/u/{n}": 9000 + i for i, n in enumerate(("A", "B", "C", "D", "HAENGT"))}
    real = (os.statvfs, os.stat, places._mount_sources, Gio.VolumeMonitor.get)
    os.statvfs = fake
    os.stat = lambda p, *a, **k: Dev(devs[p]) if p in devs else real[1](p, *a, **k)
    places._mount_sources = lambda: {
        "/media/u/A": ("/dev/sdb1", "vfat"), "/media/u/B": ("/dev/sdc1", "vfat"),
        "/media/u/C": ("/dev/sdd1", "btrfs"), "/media/u/D": ("/dev/sdd1", "btrfs"),
        "/media/u/HAENGT": ("/dev/sde1", "vfat")}
    Gio.VolumeMonitor.get = staticmethod(lambda: Monitor)
    try:
        t0 = time.monotonic()
        labels = [d["label"] for d in places.drives()]
        first = time.monotonic() - t0
        check("zwei gleiche leere Sticks erscheinen beide, Btrfs-Subvolumes einmal",
              [x for x in labels if x in "ABCD"] == ["A", "B", "C"], labels)
        check("hängendes Laufwerk erscheint ohne Grösse", "HAENGT" in labels, labels)
        t0 = time.monotonic()
        places.drives()
        again = time.monotonic() - t0
        check("hängendes Laufwerk hält kurz und nur einmal auf", first < 2 and again < 0.3, (first, again))
        release.set()
        time.sleep(0.2)
        d = next(d for d in places.drives() if d["label"] == "HAENGT")
        check("antwortet es wieder, stimmt die Grösse", d["total"] == 512000, d)
    finally:
        release.set()
        os.statvfs, os.stat, places._mount_sources = real[:3]
        Gio.VolumeMonitor.get = real[3]
    check("Einhängepunkte aus /proc gelesen", "/" in places._mount_sources())


TESTS = [test_laufwerke, test_ersetzen, test_handy, test_hilfsname, test_fremde_datei,
         test_geaendert, test_geaendert_genau, test_selbe_datei, test_link_auf_ziel, test_ziel, test_rueckfrage,
         test_rueckfrage_fenster, test_stick,
         test_rueckgaengig, test_zip, test_extrahieren, test_tar_links, test_zip_rueckgaengig, test_zip_stick,
         test_zip_einhaengen, test_gross_klein]

if __name__ == "__main__":
    try:
        for t in TESTS:
            t()
    finally:
        shutil.rmtree(T, ignore_errors=True)
        shutil.rmtree(X, ignore_errors=True)
    print(f"{ok}/{ok + fail} Prüfungen bestanden")
    sys.exit(1 if fail else 0)
