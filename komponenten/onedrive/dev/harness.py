"""Testumgebung: eigenes HOME im Temp-Ordner, statt OneDrive ein lokaler Ordner (rclone alias).

Kein Netz, keine Fenster, kein Zugriff auf die installierte Version. Der Temp-Ordner bleibt nach
dem Lauf absichtlich liegen (nie automatisch loeschen, wo etwas eingehaengt sein koennte).
Braucht rclone und fuse3. Start: python3 dev/test_desktop.py bzw. python3 dev/test_mount.py
"""

import os
import subprocess
import sys
import tempfile
import time
import traceback

sys.dont_write_bytecode = True
ROOT = tempfile.mkdtemp(prefix="cloud-sync-test-")
HOME = os.path.join(ROOT, "home")
CLOUD = os.path.join(ROOT, "cloud")
DESK = os.path.join(HOME, "Desktop")
TRASH = os.path.join(HOME, ".local/share/Trash")
for d in (HOME, CLOUD, DESK, TRASH + "/files", TRASH + "/info"):
    os.makedirs(d)
os.environ.update(HOME=HOME, XDG_CONFIG_HOME=HOME + "/.config", XDG_CACHE_HOME=HOME + "/.cache",
                  XDG_STATE_HOME=HOME + "/.local/state", XDG_DATA_HOME=HOME + "/.local/share",
                  DBUS_SESSION_BUS_ADDRESS="unix:path=/nonexistent", GSETTINGS_BACKEND="memory")
os.environ.pop("DISPLAY", None)
os.environ.pop("WAYLAND_DISPLAY", None)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from onedrive_mint import config, engine, folders, netstate, rclone  # noqa: E402

for p in (config.CONFIG_DIR, config.CACHE_DIR, config.STATE_DIR, folders.USER_DIRS):
    assert p.startswith(ROOT + "/"), p
netstate.online = lambda: True
folders.set_user_dir = lambda *a: None
folders._set_autoupdate = lambda *a: None

failed = []
notes = []


def check(text, ok):
    print(("OK      " if ok else "FEHLER  ") + text, flush=True)
    if not ok:
        failed.append(text)


def new_engine():
    acc = config.Account(id="test", kind="business", org="Test", drive_id="x",
                         mount_path=HOME + "/OneDrive - Test")
    os.makedirs(config.account_dir("test"))
    with open(config.account_rclone_conf("test"), "w") as f:
        f.write(f"[test]\ntype = alias\nremote = {CLOUD}\n")
    eng = engine.Engine(config.Settings(), lambda: None, lambda p: None, lambda *a: notes.append(a))
    rt = eng.runtimes["test"] = engine.AccountRuntime(eng, acc)
    return eng, rt


def wait(cond, seconds=30):
    end = time.time() + seconds
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.1)
    return False


def mounted(rt):
    return bool(rt.mount and rt.mount.running)


def rclone_pids():
    pids = []
    for p in filter(str.isdigit, os.listdir("/proc")):
        try:
            with open(f"/proc/{p}/cmdline") as f:
                cmd = f.read()
        except OSError:
            continue
        if ROOT in cmd and "rclone" in cmd.split("\0")[0]:
            pids.append(int(p))
    return pids


def write(path, text="x"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


def finish(eng):
    if sys.exc_info()[0]:            # sys.exit unten wuerde einen Abbruch sonst verschlucken
        traceback.print_exc()
        failed.append("Abbruch")
    eng._stop.set()
    eng.backup.stop()
    for rt in eng.runtimes.values():
        if rt.mount:
            rt.mount.stop()
    for pid in rclone_pids():
        os.kill(pid, 15)
    wait(lambda: not rclone_pids(), 10)
    real = os.path.join(config.MOUNT_DIR, "test")
    if rclone.is_mounted(real):
        subprocess.run([rclone.fusermount(), "-u", "-z", real])
    print(f"\n{len(failed)} Fehler. Testordner: {ROOT}")
    sys.exit(1 if failed else 0)
