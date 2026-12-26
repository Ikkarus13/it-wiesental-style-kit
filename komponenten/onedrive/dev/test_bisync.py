"""Sicherheitsbremsen von rclone bisync: was ohne Rueckfrage weiterlaeuft und was nicht."""

import os
import time

from types import SimpleNamespace

from harness import CLOUD, DESK, check, config, finish, folders, new_engine, notes, write

import gi

gi.require_version("Gtk", "3.0")
from onedrive_mint import problems  # noqa: E402

eng, rt = new_engine()
fb = eng.backup


class FakeMount:
    """Kein Laufwerk; loeschen kann es trotzdem (wie das echte per rclone)."""
    running = True

    def stop(self):
        pass

    def call(self, command, fs="", remote="", **_kw):
        if command == "operations/deletefile":
            os.unlink(os.path.join(CLOUD, fs.partition(":")[2], remote))
        return {}


def dialog(what, meanwhile=lambda: None):
    """Knopf im Fenster „Synchronisierungsprobleme“ druecken; meanwhile laeuft bei offenem Dialog.
    Gibt den angezeigten Text zurueck."""
    shown = []

    class Dialog:
        def __init__(self, **_kw):
            pass

        format_secondary_text = staticmethod(shown.append)

        def add_buttons(self, *_args):
            pass

        def run(self):
            meanwhile()
            return problems.Gtk.ResponseType.OK

        def destroy(self):
            pass

    real, problems.Gtk.MessageDialog = problems.Gtk.MessageDialog, Dialog
    try:
        problems.ProblemsWindow._answer(SimpleNamespace(app=SimpleNamespace(engine=eng)), what, "Test")
    finally:
        problems.Gtk.MessageDialog = real
    return shown[0] if shown else ""


def offered():
    return [a for p in eng.problems() for a, _label in p.get("answers", [])]


def case(name):
    """Eigener Desktop und OneDrive-Ordner pro Fall, erster Abgleich mit leeren Seiten."""
    pc, cloud = f"{DESK}/../pc-{name}", f"{CLOUD}/{name}"
    os.makedirs(pc)
    os.makedirs(cloud)
    pc = os.path.realpath(pc)
    folders.BISYNC_DIR = os.path.join(config.STATE_DIR, "bisync-" + name)
    fb._save({"account": "test", "folders": {"desktop": {"local": pc, "remote": name, "links": []}}})
    fb.question = None
    fb._bisync(rt, pc, "test:" + name, resync=True)
    return pc, cloud


def run():
    time.sleep(0.05)
    fb._desktop_cycle()
    return fb.question.kind if fb.question else "ok"


def files(path):
    return {n: open(os.path.join(path, n)).read() for n in os.listdir(path) if n != ".hidden"}


def fill(path, names, text="1"):
    for n in names:
        write(f"{path}/{n}", text)


