"""Ordnersicherung – Desktop, Dokumente und Bilder mit OneDrive verbinden (wie unter Windows).

* Dokumente, Bilder: werden ins OneDrive verschoben. Das XDG-Benutzerverzeichnis zeigt danach
  auf den Ordner im OneDrive, der alte Pfad (z. B. ~/Dokumente) wird eine Verknuepfung dorthin.
  Es gilt „Dateien bei Bedarf“.
* Desktop: bleibt ein echter lokaler Ordner, damit er auch ohne laufenden Client funktioniert.
  Die Dateien darauf werden per `rclone bisync` in beide Richtungen mit OneDrive/Desktop
  abgeglichen. Ordner auf dem Desktop liegen im OneDrive und erscheinen als Verknuepfung.

Nichts davon ist aktiv, bis es in den Einstellungen (Reiter „Sicherung“) eingeschaltet wird.
"""

import datetime
import errno
import fnmatch
import glob
import json
import os
import re
import shutil
import socket
import subprocess
import threading
import time
import unicodedata
import urllib.parse

from . import config, netstate, rclone

KNOWN = {
    "desktop": {"xdg": "DESKTOP", "label": "Desktop", "icon": "user-desktop",
                "remote": ("Desktop", "Schreibtisch")},
    "documents": {"xdg": "DOCUMENTS", "label": "Dokumente", "icon": "folder-documents",
                  "remote": ("Dokumente", "Documents")},
    "pictures": {"xdg": "PICTURES", "label": "Bilder", "icon": "folder-pictures",
                 "remote": ("Bilder", "Pictures")},
}

USER_DIRS = os.path.join(config._xdg("XDG_CONFIG_HOME", "~/.config"), "user-dirs.dirs")
USER_DIRS_CONF = os.path.join(config._xdg("XDG_CONFIG_HOME", "~/.config"), "user-dirs.conf")
BISYNC_DIR = os.path.join(config.STATE_DIR, "bisync")
BISYNC_LOG = os.path.join(config.LOG_DIR, "desktop-bisync.log")

# Dateien, die nicht zwischen Desktop und OneDrive abgeglichen werden
DESKTOP_EXCLUDES = ("/*/**", "desktop.ini", "Thumbs.db", ".hidden", ".Trash-*/**",
                    "~$*", ".~lock.*#", "*.tmp", "*.part", "*.crdownload")
DESKTOP_POLL_SECONDS = 5        # lokale Aenderungen erkennen
DESKTOP_PERIODIC_SECONDS = 60   # Aenderungen aus OneDrive holen
SETTLE_SECONDS = 30             # so lange muss ein neuer Desktop-Ordner unveraendert sein
RETRY_SECONDS = 600             # gescheitertes Verschieben: erst dann (oder nach Aenderung) erneut
LOG_MAX_BYTES = 5 * 1024 * 1024
NAMES_SECONDS = 10              # so lange gilt eine frisch gelesene Ordnerliste aus OneDrive
FORCE_MAX_FILES = 5             # „alle Dateien geändert“: bis dahin ohne Rückfrage übernehmen


class BackupError(Exception):
    pass


# ------------------------------------------------------------------ XDG-Benutzerverzeichnisse

def read_user_dirs():
    result = {}
    try:
        with open(USER_DIRS) as f:
            for line in f:
                line = line.strip()
                if line.startswith("XDG_") and "=" in line:
                    key, val = line.split("=", 1)
                    val = val.strip('"').replace("$HOME", os.path.expanduser("~"))
                    result[key[4:-4]] = val          # XDG_DOCUMENTS_DIR -> DOCUMENTS
    except OSError:
        pass
    return result


def set_user_dir(key, path):
    subprocess.run(["xdg-user-dirs-update", "--set", key, path], capture_output=True)


def _set_autoupdate(enabled):
    """xdg-user-dirs-update setzt beim Anmelden Verzeichnisse zurueck, die gerade nicht
    existieren – bei einem noch nicht verbundenen OneDrive waere das fatal."""
    try:
        with open(USER_DIRS_CONF) as f:
            lines = [l for l in f.read().splitlines() if not l.startswith("enabled=")]
    except OSError:
        lines = []
    lines.insert(0, f"enabled={'True' if enabled else 'False'}")
    with open(USER_DIRS_CONF, "w") as f:
        f.write("\n".join(lines) + "\n")


# ------------------------------------------------------------------ Hilfsfunktionen

def dir_size(path):
    total = 0
    for root, _dirs, files in os.walk(path):
        for fn in files:
            try:
                total += os.lstat(os.path.join(root, fn)).st_size
            except OSError:
                pass
    return total


def fold(name):
    """Vergleichsform eines Namens: OneDrive unterscheidet Gross-/Kleinschreibung nicht."""
    return unicodedata.normalize("NFC", unicodedata.normalize("NFC", name).casefold())


def conflict_name(target, taken=(), is_dir=False):
    """Freier Name nach Windows-Art: 'Bericht-RECHNER.docx', 'Bericht-RECHNER-2.docx'.
    taken: weitere vergebene Namen in Vergleichsform (fold)."""
    def used(path):
        return os.path.lexists(path) or fold(os.path.basename(path)) in taken
    if not used(target):
        return target
    host = socket.gethostname()
    d, fn = os.path.split(target)
    stem, ext = (fn, "") if is_dir or os.path.isdir(target) else os.path.splitext(fn)
    n, cand = 1, os.path.join(d, f"{stem}-{host}{ext}")
    while used(cand):
        n += 1
        cand = os.path.join(d, f"{stem}-{host}-{n}{ext}")
    return cand


class OnlineNames:
    """Vergebene Namen in einem OneDrive-Ordner, frisch gelesen. Die Ordnerliste des Laufwerks kann
    Minuten alt sein: Was ein anderes Geraet inzwischen angelegt hat, wuerde sonst ueberschrieben."""

    def __init__(self, rt, rel):
        self.rt, self.rel = rt, rel
        self._names, self._read = set(), 0

    def free(self, name, is_dir=False):
        """Pfad mit freiem Namen. OSError, wenn sich die Liste nicht auffrischen laesst."""
        if time.time() - self._read > NAMES_SECONDS:
            try:
                res = self.rt.mount.call("vfs/refresh", timeout=60,
                                         **({"dir": self.rel} if self.rel else {}))
                msg = next((m for m in res["result"].values() if m != "OK"), "")
            except (rclone.RcError, AttributeError, KeyError) as e:
                msg = str(e) or "keine Antwort"
            if msg:
                raise OSError(f"Inhalt von OneDrive nicht lesbar, nächster Versuch später ({msg})")
            self._names = {fold(n) for n in os.listdir(self.rt.abs(self.rel))}
            self._read = time.time()
        path = conflict_name(os.path.join(self.rt.abs(self.rel), name), self._names, is_dir)
        self._names.add(fold(os.path.basename(path)))
        return path


