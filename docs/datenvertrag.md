# Datenvertrag pdt-data.json

**Schema:** `pdt-data/1` · **Dateien:** `pdt-data.json`, `pdt-data.schema.json`, `tests/test-contract.py`

## Zweck

Die Website productdesigntoolkit.net läuft als eigenständiges Projekt und bezieht Zahlen, Bereiche und Namen aus dem Explorer. `pdt-data.json` ist die einzige Schnittstelle dafür. Die Datenhoheit liegt im Explorer: Was dort anders steht, gilt, und die Website folgt.

## Zwei Schichten

| Schicht | Datei | Inhalt | Wer liest sie |
|---|---|---|---|
| Öffentlich | `pdt-data.json` | Namen, Kategorien, Zahlen, Zuordnung zu Bereichen, Liste aller Methoden mit id, Titel und Bereich | die Website, jede Dritt-Seite |
| Voll | `data.js`, `search-index.js` | alles andere: Beschreibungen, Einsatztexte, Abläufe, Lizenzen, Rechtestatus, Installationsbefehle, Links | nur der Explorer |

Der Vertrag enthält bewusst keine Beschreibungen, Einsatztexte, Abläufe, Lizenztexte, Statustexte, Installationsbefehle und keine Links auf den Explorer. Das Schema erzwingt das mit `additionalProperties: false` auf jeder Ebene. Das Altformat von `data.js` und `search-index.js` bleibt unverändert.

## Felder

| Feld | Inhalt |
|---|---|
| `schema` | immer `pdt-data/1` |
| `stand.explorer_commit` | Commit der letzten Quelländerung (Build-Ausgaben zählen nicht), sonst `unbekannt` |
| `stand.erzeugt` | Datum dieses Commits (`JJJJ-MM-TT`), nicht die Uhrzeit des Builds |
| `counts` | `methoden`, `bereiche`, `agents`, `playbooks`, `plugins` und `je_bereich` (Methoden pro Bereich). Alle Zahlen stammen aus dem `counts`-Block des Builds, nie von Hand |
| `bereiche[]` | `id` (`strategy`, `problem`, `solution`, `product`, `market`), `name`, `frage` (`WHY`, `WHAT`, `HOW`, `WHEN`), `reihenfolge` (nur Sortierung, kein Prozess), `beschreibung` (ein Satz) |
| `skills[]` | alle Methoden: `id`, `titel`, `bereich` (genau einer) |
| `agents[]` | `id`, `name`, `rolle` (`bereichs-agent` oder `spezialist`) |
| `playbooks[]` | `id`, `name`, `bereiche[]`, `dauer_tage` |
| `plugins[]` | `id`, `name`, `version`, `agents` (Anzahl), `skills` (Anzahl) |

`beschreibung` steht nur in `bereiche`. In allen anderen Listen ist der Schlüssel verboten.

## Versionen

- Das Schema heisst `pdt-data/1`. Innerhalb dieser Hauptversion sind Änderungen nur additiv: neue optionale Felder oder neue Listeneinträge, nichts wird umbenannt, entfernt oder anders typisiert.
- Eine brechende Änderung (Feld entfernt, umbenannt, Typ geändert, Enum verkleinert) bekommt eine neue Hauptversion `pdt-data/2` und eine eigene Schema-Datei. Die Website stellt dann bewusst um.
- Jeder Stand, den die Website nutzt, wird als Git-Tag markiert (`data-v1.0.0`, bei additiven Änderungen `data-v1.1.0`, bei reinen Datenänderungen `data-v1.0.1`).

## Wie die Website den Vertrag bezieht

Die Website zieht die Datei von einem festen Git-Tag, nie von `main`:

```
https://raw.githubusercontent.com/productdesigntoolkit/explorer/data-v1.0.0/pdt-data.json
```

Sie prüft die Datei beim Build gegen `pdt-data.schema.json` desselben Tags und bricht bei Abweichungen ab. Neue Zahlen oder Namen erscheinen auf der Website erst, wenn dort der Tag angehoben wird.

## Pflege im Explorer

Neue Playbooks, Agents und Plugins werden im Explorer nachgetragen (Spiegelkopien unter `_sources/`), danach läuft `python3 build.py`, und `pdt-data.json` ändert sich mit. Bis dahin bekommt die Website Playbooks, Agents und Plugins in der neuen Struktur aus einer eigenen provisorischen Overlay-Datei (`directory-overlay.yaml`). Das Overlay entfällt, sobald der Explorer nachgezogen ist.

## Prüfung

```
python3 build.py            # schreibt data.js, search-index.js, pdt-data.json
python3 build.py --check    # vergleicht alle drei mit dem Erwartungswert
python3 tests/test-contract.py
```

`build.py --check` ignoriert in `pdt-data.json` nur den Inhalt von `stand`, prüft aber dessen Form. Grund: `stand` nennt den Commit, der die Datei selbst enthält, und das kann ein Lauf auf einem noch nicht committeten Stand nicht wissen. Im Workflow läuft der Build nach dem Push auf `main`, dort stimmt `stand`.

Der Test prüft das Schema, genau 85 Methoden mit eindeutigen ids und den Zahlen 18, 17, 14, 15, 21 je Bereich, die Übereinstimmung der Zahlen mit `data.js`, verbotene Schlüssel und Werte (Links, Befehle) und 20 Negativfälle auf temporären Kopien, die alle scheitern müssen.
