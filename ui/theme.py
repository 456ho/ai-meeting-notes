"""AI Meeting Notes - Notion-style dark theme."""

STYLE = """
* {
    font-family: 'Pretendard Variable', 'Pretendard', 'Apple SD Gothic Neo',
                 'Malgun Gothic', 'Noto Sans CJK KR', 'Segoe UI', sans-serif;
    outline: none;
}
QMainWindow {
    background-color: #1b1b1b;
}

/* ======== Sidebar ======== */
QWidget#sidebar {
    background-color: #1e1e1e;
    border-right: 1px solid rgba(255,255,255,0.05);
}

QPushButton#newMeetingBtn {
    background-color: rgba(255,255,255,0.055);
    color: rgba(255,255,255,0.65);
    border: none;
    border-radius: 6px;
    padding: 7px 10px;
    font-size: 14px;
    font-weight: 500;
    text-align: left;
}
QPushButton#newMeetingBtn:hover {
    background-color: rgba(255,255,255,0.08);
    color: rgba(255,255,255,0.9);
}
QPushButton#newMeetingBtn:pressed {
    background-color: rgba(255,255,255,0.12);
}

QPushButton#navBtn {
    background: transparent;
    color: rgba(255,255,255,0.45);
    border: none;
    border-radius: 6px;
    padding: 5px 8px;
    font-size: 14px;
    font-weight: 400;
    text-align: left;
}
QPushButton#navBtn:hover {
    background-color: rgba(255,255,255,0.055);
    color: rgba(255,255,255,0.75);
}
QPushButton#navBtn:pressed {
    background-color: rgba(255,255,255,0.08);
}

QLabel#sectionLabel {
    color: rgba(255,255,255,0.3);
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 0.5px;
    padding: 20px 10px 4px 10px;
}

/* ======== Learning Status ======== */
QWidget#learningStatus {
    background-color: rgba(255,255,255,0.015);
    border-top: 1px solid rgba(255,255,255,0.04);
    padding: 0;
}

/* ======== Meeting List ======== */
QListWidget {
    background-color: transparent;
    border: none;
    outline: none;
    padding: 0 4px;
}
QListWidget::item {
    color: rgba(255,255,255,0.7);
    padding: 0;
    margin: 0;
    border-radius: 6px;
}
QListWidget::item:selected {
    background-color: rgba(255,255,255,0.055);
}
QListWidget::item:hover:!selected {
    background-color: rgba(255,255,255,0.03);
}

/* ======== Central Content ======== */
QWidget#content {
    background-color: #1b1b1b;
}

QLabel#meetingDate {
    font-size: 12px;
    color: rgba(255,255,255,0.35);
}
QLabel#meetingTitle {
    font-size: 32px;
    font-weight: 700;
    color: rgba(255,255,255,0.88);
    letter-spacing: -0.5px;
}

/* ======== Editable Title ======== */
QLineEdit#editableTitle {
    font-size: 32px;
    font-weight: 700;
    color: rgba(255,255,255,0.88);
    background: transparent;
    border: none;
    border-bottom: 2px solid transparent;
    padding: 0;
    letter-spacing: -0.5px;
}
QLineEdit#editableTitle:focus {
    border-bottom: 2px solid rgba(255,255,255,0.12);
}
QLineEdit#editableTitle::placeholder {
    color: rgba(255,255,255,0.2);
}

/* ======== Waveform ======== */
QWidget#waveformArea {
    background-color: rgba(255,255,255,0.015);
    border: 1px solid rgba(255,255,255,0.05);
    border-radius: 8px;
    min-height: 56px;
}

/* ======== Section Headers ======== */
QLabel#sectionTitle {
    font-size: 14px;
    font-weight: 600;
    color: rgba(255,255,255,0.85);
}

/* ======== Transcript ======== */
QTextEdit, QPlainTextEdit {
    background-color: #1b1b1b;
    color: rgba(255,255,255,0.82);
    border: none;
    font-size: 14px;
    line-height: 1.7;
    selection-background-color: rgba(35,131,226,0.3);
    selection-color: rgba(255,255,255,0.95);
}

/* ======== Content Card ======== */
QWidget#contentCard {
    background-color: #1b1b1b;
    border: 1px solid rgba(255,255,255,0.05);
    border-radius: 10px;
}

/* ======== AI Summary Card ======== */
QWidget#summaryCard {
    background-color: rgba(255,255,255,0.02);
    border: 1px solid rgba(255,255,255,0.05);
    border-radius: 8px;
}

/* ======== Tab Bar ======== */
QPushButton#tabBtn {
    background: transparent;
    color: rgba(255,255,255,0.35);
    border: none;
    border-bottom: 2px solid transparent;
    border-radius: 0;
    padding: 10px 2px;
    font-size: 14px;
    font-weight: 500;
}
QPushButton#tabBtn:hover {
    color: rgba(255,255,255,0.65);
}
QPushButton#tabBtnActive {
    background: transparent;
    color: rgba(255,255,255,0.9);
    border: none;
    border-bottom: 2px solid #2383e2;
    border-radius: 0;
    padding: 10px 2px;
    font-size: 14px;
    font-weight: 500;
}

/* ======== Status Bar ======== */
QStatusBar {
    background-color: #1b1b1b;
    color: rgba(255,255,255,0.3);
    font-size: 11px;
    border-top: 1px solid rgba(255,255,255,0.05);
    padding: 3px 16px;
}

/* ======== Dialogs ======== */
QDialog {
    background-color: #252525;
    border-radius: 10px;
}
QDialog QLabel#dlgSectionTitle {
    font-size: 14px;
    font-weight: 600;
    color: rgba(255,255,255,0.85);
    padding: 8px 0 4px 0;
}

/* ======== Scrollbars (Notion-thin) ======== */
QScrollBar:vertical {
    background: transparent;
    width: 5px;
    margin: 0;
}
QScrollBar::handle:vertical {
    background: rgba(255,255,255,0.07);
    border-radius: 2px;
    min-height: 36px;
}
QScrollBar::handle:vertical:hover {
    background: rgba(255,255,255,0.15);
}
QScrollBar::handle:vertical:pressed {
    background: rgba(255,255,255,0.22);
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    height: 0;
    background: transparent;
}
QScrollBar:horizontal {
    background: transparent;
    height: 5px;
}
QScrollBar::handle:horizontal {
    background: rgba(255,255,255,0.07);
    border-radius: 2px;
    min-width: 36px;
}
QScrollBar::handle:horizontal:hover {
    background: rgba(255,255,255,0.15);
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal,
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {
    width: 0;
    background: transparent;
}

/* ======== Menus ======== */
QMenu {
    background-color: #252525;
    color: rgba(255,255,255,0.8);
    border: 1px solid rgba(255,255,255,0.06);
    border-radius: 8px;
    padding: 4px;
}
QMenu::item {
    padding: 6px 24px 6px 10px;
    border-radius: 4px;
    font-size: 14px;
}
QMenu::item:selected {
    background-color: rgba(255,255,255,0.06);
}
QMenu::separator {
    height: 1px;
    background: rgba(255,255,255,0.05);
    margin: 4px 8px;
}
QMenuBar {
    background-color: #1e1e1e;
    color: rgba(255,255,255,0.4);
    border-bottom: 1px solid rgba(255,255,255,0.05);
    padding: 1px;
    font-size: 14px;
}
QMenuBar::item {
    padding: 4px 10px;
    border-radius: 4px;
}
QMenuBar::item:selected {
    background-color: rgba(255,255,255,0.055);
}

/* ======== Combo Box ======== */
QComboBox {
    background-color: rgba(255,255,255,0.04);
    color: rgba(255,255,255,0.8);
    border: 1px solid rgba(255,255,255,0.06);
    border-radius: 6px;
    padding: 6px 10px;
    font-size: 14px;
}
QComboBox:hover {
    background-color: rgba(255,255,255,0.06);
    border-color: rgba(255,255,255,0.1);
}
QComboBox::drop-down {
    border: none;
    padding-right: 6px;
}
QComboBox QAbstractItemView {
    background-color: #252525;
    color: rgba(255,255,255,0.8);
    selection-background-color: rgba(35,131,226,0.15);
    border: 1px solid rgba(255,255,255,0.06);
    border-radius: 6px;
    padding: 4px;
}

/* ======== Check Box ======== */
QCheckBox {
    color: rgba(255,255,255,0.65);
    font-size: 14px;
    spacing: 8px;
}
QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border: 1.5px solid rgba(255,255,255,0.18);
    border-radius: 4px;
    background: transparent;
}
QCheckBox::indicator:hover {
    border-color: rgba(255,255,255,0.35);
}
QCheckBox::indicator:checked {
    background: #2383e2;
    border-color: #2383e2;
}

/* ======== Generic Buttons ======== */
QPushButton {
    background-color: rgba(255,255,255,0.055);
    color: rgba(255,255,255,0.65);
    border: none;
    border-radius: 6px;
    padding: 6px 12px;
    font-size: 14px;
}
QPushButton:hover {
    background-color: rgba(255,255,255,0.08);
    color: rgba(255,255,255,0.9);
}
QPushButton:pressed {
    background-color: rgba(255,255,255,0.12);
}
QPushButton:disabled {
    color: rgba(255,255,255,0.15);
    background-color: rgba(255,255,255,0.025);
}
QPushButton#primaryBtn {
    background-color: #2383e2;
    color: #ffffff;
    font-weight: 500;
}
QPushButton#primaryBtn:hover {
    background-color: #1b6ec2;
}
QPushButton#primaryBtn:pressed {
    background-color: #1760aa;
}
QPushButton#dangerBtn {
    background-color: rgba(195,66,63,0.12);
    color: rgba(195,66,63,0.9);
}
QPushButton#dangerBtn:hover {
    background-color: rgba(195,66,63,0.2);
    color: #c3423f;
}

/* ======== Splitter ======== */
QSplitter::handle {
    background-color: rgba(255,255,255,0.03);
    width: 1px;
}

/* ======== Bottom Nav ======== */
QPushButton#bottomNavBtn {
    background: transparent;
    color: rgba(255,255,255,0.3);
    border: none;
    border-top: 1px solid rgba(255,255,255,0.04);
    border-radius: 0;
    padding: 10px 10px;
    font-size: 12px;
    text-align: left;
}
QPushButton#bottomNavBtn:hover {
    background-color: rgba(255,255,255,0.03);
    color: rgba(255,255,255,0.6);
}

/* ======== Table Widget (Dictionary) ======== */
QTableWidget {
    background-color: #1b1b1b;
    color: rgba(255,255,255,0.8);
    border: 1px solid rgba(255,255,255,0.05);
    border-radius: 6px;
    gridline-color: rgba(255,255,255,0.03);
    font-size: 14px;
    alternate-background-color: rgba(255,255,255,0.015);
}
QTableWidget::item {
    padding: 6px 10px;
}
QTableWidget::item:selected {
    background-color: rgba(35,131,226,0.15);
    color: rgba(255,255,255,0.9);
}
QHeaderView::section {
    background-color: rgba(255,255,255,0.025);
    color: rgba(255,255,255,0.35);
    border: none;
    border-bottom: 1px solid rgba(255,255,255,0.05);
    padding: 6px 10px;
    font-size: 11px;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.5px;
}

/* ======== Search Box ======== */
QLineEdit#searchBox {
    background-color: rgba(255,255,255,0.04);
    color: rgba(255,255,255,0.8);
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 6px 8px;
    font-size: 14px;
}
QLineEdit#searchBox:focus {
    background-color: rgba(255,255,255,0.06);
    border-color: rgba(35,131,226,0.5);
}
QLineEdit#searchBox::placeholder {
    color: rgba(255,255,255,0.2);
}

/* ======== Empty State ======== */
QLabel#emptyState {
    color: rgba(255,255,255,0.25);
    font-size: 14px;
    padding: 40px 20px;
}
QLabel#emptyStateIcon {
    color: rgba(255,255,255,0.1);
    font-size: 48px;
    padding: 20px;
}

/* ======== Progress ======== */
QProgressBar {
    background: rgba(255,255,255,0.05);
    border: none;
    border-radius: 2px;
    height: 3px;
    text-align: center;
    color: transparent;
}
QProgressBar::chunk {
    background-color: #2383e2;
    border-radius: 2px;
}

/* ======== GroupBox (Settings) ======== */
QGroupBox {
    font-weight: 600;
    color: rgba(255,255,255,0.85);
    border: 1px solid rgba(255,255,255,0.05);
    border-radius: 8px;
    margin-top: 12px;
    padding: 20px 16px 12px 16px;
}
QGroupBox::title {
    subcontrol-position: top left;
    padding: 0 8px;
}

/* ======== Tooltip ======== */
QToolTip {
    background-color: #2f2f2f;
    color: rgba(255,255,255,0.85);
    border: 1px solid rgba(255,255,255,0.08);
    border-radius: 6px;
    padding: 6px 10px;
    font-size: 12px;
}

/* ======== State Chips ======== */
QLabel#stateChip {
    border-radius: 4px;
    padding: 2px 8px;
    font-size: 11px;
    font-weight: 600;
}
"""