def mounts_in(path):
    """Einhaengepunkte, die path sind oder darin liegen – auch Bind-Mounts desselben Dateisystems.
    Greift nicht auf path selbst zu (ein Netzlaufwerk koennte haengen)."""
    path = os.path.abspath(path)
    path = os.path.join(os.path.realpath(os.path.dirname(path)), os.path.basename(path))
    with open("/proc/self/mountinfo", encoding="utf-8", errors="surrogateescape", newline="\n") as f:
        points = [re.sub(r"\\(\d{3})", lambda m: chr(int(m.group(1), 8)), line.split(" ")[4])
                  for line in f]
    return [p for p in points if p == path or p.startswith(path + "/")]


UNSUPPORTED = ("symbolische Links, Sockets, Pipes, eingehängte Laufwerke, Elemente ohne Lese- oder "
               "Schreibrecht, Namen, die sich nur in Gross-/Kleinschreibung unterscheiden")


def find_unsupported(path):
    """Was sich nicht verlustfrei nach OneDrive verschieben laesst (siehe UNSUPPORTED), auch path
    selbst. In fremde Dateisysteme wird nicht hineingeschaut."""
    import stat
    found = mounts_in(path)
    if found:
        return found
    path = os.path.abspath(path)
    full = os.R_OK | os.W_OK | os.X_OK
    parent = os.path.dirname(path)
    dev = os.lstat(parent).st_dev
    if os.lstat(path).st_dev != dev or not os.access(path, full) or not os.access(parent, os.W_OK):
        return [path]
    for root, dirs, files in os.walk(path):
        names, enter = set(), []
        for name in dirs + files:
            p = os.path.join(root, name)
            try:
                st = os.lstat(p)
            except OSError:
                continue
            if stat.S_ISDIR(st.st_mode):
                ok = st.st_dev == dev and os.access(p, full)
                if ok:
                    enter.append(name)
            else:
                ok = stat.S_ISREG(st.st_mode) and os.access(p, os.R_OK)
            if not ok or fold(name) in names:
                found.append(p)
            names.add(fold(name))
        dirs[:] = enter
    return found


def tree_state(path):
    """{relativer Pfad: (Groesse, mtime, ctime)} aller Dateien, Ordner mit None als Wert."""
    result = {}
    for root, dirs, files in os.walk(path):
        rel = os.path.relpath(root, path)
        for name in dirs:
            result[os.path.normpath(os.path.join(rel, name))] = None
        for name in files:
            try:
                st = os.lstat(os.path.join(root, name))
                state = (st.st_size, st.st_mtime_ns, st.st_ctime_ns)
            except OSError:
                state = ()
            result[os.path.normpath(os.path.join(rel, name))] = state
    return result


def _remove_copied(base, copied, dirs):
    """Genau die angegebenen Dateien und danach leere Ordner entfernen, sonst nichts."""
    for rel in copied:
        try:
            os.unlink(os.path.join(base, rel))
        except OSError:
            pass
    for rel in sorted(dirs, key=len, reverse=True):
        try:
            os.rmdir(os.path.join(base, rel))
        except OSError:
            pass


class CopiedNotRemoved(OSError):
    """Vollstaendig kopiert, aber das Original liess sich nicht loeschen: nie nochmals kopieren."""


def _same_file(path, written):
    """True, wenn dort noch steht, was wir geschrieben haben (OneDrive rundet die Zeit)."""
    try:
        st = os.lstat(path)
    except OSError:
        return False
    return st.st_size == written.st_size and abs(st.st_mtime_ns - written.st_mtime_ns) < 2 * 10 ** 9


def move_dir(src, dst, open_files=None, stop=None):
    """Ordner ins OneDrive verschieben, ohne etwas zu verlieren, das waehrenddessen geschrieben
    wird: kopieren, vergleichen, erst dann die unveraenderten Originale loeschen. Geht etwas schief,
    aendert sich der Ordner oder meldet stop() das Programmende, wird nur die eigene Kopie entfernt;
    das Original bleibt. FileExistsError, wenn es dst in OneDrive schon gibt."""
    before = tree_state(src)
    dirs = [r for r, st in before.items() if st is None]
    files = [r for r, st in before.items() if st is not None]
    copied, partial = {}, None       # {Datei: Zustand unserer Kopie}, gerade begonnene Datei
    os.mkdir(dst)
    if os.listdir(dst):
        # Ueber das Laufwerk meldet mkdir auch dann Erfolg, wenn ein anderes Geraet den Ordner
        # inzwischen angelegt hat. Er gehoert uns nicht: nichts hineinschreiben, nichts aufraeumen.
        raise FileExistsError(errno.EEXIST, "in OneDrive schon vorhanden", dst)
    try:
        for rel in sorted(dirs, key=len):
            os.mkdir(os.path.join(dst, rel))
        for rel in files:
            if stop and stop():
                raise OSError("abgebrochen, nächster Versuch später")
            out = os.path.join(dst, rel)
            if os.path.lexists(out):
                raise OSError(f"{rel}: in OneDrive schon vorhanden")
            partial = rel
            shutil.copy2(os.path.join(src, rel), out, follow_symlinks=False)
            written = os.lstat(out)
            if written.st_size != before[rel][0]:
                raise OSError(f"{rel}: Kopie unvollständig")
            copied[rel] = written
            partial = None
        if tree_state(src) != before or mounts_in(src) or (open_files and open_files(os.path.realpath(src))):
            raise OSError("wird gerade geändert, nächster Versuch später")
    except (OSError, IndexError) as e:
        mine = [r for r, st in copied.items() if _same_file(os.path.join(dst, r), st)]
        _remove_copied(dst, mine + ([partial] if partial else []), dirs)
        try:
            os.rmdir(dst)
        except OSError:
            pass
        raise OSError(str(e)) from e
    for rel in files:
        # unmittelbar vor dem Loeschen nochmals vergleichen: Neues bleibt liegen
        try:
            st = os.lstat(os.path.join(src, rel))
        except OSError:
            continue
        if (st.st_size, st.st_mtime_ns, st.st_ctime_ns) == before[rel]:
            _remove_copied(src, [rel], [])
    _remove_copied(src, [], dirs)
    try:
        os.rmdir(src)
    except OSError as e:
        rest = {r: st for r, st in tree_state(src).items() if st is not None}
        if rest and all(before.get(r) != st for r, st in rest.items()):
            raise OSError("verschoben, aber inzwischen kamen Dateien dazu; sie liegen noch im "
                          "bisherigen Ordner") from e
        raise CopiedNotRemoved(
            f"vollständig nach OneDrive kopiert (dort „{os.path.basename(dst)}“), liess sich auf "
            "diesem PC aber nicht löschen. Der Ordner wird nicht nochmals kopiert, neue Dateien darin "
            "bleiben nur auf diesem PC. Bitte prüfen und selbst löschen.") from e


