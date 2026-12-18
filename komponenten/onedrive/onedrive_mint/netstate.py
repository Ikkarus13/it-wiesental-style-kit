"""Netzwerkstatus des Systems (GIO NetworkMonitor, unter Linux Mint über NetworkManager).

Ist der Rechner offline, versucht der Client gar nicht erst zu verbinden: kein Neustart von rclone
im Sekundentakt, keine Fehlermeldungen – nur das Leistensymbol zeigt „Offline“. Sobald das Netz
zurück ist, wird sofort neu verbunden.
"""

import threading

from gi.repository import Gio

_monitor = None
_listeners = []
_lock = threading.Lock()


def _get():
    global _monitor
    if _monitor is None:
        try:
            _monitor = Gio.NetworkMonitor.get_default()
            _monitor.connect("network-changed", _changed)
        except Exception:  # noqa: BLE001 - ohne Monitor gilt das Netz als vorhanden
            _monitor = False
    return _monitor


def setup():
    """Im Hauptthread aufrufen, damit die Signale in der Hauptschleife ankommen."""
    _get()


def online():
    """True, solange das System eine Netzverbindung hat (im Zweifel True)."""
    mon = _get()
    if not mon:
        return True
    try:
        if not mon.get_network_available():
            return False
        return mon.get_connectivity() != Gio.NetworkConnectivity.LOCAL
    except Exception:  # noqa: BLE001
        return True


def on_change(callback):
    """callback(online) bei jeder Änderung (im Hauptthread)."""
    with _lock:
        _listeners.append(callback)


def _changed(_mon, _available):
    state = online()
    with _lock:
        listeners = list(_listeners)
    for cb in listeners:
        try:
            cb(state)
        except Exception:  # noqa: BLE001
            pass


# Fehlertexte von rclone/Graph, die nur „kein Netz / Microsoft nicht erreichbar“ bedeuten.
# Sie werden nie als Fehler gemeldet: rclone versucht es selbst erneut.
NETWORK_PATTERNS = (
    "no such host", "server misbehaving", "temporary failure in name resolution",
    "network is unreachable", "network is down", "no route to host", "dial tcp",
    "connection refused", "connection reset", "i/o timeout", "tls handshake",
    "http2: timeout", "timeout awaiting", "client.timeout", "deadline exceeded",
    "context canceled", "unexpected eof", "broken pipe", "keine antwort von microsoft",
)


def is_network_error(text):
    low = (text or "").lower()
    return any(p in low for p in NETWORK_PATTERNS)
