# NiroDash: read-only diagnostic dashboard for the Kia Niro EV (2023–2024)

A Windows 11 application that connects over **Bluetooth Low Energy** to a **Vgate iCar Pro BLE 4.0** OBD-II adapter. It shows high-voltage battery data, fault codes (DTCs) and other information from your Kia Niro EV.

> ⚠️ **Read-only and use at your own risk.** NiroDash only *reads* data. It cannot clear fault codes, reset ECUs, write parameters or activate anything. This is enforced in code by an allow-list with automated tests (see "Safety").
> This software is not affiliated with Kia or Vgate. Using diagnostic tools is your own responsibility and can have consequences for your warranty. **Use it only while parked or as a passenger**: never operate the dashboard while driving.

**Status:** milestone 3: connection, sample read and capture, live **Overview** and **Battery** tabs with automatic polling and car-state detection. Battery data is verified on a real 2024 Niro EV (SG2). Milestone 5 adds Charging, Drive & motor, Tyres, Climate, History (SQLite) and Explorer. Milestone 4 added **Diagnostics**: ECU discovery, fault codes from every module (UDS) and standard OBD, and a PDF/HTML/CSV report.

---

## 1. Requirements
- Windows 11 with Bluetooth that supports BLE. Almost every recent laptop does: in *Device Manager → Bluetooth* you should see "Microsoft Bluetooth LE Enumerator".
- Adapter: Vgate iCar Pro **BLE 4.0**. It is **not** a "classic" Bluetooth model, so it does not show up as a COM port.
- For development or building: Python 3.12 and Git (already installed on this computer).

## 2. Running (development)
In PowerShell, inside the project folder:
```powershell
.\.venv\Scripts\python.exe -m nirodash            # normal mode (real adapter)
.\.venv\Scripts\python.exe -m nirodash --mock     # simulator, no car needed
.\.venv\Scripts\python.exe -m nirodash --mock-state charging   # simulator in "charging" state
.\.venv\Scripts\python.exe -m nirodash --replay C:\path\capture-....jsonl   # replay a capture
```

