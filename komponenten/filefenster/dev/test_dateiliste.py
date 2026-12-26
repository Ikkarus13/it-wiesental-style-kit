"""Dateiliste an langsamen Orten und mit vielen Bildern (Funde der zweiten Prüfung vom
25.12.2026) – nur auf dem Test-Bildschirm:

    python3 dev/testbildschirm.py :99 &
    DISPLAY=:99 FILEFENSTER_CONFIG_DIR=<scratch>/cfg python3 dev/test_dateiliste.py OUTDIR [TEIL …]

Teile: antworten suche verborgen oeffnen appstart ueberwachung details speicher wolke zufall
Der Zufallslauf ändert Dateien, während einzelne Abfragen hängen, und vergleicht danach
Modell und Festplatte (SAAT und SEKUNDEN als Umgebungsvariablen). Hängende Laufwerke und
OneDrive sind nachgestellt, das Öffnen ist ersetzt. Dateien nur in OUTDIR; gelöscht wird nichts.
"""
import os
import random
import sys
import tempfile
import threading
import time
import types

if os.environ.get("DISPLAY") in (None, "", ":0", ":0.0"):
    sys.exit("Nur auf dem Test-Bildschirm starten (DISPLAY=:99)")
if not os.environ.get("FILEFENSTER_CONFIG_DIR"):
    sys.exit("Nur mit eigenem Einstellungsordner starten (FILEFENSTER_CONFIG_DIR=…)")
os.environ.setdefault("FILEFENSTER_NO_UNIQUE", "1")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import gi  # noqa: E402
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import GdkPixbuf, Gio, GLib, Gtk  # noqa: E402

from filefenster import cloudstatus, folderview, host, mounts, places, theme  # noqa: E402
from filefenster.config import get_config  # noqa: E402

OUT = os.path.abspath(sys.argv[1])
os.makedirs(OUT, exist_ok=True)
ok = total = 0
GFile = type(Gio.File.new_for_path("/x"))
query_info = Gio.File.query_info


class Host(host.FakeHost):
    def _rec(self, *a):
        self.log.append(a)


def check(name, ist, soll=True):
    global ok, total
    total += 1
    ok += ist == soll
    print(f"OK   {name}" if ist == soll else f"FAIL {name}: {ist} statt {soll}", flush=True)


def spin(sec, bis=None):
    end = time.monotonic() + sec
    while time.monotonic() < end and not (bis and bis()):
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        time.sleep(0.003)


def uri(p):
    return Gio.File.new_for_path(p).get_uri()


def ordner(name, dateien=()):
    d = tempfile.mkdtemp(prefix=name + "-", dir=OUT)
    for f in dateien:
        schreibe(f"{d}/{f}")
    return d


def schreibe(p, n=5):
    with open(p, "w") as fh:
        fh.write("x" * n)


def ansicht(d, mode="details", langsam=False):
    c = get_config()
    c.set("view_mode", mode)
    c.set("folder_views", {})
    w = Gtk.Window()
    w.set_default_size(900, 600)
    fv = folderview.FolderView(Host(window=w, location=uri(d)))
    w.add(fv)
    w.show_all()
    if langsam:
        fv._slow_location = lambda: True
    fv.load(uri(d))
    spin(10, lambda: not fv.is_loading())
    spin(0.3)
    return w, fv


def zeilen(fv):
    return sorted(os.path.basename(GLib.filename_from_uri(r[0])[0]) for r in fv.store if r[0])


def haengt(wartezeit):
    """query_info ausserhalb des Hauptthreads um wartezeit(Dateiname) verzögern."""
    def q(self, *a):
        r = None
        try:
            r = query_info(self, *a)
        finally:
            if threading.current_thread() is not threading.main_thread():
                time.sleep(wartezeit(self.get_basename()))
        return r
    GFile.query_info = q


