"""Updates ueber GitHub-Releases: pruefen, herunterladen, einspielen.

Neue Version = neues Release mit Tag "vX.Y.Z". Ein Git-Checkout wird per "git pull" aktualisiert,
eine entpackte Installation durch Ueberschreiben der Dateien. Danach startet install.sh den
Helfer neu. Privates Repo: Token aus der Konfiguration ("update_token") oder von `gh auth token`.
"""
import hashlib
import json
import os
import shutil
import subprocess
import tarfile
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path

from version import REPO, VERSION

APP_DIR = Path(__file__).resolve().parent

# ---------- Style Kit ----------
# Wurde PWA-Tray ueber ein Style Kit installiert, kommen Updates nur noch ueber das Kit:
# keine eigene Suche, keine Meldung, keine Installation. Das Kit schreibt
# ${XDG_CONFIG_HOME:-~/.config}/style-kit/verwaltet.json mit "kit", "komponenten" und
# "verwalten" (Befehl als Liste). Die Datei wird bei jedem Aufruf neu gelesen.
KIT_KENNUNG = "pwa-tray"


def _kit_datei():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "style-kit", "verwaltet.json")


def _kit_info_datei():
    """{"kit": Name, "verwalten": Befehl oder None}, wenn ein Style Kit PWA-Tray verwaltet."""
    try:
        with open(_kit_datei(), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    kit, komp, cmd = data.get("kit"), data.get("komponenten"), data.get("verwalten")
    if not isinstance(kit, str) or not kit.strip() or not isinstance(komp, list) \
            or KIT_KENNUNG not in komp:
        return None
    if not (isinstance(cmd, list) and cmd and all(isinstance(x, str) and x for x in cmd)):
        cmd = None
    return {"kit": kit.strip(), "verwalten": cmd}


_KIT_MARKE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".kit-verwaltet")


def kit_info():
    """Wie _kit_info_datei(); zusätzlich gilt das Programm als verwaltet, wenn die Kit-Fassung
    die Datei .kit-verwaltet mitbringt (Inhalt: Name des Kits). Die eigene Update-Funktion
    bleibt dann auch abgeschaltet, wenn verwaltet.json fehlt oder gelöscht wurde."""
    info = _kit_info_datei()
    if info:
        return info
    try:
        with open(_KIT_MARKE, encoding="utf-8") as f:
            name = f.read().strip()[:80]
    except OSError:
        return None
    return {"kit": name or "Style Kit", "verwalten": None}


def kit_verwaltet():
    """Name des Style Kits, das PWA-Tray verwaltet, sonst None."""
    info = kit_info()
    return info["kit"] if info else None


def kit_meldung(kit):
    return f"Updates für PWA-Tray kommen über das {kit}."


def kit_oeffnen():
    """Startet die Verwaltung des Kits (Befehl aus verwaltet.json, ohne Shell)."""
    info = kit_info()
    if not info or not info["verwalten"]:
        return False
    try:
        subprocess.Popen(info["verwalten"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
        return True
    except OSError:
        return False


def _ver(s):
    return tuple(int(p) if p.isdigit() else 0 for p in s.lstrip("vV").split("."))


def token(cfg_token=None):
    if cfg_token:
        return cfg_token
    try:
        out = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, timeout=10)
        return out.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


class _Umleitung(urllib.request.HTTPRedirectHandler):
    """GitHub leitet Downloads auf einen anderen Server um: das Token geht dorthin nicht mit."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        neu = super().redirect_request(req, fp, code, msg, headers, newurl)
        if neu is not None:
            alt_u, neu_u = urllib.parse.urlsplit(req.full_url), urllib.parse.urlsplit(neu.full_url)
            if (alt_u.scheme, alt_u.netloc) != (neu_u.scheme, neu_u.netloc):
                neu.remove_header("Authorization")
        return neu


_OPENER = urllib.request.build_opener(_Umleitung)


def _get(url, tok=None, accept="application/vnd.github+json"):
    req = urllib.request.Request(url, headers={"Accept": accept,
                                               "User-Agent": "PWA-Tray/" + VERSION})
    if tok:
        req.add_header("Authorization", "Bearer " + tok)
    return _OPENER.open(req, timeout=15)


def check(repo=REPO, tok=None):
    """Neueres Release als dict (version, notes, url, tarball, sha256) oder None. Wirft bei Netzfehlern.
    Verwaltet ein Style Kit PWA-Tray, ohne Anfrage None."""
    if kit_verwaltet():
        return None
    with _get(f"https://api.github.com/repos/{repo}/releases/latest", tok) as r:
        rel = json.load(r)
    v = rel.get("tag_name", "").lstrip("vV")
    if not v or _ver(v) <= _ver(VERSION):
        return None
    assets = {a["name"]: a["url"] for a in rel.get("assets", [])}
    name = next((n for n in assets if n.endswith(".tar.gz")), None)
    asset = assets.get(name)
    return {"version": v, "notes": rel.get("body") or "", "url": rel.get("html_url"),
            "tarball": asset or rel["tarball_url"], "is_asset": bool(asset),
            "sha256": assets.get(f"{name}.sha256")}


def is_git():
    return (APP_DIR / ".git").exists()


def _pruefen(pkg, info, tok=None):
    """Vergleicht das Paket mit der Prüfsumme aus dem Release (release.sh legt sie immer dazu)."""
    if not info.get("sha256"):
        raise RuntimeError("Prüfsumme fehlt im Release, Update nicht eingespielt")
    with _get(info["sha256"], tok, "application/octet-stream") as r:
        soll = (r.read(4096).decode("ascii", "replace").split() or [""])[0].lower()
    if hashlib.sha256(pkg.read_bytes()).hexdigest() != soll:
        raise RuntimeError("Prüfsumme stimmt nicht, Update nicht eingespielt")


def install(info, tok=None):
    """Spielt die neue Version ins Programmverzeichnis ein (danach run_installer)."""
    kit = kit_verwaltet()
    if kit:
        raise RuntimeError(kit_meldung(kit))
    if is_git():
        subprocess.run(["git", "-C", str(APP_DIR), "pull", "--ff-only"],
                       check=True, capture_output=True, text=True, timeout=120)
        return
    with tempfile.TemporaryDirectory() as tmp:
        pkg = Path(tmp) / "pkg.tar.gz"
        accept = "application/octet-stream" if info.get("is_asset") else "application/vnd.github+json"
        with _get(info["tarball"], tok, accept) as r, open(pkg, "wb") as f:
            shutil.copyfileobj(r, f)
        if info.get("is_asset"):  # das Quellarchiv von GitHub (Release ohne Paket) hat keine Prüfsumme
            _pruefen(pkg, info, tok)
        out = Path(tmp) / "x"
        with tarfile.open(pkg) as t:
            t.extractall(out, filter="data")
        src = next((p.parent for p in out.rglob("pwa_tray.py")
                    if (p.parent / "install.sh").exists()), None)
        if not src:
            raise RuntimeError("Paket enthält kein PWA-Tray")
        shutil.copytree(src, APP_DIR, dirs_exist_ok=True)


def run_installer():
    """install.sh losgeloest starten: beendet diese Instanz und startet die neue Version."""
    if kit_verwaltet():
        return
    subprocess.Popen(["bash", str(APP_DIR / "install.sh")], start_new_session=True,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     stdin=subprocess.DEVNULL, cwd=os.path.expanduser("~"))
