#!/bin/sh
# Downloads the 4K originals the rounds are cut from into rounds/src (about 300 MB).
# Oleg Yunakov, "Carlos Alcaraz vs. Wu Yibing (2026 US Open)", Wikimedia Commons, CC BY-SA 4.0.
set -e
cd "$(dirname "$0")"; mkdir -p src
for n in 09 13 16; do
  [ -s "src/a$n.webm" ] && continue
  url=$(curl -fsS "https://commons.wikimedia.org/w/api.php?action=query&format=json&prop=imageinfo&iiprop=url&titles=File:Carlos_Alcaraz_vs._Wu_Yibing_(2026_US_Open)_-_$n.webm" | sed -n 's/.*"url":"\([^"]*\)".*/\1/p')
  curl -fL --retry 3 -A "tennis-line-detection/1.0" -o "src/a$n.webm.part" "$url" && mv "src/a$n.webm.part" "src/a$n.webm"
done
