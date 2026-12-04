<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="custom_components/grid_frequency/brand/dark_logo.png">
    <img alt="Grid Frequency Monitor" src="custom_components/grid_frequency/brand/logo.png" height="110">
  </picture>
</p>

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
  | Kontinentaleuropa | [Gridradar](https://gridradar.net) (optional) | kostenloser Token | 1 s, europäischer Median | im Test ca. 15 min (kostenloses Konto) |
  | Kontinentaleuropa | [netzfrequenzmessung.de](https://www.netzfrequenzmessung.de) (optional) | nein, **nur private Nutzung** | 3-s-Mittelwert | wenige Sekunden |
  | Großbritannien | [Elexon BMRS](https://bmrs.elexon.co.uk) | nein | 15 s | ca. 2 min |
- **Status** mit Haltezeit gegen Flattern: Normal · Auffällig · Warnung · Alarm · Kritisch
- **Bestätigung durch zweite Quelle:** Alarm und Kritisch erst, wenn eine zweite Quelle die Abweichung ebenfalls sieht. Bis dahin zeigt der Status Warnung. Schützt vor Fehlalarmen durch einen falschen Messwert.
- **Lokaler Vergleich:** Frequenzsensoren eigener Geräte (Wechselrichter, Zwischenstecker, Akkus) werden mit dem Referenzwert verglichen. Eine anhaltende Abweichung kann auf eine Netzauftrennung oder ein lokales Problem hinweisen.
- **Tagesstatistik:** Tagesminimum und -maximum mit Uhrzeit, größte Abweichung, Minuten außerhalb ±20 / ±50 / ±100 mHz, Anzahl Ereignisse, Datenabdeckung
- **Ereignisliste:** die letzten 50 Ausschläge über ±50 mHz mit Beginn, Dauer, Extremwert und Stufe, auch im Logbuch
- **Stundenwechsel-Filter:** Die normalen Frequenzsprünge zur vollen Stunde lösen kein „Auffällig“ aus.
- **Benachrichtigungen direkt in der Integration einstellbar:** Handy-Push (auch als kritischer Push), Benachrichtigungs-Entitäten, Sprachdurchsagen, HA-Benachrichtigungen
- **Ereignisse** für eigene Automationen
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

Ab Home Assistant 2026.3 zeigt HA das Logo der Integration direkt an (Ordner `brand/`).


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
| Tagesminimum / Tagesmaximum | mit Uhrzeit als Attribut |
| Größte Abweichung heute | in mHz |
| Minuten außerhalb ±20 / ±50 / ±100 mHz heute | Zeit außerhalb des jeweiligen Bands |
| Ereignisse heute | Anzahl, Attribut `yesterday` mit den Vortageswerten |
| Letztes Ereignis | Zeitpunkt, Attribut `events` mit den letzten 50 Ereignissen |
| Datenabdeckung heute | Anteil des Tages mit Messwerten (Diagnose) |
| … erreichbar | ob die jeweilige Quelle antwortet (Diagnose) |
| Lokale Abweichung erkannt | an, wenn die eigene Messung 2 min lang zu stark abweicht |

Referenz ist immer die Quelle mit dem neuesten Messwert.

## Ereignisse

| Ereignis | Daten |
|---|---|
| `grid_frequency_status_changed` | `old_status`, `new_status`, `escalation`, `frequency`, `minimum`, `maximum`, `worst_deviation_mhz`, `source`, `area` |
| `grid_frequency_local_mismatch` | `local_frequency`, `reference_frequency`, `deviation_mhz`, `sensor_count` |
| `grid_frequency_source_unavailable` / `_restored` | `source`, `error` |
| `grid_frequency_event_recorded` | `start`, `end`, `duration_s`, `extreme`, `deviation_mhz`, `level`, `trading_change` |

## Tagesstatistik und Ereignisliste

Die Tageswerte beginnen um Mitternacht (Zeitzone deines Home Assistant) neu und bleiben über Neustarts erhalten. Die Vortageswerte stehen als Attribut `yesterday` am Sensor „Ereignisse heute“.

Zur Einordnung: Im Normalbetrieb schwankt die Frequenz zufällig um etwa ±20 mHz. ±50 mHz ist der Standardbereich der EU-Leitlinie, ±100 mHz die Schwelle „Auffällig“.

**Ereignis:** Die Frequenz verlässt ±50 mHz. Ein Ereignis endet, wenn sie 30 Sekunden lang wieder innerhalb liegt; kurze Rückkehrer werden zusammengefasst. Gespeichert werden die letzten 50 Ereignisse im Attribut `events` des Sensors „Letztes Ereignis“ (nicht in der Datenbank), dazu ein Eintrag im Logbuch.

**Handelswechsel:** Strom wird in 15-Minuten-Blöcken gehandelt. Ereignisse, die ±3 Minuten um :00, :15, :30 oder :45 beginnen und unter „Warnung“ bleiben, werden markiert. Die Markierung ist nur ein Hinweis, sie unterdrückt keine Meldung.

Dashboard-Vorlage (Markdown-Karte, Entitäts-ID ggf. anpassen):

```yaml
type: markdown
title: Netzfrequenz-Ereignisse
content: >-
  {% set events = state_attr('sensor.grid_frequency_continental_europe_letztes_ereignis', 'events') or [] %}
  {% if events %}
  | Beginn | Dauer | Extremwert | Abw. | Stufe |
  |---|---|---|---|---|
  {% for e in events[:15] -%}
  | {{ as_timestamp(e.start) | timestamp_custom('%d.%m. %H:%M:%S') }} | {{ e.duration_s | round(0) | int }} s | {{ '%.3f' % e.extreme }} Hz | {{ '%+.0f' % e.deviation_mhz }} mHz | {{ e.level }}{{ ' 🔁' if e.trading_change }} |
  {% endfor %}
  {% else %}
  Noch keine Ereignisse.
  {% endif %}
```

🔁 = Handelswechsel.

## Benachrichtigungen

Alles direkt in der Integration, ohne Automation oder Blueprint. Die Seite kommt schon bei der Einrichtung und lässt sich später jederzeit ändern: Einstellungen → Geräte & Dienste → Grid Frequency Monitor → **Konfigurieren** → **Benachrichtigungen**.

| Einstellung | Bedeutung |
|---|---|
| Benachrichtigen ab Status | Aus · Auffällig · Warnung (Standard) · Alarm · Kritisch |
| Entwarnung melden | Meldung, wenn der Status wieder unter die Schwelle fällt |
| Eigene Geräte weichen ab | Meldung bei anhaltender Abweichung der lokalen Sensoren |
| Datenquelle fällt aus | Meldung bei Ausfall und Rückkehr einer Quelle |
| HA-Benachrichtigungen | Hinweis in der Glocke von Home Assistant (Standard: an) |
| Benachrichtigungsdienste | z. B. `mobile_app_…` (Handys), Messenger-Dienste |
| Benachrichtigungs-Entitäten | moderne `notify.…`-Entitäten |
| Kritischer Push | Alarm und Kritisch kommen in der Companion-App auch bei „Nicht stören“ durch |
| Sprachausgabe + Lautsprecher | Durchsage, z. B. über Google-Lautsprecher |

Die Texte folgen der Sprache deines Home Assistant (Deutsch oder Englisch). Beispiel:

> **🚨 Netzfrequenz: Alarm**
> Kontinentaleuropa: 49,457 Hz (−543 mHz), Bereich der letzten Minute 49,401–49,890 Hz. Vorher: Normal.

Gemeldet wird beim Erreichen der Schwelle und bei jeder weiteren Verschärfung, nicht bei jedem Messwert. Die Haltezeit verhindert, dass ein Wert, der um die Grenze pendelt, ständig neue Meldungen auslöst.

Für eigene Automationen stehen außerdem die Ereignisse oben zur Verfügung.

## Datenquellen und Lizenzen

- **Energy-Charts:** Daten unter CC BY 4.0, Quelle: energy-charts.info. Abfragegrenze etwa 2 Anfragen pro Minute, deshalb mindestens 60 s Intervall.
- **Gridradar:** Kostenloser Token unter gridradar.net. Jede Antwort enthält die Werte seit der letzten Abfrage. Mit dem kostenlosen Konto kommen die Werte 15 Minuten verzögert an, genauso wie auf der Gridradar-Webseite. Echtzeit-Messreihen (`frequency-rt`, `frequency-mean-1s-rt`) gibt es nur mit einem individuellen, kostenpflichtigen Konto und Auswahl einzelner Messstationen. Für Warnungen und die Alarm-Bestätigung zählt Gridradar deshalb nicht (Werte älter als 10 Minuten bleiben außen vor), nur für den Quellenvergleich. Wichtig: Nicht denselben Token gleichzeitig in einem anderen Sensor nutzen. Gridradar merkt sich pro Konto, bis wohin abgefragt wurde, und begrenzt die Anfragen.
- **netzfrequenzmessung.de:** Privat betriebene Messung, laut Betreiber nur für die private Nutzung freigegeben, höchstens eine Abfrage pro Sekunde. Die Integration fragt alle 10 Sekunden ab. Standardmäßig **aus**.
- **Elexon BMRS:** Öffentliches API ohne Schlüssel, BMRS Data Licence.

## Grenzen

- Die öffentlichen Quellen liegen bis zu zwei Minuten zurück. Eine Netzstörung, die in Sekunden abläuft, siehst du erst danach.
- Einfache Messgeräte (Steckdosen, Wechselrichter) sind nur auf etwa ±0,1 Hz genau. Für Warnungen wird deshalb die Referenzquelle genutzt, die lokalen Sensoren dienen nur dem Vergleich.
- Innerhalb eines Synchrongebiets ist die Frequenz im Normalbetrieb überall gleich. Länderwerte (z. B. Gridradar-Messstationen) sind kostenpflichtig und noch nicht eingebaut.

---

## English summary

Grid Frequency Monitor polls public grid frequency sources for **Continental Europe** (Energy-Charts without an account, optionally Gridradar with a free token and netzfrequenzmessung.de for private use) and **Great Britain** (Elexon BMRS). It exposes the frequency, deviation, 1-minute min/max, rate of change and a held status (normal, noticeable, warning, alarm, critical) with configurable thresholds. Local frequency sensors can be compared against the reference to spot a system split or local problems. Notifications are configured directly in the integration options (notify services such as the Companion app incl. critical push, notify entities, TTS announcements, persistent notifications). Status changes also fire `grid_frequency_status_changed` events for your own automations.

**This is not a blackout early-warning system.** Public data lags up to two minutes, and grid collapses unfold within seconds.

License: MIT. Data licences as listed above.