# ======================================================================
def antworten():
    """Eine späte Antwort überschreibt keine neuere, ein Hänger hält die anderen nicht auf."""
    d, weg = ordner("antworten", ["A.txt", "B.txt", "Z.txt"]), ordner("weg")
    w, fv = ansicht(d, langsam=True)
    haengt(lambda n: 2.5 if n == "Z.txt" else 0)
    schreibe(f"{d}/B.txt", 50)
    schreibe(f"{d}/Z.txt", 50)
    spin(0.7)
    check("Hänger bei Z: B ist trotzdem aktuell", fv._entries[uri(f"{d}/B.txt")][1].get_size(), 50)
    os.rename(f"{d}/B.txt", f"{weg}/B.txt")
    schreibe(f"{d}/neu.txt")
    spin(0.7)
    check("Änderungen nach dem Hänger kommen an", zeilen(fv), ["A.txt", "Z.txt", "neu.txt"])
    spin(3.5)
    check("späte Antwort bringt nichts Altes zurück", zeilen(fv), ["A.txt", "Z.txt", "neu.txt"])
    check("die hängende Datei wird nachgeführt", fv._entries[uri(f"{d}/Z.txt")][1].get_size(), 50)
    # gelöscht, während ihre Abfrage läuft; danach wieder da
    haengt(lambda n: 1 if n == "A.txt" else 0)
    schreibe(f"{d}/A.txt", 60)
    spin(0.5)
    os.rename(f"{d}/A.txt", f"{weg}/A.txt")
    spin(1.5)
    check("während der Abfrage gelöscht: bleibt weg", zeilen(fv), ["Z.txt", "neu.txt"])
    os.rename(f"{weg}/A.txt", f"{d}/A.txt")
    spin(2.5)
    check("wieder da: erscheint", zeilen(fv), ["A.txt", "Z.txt", "neu.txt"])
    # F5, während eine Abfrage hängt: der neuere Stand gilt
    fertig = []
    fv._upsert_files([Gio.File.new_for_path(f"{d}/A.txt")], then=fertig.extend)
    spin(0.1)
    fv.reload()
    spin(0.3)
    os.rename(f"{d}/A.txt", f"{weg}/A2.txt")
    spin(2.5)
    check("F5 während der Abfrage", zeilen(fv), ["Z.txt", "neu.txt"])
    GFile.query_info = query_info
    w.destroy()


def suche():
    d = ordner("suche", ["treffer1.txt", "treffer2.txt", "anderes.txt"])
    w, fv = ansicht(d, langsam=True)
    haengt(lambda _n: 0.6)
    schreibe(f"{d}/anderes.txt", 60)
    spin(0.4)
    fv.start_search(uri(d), "treffer")
    spin(2)
    check("Suche: Ordnerabfrage landet nicht in den Treffern", zeilen(fv), ["treffer1.txt", "treffer2.txt"])
    fv.select_all()
    check("Suche: Strg+A nur Treffer", len(fv.get_selected()), 2)
    # Umbenennen (Antwort steht aus), dann Suche nach etwas anderem
    fv.stop_search()
    spin(1.5)
    fv._commit_rename(uri(f"{d}/anderes.txt"), "umbenannt.txt")
    fv.start_search(uri(d), "treffer")
    spin(2.5)
    check("Suche: Umbenanntes nicht untergemischt", zeilen(fv), ["treffer1.txt", "treffer2.txt"])
    # Umbenennen eines Treffers wirkt weiterhin
    fv._commit_rename(uri(f"{d}/treffer1.txt"), "treffer3.txt")
    spin(2.5)
    check("Suche: Treffer umbenannt", zeilen(fv), ["treffer2.txt", "treffer3.txt"])
    GFile.query_info = query_info
    w.destroy()


def fenster(loc):
    from filefenster.window import ExplorerWindow
    app = Gtk.Application(application_id=f"ch.test.t{os.getpid()}", flags=Gio.ApplicationFlags.NON_UNIQUE)
    app.register(None)
    win = ExplorerWindow(app, loc)
    win.show_all()
    spin(1)
    return win


def verborgen():
    """Ein verschwundener Ordner verstellt nur den Tab, der ihn zeigt."""
    d = ordner("verborgen")
    os.makedirs(f"{d}/stick/unten")
    win = fenster(uri(f"{d}/stick"))
    tab = win.current
    tab.navigate(places.THISPC)
    spin(0.5)
    os.rename(f"{d}/stick", f"{d}/weg1")
    spin(1.2)
    check("verborgener Ordner weg: Tab bleibt auf Dieser PC", tab.location, places.THISPC)
    tab.navigate(uri(f"{d}/weg1/unten"))
    spin(0.5)
    win.new_tab(places.HOME, select=True)
    os.rename(f"{d}/weg1/unten", f"{d}/weg2")
    spin(1.2)
    check("Ordner weg, Tab im Hintergrund: eine Ebene höher", tab.location, uri(f"{d}/weg1"))
    win.destroy()