To set up the environment from scratch (on another computer):
```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

## 3. Connecting to the car: step by step
1. **Close Car Scanner, Torque, etc. on your phone, or turn off its Bluetooth.** The adapter only accepts *one* BLE connection at a time.
2. **Do not pair the adapter in Windows Settings.** BLE GATT access works without pairing, and pairing can get in the way. If you already paired it: *Settings → Bluetooth & devices → (adapter) → Remove device*.
3. Plug the adapter into the OBD port (under the dashboard, on the driver's side).
4. Put the car in **READY** (brake pedal + START button). With the car OFF, most ECUs do not answer.
5. In NiroDash: **Connection** tab → **Search for adapters** → select the adapter (usually "IOS-Vlink" or "Android-Vlink"; likely adapters are highlighted) → **Connect**.

## 4. Capture mode (to help fix the data for your car)
Most published PIDs are for the first-generation e-Niro (2019–2022). To confirm them on your car (2023–24), use **Connection → Record raw session**. This creates a `capture-YYYYMMDD-HHMMSS.jsonl` file in `Documents\NiroDash\captures`, containing every request and response with timestamps.
- "Mask VIN" is on by default: the last 6 characters of the VIN are replaced with zeros.
- Send me that file together with the application log (see "Troubleshooting").

## 5. Safety (read-only): how it is guaranteed
- **Single choke-point.** Every byte sent to the adapter passes through `SafeCommandGuard`, which uses an **allow-list**.
- **Allowed:**
  - OBD modes 01, 02, 03, 06, 07, 09 and 0A.
  - UDS 0x22 (read identifier).
  - UDS 0x19 (read DTCs, with read-only sub-functions).
  - Adapter configuration commands that write nothing to permanent memory.
- **Impossible to send:**
  - Mode 04 (clear codes).
  - UDS 10, 11, 14, 27, 28, 2E, 2F, 31, 34–37, 3D and 85.
  - `ATPP` and `AT@3` (adapter memory writes).
  - Any other command.
- **No bypass.** There is no "advanced mode", flag or environment variable that turns the guard off. The Explorer and raw console also go through it.
- **Tested.** More than 800 automated tests prove the rules, including random fuzzing. Run them with `.\.venv\Scripts\python.exe -m pytest`.

## 6. Data and privacy
- Nothing leaves your computer. No telemetry and no internet.
- Data, captures and exports go in `Documents\NiroDash\`. Settings and logs go in `%LOCALAPPDATA%\NiroDash\`.

## 7. Car battery (12 V)
- Don't leave the adapter plugged in for long periods with the car parked, because it drains the 12 V battery.
- The application stops polling when the car falls asleep.

## 7a. What the app reads in each car state (measured on a 2024 Niro EV)
| State | 12 V at adapter | What answers | Polling |
|---|---|---|---|
| READY | ≈ 13.1 V | everything (BMS, motor, VCU, charger, HVAC, TPMS, ABS…) | normal rates |
| Charging (AC) | ≈ 13.1 V, battery current negative | everything, incl. instrument cluster (odometer) | normal rates |
| Switched off | ≈ 11.9 V, current 0 | BMS, VCU, TPMS, ABS, IGPM only | one check every 30 s, stops after 10 min |
| Asleep | — | nothing | stopped (press "Resume polling" after switching to READY) |

The instrument cluster (odometer) did not always answer in READY; the app retries with a longer timeout and keeps the last value.

## 7b. Status thresholds (colours)
| Value | Warning | Critical |
|---|---|---|
| SOC | ≤ 15 % | ≤ 7 % |
| SOH | ≤ 80 % | ≤ 70 % |
| 12 V battery | ≤ 12.2 V or ≥ 15.0 V | ≤ 11.8 V or ≥ 15.5 V |
| Battery temperature | ≤ 0 °C or ≥ 40 °C | ≤ −10 °C or ≥ 50 °C |
| Cell imbalance (delta) | ≥ 40 mV | ≥ 80 mV |
| Tyre pressure | ≤ 2.0 or ≥ 3.0 bar | ≤ 1.7 or ≥ 3.3 bar |

A hollow circle "○" next to a value means it is decoded with a borrowed definition and not yet confirmed on your car.
## 7c. Diagnostics (fault codes)
- **Analisar (rápido):** probes the known Kia/Hyundai module addresses (about 30), reads each module's identification and fault codes (UDS 0x19), plus the standard OBD codes (stored/pending/permanent) and freeze frame. About 20–40 s.
- **Varrimento completo:** probes every address 700–7F7 to find modules not on the list. About 1–2 min.
- Read-only: nothing is cleared. There is deliberately **no "clear codes" button**; use the dealer or a separate tool if you ever need to clear codes.
- Code descriptions: generic codes use the OBDex table (English). Kia-specific codes show "manufacturer-specific – description not available" because no reliable public source exists.
- The report (PDF/HTML/CSV) is saved in `Documents\NiroDash\reports`. "Hide part of the VIN" is on by default.
- Polling pauses during a scan and resumes afterwards.
## 7d. The other tabs (milestone 5)
- **Carregamento:** charging state (AC/DC/plugged), power into the battery, energy added in this session, time to 100 % (estimate), charger power, AC current, station limit from the pilot signal (J1772), inlet temperatures, power-vs-SOC curve, lifetime charge counts and hours.
- **Condução e motor:** speed (VCU), battery power (regen shown as "A regenerar"), motor rpm, accelerator, and a trip computer since connecting: distance, energy used/regenerated, consumption, peak power. "Repor" resets the trip.
- **Pneus:** pressures (confirmed against the car) and temperatures (unverified) on a car outline.
- **Climatização:** cabin, outside and vent temperatures, heater loop.
- **Histórico e registos:** every connection is logged to `Documents\NiroDash\nirodash.db` (about one value per second per signal). Pick a session, chart any value, export CSV/Excel, delete a session, or replay a capture file.
- **Explorador:** send any allowed read request to a module and see the raw reply with numbered bytes and known values; scan a range of identifiers (UDS 22, max 256) to discover data. Everything passes the safety guard; write/clear requests are blocked.
## 8. Troubleshooting
| Symptom | Likely cause / fix |
|---|---|
| "Bluetooth is turned off" | Turn on Bluetooth in Windows quick settings. |
| Adapter does not appear in the search | It's in use by the phone (close the app or turn off Bluetooth), it isn't powered (check its LED), or it's paired in Windows (remove it). Try again. |
| Connects but "the adapter did not answer" | Unplug and replug the adapter, wait 5 s, try again. |
| "NO DATA" / car does not answer | Car not in READY, or asleep. Switch to READY. |
| Values marked "unverified" | PID borrowed from the first-generation e-Niro, not yet confirmed on the 2023+ model. Send a capture. |

Application log: `%LOCALAPPDATA%\NiroDash\Logs\nirodash.log` (rotating, 5 × 2 MB).

## 9. Build (portable executable)
Arrives in milestone 6: `.\scripts\build.ps1` creates `dist\NiroDash-portable-x.y.z.zip`.
- The executable is not code-signed, so Windows SmartScreen will show "Windows protected your PC". Click **More info → Run anyway**.
- Signing would need a paid code-signing certificate.

## 10. PID sources (credits)
- OBDb/Kia-Niro-EV and OBDb/Kia-Niro (CC BY-SA 4.0): https://github.com/OBDb
- JejuSoul/OBD-PIDs-for-HKMC-EVs: https://github.com/JejuSoul/OBD-PIDs-for-HKMC-EVs
- meatpiHQ/wican-fw vehicle profiles: https://github.com/meatpiHQ/wican-fw
- OBDex generic DTC titles (data CC0-1.0): https://github.com/foerbsnavi/OBDex. Rebuilt with `scripts/build_dtc_table.py`.

Each PID in `src/nirodash/data/pids/*.yaml` records its source and whether it has been verified on a 2023–24 Niro EV.
