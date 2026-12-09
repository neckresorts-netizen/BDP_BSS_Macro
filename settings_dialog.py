"""Application hotkey settings dialog."""

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QComboBox, QPushButton,
    QFrame
)


class SettingsDialog(QDialog):
    def __init__(self, start_key, stop_key, pause_key, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setMinimumWidth(420)
        self.setModal(True)

        self.setStyleSheet("""
            QDialog { background: #10151f; color: #e8edf7; }
            QLabel { color: #dce5f3; background: transparent; }
            QLabel#heading { color: #f4f7ff; font-size: 20px; font-weight: 700; }
            QLabel#hint { color: #94a3b8; font-size: 12px; }
            QLabel#field { color: #aebbd0; font-size: 12px; font-weight: 600; }
            QComboBox {
                background: #111927; color: #edf2fc; border: 1px solid #30415b;
                border-radius: 8px; padding: 9px 11px; min-height: 20px;
            }
            QComboBox:hover { border-color: #4b8aff; }
            QComboBox QAbstractItemView {
                background: #172131; color: #edf2fc;
                selection-background-color: #3478f6;
            }
            QPushButton {
                background: #243148; color: #e7eefb; border: 1px solid #30415b;
                border-radius: 9px; padding: 10px 18px; font-weight: 600;
            }
            QPushButton:hover { background: #30415d; }
            QPushButton#saveButton {
                background: #3478f6; color: white; border-color: #3478f6;
            }
            QPushButton#saveButton:hover { background: #4b8aff; }
        """)

        layout = QVBoxLayout(self)
        layout.setSpacing(14)
        layout.setContentsMargins(24, 24, 24, 22)

        heading = QLabel("Hotkey settings")
        heading.setObjectName("heading")
        hint = QLabel("Choose the global shortcuts used while the app is running.")
        hint.setObjectName("hint")
        layout.addWidget(heading)
        layout.addWidget(hint)

        divider = QFrame()
        divider.setFrameShape(QFrame.HLine)
        divider.setStyleSheet("color: #263247;")
        layout.addWidget(divider)

        self.start_combo = self._make_combo(start_key)
        self.pause_combo = self._make_combo(pause_key)
        self.stop_combo = self._make_combo(stop_key)

        for label, combo in (
            ("Start macro", self.start_combo),
            ("Pause / resume", self.pause_combo),
            ("Stop macro", self.stop_combo),
        ):
            field_label = QLabel(label)
            field_label.setObjectName("field")
            layout.addWidget(field_label)
            layout.addWidget(combo)

        footer = QHBoxLayout()
        footer.addStretch()
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        save_btn = QPushButton("Save changes")
        save_btn.setObjectName("saveButton")
        save_btn.clicked.connect(self.accept)
        footer.addWidget(cancel_btn)
        footer.addWidget(save_btn)
        layout.addSpacing(8)
        layout.addLayout(footer)

    @staticmethod
    def function_keys():
        return [f"f{i}" for i in range(1, 13)]

    def _make_combo(self, value):
        combo = QComboBox()
        combo.addItems(self.function_keys())
        combo.setCurrentText(str(value).lower())
        return combo

    def get_keys(self):
        return (
            self.start_combo.currentText(),
            self.stop_combo.currentText(),
            self.pause_combo.currentText()
        )
