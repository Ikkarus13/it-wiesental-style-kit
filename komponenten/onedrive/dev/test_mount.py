"""Laufwerk: zwei Neustarts gleichzeitig, kein Aufraeumen im eingehaengten OneDrive, Retten."""

import os
import time

from harness import CLOUD, check, finish, mounted, new_engine, notes, rclone, rclone_pids, wait, write

eng, rt = new_engine()
started = []
orig = rclone.Mount.start


def start(self):
    started.append(self)
    orig(self)


rclone.Mount.start = start
try:
    write(CLOUD + "/Firma/vertrag.txt")
    os.makedirs(CLOUD + "/Leer")
    write(rt.account.real_path + "/lokal.txt", "vor dem Verbinden")
    eng._start_mount(rt)
    check("verbunden", wait(lambda: mounted(rt)))
    check("vorher gespeicherte Datei übernommen", wait(lambda: os.path.exists(CLOUD + "/lokal.txt")))

    eng.restart_account("test")
    eng.restart_account("test")
    wait(lambda: len(started) > 1 and mounted(rt))
    end, stable = time.time() + 15, True
    while time.time() < end:
        stable = stable and sum(m._thread.is_alive() for m in started) == 1 and len(rclone_pids()) == 1
        time.sleep(0.2)
    check("zwei Neustarts: genau ein Überwacher und ein rclone", stable and mounted(rt))
    check("zwei Neustarts: keine Fehlermeldung", not [n for n in notes if n[-1] == "error"])

    # Uebernehmen geretteter Dateien scheitert bzw. trifft auf veraltete Ordnerliste
    os.listdir(rt.account.mount_path)
    saved = rclone.rescue_base("test") + "/2026-12-01_10-00-00"
    write(saved + "/ordner/nur hier.txt", "einzige Kopie")
    write(saved + "/Plan.txt", "von hier")
    write(CLOUD + "/ordner", "Datei gleichen Namens")
    write(CLOUD + "/plan.txt", "von dort")
    rt.mount.call("vfs/refresh")
    write(CLOUD + "/Plan.txt", "ebenfalls von dort")
    count = len(notes)
    eng._merge_all_rescued(rt)
    rt.error_times["(gerettete Dateien)"] -= 31
    eng._poll_account(rt)
    check("6 nicht übernommene Dateien: bleiben gemeldet und erhalten",
          "(gerettete Dateien)" in rt.errors and os.path.exists(saved + "/ordner/nur hier.txt") and
          any(n[-1] == "error" for n in notes[count:]))
    time.sleep(6)
    check("2 gerettete Datei überschreibt nichts in OneDrive",
          open(CLOUD + "/Plan.txt").read() == "ebenfalls von dort" and
          open(CLOUD + "/plan.txt").read() == "von dort" and
          len([n for n in os.listdir(CLOUD) if n.startswith("Plan-")]) == 1)
    for n in ("ordner", "Plan.txt", "plan.txt", *(n for n in os.listdir(CLOUD) if n[:5] == "Plan-")):
        os.rename(f"{CLOUD}/{n}", f"{CLOUD}/../weg-{n}")

    unmount, is_mounted = rclone.unmount, rclone.is_mounted
    rclone.unmount = lambda *a, **k: None
    for title, seen in (("Aushängen scheitert", is_mounted), ("Mount übersehen", lambda p: False)):
        rclone.is_mounted = seen
        try:
            rclone.Mount(eng.binary, rt.account, eng.settings, lambda *a: None)._prepare_mountpoint()
            aborted = False
        except OSError:
            aborted = True
        check(f"{title}: abgebrochen, OneDrive unverändert", aborted and
              sorted(os.listdir(CLOUD)) == ["Firma", "Leer", "lokal.txt"] and
              os.path.exists(CLOUD + "/Firma/vertrag.txt"))
    rclone.unmount, rclone.is_mounted = unmount, is_mounted
finally:
    finish(eng)
