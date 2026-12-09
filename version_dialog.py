from PySide6.QtWidgets import (
    QComboBox, QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout,
    QFrame
)
from PySide6.QtCore import Qt


class VersionManagerDialog(QDialog):
    """Lets the user choose a release channel and install any published version."""

    def __init__(self, current_version, releases, selected_channel="stable", parent=None):
        super().__init__(parent)
        self.current_version = current_version
        self.releases = list(releases or [])
        self.selected_release = None
        self.selected_channel = selected_channel if selected_channel in ("stable", "beta") else "stable"

        self.setWindowTitle("Version manager")
        self.setMinimumWidth(470)
        self.setStyleSheet("""
            QDialog { background: #10151f; color: #e8edf7; }
            QLabel { color: #e8edf7; background: transparent; }
            QLabel#muted { color: #93a2b8; }
            QComboBox {
                background: #111927; color: #edf2fc; padding: 9px;
                border-radius: 8px; border: 1px solid #30415b;
            }
            QPushButton {
                background: #243148; color: #e7eefb; border: 1px solid #30415b;
                border-radius: 8px; padding: 9px 15px; font-weight: 600;
            }
            QPushButton#primary { background: #3478f6; border-color: #3478f6; color: white; }
            QPushButton:hover { background: #30415d; }
            QPushButton#primary:hover { background: #2868dc; }
            QFrame#notesCard { background: #171f2d; border: 1px solid #263247; border-radius: 10px; }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(12)

        title = QLabel("Choose your BDP BSS Macro version")
        title.setStyleSheet("font-size: 18px; font-weight: 700;")
        layout.addWidget(title)

        self.current_label = QLabel(f"Installed version: {current_version}")
        self.current_label.setObjectName("muted")
        layout.addWidget(self.current_label)

        layout.addWidget(QLabel("Release channel"))
        self.channel_combo = QComboBox()
        self.channel_combo.addItem("Stable releases", "stable")
        self.channel_combo.addItem("Beta releases", "beta")
        self.channel_combo.setCurrentIndex(0 if self.selected_channel == "stable" else 1)
        self.channel_combo.currentIndexChanged.connect(self.refresh_versions)
        layout.addWidget(self.channel_combo)

        layout.addWidget(QLabel("Available versions"))
        self.version_combo = QComboBox()
        self.version_combo.currentIndexChanged.connect(self.refresh_notes)
        layout.addWidget(self.version_combo)

        self.notes_frame = QFrame()
        self.notes_frame.setObjectName("notesCard")
        notes_layout = QVBoxLayout(self.notes_frame)
        notes_layout.setContentsMargins(12, 10, 12, 10)
        notes_title = QLabel("Release notes")
        notes_title.setStyleSheet("font-weight: 700;")
        notes_layout.addWidget(notes_title)
        self.notes_label = QLabel("Select a version to see what changed.")
        self.notes_label.setWordWrap(True)
        self.notes_label.setTextFormat(Qt.PlainText)
        self.notes_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.notes_label.setObjectName("muted")
        notes_layout.addWidget(self.notes_label)
        layout.addWidget(self.notes_frame)

        self.status_label = QLabel(
            "Choose a published version. Installing another version replaces the app but keeps your settings."
        )
        self.status_label.setObjectName("muted")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        buttons = QHBoxLayout()
        buttons.addStretch()
        self.close_button = QPushButton("Close")
        self.close_button.clicked.connect(self.reject)
        buttons.addWidget(self.close_button)
        self.apply_button = QPushButton("Save channel")
        self.apply_button.setObjectName("primary")
        self.apply_button.clicked.connect(self.accept_selection)
        buttons.addWidget(self.apply_button)
        layout.addLayout(buttons)

        self.refresh_versions()

    def refresh_versions(self):
        self.selected_channel = self.channel_combo.currentData()
        self.version_combo.blockSignals(True)
        self.version_combo.clear()
        self.version_combo.addItem(f"Currently installed · {self.current_version}", None)
        channel_releases = [
            release for release in self.releases
            if release.get("channel") == self.selected_channel
        ]
        for release in channel_releases:
            label = release["version"]
            if release.get("channel") == "beta":
                label += " · BETA"
            if release.get("history_only"):
                label += " · historical / not installable"
            elif not release.get("sha256_valid"):
                label += " · checksum missing"
            self.version_combo.addItem(label, release)
        self.version_combo.blockSignals(False)
        self.refresh_notes()

    def refresh_notes(self):
        release = self.version_combo.currentData()
        self.selected_release = release
        if not release:
            self.notes_label.setText("This is the version currently installed on this PC.")
            self.apply_button.setText("Save channel")
            return

        notes = release.get("notes") or "No release notes provided."
        if release.get("channel") == "beta":
            notes = "BETA RELEASE — This version may contain bugs, unfinished features, or instability. Use it for testing, not reliability-critical work.\n\n" + notes
        self.notes_label.setText(notes)
        if release.get("history_only"):
            self.apply_button.setText("Historical version · unavailable")
        elif not release.get("sha256_valid"):
            self.apply_button.setText("Cannot install · checksum missing")
        else:
            self.apply_button.setText("Install selected version")

    def accept_selection(self):
        release = self.version_combo.currentData()
        if release and (release.get("history_only") or not release.get("sha256_valid")):
            self.status_label.setText(
                "This historical release is shown for reference only. It was published before the installer-based updater and cannot be installed from here."
                if release.get("history_only") else
                "This release cannot be installed until its publisher adds a valid SHA-256 checksum to updates.json."
            )
            return
        self.selected_release = release
        self.selected_channel = self.channel_combo.currentData()
        self.accept()