def move_into(src_dir, names, only=None, progress=None, open_files=None, stop=None, kept=None):
    """Inhalt von src_dir in den Ordner von names (OnlineNames) verschieben (ueber den Mount ->
    Upload), mit only nur die genannten Ordner. Gibt Liste der Fehler zurueck; kept sammelt Ordner,
    die kopiert, aber nicht geloescht wurden."""
    errors = []
    for name in sorted(os.listdir(src_dir)) if only is None else sorted(only):
        src = os.path.join(src_dir, name)
        if os.path.islink(src):
            continue                    # OneDrive kennt keine symbolischen Links
        try:
            if stop and stop():
                raise OSError("abgebrochen, nächster Versuch später")
            if progress:
                progress(name)
            if os.path.isdir(src):
                try:
                    move_dir(src, names.free(name, True), open_files, stop)
                except FileExistsError:      # gerade erst von einem anderen Geraet angelegt
                    move_dir(src, names.free(name, True), open_files, stop)
            else:
                shutil.move(src, names.free(name))
        except CopiedNotRemoved as e:
            errors.append(f"{name}: {e}")
            if kept is not None:
                kept.append(name)
        except (OSError, shutil.Error) as e:
            errors.append(f"{name}: {e}")
    return errors


def real_dirs(path):
    """Echte, sichtbare Ordner. Versteckte (.git, .vscode) bleiben lokal: Sie bekaemen auf dem
    Desktop keine Verknuepfung und waeren fuer Programme verschwunden."""
    return [e.name for e in os.scandir(path)
            if e.is_dir(follow_symlinks=False) and not e.name.startswith(".")]


def link_target(path):
    try:
        return os.readlink(path)
    except OSError:
        return None


def _mount_root(path):
    path = os.path.realpath(path)
    while not os.path.ismount(path):
        path = os.path.dirname(path)
    return path


def in_trash(link, target, since):
    """True nur, wenn die Verknuepfung link (auf target) nach dem Zeitpunkt since in den lokalen
    Papierkorb gelegt wurde und noch dort liegt. Alles andere ist kein Beleg fuer ein Loeschen."""
    parent, name = os.path.split(link)
    wanted = {link, os.path.join(os.path.realpath(parent), name)}
    top, uid = _mount_root(parent), os.getuid()
    for trash, base in ((os.path.join(config._xdg("XDG_DATA_HOME", "~/.local/share"), "Trash"), "/"),
                        (os.path.join(top, f".Trash-{uid}"), top),
                        (os.path.join(top, ".Trash", str(uid)), top)):
        info = os.path.join(trash, "info")
        try:
            entries = [n for n in os.listdir(info) if n.endswith(".trashinfo")]
        except OSError:
            continue
        for n in entries:
            try:
                if link_target(os.path.join(trash, "files", n[:-len(".trashinfo")])) != target or \
                        os.stat(os.path.join(info, n)).st_mtime < since:
                    continue
                with open(os.path.join(info, n), encoding="utf-8") as f:
                    paths = [urllib.parse.unquote(l[5:].strip()) for l in f if l.startswith("Path=")]
            except (OSError, ValueError):
                continue
            if any(os.path.join(base, p) in wanted for p in paths):
                return True
    return False


class BisyncResult:
    """Ergebnis eines Abgleichs. kind: ok | error | offline | deletes | changed |
    rebuild.
    Bei deletes/changed/rebuild hat rclone vorsorglich abgebrochen und der Benutzer entscheidet."""

    def __init__(self, kind, msg="", deleted=(0, 0)):
        self.kind, self.msg, self.deleted = kind, msg, deleted
        self.text = ""           # Protokoll des Laufs
        self.old = self.new = (None, None)   # Dateilisten (PC, OneDrive): letzter Stand, dieser Lauf
        self.same_desktop = False            # Desktop-Ordner ist nachweislich noch derselbe

    @property
    def ok(self):
        return self.kind == "ok"

    @property
    def diff(self):
        """Je Seite (geloeschte, neue oder geaenderte Namen), None wenn nicht feststellbar."""
        if None in self.old or None in self.new:
            return None
        return [(set(o) - set(n), changed_names(o, n)) for o, n in zip(self.old, self.new)]

    @property
    def emptied(self):
        """Alle Dateien auf dem PC geloescht: {Name: Zustand} der Dateien in OneDrive, die beim
        letzten Stand auf beiden Seiten lagen und seither unveraendert sind. Sonst oder wenn die leere
        Seite eine Stoerung sein kann (anderer Ordner, Liste nicht lesbar): None."""
        if self.kind != "rebuild" or not self.same_desktop or self.diff is None or \
                self.new[0] or not self.new[1] or \
                any(n not in self.old[0] or self.old[1].get(n) != st for n, st in self.new[1].items()):
            return None
        return self.new[1]


def _msec(text):
    return round(datetime.datetime.fromisoformat(text).timestamp() * 1000)


def read_listing(workdir, side, newer_than=None, suffix=""):
    """Dateiliste, die rclone fuer eine Seite (path1/path2) gespeichert hat: {Name: (Groesse, Zeit)}.
    None, wenn sie fehlt, nicht eindeutig, zu alt oder nicht restlos lesbar ist."""
    found = glob.glob(os.path.join(glob.escape(workdir), f"*.{side}.lst{suffix}"))
    if len(found) != 1:
        return None
    try:
        if newer_than is not None and os.stat(found[0]).st_mtime < newer_than:
            return None
        with open(found[0], encoding="utf-8") as f:
            lines = f.read().splitlines()
        if not lines or not lines[0].startswith("# bisync listing v1"):
            return None
        result = {}
        for line in lines[1:]:
            m = re.fullmatch(r"-\s+(\d+) \S+ \S+ (\S+) (\".*\")", line)
            if not m:
                return None
            result[json.loads(m.group(3))] = (int(m.group(1)), _msec(m.group(2)))
        return result
    except (OSError, ValueError):
        return None


def changed_names(old, new):
    return {n for n in new if old.get(n) != new[n]}


def some_names(names):
    names = sorted(names)
    return ", ".join(f"„{n}“" for n in names[:5]) + \
        (f" und {len(names) - 5} weitere" if len(names) > 5 else "")


def folder_id(path):
    """Erkennt, ob path noch derselbe Ordner auf demselben Dateisystem ist (auch nach Neustart)."""
    try:
        return [os.statvfs(path).f_fsid, os.stat(path).st_ino]
    except OSError:
        return None


def parse_bisync(text, returncode):
    """Protokoll eines fehlgeschlagenen Laufs auswerten. „retryable without --resync“ ist
    ausdruecklich KEIN Grund fuer einen Neuaufbau."""
    low = text.lower()
    deleted = []
    for side in ("Path1", "Path2"):
        m = re.findall(side + r":\s+\d+ changes:.*?(\d+) deleted", text)
        deleted.append(int(m[-1]) if m else 0)
    if "too many deletes" in low:
        return BisyncResult("deletes", "Ungewöhnlich viele Dateien wurden gelöscht.", tuple(deleted))
    if "all files were changed" in low:
        return BisyncResult("changed", "Alle Dateien wurden geändert.", tuple(deleted))
    lines = [re.sub(r"^\d{4}/\d\d/\d\d \d\d:\d\d:\d\d (ERROR|CRITICAL|NOTICE)\s*: ", "", l)
             for l in text.splitlines()
             if re.search(r" (ERROR|CRITICAL)\s*: |Failed to bisync", l)]
    lines = [l for l in lines if not l.startswith("Bisync aborted")]
    msg = " ".join(lines[-3:])[:500] or f"Exitcode {returncode}"
    if netstate.is_network_error("\n".join(lines)):
        return BisyncResult("offline", msg)
    if re.search(r"empty (prior|current) path[12] listing|cannot find prior|must run --resync", low):
        return BisyncResult("rebuild", "Es fehlt ein gemeinsamer Ausgangsstand.", tuple(deleted))
    return BisyncResult("error", msg)


