#!/usr/bin/env bash
# Entfernt den Synchronisierungs-Client für Microsoft OneDrive. Konten/Cache werden nur auf Nachfrage gelöscht.
set -uo pipefail

# Mit aktiver Ordnersicherung zeigten Desktop, Dokumente und Bilder danach ins Leere
if python3 - "$HOME/.config/onedrive-mint/settings.json" <<'EOF'
import json, sys
try:
    b = json.load(open(sys.argv[1], encoding="utf-8")).get("folder_backup") or {}
except (OSError, ValueError, AttributeError):
    b = {}
sys.exit(0 if b.get("folders") else 1)
EOF
then
    echo "Die Ordnersicherung (Desktop, Dokumente, Bilder) ist noch aktiv." >&2
    echo "Bitte zuerst unter Einstellungen → Sicherung alle Sicherungen beenden, dann erneut ausführen." >&2
    exit 1
fi

"$HOME/.local/bin/onedrive-mint" --quit 2>/dev/null
sleep 3

# Versteckte Einhaengepunkte loesen und die Verknuepfungen ~/OneDrive - … entfernen
MNT="$HOME/.local/state/onedrive-mint/mnt"
for m in "$MNT"/*; do
    [ -d "$m" ] || continue
    if grep -qF " $m " /proc/mounts; then
        fusermount3 -u -z "$m" 2>/dev/null || fusermount -u -z "$m" 2>/dev/null
    fi
done
find "$HOME" -maxdepth 2 -type l -lname "$MNT/*" -delete 2>/dev/null

rm -rf "$HOME/.local/share/onedrive-mint"
rm -f "$HOME/.local/bin/onedrive-mint"
rm -f "$HOME/.local/share/applications/io.github.OneDriveMint.desktop"
rm -f "$HOME/.local/share/applications/io.github.OneDriveMint.odopen.desktop"
rm -f "$HOME/.config/autostart/onedrive-mint.desktop"
rm -f "$HOME/.local/share/nemo-python/extensions/onedrive_mint_nemo.py"
rm -f "$HOME/.local/share/nautilus-python/extensions/onedrive_mint_nautilus.py"
for f in apps/onedrive-mint apps/odm-folder apps/odm-org status/odm-tray-{ok,sync,paused,error,warning,offline,setup} \
         emblems/emblem-odm-{cloud,local,pinned,sync,error}; do
    rm -f "$HOME/.local/share/icons/hicolor/scalable/$f.svg"
done
gtk-update-icon-cache -f -t "$HOME/.local/share/icons/hicolor" >/dev/null 2>&1 || true

read -r -p "Auch Kontodaten (Anmeldung) und lokalen Cache löschen? Nicht hochgeladene Änderungen gehen verloren! [j/N] " ans
if [[ "${ans:-n}" =~ ^[JjYy]$ ]]; then
    if grep -qF " $MNT/" /proc/mounts; then
        echo "Ein OneDrive-Ordner ist noch eingehängt – Kontodaten und Cache bleiben erhalten." >&2
    else
        # --one-file-system: niemals in ein noch eingehaengtes OneDrive hinein loeschen
        STATE="$HOME/.local/state/onedrive-mint"
        rm -rf --one-file-system "$HOME/.config/onedrive-mint" "$HOME/.cache/onedrive-mint"
        if [ -n "$(find "$STATE/gerettet" "$STATE/desktop-ersetzt" -type f -print -quit 2>/dev/null)" ]; then
            # vor dem Verbinden gespeicherte und beim Abgleich ersetzte Dateien, die es nur hier gibt
            find "$STATE" -mindepth 1 -maxdepth 1 ! -name gerettet ! -name desktop-ersetzt \
                -exec rm -rf --one-file-system {} +
            echo "Nicht übernommene oder ersetzte Dateien bleiben in $STATE."
        else
            rm -rf --one-file-system "$STATE"
        fi
    fi
fi
nemo -q >/dev/null 2>&1 || true
echo "Deinstalliert. Leere OneDrive-Ordner in Ihrem Persönlichen Ordner können Sie selbst löschen."