def oeffnen():
    """Doppelklick auf einem langsamen Laufwerk: nicht im Hauptthread, einmal, der Reihe nach."""
    d = ordner("oeffnen", ["1.txt", "2.txt", "3.txt", "4.txt"])
    tabelle, mounts._table = mounts._table, lambda: {"/": "ext4", d: "fuse.rclone"}
    offen, faeden, probe, start = [], [], host._probe, host._launch_default
    warten = {"1.txt": 0.6, "4.txt": 5}

    def langsam(gf):
        faeden.append(threading.current_thread() is threading.main_thread())
        time.sleep(warten.get(gf.get_basename(), 0.05))
        return probe(gf)
    host._probe, host._launch_default = langsam, lambda gf: offen.append(gf.get_basename())
    dateien = [Gio.File.new_for_path(f"{d}/{n}.txt") for n in "1234"]
    t = time.monotonic()
    for gf in dateien[:3] + dateien[:2]:        # ungeduldig nochmals geklickt
        host.launch_file(gf, None)
    check("Öffnen blockiert nicht", time.monotonic() - t < 0.2)
    spin(1.2)
    check("Öffnen: einmal und der Reihe nach", offen, ["1.txt", "2.txt", "3.txt"])
    check("Öffnen: im Hilfsthread", faeden, [False] * 3)
    host.launch_file(dateien[0], None)
    spin(0.8)
    check("Öffnen: danach geht es wieder", offen[3:], ["1.txt"])
    offen.clear()
    host.launch_file(dateien[3], None)
    host.launch_file(dateien[1], None)
    spin(3)
    check("Öffnen: Hänger hält andere nur kurz auf", offen, ["2.txt"])
    spin(3)
    check("Öffnen: Hänger kommt auch noch", offen, ["2.txt", "4.txt"])
    # Skript: Rückfrage im Hauptthread, eine nach der anderen
    skripte = []
    for n in ("x.sh", "y.sh"):
        schreibe(f"{d}/{n}")
        with open(f"{d}/{n}", "w") as fh:
            fh.write("#!/bin/sh\ntrue\n")
        os.chmod(f"{d}/{n}", 0o755)
        skripte.append(Gio.File.new_for_path(f"{d}/{n}"))
    fragen, tiefe, ask = [], [0], host._ask

    def frage(_p, text, *_a, **_k):
        tiefe[0] += 1
        spin(0.4)               # Rückfrage steht offen, Hauptschleife läuft
        fragen.append((text.split("“")[0][1:], tiefe[0], threading.current_thread() is threading.main_thread()))
        tiefe[0] -= 1
        return 2
    host._ask = frage
    for gf in skripte:
        host.launch_file(gf, None)
    spin(2)
    check("Skripte: Rückfragen nacheinander", fragen, [("x.sh", 1, True), ("y.sh", 1, True)])
    host._probe, host._launch_default, host._ask = probe, start, ask
    # letztes Fenster schon zu: das Programm läuft weiter, bis die Datei wirklich startet
    halt, fertig, echt = [], [], host.Gio
    app = types.SimpleNamespace(hold=lambda: halt.append(1), release=lambda: halt.append(-1))
    info = types.SimpleNamespace(launch_default_for_uri_async=lambda *a: fertig.append(a[3]),
                                 launch_default_for_uri_finish=lambda _r: True)
    host.Gio = types.SimpleNamespace(Application=types.SimpleNamespace(get_default=lambda: app),
                                     AppInfo=info)
    try:
        host._launch_default(dateien[0])
        check("Öffnen: Programm bleibt bis zum Start", halt, [1])
        fertig[0](None, None)
        check("Öffnen: danach darf es enden", halt, [1, -1])
    finally:
        host.Gio = echt
    mounts._table = tabelle


