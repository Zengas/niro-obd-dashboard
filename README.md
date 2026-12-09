# NiroDash: read-only diagnostic dashboard for the Kia Niro EV (2023–2024)

A Windows 11 application that connects over **Bluetooth Low Energy** to a **Vgate iCar Pro BLE 4.0** OBD-II adapter. It shows high-voltage battery data, fault codes (DTCs) and other information from your Kia Niro EV.

> ⚠️ **Read-only and use at your own risk.** NiroDash only *reads* data. It cannot clear fault codes, reset ECUs, write parameters or activate anything. This is enforced in code by an allow-list with automated tests (see "Safety").
> This software is not affiliated with Kia or Vgate. Using diagnostic tools is your own responsibility and can have consequences for your warranty. **Use it only while parked or as a passenger**: never operate the dashboard while driving.

**Status:** milestone 2 (connection, adapter, VIN, 12 V, capture). The battery tabs and the rest come in later milestones.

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

Each PID in `src/nirodash/data/pids/*.yaml` records its source and whether it has been verified on a 2023–24 Niro EV.
