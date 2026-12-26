"""Welche lokalen Pfade können hängen? Ein in den Ordnerbaum eingehängtes OneDrive
(rclone/FUSE), sshfs, CIFS oder NFS sieht wie ein normaler Ordner aus (file:), jede
Abfrage blockiert aber, solange das Laufwerk beschäftigt oder das Netz weg ist.

    slow(path)  – True: Abfragen nie im Hauptthread machen
    real(path)  – Verknüpfungen auflösen, ohne ein solches Laufwerk zu fragen
"""
import os
import re
import time

_SLOW = ("cifs", "smb3", "smbfs", "nfs", "nfs4", "9p", "afs", "ceph", "davfs", "glusterfs",
         "autofs", "fuse")


def _is_slow(fstype):
    return fstype in _SLOW or fstype.startswith("fuse.")    # fuseblk = NTFS-Stick: lokal


def _table():
    """Einhängepunkt → Dateisystem (aus dem Kern, fragt kein Laufwerk)."""
    out = {}
    try:
        with open("/proc/self/mountinfo", encoding="utf-8", errors="surrogateescape") as fh:
            for line in fh:
                left, _sep, right = line.partition(" - ")
                point = left.split(" ")[4]
                point = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), point)
                out[point] = right.split(" ", 1)[0]
    except (OSError, IndexError):
        pass
    return out


def _walk(path, table):
    """(Pfad ohne Verknüpfungen, langsam?). Geht Stufe für Stufe vor und hört am
    Einhängepunkt eines langsamen Laufwerks auf – fragt das Laufwerk selbst also nie."""
    cur, todo, links = "/", path.split("/"), 0
    while todo:
        part = todo.pop(0)
        if part in ("", "."):
            continue
        if part == "..":
            cur = os.path.dirname(cur)
            continue
        cur = os.path.join(cur, part)
        if _is_slow(table.get(cur, "")):
            return os.path.normpath(os.path.join(cur, *(p for p in todo if p))), True
        try:
            target = os.readlink(cur)
        except (OSError, ValueError):
            continue
        links += 1
        if links > 40:
            return path, False
        cur = "/" if target.startswith("/") else os.path.dirname(cur)
        todo = target.split("/") + todo
    return cur, False


def slow(path):
    """Liegt path (auch über Verknüpfungen) auf einem solchen Laufwerk?"""
    return bool(path) and path.startswith("/") and _walk(path, _table())[1]


_recent = (0.0, {})


def real(path):
    """Wie os.path.realpath, fragt aber langsame Laufwerke nie. Wird je Zeile gebraucht:
    die Tabelle der Einhängepunkte darf darum eine Sekunde alt sein."""
    global _recent
    now = time.monotonic()
    if now - _recent[0] > 1 or not _recent[1]:
        _recent = (now, _table())
    return _walk(path, _recent[1])[0] if path.startswith("/") else path