def appstart():
    """Dateien von aussen öffnen („Im Ordner anzeigen“): je Ordner ein Fenster."""
    from filefenster.app import FileFensterApp
    d = ordner("appstart", ["a.txt", "b.txt"])
    os.makedirs(f"{d}/unter")
    tabelle, mounts._table = mounts._table, lambda: {"/": "ext4", d: "fuse.rclone"}
    app, rufe, haupt = FileFensterApp(), [], []
    app._new_window = lambda loc: rufe.append((loc, None))
    app._reveal_in_new_window = lambda loc, uris: rufe.append((loc, sorted(uris)))
    GFile.query_info = lambda self, *a: haupt.append(self.get_basename()) or query_info(self, *a)
    app.do_open([Gio.File.new_for_path(f"{d}/{n}") for n in ("a.txt", "unter", "b.txt")], 3, "")
    check("Start mit Dateien: fragt nicht im Hauptthread", (haupt, rufe), ([], []))
    spin(1)
    GFile.query_info = query_info
    check("Start mit Dateien: ein Fenster je Ordner", sorted(rufe, key=str),
          sorted([(uri(f"{d}/unter"), None), (uri(d), [uri(f"{d}/a.txt"), uri(f"{d}/b.txt")])], key=str))
    mounts._table = tabelle


def ueberwachung():
    d, d2 = ordner("ueberwachung", ["a.txt"]), ordner("daneben", ["b.txt"])
    os.symlink(d, f"{OUT}/link-{os.path.basename(d)}")
    tabelle, mounts._table = mounts._table, lambda: {"/": "ext4", d: "fuse.rclone"}
    mounts._recent = (0.0, {})
    check("Verknüpfung aufgelöst, ohne das Laufwerk zu fragen",
          mounts.real(f"{OUT}/link-{os.path.basename(d)}/x/../y"), f"{d}/y")
    faeden, anmelden = [], Gio.File.monitor_directory

    def monitor(self, *a):
        faeden.append(threading.current_thread() is threading.main_thread())
        return anmelden(self, *a)
    GFile.monitor_directory = monitor
    haengt(lambda n: 0.8 if n == os.path.basename(d) else 0)
    w, fv = ansicht(d2)
    check("Überwachung: lokal sofort", faeden, [True])
    t = time.monotonic()
    fv.load(uri(d))
    check("Überwachung: Laden blockiert nicht", time.monotonic() - t < 0.3)
    schreibe(f"{d}/waehrenddessen.txt")
    spin(2)
    check("Überwachung: im Hilfsthread", faeden, [True, False])
    schreibe(f"{d}/danach.txt")
    spin(1)
    check("Überwachung: alle Änderungen da", zeilen(fv), ["a.txt", "danach.txt", "waehrenddessen.txt"])
    fv.load(uri(d))
    fv.reload()                 # F5, bevor die Überwachung steht
    spin(2.5)
    schreibe(f"{d}/f5.txt")
    spin(1)
    check("Überwachung: F5 davor", (len(zeilen(fv)), fv.is_loading()), (4, False))
    fv.load(uri(d))
    fv.load(uri(d2))            # weggegangen, bevor die Überwachung steht
    spin(2)
    schreibe(f"{d}/fremd.txt")
    schreibe(f"{d2}/c.txt")
    spin(1)
    check("Überwachung: weggegangen", zeilen(fv), ["b.txt", "c.txt"])
    GFile.monitor_directory, GFile.query_info, mounts._table = anmelden, query_info, tabelle
    w.destroy()


def details():
    from filefenster.detailspane import DetailsPane
    d = ordner("details", ["a.txt"])
    gf = Gio.File.new_for_path(f"{d}/a.txt")
    w = Gtk.Window()
    pane = DetailsPane(Host(window=w, location=uri(d)))
    w.add(pane)
    w.show_all()

    def kaputt(self, *_a):
        raise GLib.Error.new_literal(Gio.io_error_quark(), "Zeitüberschreitung", Gio.IOErrorEnum.TIMED_OUT)
    GFile.query_info = kaputt
    pane.show_items(uri(d), [gf])
    spin(0.5)
    check("Details: nicht lesbar", pane.stack.get_visible_child_name(), "placeholder")
    GFile.query_info = query_info
    pane.show_items(uri(d), [gf])
    spin(0.5)
    check("Details: beim nächsten Mal da", (pane.stack.get_visible_child_name(), pane.name.get_text()),
          ("content", "a.txt"))
    w.destroy()


