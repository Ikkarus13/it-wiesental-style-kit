"""Desktop-Abgleich: Umbenennen, Wegverschieben, Papierkorb, Schreiben waehrend des Verschiebens,
Beenden waehrend des Abgleichs."""

import os
import shutil
import threading
import time
import urllib.parse

from harness import (CLOUD, DESK, HOME, TRASH, check, finish, folders, mounted, new_engine, notes, wait,
                     write)

C = CLOUD + "/Desktop"
folders.SETTLE_SECONDS = folders.RETRY_SECONDS = 1
eng, rt = new_engine()
fb = eng.backup


def cycle(n=1):
    for _ in range(n):
        fb._desktop_cycle()
        time.sleep(1.1)


def new_folder(name):
    write(f"{DESK}/{name}/unter/w.txt", name)
    cycle(2)
    return wait(lambda: os.path.exists(f"{C}/{name}/unter/w.txt"))


def trash(name, mtime=None):
    os.rename(f"{DESK}/{name}", f"{TRASH}/files/{name}")
    info = f"{TRASH}/info/{name}.trashinfo"
    write(info, f"[Trash Info]\nPath={urllib.parse.quote(DESK + '/' + name)}\n"
                "DeletionDate=2026-12-25T12:00:00\n")
    if mtime:
        os.utime(info, (mtime, mtime))


try:
    os.makedirs(C)
    write(DESK + "/a.txt")
    eng._start_mount(rt)
    check("verbunden", wait(lambda: mounted(rt)))
    fb._save({"account": "test",
              "folders": {"desktop": {"local": DESK, "remote": "Desktop", "links": []}}})
    os.listdir(rt.account.mount_path + "/Desktop")      # Ordnerliste des Laufwerks: noch leer
    fb._bisync(rt, DESK, "test:Desktop", resync=True)
    os.unlink(DESK + "/a.txt")
    cycle()
    check("Desktop geleert, Ordnerliste veraltet: Rückfrage statt „ok“",
          fb.question is not None and os.path.exists(C + "/a.txt"))
    write(DESK + "/a.txt", "neu")
    cycle()
    check("danach normaler Abgleich", not fb.errors and open(C + "/a.txt").read() == "neu")

    check("neuer Ordner verschoben", new_folder("Prüfung ä") and os.path.islink(DESK + "/Prüfung ä"))
    os.rename(DESK + "/Prüfung ä", DESK + "/Neu")
    cycle()
    check("umbenannt: auch in OneDrive umbenannt", os.path.exists(C + "/Neu/unter/w.txt") and
          not os.path.exists(C + "/Prüfung ä") and os.path.exists(DESK + "/Neu/unter/w.txt"))

    # ein anderer PC hat den Zielnamen gerade angelegt (Ordnerliste des Laufwerks noch alt),
    # auch in anderer Schreibweise; nur die Schreibweise aendern
    os.listdir(rt.account.mount_path + "/Desktop")
    for theirs, mine in (("Fremd", "Fremd"), ("Anders", "ANDERS")):
        write(f"{C}/{theirs}/unter/w.txt", "von dort")
        os.rename(DESK + "/Neu", f"{DESK}/{mine}")
        notes.clear()
        cycle()
        check(f"umbenannt in vergebenen Namen ({mine}): beide Ordner unverändert, gemeldet",
              open(f"{C}/{theirs}/unter/w.txt").read() == "von dort" and
              open(C + "/Neu/unter/w.txt").read() == "Prüfung ä" and
              os.readlink(DESK + "/Neu").endswith("/Desktop/Neu") and
              sum("nicht umbenannt" in n[1] for n in notes) == 1)
        cycle()
        check("danach zeigt jede Verknüpfung auf ihren Ordner, keine neue Meldung",
              all(os.readlink(f"{DESK}/{n}").endswith("/Desktop/" + n) for n in ("Neu", theirs)) and
              sum("nicht umbenannt" in n[1] for n in notes) == 1 and not fb.errors)
    os.rename(DESK + "/Neu", DESK + "/neu")
    cycle(2)
    check("nur Schreibweise geändert: alter Name zurück, nichts angefasst",
          os.path.islink(DESK + "/Neu") and not os.path.lexists(DESK + "/neu") and
          os.path.exists(C + "/Neu/unter/w.txt") and not os.path.exists(C + "/neu") and not fb.errors)

    os.rename(DESK + "/Neu", HOME + "/Neu")
    cycle()
    check("wegverschoben: nichts gelöscht, Verknüpfung wieder da",
          os.path.exists(C + "/Neu/unter/w.txt") and os.path.islink(DESK + "/Neu"))

    trash("Neu", time.time() - 3600)
    cycle()
    check("alter Papierkorbeintrag: nichts gelöscht",
          os.path.exists(C + "/Neu/unter/w.txt") and os.path.islink(DESK + "/Neu"))

    new_folder("Weg")
    trash("Weg")
    cycle()
    check("Papierkorb: in OneDrive gelöscht",
          not os.path.exists(C + "/Weg") and not os.path.lexists(DESK + "/Weg"))

    # Datei kommt waehrend des Kopierens dazu
    for i in range(4):
        write(f"{DESK}/W/{i}.txt")
    copy2 = shutil.copy2

    def copy_and_write(src, dst, **kw):
        res = copy2(src, dst, **kw)
        if src.endswith("/W/3.txt"):
            write(DESK + "/W/spaet.txt", "spät")
        return res

    cycle()
    shutil.copy2 = copy_and_write
    fb._desktop_cycle()
    shutil.copy2 = copy2
    check("Schreiben während des Verschiebens: Original vollständig",
          len(os.listdir(DESK + "/W")) == 5 and not os.path.islink(DESK + "/W"))
    cycle(3)
    check("danach vollständig verschoben", os.path.islink(DESK + "/W") and
          wait(lambda: os.path.isdir(C + "/W") and len(os.listdir(C + "/W")) == 5))

    # Beenden, waehrend der Abgleich gerade die Ordner auflistet
    before, listdir = sorted(os.listdir(C)), os.listdir

    def slow(path="."):
        if threading.current_thread().name == "zyklus" and str(path).endswith("OneDrive - Test/Desktop"):
            time.sleep(1)
        return listdir(path)

    os.listdir = slow
    t = threading.Thread(target=fb._desktop_cycle, name="zyklus")
    t.start()
    time.sleep(0.3)
    fb.disable("desktop")
    t.join()
    os.listdir = listdir
    check("Beenden während des Abgleichs: OneDrive unverändert",
          sorted(os.listdir(C)) == before and not os.path.lexists(DESK + "/W"))
finally:
    finish(eng)
