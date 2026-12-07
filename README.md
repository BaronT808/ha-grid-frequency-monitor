<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="custom_components/grid_frequency/brand/dark_logo.png">
    <img alt="Grid Frequency Monitor" src="custom_components/grid_frequency/brand/logo.png" width="450">
  </picture>
</p>

# Grid Frequency Monitor – Home Assistant integration

**[English](#english) · [Deutsch](#deutsch)**

[![Open your Home Assistant instance and open this repository in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=BaronT808&repository=ha-grid-frequency-monitor&category=integration)

---

## English

Watches the **mains frequency** of the European power grid in Home Assistant, rates it in alert
levels and notifies you about unusual grid disturbances.

> ⚠️ **This is not a blackout early-warning system.** Public data lags up to two minutes, real grid
> collapses unfold within seconds. The integration shows you *that* something is happening in the
> grid, it cannot predict it. It does not replace grid operators or official warnings.

### 1. About this project

I am not a programmer. I use Home Assistant at home and wanted to keep an eye on the stability of the
power grid. The research, the code and this whole repository were created by
**Claude (Anthropic's AI assistant)** in conversation with me. I described what I wanted, tested
everything on my own system and decided what goes in. I can report problems and test, but I cannot
review the code myself like a developer would.

### 2. What it does

| Feature | Details |
|---|---|
| Synchronous areas | **Continental Europe** (DE, FR, ES, PT, IT, PL, AT, CH, Benelux, Baltic states, …) and **Great Britain** |
| Status | Normal · Noticeable · Warning · Alarm · Critical, with hold time against flapping |
| Second-source confirmation | Alarm and critical only when a second source sees it too (can be turned off) |
| Notifications | Set up directly in the integration: phone push (also as critical push), notify entities, voice announcements, Home Assistant notifications |
| Local comparison | Compares your own frequency sensors (inverters, smart plugs, batteries) with the grid value |
| Daily statistics | Minimum/maximum with time, minutes outside ±20 / ±50 / ±100 mHz, data coverage |
| Event list | The last 50 excursions beyond ±50 mHz (Great Britain ±100 mHz), also in the logbook |
| Languages | English and German |

### 3. What you need

- Home Assistant **2025.3** or newer (the logo is shown from **2026.3**)
- [HACS](https://hacs.xyz) for the easy installation
- Internet access from Home Assistant
- Optional: a free [Gridradar](https://gridradar.net) API token
- Optional: devices that measure the frequency (e.g. inverters, Shelly, batteries)

### 4. Installation step by step

**Step 1 – Add the repository to HACS**
1. Click the blue button at the top of this page, **or**:
2. **HACS → ⋮ (top right) → Custom repositories**.
3. Paste `https://github.com/BaronT808/ha-grid-frequency-monitor`, choose **Integration** and click **Add**.

**Step 2 – Download**
1. Search for **Grid Frequency Monitor** in HACS and click **Download**.
2. Restart Home Assistant.

*Without HACS:* copy the folder `custom_components/grid_frequency` to `/config/custom_components/` and restart.

**Step 3 – Set up the integration**
1. **Settings → Devices & services → Add integration → Grid Frequency Monitor**.
2. Choose your **synchronous area**.
3. Continental Europe only: optionally enter a Gridradar token and turn on netzfrequenzmessung.de (see section 6).
4. Choose where notifications should go (see section 8). You can change everything later.

### 5. Settings later on

**Settings → Devices & services → Grid Frequency Monitor → Configure** opens a menu:

| Page | What you set there |
|---|---|
| Thresholds, sources & local sensors | Thresholds in mHz, hour-change filter, second-source confirmation, hold time, local sensors and tolerance, update interval, netzfrequenzmessung.de |
| Notifications | From which status, all-clear, local mismatch, source failure, notify services, notify entities, critical push, voice announcement |

The **Gridradar token** is changed in the three-dot menu of the entry: **Reconfigure**. Enter a new token, or leave the field empty to stop using Gridradar. If Gridradar rejects the token, Home Assistant asks for a new one by itself under **Settings**.

### 6. Data sources

| Area | Source | Account | Resolution | Delay |
|---|---|---|---|---|
| Continental Europe | [Energy-Charts](https://energy-charts.info) (Fraunhofer ISE) | not needed | 1 s | about 1–2 min |
| Continental Europe | [netzfrequenzmessung.de](https://www.netzfrequenzmessung.de) (optional, off by default) | not needed | 3 s average | a few seconds |
| Continental Europe | [Gridradar](https://gridradar.net) (optional) | free token | 1 s, European median | **15 min** (free account) |
| Great Britain | [Elexon BMRS](https://bmrs.elexon.co.uk) | not needed | 15 s | about 2 min |

- The **reference** is always the source with the newest value.
- **Gridradar** delivers free data 15 minutes late (also on its website). It is therefore only used to
  compare the sources, never for warnings. Real-time data requires a paid individual account.
- Do **not** use the same Gridradar token in another sensor at the same time. Gridradar remembers per
  account up to where you queried and limits the requests.

**Security and privacy**

- All sources are queried over encrypted HTTPS, with certificate check. Nothing is sent to the sources
  except the request itself, and nothing about your home.
- The Gridradar token is only sent to Gridradar, in the request header, never in a URL or the log. It is
  stored with the credentials of the entry in Home Assistant's configuration (`.storage`), like every
  Home Assistant integration does, and is never shown again in the dialogs. Keep your backups protected.
- Answers from the sources are checked before use: values outside 45–55 Hz, timestamps in the future and
  answers over 5 MB are discarded, broken answers only affect that one source, and a requested pause is
  capped at 15 minutes. Error texts from a source are shortened and stripped of links before they show up
  in notifications.

### 7. Alert levels

Deviation from 50 Hz. In normal operation the frequency moves randomly within about ±20 mHz.

| Level | Continental Europe | Background | Great Britain | Background |
|---|---|---|---|---|
| Noticeable | ±100 mHz | 49.9 / 50.1 Hz | ±200 mHz | end of operational band |
| Warning | ±200 mHz | end of the normal range held by reserves | ±500 mHz | statutory limit 49.5 / 50.5 Hz |
| Alarm | ±500 mHz | 49.5 Hz: pumped storage is shed | ±800 mHz | 49.2 Hz frequency standard |
| Critical | ±1000 mHz | 49.0 Hz: first stage of automatic load shedding | ±1200 mHz | 48.8 Hz: low frequency demand disconnection |

- **Hour-change filter:** electricity is traded in fixed time blocks. The usual jumps around the full
  hour do not raise "Noticeable". **Warning and higher are always reported.**
- **Second-source confirmation:** if only one source shows alarm or critical, the status shows warning
  first and rises as soon as a second source confirms it (up to about 2 minutes).

### 8. Notifications

Notifications are sent from the chosen level upwards and on every further escalation, not on every
value. Texts follow the language of your Home Assistant. Example:

> **🚨 Grid frequency: alarm**
> Continental Europe: 49.457 Hz (−543 mHz), last minute range 49.401–49.890 Hz. Before: normal.

### 9. Entities

| Entity | Description |
|---|---|
| Frequency | current value of the reference source |
| Deviation | deviation from 50 Hz in mHz |
| Minimum / Maximum (1 min) | extremes of the last minute |
| Max. rate of change (1 min) | fastest change in mHz/s |
| Status | alert level; attributes with thresholds and raw level |
| Daily minimum / Daily maximum | with time as attribute |
| Largest deviation today | in mHz |
| Minutes outside ±20 / ±50 / ±100 mHz today | time outside each band |
| Events today | count; attribute `yesterday` with the previous day |
| Last event | time; attribute `events` with the last 50 events |
| Local frequency / Local deviation | only with local sensors |
| Local mismatch | on when your own measurement differs for 2 minutes |
| Data age, source difference, data coverage, … reachable | diagnostics |

### 10. Event list

An **event** starts when the frequency leaves the event band and ends when it has been back inside for
30 seconds. Events starting ±3 minutes around a trading block boundary and staying below warning are
marked as **trading block change** – only a hint, nothing is suppressed.

| | Event band | Trading blocks |
|---|---|---|
| Continental Europe | ±50 mHz | 15 min (:00, :15, :30, :45) |
| Great Britain | ±100 mHz (the grid swings much more) | 30 min (:00, :30) |

Dashboard example (markdown card, adjust the entity ID):

```yaml
type: markdown
title: Grid frequency events
content: >-
  {% set events = state_attr('sensor.grid_frequency_continental_europe_last_event', 'events') or [] %}
  {% if events %}
  | Start | Duration | Extreme | Dev. | Level |
  |---|---|---|---|---|
  {% for e in events[:15] -%}
  | {{ as_timestamp(e.start) | timestamp_custom('%d.%m. %H:%M:%S') }} | {{ e.duration_s | round(0) | int }} s | {{ '%.3f' % e.extreme }} Hz | {{ '%+.0f' % e.deviation_mhz }} mHz | {{ e.level }}{{ ' 🔁' if e.trading_change }} |
  {% endfor %}
  {% else %}
  No events yet.
  {% endif %}
```

### 11. Events for your own automations

| Event | Data |
|---|---|
| `grid_frequency_status_changed` | `old_status`, `new_status`, `escalation`, `frequency`, `minimum`, `maximum`, `worst_deviation_mhz`, `source`, `area` |
| `grid_frequency_local_mismatch` | `local_frequency`, `reference_frequency`, `deviation_mhz`, `sensor_count` |
| `grid_frequency_source_unavailable` / `_restored` | `source`, `error` |
| `grid_frequency_event_recorded` | `start`, `end`, `duration_s`, `extreme`, `deviation_mhz`, `level`, `trading_change` |

### 12. Troubleshooting

| What you see | Meaning |
|---|---|
| Source difference "unavailable" right after a restart | Normal for about 10 minutes, Gridradar has to catch up its 15 minute delay. |
| Gridradar reachable, but values 15 minutes old | Normal for free accounts. |
| Gridradar "too many requests" | The same token is used somewhere else (e.g. an old REST sensor). |
| Energy-Charts briefly not reachable | Occasional timeouts on their side. A source only counts as down after 3 failures in a row. |
| Local mismatch on with simple meters | Cheap meters are only accurate to about ±100 mHz. Increase the allowed local deviation. |

### 13. License

The license in plain words:

Copyright (C) 2026 BaronT808

- **The code of this integration** (all files in this repository, including the logo and the icon) is
  under the **[GNU General Public License v3.0](LICENSE)** (GPL-3.0).
- **What you may do:** use it for free, change it and share it – privately and commercially.
- **What you must do:** if you pass on a changed or unchanged version, you must publish the complete
  source code under the GPL-3.0 as well, keep the copyright notice and say what you changed.
- **What is not possible:** turning this work, or a version based on it, into a closed product.
  Everyone should benefit from it, nobody should take it private.
- There is no warranty.
- **The logo and icon** are an original design and do not show the logo of any data provider or of Home Assistant.
- **The data does not belong to this project.** Each source has its own terms, and you accept them when
  you turn the source on:

| Source | Terms |
|---|---|
| Energy-Charts (Fraunhofer ISE) | Data under **CC BY 4.0** – free to use with attribution. The integration names the source on every entity. |
| Gridradar | Use with your **own account** under the Gridradar terms of service. |
| netzfrequenzmessung.de | Offered by the operator **for private use only**, at most one request per second. Off by default. |
| Elexon BMRS | Public data under Elexon's licence terms, attribution required. |

This project is not affiliated with, endorsed by or connected to any of these providers or to Home Assistant.

---

## Deutsch

Überwacht die **Netzfrequenz** des europäischen Stromnetzes in Home Assistant, bewertet sie in
Warnstufen und meldet dir auffällige Netzschwankungen.

> ⚠️ **Das ist kein Blackout-Frühwarnsystem.** Öffentliche Daten liegen bis zu zwei Minuten zurück,
> echte Netzzusammenbrüche laufen in Sekunden ab. Die Integration zeigt dir, *dass* im Netz etwas
> passiert, vorhersagen kann sie es nicht. Sie ersetzt keine Netzleitstellen und keine behördlichen Warnungen.

### 1. Über dieses Projekt

Ich bin kein Programmierer. Ich nutze Home Assistant zu Hause und wollte die Stabilität des
Stromnetzes im Blick behalten. Die Recherche, der Code und das ganze Repository wurden von
**Claude (KI-Assistent von Anthropic)** im Gespräch mit mir erstellt. Ich habe beschrieben, was ich
möchte, alles auf meinem eigenen System getestet und entschieden, was reinkommt. Ich kann Fehler
melden und testen, den Code selbst aber nicht wie ein Entwickler prüfen.

### 2. Was sie kann

| Funktion | Details |
|---|---|
| Synchrongebiete | **Kontinentaleuropa** (DE, FR, ES, PT, IT, PL, AT, CH, Benelux, Baltikum, …) und **Großbritannien** |
| Status | Normal · Auffällig · Warnung · Alarm · Kritisch, mit Haltezeit gegen Flattern |
| Bestätigung durch zweite Quelle | Alarm und Kritisch erst, wenn eine zweite Quelle es auch sieht (abschaltbar) |
| Benachrichtigungen | Direkt in der Integration einstellbar: Handy-Push (auch als kritischer Push), Benachrichtigungs-Entitäten, Sprachdurchsagen, Home-Assistant-Benachrichtigungen |
| Lokaler Vergleich | Vergleicht deine eigenen Frequenzsensoren (Wechselrichter, Zwischenstecker, Akkus) mit dem Netzwert |
| Tagesstatistik | Minimum/Maximum mit Uhrzeit, Minuten außerhalb ±20 / ±50 / ±100 mHz, Datenabdeckung |
| Ereignisliste | Die letzten 50 Ausschläge über ±50 mHz (Großbritannien ±100 mHz), auch im Logbuch |
| Sprachen | Deutsch und Englisch |

### 3. Was du brauchst

- Home Assistant **2025.3** oder neuer (das Logo wird ab **2026.3** angezeigt)
- [HACS](https://hacs.xyz) für die einfache Installation
- Internetzugang für Home Assistant
- Optional: einen kostenlosen [Gridradar](https://gridradar.net)-API-Token
- Optional: Geräte, die die Frequenz messen (z. B. Wechselrichter, Shelly, Akkus)

### 4. Installation Schritt für Schritt

**Schritt 1 – Repository in HACS hinzufügen**
1. Auf den blauen Knopf oben auf dieser Seite klicken, **oder**:
2. **HACS → ⋮ (oben rechts) → Benutzerdefinierte Repositories**.
3. `https://github.com/BaronT808/ha-grid-frequency-monitor` einfügen, **Integration** wählen und auf **Hinzufügen** klicken.

**Schritt 2 – Herunterladen**
1. In HACS nach **Grid Frequency Monitor** suchen und auf **Herunterladen** klicken.
2. Home Assistant neu starten.

*Ohne HACS:* den Ordner `custom_components/grid_frequency` nach `/config/custom_components/` kopieren und neu starten.

**Schritt 3 – Integration einrichten**
1. **Einstellungen → Geräte & Dienste → Integration hinzufügen → Grid Frequency Monitor**.
2. Dein **Synchrongebiet** wählen.
3. Nur Kontinentaleuropa: optional einen Gridradar-Token eintragen und netzfrequenzmessung.de einschalten (siehe Abschnitt 6).
4. Festlegen, wohin Benachrichtigungen gehen sollen (siehe Abschnitt 8). Alles lässt sich später ändern.

### 5. Einstellungen später ändern

**Einstellungen → Geräte & Dienste → Grid Frequency Monitor → Konfigurieren** öffnet ein Menü:

| Seite | Was du dort einstellst |
|---|---|
| Grenzwerte, Quellen & lokale Sensoren | Grenzwerte in mHz, Stundenwechsel-Filter, Bestätigung durch zweite Quelle, Haltezeit, lokale Sensoren und Toleranz, Abfrageintervall, netzfrequenzmessung.de |
| Benachrichtigungen | Ab welchem Status, Entwarnung, lokale Abweichung, Quellen-Ausfall, Benachrichtigungsdienste, Benachrichtigungs-Entitäten, kritischer Push, Sprachdurchsage |

Den **Gridradar-Token** änderst du im Drei-Punkte-Menü des Eintrags: **Neu konfigurieren**. Neuen Token eintragen oder das Feld leer lassen, um Gridradar nicht mehr zu nutzen. Lehnt Gridradar den Token ab, fragt Home Assistant von selbst unter **Einstellungen** nach einem neuen.

### 6. Datenquellen

| Gebiet | Quelle | Konto | Auflösung | Verzögerung |
|---|---|---|---|---|
| Kontinentaleuropa | [Energy-Charts](https://energy-charts.info) (Fraunhofer ISE) | nicht nötig | 1 s | ca. 1–2 min |
| Kontinentaleuropa | [netzfrequenzmessung.de](https://www.netzfrequenzmessung.de) (optional, standardmäßig aus) | nicht nötig | 3-s-Mittelwert | wenige Sekunden |
| Kontinentaleuropa | [Gridradar](https://gridradar.net) (optional) | kostenloser Token | 1 s, europäischer Median | **15 min** (kostenloses Konto) |
| Großbritannien | [Elexon BMRS](https://bmrs.elexon.co.uk) | nicht nötig | 15 s | ca. 2 min |

- **Referenz** ist immer die Quelle mit dem neuesten Wert.
- **Gridradar** liefert kostenlose Daten 15 Minuten verzögert (auch auf der Webseite). Gridradar dient
  deshalb nur zum Vergleich der Quellen, nie für Warnungen. Echtzeitdaten gibt es nur mit einem
  kostenpflichtigen individuellen Konto.
- Denselben Gridradar-Token **nicht** gleichzeitig in einem anderen Sensor nutzen. Gridradar merkt sich
  pro Konto, bis wohin abgefragt wurde, und begrenzt die Anfragen.

**Sicherheit und Datenschutz**

- Alle Quellen werden verschlüsselt über HTTPS abgefragt, mit Prüfung des Zertifikats. An die Quellen geht
  nur die Abfrage selbst, nichts über dein Zuhause.
- Der Gridradar-Token geht nur an Gridradar, im Kopf der Anfrage, nie in einer URL oder im Log. Er liegt
  wie bei jeder Home-Assistant-Integration bei den Zugangsdaten des Eintrags in der Konfiguration von
  Home Assistant (`.storage`) und wird in den Dialogen nie wieder angezeigt. Backups geschützt aufbewahren.
- Antworten der Quellen werden vor der Nutzung geprüft: Werte außerhalb von 45–55 Hz, Zeitstempel aus der
  Zukunft und Antworten über 5 MB werden verworfen, eine kaputte Antwort betrifft nur diese eine Quelle,
  und eine verlangte Pause dauert höchstens 15 Minuten. Fehlertexte einer Quelle werden gekürzt und von
  Links befreit, bevor sie in Benachrichtigungen erscheinen.

### 7. Warnstufen

Abweichung von 50 Hz. Im Normalbetrieb schwankt die Frequenz zufällig um etwa ±20 mHz.

| Stufe | Kontinentaleuropa | Hintergrund | Großbritannien | Hintergrund |
|---|---|---|---|---|
| Auffällig | ±100 mHz | 49,9 / 50,1 Hz | ±200 mHz | Ende des Betriebsbands |
| Warnung | ±200 mHz | Ende des Normalbereichs (Regelreserven) | ±500 mHz | gesetzliche Grenze 49,5 / 50,5 Hz |
| Alarm | ±500 mHz | 49,5 Hz: Abwurf von Pumpspeichern | ±800 mHz | 49,2 Hz Frequenzstandard |
| Kritisch | ±1000 mHz | 49,0 Hz: erste Stufe des automatischen Lastabwurfs | ±1200 mHz | 48,8 Hz: Lastabwurf (LFDD) |

- **Stundenwechsel-Filter:** Strom wird in festen Zeitblöcken gehandelt. Die üblichen Sprünge um die
  volle Stunde lösen kein „Auffällig“ aus. **Warnung und höher werden immer gemeldet.**
- **Bestätigung durch zweite Quelle:** Zeigt nur eine Quelle Alarm oder Kritisch, steht der Status
  zuerst auf Warnung und steigt, sobald eine zweite Quelle es bestätigt (bis zu etwa 2 Minuten).

### 8. Benachrichtigungen

Gemeldet wird ab der gewählten Stufe und bei jeder weiteren Verschärfung, nicht bei jedem Messwert.
Die Texte folgen der Sprache deines Home Assistant. Beispiel:

> **🚨 Netzfrequenz: Alarm**
> Kontinentaleuropa: 49,457 Hz (−543 mHz), Bereich der letzten Minute 49,401–49,890 Hz. Vorher: Normal.

### 9. Entitäten

| Entität | Beschreibung |
|---|---|
| Frequenz | aktueller Wert der Referenzquelle |
| Abweichung | Abweichung von 50 Hz in mHz |
| Minimum / Maximum (1 min) | Extremwerte der letzten Minute |
| Max. Änderungsrate (1 min) | schnellste Änderung in mHz/s |
| Status | Warnstufe, Attribute mit Grenzwerten und Rohstufe |
| Tagesminimum / Tagesmaximum | mit Uhrzeit als Attribut |
| Größte Abweichung heute | in mHz |
| Minuten außerhalb ±20 / ±50 / ±100 mHz heute | Zeit außerhalb des jeweiligen Bands |
| Ereignisse heute | Anzahl, Attribut `yesterday` mit dem Vortag |
| Letztes Ereignis | Zeitpunkt, Attribut `events` mit den letzten 50 Ereignissen |
| Lokale Frequenz / Lokale Abweichung | nur mit lokalen Sensoren |
| Lokale Abweichung erkannt | an, wenn die eigene Messung 2 Minuten lang abweicht |
| Datenalter, Quellendifferenz, Datenabdeckung, … erreichbar | Diagnose |

### 10. Ereignisliste

Ein **Ereignis** beginnt, wenn die Frequenz das Ereignisband verlässt, und endet, wenn sie 30 Sekunden lang
wieder innerhalb liegt. Ereignisse, die ±3 Minuten um eine Handelsblock-Grenze beginnen und unter
„Warnung“ bleiben, werden als **Handelswechsel** markiert – nur ein Hinweis, unterdrückt wird nichts.

| | Ereignisband | Handelsblöcke |
|---|---|---|
| Kontinentaleuropa | ±50 mHz | 15 min (:00, :15, :30, :45) |
| Großbritannien | ±100 mHz (das Netz schwankt deutlich stärker) | 30 min (:00, :30) |

Dashboard-Beispiel (Markdown-Karte, Entitäts-ID anpassen):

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

### 11. Ereignisse für eigene Automationen

| Ereignis | Daten |
|---|---|
| `grid_frequency_status_changed` | `old_status`, `new_status`, `escalation`, `frequency`, `minimum`, `maximum`, `worst_deviation_mhz`, `source`, `area` |
| `grid_frequency_local_mismatch` | `local_frequency`, `reference_frequency`, `deviation_mhz`, `sensor_count` |
| `grid_frequency_source_unavailable` / `_restored` | `source`, `error` |
| `grid_frequency_event_recorded` | `start`, `end`, `duration_s`, `extreme`, `deviation_mhz`, `level`, `trading_change` |

### 12. Fehlersuche

| Was du siehst | Bedeutung |
|---|---|
| Quellendifferenz kurz nach einem Neustart „nicht verfügbar“ | Normal für etwa 10 Minuten, Gridradar muss seine 15 Minuten Verzögerung aufholen. |
| Gridradar erreichbar, aber Werte 15 Minuten alt | Normal beim kostenlosen Konto. |
| Gridradar „zu viele Anfragen“ | Derselbe Token wird noch woanders genutzt (z. B. in einem alten REST-Sensor). |
| Energy-Charts kurz nicht erreichbar | Gelegentliche Zeitüberschreitungen auf deren Seite. Eine Quelle gilt erst nach 3 Fehlschlägen in Folge als ausgefallen. |
| „Lokale Abweichung erkannt“ bei einfachen Messgeräten | Günstige Messgeräte sind nur auf etwa ±100 mHz genau. Die erlaubte lokale Abweichung erhöhen. |

### 13. Lizenz

Die Lizenz in einfachen Worten:

Copyright (C) 2026 BaronT808

- **Der Code dieser Integration** (alle Dateien in diesem Repository, auch Logo und Icon) steht unter der
  **[GNU General Public License v3.0](LICENSE)** (GPL-3.0).
- **Was du darfst:** sie kostenlos nutzen, verändern und weitergeben – privat und kommerziell.
- **Was du musst:** Gibst du eine veränderte oder unveränderte Version weiter, musst du den vollständigen
  Quellcode ebenfalls unter der GPL-3.0 veröffentlichen, den Urheberrechtshinweis behalten und angeben, was du geändert hast.
- **Was nicht geht:** dieses Werk oder eine darauf aufbauende Version zu einem geschlossenen Produkt machen.
  Alle sollen davon profitieren, niemand soll es sich exklusiv aneignen.
- Es gibt keine Gewährleistung.
- **Logo und Icon** sind ein eigener Entwurf und zeigen weder das Logo eines Datenanbieters noch das von Home Assistant.
- **Die Daten gehören nicht zu diesem Projekt.** Jede Quelle hat eigene Bedingungen, die du akzeptierst,
  wenn du die Quelle einschaltest:

| Quelle | Bedingungen |
|---|---|
| Energy-Charts (Fraunhofer ISE) | Daten unter **CC BY 4.0** – frei nutzbar mit Quellenangabe. Die Integration nennt die Quelle an jeder Entität. |
| Gridradar | Nutzung mit deinem **eigenen Konto** nach den Nutzungsbedingungen von Gridradar. |
| netzfrequenzmessung.de | Vom Betreiber **nur für die private Nutzung** freigegeben, höchstens eine Abfrage pro Sekunde. Standardmäßig aus. |
| Elexon BMRS | Öffentliche Daten nach den Lizenzbedingungen von Elexon, Quellenangabe erforderlich. |

Dieses Projekt steht in keiner Verbindung zu diesen Anbietern oder zu Home Assistant und wird von ihnen weder unterstützt noch empfohlen.