# ---------------------------------------------------------------------- Speicher
def bilder(n):
    d = ordner("bilder")
    pb = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 400, 400)
    for i in range(n):
        pb.fill((i * 7919 & 0xffffff) << 8 | 0xff)
        pb.savev(f"{d}/b{i:04}.jpg", "jpeg", [], [])
    return d


def rss():
    with open("/proc/self/status") as fh:
        return next(int(z.split()[1]) for z in fh if z.startswith("VmRSS")) // 1024


def modell_mb(fv):
    """Was Modell, Vorschauspeicher und Emblem-Varianten zusammen halten (jedes Bild einmal)."""
    alle = {hash(r[2]): r[2].get_byte_length() for r in fv.store if r[2] is not None}
    alle.update((hash(p), p.get_byte_length()) for p, _n in fv._thumbs.cache.values())
    alle.update((hash(p), p.get_byte_length()) for k, v in cloudstatus._over.items() for p in (k[0], v))
    return sum(alle.values()) >> 20


def durchrollen(d, grenze_modell, name):
    erzeugt, mach = [], folderview._make_thumbnail
    folderview._make_thumbnail = lambda job: erzeugt.append(job["uri"]) or mach(job)

    def ruhe():
        n = -1
        while n != len(erzeugt):
            n = len(erzeugt)
            spin(0.5)

    def sichtbar():
        a, b = (p.get_indices()[0] for p in fv.iv.get_visible_range()[-2:])
        return [fv.store[i] for i in range(a, b + 1)]

    def bild_da(r):                # Vorschau statt Dateisymbol
        return r[2] is not None and fv._thumbs.cached((r[0], 256, folderview.mtime_of(r[3]))) is not None \
            and r[2].get_width() == 256 and r[2].get_height() == 256 and r[2] is not symbol
    vorher = rss()
    w, fv = ansicht(d, "xl")
    symbol = folderview.icons.gicon_pixbuf(fv.store[len(fv.store) - 1][3].get_icon(), 256)
    ruhe()
    n = len(fv.store)
    check(f"{name}: nur Sichtbares und Rand erzeugt", len(erzeugt) < 150)
    check(f"{name}: Sichtbares hat Vorschaubilder", all(map(bild_da, sichtbar())))
    adj = fv._scroll_adj()
    hoch, ohne = 0, 0
    y, seite = 0, adj.get_page_size()
    while y < adj.get_upper() - seite:
        y += seite * 0.8
        adj.set_value(y)
        spin(0.35)
        hoch = max(hoch, modell_mb(fv))
    ruhe()
    check(f"{name}: am Ende Vorschaubilder", all(map(bild_da, sichtbar())))
    check(f"{name}: alle {n} einmal erzeugt", len(set(erzeugt)) > n * 0.9)
    print(f"--   {name}: Modell höchstens {hoch} MB, Prozess {vorher} → {rss()} MB")
    check(f"{name}: Modell bleibt unter {grenze_modell} MB", hoch <= grenze_modell)
    # kurz zurück: Bilder sind ohne Warten da
    for _i in range(4):
        adj.set_value(adj.get_value() - seite * 0.8)
        spin(0.02)
        ohne += sum(not bild_da(r) for r in sichtbar())
    check(f"{name}: kein Flackern beim Zurückrollen", ohne, 0)
    ruhe()
    erzeugt.clear()
    fv.reload()
    spin(8, lambda: not fv.is_loading())
    check(f"{name}: F5 zeigt die Bilder sofort", all(map(bild_da, sichtbar())))
    ruhe()
    check(f"{name}: F5 erzeugt nichts neu", len(erzeugt), 0)
    voll = rss()
    w.destroy()
    del w
    spin(0.5)
    check(f"{name}: Tab zu, Speicher frei", (modell_mb(fv), fv._thumbs._bytes), (0, 0))
    print(f"--   {name}: Prozess nach dem Schliessen {voll} → {rss()} MB")
    folderview._make_thumbnail = mach


