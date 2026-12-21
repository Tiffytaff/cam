# cambridgestream

Zeigt eine Reolink-Akkukamera am Home Hub in Blue Iris als normale RTSP-Kamera:
ohne Ereignis Schwarzbild, bei Person oder Tier der Livestream.

Adresse für Blue Iris / VLC: `rtsp://127.0.0.1:8556/magic2`

## Einrichten

1. Python installieren.
2. In diesen Ordner legen (beides kommt nicht in Git):
   - `ffmpeg\bin\ffmpeg.exe`
   - `mediamtx\mediamtx.exe`
3. `setup.bat` doppelklicken.
4. In `cambridgestream.toml` das Passwort des Hubs eintragen.

Beim Umzug auf einen anderen PC den Ordner ohne `.venv` und `samples` kopieren und dort
`setup.bat` ausführen. `cambridgestream.toml` enthält das Passwort.

## Starten

`start.bat` doppelklicken. Neben der Uhr erscheint ein grünes Kamera-Symbol.

- Klick auf das Symbol: Konsole zeigen oder verstecken
- Rechtsklick: Log öffnen, Ordner öffnen, **Quit** beendet das Programm

Alle Meldungen stehen in `cambridgestream.log`.

## Einstellungen (`cambridgestream.toml`)

Änderungen wirken nach einem Neustart.

| Eintrag | Bedeutung |
|---|---|
| `[events] types` | diese Ereignisse starten den Stream |
| `[stream] buffer_seconds` | so lange wird nach Aufwachen oder Bewegung auf ein Ereignis gewartet |
| `[stream] follow_seconds` | Nachlauf nach dem letzten Ereignis |
| `[stream] max_seconds` | längster Clip, Puffer mitgezählt |
| `[stream] pause_seconds` | Pause nach einem Clip, der `max_seconds` erreicht hat |
| `[output] port` | Port der RTSP-Adresse |

`0` schaltet die jeweilige Zeit unter `[stream]` ab.

## Testen

```powershell
.venv\Scripts\python.exe cambridgestream.py record
```

Speichert in `samples`, was ein Zuschauer sieht (etwa 300 MB pro Stunde) und jeden
verworfenen Puffer.

Die Skripte `step1` bis `step3` sind die Zwischenschritte aus der Entwicklung.
