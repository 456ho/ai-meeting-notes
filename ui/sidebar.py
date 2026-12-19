"""AI Meeting Notes - Notion-style sidebar."""

import json
from datetime import datetime
from pathlib import Path
from PyQt6.QtCore import Qt, QSize, QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QPushButton, QVBoxLayout, QWidget, QMenu, QFrame,
)


class MeetingItemWidget(QWidget):
    def __init__(self, title, created_at, state, duration_sec, is_fav=False, parent=None):
        super().__init__(parent)
        self.setStyleSheet("background: transparent;")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 8, 12, 8)
        layout.setSpacing(10)

        # Left icon — recording dot or page icon
        if state == "recording":
            icon_lbl = QLabel("●")
            icon_lbl.setStyleSheet(
                "font-size: 10px; color: rgba(220,76,71,0.85);"
            )
        elif is_fav:
            icon_lbl = QLabel("★")
            icon_lbl.setStyleSheet("font-size: 11px; color: rgba(232,163,23,0.7);")
        else:
            icon_lbl = QLabel("◻")
            icon_lbl.setStyleSheet("font-size: 11px; color: rgba(255,255,255,0.18);")

        icon_lbl.setFixedWidth(18)
        icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(icon_lbl)

        # Title + meta column
        info = QVBoxLayout()
        info.setSpacing(2)

        title_lbl = QLabel(title)
        title_lbl.setStyleSheet(
            "font-size: 13px; color: rgba(255,255,255,0.75); font-weight: 400;"
        )
        title_lbl.setWordWrap(False)
        info.addWidget(title_lbl)

        meta_parts = []
        if created_at:
            dt_str = created_at[:10]
            try:
                dt = datetime.strptime(dt_str, "%Y-%m-%d")
                today = datetime.now().date()
                delta = (today - dt.date()).days
                if delta == 0:
                    dt_str = "today"
                elif delta == 1:
                    dt_str = "yesterday"
                elif delta < 7:
                    dt_str = dt.strftime("%a")
                else:
                    dt_str = dt.strftime("%m/%d")
            except ValueError:
                pass
            meta_parts.append(dt_str)
        if duration_sec and duration_sec > 0:
            mins = int(duration_sec) // 60
            meta_parts.append(f"{mins}m" if mins > 0 else f"{int(duration_sec)}s")
        if state == "recording":
            meta_parts.append("recording")

        if meta_parts:
            meta_lbl = QLabel(" · ".join(meta_parts))
            color = "rgba(229,70,56,0.6)" if state == "recording" else "rgba(255,255,255,0.28)"
            meta_lbl.setStyleSheet(f"font-size: 11px; color: {color};")
            info.addWidget(meta_lbl)

        layout.addLayout(info, 1)


class LearningStatusWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("learningStatus")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 8, 16, 10)
        layout.setSpacing(6)

        self._dot = QLabel("●")
        self._dot.setFixedWidth(10)
        self._dot.setStyleSheet("color: rgba(255,255,255,0.15); font-size: 6px;")
        layout.addWidget(self._dot)

        self._status_lbl = QLabel("")
        self._status_lbl.setStyleSheet("color: rgba(255,255,255,0.25); font-size: 11px;")
        layout.addWidget(self._status_lbl, 1)

        self._timer = QTimer()
        self._timer.timeout.connect(self._update_status)
        self._timer.start(15000)
        self._blink = True
        self._blink_timer = QTimer()
        self._blink_timer.timeout.connect(self._blink_dot)
        QTimer.singleShot(500, self._update_status)

    def _update_status(self):
        dict_path = Path.home() / ".meeting-recorder" / "dictionary.json"
        log_path = Path.home() / ".meeting-recorder" / "continuous_learn_log.txt"
        try:
            if dict_path.exists():
                d = json.loads(dict_path.read_text(encoding="utf-8"))
                count = len(d.get("terms", {}))
            else:
                count = 0
        except Exception:
            count = 0

        learning_active = False
        try:
            if log_path.exists():
                with open(log_path, "r", encoding="utf-8") as f:
                    lines = f.readlines()
                    if lines:
                        last_line = lines[-1].strip()
                        ts_str = last_line[1:20] if len(last_line) > 20 else ""
                        try:
                            ts = datetime.strptime(ts_str, "%Y-%m-%d %H:%M:%S")
                            learning_active = (datetime.now() - ts).total_seconds() < 300
                        except ValueError:
                            pass
        except Exception:
            pass

        if learning_active:
            self._dot.setStyleSheet("color: #35b86b; font-size: 6px;")
            self._status_lbl.setText(f"Learning · {count:,} terms")
            self._status_lbl.setStyleSheet("color: rgba(255,255,255,0.35); font-size: 11px;")
            if not self._blink_timer.isActive():
                self._blink_timer.start(1000)
        else:
            self._dot.setStyleSheet("color: rgba(255,255,255,0.12); font-size: 6px;")
            self._blink_timer.stop()
            self._dot.setVisible(True)
            self._status_lbl.setText(f"Dict {count:,} terms" if count else "")
            self._status_lbl.setStyleSheet("color: rgba(255,255,255,0.22); font-size: 11px;")

    def _blink_dot(self):
        self._blink = not self._blink
        self._dot.setVisible(self._blink)


