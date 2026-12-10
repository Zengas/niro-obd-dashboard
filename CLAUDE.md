# CLAUDE.md: NiroDash project rules

NiroDash is a read-only OBD-II/UDS desktop dashboard for a **Kia Niro EV 2023–2024 (2nd gen, EU spec)** on **Windows 11**. It talks to a **Vgate iCar Pro BLE 4.0** ELM327 clone over **BLE GATT** (not SPP, so there is no COM port).

Stack: Python 3.12, PySide6 (Qt 6), bleak (WinRT BLE), pyqtgraph, pydantic and YAML PID files, SQLite. Approved plan: `C:\Users\RicardoCarvalho\.claude\plans\floating-orbiting-spindle-*.md`.

## 1. READ-ONLY SAFETY: non-negotiable, never weaken

The app must **never change anything in the car or in the adapter's non-volatile memory**.

- **Single choke-point.** Every byte sent to the adapter passes through `nirodash.safety.guard.SafeCommandGuard.authorize()`.
  - It returns an `AuthorizedCommand`, and `Transport.write()` accepts nothing else.
  - `AuthorizedCommand` can only be built by the guard, using a private token.
- **Allow-list only, never a block-list.** Anything not explicitly allowed is rejected, logged and raises `ForbiddenCommandError`.
- **Allowed OBD modes:** 01, 02, 03, 06, 07, 09, 0A.
- **Allowed UDS services:**
  - 0x22 ReadDataByIdentifier.
  - 0x19 ReadDTCInformation, with sub-functions 01, 02, 04, 06, 0A only.
  - 0x3E 80 TesterPresent exists but is **disabled** (`TESTER_PRESENT_ENABLED = False`). It stays disabled unless a real-car test proves it necessary, and it never goes with a session change.
- **Forbidden (must be impossible):**
  - Mode 04.
  - UDS 10, 11, 14, 27, 28, 2E, 2F, 31, 34–37, 3D, 85, and every other service.
- **AT commands:** only the exact allow-list in `safety/allowlist.py`.
  - Never `ATPP*`, `AT@3`, `ATBRD`/`ATBRT`, `ATCAF0`, `ATFC*`, `ATCEA`, `ATCP`, 29-bit headers, or ST/VT vendor commands.
  - **Why `ATCAF0` and `ATFC*` are banned:** with auto-formatting off, the guard cannot know which bytes are the service ID.
- **Headers:** `ATSH` only with `7DF` or an 11-bit physical address `700`–`7F7`. UDS services require a physical header.
- **No bypass of any kind.** No "advanced mode", debug flag, environment variable, config key or CLI option may disable or widen the guard. The Explorer and raw console go through the same guard.
- **Mock transports sit BELOW the guard,** so tests and demos exercise it too.
- **Tests must keep proving all of this.** See `tests/test_guard.py`, including the hypothesis fuzz test. Any change to `safety/` needs:
  - the tests still passing,
  - 100 % branch coverage on `safety/`,
  - a note in the commit message.
- **Making the allow-list bigger** needs explicit approval from the user in the conversation. Explain the ISO 14229 / SAE J1979 semantics of the addition first.

## 2. PID data rules
- PIDs live in YAML under `src/nirodash/data/pids/`, never hard-coded in logic.
- Every signal carries a `source:` URL and `verified: true|false`.
  - Borrowed PIDs (first-gen e-Niro DE, Kona, Ioniq) stay `verified: false` until they are confirmed against a capture from the user's 2023–24 car.
  - Mark which capture confirmed a PID in its `notes`.
- **Byte index convention:** 0-based index into the response data **after** the positive-response SID and DID echo.
  - For `62 01 01 AA BB ...`, `AA` is byte 0.
  - For OBD mode 01, it is the data after `41 PID`.
- Formulas are declarative (bytes, signed, endian, scale, offset, bit, enum). **No `eval`.**
- Out-of-range values (`min`/`max`) are discarded, never displayed.
- Never invent DTC descriptions. Manufacturer-specific codes with no reliable source show "manufacturer-specific – description not available".
- Generic titles come from `data/dtc_generic.csv` (OBDex, CC0, English). Don't machine-translate them.
- There is no "clear DTC" feature, and there must never be one (OBD 04 and UDS 14 are forbidden).
- Diagnostics run only reads: 22 F187/F189/F191/F197, 19 01/02, OBD 02/03/07/0A. Polling is stopped gracefully (never cancelled mid-request) during scans.

## 3. Other rules
- **Privacy:** no network calls, no telemetry. All data stays local in Documents\NiroDash and %LOCALAPPDATA%\NiroDash. The VIN is masked in captures by default.
- **Threading:** bleak and the ELM session run on a dedicated worker thread with its own asyncio loop (MTA). The UI talks to it through Qt signals only.
  - Never import pywin32/pythoncom, because it forces STA and WinRT hangs.
- **UI strings:** UI text goes in `src/nirodash/i18n/pt_PT.json` and `en.json`, never hard-coded. pt-PT is the default. A test enforces key parity between the two files.
- **Commits:** commit at each milestone. Run tests with `.\.venv\Scripts\python.exe -m pytest`.
- **Changing an external library API:** check current docs (Context7) first. bleak is v3.x.

## Build
- Portable build: `.\scripts\build.ps1` runs the tests, generates the icon and simulator templates, runs PyInstaller (`packaging\nirodash.spec`), self-tests the exe (`--selftest`) and writes `dist\NiroDash-portable-<version>.zip`.
- When you bump the version, update it in `src\nirodash\__init__.py`, `pyproject.toml` and `packaging\version_info.txt`.

## Layout
- `src/nirodash/safety/`: guard and allow-list. **Security-critical.**
- `src/nirodash/transport/`: `base`, `ble`, `mock`, `capture`.
- `src/nirodash/elm/`: `parser`, `isotp`, `session`.
- `src/nirodash/obd/`: PID loader and decoder, DTC, ECUs.
- `src/nirodash/worker.py`: the asyncio worker thread bridge (owns the poller).
- `src/nirodash/poller.py`: the polling scheduler. `obd/carstate.py` holds the car-state rules, `obd/derived.py` the computed values.
- `src/nirodash/data/pids/*.yaml`: PID definitions. `data/sim_templates.json` is generated by `scripts/make_sim_templates.py` from the fixtures.
- `tests/fixtures/*.jsonl`: real-car captures from the user's 2024 Niro EV (VIN masked). They are the ground truth for PID tests.
- `src/nirodash/ui/`: Qt UI.
- `tests/`: pytest.
