import json
import os
import threading
import sys
import tempfile
import subprocess
from pathlib import Path

from PySide6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QListWidget, QListWidgetItem,
    QLabel, QInputDialog, QMessageBox, QCheckBox, QLineEdit,
    QDialog, QComboBox, QDoubleSpinBox, QFrame, QProgressDialog
)
from PySide6.QtCore import QObject, Signal, Qt, QSize, QTimer
from PySide6.QtGui import QIcon

from pynput import keyboard
from pynput.keyboard import GlobalHotKeys

from macro_runner import MacroRunner
from settings_dialog import SettingsDialog
from update_service import InstallerDownloadWorker, UpdateCheckWorker, version_key
from version_dialog import VersionManagerDialog
from version_info import VERSION


# ---------- Application paths ----------
APP_ID = "BDP_BSS_Macro"
BASE_DIR = Path(__file__).resolve().parent


def resource_path(relative_path):
    """Resolve bundled resources in development and PyInstaller builds."""
    bundle_dir = getattr(sys, "_MEIPASS", str(BASE_DIR))
    return str(Path(bundle_dir) / relative_path)


def get_config_file():
    """Use a per-user writable directory instead of the current working folder."""
    root = (
        os.environ.get("APPDATA")
        or os.environ.get("XDG_CONFIG_HOME")
        or str(Path.home() / ".config")
    )
    return Path(root) / "BDP_BSS_Macro" / "config.json"


CONFIG_FILE = get_config_file()


def normalize_key_name(key):
    value = str(key).strip().lower()
    if value.startswith("key."):
        value = value[4:]
    aliases = {"return": "enter", "escape": "esc", "spacebar": "space"}
    return aliases.get(value, value)


def normalize_macro_key(key):
    value = str(key).strip()
    if len(value) == 1:
        return value
    return normalize_key_name(value)


def hotkey_token(key):
    value = normalize_key_name(key)
    special = {
        "alt", "alt_l", "alt_r", "backspace", "caps_lock", "ctrl",
        "ctrl_l", "ctrl_r", "delete", "down", "end", "enter", "esc",
        "home", "insert", "left", "menu", "page_down", "page_up", "right",
        "shift", "shift_l", "shift_r", "space", "tab", "up"
    }
    if value in special or (value.startswith("f") and value[1:].isdigit()):
        return f"<{value}>"
    return value


# ---------- Thread-safe key capture ----------
class KeySignal(QObject):
    captured = Signal(object)


class ActionSignal(QObject):
    start = Signal()
    pause = Signal()
    stop = Signal()


