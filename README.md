# Grid Frequency Monitor

Überwacht die Netzfrequenz in Home Assistant, bewertet sie in Warnstufen und meldet auffällige Netzschwankungen.
*Monitors the mains frequency in Home Assistant, rates it in alert levels and reports unusual grid fluctuations. English summary below.*

> **Wichtig:** Diese Integration ist **kein Blackout-Frühwarnsystem**. Große Störungen laufen in Sekunden ab, die öffentlichen Datenquellen liefern mit Verzögerung. Sie zeigt dir, *dass* etwas im Netz passiert, kann es aber nicht vorhersagen. Kein Ersatz für Netzleitstellen oder behördliche Warnungen.

## Funktionen

- **Synchrongebiete:** Kontinentaleuropa (DE, FR, ES, PT, IT, PL, AT, CH, Benelux, Baltikum, …) und Großbritannien
- **Datenquellen**
  | Gebiet | Quelle | Konto | Auflösung | Verzögerung |
  |---|---|---|---|---|
  | Kontinentaleuropa | [Energy-Charts](https://energy-charts.info) (Fraunhofer ISE) | nein | 1 s | ca. 1–2 min |
  | Kontinentaleuropa | [Gridradar](https://gridradar.net) (optional) | kostenloser Token | 1 s, europäischer Median | ca. 1 min |
  | Kontinentaleuropa | [netzfrequenzmessung.de](https://www.netzfrequenzmessung.de) (optional) | nein, **nur private Nutzung** | 3-s-Mittelwert | wenige Sekunden |
  | Großbritannien | [Elexon BMRS](https://bmrs.elexon.co.uk) | nein | 15 s | ca. 2 min |
- **Status** mit Haltezeit gegen Flattern: Normal · Auffällig · Warnung · Alarm · Kritisch
- **Lokaler Vergleich:** Frequenzsensoren eigener Geräte (Wechselrichter, Zwischenstecker, Akkus) werden mit dem Referenzwert verglichen. Eine anhaltende Abweichung kann auf eine Netzauftrennung oder ein lokales Problem hinweisen.
- **Stundenwechsel-Filter:** Die normalen Frequenzsprünge zur vollen Stunde lösen kein „Auffällig“ aus.
- **Ereignisse und Blueprint** für eigene Benachrichtigungen
- Deutsch und Englisch

## Standard-Grenzwerte (Abweichung von 50 Hz)

| Stufe | Kontinentaleuropa | Hintergrund | Großbritannien | Hintergrund |
|---|---|---|---|---|
| Auffällig | ±100 mHz | 49,9 / 50,1 Hz | ±200 mHz | Ende des Betriebsbands |
| Warnung | ±200 mHz | Ende des Normalbereichs (Regelreserven) | ±500 mHz | gesetzliche Grenze 49,5 / 50,5 Hz |
| Alarm | ±500 mHz | 49,5 Hz: Abwurf von Pumpspeichern | ±800 mHz | 49,2 Hz Frequenzstandard |
| Kritisch | ±1000 mHz | 49,0 Hz: erste Stufe des automatischen Lastabwurfs | ±1200 mHz | 48,8 Hz: Lastabwurf (LFDD) |

Alle Werte lassen sich in den Optionen ändern.

## Installation

1. HACS → Integrationen → ⋮ → **Benutzerdefinierte Repositories** → `https://github.com/BaronT808/ha-grid-frequency-monitor`, Kategorie *Integration*
2. „Grid Frequency Monitor“ herunterladen, Home Assistant neu starten
3. Einstellungen → Geräte & Dienste → Integration hinzufügen → **Grid Frequency Monitor**
4. Synchrongebiet wählen und für Kontinentaleuropa optional die Zusatzquellen aktivieren

## Entitäten

| Entität | Beschreibung |
|---|---|
| Frequenz | aktueller Wert der Referenzquelle |
| Abweichung | Abweichung von 50 Hz in mHz |
| Minimum / Maximum (1 min) | Extremwerte der letzten Minute |
| Max. Änderungsrate (1 min) | größte Änderungsgeschwindigkeit in mHz/s |
| Status | Warnstufe, Attribute mit Grenzwerten und Rohstufe |
| Datenalter | wie alt der letzte Messwert ist (Diagnose) |
| Quellendifferenz | Gridradar minus Energy-Charts (Diagnose, nur mit Token) |
| Lokale Frequenz / Lokale Abweichung | nur mit lokalen Sensoren |
| … erreichbar | ob die jeweilige Quelle antwortet (Diagnose) |
| Lokale Abweichung erkannt | an, wenn die eigene Messung 2 min lang zu stark abweicht |

Referenz ist immer die Quelle mit dem neuesten Messwert.

## Ereignisse

| Ereignis | Daten |
|---|---|
| `grid_frequency_status_changed` | `old_status`, `new_status`, `escalation`, `frequency`, `minimum`, `maximum`, `worst_deviation_mhz`, `source`, `area` |
| `grid_frequency_local_mismatch` | `local_frequency`, `reference_frequency`, `deviation_mhz`, `sensor_count` |
| `grid_frequency_source_unavailable` / `_restored` | `source`, `error` |

## Blueprint

[![Blueprint importieren](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FBaronT808%2Fha-grid-frequency-monitor%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fgrid_frequency%2Fgrid_frequency_alert.yaml)

Mindeststufe wählen, Aktionen eintragen (z. B. eine Benachrichtigung) und in der Nachricht `{{ new_status }}`, `{{ frequency }}` und `{{ worst_deviation_mhz }}` verwenden.

## Datenquellen und Lizenzen

- **Energy-Charts:** Daten unter CC BY 4.0, Quelle: energy-charts.info. Abfragegrenze etwa 2 Anfragen pro Minute, deshalb mindestens 60 s Intervall.
- **Gridradar:** Kostenloser Token unter gridradar.net. Jede Antwort enthält alle Werte seit der letzten Abfrage.
- **netzfrequenzmessung.de:** Privat betriebene Messung, laut Betreiber nur für die private Nutzung freigegeben, höchstens eine Abfrage pro Sekunde. Die Integration fragt alle 10 Sekunden ab. Standardmäßig **aus**.
- **Elexon BMRS:** Öffentliches API ohne Schlüssel, BMRS Data Licence.

## Grenzen

- Die öffentlichen Quellen liegen bis zu zwei Minuten zurück. Eine Netzstörung, die in Sekunden abläuft, siehst du erst danach.
- Einfache Messgeräte (Steckdosen, Wechselrichter) sind nur auf etwa ±0,1 Hz genau. Für Warnungen wird deshalb die Referenzquelle genutzt, die lokalen Sensoren dienen nur dem Vergleich.
- Innerhalb eines Synchrongebiets ist die Frequenz im Normalbetrieb überall gleich. Länderwerte (z. B. Gridradar-Messstationen) sind kostenpflichtig und noch nicht eingebaut.

---

## English summary

Grid Frequency Monitor polls public grid frequency sources for **Continental Europe** (Energy-Charts without an account, optionally Gridradar with a free token and netzfrequenzmessung.de for private use) and **Great Britain** (Elexon BMRS). It exposes the frequency, deviation, 1-minute min/max, rate of change and a held status (normal, noticeable, warning, alarm, critical) with configurable thresholds. Local frequency sensors can be compared against the reference to spot a system split or local problems. Status changes fire `grid_frequency_status_changed` events, and a blueprint turns them into notifications.

**This is not a blackout early-warning system.** Public data lags up to two minutes, and grid collapses unfold within seconds.

License: MIT. Data licences as listed above.
