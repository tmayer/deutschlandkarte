# Deutschlandkarte

Interaktive Karte von Deutschland mit Bundesländern, Regierungsbezirken, Kreisen und Gemeinden.

- `index.html`: die Karte, mit MapLibre GL (WebGL) und semantischem Zoom
- `leaflet.html`: frühere Version (Leaflet + D3-SVG, Ebenenwechsel per Klick),
  nutzt die Rohdaten in `topojson/` und wird nicht deployt

## Funktionen

- **Semantischer Zoom:** Länder, Regierungsbezirke, Kreise und Gemeinden blenden je
  nach Zoomstufe ineinander über. Die Schwellen richten sich nach der Bildschirmgröße.
  Regierungsbezirke gibt es nur in Bayern, Baden-Württemberg, Hessen und
  Nordrhein-Westfalen.
- **Reinfliegen:** Ein Klick fliegt sanft auf die Fläche, die Umgebung wird
  ausgegraut, bleibt aber in ihren Farben erkennbar. Ist ein Kreis gewählt,
  erscheinen nur dessen Gemeinden; die Nachbarkreise bleiben einfache Flächen.
- **Einwohner-Modus** (Button mit Balken oder `E`): Jede Ebene wird nach
  Einwohnern eingefärbt, je mehr, desto dunkler (logarithmisch, eigene Skala je
  Ebene). Das Info-Feld zeigt die Legende, die fünf größten Gebiete eine Ebene
  tiefer und bei einer Gemeinde ihren Platz im Kreis.
- **Tastenkürzel (Desktop):** `↑` oder `Esc` eine Ebene hoch, `F` Suche,
  `H` ganz Deutschland, `D` Kennzeichen an/aus, `E` Einwohner-Modus,
  `K` Kreisstädte an/aus,
  `I` Info-Feld auf/zu. `Leertaste` setzt hinter jeden Namen im Bild eine Zahl;
  die Zahl tippen springt dorthin wie ein Klick (ab 10 zweistellig, die zweite
  Ziffer innerhalb einer Sekunde). Nochmal `Leertaste` oder `Esc` blendet sie aus.
  `?` zeigt alle Tastenkürzel in einem Fenster.
- **Kreisstädte:** Auf Kreisebene markiert ein Ring mit Punkt die Kreisstadt
  jedes Landkreises (immer sichtbar; ihr Name daneben, wo Platz ist; liegt der
  Kreisname auf der Stadt, rückt er direkt darüber oder darunter), auf
  Gemeindeebene steht das Zeichen über ihrem Namen. Der Knopf mit dem
  Ring (oder `K`) blendet die Markierung aus und wieder ein. Das
  Info-Feld eines Kreises nennt die Kreisstadt (mit Link), das einer
  Kreisstadt sagt „Kreisstadt“. Liegt der Sitz in einer kreisfreien Stadt
  nebenan (Landkreis Karlsruhe → Karlsruhe), steht das bei beiden.
- **Info-Feld** mit Pfad (Deutschland › Land › Kreis), Fläche, Kfz-Kennzeichen
  und Wikipedia-Kurztext.
- **Bekannt für:** Unter dem Wikipedia-Text stehen Persönlichkeiten (dort
  geboren), Firmen und Marken (Sitz oder Gründung), Sehenswertes und
  Geschichte (Schlachten, Verträge, Anschläge, Brände … mit Jahr), sortiert
  nach der Zahl der Wikipedia-Sprachversionen. Bei einer Gemeinde je drei, bei
  Kreisen, Bezirken und Ländern die fünf bekanntesten aus allen ihren Gemeinden.
  Auch Einträge mit nur einem deutschen Wikipedia-Artikel zählen, damit kleine
  Orte nicht leer bleiben; sie stehen hinter den bekannteren.
- **Ortsteile:** Bei einer Gemeinde stehen ihre Dörfer und Stadtteile mit
  eigenem Wikipedia-Artikel (die bekanntesten zuerst); ein Klick zeigt den
  Kurztext, etwa Steinsfurt bei Sinsheim.
- **Namen nach Einwohnern:** Länder- und Bezirksnamen stehen immer alle. Kreis- und
  Gemeindenamen stehen so viele, wie Platz haben, die einwohnerstärksten zuerst
  (Kreisstädte vor den anderen Gemeinden); beim Hineinzoomen kommen weitere dazu.
  Bei Platzmangel weichen Namen neben ihren Punkt aus, kleine Gebiete bekommen
  kleinere Schrift.
