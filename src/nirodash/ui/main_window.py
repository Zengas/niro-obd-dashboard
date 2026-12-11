"""Main window: sidebar navigation, top status bar, page stack, safety banner."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFormLayout, QFrame, QHBoxLayout, QLabel, QListWidget, QMainWindow,
    QPushButton, QStackedWidget, QVBoxLayout, QWidget,
)

from nirodash import __version__
from nirodash.i18n import LANGUAGES, tr
from nirodash.ui.pages.battery import BatteryPage
from nirodash.ui.pages.charging import ChargingPage
from nirodash.ui.pages.climate import ClimatePage
from nirodash.ui.pages.drive import DrivePage
from nirodash.ui.pages.explorer import ExplorerPage
from nirodash.ui.pages.history import HistoryPage
from nirodash.ui.pages.settings import SettingsPage
from nirodash.ui.pages.tyres import TyresPage
from nirodash.ui.pages.connection import ConnectionPage
from nirodash.ui.pages.diagnostics import DiagnosticsPage
from nirodash.ui.pages.overview import OverviewPage
from nirodash.ui.icons import nav_icon
from nirodash.ui.thresholds import aux_status
from nirodash.ui.theme import PALETTES, stylesheet
from nirodash.ui.viz import TrendChart, set_viz_palette
from nirodash.ui.widgets import Card, pill, set_status, styled
from nirodash.worker import Backend

NAV = [
    ("connection", None), ("overview", None), ("battery", None), ("charging", None), ("drive", None),
    ("tyres", None), ("climate", None), ("diagnostics", None), ("history", None), ("explorer", None),
    ("settings", None),
]

LIVE_PAGES = ("overview", "battery", "charging", "drive", "tyres", "climate")

STATE_STATUS = {"connected": "ok", "connecting": "info", "scanning": "info", "reconnecting": "warn",
                "disconnected": ""}


class PlaceholderPage(QWidget):
    def __init__(self, milestone: str):
        super().__init__()
        self.setObjectName("page")
        self.milestone = milestone
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 24)
        self.card = Card()
        self.body = styled(QLabel(), "muted")
        self.body.setWordWrap(True)
        self.card.body.addWidget(self.body)
        lay.addWidget(self.card)
        lay.addStretch(1)
        self.retranslate()

    def retranslate(self) -> None:
        self.card.set_title(tr("placeholder.title"))
        self.body.setText(tr("placeholder.body", milestone=self.milestone))


class MainWindow(QMainWindow):
    def __init__(self, backend: Backend, settings):
        super().__init__()
        self.backend = backend
        self.settings = settings
        self.setWindowTitle(f"NiroDash {__version__}")
        self.resize(1440, 900)
        self.setMinimumSize(1100, 700)

        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)

        # Sidebar
        side = QWidget()
        side.setObjectName("sidebar")
        side.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        side.setFixedWidth(232)
        self.side = side
        self._compact = False
        sv = QVBoxLayout(side)
        sv.setContentsMargins(0, 0, 0, 0)
        sv.setSpacing(0)
        brand = QLabel("NiroDash")
        brand.setObjectName("brand")
        self.brand_sub = QLabel()
        self.brand_sub.setObjectName("brandSub")
        self.brand_sub.setWordWrap(True)
        self.nav = QListWidget()
        self.nav.setObjectName("nav")
        self.nav.setIconSize(QSize(20, 20))
        sv.addWidget(brand)
        sv.addWidget(self.brand_sub)
        sv.addWidget(self.nav, 1)
        side.setStyleSheet("")
        h.addWidget(side)

        # Main column
        col = QVBoxLayout()
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)
        top = QFrame()
        top.setObjectName("topbar")
        tl = QHBoxLayout(top)
        tl.setContentsMargins(24, 14, 24, 14)
        self.page_title = QLabel()
        self.page_title.setObjectName("pageTitle")
        self.pill_state = pill()
        self.pill_capture = pill("", "crit")
        self.pill_capture.hide()
        self.pill_volt = pill("12 V —")
        self.pill_car = pill("")
        self.pill_car.hide()
        tl.addWidget(self.page_title)
        tl.addStretch(1)
        tl.addWidget(self.pill_capture)
        tl.addWidget(self.pill_car)
        tl.addWidget(self.pill_volt)
        tl.addWidget(self.pill_state)
        col.addWidget(top)

        self.stack = QStackedWidget()
        col.addWidget(self.stack, 1)

        banner = QFrame()
        banner.setObjectName("banner")
        bl = QHBoxLayout(banner)
        bl.setContentsMargins(24, 8, 24, 8)
        self.banner_text = QLabel()
        self.banner_text.setObjectName("bannerText")
        bl.addWidget(self.banner_text, 1)
        self.btn_resume = styled(QPushButton(), "primary")
        self.btn_resume.hide()
        self.btn_resume.clicked.connect(self._resume)
        bl.addWidget(self.btn_resume)
        col.addWidget(banner)
        h.addLayout(col, 1)

        # Pages
        self.pages: dict[str, QWidget] = {}
        for key, milestone in NAV:
            if key == "connection":
                page = ConnectionPage(backend, settings)
            elif key == "overview":
                page = OverviewPage(backend)
            elif key == "battery":
                page = BatteryPage(backend)
            elif key == "diagnostics":
                page = DiagnosticsPage(backend, settings)
            elif key == "charging":
                page = ChargingPage(backend)
            elif key == "drive":
                page = DrivePage(backend)
            elif key == "tyres":
                page = TyresPage(backend)
            elif key == "climate":
                page = ClimatePage(backend)
            elif key == "history":
                page = HistoryPage(backend, settings)
            elif key == "explorer":
                page = ExplorerPage(backend)
            elif key == "settings":
                page = SettingsPage(self)
            else:
                page = PlaceholderPage(milestone or "")
            self.pages[key] = page
            self.stack.addWidget(page)
            self.nav.addItem("")
        self.nav.currentRowChanged.connect(self._nav_changed)
        self.nav.setCurrentRow(0)

        backend.state_changed.connect(self._on_state)
        backend.voltage_read.connect(self._on_voltage)
        backend.snapshot.connect(self._on_snapshot)
        backend.car_state.connect(self._on_car_state)
        backend.polling_stopped.connect(self._on_polling_stopped)
        backend.capture_changed.connect(lambda rec, _p: self.pill_capture.setVisible(rec))

        self._state = "disconnected"
        self.apply_theme()
        self.retranslate()

    # ------------------------------------------------------------ behaviour
    def _nav_changed(self, row: int) -> None:
        self.stack.setCurrentIndex(row)
        self.backend.set_tab(NAV[row][0])
        self.page_title.setText(tr(f"nav.{NAV[row][0]}"))

    def _on_state(self, state: str) -> None:
        self._state = state
        self.pill_state.setText(tr(f"state.{state}"))
        set_status(self.pill_state, STATE_STATUS.get(state, ""))

    def _on_snapshot(self, snap) -> None:
        for key in LIVE_PAGES:
            self.pages[key].update_snapshot(snap)
        av = snap.values.get("adapter_v")
        if isinstance(av, (int, float)):
            self._on_voltage(av)

    def _on_car_state(self, state: str) -> None:
        self._car_state = state
        self.pill_car.setText(tr(f"carstate.{state}"))
        set_status(self.pill_car, {"ready": "ok", "charging": "info", "off": "warn", "asleep": "warn"}.get(state, ""))
        self.pill_car.show()
        if state in ("ready", "charging"):
            self.btn_resume.hide()
            self.banner_text.setText("⚠  " + tr("banner.safety"))

    def _on_polling_stopped(self, _reason: str) -> None:
        self.banner_text.setText("🔋  " + tr("polling.stopped_sleep"))
        self.btn_resume.show()

    def _resume(self) -> None:
        self.btn_resume.hide()
        self.banner_text.setText("⚠  " + tr("banner.safety"))
        self.backend.restart_polling()

    def _on_voltage(self, v: float) -> None:
        self.pill_volt.setText(f"12 V  {v:.1f} V")
        set_status(self.pill_volt, aux_status(v, getattr(self, "_car_state", None)) or "ok")

    def apply_runtime_settings(self) -> None:
        """Push Settings into the backend (polling rates, logging, paths) and restart polling if connected."""
        from nirodash.poller import PollConfig

        s, b = self.settings, self.backend
        b.poll_config = PollConfig(fast_s=s.poll_fast_s, medium_s=s.poll_medium_s, slow_s=s.poll_slow_s,
                                   sleep_stop_s=s.sleep_stop_minutes * 60)
        b.auto_reconnect = s.auto_reconnect
        b.logging_enabled = s.extra.get("logging_enabled", True)
        b.mask_vin = s.mask_vin_in_captures
        b.captures_dir = s.captures_dir
        new_db = s.documents_dir / "nirodash.db"
        if b.db_path != new_db:
            b.db_path = new_db
            hist = self.pages.get("history")
            if hist is not None and hist.store is not None:
                hist.store.close()
                hist.store = None
        if b.connected:
            b.restart_polling()

    def set_language(self, lang: str) -> None:
        tr.set_language(lang)
        self.settings.language = tr.lang
        self.settings.save()
        self.retranslate()

    def set_theme(self, theme: str) -> None:
        self.settings.theme = theme
        self.settings.save()
        self.apply_theme()

    def apply_theme(self) -> None:
        pal = PALETTES.get(self.settings.theme, PALETTES["dark"])
        set_viz_palette(pal)
        QApplication.instance().setStyleSheet(stylesheet(pal, self._compact))
        for i, (key, _m) in enumerate(NAV):
            if self.nav.item(i) is not None:
                self.nav.item(i).setIcon(nav_icon(key, pal.muted, pal.accent))
        for chart in self.findChildren(TrendChart):
            chart.apply_palette()
        for page in getattr(self, "pages", {}).values():
            if hasattr(page, "apply_palette"):
                page.apply_palette()
        self.update()

    def retranslate(self) -> None:
        self.brand_sub.setText(tr("app.subtitle"))
        for i, (key, _m) in enumerate(NAV):
            self.nav.item(i).setText(tr(f"nav.{key}"))
        self.page_title.setText(tr(f"nav.{NAV[max(0, self.nav.currentRow())][0]}"))
        self.banner_text.setText("⚠  " + tr("banner.safety"))
        self.pill_capture.setText(tr("state.capture"))
        self.btn_resume.setText(tr("polling.restart"))
        if getattr(self, "_car_state", None):
            self.pill_car.setText(tr(f"carstate.{self._car_state}"))
        self._on_state(self._state)
        for page in self.pages.values():
            if hasattr(page, "retranslate"):
                page.retranslate()

    COMPACT_BELOW = 1400      # logical px; 1920x1080 at 150 % gives ~1280; 2880 px at 200 % gives 1440 (normal)

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt API
        super().resizeEvent(event)
        compact = self.width() < self.COMPACT_BELOW
        if compact != self._compact:
            self._compact = compact
            self.side.setFixedWidth(190 if compact else 232)
            self.apply_theme()

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt API
        self.backend.shutdown()
        super().closeEvent(event)
