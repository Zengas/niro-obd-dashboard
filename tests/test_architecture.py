"""Static checks that enforce the safety architecture across the source tree."""

from __future__ import annotations

import re
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "nirodash"


def _sources():
    return [p for p in SRC.rglob("*.py")]


def test_write_raw_only_called_from_transport_base():
    offenders = []
    for p in _sources():
        text = p.read_text(encoding="utf-8")
        for m in re.finditer(r"\._write_raw\(", text):
            if p.name != "base.py":
                offenders.append(str(p))
    assert not offenders, offenders


def test_gatt_writes_only_in_ble_write_raw():
    for p in _sources():
        text = p.read_text(encoding="utf-8")
        if "write_gatt_char" in text:
            assert p.name == "ble.py", p
            body = text.split("async def _write_raw", 1)[1].split("\n    async def ", 1)[0]
            assert text.count("write_gatt_char(") == body.count("write_gatt_char("), "write_gatt_char outside _write_raw"


def test_authorized_command_token_is_private():
    for p in _sources():
        if p.name == "guard.py":
            continue
        assert not re.search(r"(?<![A-Za-z0-9_])_TOKEN\b", p.read_text(encoding="utf-8")), p


def test_no_network_or_pywin32_imports():
    banned = re.compile(r"^\s*(import|from)\s+(socket|http|urllib|requests|httpx|aiohttp|pythoncom|win32com|pywintypes)\b",
                        re.M)
    for p in _sources():
        assert not banned.search(p.read_text(encoding="utf-8")), p


def test_no_eval_or_exec():
    for p in _sources():
        text = p.read_text(encoding="utf-8")
        assert not re.search(r"(?<![.\w])(eval|exec)\(", text), p   # builtins, not Qt's app.exec()
