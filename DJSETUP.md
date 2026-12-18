# DJ-Setup: Mixxx, JC-303 und Furnace

Unser Linux-Setup hat drei getrennte Wege: **MIDI** für Takt und Transport,
**PipeWire** für den Ton und **lokale Unix-Sockets** für Dog-Befehle und Events.
Der MIDI-Sync braucht keinen laufenden Dog. Ein erreichbarer Dog-Socket
bestätigt umgekehrt weder den MIDI-Takt noch den Ton.

## Einmal einrichten

1. **Mixxx ist der Taktgeber.** In **Preferences → Controllers** das Mapping
   **Deck MIDI Clock** auf den MIDI-Ausgang laden und **Use global MIDI
   clock (Mira build)** einschalten. Das Mapping besteht aus
   `Deck-MIDI-Clock.midi.xml` und `Deck-MIDI-Clock.js`; Details stehen im
   Mixxx-Fork unter `tools/deck-midi-clock.md`. Nur eine Instanz des
   Clock-Mappings aktivieren. Wenn kein Port angeboten wird, zuerst den
   virtuellen ALSA-MIDI-Port prüfen; für die Mixxx-Option **Enable MIDI
   Through Port** ist ein Mixxx-Neustart nötig.
2. **Beide Empfänger an `Midi Through Port-0`.** JC-303 und Furnace dürfen
   denselben Port hören. In der 303 unter **SEQ → Sync Mode** **Midi Clock**
   wählen und unter **Start Mode** **Transport**, wenn sie auf Mixxx’ Start
   loslaufen soll. **Note Trigger** wartet stattdessen auf eine Note.
3. **Furnace hört nur den Takt.** Unter **Settings → MIDI → MIDI input**
   `Midi Through:Midi Through Port-0` wählen, **Note input** aus und
   **Listen to MIDI clock** an, dann **Apply**. **Send MIDI clock** bleibt
   aus. Sonst kann Furnace die Noten der 303 mitspielen, auch bei leerem
   Pattern. Für bewusstes Spielen per MIDI-Klaviatur den Notenweg getrennt
   einrichten oder Note Input gezielt verwenden.
4. **Audio prüfen und einpegeln.** Bei uns gehen alle drei Apps auf denselben
   analogen PipeWire-Ausgang. Discord bekommt sie zusätzlich über
   `discord_capture`, GLStream nimmt den Monitor des analogen Ausgangs ab.
   Auf anderen Rechnern können die Namen abweichen. Erst den Pegel pro App
   einstellen, dann den gemeinsamen Ausgang; mehr Main-Gain in Mixxx ändert
   das Verhältnis der Apps nicht.

