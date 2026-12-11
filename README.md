# NiroDash: read-only diagnostic dashboard for the Kia Niro EV (2023–2024)

NiroDash is a Windows 11 application that connects over **Bluetooth Low Energy** to a **Vgate iCar Pro BLE 4.0** OBD-II adapter. It shows the high-voltage battery (all 96 cells), charging, driving, tyres, climate and **fault codes from every module** of a second-generation Kia Niro EV (SG2, 64.8 kWh). It also logs sessions to a local database.

The interface is in **European Portuguese** by default; English can be selected in *Definições*.

> ⚠️ **Read-only, use at your own risk.**
> - NiroDash only **reads** data. It cannot clear fault codes, reset modules, change settings or activate anything. This is enforced in code by an allow-list that more than 800 automated tests check (see §8).
> - It is a personal project, not affiliated with Kia, Hyundai or Vgate.
> - Using third-party diagnostic tools is your responsibility and may matter for warranty discussions.
> - **Use it only while parked, or as a passenger.** Never operate the dashboard while driving.

### Screenshots

*Taken with the built-in simulator (no real car data), version 1.0.2.*

![Visão geral: car state, 12 V battery, fault codes, state-of-charge ring with power, power chart and key values](docs/screenshots/overview.png)

| | |
|---|---|
| **Bateria**: 96 cell voltages, temperature sensors, lifetime counters<br>![Bateria](docs/screenshots/battery.png) | **Carregamento**: charge ring, power-vs-SOC curve, charger and session details<br>![Carregamento](docs/screenshots/charging.png) |
| **Condução e motor**: speedometer, speed and power charts, trip computer<br>![Condução e motor](docs/screenshots/drive.png) | **Pneus**: pressure and temperature per wheel, outside temperature<br>![Pneus](docs/screenshots/tyres.png) |
| **Climatização**: cabin, outside and heating temperatures on a car drawing<br>![Climatização](docs/screenshots/climate.png) | **Diagnóstico**: read-only fault-code scan of every module, with report export<br>![Diagnóstico](docs/screenshots/diagnostics.png) |
| **Light theme** (*Definições → Tema*)<br>![Visão geral, light theme](docs/screenshots/overview_light.png) | |

---

## 1. Quick start (portable app)

