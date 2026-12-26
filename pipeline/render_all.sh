#!/bin/bash
# Renders every sequence on the site, most visible first. Finished frames are kept: stop it and start it again at will.
cd "$(dirname "$0")/.." || exit 1
PY=${BL:-python3}
while read -r scene shape frames px spp; do
  [ -z "$scene" ] && continue
  "$PY" pipeline/film.py "$scene" "$shape" "$frames" "$px" "$spp" 2>&1 | grep -E --line-buffered "built|rendered|Error"
done <<'L'
hero wide 40 1920 11
codice wide 20 1920 10
tirreno wide 20 1920 13
doppiofuso wide 20 1920 10
lungarno wide 20 1920 10
calibre wide 64 1200 14
floor wide 24 1920 8
finish wide 14 1920 12
blue wide 14 1920 10
hero tall 20 900 11
codice tall 14 900 10
tirreno tall 14 900 13
doppiofuso tall 14 900 10
lungarno tall 14 900 10
calibre tall 48 900 14
floor tall 14 900 8
finish tall 10 900 12
blue tall 10 900 10
L
echo all rendered
