"""Settings tab: language, theme, polling, logging, thresholds, data folder, shortcuts, about."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QGridLayout, QHBoxLayout, QLabel,
    QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from nirodash import __version__
from nirodash.i18n import LANGUAGES, tr
from nirodash.logging_setup import log_dir
from nirodash.ui.thresholds import DEFAULTS, THRESHOLDS
from nirodash.ui.widgets import Card, equalize_columns, styled

THRESHOLD_EDITABLE = ("aux_v", "aux_v_rest", "cell_delta_mv", "batt_t", "soc_display", "soh", "tyre_bar")


def _spin(lo: float, hi: float, step: float, decimals: int) -> QDoubleSpinBox:
    s = QDoubleSpinBox()
    s.setRange(lo, hi)
    s.setSingleStep(step)
    s.setDecimals(decimals)
    s.setFixedWidth(110)
    return s


def create_shortcuts(target: str, args: str, icon: str, working_dir: str) -> list[str]:
    """Create Desktop and Start-menu shortcuts via PowerShell/WScript.Shell (no pywin32: it forces STA)."""
    made = []
    for folder in ("Desktop", "Programs"):
        script = (
            "$s=(New-Object -ComObject WScript.Shell);"
            f"$d=[Environment]::GetFolderPath('{folder}');"
            "$l=$s.CreateShortcut((Join-Path $d 'NiroDash.lnk'));"
            f"$l.TargetPath='{target}';$l.Arguments='{args}';$l.WorkingDirectory='{working_dir}';"
            f"$l.IconLocation='{icon}';$l.Description='NiroDash - read-only Kia Niro EV dashboard';$l.Save();"
            "Write-Output (Join-Path $d 'NiroDash.lnk')"
        )
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                           capture_output=True, text=True, timeout=20,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode == 0 and r.stdout.strip():
            made.append(r.stdout.strip())
    return made


class SettingsPage(QWidget):
    def __init__(self, window):
        super().__init__()
        self.setObjectName("page")
        self.win = window
        self.s = window.settings
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inner = QWidget()
        inner.setObjectName("page")
        scroll.setWidget(inner)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(scroll)
        g = QGridLayout(inner)
        g.setContentsMargins(32, 22, 32, 24)
        g.setSpacing(18)
        self.labels: dict[str, QLabel] = {}

        def lab(key: str) -> QLabel:
            lb = styled(QLabel(), "key")
            self.labels[key] = lb
            return lb

        # --- appearance
        self.c_look = Card()
        f = QFormLayout()
        f.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.cmb_lang = QComboBox()
        for code, name in LANGUAGES.items():
            self.cmb_lang.addItem(name, code)
        self.cmb_lang.setCurrentIndex(max(0, self.cmb_lang.findData(self.s.language)))
        self.cmb_theme = QComboBox()
        f.addRow(lab("settings.language"), self.cmb_lang)
        f.addRow(lab("settings.theme"), self.cmb_theme)
        self.c_look.body.addLayout(f)
        g.addWidget(self.c_look, 0, 0, 1, 2)

        # --- polling & connection
        self.c_poll = Card()
        f = QFormLayout()
        f.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.sp_fast, self.sp_med, self.sp_slow = _spin(0.5, 10, 0.5, 1), _spin(2, 120, 1, 0), _spin(10, 600, 10, 0)
        self.sp_stop = _spin(1, 120, 1, 0)
        self.sp_fast.setValue(self.s.poll_fast_s)
        self.sp_med.setValue(self.s.poll_medium_s)
        self.sp_slow.setValue(self.s.poll_slow_s)
        self.sp_stop.setValue(self.s.sleep_stop_minutes)
        self.chk_reconnect = QCheckBox()
        self.chk_reconnect.setChecked(self.s.auto_reconnect)
        f.addRow(lab("set.fast"), self.sp_fast)
        f.addRow(lab("set.medium"), self.sp_med)
        f.addRow(lab("set.slow"), self.sp_slow)
        f.addRow(lab("set.stop"), self.sp_stop)
        f.addRow(lab("set.reconnect"), self.chk_reconnect)
        self.c_poll.body.addLayout(f)
        self.lbl_poll_hint = styled(QLabel(), "muted")
        self.lbl_poll_hint.setWordWrap(True)
        self.c_poll.body.addWidget(self.lbl_poll_hint)
        g.addWidget(self.c_poll, 0, 2, 1, 2)

        # --- data & privacy
        self.c_data = Card()
        f = QFormLayout()
        f.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.lbl_folder = QLabel(str(self.s.documents_dir))
        self.lbl_folder.setWordWrap(True)
        self.lbl_folder.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.chk_log = QCheckBox()
        self.chk_log.setChecked(self.s.extra.get("logging_enabled", True))
        self.chk_mask = QCheckBox()
        self.chk_mask.setChecked(self.s.mask_vin_in_captures)
        f.addRow(lab("set.folder"), self.lbl_folder)
        f.addRow(lab("set.logging"), self.chk_log)
        f.addRow(lab("set.mask"), self.chk_mask)
        self.c_data.body.addLayout(f)
        row = QGridLayout()                                   # 2 + 1 buttons: the card is one third wide
        row.setSpacing(8)
        self.btn_folder, self.btn_open, self.btn_logs = QPushButton(), QPushButton(), QPushButton()
        row.addWidget(self.btn_folder, 0, 0)
        row.addWidget(self.btn_open, 0, 1)
        row.addWidget(self.btn_logs, 1, 0, 1, 2)
        self.c_data.body.addLayout(row)
        self.lbl_privacy = styled(QLabel(), "muted")
        self.lbl_privacy.setWordWrap(True)
        self.c_data.body.addWidget(self.lbl_privacy)
        g.addWidget(self.c_data, 0, 4, 1, 2)

        # --- thresholds
        self.c_thr = Card()
        tg = QGridLayout()
        tg.setHorizontalSpacing(10)
        self.thr_spins: dict[str, list[QDoubleSpinBox | None]] = {}
        self.thr_head = [styled(QLabel(), "key") for _ in range(4)]
        for c, h in enumerate(self.thr_head):
            tg.addWidget(h, 0, c + 1)
        for r, key in enumerate(THRESHOLD_EDITABLE, 1):
            tg.addWidget(lab(f"thr.{key}"), r, 0)
            spins = []
            for c, val in enumerate(THRESHOLDS[key]):
                if val is None:
                    spins.append(None)
                    tg.addWidget(QLabel("—"), r, c + 1)
                    continue
                sp = _spin(-50, 1000, 0.1 if abs(val) < 20 else 1, 2 if abs(val) < 20 else 0)
                sp.setValue(val)
                sp.valueChanged.connect(self._thresholds_changed)
                tg.addWidget(sp, r, c + 1)
                spins.append(sp)
            self.thr_spins[key] = spins
        self.c_thr.body.addLayout(tg)
        self.btn_thr_reset = QPushButton()
        self.btn_thr_reset.clicked.connect(self._thresholds_reset)
        self.c_thr.body.addWidget(self.btn_thr_reset, 0, Qt.AlignmentFlag.AlignLeft)
        g.addWidget(self.c_thr, 1, 0, 1, 4)

        # --- shortcuts & about
        self.c_about = Card()
        self.lbl_about = QLabel()
        self.lbl_about.setWordWrap(True)
        self.lbl_about.setOpenExternalLinks(True)
        self.lbl_about.setTextFormat(Qt.TextFormat.RichText)
        self.c_about.body.addWidget(self.lbl_about)
        row = QHBoxLayout()
        self.btn_shortcut = QPushButton()
        row.addWidget(self.btn_shortcut)
        row.addStretch(1)
        self.c_about.body.addLayout(row)
        self.lbl_status = styled(QLabel(""), "muted")
        self.lbl_status.setWordWrap(True)
        self.c_about.body.addWidget(self.lbl_status)
        g.addWidget(self.c_about, 1, 4, 1, 2)
        equalize_columns(g)
        for _c in range(6):
            g.setColumnStretch(_c, 1)
        g.setRowStretch(3, 1)

        self.cmb_lang.currentIndexChanged.connect(lambda _i: self.win.set_language(self.cmb_lang.currentData()))
        self.cmb_theme.currentIndexChanged.connect(self._theme_changed)
        for w in (self.sp_fast, self.sp_med, self.sp_slow, self.sp_stop):
            w.valueChanged.connect(self._poll_changed)
        self.chk_reconnect.toggled.connect(self._poll_changed)
        self.chk_log.toggled.connect(self._data_changed)
        self.chk_mask.toggled.connect(self._data_changed)
        self.btn_folder.clicked.connect(self._choose_folder)
        self.btn_open.clicked.connect(lambda: os.startfile(str(self.s.documents_dir)))  # noqa: S606
        self.btn_logs.clicked.connect(lambda: os.startfile(str(log_dir())))  # noqa: S606
        self.btn_shortcut.clicked.connect(self._shortcut)
        self._apply_threshold_overrides()
        self.retranslate()

    # ------------------------------------------------------------ i18n
    def retranslate(self) -> None:
        for key, lb in self.labels.items():
            lb.setText(tr(key))
        self.c_look.set_title(tr("set.look"))
        self.cmb_theme.blockSignals(True)
        self.cmb_theme.clear()
        for t in ("dark", "light"):
            self.cmb_theme.addItem(tr(f"settings.theme.{t}"), t)
        self.cmb_theme.setCurrentIndex(0 if self.s.theme == "dark" else 1)
        self.cmb_theme.blockSignals(False)
        self.c_poll.set_title(tr("set.polling"))
        self.lbl_poll_hint.setText(tr("set.poll_hint"))
        self.chk_reconnect.setText(tr("set.reconnect_cb"))
        self.c_data.set_title(tr("set.data"))
        self.chk_log.setText(tr("set.logging_cb"))
        self.chk_mask.setText(tr("set.mask_cb"))
        self.btn_folder.setText(tr("set.choose_folder"))
        self.btn_open.setText(tr("set.open_folder"))
        self.btn_logs.setText(tr("set.open_logs"))
        self.lbl_privacy.setText(tr("set.privacy"))
        self.c_thr.set_title(tr("set.thresholds"))
        for h, k in zip(self.thr_head, ("warn_low", "crit_low", "warn_high", "crit_high")):
            h.setText(tr(f"thr.{k}"))
        self.btn_thr_reset.setText(tr("set.thr_reset"))
        self.c_about.set_title(tr("set.about"))
        self.lbl_about.setText(tr("set.about_text", version=__version__))
        self.btn_shortcut.setText(tr("set.shortcut"))

    # ------------------------------------------------------------ handlers
    def _theme_changed(self, _i: int) -> None:
        if self.cmb_theme.currentData():
            self.win.set_theme(self.cmb_theme.currentData())

    def _poll_changed(self, *_a) -> None:
        s = self.s
        s.poll_fast_s, s.poll_medium_s = self.sp_fast.value(), self.sp_med.value()
        s.poll_slow_s, s.sleep_stop_minutes = self.sp_slow.value(), self.sp_stop.value()
        s.auto_reconnect = self.chk_reconnect.isChecked()
        s.save()
        self.win.apply_runtime_settings()

    def _data_changed(self, *_a) -> None:
        self.s.extra["logging_enabled"] = self.chk_log.isChecked()
        self.s.mask_vin_in_captures = self.chk_mask.isChecked()
        self.s.save()
        self.win.apply_runtime_settings()

    def _choose_folder(self) -> None:
        path = QFileDialog.getExistingDirectory(self, tr("set.choose_folder"), str(self.s.documents_dir))
        if path:
            self.s.data_dir = path
            self.s.save()
            self.lbl_folder.setText(str(self.s.documents_dir))
            self.win.apply_runtime_settings()
            self.lbl_status.setText(tr("set.folder_changed"))

    def _thresholds_changed(self, *_a) -> None:
        over = {}
        for key, spins in self.thr_spins.items():
            over[key] = [None if sp is None else sp.value() for sp in spins]
        self.s.extra["thresholds"] = over
        self.s.save()
        self._apply_threshold_overrides()

    def _apply_threshold_overrides(self) -> None:
        for key, vals in (self.s.extra.get("thresholds") or {}).items():
            if key in THRESHOLDS and len(vals) == 4:
                THRESHOLDS[key] = tuple(vals)

    def _thresholds_reset(self) -> None:
        self.s.extra.pop("thresholds", None)
        self.s.save()
        for key, spins in self.thr_spins.items():
            THRESHOLDS[key] = DEFAULTS[key]
            for sp, val in zip(spins, DEFAULTS[key]):
                if sp is not None:
                    sp.blockSignals(True)
                    sp.setValue(val)
                    sp.blockSignals(False)

    def _shortcut(self) -> None:
        if getattr(sys, "frozen", False):
            exe = sys.executable
            target, args, icon, wd = exe, "", exe, str(Path(exe).parent)
        else:
            pyw = Path(sys.executable).with_name("pythonw.exe")
            target = str(pyw if pyw.exists() else sys.executable)
            root = Path(__file__).resolve().parents[4]
            icon_path = root / "assets" / "nirodash.ico"
            args, icon, wd = "-m nirodash", str(icon_path) if icon_path.exists() else target, str(root)
        try:
            made = create_shortcuts(target, args, icon, wd)
        except (OSError, subprocess.SubprocessError) as exc:
            made = []
            self.lbl_status.setText(f"⚠ {exc}")
        if made:
            self.lbl_status.setText(tr("set.shortcut_done", paths=" · ".join(made)))
