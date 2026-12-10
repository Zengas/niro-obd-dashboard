# NOTICE: licence scope and third-party data

The MIT licence in [LICENSE](LICENSE) applies to the NiroDash source code. The following data
files are NOT covered by it and keep their own licences:

* src/nirodash/data/pids/*.yaml - PID definitions adapted from OBDb
  (https://github.com/OBDb), licensed CC BY-SA 4.0
  (https://creativecommons.org/licenses/by-sa/4.0/). Modified and verified
  against captures of a 2024 Kia Niro EV; the modified files are shared under
  the same licence.
* src/nirodash/data/dtc_generic.csv - generic DTC titles from OBDex
  (https://github.com/foerbsnavi/OBDex), CC0-1.0 (public domain dedication).

Third-party libraries used at run time (PySide6/Qt, bleak, pyqtgraph, NumPy,
PyYAML, pydantic, openpyxl, platformdirs) are distributed under their own
licences; see README section "Credits and licences".

This software is a read-only diagnostic tool provided without warranty. It is
not affiliated with Kia, Hyundai or Vgate. Use it only while parked or as a
passenger, at your own risk.
