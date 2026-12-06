# Deutschlandkarte

Interaktive Karte von Deutschland mit Bundesländern, Regierungsbezirken, Kreisen und Gemeinden.

- `index.html`: die Karte, mit MapLibre GL (WebGL) und semantischem Zoom
- `leaflet.html`: frühere Version (Leaflet + D3-SVG, Ebenenwechsel per Klick),
  nutzt die Rohdaten in `topojson/` und wird nicht deployt

## Funktionen

- **Semantischer Zoom:** Länder, Regierungsbezirke, Kreise und Gemeinden blenden je
  nach Zoomstufe ineinander über. Die Schwellen richten sich nach der Bildschirmgröße.
  Regierungsbezirke gibt es nur in Bayern, Baden-Württemberg, Hessen und
  Nordrhein-Westfalen; sie werden aus den Kreisen zusammengesetzt (3. Stelle des
  Regionalschlüssels).
- **Reinfliegen:** Ein Klick fliegt sanft auf die Fläche, die Umgebung wird
  aufgehellt, bleibt aber sichtbar. `Esc` oder ↑ geht eine Ebene hoch.
- **Info-Feld** mit Pfad (Deutschland › Land › Kreis), Fläche, Kfz-Kennzeichen
  und Wikipedia-Kurztext.
- **Suche** über alle Länder, Kreise und Gemeinden (auch „Muenchen“ findet München).
- **Kennzeichen-Modus** zeigt die Kreise als Nummernschilder.
- Die Kartenposition steht in der URL und lässt sich teilen.
- Hintergrundkarte: [OpenFreeMap](https://openfreemap.org) (kostenlos, ohne Schlüssel).

## Daten

Die Dateien in `daten/` werden aus `topojson/` erzeugt:

```bash
cd werkzeuge && npm install && node daten_bauen.mjs
```

Das Skript entfernt Wasserflächen, fügt mehrteilige Gemeinden zusammen, berechnet
Labelpunkte und schreibt die Gemeinden pro Bundesland in eine eigene Datei. Die
Karte lädt sie erst, wenn man in das Land hineinzoomt.

## Lokal starten

```bash
python3 -m http.server 8773
```

Dann http://localhost:8773/ öffnen.

## Deploy

Jeder Push auf `main`, der `index.html`, `daten/` oder `deploy/` ändert, spielt die
Karte per GitHub Actions nach IONOS (`/deutschland`, https://th-mayer.com/deutschland/).
Siehe `.github/workflows/deploy.yml`. Benötigt die Repo-Secrets `IONOS_SFTP_HOST`,
`IONOS_SFTP_USER` und `IONOS_SFTP_PASSWORD`.
