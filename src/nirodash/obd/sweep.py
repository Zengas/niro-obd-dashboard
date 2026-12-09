"""Read-only sample sweep used to collect real-car captures for PID verification.

Every entry is an allow-listed read (OBD 01/03/07/09/0A or UDS 22) and still
passes through SafeCommandGuard. Addresses/DIDs are candidates taken from:
  - OBDb/Kia-Niro-EV signalsets/v3/default.json  https://github.com/OBDb/Kia-Niro-EV
  - OBDb/Kia-Niro    signalsets/v3/default.json  https://github.com/OBDb/Kia-Niro
  - JejuSoul OBD-PIDs-for-HKMC-EVs (Kona/e-Niro BMS)
Most are first-generation (DE) definitions; the sweep exists to find out which
of them the 2023-24 (SG2) car answers. Note: legacy KWP '21 xx' requests used
by some DE profiles are NOT on the allow-list and are deliberately absent.
"""

from __future__ import annotations

SWEEP: list[tuple[str, str, str]] = [
    # (tx header, request, label)
    ("7DF", "0100", "OBD supported PIDs 01-20"),
    ("7DF", "0120", "OBD supported PIDs 21-40"),
    ("7DF", "0140", "OBD supported PIDs 41-60"),
    ("7DF", "0160", "OBD supported PIDs 61-80"),
    ("7DF", "0180", "OBD supported PIDs 81-A0"),
    ("7DF", "01A0", "OBD supported PIDs A1-C0"),
    ("7DF", "015B", "OBD hybrid/EV battery remaining (SOC)"),
    ("7DF", "01A6", "OBD odometer"),
    ("7DF", "0902", "VIN"),
    ("7DF", "0904", "Calibration IDs"),
    ("7DF", "090A", "ECU names"),
    ("7DF", "03", "Stored DTCs"),
    ("7DF", "07", "Pending DTCs"),
    ("7DF", "0A", "Permanent DTCs"),
    # BMS
    ("7E4", "220101", "BMS 0101 (SOC, V, I, temps, cumulative)"),
    ("7E4", "220102", "BMS 0102 (cells 1-32)"),
    ("7E4", "220103", "BMS 0103 (cells 33-64)"),
    ("7E4", "220104", "BMS 0104 (cells 65-96)"),
    ("7E4", "220105", "BMS 0105 (SOH, temps, SOC display)"),
    ("7E4", "220106", "BMS 0106"),
    ("7E4", "22010A", "BMS 010A (cells 97+?)"),
    ("7E4", "22010B", "BMS 010B"),
    ("7E4", "22010C", "BMS 010C"),
    ("7E4", "22F187", "BMS part number"),
    ("7E4", "22F189", "BMS software version"),
    ("7E4", "22F190", "BMS VIN"),
    # VCU / motor / charger
    ("7E2", "22E003", "VCU E003"),
    ("7E2", "22E004", "VCU E004 (12 V, speed)"),
    ("7E2", "22E005", "VCU E005"),
    ("7E2", "22F187", "VCU part number"),
    ("7E3", "220102", "MCU 0102"),
    ("7E3", "22E001", "MCU E001 (motor rpm)"),
    ("7E3", "22E002", "MCU E002 (motor speed)"),
    ("7E3", "22E003", "MCU E003"),
    ("7E5", "220101", "OBC 0101"),
    ("7E5", "220102", "OBC 0102"),
    ("744", "22E001", "Charger E001 (12 V aux)"),
    ("744", "22E002", "Charger E002"),
    ("744", "22E003", "Charger E003"),
    ("744", "22E004", "Charger E004 (inlet temps)"),
    # Body / cluster / climate
    ("7C6", "22B002", "Cluster B002 (odometer)"),
    ("7A0", "22B008", "BCM B008"),
    ("7A0", "22C002", "BCM C002 (TPMS IDs)"),
    ("7A0", "22C00B", "BCM C00B (TPMS pressure/temp)"),
    ("7B3", "220100", "HVAC 0100"),
    ("7B3", "220101", "HVAC 0101"),
    ("7B3", "220102", "HVAC 0102"),
    ("7D1", "22C101", "ABS/ESC C101"),
    ("7D4", "220101", "MDPS 0101"),
    ("770", "22BC03", "IGPM BC03"),
]

# Repeated a few times to capture changing live values (current, power).
LIVE_REPEAT: list[tuple[str, str]] = [("7E4", "220101")]