try:
    rt.mount = FakeMount()
    os.symlink(CLOUD, rt.account.mount_path)

    pc, cloud = case("a1")
    fill(pc, ['neu ä "1".txt', "b"])
    check("leer, neue Dateien auf dem PC: ohne Rückfrage", run() == "ok" and len(files(cloud)) == 2)
    pc, cloud = case("a2")
    fill(cloud, ["online.txt"])
    check("leer, neue Datei in OneDrive: ohne Rückfrage", run() == "ok" and files(pc) == {"online.txt": "1"})
    pc, cloud = case("a3")
    fill(pc, ["x"], "pc")
    fill(cloud, ["x"], "cloud")
    check("leer, beide Seiten neu: Rückfrage, nichts überschrieben",
          run() == "rebuild" and files(pc) == {"x": "pc"} and files(cloud) == {"x": "cloud"})
    pc, cloud = case("a4")
    fill(pc, "ab")
    run()
    for n in "ab":
        os.unlink(f"{pc}/{n}")
    check("Desktop geleert: Rückfrage, nichts zurückgeholt oder gelöscht",
          run() == "rebuild" and not files(pc) and len(files(cloud)) == 2)
    for n in "ab":
        os.unlink(f"{cloud}/{n}")
    fill(pc, "c")
    check("letzter Stand nicht leer, OneDrive jetzt leer: Rückfrage", run() != "ok" and not files(cloud))

    pc, cloud = case("b1")
    fill(pc, "a")
    run()
    fill(pc, "a", "geändert")
    check("einzige Datei geändert: ohne Rückfrage", run() == "ok" and files(cloud) == {"a": "geändert"})
    fill(cloud, "a", "online geändert")
    check("einzige Datei online geändert: ohne Rückfrage",
          run() == "ok" and files(pc) == {"a": "online geändert"})
    fill(pc, "a", "pc")
    fill(cloud, "a", "cloud!")
    check("beide Seiten geändert: Rückfrage", run() == "changed" and files(pc) == {"a": "pc"})
    for name, n, want in (("b2", 5, "ok"), ("b3", 6, "changed")):
        pc, cloud = case(name)
        fill(pc, "abcdef"[:n])
        run()
        fill(pc, "abcdef"[:n], "geändert")
        check(f"{n} Dateien geändert: {want}", run() == want and
              set(files(cloud).values()) == ({"geändert"} if want == "ok" else {"1"}))
    pc, cloud = case("b4")
    fill(pc, "abc")
    run()
    fill(pc, "ab", "geändert")
    os.unlink(pc + "/c")
    check("alle geändert und eine gelöscht: Rückfrage", run() == "changed" and len(files(cloud)) == 3)

    # Lage aendert sich zwischen Pruefung und Lauf
    list_files = fb._list_files
    for name, prepare, late in (("c1", "a", "changed"), ("c2", "", "rebuild")):
        pc, cloud = case(name)
        fill(pc, prepare)
        if prepare:
            run()
        fill(pc, "a", "geändert")

        def changing(rt_, where):
            write(cloud + "/a", "gleichzeitig online")
            return list_files(rt_, where)

        fb._list_files = changing
        kind = run()
        fb._list_files = list_files
        check(f"Änderung nach der Prüfung ({late}): Rückfrage, nichts überschrieben", kind == late and
              files(cloud) == {"a": "gleichzeitig online"} and files(pc) == {"a": "geändert"})

    # ... und sogar erst nach dem Vergleich: ersetzte lokale Fassung bleibt erhalten und wird gemeldet
    pc, cloud = case("c3")
    write(cloud + "/a", "online")
    bisync = fb._bisync

    def late_write(*args, **kw):
        if kw.get("resync"):
            write(pc + "/a", "lokal")
            os.utime(pc + "/a", (time.time() - 3600,) * 2)
        return bisync(*args, **kw)

    fb._bisync, count = late_write, len(notes)
    run()
    fb._bisync = bisync
    saved = [open(os.path.join(d, f)).read()
             for d, _s, fs in os.walk(config.STATE_DIR + "/desktop-ersetzt") for f in fs]
    check("Datei im letzten Augenblick: Fassung gesichert und gemeldet",
          (saved == ["lokal"] or files(pc) == {"a": "lokal"}) and len(notes) > count)

    # Rueckfrage „viele geloescht“ mit Antwort
    def unlink(path, names):
        for n in names:
            os.unlink(f"{path}/{n}")

    ten = "abcdefghij"
    pc, cloud = case("d1")
    fill(pc, ten)
    run()
    unlink(cloud, ten[:6])
    count = len(notes)
    check("6 von 10 online gelöscht: Rückfrage", run() == "deletes" and len(files(pc)) == 10)
    run()
    rt.status = "ok"
    check("4 Rückfrage: Symbol zeigt Warnung, genau eine Meldung",
          eng.summary()[0] == "warning" and len(notes) == count + 1)
    text = dialog("force")
    check("Löschungen übernehmen: genau diese", run() == "ok" and set(files(pc)) == set(ten[6:]) and
          "6 in OneDrive" in text)
    check("danach keine Warnung mehr", eng.summary()[0] == "ok")

    # 3: waehrend der Dialog offen ist, werden weitere (oder andere) Dateien geloescht
    pc, cloud = case("d2")
    fill(pc, ten)
    run()
    unlink(cloud, ten[:6])
    run()

    def more():
        unlink(cloud, ten[6:9])
        run()

    dialog("force", more)
    check("3 inzwischen 9 gelöscht: neue Rückfrage, nichts gelöscht",
          run() == "deletes" and len(files(pc)) == 10)
    pc, cloud = case("d3")
    fill(pc, ten)
    run()
    unlink(cloud, ten[:6])
    run()

    def others():
        fill(cloud, "a")
        os.utime(cloud + "/a", (os.stat(pc + "/a").st_atime, os.stat(pc + "/a").st_mtime))
        unlink(cloud, "g")
        run()

    dialog("force", others)
    check("3 gleich viele, aber andere gelöscht: neue Rückfrage",
          run() == "deletes" and len(files(pc)) == 10)

    # Alle Dateien vom Desktop geloescht
    pc, cloud = case("e1")
    fill(pc, "abc")
    run()
    unlink(pc, "abc")
    check("Desktop geleert: Löschung übernehmen angeboten", run() == "rebuild" and
          offered() == ["delete", "rebuild"])
    text = dialog("delete")
    check("Löschung übernommen", run() == "ok" and not files(cloud) and "3 Datei(en)" in text)
    fill(pc, "n")
    check("danach normaler Abgleich", run() == "ok" and set(files(cloud)) == {"n"})
    for name, change in (("e2", lambda c: fill(c, "b", "online geändert")),
                         ("e3", lambda c: fill(c, "neu"))):
        pc, cloud = case(name)
        fill(pc, "abc")
        run()
        unlink(pc, "abc")
        run()
        dialog("delete", lambda c=cloud, f=change: f(c))
        check("in OneDrive inzwischen geändert: nichts gelöscht, nicht mehr angeboten",
              run() == "rebuild" and len(files(cloud)) >= 3 and offered() == ["rebuild"])
    pc, cloud = case("e4")
    fill(pc, "abc")
    run()
    os.rename(pc, pc + "-weg")          # wie ein nicht eingehaengtes Laufwerk: anderer, leerer Ordner
    os.makedirs(pc)
    check("leerer Ordner ist nicht derselbe: nicht angeboten",
          run() == "rebuild" and offered() == ["rebuild"] and len(files(cloud)) == 3)
    pc, cloud = case("e5")
    fill(pc, "abc")
    run()
    unlink(cloud, "abc")
    check("OneDrive-Seite leer: nicht angeboten", run() == "rebuild" and offered() == ["rebuild"] and
          len(files(pc)) == 3)
finally:
    finish(eng)
