#!/bin/bash
# Neue Version veröffentlichen:   ./tools/release.sh 1.1.0
#
# Voraussetzung: In CHANGELOG.md steht ein Abschnitt «## 1.1.0», alles andere ist committet.
# Setzt die Version in version.py, baut dist/emoji-panel-<version>.tar.gz, committet, taggt,
# pusht und legt das GitHub-Release an. Installierte Panels finden es bei der nächsten Update-Suche.
# Liegt release_key.pem im Projekt, wird das Paket dazu signiert (.sha256, .sig).
# Privater Schlüssel: ${EMOJIPANEL_SIGNING_KEY:-~/.config/emoji-panel-release/signing-key.pem}
set -euo pipefail
cd "$(dirname "$0")/.."

VERSION="${1:?Version angeben, z. B. ./tools/release.sh 1.1.0}"
[[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "Version im Format X.Y.Z angeben." >&2; exit 1; }
git rev-parse "v$VERSION" >/dev/null 2>&1 && { echo "v$VERSION gibt es schon." >&2; exit 1; }
[ -z "$(git status --porcelain)" ] || { echo "Bitte zuerst alle Änderungen committen (auch neue Dateien)." >&2; exit 1; }

# Mit öffentlichem Schlüssel im Projekt: ohne passenden privaten kein Release
PUB="release_key.pem"
KEY="${EMOJIPANEL_SIGNING_KEY:-$HOME/.config/emoji-panel-release/signing-key.pem}"
if [ -f "$PUB" ]; then
    [ -f "$KEY" ] || { echo "Signaturschlüssel fehlt: $KEY" >&2; exit 1; }
    diff -q <(openssl pkey -in "$KEY" -pubout) "$PUB" >/dev/null \
        || { echo "Signaturschlüssel passt nicht zu $PUB." >&2; exit 1; }
fi

NOTES="$(awk -v v="$VERSION" '$0 == "## " v {f = 1; next} /^## / {f = 0} f' CHANGELOG.md | sed '/./,$!d')"
[ -n "$NOTES" ] || { echo "In CHANGELOG.md fehlt der Abschnitt «## $VERSION»." >&2; exit 1; }

echo "VERSION = '$VERSION'" > version.py
git diff --quiet || git commit -qam "Version $VERSION"

PACKAGE="dist/emoji-panel-$VERSION.tar.gz"
mkdir -p dist
git archive --format=tar.gz --prefix="emoji-panel-$VERSION/" -o "$PACKAGE" HEAD

FILES=("$PACKAGE")
if [ -f "$PUB" ]; then
    (cd dist && sha256sum "$(basename "$PACKAGE")" > "$(basename "$PACKAGE").sha256")
    openssl pkeyutl -sign -inkey "$KEY" -rawin -in "$PACKAGE" -out "$PACKAGE.sig"
    openssl pkeyutl -verify -pubin -inkey "$PUB" -rawin -in "$PACKAGE" -sigfile "$PACKAGE.sig" >/dev/null
    FILES+=("$PACKAGE.sha256" "$PACKAGE.sig")
fi

git tag -a "v$VERSION" -m "Version $VERSION"
git push -q origin HEAD --follow-tags
gh release create "v$VERSION" "${FILES[@]}" --title "Emoji-Panel $VERSION" --notes "$NOTES"
echo "Veröffentlicht: v$VERSION"