class Sidebar(QWidget):
    meeting_selected = pyqtSignal(int)
    new_meeting_requested = pyqtSignal()
    delete_requested = pyqtSignal(int)
    favorite_toggled = pyqtSignal(int)
    rename_requested = pyqtSignal(int)
    nav_clicked = pyqtSignal(str)

    def __init__(self, db, parent=None):
        super().__init__(parent)
        self._db = db
        self.setObjectName("sidebar")
        self.setFixedWidth(260)
        self._build_ui()
        self.refresh()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # ── Header: app logo + title ──
        header = QWidget()
        header.setStyleSheet(
            "background: transparent; border-bottom: 1px solid rgba(255,255,255,0.05);"
        )
        h_layout = QHBoxLayout(header)
        h_layout.setContentsMargins(16, 14, 12, 12)
        h_layout.setSpacing(10)

        logo = QLabel("◉")
        logo.setStyleSheet("font-size: 16px; color: #2383e2;")
        h_layout.addWidget(logo)

        title_col = QVBoxLayout()
        title_col.setSpacing(1)
        app_name = QLabel("Meeting Notes")
        app_name.setStyleSheet(
            "font-size: 13px; font-weight: 600; color: rgba(255,255,255,0.85); letter-spacing: -0.2px;"
        )
        title_col.addWidget(app_name)
        subtitle = QLabel("AI transcription")
        subtitle.setStyleSheet("font-size: 10px; color: rgba(255,255,255,0.25);")
        title_col.addWidget(subtitle)
        h_layout.addLayout(title_col, 1)

        layout.addWidget(header)

        # ── Search (hidden by default) ──
        search_container = QWidget()
        search_layout = QVBoxLayout(search_container)
        search_layout.setContentsMargins(10, 6, 10, 6)
        self._search_box = QLineEdit()
        self._search_box.setObjectName("searchBox")
        self._search_box.setPlaceholderText("Search meetings...")
        self._search_box.setClearButtonEnabled(True)
        self._search_box.textChanged.connect(lambda t: self.refresh(query=t))
        self._search_box.setStyleSheet(
            "QLineEdit { background: rgba(255,255,255,0.04); border: 1px solid rgba(255,255,255,0.08); "
            "border-radius: 6px; padding: 6px 10px; font-size: 12px; color: rgba(255,255,255,0.7); }"
            "QLineEdit:focus { border-color: rgba(255,255,255,0.15); background: rgba(255,255,255,0.06); }"
        )
        search_layout.addWidget(self._search_box)
        self._search_container = search_container
        self._search_container.setVisible(False)
        layout.addWidget(search_container)

        # ── Quick nav buttons ──
        nav_container = QWidget()
        nav_layout = QVBoxLayout(nav_container)
        nav_layout.setContentsMargins(8, 6, 8, 2)
        nav_layout.setSpacing(1)

        nav_items = [
            ("⌕", "Search", "search"),
            ("≡", "Dictionary", "dictionary"),
        ]
        for icon, label, key in nav_items:
            btn = QPushButton(f"  {icon}   {label}")
            btn.setObjectName("navBtn")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setStyleSheet(
                "QPushButton { text-align: left; padding: 6px 10px; font-size: 13px; "
                "color: rgba(255,255,255,0.5); background: transparent; border: none; border-radius: 5px; }"
                "QPushButton:hover { background: rgba(255,255,255,0.05); color: rgba(255,255,255,0.7); }"
            )
            btn.clicked.connect(lambda _, k=key: self._handle_nav(k))
            nav_layout.addWidget(btn)
        layout.addWidget(nav_container)

        # ── New meeting button ──
        new_container = QWidget()
        new_layout = QVBoxLayout(new_container)
        new_layout.setContentsMargins(10, 6, 10, 4)
        btn_new = QPushButton("+   New meeting")
        btn_new.setObjectName("newMeetingBtn")
        btn_new.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_new.setStyleSheet(
            "QPushButton { text-align: left; padding: 7px 12px; font-size: 13px; font-weight: 500; "
            "color: rgba(255,255,255,0.6); background: rgba(255,255,255,0.04); "
            "border: 1px dashed rgba(255,255,255,0.1); border-radius: 6px; }"
            "QPushButton:hover { background: rgba(255,255,255,0.07); color: rgba(255,255,255,0.8); "
            "border-color: rgba(255,255,255,0.18); }"
        )
        btn_new.clicked.connect(self.new_meeting_requested.emit)
        new_layout.addWidget(btn_new)
        layout.addWidget(new_container)

        # ── Section divider ──
        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet("background: rgba(255,255,255,0.05); max-height: 1px; margin: 4px 12px;")
        layout.addWidget(sep)

        section_label = QLabel("  Recent")
        section_label.setObjectName("sectionLabel")
        section_label.setStyleSheet(
            "font-size: 11px; font-weight: 600; color: rgba(255,255,255,0.3); "
            "padding: 6px 14px 4px 14px; letter-spacing: 0.5px; text-transform: uppercase;"
        )
        layout.addWidget(section_label)

        # ── Meeting list ──
        self._list = QListWidget()
        self._list.setObjectName("meetingList")
        self._list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self._list.setStyleSheet(
            "QListWidget { background: transparent; border: none; outline: none; padding: 0 4px; }"
            "QListWidget::item { border-radius: 6px; margin: 1px 4px; padding: 0; }"
            "QListWidget::item:selected { background: rgba(255,255,255,0.07); }"
            "QListWidget::item:hover:!selected { background: rgba(255,255,255,0.03); }"
        )
        self._list.currentRowChanged.connect(self._on_row_changed)
        self._list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._list.customContextMenuRequested.connect(self._on_context_menu)
        layout.addWidget(self._list, 1)

        # ── Bottom: settings + learning status ──
        bottom = QWidget()
        bottom.setStyleSheet("border-top: 1px solid rgba(255,255,255,0.05);")
        b_layout = QVBoxLayout(bottom)
        b_layout.setContentsMargins(0, 0, 0, 0)
        b_layout.setSpacing(0)

        # Settings button
        btn_settings = QPushButton("  ⋯   Settings")
        btn_settings.setObjectName("navBtn")
        btn_settings.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_settings.setStyleSheet(
            "QPushButton { text-align: left; padding: 8px 14px; font-size: 12px; "
            "color: rgba(255,255,255,0.4); background: transparent; border: none; }"
            "QPushButton:hover { background: rgba(255,255,255,0.04); color: rgba(255,255,255,0.6); }"
        )
        btn_settings.clicked.connect(lambda: self.nav_clicked.emit("settings"))
        b_layout.addWidget(btn_settings)

        # Learning status
        self._learning_status = LearningStatusWidget()
        b_layout.addWidget(self._learning_status)

        layout.addWidget(bottom)

    def _handle_nav(self, key):
        if key == "search":
            self.toggle_search()
        else:
            self.nav_clicked.emit(key)

    def toggle_search(self):
        visible = not self._search_container.isVisible()
        self._search_container.setVisible(visible)
        if visible:
            self._search_box.setFocus()
            self._search_box.selectAll()
        else:
            self._search_box.clear()
            self.refresh()

    def refresh(self, query=""):
        self._list.blockSignals(True)
        self._list.clear()

        meetings = self._db.list_meetings(limit=200)
        if query:
            q = query.lower()
            meetings = [m for m in meetings if q in (m.get("title") or "").lower()]

        fav = [m for m in meetings if m.get("is_favorite")]
        rest = [m for m in meetings if not m.get("is_favorite")]
        rest.sort(key=lambda m: m.get("created_at", "") or "", reverse=True)
        fav.sort(key=lambda m: m.get("created_at", "") or "", reverse=True)
        meetings = fav + rest

        self._meeting_ids = []

        if not meetings:
            empty_item = QListWidgetItem()
            empty_item.setFlags(Qt.ItemFlag.NoItemFlags)
            empty_item.setSizeHint(QSize(0, 100))
            self._list.addItem(empty_item)
            empty_widget = QWidget()
            el = QVBoxLayout(empty_widget)
            el.setAlignment(Qt.AlignmentFlag.AlignCenter)
            el.setSpacing(6)

            empty_icon = QLabel("○")
            empty_icon.setStyleSheet("font-size: 28px; color: rgba(255,255,255,0.12);")
            empty_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
            el.addWidget(empty_icon)

            text_lbl = QLabel("No meetings yet")
            text_lbl.setStyleSheet("color: rgba(255,255,255,0.25); font-size: 13px;")
            text_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            el.addWidget(text_lbl)

            hint_lbl = QLabel("Click '+ New meeting' to start")
            hint_lbl.setStyleSheet("color: rgba(255,255,255,0.15); font-size: 11px;")
            hint_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            el.addWidget(hint_lbl)

            self._list.setItemWidget(empty_item, empty_widget)
            self._list.blockSignals(False)
            return

        for m in meetings:
            mid = m["id"]
            title = m.get("title") or "Untitled"
            state = m.get("state", "idle")
            created_at = m.get("created_at", "")
            duration_sec = m.get("duration_sec", 0) or 0
            is_fav = bool(m.get("is_favorite"))

            item = QListWidgetItem()
            item.setSizeHint(QSize(0, 46 if not created_at else 52))
            self._list.addItem(item)
            widget = MeetingItemWidget(title, created_at, state, duration_sec, is_fav)
            self._list.setItemWidget(item, widget)
            self._meeting_ids.append(mid)

        self._list.blockSignals(False)

    def _on_row_changed(self, row):
        if 0 <= row < len(self._meeting_ids):
            self.meeting_selected.emit(self._meeting_ids[row])

    def _on_context_menu(self, pos):
        item = self._list.itemAt(pos)
        if item is None:
            return
        row = self._list.row(item)
        if row < 0 or row >= len(self._meeting_ids):
            return
        mid = self._meeting_ids[row]
        menu = QMenu(self)
        menu.setStyleSheet(
            "QMenu { background: #2c2c2c; border: 1px solid rgba(255,255,255,0.1); border-radius: 6px; padding: 4px; }"
            "QMenu::item { padding: 6px 20px; font-size: 13px; color: rgba(255,255,255,0.75); border-radius: 4px; }"
            "QMenu::item:selected { background: rgba(255,255,255,0.08); }"
            "QMenu::separator { height: 1px; background: rgba(255,255,255,0.08); margin: 4px 8px; }"
        )
        act_rename = menu.addAction("Rename")
        act_fav = menu.addAction("Toggle favorite")
        menu.addSeparator()
        act_del = menu.addAction("Delete")

        action = menu.exec(self._list.mapToGlobal(pos))
        if action == act_rename:
            self.rename_requested.emit(mid)
        elif action == act_fav:
            self.favorite_toggled.emit(mid)
        elif action == act_del:
            self.delete_requested.emit(mid)

    def select_meeting(self, meeting_id):
        if meeting_id in self._meeting_ids:
            idx = self._meeting_ids.index(meeting_id)
            self._list.blockSignals(True)
            self._list.setCurrentRow(idx)
            self._list.blockSignals(False)