# ------------------------------------------------------------------ Verwaltung

class FolderBackup:
    def __init__(self, engine):
        self.engine = engine
        self.settings = engine.settings
        self.errors = {}                 # key -> Meldung
        self.busy = {}                   # key -> Statustext waehrend Ein-/Ausschalten
        self.last_sync = None
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread = None
        self._lock = threading.Lock()
        self._cycle_lock = threading.Lock()   # ein Abgleich laeuft; Ausschalten wartet darauf
        self._moving = threading.Lock()       # Ordner werden verschoben; Beenden wartet darauf
        self._disabling = False
        self._bisync_proc = None
        self._settling = {}              # neuer Desktop-Ordner -> (Zustand, unveraendert seit)
        self._failed = {}                # nicht verschiebbarer Ordner -> (Zustand, wann, Meldung)
        self.question = None             # BisyncResult, ueber das der Benutzer entscheiden muss
        self._answer = None              # (Antwort, BisyncResult zum Zeitpunkt der Antwort)
        self._raw_error = False          # Desktop-Meldung stammt von rclone (nicht von uns)

    # -- Zustand

    @property
    def state(self):
        return self.settings["folder_backup"] or {"account": "", "folders": {}}

    def _save(self, state):
        self.settings["folder_backup"] = state

    def account_id(self):
        return self.state.get("account", "")

    def enabled(self, key):
        return key in self.state.get("folders", {})

    def any_enabled(self):
        return bool(self.state.get("folders"))

    def desktop_local(self):
        f = self.state.get("folders", {}).get("desktop")
        return f["local"] if f else ""

    def _rt(self, acc_id=None):
        rt = self.engine.runtimes.get(acc_id or self.account_id())
        if not rt or not rt.mount or not rt.mount.running:
            raise BackupError("Das gewählte OneDrive ist nicht verbunden.")
        return rt

    def _remote_name(self, rt, key):
        """Vorhandenen Ordner im OneDrive verwenden (z. B. vom Windows-PC), sonst anlegen."""
        names = {n.lower(): n for n in os.listdir(rt.account.mount_path)}
        for cand in KNOWN[key]["remote"]:
            if cand.lower() in names:
                return names[cand.lower()]
        name = KNOWN[key]["remote"][0]
        os.makedirs(os.path.join(rt.account.mount_path, name), exist_ok=True)
        return name

    def info(self, key):
        """Anzeige fuer die Einstellungen."""
        f = self.state.get("folders", {}).get(key)
        dirs = read_user_dirs()
        rt = self.engine.runtimes.get(self.account_id())
        if f:
            target = os.path.join(rt.account.mount_path, f["remote"]) if rt else f["remote"]
            return {"enabled": True, "local": f["local"], "target": target,
                    "account": rt.account.label if rt else "?", "busy": self.busy.get(key),
                    "error": self.errors.get(key)}
        return {"enabled": False, "local": dirs.get(KNOWN[key]["xdg"], ""),
                "busy": self.busy.get(key), "error": self.errors.get(key)}

    def check_space(self, acc_id, key):
        """(lokale Groesse, freier OneDrive-Speicher oder None)."""
        local = read_user_dirs().get(KNOWN[key]["xdg"], "")
        size = dir_size(local) if local and os.path.isdir(local) else 0
        free = None
        rt = self.engine.runtimes.get(acc_id)
        try:
            about = rt.mount.call("operations/about", fs=rt.account.remote, timeout=30)
            if about.get("free") is not None:
                free = about["free"]
            elif about.get("total"):
                free = about["total"] - about.get("used", 0)
        except (rclone.RcError, AttributeError):
            pass
        return size, free

    # -- Einschalten

    def enable(self, key, acc_id, progress=None):
        with self._lock:
            if self.any_enabled() and self.account_id() != acc_id:
                raise BackupError("Andere Ordner sind bereits mit einem anderen OneDrive verbunden. "
                                  "Bitte dort zuerst die Sicherung beenden.")
            rt = self._rt(acc_id)
            dirs = read_user_dirs()
            local = dirs.get(KNOWN[key]["xdg"]) or os.path.expanduser("~/" + KNOWN[key]["label"])
            if os.path.islink(local):
                raise BackupError(f"{local} ist bereits eine Verknüpfung.")
            os.makedirs(local, exist_ok=True)
            remote = self._remote_name(rt, key)
            target = os.path.join(rt.account.mount_path, remote)
            self.busy[key] = "Wird eingerichtet …"
            self.errors.pop(key, None)
            try:
                if key == "desktop":
                    self._enable_desktop(rt, local, target, progress)
                else:
                    self._enable_redirect(rt, key, local, target, progress)
            finally:
                self.busy.pop(key, None)
            state = self.state
            state["account"] = acc_id
            state.setdefault("folders", {})[key] = {"local": local, "remote": remote,
                                                    "since": time.time(), "links": []}
            if key == "desktop":
                links = sorted(n for n in os.listdir(local)
                               if link_target(os.path.join(local, n)) == os.path.join(target, n))
                state["folders"][key].update(links=links, seen=dict.fromkeys(links, time.time()))
            self._save(state)
            _set_autoupdate(False)
            # Dokumente/Bilder liegen jetzt im OneDrive -> Datei-Indexer dort heraushalten
            self.engine.exclude_from_indexer()
            if key == "desktop":
                self.start()

    def _move(self, rt, local, target, **kw):
        with self._moving:
            return move_into(local, OnlineNames(rt, os.path.relpath(target, rt.account.mount_path)),
                             open_files=self.engine._open_files, stop=self.engine._stop.is_set, **kw)

    def wait_moved(self, timeout):
        """Beim Beenden: ein laufendes Verschieben bricht nach der aktuellen Datei ab und raeumt auf."""
        if self._moving.acquire(timeout=timeout):
            self._moving.release()

    def _enable_redirect(self, rt, key, local, target, progress):
        unsupported = find_unsupported(local)
        if unsupported:
            raise BackupError(f"{local} enthält Elemente, die sich nicht nach OneDrive verschieben "
                              f"lassen ({UNSUPPORTED}). Bitte zuerst entfernen:\n" +
                              "\n".join(unsupported[:10]) +
                              (f"\n… und {len(unsupported) - 10} weitere" if len(unsupported) > 10
                               else ""))
        errs = self._move(rt, local, target, progress=progress)
        if errs or os.listdir(local):
            raise BackupError("Nicht alles konnte verschoben werden (die Dateien liegen noch in "
                              f"{local}):\n" + "\n".join(errs[:10]))
        os.rmdir(local)
        os.symlink(target, local)
        set_user_dir(KNOWN[key]["xdg"], target)

    def _enable_desktop(self, rt, local, target, progress):
        folders = real_dirs(local)                # Links direkt auf dem Desktop sind in Ordnung
        unsupported = [u for n in folders for u in find_unsupported(os.path.join(local, n))]
        if unsupported:
            raise BackupError("Ordner auf dem Desktop enthalten Elemente, die sich nicht nach OneDrive "
                              f"verschieben lassen ({UNSUPPORTED}):\n" +
                              "\n".join(unsupported[:10]))
        # 1. lokale Ordner ins OneDrive verschieben und durch Verknuepfungen ersetzen
        errs = self._move(rt, local, target, only=folders, progress=progress)
        if errs:
            raise BackupError("Nicht alle Ordner konnten verschoben werden:\n" + "\n".join(errs[:10]))
        self._link_folders(local, target, {})
        # 2. Dateien erstmalig abgleichen (Vereinigung, neuere Fassung gewinnt)
        if progress:
            progress("Dateien werden abgeglichen …")
        res = self._bisync(rt, local, f"{rt.account.remote}{os.path.basename(target)}", resync=True)
        if not res.ok:
            raise BackupError("Erster Abgleich fehlgeschlagen: " + res.msg)
        self._write_hidden(local)

    # -- Ausschalten

    def disable(self, key, copy_back=False, progress=None):
        with self._lock:
            state = self.state
            f = state.get("folders", {}).get(key)
            if not f:
                return
            rt = self.engine.runtimes.get(state.get("account"))
            target = os.path.join(rt.account.mount_path, f["remote"]) if rt else ""
            local = f["local"]
            if copy_back and not (rt and rt.mount and rt.mount.running and os.path.isdir(target)):
                raise BackupError("Das OneDrive ist nicht verbunden, die Dateien können nicht kopiert "
                                  "werden. Bitte zuerst verbinden oder ohne Kopie beenden.")
            self.busy[key] = "Sicherung wird beendet …"
            failed = []
            try:
                if key == "desktop":
                    failed = self._disable_desktop(f, target, copy_back, progress)
                else:
                    if os.path.islink(local):
                        os.unlink(local)
                    os.makedirs(local, exist_ok=True)
                    set_user_dir(KNOWN[key]["xdg"], local)
                    if copy_back and target and os.path.isdir(target):
                        failed = self._copy_tree(target, local, progress)
            finally:
                self.busy.pop(key, None)
                self._disabling = False
            state["folders"].pop(key, None)
            if not state["folders"]:
                state["account"] = ""
                _set_autoupdate(True)
            self._save(state)
            self.errors.pop(key, None)
            if failed:
                raise BackupError(f"Die Sicherung ist beendet, aber {len(failed)} Datei(en) konnten "
                                  "nicht kopiert werden. Sie liegen weiterhin im OneDrive:\n" +
                                  "\n".join(failed[:10]))

    def _disable_desktop(self, f, target, copy_back, progress):
        # Erst den laufenden Abgleich beenden: er wuerde die entfernten Verknuepfungen sonst sehen
        proc = self._bisync_proc
        if proc and proc.poll() is None:
            proc.terminate()
        if not self._cycle_lock.acquire(timeout=60):
            raise BackupError("Der Desktop wird gerade abgeglichen. Bitte später nochmals versuchen.")
        self._disabling = True           # bis zum Schluss keinen neuen Abgleich beginnen
        self._stop.set()
        self._cycle_lock.release()
        self._wake.set()
        if self._thread:
            self._thread.join(10)
        self.question = self._answer = None
        local, failed = f["local"], []
        for name in os.listdir(local):
            p = os.path.join(local, name)
            to = link_target(p)
            if to and (to.startswith(target + "/") if target
                       else to.endswith(f"/{f['remote']}/{name}")):
                if copy_back and os.path.isdir(p):
                    real = os.path.realpath(p)
                    os.unlink(p)
                    failed += self._copy_tree(real, p, progress)
                else:
                    os.unlink(p)
        shutil.rmtree(BISYNC_DIR, ignore_errors=True)
        return failed

    @staticmethod
    def _copy_tree(src, dst, progress):
        failed = []
        for root, _dirs, files in os.walk(src, onerror=lambda e: failed.append(str(e))):
            rel = os.path.relpath(root, src)
            os.makedirs(os.path.join(dst, rel), exist_ok=True)
            for fn in files:
                if progress:
                    progress(fn)
                out = conflict_name(os.path.join(dst, rel, fn))
                try:
                    shutil.copy2(os.path.join(root, fn), out)
                except OSError as e:
                    failed.append(f"{os.path.normpath(os.path.join(rel, fn))}: {e.strerror or e}")
        return failed

    # -- Desktop: Hintergrund-Abgleich

    def start(self):
        if not self.enabled("desktop") or self._disabling or \
                (self._thread and self._thread.is_alive()):
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._desktop_loop, daemon=True, name="desktop")
        self._thread.start()

    def stop(self):
        self._stop.set()
        self._wake.set()

    def on_mounted(self, rt):
        if rt.account.id == self.account_id():
            self.start()
            self._wake.set()

    def sync_now(self):
        self._wake.set()

    def _signature(self, local):
        sig = []
        try:
            for e in os.scandir(local):
                try:
                    st = e.stat(follow_symlinks=False)
                    sig.append((e.name, st.st_size, st.st_mtime_ns, e.is_symlink()))
                except OSError:
                    pass
        except OSError:
            pass
        return tuple(sorted(sig))

    def _desktop_loop(self):
        last_sig, last_run, pending_since = None, 0, None
        while not self._stop.is_set():
            self._wake.wait(DESKTOP_POLL_SECONDS)
            woke = self._wake.is_set()
            self._wake.clear()
            if self._stop.is_set() or not self.enabled("desktop"):
                break
            if self.engine.sleeping.is_set() or self.settings["paused"]:
                continue    # Standby: nicht aufs Laufwerk zugreifen; angehalten: nichts abgleichen
            local = self.desktop_local()
            sig = self._signature(local)
            now = time.time()
            if sig != last_sig:
                # lokale Aenderung: kurz warten, bis Speichern/Kopieren fertig ist
                pending_since = pending_since or now
                last_sig = sig
                if now - pending_since < 3 and not woke:
                    continue
            due = woke or pending_since or now - last_run > (
                SETTLE_SECONDS if self._settling else DESKTOP_PERIODIC_SECONDS)
            if not due:
                continue
            try:
                with self.engine.fs_job():
                    self._desktop_cycle()
                last_sig = self._signature(local)
            except Exception as e:  # noqa: BLE001
                self.errors["desktop"] = str(e)
                self._raw_error = True
            pending_since, last_run = None, time.time()
            self.engine.on_status()

    def _desktop_cycle(self):
        with self._cycle_lock:
            if not self._disabling and self.enabled("desktop"):
                self._desktop_cycle_locked()

    def _desktop_cycle_locked(self):
        rt = self.engine.runtimes.get(self.account_id())
        if not netstate.online() or not rt or not (rt.mount and rt.mount.running):
            return   # offline/nicht verbunden: still warten, naechster Durchlauf gleicht ab
        state = self.state
        f = state["folders"]["desktop"]
        local, target = f["local"], os.path.join(rt.account.mount_path, f["remote"])
        # neue lokale Ordner ins OneDrive verschieben
        errs = self._move_new_folders(rt, local, target, state, f)
        if self.engine._stop.is_set():
            return
        seen = {n: f.get("seen", {}).get(n) for n in f.get("links", [])}
        seen = self._link_folders(local, target, seen, rt=rt, remote=f["remote"], errs=errs)
        f["links"], f["seen"] = sorted(seen), seen
        self._save(state)
        self._write_hidden(local)
        answered, remote = self._answer is not None, f"{rt.account.remote}{f['remote']}"
        if self._both_empty(rt, local, remote):
            res = BisyncResult("ok")     # rclone bricht bei leeren Listen ab; zu tun gibt es nichts
        else:
            res = self._bisync_or_ask(rt, local, remote)
            if res.ok and f.get("dir") != folder_id(local):
                f["dir"] = folder_id(local)
                self._save(state)
        if res.kind == "offline":
            return   # Netzunterbruch waehrend des Abgleichs: kein Problem melden
        asked, self.question = self.question, \
            res if res.kind in ("deletes", "changed", "rebuild") else None
        if self.question and (answered or not asked or asked.kind != res.kind):
            self.engine.on_notify("Desktop", self.question_text() + " Antworten unter "
                                  "„Synchronisierungsprobleme anzeigen“.", "info")
        if res.ok:
            self.last_sync = time.time()
        else:
            errs.insert(0, self.question_text() if self.question else res.msg)
        self._raw_error = res.kind == "error"
        if errs:
            self.errors["desktop"] = "; ".join(errs[:5])
        else:
            self.errors.pop("desktop", None)

    def _move_new_folders(self, rt, local, target, state, f):
        """Neue Desktop-Ordner verschieben, sobald sie zur Ruhe gekommen sind (Kopieren, Entpacken).
        Nicht verschiebbare bleiben liegen und werden gemeldet, nicht bei jedem Durchlauf kopiert."""
        ready, errs, now = [], [], time.time()
        names = real_dirs(local)
        kept = {n: m for n, m in f.get("kept", {}).items() if n in names}
        if kept != f.get("kept", {}):
            f["kept"] = kept

        def stays(name, example):
            return (f"Ordner „{name}“ bleibt nur auf diesem PC: Er enthält Elemente, die sich nicht nach "
                    f"OneDrive verschieben lassen ({UNSUPPORTED}), z. B. "
                    + os.path.relpath(example, os.path.realpath(local)))
        for known in (self._settling, self._failed):
            for name in set(known) - set(names):
                known.pop(name)
        for name in names:
            path = os.path.join(os.path.realpath(local), name)
            if name in kept:
                errs.append(kept[name])
                continue
            mounts = mounts_in(path)
            if mounts:                   # vor jedem weiteren Zugriff: nicht ins Laufwerk hineinlesen
                errs.append(stays(name, mounts[0]))
                self._settling.pop(name, None)
                continue
            tree = tree_state(path)
            old = self._failed.get(name)
            if old and old[0] == tree and now - old[1] < RETRY_SECONDS:
                errs.append(old[2])
                continue
            self._failed.pop(name, None)
            if name not in self._settling or self._settling[name][0] != tree or \
                    self.engine._open_files(path):
                self._settling[name] = (tree, now)
            elif now - self._settling[name][1] >= SETTLE_SECONDS:
                bad = find_unsupported(path)
                if bad:
                    msg = stays(name, bad[0])
                    self._failed[name] = (tree, now, msg)
                    errs.append(msg)
                else:
                    ready.append((name, tree))
        for name, tree in ready:
            self._settling.pop(name, None)
            copied = []
            for e in self._move(rt, local, target, only=[name], kept=copied):
                msg = f"Ordner auf dem Desktop nicht vollständig verschoben – {e}"
                path = os.path.join(local, name)
                if copied:
                    kept[name] = msg
                    f["kept"] = kept
                    self._save(state)    # sofort: gilt auch nach einem Absturz
                self._failed[name] = (tree_state(path), now, msg)
                errs.append(msg)
        return errs

    def _link_folders(self, local, target, seen, rt=None, remote=None, errs=None):
        """Ordner im OneDrive-Desktop als Verknuepfungen auf dem lokalen Desktop abbilden.
        seen: {Name: zuletzt vorhanden gesehen} der eigenen Verknuepfungen; Rueckgabe ebenso."""
        errs = [] if errs is None else errs
        try:
            remote_dirs = {n for n in os.listdir(target)
                           if not n.startswith(".") and os.path.isdir(os.path.join(target, n))}
        except OSError:
            return seen
        for name in sorted(remote_dirs):
            p, to = os.path.join(local, name), os.path.join(target, name)
            if os.path.lexists(p):
                if link_target(p) == to:
                    seen[name] = time.time()
                continue
            if name in seen and rt is not None:
                new = next((n for n in os.listdir(local)
                            if n not in remote_dirs and link_target(os.path.join(local, n)) == to),
                           None)
                if new:
                    # Verknuepfung umbenannt -> Ordner in OneDrive ebenso
                    if self._rename_remote(rt, local, target, name, new, errs):
                        seen.pop(name)
                        if not new.startswith("."):
                            seen[new] = time.time()
                    continue
                if seen[name] and in_trash(p, to, seen[name]):
                    # Nur wenn die Verknuepfung nachweislich im Papierkorb liegt: Ordner in OneDrive
                    # loeschen (landet im OneDrive-Papierkorb und ist wiederherstellbar)
                    try:
                        rt.mount.call("operations/purge", fs=rt.account.remote,
                                      remote=f"{remote}/{name}", timeout=300)
                        rt.mount.call("vfs/forget", dir=remote)
                    except rclone.RcError as e:
                        errs.append(f"Ordner „{name}“ konnte nicht gelöscht werden: {e}")
                        continue
                    seen.pop(name)
                    continue
                self.engine.on_notify("Desktop", f"Die Verknüpfung „{name}“ wurde wiederhergestellt. "
                                      "Zum Löschen den Ordner in den Papierkorb verschieben.", "info")
            os.symlink(to, p)
            seen[name] = time.time()
        # Verknuepfungen auf Ordner, die es online nicht mehr gibt
        for name in list(seen):
            p = os.path.join(local, name)
            if name not in remote_dirs and link_target(p) == os.path.join(target, name) and \
                    not os.path.exists(p):
                os.unlink(p)
                seen.pop(name)
            elif name not in remote_dirs and not os.path.lexists(p):
                seen.pop(name)
        return seen

    def _rename_remote(self, rt, local, target, old, new, errs):
        """Ordner in OneDrive umbenennen. Ist der Name dort vergeben, bekommt die Verknuepfung ihren
        alten Namen zurueck: rclone wuerde beide Ordner vermischen und gleichnamige Dateien ersetzen.
        Das gilt auch, wenn sich nur die Schreibweise aendert (rclone wird damit nie fertig)."""
        link, to = os.path.join(local, new), os.path.join(target, new)
        try:
            names = OnlineNames(rt, os.path.relpath(target, rt.account.mount_path))
            if names.free(new, True) != os.path.join(rt.abs(names.rel), new):
                os.symlink(os.path.join(target, old), os.path.join(local, old))
                os.unlink(link)
                why = ("Nur die Gross-/Kleinschreibung lässt sich nicht direkt ändern. Bitte zuerst "
                       "einen anderen Namen geben, danach den gewünschten."
                       if fold(old) == fold(new) else f"„{new}“ gibt es in OneDrive schon.")
                self.engine.on_notify("Desktop", f"Der Ordner „{old}“ wurde nicht umbenannt. {why}", "info")
                return False
            os.rename(os.path.join(target, old), to)
            os.unlink(link)
            os.symlink(to, link)
            return True
        except OSError as e:
            errs.append(f"Ordner „{old}“ konnte in OneDrive nicht in „{new}“ umbenannt werden: {e}")
            return False

    def _both_empty(self, rt, local, remote):
        try:
            if any(e.is_file(follow_symlinks=False) and
                   not any(fnmatch.fnmatch(e.name, x) for x in DESKTOP_EXCLUDES if "/" not in x)
                   for e in os.scandir(local)):
                return False
        except OSError:
            return False
        return self._list_files(rt, remote) == {}    # frisch, nicht die Ordnerliste des Laufwerks

    # -- Rueckfragen

    def question_text(self):
        q = self.question
        if not q:
            return ""
        if q.kind == "deletes":
            where = [t for n, t in zip(q.deleted, (f"{q.deleted[0]} auf diesem PC",
                                                   f"{q.deleted[1]} in OneDrive")) if n]
            return ("Der Desktop-Abgleich ist angehalten, weil ungewöhnlich viele Dateien gelöscht "
                    f"wurden ({', '.join(where)}). Sollen sie auch auf der anderen Seite gelöscht "
                    "werden?")
        if q.kind == "changed":
            return ("Der Desktop-Abgleich ist angehalten, weil sich alle Dateien geändert haben. "
                    "Sollen die Änderungen übernommen werden?")
        if q.emptied:
            return ("Der Desktop-Abgleich ist angehalten, weil auf diesem PC keine Dateien mehr auf dem "
                    f"Desktop liegen. In OneDrive sind es noch {len(q.emptied)}. Sollen sie auch dort "
                    "gelöscht werden oder hier wieder erscheinen?")
        return ("Der Desktop-Abgleich ist angehalten, weil eine Seite leer ist oder ein gemeinsamer "
                "Ausgangsstand fehlt. Beim Neuaufbau werden beide Seiten zusammengeführt; gelöschte "
                "Dateien, die auf einer Seite noch da sind, erscheinen dann wieder.")

    @staticmethod
    def answers(q):
        """[(Antwort, Beschriftung)] zur Rueckfrage q. Uebernehmen nur, wenn feststeht, was."""
        if not q:
            return []
        take = []
        if q.kind != "rebuild" and q.diff is not None:
            take = [("force", "Löschungen übernehmen" if q.kind == "deletes" else
                     "Änderungen übernehmen")]
        elif q.emptied:
            take = [("delete", "Löschung übernehmen")]
        return take + [("rebuild", "Beide Seiten zusammenführen")]

    @staticmethod
    def consequence(what, q):
        """Was die Antwort auf die Rueckfrage q bewirkt – fuer die Bestaetigung."""
        if what == "rebuild":
            return ("Beide Seiten werden zusammengeführt, bei Unterschieden gewinnt die neuere Fassung. "
                    "Gelöschte Dateien, die auf einer Seite noch da sind, erscheinen wieder.")
        if what == "delete":
            return (f"{len(q.emptied)} Datei(en) werden in OneDrive und damit auf allen Geräten gelöscht "
                    "(wiederherstellbar aus dem OneDrive-Papierkorb): " + some_names(q.emptied))
        pc, cloud = (d[0] for d in q.diff)
        text = []
        if pc:
            text.append(f"{len(pc)} auf diesem PC gelöschte Datei(en) werden auch in OneDrive gelöscht "
                        f"(wiederherstellbar aus dem OneDrive-Papierkorb): {some_names(pc)}.")
        if cloud:
            text.append(f"{len(cloud)} in OneDrive gelöschte Datei(en) werden auch auf diesem PC "
                        f"endgültig gelöscht: {some_names(cloud)}.")
        if q.kind == "changed":
            text.append("Die Änderungen werden auf die andere Seite übertragen.")
        return " ".join(text)

    def answer(self, what, q):
        """q: die Rueckfrage, die dem Benutzer angezeigt wurde (nicht die inzwischen aktuelle)."""
        if q:
            self._answer = (what, q)
            self.sync_now()

    def _bisync_or_ask(self, rt, local, remote):
        """Normaler Abgleich. Ueber die Sicherheitsbremsen von rclone setzt sich nur eine Antwort des
        Benutzers hinweg, und nur, wenn die Lage noch dieselbe ist wie bei der Rueckfrage."""
        answer, self._answer = self._answer, None
        res = self._bisync(rt, local, remote)
        if not answer and res.kind in ("rebuild", "changed"):
            return self._continue_if_harmless(rt, local, remote, res)
        if not answer or not res.kind == answer[1].kind:
            return res
        what, asked = answer
        if what == "rebuild":
            return self._bisync(rt, local, remote, resync=True)
        if res.diff is None or res.diff != asked.diff or not self._unchanged(rt, local, remote, res):
            return res
        if what == "delete":
            if not res.emptied or res.emptied != asked.emptied:
                return res
            return self._delete_emptied(rt, local, remote, res.emptied)
        return self._bisync(rt, local, remote, force=True)

    def _unchanged(self, rt, local, remote, res):
        """Sehen beide Seiten unmittelbar vor dem Eingriff noch so aus wie im Lauf res?"""
        return self._list_files(rt, remote) == res.new[1] and self._list_files(rt, local) == res.new[0]

    def _delete_emptied(self, rt, local, remote, names):
        """Alle Dateien wurden auf dem PC geloescht. rclone gleicht nie auf eine leere Seite ab, daher
        genau die bestaetigten Dateien in OneDrive loeschen (Online-Papierkorb), dann neuer Stand."""
        try:
            for name in names:
                rt.mount.call("operations/deletefile", fs=remote, remote=name, timeout=60)
            rt.mount.call("vfs/forget", dir=remote[len(rt.account.remote):])
        except rclone.RcError as e:
            return BisyncResult("error", f"Nicht alle Dateien konnten in OneDrive gelöscht werden: {e}")
        return self._bisync(rt, local, remote, resync=True)

    @staticmethod
    def _write_hidden(local):
        """Windows-Verknuepfungen (.lnk) ausblenden – unter Linux nicht nutzbar."""
        names = sorted(n for n in os.listdir(local) if n.lower().endswith((".lnk", ".url")))
        path = os.path.join(local, ".hidden")
        try:
            with open(path) as fh:
                if fh.read().splitlines() == names:
                    return
        except OSError:
            pass
        if names or os.path.exists(path):
            with open(path, "w") as fh:
                fh.write("\n".join(names) + ("\n" if names else ""))

    def _continue_if_harmless(self, rt, local, remote, res):
        """Zwei harmlose Faelle ohne Rueckfrage, beurteilt anhand der Dateilisten von rclone selbst:
        * Der letzte Stand war beidseits leer und eine Seite ist es noch: Der Neuaufbau kann weder
          etwas zurueckholen noch ueberschreiben.
        * Nur eine Seite hat sich geaendert, hoechstens FORCE_MAX_FILES Dateien, nichts geloescht.
        Unmittelbar vor dem Lauf muessen beide Seiten noch genau so aussehen. Im Zweifel: fragen."""
        old, new = res.old, res.new
        if res.diff is None or res.deleted != (0, 0) or any(d[0] for d in res.diff):
            return res
        changed = [d[1] for d in res.diff]
        rebuild = res.kind == "rebuild"
        if rebuild:
            if any(old) or (new[0] and new[1]):
                return res
        elif bool(changed[0]) == bool(changed[1]) or \
                len(changed[0] | changed[1]) > FORCE_MAX_FILES:
            return res
        if not self._unchanged(rt, local, remote, res):
            return res
        # Entsteht in diesem Augenblick doch noch eine gleichnamige Datei, geht sie nicht verloren
        backup = os.path.join(config.STATE_DIR, "desktop-ersetzt", time.strftime("%Y-%m-%d_%H-%M-%S"))
        done = self._bisync(rt, local, remote, resync=rebuild, force=not rebuild,
                            backup=backup if rebuild else None)
        after = parse_bisync(done.text, 0).deleted
        counts = [int(n) for n in re.findall(r"Path[12]:\s+(\d+) changes:", done.text)]
        if done.ok and (os.path.isdir(backup) or any(after) or len(counts) > 1 or
                        sum(counts) > FORCE_MAX_FILES):
            self.engine.on_notify(
                "Desktop", "Während des Abgleichs haben sich weitere Dateien geändert. Bitte den Desktop "
                "prüfen." + (f" Ersetzte Fassungen liegen in {backup}." if os.path.isdir(backup) else ""),
                "info")
        return done

    def _list_files(self, rt, where):
        """Aktueller Stand einer Seite, frisch gelesen und gleich gefiltert wie beim Abgleich."""
        args = [self.engine.binary, "lsjson", where, "--files-only", "--max-depth", "1",
                "--config", config.account_rclone_conf(rt.account.id), "--skip-links"]
        for ex in DESKTOP_EXCLUDES:
            args += ["--exclude", ex]
        try:
            p = subprocess.run(args, capture_output=True, text=True, timeout=60)
            if p.returncode != 0:
                return None
            return {f["Path"]: (f["Size"], _msec(f["ModTime"])) for f in json.loads(p.stdout)}
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
            return None

    def _bisync(self, rt, local, remote, resync=False, force=False, backup=None):
        binary = self.engine.binary
        if not binary:
            return BisyncResult("error", "rclone ist nicht installiert.")
        workdir = os.path.join(BISYNC_DIR, rt.account.id)
        os.makedirs(workdir, exist_ok=True)
        os.makedirs(config.LOG_DIR, exist_ok=True)
        args = [binary, "bisync", local, remote,
                "--config", config.account_rclone_conf(rt.account.id),
                "--workdir", workdir,
                "--resilient", "--recover", "--max-lock", "5m",
                "--conflict-resolve", "newer", "--conflict-loser", "pathname",
                "--conflict-suffix", f"{socket.gethostname()},OneDrive", "--suffix-keep-extension",
                "--skip-links", "--compare", "size,modtime",
                "--log-file", BISYNC_LOG, "--log-level", "INFO"]
        for ex in DESKTOP_EXCLUDES:
            args += ["--exclude", ex]
        if resync:
            args += ["--resync", "--resync-mode", "newer"]
        if force:
            args.append("--force")
        if backup:
            args += ["--backup-dir1", backup]
        # Mit --log-file stehen alle Meldungen nur dort -> den neuen Teil des Protokolls auswerten
        try:
            if os.path.getsize(BISYNC_LOG) > LOG_MAX_BYTES:
                os.replace(BISYNC_LOG, BISYNC_LOG + ".1")
        except OSError:
            pass
        try:
            start = os.path.getsize(BISYNC_LOG)
        except OSError:
            start = 0
        started = time.time()
        proc = self._bisync_proc = subprocess.Popen(args, stdin=subprocess.DEVNULL,
                                                    stdout=subprocess.DEVNULL,
                                                    stderr=subprocess.PIPE, text=True)
        try:
            _, err = proc.communicate(timeout=1800)
        except subprocess.TimeoutExpired:
            proc.terminate()
            try:
                proc.communicate(timeout=30)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.communicate()
            return BisyncResult("error", "Zeitüberschreitung beim Abgleich")
        finally:
            self._bisync_proc = None
        try:
            with open(BISYNC_LOG, encoding="utf-8", errors="replace") as fh:
                fh.seek(start)
                err = (err or "") + fh.read()
        except OSError:
            pass
        res = BisyncResult("ok") if proc.returncode == 0 else parse_bisync(err or "", proc.returncode)
        res.text = err or ""
        if res.kind in ("deletes", "changed", "rebuild"):
            sides = ("path1", "path2")
            res.old = tuple(read_listing(workdir, s) for s in sides)
            res.new = tuple(read_listing(workdir, s, started, "-new") for s in sides)
            known = self.state.get("folders", {}).get("desktop", {}).get("dir")
            res.same_desktop = known is not None and known == folder_id(local)
        return res

    def aliases(self, rt):
        """(Ziel im OneDrive, lokaler Pfad) – Dateimanager sehen Dateien auch unter diesen
        Verknuepfungspfaden (z. B. ~/Dokumente/…, ~/Schreibtisch/Ordner/…)."""
        if rt.account.id != self.account_id():
            return []
        result = []
        for f in self.state.get("folders", {}).values():
            result.append((os.path.join(rt.account.mount_path, f["remote"]), f["local"]))
        return result

    # -- fuer die Oberflaeche

    def problems(self):
        rt = self.engine.runtimes.get(self.account_id())
        label = rt.account.label if rt else "OneDrive"
        return [{"acc_id": self.account_id(), "account": label, "rel": "",
                 "path": self.state.get("folders", {}).get(k, {}).get("local", ""),
                 "error": f"Ordnersicherung „{KNOWN[k]['label']}“: {msg}", "time": 0,
                 "kind": "backup", "backup_key": k,
                 "plain": not (k == "desktop" and self._raw_error),
                 "answers": self.answers(self.question) if k == "desktop" else []}
                for k, msg in self.errors.items()]

