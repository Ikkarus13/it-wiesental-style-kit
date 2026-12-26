"""Ordner verschieben: eingehaengte Laufwerke, von anderen Geraeten angelegte Ordner, schreibgeschuetzte
und versteckte Ordner, Beenden mittendrin."""

import os
import shutil
import subprocess
import threading
import time

from harness import (CLOUD, DESK, HOME, ROOT, check, finish, folders, mounted, new_engine, rclone,
                     wait, write)

C = CLOUD + "/Desktop"
folders.SETTLE_SECONDS = folders.RETRY_SECONDS = 1
eng, rt = new_engine()
fb = eng.backup
nas = None


def cycle(n=1):
    for _ in range(n):
        fb._desktop_cycle()
        time.sleep(1.1)


def read(path):
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return None


def names(prefix):
    return sorted(n for n in os.listdir(C) if n.startswith(prefix))


try:
    os.makedirs(C)
    write(DESK + "/a.txt")
    eng._start_mount(rt)
    check("verbunden", wait(lambda: mounted(rt)))
    fb._save({"account": "test",
              "folders": {"desktop": {"local": DESK, "remote": "Desktop", "links": []}}})
    fb._bisync(rt, DESK, "test:Desktop", resync=True)

    # 1: Netzlaufwerk in einem Desktop-Ordner und direkt auf dem Desktop
    for place in ("Tief/unter/NAS", "NAS"):
        server = f"{ROOT}/server-{place.count('/')}"
        write(server + "/team/vertrag.txt", "Server")
        point = f"{DESK}/{place}"
        os.makedirs(point)
        nas = subprocess.Popen([eng.binary, "mount", server, point, "--config", "/dev/null",
                                "--vfs-cache-mode", "writes", "--cache-dir", server + "-cache"],
                               stderr=subprocess.DEVNULL)
        wait(lambda: os.path.ismount(point))
        cycle(3)
        time.sleep(1)
        top = place.split("/")[0]
        check(f"Laufwerk in {place}: Server unverändert, lokal gelassen, gemeldet",
              read(server + "/team/vertrag.txt") == "Server" and not names(top) and
              top in fb.errors.get("desktop", ""))
        folders.read_user_dirs = lambda t=top: {"DOCUMENTS": f"{DESK}/{t}"}
        try:
            fb.enable("documents", "test")
            stopped = False
        except (folders.BackupError, OSError):
            stopped = True
        check("Einschalten mit Laufwerk darin: abgebrochen, Server unverändert",
              stopped and read(server + "/team/vertrag.txt") == "Server")
        nas.terminate()
        nas.wait(10)
        os.rename(f"{DESK}/{top}", f"{ROOT}/weg-{top}")

    # 2: ein anderer PC legt gleichnamige Ordner an, die Ordnerliste des Laufwerks ist noch alt
    for n in ("Erfolg", "Abbruch", "projekte"):
        write(f"{DESK}/{n}/notiz.txt", "von hier")
    cycle()
    for n in ("Erfolg", "Abbruch", "Projekte"):
        write(f"{C}/{n}/notiz.txt", "von dort")
    copy2 = shutil.copy2

    def failing(src, dst, **kw):
        res = copy2(src, dst, **kw)
        if "/Abbruch/" in src:
            raise OSError("Test")
        return res

    shutil.copy2 = failing
    cycle()
    shutil.copy2 = copy2
    time.sleep(6)                        # Hochladen
    check("2a Abbruch: Dateien des anderen PCs bleiben", read(C + "/Abbruch/notiz.txt") == "von dort" and
          read(DESK + "/Abbruch/notiz.txt") == "von hier")
    check("2b Erfolg: nichts überschrieben", read(C + "/Erfolg/notiz.txt") == "von dort" and
          len(names("Erfolg-")) == 1 and read(f"{C}/{names('Erfolg-')[0]}/notiz.txt") == "von hier")
    check("2c projekte/Projekte: eigener Name", "projekte" not in os.listdir(C) and
          read(C + "/Projekte/notiz.txt") == "von dort" and len(names("projekte-")) == 1)
    write(DESK + "/Gross/a.txt", "klein")
    write(DESK + "/Gross/A.txt", "gross")
    cycle(3)
    check("a.txt und A.txt im selben Ordner: bleibt lokal", not names("Gross") and
          read(DESK + "/Gross/a.txt") == "klein")

    # Ordner entsteht erst zwischen Auffrischen und mkdir
    write(DESK + "/Knapp/notiz.txt", "von hier")
    cycle()
    mkdir = os.mkdir

    def late(path, *args, **kw):
        if str(path).endswith("OneDrive - Test/Desktop/Knapp"):
            write(C + "/Knapp/notiz.txt", "von dort")
        return mkdir(path, *args, **kw)

    os.mkdir = late
    cycle()
    os.mkdir = mkdir
    time.sleep(6)
    check("im letzten Augenblick angelegt: anderer Name", read(C + "/Knapp/notiz.txt") == "von dort" and
          len(names("Knapp-")) == 1)

    # Auffrischen scheitert
    write(DESK + "/Offline/x.txt")
    cycle()
    call = rclone.Mount.call

    def no_refresh(self, command, **kw):
        if command == "vfs/refresh":
            raise rclone.RcError("Test")
        return call(self, command, **kw)

    rclone.Mount.call = no_refresh
    cycle()
    rclone.Mount.call = call
    check("Auffrischen scheitert: nicht verschoben", not names("Offline"))
    cycle(2)
    check("danach verschoben", os.path.islink(DESK + "/Offline"))

    # 5: schreibgeschuetzt
    write(DESK + "/VonCD/unter/gross.bin", "x" * 1000)
    os.chmod(DESK + "/VonCD/unter", 0o555)
    cycle(4)
    check("schreibgeschützter Unterordner: nie kopiert, gemeldet",
          not names("VonCD") and "VonCD" in fb.errors.get("desktop", ""))
    write(DESK + "/Spaet/unter/x.bin")
    cycle()

    def protecting(src, dst, **kw):
        res = copy2(src, dst, **kw)
        if "/Spaet/" in src:
            os.chmod(os.path.dirname(src), 0o555)
        return res

    shutil.copy2 = protecting
    cycle()
    shutil.copy2 = copy2
    os.chmod(DESK + "/Spaet/unter", 0o755)     # Pruefung allein wuerde ihn jetzt wieder durchlassen
    cycle(3)
    first = names("Spaet")
    eng.settings = fb.settings = folders.config.Settings()        # wie nach einem Neustart
    eng.backup = fb = folders.FolderBackup(eng)
    cycle(3)
    check("kopiert, aber nicht löschbar: auch nach Neustart kein zweites Mal",
          first == names("Spaet") == ["Spaet"] and "Spaet" in fb.errors.get("desktop", ""))

    # 7: versteckt
    write(DESK + "/.vscode/einstellung.json")
    cycle(3)
    check("versteckter Ordner bleibt lokal", os.path.isfile(DESK + "/.vscode/einstellung.json") and
          ".vscode" not in os.listdir(C))

    # 8: Beenden waehrend des Verschiebens
    for i in range(10):
        write(f"{DESK}/Beenden/{i}.txt", str(i))
    cycle()

    def slow(src, dst, **kw):
        res = copy2(src, dst, **kw)
        time.sleep(0.4)
        return res

    shutil.copy2 = slow
    t = threading.Thread(target=fb._desktop_cycle)
    t.start()
    time.sleep(1.5)
    eng.stop()
    t.join(30)
    shutil.copy2 = copy2
    check("Beenden während des Verschiebens: Original ganz, keine Teilkopie",
          len(os.listdir(DESK + "/Beenden")) == 10 and not names("Beenden") and
          not os.path.exists(HOME + "/OneDrive - Test/Desktop"))
finally:
    if nas and nas.poll() is None:
        nas.terminate()
    finish(eng)
