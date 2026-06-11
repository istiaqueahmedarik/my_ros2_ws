"""
styles.py
~~~~~~~~~
Dark PyQt6 stylesheet for the receiver GUI.
"""

DARK_QSS = """
QMainWindow, QWidget {
    background-color: #1a1a2e;
    color: #e0e0e0;
    font-family: "Inter", "Segoe UI", "Ubuntu", sans-serif;
    font-size: 13px;
}

/* ── Panels ─────────────────────────────────────────── */
QFrame#sidebar {
    background-color: #16213e;
    border-right: 1px solid #0f3460;
}

QFrame#tile_container {
    background-color: #0f0f1a;
}

/* ── Video Tile ─────────────────────────────────────── */
QFrame#video_tile {
    background-color: #0d0d1a;
    border: 1px solid #0f3460;
    border-radius: 6px;
}

QFrame#video_tile:hover {
    border: 1px solid #533483;
}

QFrame#video_display {
    background-color: #000000;
    border-radius: 4px;
}

QLabel#no_signal {
    background-color: #050510;
    color: #2a2a4a;
    font-size: 18px;
    font-weight: bold;
    border-radius: 4px;
    qproperty-alignment: AlignCenter;
}

QLabel#cam_overlay {
    background-color: rgba(0,0,0,160);
    color: #e0e0e0;
    font-size: 11px;
    padding: 2px 6px;
    border-radius: 3px;
}

/* ── Buttons ────────────────────────────────────────── */
QPushButton {
    background-color: #0f3460;
    color: #e0e0e0;
    border: none;
    border-radius: 4px;
    padding: 5px 12px;
    min-width: 28px;
}

QPushButton:hover       { background-color: #1a4f8a; }
QPushButton:pressed     { background-color: #533483; }
QPushButton:disabled    { background-color: #1e1e2e; color: #555; }

QPushButton#play_btn    { background-color: #1b6b4a; }
QPushButton#play_btn:hover  { background-color: #23885e; }
QPushButton#stop_btn    { background-color: #6b1b1b; }
QPushButton#stop_btn:hover  { background-color: #882323; }
QPushButton#close_btn   { background-color: transparent; color: #888; font-size: 14px; }
QPushButton#close_btn:hover { color: #e05050; }
QPushButton#fs_btn      { background-color: transparent; color: #888; font-size: 14px; }
QPushButton#fs_btn:hover    { color: #e0e0e0; }
QPushButton#add_tile_btn {
    background-color: #1a4f8a;
    font-size: 20px;
    padding: 2px 8px;
    border-radius: 4px;
}

/* ── ComboBox ───────────────────────────────────────── */
QComboBox {
    background-color: #0f3460;
    border: none;
    border-radius: 4px;
    padding: 4px 8px;
    color: #e0e0e0;
}
QComboBox::drop-down { border: none; }
QComboBox QAbstractItemView {
    background-color: #16213e;
    selection-background-color: #533483;
    color: #e0e0e0;
    border: 1px solid #0f3460;
}

/* ── Scroll ─────────────────────────────────────────── */
QScrollArea { border: none; background-color: transparent; }
QScrollBar:vertical {
    background: #16213e; width: 6px; border-radius: 3px;
}
QScrollBar::handle:vertical {
    background: #0f3460; border-radius: 3px; min-height: 30px;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }

/* ── Camera List (sidebar) ──────────────────────────── */
QListWidget {
    background-color: #0f0f1a;
    border: none;
    color: #c0c0d0;
    outline: none;
}
QListWidget::item { padding: 6px 8px; border-radius: 4px; }
QListWidget::item:selected     { background-color: #533483; color: #fff; }
QListWidget::item:hover        { background-color: #1a1a3e; }

/* ── Labels ─────────────────────────────────────────── */
QLabel#section_title {
    color: #a0a0c0;
    font-size: 10px;
    font-weight: bold;
    letter-spacing: 1px;
    padding: 4px 0 2px 0;
}

QLabel#status_label {
    color: #6aaf6a;
    font-size: 11px;
}

QLabel#status_label[status="error"]       { color: #c05050; }
QLabel#status_label[status="connecting"]  { color: #c0a000; }
QLabel#status_label[status="stopped"]     { color: #808080; }

/* ── Sliders / CheckBox ─────────────────────────────── */
QCheckBox { spacing: 5px; }
QCheckBox::indicator {
    width: 14px; height: 14px;
    border: 1px solid #0f3460; border-radius: 3px;
    background: #0d0d1a;
}
QCheckBox::indicator:checked {
    background: #533483;
    border-color: #533483;
}

/* ── ToolBar / StatusBar ────────────────────────────── */
QToolBar {
    background-color: #16213e;
    border-bottom: 1px solid #0f3460;
    spacing: 6px;
    padding: 4px;
}

QStatusBar {
    background-color: #16213e;
    color: #a0a0c0;
    border-top: 1px solid #0f3460;
    font-size: 11px;
}

/* ── ToolTip ────────────────────────────────────────── */
QToolTip {
    background-color: #16213e;
    color: #e0e0e0;
    border: 1px solid #533483;
    padding: 4px 6px;
    border-radius: 3px;
}

/* ── Splitter ───────────────────────────────────────── */
QSplitter::handle { background-color: #0f3460; width: 2px; }

/* ── SpinBox ─────────────────────────────────────────── */
QSpinBox {
    background-color: #0f3460;
    border: none;
    border-radius: 4px;
    padding: 4px 6px;
    color: #e0e0e0;
}
QSpinBox::up-button, QSpinBox::down-button {
    background-color: #1a4f8a;
    border: none;
    width: 16px;
}
"""