# ---------- Center Alignment Edit Dialog ----------
class CenterAlignmentDialog(QDialog):
    def __init__(self, center_config, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Edit Center Alignment")
        self.setMinimumSize(400, 350)
        
        self.setStyleSheet("""
            QDialog { background: #10151f; color: #e8edf7; }
            QLabel { color: #dce5f3; padding: 2px; background: transparent; }
            QComboBox, QDoubleSpinBox {
                background: #111927; color: #edf2fc; padding: 8px;
                border-radius: 8px; border: 1px solid #30415b;
            }
            QPushButton {
                background: #243148; color: #e7eefb; border: 1px solid #30415b;
                border-radius: 8px; padding: 10px 18px;
            }
            QPushButton:hover { background: #30415d; }
        """)
        
        layout = QVBoxLayout(self)
        layout.setSpacing(16)
        layout.setContentsMargins(20, 20, 20, 20)
        
        # Title
        title = QLabel("Center Alignment Macro")
        title.setStyleSheet("font-size: 16px; font-weight: bold; color: white;")
        layout.addWidget(title)
        
        desc = QLabel("Presses: Left (,) → 1ms → Right (.) or Right (.) → 1ms → Left (,)")
        desc.setStyleSheet("font-size: 12px; color: #888;")
        layout.addWidget(desc)
        
        # Mode selection
        mode_label = QLabel("Mode:")
        mode_label.setStyleSheet("font-weight: bold;")
        layout.addWidget(mode_label)
        
        self.mode_combo = QComboBox()
        self.mode_combo.addItems(["Auto", "Manual"])
        self.mode_combo.setCurrentText(center_config.get("mode", "Auto"))
        self.mode_combo.currentTextChanged.connect(self.on_mode_changed)
        layout.addWidget(self.mode_combo)
        
        # Manual keybinds
        self.manual_label = QLabel("Trigger Keys:")
        self.manual_label.setStyleSheet("font-weight: bold;")
        layout.addWidget(self.manual_label)
        
        manual_layout = QHBoxLayout()
        
        left_layout = QVBoxLayout()
        left_layout.addWidget(QLabel("Left Right"))
        self.key1_btn = QPushButton(center_config.get("trigger_key1", "f").upper())
        self.key1_btn.clicked.connect(lambda: self.capture_key(1))
        left_layout.addWidget(self.key1_btn)
        
        right_layout = QVBoxLayout()
        right_layout.addWidget(QLabel("Right Left"))
        self.key2_btn = QPushButton(center_config.get("trigger_key2", "g").upper())
        self.key2_btn.clicked.connect(lambda: self.capture_key(2))
        right_layout.addWidget(self.key2_btn)
        
        manual_layout.addLayout(left_layout)
        manual_layout.addLayout(right_layout)
        
        self.manual_widget = QWidget()
        self.manual_widget.setLayout(manual_layout)
        layout.addWidget(self.manual_widget)
        
        # Auto settings
        self.auto_label = QLabel("Auto Settings:")
        self.auto_label.setStyleSheet("font-weight: bold;")
        layout.addWidget(self.auto_label)
        
        auto_layout = QVBoxLayout()
        
        pattern_label = QLabel("Pattern:")
        auto_layout.addWidget(pattern_label)
        
        self.pattern_combo = QComboBox()
        self.pattern_combo.addItems(["Alternate Both", "Only Left Right", "Only Right Left"])
        self.pattern_combo.setCurrentText(center_config.get("pattern", "Alternate Both"))
        auto_layout.addWidget(self.pattern_combo)
        
        interval_label = QLabel("Interval (seconds):")
        auto_layout.addWidget(interval_label)
        
        self.interval_spin = QDoubleSpinBox()
        self.interval_spin.setRange(0.1, 1800)
        self.interval_spin.setDecimals(2)
        self.interval_spin.setValue(center_config.get("interval", 1.0))
        auto_layout.addWidget(self.interval_spin)
        
        self.auto_widget = QWidget()
        self.auto_widget.setLayout(auto_layout)
        layout.addWidget(self.auto_widget)
        
        layout.addStretch()
        
        # Buttons
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        
        save_btn = QPushButton("Save")
        save_btn.clicked.connect(self.accept)
        btn_layout.addWidget(save_btn)
        
        layout.addLayout(btn_layout)
        
        self.on_mode_changed(self.mode_combo.currentText())
        
        self.key_signal = KeySignal()
        self.key_signal.captured.connect(self.on_key_captured)
        self.action_signal = ActionSignal()
        self.action_signal.start.connect(self.start_macro)
        self.action_signal.pause.connect(self.pause_macro)
        self.action_signal.stop.connect(self.stop_macro)
        self.capturing_key = None
    
    def on_mode_changed(self, mode):
        is_manual = mode == "Manual"
        self.manual_label.setVisible(is_manual)
        self.manual_widget.setVisible(is_manual)
        self.auto_label.setVisible(not is_manual)
        self.auto_widget.setVisible(not is_manual)
    
    def capture_key(self, key_num):
        self.capturing_key = key_num
        QMessageBox.information(self, "Capture Key", "Press a key")
        
        def listen():
            def on_press(k):
                try:
                    key = k.char
                except AttributeError:
                    key = str(k).replace("Key.", "")
                self.key_signal.captured.emit(key)
                return False
            
            with keyboard.Listener(on_press=on_press) as l:
                l.join()
        
        threading.Thread(target=listen, daemon=True).start()
    
    def on_key_captured(self, key):
        if self.capturing_key == 1:
            self.key1_btn.setText(key.upper())
        elif self.capturing_key == 2:
            self.key2_btn.setText(key.upper())
        self.capturing_key = None
    
    def get_config(self):
        return {
            "mode": self.mode_combo.currentText(),
            "trigger_key1": self.key1_btn.text().lower(),
            "trigger_key2": self.key2_btn.text().lower(),
            "pattern": self.pattern_combo.currentText(),
            "interval": self.interval_spin.value()
        }


# ---------- Row Widget ----------
class MacroRow(QWidget):
    def __init__(
        self, entry, edit_callback, is_center=False,
        on_change=None, select_callback=None
    ):
        super().__init__()
        self.entry = entry
        self.is_center = is_center
        self.on_change = on_change
        self.select_callback = select_callback
        
        # Rounded background styling
        bg_color = "#1d302d" if is_center else "#1a2637"
        hover_color = "#244038" if is_center else "#22334a"
        self.setMinimumHeight(68)
        self.setStyleSheet(f"""
            MacroRow {{
                background-color: {bg_color};
                border: 1px solid {"#31564d" if is_center else "#2a3b54"};
                border-radius: 11px;
                margin: 2px;
            }}
            MacroRow:hover {{
                background-color: {hover_color};
            }}
        """)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(12)

        self.enabled = QCheckBox()
        self.enabled.setChecked(entry.get("enabled", True))
        self.enabled.stateChanged.connect(self.toggle)
        self.enabled.setStyleSheet("""
            QCheckBox::indicator {
                width: 20px;
                height: 20px;
                border-radius: 4px;
                border: 2px solid #555;
                background-color: #2a2a2a;
            }
            QCheckBox::indicator:checked {
                background-color: #4a9eff;
                border-color: #4a9eff;
            }
            QCheckBox::indicator:hover {
                border-color: #4a9eff;
            }
        """)

        if is_center:
            self.key_lbl = QLabel("⚙️")
            self.key_lbl.setMinimumWidth(45)
            self.key_lbl.setAlignment(Qt.AlignCenter)
            self.key_lbl.setStyleSheet("""
                background-color: #236b57;
                color: #eafff6;
                font-weight: bold;
                border-radius: 7px;
                padding: 6px 10px;
                font-size: 16px;
            """)
        else:
            self.key_lbl = QLabel(entry["key"].upper())
            self.key_lbl.setMinimumWidth(45)
            self.key_lbl.setAlignment(Qt.AlignCenter)
            self.key_lbl.setStyleSheet("""
                background-color: #2857a6;
                color: #f5f8ff;
                font-weight: bold;
                border-radius: 7px;
                padding: 6px 10px;
                font-size: 13px;
            """)
        
        self.name_lbl = QLabel(entry["name"])
        self.name_lbl.setStyleSheet("color: #f0f4fc; font-size: 14px; font-weight: 600;")

        # Info label
        if is_center:
            mode = entry.get("center_config", {}).get("mode", "Auto")
            if mode == "Auto":
                pattern = entry.get("center_config", {}).get("pattern", "Alternate Both")
                interval = entry.get("center_config", {}).get("interval", 1.0)
                if pattern == "Alternate Both":
                    info_text = f"Auto | Alt | {interval:.2f}s"
                elif pattern == "Only Left Right":
                    info_text = f"Auto | L-R | {interval:.2f}s"
                else:
                    info_text = f"Auto | R-L | {interval:.2f}s"
            else:
                key1 = entry.get("center_config", {}).get("trigger_key1", "f")
                key2 = entry.get("center_config", {}).get("trigger_key2", "g")
                info_text = f"Manual | {key1.upper()}/{key2.upper()}"
            self.info_lbl = QLabel(info_text)
        else:
            repeat = entry.get("repeat", -1)
            rep = "Loop" if repeat < 0 else f"x{repeat}"
            self.info_lbl = QLabel(f'{entry["delay"]:.2f}s | {rep}')
        
        self.info_lbl.setStyleSheet("""
            color: #aebbd0;
            background-color: #111927;
            border-radius: 7px;
            padding: 5px 10px;
            font-size: 11px;
        """)
        self.info_lbl.setMinimumWidth(120)

        self.timer_lbl = QLabel("Ready")
        self.timer_lbl.setStyleSheet("""
            color: #a8ddff;
            background-color: #172e43;
            border-radius: 7px;
            padding: 5px 10px;
            font-weight: bold;
            min-width: 70px;
            font-size: 12px;
        """)
        self.timer_lbl.setAlignment(Qt.AlignCenter)

        self.edit_btn = QPushButton("Edit")
        self.edit_btn.setFixedSize(64, 36)
        self.edit_btn.setStyleSheet("""
            QPushButton {
                background-color: #273851;
                color: #e3edff;
                border-radius: 8px;
                border: 1px solid #3a4f6d;
                font-size: 12px;
                font-weight: 600;
                padding: 2px;
            }
            QPushButton:hover { background-color: #35527a; }
            QPushButton:pressed { background-color: #22344e; }
        """)
        self.edit_btn.clicked.connect(lambda: edit_callback(entry))

        layout.addWidget(self.enabled)
        layout.addWidget(self.key_lbl)
        layout.addWidget(self.name_lbl, 1)
        layout.addWidget(self.info_lbl)
        layout.addWidget(self.timer_lbl)
        layout.addWidget(self.edit_btn)

    def mousePressEvent(self, event):
        if self.select_callback:
            self.select_callback()
        super().mousePressEvent(event)

    def toggle(self, state):
        self.entry["enabled"] = bool(state)
        if self.on_change:
            self.on_change()

    def update_timer(self, seconds):
        self.timer_lbl.setText(f"{seconds:0.1f}s")
        self.timer_lbl.setStyleSheet("""
            color: #ffdb9b;
            background-color: #49391d;
            border-radius: 6px;
            padding: 4px 10px;
            font-weight: bold;
            min-width: 70px;
            font-size: 12px;
        """)

    def reset_timer(self):
        self.timer_lbl.setText("Ready")
        self.timer_lbl.setStyleSheet("""
            color: #a8ddff;
            background-color: #172e43;
            border-radius: 7px;
            padding: 5px 10px;
            font-weight: bold;
            min-width: 70px;
            font-size: 12px;
        """)
    
    def refresh_info(self):
        if self.is_center:
            mode = self.entry.get("center_config", {}).get("mode", "Auto")
            if mode == "Auto":
                pattern = self.entry.get("center_config", {}).get("pattern", "Alternate Both")
                interval = self.entry.get("center_config", {}).get("interval", 1.0)
                if pattern == "Alternate Both":
                    info_text = f"Auto | Alt | {interval:.2f}s"
                elif pattern == "Only Left Right":
                    info_text = f"Auto | L-R | {interval:.2f}s"
                else:
                    info_text = f"Auto | R-L | {interval:.2f}s"
            else:
                key1 = self.entry.get("center_config", {}).get("trigger_key1", "f")
                key2 = self.entry.get("center_config", {}).get("trigger_key2", "g")
                info_text = f"Manual | {key1.upper()}/{key2.upper()}"
            self.info_lbl.setText(info_text)


# ---------- Main App ----------
class MacroApp(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"BDP BSS Macro · v{VERSION}")
        self.setWindowIcon(QIcon(resource_path("icon.ico")))
        self.setMinimumSize(900, 610)
        self.resize(1080, 720)

        self.setStyleSheet("""
            QWidget {
                background: #10151f;
                color: #e8edf7;
                font-family: "Segoe UI", "Arial";
                font-size: 13px;
            }
            QLabel { background: transparent; }
            QFrame#statusCard, QFrame#headerCard {
                background: #171f2d;
                border: 1px solid #263247;
                border-radius: 15px;
            }
            QLabel#appTitle { color: #f4f7ff; font-size: 25px; font-weight: 700; }
            QLabel#subtitle { color: #94a3b8; font-size: 12px; }
            QLabel#sectionTitle { color: #eaf0fb; font-size: 15px; font-weight: 700; }
            QLabel#muted { color: #8b9ab1; font-size: 12px; }
            QLabel#statusText { color: #f4f7ff; font-size: 14px; font-weight: 700; }
            QLabel#shortcutHint {
                color: #9fb0c8; background: #111927; border: 1px solid #29384f;
                border-radius: 9px; padding: 8px 12px; font-size: 11px;
            }
            QPushButton {
                background: #243148; color: #e7eefb; border: 1px solid #30415b;
                border-radius: 9px; padding: 10px 16px; font-weight: 600;
            }
            QPushButton:hover { background: #30415d; border-color: #48658d; }
            QPushButton:pressed { background: #1c293d; }
            QPushButton:disabled { color: #65738a; background: #1a2230; border-color: #263247; }
            QPushButton#primaryButton {
                background: #3478f6; color: white; border: 1px solid #3478f6;
                min-width: 95px;
            }
            QPushButton#primaryButton:hover { background: #4b8aff; }
            QPushButton#dangerButton {
                background: #38222b; border: 1px solid #59313e; color: #ffb5c2;
            }
            QPushButton#dangerButton:hover { background: #4b2935; }
            QPushButton#pauseButton { background: #49391d; border-color: #6e5427; color: #ffdb9b; }
            QListWidget {
                background: #121a27; border: 1px solid #263247; border-radius: 14px;
                padding: 10px; outline: 0;
            }
            QListWidget::item { background: transparent; border: none; padding: 3px; }
            QListWidget::item:selected { background: transparent; }
            QCheckBox { spacing: 8px; }
            QCheckBox::indicator {
                width: 18px; height: 18px; border-radius: 5px;
                border: 1px solid #52627a; background: #111927;
            }
            QCheckBox::indicator:checked { background: #3478f6; border-color: #3478f6; }
            QLineEdit, QComboBox, QDoubleSpinBox, QSpinBox {
                background: #111927; color: #edf2fc; border: 1px solid #30415b;
                border-radius: 8px; padding: 8px 10px; selection-background-color: #3478f6;
            }
            QComboBox QAbstractItemView {
                background: #172131; color: #edf2fc; selection-background-color: #3478f6;
            }
            QToolTip { color: #f4f7ff; background: #202c3e; border: 1px solid #40516b; }
        """)

        self.macros = []
        self.center_alignment = {
            "name": "Center Alignment",
            "enabled": True,
            "is_center": True,
            "center_config": {
                "mode": "Auto",
                "trigger_key1": "f",
                "trigger_key2": "g",
                "pattern": "Alternate Both",
                "interval": 1.0
            }
        }
        self.rows = {}
        self.start_key = "f5"
        self.stop_key = "f6"
        self.pause_key = "f7"
        self.update_channel = "stable"
        self.available_releases = None
        self.last_update_error = None
        self.update_check_show_errors = False
        self.update_worker = None
        self.download_worker = None
        self.download_dialog = None

        self.runner = MacroRunner()
        self.runner.tick.connect(self.on_tick)
        self.runner.fired.connect(self.on_fired)
        self.runner.stopped.connect(self.on_stopped)

        self.key_signal = KeySignal()
        self.key_signal.captured.connect(self.on_key_captured)
        self.action_signal = ActionSignal()
        self.action_signal.start.connect(self.start_macro)
        self.action_signal.pause.connect(self.pause_macro)
        self.action_signal.stop.connect(self.stop_macro)
        self.manual_trigger_listener = None
        self.hotkeys = None

        root = QVBoxLayout(self)
        root.setContentsMargins(26, 24, 26, 22)
        root.setSpacing(16)

        # Header / brand
        header_card = QFrame()
        header_card.setObjectName("headerCard")
        header_layout = QHBoxLayout(header_card)
        header_layout.setContentsMargins(20, 16, 20, 16)
        header_layout.setSpacing(14)

        icon_label = QLabel()
        icon_pixmap = QIcon(resource_path("icon.ico")).pixmap(54, 54)
        if not icon_pixmap.isNull():
            icon_label.setPixmap(icon_pixmap)
        icon_label.setFixedSize(54, 54)

        brand_text = QVBoxLayout()
        brand_text.setSpacing(3)
        title = QLabel("BDP BSS Macro")
        title.setObjectName("appTitle")
        subtitle = QLabel("A clean, reliable workspace for your key macros")
        subtitle.setObjectName("subtitle")
        brand_text.addWidget(title)
        brand_text.addWidget(subtitle)

        brand_wrap = QHBoxLayout()
        brand_wrap.setSpacing(14)
        brand_wrap.addWidget(icon_label)
        brand_wrap.addLayout(brand_text)
        brand_wrap.addStretch()

        self.version_label = QLabel(f"v{VERSION}")
        self.version_label.setStyleSheet("color: #9fb0c8; background: #111927; border: 1px solid #29384f; border-radius: 8px; padding: 8px 10px; font-weight: 600;")
        self.versions_btn = QPushButton("Versions")
        self.versions_btn.setMinimumHeight(42)
        self.versions_btn.clicked.connect(self.open_version_manager)
        self.settings_btn = QPushButton("Settings")
        self.settings_btn.setMinimumHeight(42)
        self.settings_btn.clicked.connect(self.open_settings)

        header_layout.addLayout(brand_wrap, 1)
        header_layout.addWidget(self.version_label)
        header_layout.addWidget(self.versions_btn)
        header_layout.addWidget(self.settings_btn)
        root.addWidget(header_card)

        # Status and shortcut overview
        status_card = QFrame()
        status_card.setObjectName("statusCard")
        status_layout = QHBoxLayout(status_card)
        status_layout.setContentsMargins(18, 12, 18, 12)
        status_layout.setSpacing(10)

        self.status_dot = QLabel("●")
        self.status_dot.setStyleSheet("color: #7b8799; font-size: 15px;")
        self.status = QLabel("Stopped")
        self.status.setObjectName("statusText")
        self.status_hint = QLabel("Ready when you are.")
        self.status_hint.setObjectName("muted")

        status_text_layout = QVBoxLayout()
        status_text_layout.setSpacing(2)
        status_text_layout.addWidget(self.status)
        status_text_layout.addWidget(self.status_hint)

        self.shortcut_hint = QLabel()
        self.shortcut_hint.setObjectName("shortcutHint")
        self.shortcut_hint.setAlignment(Qt.AlignCenter)

        status_layout.addWidget(self.status_dot)
        status_layout.addLayout(status_text_layout, 1)
        status_layout.addWidget(self.shortcut_hint)
        root.addWidget(status_card)

        # Macro list heading
        list_heading = QHBoxLayout()
        list_title = QLabel("Your macros")
        list_title.setObjectName("sectionTitle")
        self.macro_count = QLabel("0 items")
        self.macro_count.setObjectName("muted")
        list_heading.addWidget(list_title)
        list_heading.addStretch()
        list_heading.addWidget(self.macro_count)
        root.addLayout(list_heading)

        self.list_widget = QListWidget()
        self.list_widget.setSpacing(2)
        self.list_widget.setSelectionMode(QListWidget.SingleSelection)
        root.addWidget(self.list_widget, 1)

        # Footer actions
        footer = QHBoxLayout()
        footer.setSpacing(8)
        self.add_btn = QPushButton("+  Add macro")
        self.remove_btn = QPushButton("Remove selected")
        self.remove_btn.setObjectName("dangerButton")
        footer.addWidget(self.add_btn)
        footer.addWidget(self.remove_btn)
        footer.addStretch()
        self.credits = QLabel("Created by Big_eyes101")
        self.credits.setObjectName("muted")
        footer.addWidget(self.credits)
        footer.addSpacing(10)

        self.start_btn = QPushButton("Start")
        self.start_btn.setObjectName("primaryButton")
        self.pause_btn = QPushButton("Pause")
        self.pause_btn.setObjectName("pauseButton")
        self.stop_btn = QPushButton("Stop")
        self.stop_btn.setObjectName("dangerButton")
        for button in (self.start_btn, self.pause_btn, self.stop_btn):
            button.setMinimumHeight(42)
        footer.addWidget(self.start_btn)
        footer.addWidget(self.pause_btn)
        footer.addWidget(self.stop_btn)
        root.addLayout(footer)

        self.add_btn.clicked.connect(self.add_key)
        self.remove_btn.clicked.connect(self.remove_selected)
        self.start_btn.clicked.connect(self.start_macro)
        self.pause_btn.clicked.connect(self.pause_macro)
        self.stop_btn.clicked.connect(self.stop_macro)

        self.load_config()
        self.update_buttons()
        self.setup_hotkeys()
        # Check after the window has appeared; network activity runs off the UI thread.
        QTimer.singleShot(1800, self.check_for_updates)

    # ---------- TIMER SIGNALS ----------
    def on_tick(self, key, seconds):
        for row in self.rows.get(key, []):
            row.update_timer(seconds)

    def on_fired(self, key):
        for row in self.rows.get(key, []):
            row.reset_timer()

    def on_stopped(self):
        for row_group in self.rows.values():
            for row in row_group:
                row.reset_timer()
        self.status.setText("Stopped")
        self.status_hint.setText("Ready when you are.")
        self.status_dot.setStyleSheet("color: #7b8799; font-size: 15px;")
        self.pause_btn.setText(f"Pause ({self.pause_key.upper()})")
        self.stop_manual_trigger()

    # ---------- LIST ----------
    def refresh_list(self):
        self.list_widget.clear()
        self.rows.clear()

        item = QListWidgetItem()
        center_row = MacroRow(
            self.center_alignment, self.edit_center_alignment,
            is_center=True, on_change=self.on_row_changed,
            select_callback=lambda current=item: self.list_widget.setCurrentItem(current)
        )
        self.rows["_center_"] = [center_row]
        item.setSizeHint(center_row.sizeHint() + QSize(0, 10))
        self.list_widget.addItem(item)
        self.list_widget.setItemWidget(item, center_row)

        for macro in self.macros:
            item = QListWidgetItem()
            row = MacroRow(
                macro, self.edit_entry, on_change=self.on_row_changed,
                select_callback=lambda current=item: self.list_widget.setCurrentItem(current)
            )
            key = normalize_macro_key(macro.get("key", "?"))
            self.rows.setdefault(key, []).append(row)
            item.setSizeHint(row.sizeHint() + QSize(0, 10))
            self.list_widget.addItem(item)
            self.list_widget.setItemWidget(item, row)

        enabled_count = sum(bool(m.get("enabled", True)) for m in self.macros)
        self.macro_count.setText(
            f"{len(self.macros) + 1} items  ·  {enabled_count + int(self.center_alignment.get('enabled', True))} enabled"
        )

    def on_row_changed(self):
        self.save_config()
        enabled_count = sum(bool(m.get("enabled", True)) for m in self.macros)
        enabled_count += int(self.center_alignment.get("enabled", True))
        self.macro_count.setText(
            f"{len(self.macros) + 1} items  ·  {enabled_count} enabled"
        )

    # ---------- CONTROLS ----------
    def set_status(self, text, hint, color):
        self.status.setText(text)
        self.status_hint.setText(hint)
        self.status_dot.setStyleSheet(f"color: {color}; font-size: 15px;")

    def start_macro(self):
        regular_macros = [m for m in self.macros if m.get("enabled", True)]
        center_enabled = self.center_alignment.get("enabled", True)

        if not regular_macros and not center_enabled:
            QMessageBox.information(
                self, "Nothing enabled",
                "Enable at least one macro before starting."
            )
            return

        if center_enabled:
            center_config = self.center_alignment.get("center_config", {})
            if center_config.get("mode", "Auto") == "Auto":
                self.runner.start_with_center(regular_macros, self.center_alignment)
            else:
                self.runner.start(regular_macros)
                self.setup_manual_trigger()
        else:
            self.runner.start(regular_macros)

        self.set_status("Running", "Macros are active. Use your stop hotkey to finish.", "#42d392")
        self.pause_btn.setText(f"Pause ({self.pause_key.upper()})")

    def pause_macro(self):
        if not self.runner.running:
            return
        if self.runner.paused:
            self.runner.resume()
            self.set_status("Running", "Macros have resumed.", "#42d392")
            self.pause_btn.setText(f"Pause ({self.pause_key.upper()})")
        else:
            self.runner.pause()
            self.set_status("Paused", "Timers are paused until you resume.", "#f0b64d")
            self.pause_btn.setText(f"Resume ({self.pause_key.upper()})")

    def stop_macro(self):
        self.runner.stop()
        self.stop_manual_trigger()
        self.set_status("Stopped", "Ready when you are.", "#7b8799")

    def setup_manual_trigger(self):
        config = self.center_alignment.get("center_config", {})
        trigger_key1 = normalize_key_name(config.get("trigger_key1", "f"))
        trigger_key2 = normalize_key_name(config.get("trigger_key2", "g"))

        if trigger_key1 == trigger_key2:
            QMessageBox.warning(
                self, "Duplicate trigger keys",
                "Choose two different keys for the manual center-alignment triggers."
            )
            return

        def on_trigger1():
            if self.runner.running and not self.runner.paused:
                self.runner.fire_center_alignment(1)

        def on_trigger2():
            if self.runner.running and not self.runner.paused:
                self.runner.fire_center_alignment(2)

        self.stop_manual_trigger()
        try:
            self.manual_trigger_listener = GlobalHotKeys({
                hotkey_token(trigger_key1): on_trigger1,
                hotkey_token(trigger_key2): on_trigger2
            })
            self.manual_trigger_listener.start()
        except Exception as exc:
            self.manual_trigger_listener = None
            QMessageBox.warning(
                self, "Could not register trigger keys",
                f"The manual trigger keys could not be registered.\n\n{exc}"
            )

    def stop_manual_trigger(self):
        listener = self.manual_trigger_listener
        self.manual_trigger_listener = None
        if listener:
            try:
                listener.stop()
            except Exception:
                pass

    # ---------- ADD ----------
    def add_key(self):
        name, ok = QInputDialog.getText(self, "Add macro", "Macro name:")
        if not ok or not name.strip():
            return

        QMessageBox.information(
            self, "Capture a key",
            "Press the key you want this macro to send.\n\n"
            "Examples: A, Space, Enter or F8."
        )

        def listen():
            def on_press(key):
                try:
                    captured = key.char
                except AttributeError:
                    captured = str(key).replace("Key.", "")
                self.key_signal.captured.emit((name.strip(), normalize_macro_key(captured)))
                return False

            try:
                with keyboard.Listener(on_press=on_press) as listener:
                    listener.join()
            except Exception as exc:
                print(f"Key capture failed: {exc}")

        threading.Thread(target=listen, daemon=True).start()

    def on_key_captured(self, data):
        name, key = data

        delay, ok = QInputDialog.getDouble(
            self, "Macro timing", "Delay between presses (seconds):",
            0.5, 0.01, 1800, 2
        )
        if not ok:
            return

        repeat, ok = QInputDialog.getInt(
            self, "Macro repetitions",
            "Repeat count (-1 means loop until stopped):",
            -1, -1, 9999
        )
        if not ok:
            return

        self.macros.append({
            "name": name,
            "key": normalize_macro_key(key),
            "delay": delay,
            "repeat": repeat,
            "enabled": True
        })
        self.refresh_list()
        self.save_config()

    # ---------- EDIT ----------
    def edit_entry(self, entry):
        name, ok = QInputDialog.getText(
            self, "Edit macro", "Macro name:",
            QLineEdit.Normal, entry.get("name", "")
        )
        if not ok or not name.strip():
            return

        delay, ok = QInputDialog.getDouble(
            self, "Edit timing", "Delay between presses (seconds):",
            float(entry.get("delay", 0.5)), 0.01, 1800, 2
        )
        if not ok:
            return

        repeat, ok = QInputDialog.getInt(
            self, "Edit repetitions",
            "Repeat count (-1 means loop until stopped):",
            int(entry.get("repeat", -1)), -1, 9999
        )
        if not ok:
            return

        entry["name"] = name.strip()
        entry["delay"] = delay
        entry["repeat"] = repeat
        self.refresh_list()
        self.save_config()

    def edit_center_alignment(self, entry):
        dlg = CenterAlignmentDialog(
            self.center_alignment.get("center_config", {}), self
        )
        if dlg.exec():
            self.center_alignment["center_config"] = dlg.get_config()
            self.refresh_list()
            self.save_config()

    # ---------- REMOVE ----------
    def remove_selected(self):
        row = self.list_widget.currentRow()
        if row <= 0:
            QMessageBox.information(
                self, "Select a macro",
                "Select a regular macro row to remove. Center Alignment is built in."
            )
            return

        macro_index = row - 1
        if 0 <= macro_index < len(self.macros):
            self.macros.pop(macro_index)
            self.refresh_list()
            self.save_config()

    # ---------- SETTINGS ----------
    def open_settings(self):
        dlg = SettingsDialog(
            self.start_key, self.stop_key, self.pause_key, self
        )
        if dlg.exec():
            new_start, new_stop, new_pause = dlg.get_keys()
            if len({new_start, new_stop, new_pause}) != 3:
                QMessageBox.warning(
                    self, "Hotkeys must be unique",
                    "Start, pause and stop must each use a different key."
                )
                return
            self.start_key = normalize_key_name(new_start)
            self.stop_key = normalize_key_name(new_stop)
            self.pause_key = normalize_key_name(new_pause)
            self.update_buttons()
            self.setup_hotkeys()
            self.save_config()

    def update_buttons(self):
        self.start_btn.setText(f"Start ({self.start_key.upper()})")
        self.pause_btn.setText(f"Pause ({self.pause_key.upper()})")
        self.stop_btn.setText(f"Stop ({self.stop_key.upper()})")
        self.shortcut_hint.setText(
            f"START  {self.start_key.upper()}     "
            f"PAUSE  {self.pause_key.upper()}     "
            f"STOP  {self.stop_key.upper()}"
        )

    def setup_hotkeys(self):
        if self.hotkeys:
            try:
                self.hotkeys.stop()
            except Exception:
                pass
            self.hotkeys = None

        if len({self.start_key, self.pause_key, self.stop_key}) != 3:
            return

        try:
            self.hotkeys = GlobalHotKeys({
                hotkey_token(self.start_key): self.action_signal.start.emit,
                hotkey_token(self.pause_key): self.action_signal.pause.emit,
                hotkey_token(self.stop_key): self.action_signal.stop.emit
            })
            self.hotkeys.start()
        except Exception as exc:
            self.hotkeys = None
            QMessageBox.warning(
                self, "Hotkeys unavailable",
                f"Global hotkeys could not be registered. You can still use the on-screen buttons.\n\n{exc}"
            )

    # ---------- VERSIONS / UPDATES ----------
    def check_for_updates(self, show_errors=False):
        if self.update_worker and self.update_worker.isRunning():
            self.update_check_show_errors = self.update_check_show_errors or show_errors
            return
        worker = UpdateCheckWorker()
        self.update_worker = worker
        self.update_check_show_errors = show_errors
        worker.completed.connect(self.on_updates_loaded)
        worker.failed.connect(self.on_update_check_failed)
        worker.finished.connect(self.clear_update_worker)
        worker.start()

    def clear_update_worker(self):
        if self.update_worker and self.update_worker.isFinished():
            self.update_worker = None

    def clear_download_worker(self):
        if self.download_worker and self.download_worker.isFinished():
            self.download_worker = None

    def on_updates_loaded(self, releases):
        self.available_releases = list(releases or [])
        self.last_update_error = None
        selected_latest = self.latest_release_for_channel(self.update_channel)
        latest_beta = self.latest_release_for_channel("beta")
        if selected_latest:
            self.version_label.setText(f"v{VERSION} · {self.update_channel.title()}")

        # Beta announcements are deliberately shown to everyone, including users
        # who remain on Stable. This is notification-only; it never changes their channel.
        stable_update = (
            selected_latest if self.update_channel == "stable" and selected_latest
            and version_key(selected_latest["version"]) > version_key(VERSION) else None
        )
        beta_update = (
            latest_beta if latest_beta and version_key(latest_beta["version"]) > version_key(VERSION)
            else None
        )
        if stable_update or beta_update:
            message = QMessageBox(self)
            message.setWindowTitle("Update available")
            message.setIcon(QMessageBox.Warning if beta_update else QMessageBox.Information)
            message.setTextFormat(Qt.PlainText)
            if beta_update and stable_update:
                message.setText(
                    f"Stable {stable_update['version']} and Beta {beta_update['version']} are available."
                )
            elif beta_update:
                message.setText(f"BDP BSS Macro Beta {beta_update['version']} is available.")
            else:
                message.setText(f"BDP BSS Macro {stable_update['version']} is available.")

            details = []
            if beta_update:
                details.append(
                    "BETA WARNING: Beta releases may contain bugs, unfinished features, or unexpected behaviour. "
                    "They are intended for testing. Your current Stable channel will not be changed automatically."
                )
                details.append(beta_update.get("notes") or "No Beta release notes provided.")
            if stable_update:
                details.append("Stable release notes:")
                details.append(stable_update.get("notes") or "A newer stable version is ready to install.")
            details.append("Would you like to open the version manager?")
            message.setInformativeText("\n\n".join(details))
            view_button = message.addButton("View versions", QMessageBox.AcceptRole)
            message.addButton("Later", QMessageBox.RejectRole)
            message.exec()
            if message.clickedButton() == view_button:
                self.open_version_manager()
        elif self.update_check_show_errors and not releases:
            QMessageBox.information(
                self, "No versions found",
                "The update feed is reachable, but it does not contain any valid releases."
            )

    def on_update_check_failed(self, error):
        self.available_releases = []
        self.last_update_error = error
        if self.update_check_show_errors:
            QMessageBox.information(self, "Could not check for updates", error)

    def latest_release_for_channel(self, channel):
        candidates = [
            release for release in (self.available_releases or [])
            if release.get("channel") == channel
        ]
        return candidates[0] if candidates else None

    def open_version_manager(self):
        if self.available_releases is None:
            if not (self.update_worker and self.update_worker.isRunning()):
                self.check_for_updates(show_errors=True)
            QMessageBox.information(
                self, "Checking versions",
                "The version list is being checked in the background. Open Version Manager again in a moment."
            )
            return

        if not self.available_releases:
            detail = self.last_update_error or "No published versions were found in the update feed."
            QMessageBox.information(self, "No versions available", detail)
            return

        dialog = VersionManagerDialog(
            VERSION, self.available_releases, self.update_channel, self
        )
        if dialog.exec():
            self.update_channel = dialog.selected_channel
            self.save_config()
            release = dialog.selected_release
            if release and release.get("version") != VERSION:
                answer = QMessageBox.question(
                    self,
                    "Install another version?",
                    f"Download and install BDP BSS Macro {release['version']}?\n\n"
                    + ("BETA WARNING: This version may contain bugs or unstable features. Install it only if you are comfortable testing pre-release software.\n\n" if release.get("channel") == "beta" else "")
                    + "The installer will replace the current application and keep your settings.",
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.No,
                )
                if answer == QMessageBox.Yes:
                    self.download_and_install(release)
            else:
                self.version_label.setText(f"v{VERSION} · {self.update_channel.title()}")

    def download_and_install(self, release):
        if self.download_worker and self.download_worker.isRunning():
            return
        self.download_dialog = QProgressDialog(
            f"Downloading version {release['version']}...", "", 0, 100, self
        )
        self.download_dialog.setWindowTitle("Downloading update")
        self.download_dialog.setCancelButton(None)
        self.download_dialog.setWindowModality(Qt.WindowModal)
        self.download_dialog.setMinimumDuration(0)
        self.download_dialog.setValue(0)

        worker = InstallerDownloadWorker(release)
        self.download_worker = worker
        worker.progress.connect(self.download_dialog.setValue)
        worker.completed.connect(self.on_installer_downloaded)
        worker.failed.connect(self.on_installer_download_failed)
        worker.finished.connect(self.clear_download_worker)
        worker.start()

    def on_installer_downloaded(self, installer_path):
        if self.download_dialog:
            self.download_dialog.close()
            self.download_dialog = None
        if sys.platform != "win32":
            QMessageBox.information(
                self, "Installer downloaded",
                f"The verified installer was saved to:\n{installer_path}\n\n"
                "Run it on Windows to install the selected version."
            )
            return
        try:
            subprocess.Popen([installer_path], close_fds=True)
            self.close()
        except OSError as exc:
            QMessageBox.critical(
                self, "Could not start installer",
                f"The installer was downloaded and verified, but Windows could not start it.\n\n{exc}"
            )

    def on_installer_download_failed(self, error):
        if self.download_dialog:
            self.download_dialog.close()
            self.download_dialog = None
        QMessageBox.critical(self, "Update download failed", error)

    # ---------- SAVE / LOAD ----------
    def load_config(self):
        data = None
        candidates = [CONFIG_FILE, BASE_DIR / "config.json", Path.cwd() / "config.json"]
        for candidate in candidates:
            try:
                if candidate.exists():
                    with candidate.open("r", encoding="utf-8") as handle:
                        data = json.load(handle)
                    break
            except (OSError, json.JSONDecodeError) as exc:
                QMessageBox.warning(
                    self, "Configuration could not be read",
                    f"Settings could not be loaded from:\n{candidate}\n\n{exc}\n\n"
                    "The application will start with default settings."
                )
                data = None
                break

        if not isinstance(data, dict):
            self.refresh_list()
            return

        valid_function_keys = {f"f{i}" for i in range(1, 13)}
        self.start_key = normalize_key_name(data.get("start_key", self.start_key))
        self.stop_key = normalize_key_name(data.get("stop_key", self.stop_key))
        self.pause_key = normalize_key_name(data.get("pause_key", self.pause_key))
        self.update_channel = str(data.get("update_channel", "stable")).lower()
        if self.update_channel not in ("stable", "beta"):
            self.update_channel = "stable"
        if self.start_key not in valid_function_keys:
            self.start_key = "f5"
        if self.stop_key not in valid_function_keys:
            self.stop_key = "f6"
        if self.pause_key not in valid_function_keys:
            self.pause_key = "f7"
        if len({self.start_key, self.stop_key, self.pause_key}) != 3:
            self.start_key, self.stop_key, self.pause_key = "f5", "f6", "f7"

        center = data.get("center_alignment")
        if isinstance(center, dict):
            for field in ("name", "enabled", "is_center"):
                if field in center:
                    self.center_alignment[field] = center[field]
            center_config = center.get("center_config")
            if isinstance(center_config, dict):
                self.center_alignment["center_config"] = {
                    **self.center_alignment["center_config"],
                    **center_config
                }

        loaded_macros = data.get("macros", [])
        self.macros = []
        if isinstance(loaded_macros, list):
            for macro in loaded_macros:
                if not isinstance(macro, dict) or not macro.get("key"):
                    continue
                try:
                    delay = max(0.01, min(1800.0, float(macro.get("delay", 0.5))))
                    repeat = max(-1, min(9999, int(macro.get("repeat", -1))))
                except (TypeError, ValueError):
                    continue
                macro_key = normalize_macro_key(macro["key"])
                if not macro_key:
                    continue
                self.macros.append({
                    "name": str(macro.get("name") or "Untitled macro").strip(),
                    "key": macro_key,
                    "delay": delay,
                    "repeat": repeat,
                    "enabled": bool(macro.get("enabled", True))
                })

        self.center_alignment["enabled"] = bool(
            self.center_alignment.get("enabled", True)
        )
        center_config = self.center_alignment.get("center_config", {})
        if center_config.get("mode") not in ("Auto", "Manual"):
            center_config["mode"] = "Auto"
        pattern_aliases = {
            "Only , .": "Only Left Right",
            "Only ,.": "Only Left Right",
            "Only . ,": "Only Right Left",
            "Only .,": "Only Right Left"
        }
        center_config["pattern"] = pattern_aliases.get(
            center_config.get("pattern"), center_config.get("pattern")
        )
        if center_config["pattern"] not in (
            "Alternate Both", "Only Left Right", "Only Right Left"
        ):
            center_config["pattern"] = "Alternate Both"
        try:
            center_config["interval"] = max(
                0.1, min(1800.0, float(center_config.get("interval", 1.0)))
            )
        except (TypeError, ValueError):
            center_config["interval"] = 1.0
        center_config["trigger_key1"] = normalize_key_name(
            center_config.get("trigger_key1", "f")
        )
        center_config["trigger_key2"] = normalize_key_name(
            center_config.get("trigger_key2", "g")
        )
        self.center_alignment["center_config"] = center_config
        self.refresh_list()

    def save_config(self):
        payload = {
            "start_key": self.start_key,
            "stop_key": self.stop_key,
            "pause_key": self.pause_key,
            "update_channel": self.update_channel,
            "center_alignment": self.center_alignment,
            "macros": self.macros
        }
        try:
            CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                "w", encoding="utf-8", dir=str(CONFIG_FILE.parent),
                delete=False, suffix=".tmp"
            ) as handle:
                json.dump(payload, handle, indent=2, ensure_ascii=False)
                temp_name = handle.name
            os.replace(temp_name, CONFIG_FILE)
        except OSError as exc:
            QMessageBox.warning(
                self, "Could not save settings",
                f"Your changes could not be saved to:\n{CONFIG_FILE}\n\n{exc}"
            )

    def closeEvent(self, event):
        # Ask update workers to stop and give them a brief chance to exit cleanly.
        for worker in (self.update_worker, self.download_worker):
            if worker and worker.isRunning():
                worker.requestInterruption()
                worker.wait(5000)
        self.runner.stop()
        self.stop_manual_trigger()
        if self.hotkeys:
            try:
                self.hotkeys.stop()
            except Exception:
                pass
            self.hotkeys = None
        event.accept()


# ---------- Run ----------
if __name__ == "__main__":
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
        except Exception:
            pass

    app = QApplication(sys.argv)
    app.setApplicationName("BDP BSS Macro")
    app.setWindowIcon(QIcon(resource_path("icon.ico")))
    w = MacroApp()
    w.show()
    sys.exit(app.exec())