- **Suche** über alle Länder, Kreise, Gemeinden und Ortsteile (auch „Muenchen“ findet München).
  Ein Ortsteil führt zu seiner Gemeinde und zeigt dort seinen Kurztext.
- **Kennzeichen-Modus** zeigt die Kreise als Nummernschilder, alle gleich groß.
  Auf Deutschland-, Landes- und Bezirksebene erst die einwohnerstärksten Kreise
  (statt der Ländernamen), ab Kreisebene so viele, wie Platz haben.
  Auf Gemeindeebene stehen Altkennzeichen an ihrem Ort, und die Gebiete der
  Kennzeichen eines Kreises sind unterschiedlich dunkel getönt.
- **Postleitzahlen und Vorwahlen** (Brief- und Telefon-Knopf oder `P`/`V`) zeigen
  statt der Namen die Gebiete mit gleichen Anfangsziffern: in der
  Gesamtansicht `7…` bzw. `07…`, mit jeder Zoomstufe eine Ziffer mehr
  (`70…`, `705…`), auf Gemeindeebene die PLZ bzw. Haupt-Vorwahl jeder
  Gemeinde, die einwohnerstärksten zuerst, so viele, wie Platz haben. Das
  Infofeld einer Gemeinde nennt beide.
- Die Kartenposition steht in der URL und lässt sich teilen.
- Hintergrundkarte: [OpenFreeMap](https://openfreemap.org) (kostenlos, ohne Schlüssel).
- Grenzen: VG25 des BKG, auch aus der Nähe passend zu den Straßen.

## Daten

Die Flächen stammen aus den **Verwaltungsgebieten 1:25 000 (VG25)** des BKG
(© BKG, Stand 31.12.2025, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)).

- `daten/karte.pmtiles`: Vektor-Kacheln mit den Formen aller Ebenen. Die Karte
  lädt per HTTP-Range-Anfrage nur die Kacheln im Bild, grob von weit weg, fein
  aus der Nähe.
- `daten/uebersicht.json`: vereinfachte Formen der Länder, Regierungsbezirke
  und Kreise (TopoJSON, etwa 300 KB gepackt). Bis Zoomstufe 10 zeichnet die
  Karte diese Ebenen daraus statt aus den Kacheln; die Datei bleibt im
  Speicher, so bleibt beim Herauszoomen und bei Sprüngen nichts leer.
- `daten/gebiete.json`: Länder, Regierungsbezirke und Kreise (Name, Labelpunkt,
  Ausdehnung, Fläche, Kennzeichen), ohne Formen
- `daten/gemeinden/<Land>.json`: dasselbe für die Gemeinden, pro Land nachgeladen
- `daten/suche.json`: Suchindex
- `daten/ortsteile.json`: Ortsteile je Gemeinde für die Suche (aus `werkzeuge/ortsteile.py`)
- `daten/kennzeichen.json`: wo jedes Kfz-Kennzeichen auf Gemeindeebene steht
- `daten/bekannt/<Land>.json`: Persönlichkeiten, Firmen, Sehenswertes, Ereignisse und Ortsteile je Gemeinde

Kennzeichen und Wikipedia-Links kommen aus den älteren Dateien in `topojson/`
und werden über den Regionalschlüssel zugeordnet.

Neu bauen (dauert einige Minuten):

```bash
brew install gdal tippecanoe
# VG25 laden und entpacken, z. B. nach ~/Documents/deutschlandkarte_rohdaten/vg25/
#   https://daten.gdz.bkg.bund.de/produkte/vg/vg25_ebenen/aktuell/vg25.utm32s.gpkg.zip
cd werkzeuge && npm install && node vg25_bauen.mjs [Pfad/zu/DE_VG25.gpkg]
node uebersicht.mjs     # daten/uebersicht.json aus den Zwischendateien
```

Danach die Einwohnerzahlen eintragen. Sie kommen aus dem Gemeindeverzeichnis
des Statistischen Bundesamts (GV-ISys, „Gemeinden in Deutschland nach Fläche,
Bevölkerung und Postleitzahl“, Datenlizenz Deutschland 2.0, aktuell
Bevölkerung am 31.12.2025):