def speicher():
    grenze = folderview.THUMB_BYTES >> 20
    durchrollen(bilder(3000), grenze + 8, "3000 Bilder")


def wolke():
    """Dasselbe mit OneDrive-Emblemen (jede Zeile hält eine eigene Kopie)."""
    alt = cloudstatus.in_cloud, cloudstatus.state, cloudstatus.pixbuf
    em = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, True, 8, 32, 32)
    em.fill(0xff0000ff)
    cloudstatus.in_cloud, cloudstatus.state, cloudstatus.pixbuf = (
        lambda _p: True, lambda _p, _d: "local", lambda _s, _g: em)
    grenze = (folderview.THUMB_BYTES + cloudstatus.OVER_BYTES) >> 20
    durchrollen(bilder(1000), grenze + 8, "OneDrive")
    check("OneDrive: Embleme begrenzt", cloudstatus._over_bytes <= cloudstatus.OVER_BYTES)
    cloudstatus.in_cloud, cloudstatus.state, cloudstatus.pixbuf = alt


# ---------------------------------------------------------------------- Zufall
def zufall():
    saat, sekunden = int(os.environ.get("SAAT", "31")), float(os.environ.get("SEKUNDEN", "45"))
    R, J = random.Random(saat), random.Random(saat + 1)
    d, weg = ordner("zufall", [f"f{i:03}.txt" for i in range(R.choice([5, 60]))]), ordner("zufallweg")
    w, fv = ansicht(d, R.choice(["details", "large"]), langsam=True)
    haengt(lambda _n: 1.2 if J.random() < 0.08 else 0.002)
    n, runde, fehler, t0 = 1000, 0, [], time.monotonic()

    def name():
        nonlocal n
        n += 1
        return f"{R.choice('abgxz')}{n}.txt"
    while time.monotonic() - t0 < sekunden:
        runde += 1
        da = zeilen(fv)
        gewaehlt = set(R.sample(da, min(len(da), R.choice([0, 1, 3]))))
        fv._select_keys([uri(f"{d}/{x}") for x in gewaehlt]) if gewaehlt else fv.select_none()
        for _i in range(R.choice([5, 25, 40])):
            fs, was = os.listdir(d), R.random()
            if was < .3 or not fs:
                schreibe(f"{d}/{name()}", R.randrange(1, 90000))
            elif was < .5:
                os.rename(f"{d}/{R.choice(fs)}", f"{weg}/{name()}")
            elif was < .65:
                os.rename(f"{d}/{R.choice(fs)}", f"{d}/{name()}")
            elif was < .8:
                schreibe(f"{d}/{R.choice(fs)}", R.randrange(1, 90000))
            elif was < .97:
                schreibe(f"{weg}/tmp", R.randrange(1, 90000))
                os.replace(f"{weg}/tmp", f"{d}/{R.choice(fs)}")
            else:
                fv.reload()
            spin(R.random() * .15)
        spin(4)
        platte = {f: os.path.getsize(f"{d}/{f}") for f in os.listdir(d)}
        modell = {i.get_name(): i.get_size() for _g, i in (fv._entries[k] for k in fv._rows)}
        if modell != platte:
            fehler.append((runde, "Modell", sorted(modell.items() ^ platte.items())[:4]))
        if zeilen(fv) != sorted(platte):
            fehler.append((runde, "Zeilen", sorted(set(platte) ^ set(zeilen(fv)))[:4]))
        fremd = {g.get_basename() for g in fv.get_selected()} - gewaehlt
        if fremd:
            fehler.append((runde, "Auswahl", sorted(fremd)[:3]))
    GFile.query_info = query_info
    check(f"Zufallslauf Saat {saat}, {runde} Runden: Modell = Festplatte", fehler, [])
    w.destroy()


theme.setup()
TEILE = [antworten, suche, verborgen, oeffnen, appstart, ueberwachung, details, speicher, wolke, zufall]
for teil in TEILE:
    if not sys.argv[2:] or teil.__name__ in sys.argv[2:]:
        try:
            teil()
        except Exception:
            import traceback
            traceback.print_exc()
            total += 1
print(f"{ok}/{total} OK", flush=True)
sys.exit(0 if ok == total else 1)