Für Dog-Steuerung aus unterschiedlichen Unix-Konten siehe
[Gruppenrechte und Socket-Pfade](README.md#different-linux-accounts). Auf
Mogwai liegen die Sockets in `/srv/jc303-control`; Mixxx verwendet dort
`mixxx.sock` und die 303 `instance-1.timeline.sock`. Die LaunchPanel-Starter
setzen die nötigen Umgebungsvariablen. Wenn ein Start über das normale
App-Menü funktioniert, Dog die App aber nicht erreicht, zuerst den
Startweg und den Socket-Pfad prüfen. Die Sockets bleiben lokal und privat.

## Spielen und synchronisieren

- **Erst Beatgrid prüfen.** Mixxx nimmt das Tempo vom spielenden Deck. Wenn
  beide spielen, liefert das zuletzt gestartete Deck das Tempo; pausiert es,
  übernimmt das andere spielende Deck. Die globale Taktphase bleibt bei
  solchen Wechseln erhalten.
- **Die Eins setzen:** In der LateNight-Skin schaltet **MIDI 1** neben dem
  Beatgrid-Bereich **AUTO → MANUAL → OFF → AUTO**. Der Klick auf **MANUAL**
  setzt die Eins und schickt einen neuen MIDI-Start. **OFF** schickt bei
  laufender Clock Stop und setzt den Takt aus. In **AUTO** startet die Clock
  standardmäßig auf dem nächsten Beat. Nur mit **1. Takt-Ermittlung
  automatisch aktivieren** versucht sie, den Taktanfang aus dem Grid zu
  bestimmen; diese Option kann aus bleiben, wenn die Eins von Hand sitzt.
- **Einen frischen Start senden**, wenn 303 oder Furnace erst bei laufendem
  Deck geöffnet wurden oder neu in den Takt sollen. Laufende Clock-Pulse
  allein sagen ihnen nicht, wo die Eins ist. Wenn kein Deck mehr spielt,
  stoppt Mixxx die Clock.
- **Furnace neu im Pattern einsetzen:** Der zweite Knopf über dem Pattern,
  **Play from the beginning of this pattern**, wartet im gepatchten Build
  bei aktivem MIDI-Sync auf die nächste Eins im 4/4-Takt. Er startet dann in
  Zeile 0 des aktuellen Patterns, statt sofort aus dem Takt zu springen.
  Lokales Stoppen lässt Furnace den Takt weiter mitzählen.
- **MODs finden:** Der Reiter **Bibliothek** rechts neben **Samples** listet
  `*.mod` und `mod.*` auch in Unterordnern. Voreingestellt ist
  `~/Music/AmigaMods`. Die Liste öffnet oder startet keinen Track.
- **Nicht mit Deck-Sync verwechseln:** `dj.sync` steuert den Mixxx-Sync
  zwischen Decks. `tb.chain` setzt den internen 303-Sequencer auf einem
  Mixxx-Takt ein, folgt späteren BPM-Änderungen aber nicht. Für laufendes
  Mitziehen ist hier MIDI Clock der richtige Modus.

Die Clock liefert 24 Pulse pro Viertelnote. Das ist keine Garantie für
samplegenaue Audioausgabe über Prozessgrenzen: Audio-Puffer, verspätete
Pulse und Cue-/Loop-Sprünge können hörbar sein. Für den Soundcheck erst
einen Beat plus 303 hörbar vergleichen, dann Furnace dazunehmen.

## 303-Patterns und Pegel

```text
.tb.pattern 2 XC#2! 0 C# E - 0 C#~ G# 0 - C#2! 0 B1 C#2 - E G#~ 0 C#!
.tb.pattern 2
.tb.pattern
.tb.vol 0.72
```

Der erste Befehl ersetzt ausschließlich Slot **2** und startet oder stoppt
nicht. Der zweite liest diesen Slot, der dritte alle acht Slots. **LoopLen 4**
spielt Slots 1–4; mit **Follow** folgt die sichtbare Step-Reihe der Wiedergabe.
Die Beispiele benutzen
den Bash-Trigger `.`; im lokalen TCP-Client ist er normalerweise `$`.

`X` setzt Sägezahn, `Y` Rechteck, `0` eine Pause und `!` einen Accent.
`~` schaltet Drive für genau diesen Step ein – auch bei ausgeschaltetem
Drive am Panel. Enthält das Pattern ein `~`, umgehen die anderen Steps
Drive. Wenn eine Line anders klingt als erwartet, separat A/B testen:
einmal ohne `!`, einmal ohne `~`. So bleiben Accent und Verzerrung
unterscheidbar.

**Volume 0 muss am 303-Ausgang stumm sein.** Im älteren Build war der
Regler vor dem nachgeschalteten Drive und 0 entsprach nur −60 dB. Im
gepatchten Build sitzt der Master dahinter und mutet nach einem kurzen
Fade wirklich. Das haben wir beim MIDI-Neustart offline und am Live-Ausgang
der 303 geprüft. Der Klang bei Nicht-Null kann sich gegenüber älteren Builds
unterscheiden, weil der Master den Drive nicht mehr mit anfährt.

## Wenn etwas nicht passt

| Symptom | Zuerst prüfen |
| --- | --- |
| Die 303 ist offen, spielt aber nicht. | **Sync Mode = Midi Clock**, **Start Mode = Transport**, ein nichtleeres Pattern und ein spielendes Mixxx-Deck. Bei Bedarf frische Eins senden. |
| Furnace klingt bei leerem Pattern. | **Note input** aus und **Apply**. Auf dem gemeinsamen Port haben wir neben der Clock auch Note On/Off von der 303 gemessen. |
| Bei 303-Volume 0 ist noch Ton zu hören. | Prüfen, ob die neue Standalone-Binary läuft. Danach die App-Ausgänge getrennt messen: Bei uns war die 303 stumm, der Ton kam von Furnace und Mixxx. |
| Der Sound ist lokal da, aber nicht in Discord oder GLStream. | In der Desktop-Session mit `pw-link -l` den Weg zum gewünschten Ziel prüfen. Discord-Capture und Stream-Monitor sind verschiedene Ziele. |
| Dog findet Mixxx oder die 303 nicht. | LaunchPanel-Starter, Socket-Pfad und Gruppenrechte prüfen. Mit `$mixxx ping` nur die Verbindung testen. |

`aconnect -l` zeigt die MIDI-Verbindungen. Mit `aseqdump -p 14:0` kann man
auf dem Testrechner Clock, Start, Stop und Noten getrennt beobachten.
`14:0` ist ein Beispiel: vorher den Port mit `aseqdump -l` ermitteln.

Für die Live-Arbeit lesen wir App-Events bei Bedarf im Hintergrund vom
Socket: Mixxx liefert Push über `watch`, die 303 hält einen kleinen
abfragbaren Puffer. Automatisches Weiterleiten in die Arbeitssitzung muss
dafür nicht eingeschaltet sein. Bedienbefehle und Zeitkurven stehen unter
[Local Mixxx control](README.md#local-mixxx-control).

## Furnace über Dog (Linux)

Furnace mit `FURNACE_CONTROL_DIR` starten. Das absolute Verzeichnis muss
dem Tracker-Benutzer gehören: privat mit 0700 oder für die gemeinsame
DJ-Gruppe mit 2770 und gesetzter numerischer `DJ_CONTROL_GID`.
Nur die erste Instanz im Verzeichnis bedient `furnace.sock`.
Dog nutzt `FURNACE_CONTROL_DIR` bzw. `audio_furnace_control_dir`,
sonst das JC-303-Verzeichnis. Zugriff nur als Owner über Bash oder TCP.

- `.fur` zeigt Wiedergabe, Sync, MIDI-BPM, Masterlautstärke, Kanalzahl,
  Abspielposition und die im Editor gewählte Order. Bei `busy` das Intro abwarten.
- `.fur sync 1` folgt Mixxx (waiting → locked). `.fur sync 0` koppelt ab.
  `.fur sync 2` aktiviert Lead. MIDI-Ausgang wählen, andere Clock-Sender auf
  dem Port ausschalten, dann `.fur play`: 24 Pulse pro Beat, 16 nummerierte Beats.
  Ein Wechsel kann die Wiedergabe stoppen. `.fur play` und `.fur stop`
  funktionieren nur mit interner Clock.
- `.fur vol 80` setzt den Song-Master in Prozent (0–300, 100 = unverstärkt).
- `.fur channel 2` zeigt Mute und Pattern von Kanal 2. `.fur mute 2 1`
  schaltet ihn stumm, `.fur mute 2 0` wieder frei. Kanäle zählen ab 1.
- `.fur melody` liest den 16-Zeilen-Block am Cursor des aktuellen Kanals,
  `.fur melody 2` denselben Block aus Kanal 2. Die Zahlen sind Furnace-Noten
  (60 = C-0), `-` bedeutet kein neuer Ton. Das Pattern bleibt unverändert.
- `.fur melody64 2` liest die Zeilen 0–63 von Kanal 2 in der Editor-Order.
  Ohne Kanalnummer gilt der Cursor-Kanal. Die 303 übernimmt die vier Blöcke
  mit einer gemeinsamen Oktavverschiebung.
- `.fur pattern 2 0A` wählt einen vorhandenen Hex-Slot für Kanal 2
  in der **Editor-Order**. Auch die folgenden Befehle beziehen sich auf diese Order:
- `.fur.new 2` legt ein leeres Pattern an, `.fur.copy 2` kopiert das aktuelle
  Pattern. Beide wechseln auf einen freien Slot in Kanal 2.
- `.fur.prev 2` geht zum nächstkleineren belegten Slot wie `<`.
- `.fur.clear 2` leert den aktuellen Slot ohne Nachfrage, auch für andere Orders,
  die ihn verwenden. Rückgängig in Furnace. Die Slotnummer bleibt erhalten.
  Die Kurzformen gehen auch mit Leerzeichen, z. B. `.fur copy 2`.
  Master und Pattern-Auswahl ändern den Song im Speicher, ohne ihn zu speichern.