```bash
# https://www.destatis.de/DE/Themen/Laender-Regionen/Regionales/Gemeindeverzeichnis/Administrativ/Archiv/GVAuszugQ/AuszugGV3QAktuell.xlsx
#   z. B. nach ~/Documents/deutschlandkarte_rohdaten/destatis/
python3 werkzeuge/einwohner.py [Pfad/zu/AuszugGV3QAktuell.xlsx]
```

Dann die Kennzeichen-Orte neu setzen. Das Skript liest die Herkunftsorte
der Altkennzeichen aus der Wikipedia-„Liste der Kfz-Kennzeichen in
Deutschland“ (HMÜ → Hann. Münden). Codes, die dort stehen, in den älteren
Kreisdaten aber fehlen (etwa BR für Bruchsal), ergänzt es in
`daten/gebiete.json`. Jede Gemeinde bekommt außerdem das
Kennzeichen des nächstgelegenen Kennzeichen-Orts ihres Kreises (`KZ`, `ZI`
in `daten/gemeinden/`). Das nähert die früheren Kreise nur grob an:

```bash
python3 werkzeuge/kennzeichen_orte.py
```

Die Kreisstädte (Sitz jedes Landkreises, `SZ`/`SN`/`SP` in
`daten/gebiete.json`, `KS` bei der Gemeinde) kommen aus Wikidata; fehlende
oder doppelte Angaben sind im Skript festgelegt. Die Antwort wird in
`../deutschlandkarte_rohdaten/kreissitze.csv` abgelegt und lässt sich als
Argument wieder einlesen, falls der Abfragedienst drosselt:

```bash
python3 werkzeuge/kreissitze.py [../deutschlandkarte_rohdaten/kreissitze.csv]
```

Postleitzahlen und Vorwahlen der Gemeinden (`PZ`/`VW` in
`daten/gemeinden/NN.json`, dazu `daten/codes.json` für die Karte) kommen aus
Wikidata (CC0). Welche von mehreren Vorwahlen die Haupt-Vorwahl ist, entscheidet
der Name des Ortsnetzes im Vorwahlverzeichnis der
[Bundesnetzagentur](https://www.bundesnetzagentur.de/DE/Fachthemen/Telekommunikation/Nummerierung/ONRufnr/Einteilung_ONB/artikel.html)
(`Vorwahlverzeichnis_ONB.zip`, entpackt in `../deutschlandkarte_rohdaten/bnetza/`).
Die Wikidata-Antwort liegt in `../deutschlandkarte_rohdaten/codes.csv`. Nach
`vg25_bauen.mjs` ausführen:

```bash
python3 werkzeuge/vorwahlen_plz.py [../deutschlandkarte_rohdaten/codes.csv]
```

„Bekannt für“ kommt aus [Wikidata](https://www.wikidata.org) (CC0). Das Skript
fragt den öffentlichen Abfragedienst ab, braucht weder Schlüssel noch KI und
schreibt `daten/bekannt/<Land>.json` (alle Länder etwa eine Stunde, einzelne
Länder mit ihrer Nummer, z. B. `09`):

```bash
python3 werkzeuge/bekannt.py [01 … 16]
python3 werkzeuge/bekannt.py --ortsteile [01 … 16]   # nur die Ortsteile
```

Der Suchindex der Ortsteile nimmt dazu die Dörfer, die Wikipedia nur als
Weiterleitung auf ihre Gemeinde führt (Höllwangen → Überlingen). Die
Weiterleitungen werden in `../deutschlandkarte_rohdaten/weiterleitungen.json`
zwischengespeichert; das erste Holen dauert wegen der Wikipedia-Drosselung
über eine Stunde:

```bash
python3 werkzeuge/ortsteile.py
```

## Lokal starten

```bash
python3 werkzeuge/server.py
```

Dann http://localhost:8773/ öffnen. Pythons eingebauter `http.server` reicht
nicht, weil er keine Range-Anfragen kann.

## Deploy

Jeder Push auf `main`, der `index.html`, `daten/` oder `deploy/` ändert, spielt die
Karte per GitHub Actions nach IONOS (`/deutschland`, https://th-mayer.com/deutschland/).
Siehe `.github/workflows/deploy.yml`. Benötigt die Repo-Secrets `IONOS_SFTP_HOST`,
`IONOS_SFTP_USER` und `IONOS_SFTP_PASSWORD`.