1. Download the latest `NiroDash-portable-<version>.zip` from [**Releases**](https://github.com/Zengas/niro-obd-dashboard/releases/latest), then unzip it anywhere (for example `C:\Programs\NiroDash`). Keep the whole `NiroDash` folder together.
2. Run `NiroDash.exe`.
3. The first time, Windows SmartScreen may say *"Windows protected your PC"*. Click **More info → Run anyway**. This happens because the app isn't code-signed, which costs a few hundred euros a year. The app makes no network connections.
4. Optional: *Definições → Criar atalhos* creates Desktop and Start-menu shortcuts.

Requirements:
- Windows 11 with a Bluetooth radio that supports BLE. Almost all recent laptops do: *Device Manager → Bluetooth* lists "Microsoft Bluetooth LE Enumerator".
- A Vgate iCar Pro **BLE 4.0**. The BLE model does not appear as a COM port; the app talks to it directly over Bluetooth LE.

## 2. Connecting to the car

1. **Close Car Scanner, Torque or similar on your phone**, or turn the phone's Bluetooth off. The adapter accepts only one connection at a time.
2. **Don't pair the adapter in Windows Settings.** It isn't needed and can get in the way. If it is already paired: *Settings → Bluetooth & devices → (adapter) → Remove device*.
3. Plug the adapter into the OBD port, under the dashboard on the driver's side.
4. Put the car in **READY** (brake pedal + START).
5. In **Ligação**: *Procurar adaptadores* → select **IOS-Vlink** (marked "★ provável adaptador") → **Ligar**.

The app then reads the car by itself, polling only what the visible tab needs. The top bar shows the car state (READY / A carregar / Desligado / A dormir), the 12 V voltage and the connection.

**What the car answers in each state** (measured on a 2024 Niro EV):

| State | 12 V at adapter | What answers | Polling |
|---|---|---|---|
| READY / driving | ≈ 13.0–13.7 V | everything | normal rates |
| Charging (AC) | ≈ 13.1 V, battery current negative, motor stopped | everything, including the instrument cluster | normal rates |
| Switched off | ≈ 11.9–12.6 V | battery, VCU, tyres, ABS, IGPM only | one check every 30 s, stops after 10 min |
| Asleep | — | nothing | stopped. Switch to READY, then press "Retomar leituras" |

## 3. The tabs

| Tab | What it shows |
|---|---|
| **Ligação** | Adapter search and connection, adapter information, VIN, 12 V, session recording (capture), a "sample read" for verification, a read-only console, and the connection log. |
| **Visão geral** | SOC (dashboard and BMS), battery power (+ discharge / − charge), car state, 12 V, pack voltage and current, SOH, battery temperatures, odometer, OBD fault-code count, and a 10-minute power chart. |
| **Bateria** | All **96 cell voltages** as a heat-map (▲ highest, ▼ lowest, hover for the value), imbalance (delta) and its trend, 16 temperature sensors, lifetime counters: **charging sessions (AC / DC / total, with hours)**, **equivalent full cycles**, energy and charge throughput, operating time and isolation resistance. The session counters count every plug-in, however short; equivalent cycles = lifetime energy charged ÷ 64.8 kWh. |
| **Carregamento** | AC/DC charging state, power into the battery, energy added, time to 80 %/100 % (estimate), charger power, AC current, the station's limit (J1772 pilot), inlet temperatures, the power-vs-SOC curve, and lifetime charge counts and hours. |
| **Condução e motor** | Speed, power ("A regenerar" during regen), motor rpm and accelerator. The **trip computer** (distance, energy used and regenerated, consumption, peak power) counts from the moment you connect; *Repor* resets it. |
| **Pneus** | Pressure and temperature per wheel on a car outline. |
| **Climatização** | Cabin, outside and vent temperatures, and the heater loop. |
| **Diagnóstico** | **Analisar (rápido)** checks the 28 modules found on this car, about 30 s. **Varrimento completo** checks every address 700–7F7, about 2 min. It reads each module's part numbers and fault codes (with status flags) plus the standard OBD codes and freeze frame, and exports a **PDF / HTML / CSV** report. |
| **Histórico e registos** | Every connection is logged locally (about one value per second). Choose a session, chart any value, export **CSV / Excel**, delete a session, or replay a capture file. |
| **Explorador** | Advanced and read-only: send an allowed read request to a module and see the raw reply with numbered bytes and known values, or scan a range of identifiers (UDS 22) to discover data. Write and clear requests are blocked here as well. |
| **Definições** | Language, theme, polling rates, auto-stop, reconnection, logging, data folder, alert thresholds, shortcuts, and the About section. |

A hollow circle **○** next to a value means it is decoded with a definition borrowed from the first-generation e-Niro and **not yet confirmed on your car**.

## 4. What has been verified on a real 2024 Niro EV

| Verified (captures + cross-checks + your confirmation) | Decoded, plausible, not yet confirmed (○) |
|---|---|
| Pack voltage (= sum of 96 cells), current and sign, power, BMS SOC, dashboard SOC (91.5 % vs 91 % shown), SOH (= Car Scanner and dealer), 96 cell voltages, min/max cell, 16 temperatures, 12 V (BMS), lifetime kWh/Ah counters (match the energy integrated over an 8 km drive), operating time, odometer (= dashboard), tyre pressures (= cluster), VCMS SOC, fault codes per module, **speed** (integrated distance = odometer), **AC charging state, AC current, charger power, pilot signal, plug, AC charge counter** (two different chargers, 16 A and 24 A), **outside temperature** (= dashboard) | Accelerator, motor rpm (absolute scale), cabin/vent temperatures, DC charging values, charge hours, tyre temperatures, isolation resistance, the 4 extra temperature sensors |

Values that do not match this car are **not shown**: available charge/discharge power, "inlet temperature", and the first-generation motor/inverter temperature blocks.

## 5. Recording a session (to improve the app)

- **Ligação → Iniciar gravação** records every request and reply with timestamps to `Documents\NiroDash\captures\capture-….jsonl`.
- **Recolha de amostra** records a fixed set of ~50 read-only requests in about 30 s.
- "Ocultar parte do VIN" is on by default: the last 6 characters are replaced with zeros.

## 6. Data and privacy

- **Nothing leaves your computer.** No internet, no telemetry, no accounts.
- Sessions (`nirodash.db`), captures, reports and exports are stored in `Documents\NiroDash\`. The folder can be changed in Definições.
- Settings and the rotating application log (5 × 2 MB) are in `%LOCALAPPDATA%\NiroDash\`.
- Delete a session in *Histórico*, or delete the folder to remove everything.

## 7. Car 12 V battery and the adapter

- **Unplug the adapter when you park for long periods.** It keeps drawing power, and while the app is connected, several modules stay awake.
- With the car off, the app reads once every 30 s and **stops after 10 minutes** (configurable). It then shows "Retomar leituras".
- 12 V readings taken while the car is off are **under load**, not resting voltages. A healthy battery rests at 12.4–12.7 V after sleeping.

## 8. Safety: how "read-only" is guaranteed

- **Single choke-point.** Every byte sent to the adapter goes through `SafeCommandGuard`, which only lets through items on an **allow-list**:
  - OBD modes 01, 02, 03, 06, 07, 09 and 0A
  - UDS 0x22 (read identifier)
  - UDS 0x19 (read fault codes; read sub-functions only)
  - adapter configuration commands that write nothing permanent
- **Impossible to send:**
  - OBD mode 04 (clear codes)
  - UDS 10, 11, 14, 27, 28, 2E, 2F, 31, 34–37, 3D and 85
  - `ATPP` and `AT@3` (adapter memory writes)
  - any command not on the list
- **No bypass.** There is no "advanced mode", flag, environment variable or setting that switches the guard off. The console and the Explorer go through it too.
- **Double-checked.** The transport re-checks every command right before sending it.
- **Tested.** Tests try all 256 service bytes, tricky spellings and random input (fuzzing). Coverage of the safety code is 100 %.
- **No "clear codes" button.** Diagnostics deliberately cannot clear codes; use the dealer if a code must be cleared.

## 9. Alert thresholds (colours)

These are the defaults; they can be changed in Definições.

| Value | Warning | Critical |
|---|---|---|
| SOC | ≤ 15 % | ≤ 7 % |
| SOH | ≤ 80 % | ≤ 70 % |
| 12 V battery, car READY or charging | ≤ 12.2 V or ≥ 15.0 V | ≤ 11.8 V or ≥ 15.5 V |
| 12 V battery, car off or asleep | ≤ 11.8 V or ≥ 15.0 V | ≤ 11.4 V or ≥ 15.5 V |

The 12 V value comes from the adapter, which reads about 0.4 V below the battery terminals. A car that is off or asleep has no DC-DC converter charging the 12 V battery, so its normal voltage is lower; that is why it has its own limits. If the reading at rest stays in the warning or critical range, measure the battery with a multimeter.
| Battery temperature | ≤ 0 °C or ≥ 40 °C | ≤ −10 °C or ≥ 50 °C |
| Cell imbalance | ≥ 40 mV | ≥ 80 mV |
| Tyre pressure | ≤ 2.0 or ≥ 3.0 bar | ≤ 1.7 or ≥ 3.3 bar |

## 10. Troubleshooting

| Symptom | Likely cause / fix |
|---|---|
| "O Bluetooth está desligado" | Turn on Bluetooth in Windows quick settings. |
| Adapter not in the list | The phone is connected to it (close the app or turn off Bluetooth), the adapter is asleep or unpowered (unplug, wait 5 s, plug back in), or it's paired in Windows (remove it). Search again. |
| Connects but "o adaptador não respondeu" | Unplug and replug the adapter, wait 5 s, try again. |
| "Device … was not found" after a long pause | The adapter went into power saving. Replug it. |
| Values show "—" | That module is asleep (car off) or the tab hasn't been read yet. Switch the car to READY. |
| Odometer missing in READY | The instrument cluster sometimes answers late; the app retries and keeps the last value. |
| Diagnostics: "não legível em modo só de leitura" | That module (e.g. airbags) only reports codes in a special session that the app will never open. |
| SmartScreen warning | Click *More info → Run anyway* (see §1). |
| Text too large or cut | Compact mode switches on automatically below ~1400 px width (e.g. 1920×1080 at 150 %). Maximise the window. |

Application log: *Definições → Abrir registos da aplicação*, or `%LOCALAPPDATA%\NiroDash\Logs\nirodash.log`.

## 11. Run and build from source (developers)

```powershell
# one-time setup (Python 3.12)
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"

.\.venv\Scripts\python.exe -m nirodash                    # real adapter
.\.venv\Scripts\python.exe -m nirodash --mock             # simulator (real captured messages)
.\.venv\Scripts\python.exe -m nirodash --mock-state charging   # also: off, asleep
.\.venv\Scripts\python.exe -m nirodash --replay path\to\capture.jsonl
.\.venv\Scripts\python.exe -m pytest                      # tests

.\scripts\build.ps1        # tests -> icon -> PyInstaller -> self-test of the exe -> dist\NiroDash-portable-<version>.zip
```

Helper scripts:
- `scripts\make_icon.py` generates the icon.
- `scripts\make_sim_templates.py` builds the simulator data from the test captures.
- `scripts\build_dtc_table.py` rebuilds the generic fault-code descriptions from OBDex.

Project rules (safety, verification of PIDs, privacy) are in `CLAUDE.md`. PID definitions are YAML files in `src\nirodash\data\pids\`; each signal records its source and whether it is verified.

## 12. Credits and licences

- **NiroDash source code:** MIT licence, see [LICENSE](LICENSE). The data files listed below keep their own licences (see [NOTICE.md](NOTICE.md)).

- **PID data:**
  - [OBDb](https://github.com/OBDb) (Kia-Niro-EV, Kia-Niro), CC BY-SA 4.0. The definitions in `src/nirodash/data/pids/` are adapted from OBDb and verified/corrected against captures of a 2024 Niro EV. As derived data they are shared under **CC BY-SA 4.0**.
  - [JejuSoul/OBD-PIDs-for-HKMC-EVs](https://github.com/JejuSoul/OBD-PIDs-for-HKMC-EVs) and [meatpiHQ/wican-fw](https://github.com/meatpiHQ/wican-fw) were used for cross-checking.
- **Fault-code descriptions:** [OBDex](https://github.com/foerbsnavi/OBDex), data CC0-1.0, independently written (not SAE J2012 text). Descriptions are in English; Kia-specific codes have none.
- **Libraries:**
  - PySide6 / Qt (LGPL-3.0, used as unmodified shared libraries)
  - bleak (MIT)
  - pyqtgraph (MIT)
  - NumPy (BSD)
  - PyYAML (MIT)
  - pydantic (MIT)
  - openpyxl (MIT)
  - platformdirs (MIT)
- **Packaging:** PyInstaller (GPL-2.0 with bootloader exception).

## 13. Known limitations

- **DC charging** has not been captured yet. DC-specific values (DC state, available power) remain unverified or hidden.
- **Motor and inverter temperatures** are not available yet; the first-generation definitions don't match. The Explorer scan of module 7E3 can find them.
- The **time-to-charge** estimate assumes 64.8 kWh usable and the current power.
- **Generic code descriptions** are in English only.
