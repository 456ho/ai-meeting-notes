"""AI Meeting Notes - polished main app with proper settings/dictionary/search."""

import sys
import os
import shutil
import json
from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QAction, QIcon, QKeySequence, QPixmap, QPainter, QColor as _QColor, QFont, QPen
from PyQt6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QFileDialog,
    QFormLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel,
    QMainWindow, QMenu, QMenuBar, QMessageBox, QPushButton,
    QSplitter, QSystemTrayIcon, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from PyQt6.QtCore import QPoint, QSize, QPropertyAnimation, QEasingCurve, pyqtProperty
from PyQt6.QtGui import QPainterPath


class FloatingIndicator(QWidget):
    """드래그 가능한 플로팅 상태 인디케이터 — 웨이브폼 + 중지 버튼."""

    stop_requested = pyqtSignal()

    def __init__(self, parent_window):
        super().__init__(None)
        self._parent_window = parent_window
        self._drag_pos = None
        self._state = "idle"
        self._pulse_phase = 0
        self._message = ""
        self._wave_bars = [0.0] * 20
        self._elapsed_sec = 0

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(280, 52)

        screen = QApplication.primaryScreen().availableGeometry()
        self.move(screen.right() - 300, screen.bottom() - 68)

        self._pulse_timer = QTimer(self)
        self._pulse_timer.timeout.connect(self._pulse_tick)
        self._pulse_timer.setInterval(120)

        self._stop_rect = None

    def set_state(self, state: str, message: str = ""):
        self._state = state
        self._message = message

        if state == "recording":
            self._pulse_timer.start()
            self.show()
        elif state in ("processing", "summarizing"):
            self._pulse_timer.stop()
            self._pulse_phase = 0
            self.show()
        elif state == "done":
            self._pulse_timer.stop()
            self._pulse_phase = 0
            self.show()
            QTimer.singleShot(5000, self.hide)
        elif state == "idle":
            self._pulse_timer.stop()
            self.hide()

        self.update()

    def set_elapsed(self, sec):
        self._elapsed_sec = sec

    def _pulse_tick(self):
        self._pulse_phase = (self._pulse_phase + 1) % 1000
        import random
        self._wave_bars.pop(0)
        self._wave_bars.append(random.uniform(0.1, 0.9))
        self.update()

    def paintEvent(self, event):
        from PyQt6.QtGui import QPainter, QColor, QFont, QPen, QBrush

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        w, h = self.width(), self.height()

        bg_path = QPainterPath()
        bg_path.addRoundedRect(0, 0, w, h, 22, 22)
        painter.fillPath(bg_path, QColor(28, 28, 28, 240))

        if self._state == "recording":
            border_color = QColor(255, 59, 48, 180)
        elif self._state in ("processing", "summarizing"):
            border_color = QColor(35, 131, 226, 150)
        elif self._state == "done":
            border_color = QColor(52, 199, 89, 150)
        else:
            border_color = QColor(100, 100, 100, 80)

        painter.setPen(QPen(border_color, 1.5))
        painter.drawRoundedRect(1, 1, w - 2, h - 2, 21, 21)

        if self._state == "recording":
            # 빨간 점 (깜빡임)
            dot_x, dot_y = 16, h // 2
            alpha = 255 if (self._pulse_phase // 4) % 2 == 0 else 100
            painter.setBrush(QBrush(QColor(255, 59, 48, alpha)))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(dot_x - 4, dot_y - 4, 8, 8)

            # 타이머 텍스트
            m_, s_ = divmod(self._elapsed_sec, 60)
            h_ = m_ // 60
            m_ = m_ % 60
            time_str = f"{h_:02d}:{m_:02d}:{s_:02d}"
            painter.setPen(QColor(224, 222, 217))
            font = QFont("Consolas", 10)
            font.setWeight(QFont.Weight.Medium)
            painter.setFont(font)
            painter.drawText(28, 0, 65, h, Qt.AlignmentFlag.AlignVCenter, time_str)

            # 웨이브폼 바
            bar_start_x = 98
            bar_w = 3
            bar_gap = 2
            max_h = h - 18
            for i, val in enumerate(self._wave_bars):
                bx = bar_start_x + i * (bar_w + bar_gap)
                bh = max(2, int(val * max_h))
                by = (h - bh) // 2
                a = int(180 + val * 75)
                painter.setBrush(QBrush(QColor(255, 80, 60, min(255, a))))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawRoundedRect(bx, by, bar_w, bh, 1, 1)

            # 중지 버튼 (■)
            btn_x = w - 38
            btn_y = (h - 24) // 2
            btn_w, btn_h = 24, 24
            self._stop_rect = (btn_x, btn_y, btn_w, btn_h)
            painter.setBrush(QBrush(QColor(200, 60, 50, 200)))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(btn_x, btn_y, btn_w, btn_h, 6, 6)
            painter.setBrush(QBrush(QColor(255, 255, 255)))
            painter.drawRoundedRect(btn_x + 7, btn_y + 7, 10, 10, 2, 2)

        elif self._state in ("processing", "summarizing"):
            dot_x = 16
            painter.setBrush(QBrush(QColor(35, 131, 226, 200)))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(dot_x - 4, h // 2 - 4, 8, 8)

            painter.setPen(QColor(224, 222, 217))
            font = QFont("Pretendard", 10)
            font.setWeight(QFont.Weight.Medium)
            painter.setFont(font)
            label = self._message or "처리 중..."
            if len(label) > 24:
                label = label[:23] + "…"
            painter.drawText(28, 0, w - 40, h, Qt.AlignmentFlag.AlignVCenter, label)
            self._stop_rect = None

        elif self._state == "done":
            painter.setPen(QPen(QColor(52, 199, 89), 2))
            font = QFont("Pretendard", 12)
            font.setWeight(QFont.Weight.Bold)
            painter.setFont(font)
            painter.drawText(12, 0, 20, h, Qt.AlignmentFlag.AlignVCenter, "✓")

            painter.setPen(QColor(224, 222, 217))
            font2 = QFont("Pretendard", 10)
            font2.setWeight(QFont.Weight.Medium)
            painter.setFont(font2)
            painter.drawText(32, 0, w - 44, h, Qt.AlignmentFlag.AlignVCenter, "완료")
            self._stop_rect = None

        painter.end()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position()
            if self._stop_rect and self._state == "recording":
                bx, by, bw, bh = self._stop_rect
                if bx <= pos.x() <= bx + bw and by <= pos.y() <= by + bh:
                    self.stop_requested.emit()
                    event.accept()
                    return
            self._drag_pos = event.globalPosition().toPoint() - self.pos()
            event.accept()

    def mouseMoveEvent(self, event):
        if self._drag_pos is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()

    def mouseReleaseEvent(self, event):
        self._drag_pos = None
        event.accept()

    def mouseDoubleClickEvent(self, event):
        if self._stop_rect:
            pos = event.position()
            bx, by, bw, bh = self._stop_rect
            if bx <= pos.x() <= bx + bw and by <= pos.y() <= by + bh:
                event.accept()
                return
        if self._parent_window:
            self._parent_window.showNormal()
            self._parent_window.activateWindow()
            self._parent_window.raise_()
            self.hide()
        event.accept()


from core.database import Database
from ui.theme import STYLE
from ui.sidebar import Sidebar
from ui.meeting_panel import MeetingPanel
from ui.export_panel import export_meeting


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("AI Meeting Notes")
        self.resize(1100, 820)
        self.setMinimumSize(700, 600)

        self._db = Database()
        self._db.connect()

        self._build_menu()
        self._build_ui()
        self._style_statusbar()

        self._update_status_bar()
        self._status_timer = QTimer()
        self._status_timer.timeout.connect(self._update_status_bar)
        self._status_timer.start(30000)

        # 플로팅 인디케이터
        self._floating = FloatingIndicator(self)
        self._floating.stop_requested.connect(self._on_floating_stop)
        self._floating.hide()

        # 녹음 타이머 → 플로팅 elapsed 업데이트
        self._float_timer = QTimer()
        self._float_timer.timeout.connect(self._update_floating_elapsed)
        self._float_timer.setInterval(1000)

        # 자동 업데이트 체크 (시작 3초 후 + 24시간마다)
        QTimer.singleShot(3000, self._check_update)
        self._auto_update_timer = QTimer()
        self._auto_update_timer.timeout.connect(self._auto_update_check)
        self._auto_update_timer.start(24 * 60 * 60 * 1000)  # 24시간

        # STT 모델 백그라운드 프리로드
        import threading
        def _dbg_log(msg):
            try:
                from pathlib import Path
                p = Path.home() / ".meeting-recorder" / "preload_debug.log"
                p.parent.mkdir(parents=True, exist_ok=True)
                with open(p, 'a', encoding='utf-8') as f:
                    from datetime import datetime
                    f.write(f"[{datetime.now()}] {msg}\n")
            except Exception:
                pass
        def _bg_preload():
            try:
                _dbg_log("preload thread started")
                from stt.realtime_stt import RealtimeSTT
                _dbg_log("RealtimeSTT imported")
                stt = RealtimeSTT()
                _dbg_log("RealtimeSTT created")
                _last_tray_pct = [-1]
                def _show_progress(m):
                    QTimer.singleShot(0, lambda: self.statusBar().showMessage(m, 5000))
                    if self._tray and "모델 로딩" in m:
                        try:
                            pct = int(m.split("로딩")[1].strip().replace("%",""))
                        except (ValueError, IndexError):
                            pct = -1
                        if pct == 0 or pct == 100 or (pct >= 0 and pct - _last_tray_pct[0] >= 10):
                            _last_tray_pct[0] = pct
                            QTimer.singleShot(0, lambda: self._tray.showMessage(
                                "AI Meeting Notes", m, QSystemTrayIcon.MessageIcon.Information, 3000))
                _dbg_log("calling preload...")
                stt.preload(on_progress=_show_progress)
                _dbg_log(f"preload done, model={stt._model is not None}")
                self._preloaded_stt = stt
                _dbg_log(f"_preloaded_stt set, id={id(self)}")
                QTimer.singleShot(0, lambda: self.statusBar().showMessage("STT 모델 준비 완료", 3000))
                if self._tray:
                    QTimer.singleShot(0, lambda: self._tray.showMessage(
                        "AI Meeting Notes", "STT 모델 준비 완료! 녹음을 시작할 수 있습니다.",
                        QSystemTrayIcon.MessageIcon.Information, 5000))
            except Exception as e:
                import traceback
                err_msg = f"모델 프리로드 실패: {e}"
                # 로그 파일에 저장
                try:
                    from pathlib import Path
                    log_path = Path.home() / ".meeting-recorder" / "preload_error.log"
                    log_path.parent.mkdir(parents=True, exist_ok=True)
                    log_path.write_text(traceback.format_exc(), encoding='utf-8')
                except Exception:
                    pass
                QTimer.singleShot(0, lambda: self.statusBar().showMessage(err_msg, 30000))
                if self._tray:
                    QTimer.singleShot(0, lambda: self._tray.showMessage(
                        "AI Meeting Notes", err_msg,
                        QSystemTrayIcon.MessageIcon.Critical, 10000))
        self._preloaded_stt = None
        threading.Thread(target=_bg_preload, daemon=True).start()

    def _check_update(self):
        from core.updater import check_delta_update
        check_delta_update(callback=self._on_startup_delta_result)

    def _on_startup_delta_result(self, has_update, changed_files, remote_commit):
        if not has_update:
            return
        self._pending_startup_delta = (changed_files, remote_commit)
        QTimer.singleShot(0, self._show_delta_dialog)

    def _show_delta_dialog(self):
        if not hasattr(self, '_pending_startup_delta'):
            return
        changed_files, remote_commit = self._pending_startup_delta
        del self._pending_startup_delta
        n = len(changed_files)
        names = "\n".join(f"  • {f['path']}" for f in changed_files[:10])
        if n > 10:
            names += f"\n  ... 외 {n-10}개"
        msg = QMessageBox(self)
        msg.setWindowTitle("업데이트 알림")
        msg.setIcon(QMessageBox.Icon.Information)
        msg.setText(f"업데이트가 있습니다!\n\n변경된 파일 {n}개:")
        msg.setInformativeText(names)
        msg.setStyleSheet("""
            QMessageBox { background: #1a1a1a; color: #e0e0e0; }
            QLabel { color: #e0e0e0; }
            QPushButton { background: #2563eb; color: white; padding: 6px 16px; border-radius: 6px; }
            QPushButton:hover { background: #1d4ed8; }
        """)
        update_btn = msg.addButton("지금 업데이트", QMessageBox.ButtonRole.AcceptRole)
        msg.addButton("나중에", QMessageBox.ButtonRole.RejectRole)
        msg.exec()
        if msg.clickedButton() == update_btn:
            from core.updater import apply_delta_update
            self.statusBar().showMessage(f"업데이트 중... {n}개 파일")
            apply_delta_update(changed_files, remote_commit, on_progress=self._on_startup_delta_progress)

    def _on_startup_delta_progress(self, state, detail, pct):
        if state == "downloading":
            QTimer.singleShot(0, lambda: self.statusBar().showMessage(f"업데이트 {pct}%: {detail}"))
        elif state == "done":
            QTimer.singleShot(0, lambda: self.statusBar().showMessage(f"업데이트 완료! 3초 후 재시작..."))
            QTimer.singleShot(3000, self._auto_restart)
        elif state == "error":
            QTimer.singleShot(0, lambda: self.statusBar().showMessage(f"업데이트 실패: {detail}"))

    def _manual_update_check(self):
        from core.updater import check_delta_update, get_update_url
        url = get_update_url()
        if not url:
            QMessageBox.information(self, "업데이트", "업데이트 URL이 설정되지 않았습니다.\n도움말 → 업데이트 URL 설정에서 설정해주세요.")
            return
        self.statusBar().showMessage("업데이트 확인 중...")
        check_delta_update(callback=self._on_startup_delta_result)

    def _set_update_url(self):
        from core.updater import get_update_url, set_update_url
        from PyQt6.QtWidgets import QInputDialog, QLineEdit
        current = get_update_url()
        url, ok = QInputDialog.getText(
            self, "업데이트 URL 설정",
            "GitHub 저장소 URL 또는 커스텀 JSON URL:\n예) https://github.com/username/repo",
            QLineEdit.EchoMode.Normal, current
        )
        if ok:
            set_update_url(url.strip())
            if url.strip():
                QMessageBox.information(self, "설정 완료", f"업데이트 URL이 설정되었습니다.\n{url.strip()}")
            else:
                QMessageBox.information(self, "설정 완료", "업데이트 URL이 초기화되었습니다.")

    def _show_about(self):
        from core.updater import APP_VERSION, _load_config
        cfg = _load_config()
        last_update = cfg.get("last_update", "없음")
        QMessageBox.about(self, "AI Meeting Notes",
                          f"AI Meeting Notes v{APP_VERSION}\n\n"
                          f"실시간 회의 녹음 & AI 요약 도구\n\n"
                          f"마지막 업데이트: {last_update}")

    def _make_action(self, text, slot, shortcut=None):
        a = QAction(text, self)
        a.triggered.connect(slot)
        if shortcut:
            a.setShortcut(QKeySequence(shortcut))
        return a

    def _build_menu(self):
        menu = self.menuBar()

        file_menu = menu.addMenu("파일")
        file_menu.addAction(self._make_action("새 회의", self._new_meeting, "Ctrl+N"))
        file_menu.addSeparator()

        export_menu = file_menu.addMenu("내보내기")
        for label, fmt in [("HTML", "html"), ("Markdown", "markdown"),
                           ("텍스트", "txt"), ("CSV (조치사항)", "csv"),
                           ("DOCX", "docx"), ("PDF", "pdf")]:
            export_menu.addAction(self._make_action(label, lambda checked=False, f=fmt: self._export(f)))

        file_menu.addSeparator()
        file_menu.addAction(self._make_action("데이터 백업", self._backup))
        file_menu.addAction(self._make_action("데이터 복원", self._restore))
        file_menu.addSeparator()
        file_menu.addAction(self._make_action("종료", self.close, "Ctrl+Q"))

        edit_menu = menu.addMenu("편집")
        edit_menu.addAction(self._make_action("용어 사전 편집", self._edit_dictionary))

        help_menu = menu.addMenu("도움말")
        help_menu.addAction(self._make_action("업데이트 확인", self._manual_update_check))
        help_menu.addAction(self._make_action("버전 정보", self._show_about))

        view_menu = menu.addMenu("보기")
        view_menu.addAction(self._make_action("확대", lambda: self._zoom(1.1), "Ctrl+="))
        view_menu.addAction(self._make_action("축소", lambda: self._zoom(0.9), "Ctrl+-"))
        view_menu.addAction(self._make_action("원래 크기", lambda: self._zoom(None), "Ctrl+0"))

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(1)
        splitter.setStyleSheet("""
            QSplitter::handle {
                background: rgba(255,255,255,0.06);
            }
        """)

        self._sidebar = Sidebar(self._db)
        self._sidebar.setFixedWidth(260)
        self._sidebar.meeting_selected.connect(self._on_meeting_selected)
        self._sidebar.new_meeting_requested.connect(self._new_meeting)
        self._sidebar.delete_requested.connect(self._delete_meeting)
        self._sidebar.favorite_toggled.connect(self._toggle_favorite)
        self._sidebar.rename_requested.connect(self._rename_meeting)
        self._sidebar.nav_clicked.connect(self._on_nav)
        splitter.addWidget(self._sidebar)

        self._panel = MeetingPanel(self._db)
        self._panel.status_message.connect(self._on_status_message)
        self._panel.meeting_state_changed.connect(self._sidebar.refresh)
        self._panel.title_changed.connect(self._on_title_changed)
        splitter.addWidget(self._panel)

        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([260, 840])

        layout.addWidget(splitter)

        # 시스템 트레이
        self._setup_tray()
        self._last_tray_state = ""

    def _style_statusbar(self):
        sb = self.statusBar()
        sb.setStyleSheet("""
            QStatusBar {
                background: #1b1b1b;
                border-top: 1px solid rgba(255,255,255,0.05);
                color: rgba(255,255,255,0.3);
                font-size: 11px;
                padding: 3px 16px;
            }
            QStatusBar::item { border: none; }
        """)

    # ==================== Meeting CRUD ====================

    def _new_meeting(self):
        title = f"회의 {datetime.now().strftime('%Y-%m-%d %H:%M')}"
        mid = self._db.create_meeting(title)
        self._sidebar.refresh()
        self._sidebar.select_meeting(mid)
        self._on_meeting_selected(mid)
        self.statusBar().showMessage(f"새 회의 생성: {title}")

    def _on_meeting_selected(self, meeting_id):
        self._panel.load_meeting(meeting_id)

    def _on_title_changed(self, meeting_id, new_title):
        self._sidebar.refresh()

    def _rename_meeting(self, meeting_id):
        from PyQt6.QtWidgets import QInputDialog
        m = self._db.get_meeting(meeting_id)
        old_title = m.get("title", "") if m else ""
        new_title, ok = QInputDialog.getText(self, "이름 변경", "새 제목:", text=old_title)
        if ok and new_title.strip():
            self._db.update_meeting(meeting_id, title=new_title.strip())
            self._sidebar.refresh()
            if self._panel._mid == meeting_id:
                self._panel._title_edit.setText(new_title.strip())
            self.statusBar().showMessage(f"이름 변경: {new_title.strip()}")

    def _delete_meeting(self, meeting_id):
        m = self._db.get_meeting(meeting_id)
        title = m.get("title", "?") if m else "?"
        reply = QMessageBox.question(
            self, "삭제 확인",
            f"'{title}' 회의를 삭제하시겠습니까?\n이 작업은 되돌릴 수 없습니다.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            audio_dir = Path.home() / ".meeting-recorder" / "audio" / str(meeting_id)
            if audio_dir.exists():
                shutil.rmtree(audio_dir, ignore_errors=True)
            self._db.delete_meeting(meeting_id)
            if self._panel._mid == meeting_id:
                self._panel.clear_panel()
            self._sidebar.refresh()
            self.statusBar().showMessage(f"삭제됨: {title}")

    def _toggle_favorite(self, meeting_id):
        m = self._db.get_meeting(meeting_id)
        if m:
            new_val = 0 if m.get("is_favorite") else 1
            self._db.update_meeting(meeting_id, is_favorite=new_val)
            self._sidebar.refresh()

    # ==================== Navigation ====================

    def _on_nav(self, key):
        if key == "home":
            self._sidebar._search_container.setVisible(False)
            self._sidebar._search_box.clear()
            self._sidebar.refresh()
            self.statusBar().showMessage("홈")
        elif key == "search":
            pass  # sidebar handles toggle_search internally
        elif key == "dictionary":
            self._edit_dictionary()
        elif key == "settings":
            self._show_settings()

    # ==================== Settings Dialog ====================

    def _show_settings(self):
        from core.resource_monitor import get_system_info, select_profile

        dlg = QDialog(self)
        dlg.setWindowTitle("환경설정")
        dlg.resize(500, 540)
        layout = QVBoxLayout(dlg)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(16)

        title = QLabel("환경설정")
        title.setStyleSheet("font-size: 22px; font-weight: 700; color: rgba(255,255,255,0.9);")
        layout.addWidget(title)

        # System info section
        sys_group = QGroupBox("시스템 정보")
        sys_group.setStyleSheet("""
            QGroupBox {
                font-weight: 600; color: rgba(255,255,255,0.85);
                border: 1px solid rgba(255,255,255,0.06); border-radius: 6px;
                margin-top: 12px; padding: 20px 16px 12px 16px;
            }
            QGroupBox::title {
                subcontrol-position: top left; padding: 0 8px;
            }
        """)
        sg = QFormLayout(sys_group)
        sg.setSpacing(8)
        info = get_system_info()
        profile = select_profile()
        for k, v in [("CPU", info.get('cpu', 'N/A')),
                      ("RAM", f"{info.get('ram_gb', 0):.0f} GB"),
                      ("성능 프로필", profile.upper())]:
            lbl_key = QLabel(k)
            lbl_key.setStyleSheet("font-weight: 600; color: #aaa; font-size: 13px;")
            lbl_val = QLabel(str(v))
            lbl_val.setStyleSheet("color: #e8e6e3; font-size: 13px;")
            sg.addRow(lbl_key, lbl_val)
        layout.addWidget(sys_group)

        # Transcription section
        stt_group = QGroupBox("음성 전사")
        stt_group.setStyleSheet(sys_group.styleSheet())
        sg2 = QFormLayout(stt_group)
        sg2.setSpacing(8)

        combo = QComboBox()
        combo.addItems(["tiny (가장 빠름)", "base", "small (균형)", "medium", "large-v3 (최고 정확도)"])
        combo.setCurrentIndex(4)
        lbl_model = QLabel("Whisper 모델")
        lbl_model.setStyleSheet("font-weight: 600; color: #aaa; font-size: 13px;")
        sg2.addRow(lbl_model, combo)

        desc = QLabel("large-v3: 가장 정확하지만 느립니다. 첫 사용 시 약 3GB 다운로드.")
        desc.setStyleSheet("color: #888; font-size: 11px;")
        desc.setWordWrap(True)
        sg2.addRow("", desc)
        layout.addWidget(stt_group)

        # Recording section
        rec_group = QGroupBox("녹음")
        rec_group.setStyleSheet(sys_group.styleSheet())
        rg = QVBoxLayout(rec_group)
        rg.setSpacing(8)

        chk_mic = QCheckBox("마이크 녹음")
        chk_mic.setChecked(True)
        chk_sys = QCheckBox("시스템 오디오 녹음 (WASAPI 루프백)")
        chk_sys.setChecked(True)
        rg.addWidget(chk_mic)
        rg.addWidget(chk_sys)
        layout.addWidget(rec_group)

        # Update info section
        upd_group = QGroupBox("업데이트")
        upd_group.setStyleSheet(sys_group.styleSheet())
        ug = QFormLayout(upd_group)
        ug.setSpacing(8)
        from core.updater import APP_VERSION, _load_config
        cfg = _load_config()
        last_update = cfg.get("last_update", "없음")
        for k, v in [("앱 버전", f"v{APP_VERSION}"),
                      ("마지막 업데이트", last_update)]:
            lbl_k = QLabel(k)
            lbl_k.setStyleSheet("font-weight: 600; color: #aaa; font-size: 13px;")
            lbl_v = QLabel(str(v))
            lbl_v.setStyleSheet("color: #e8e6e3; font-size: 13px;")
            ug.addRow(lbl_k, lbl_v)
        layout.addWidget(upd_group)

        layout.addStretch()

        # Bottom buttons
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_cancel = QPushButton("취소")
        btn_cancel.clicked.connect(dlg.reject)
        btn_save = QPushButton("저장")
        btn_save.setObjectName("primaryBtn")
        btn_save.clicked.connect(dlg.accept)
        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(btn_save)
        layout.addLayout(btn_row)

        dlg.exec()

    # ==================== Dictionary Dialog ====================

    def _edit_dictionary(self):
        from stt.dictionary import TermDictionary

        dict_path = Path.home() / ".meeting-recorder" / "dictionary.json"
        d = TermDictionary(str(dict_path))
        terms = d.get_all_terms() if hasattr(d, 'get_all_terms') else {}

        dlg = QDialog(self)
        dlg.setWindowTitle("용어 사전")
        dlg.resize(520, 480)
        layout = QVBoxLayout(dlg)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)

        title = QLabel("용어 사전")
        title.setStyleSheet("font-size: 20px; font-weight: 700; color: #e8e6e3;")
        layout.addWidget(title)

        desc = QLabel("음성 인식 시 잘못 인식되는 단어를 올바른 단어로 자동 교정합니다.")
        desc.setStyleSheet("color: #888; font-size: 12px;")
        desc.setWordWrap(True)
        layout.addWidget(desc)

        table = QTableWidget(len(terms), 2)
        table.setHorizontalHeaderLabels(["잘못 인식되는 표현", "올바른 표현"])
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        table.verticalHeader().setVisible(False)
        table.setAlternatingRowColors(True)
        table.setStyleSheet("""
            QTableWidget { background: #1b1b1b; alternate-background-color: rgba(255,255,255,0.02); color: rgba(255,255,255,0.82); gridline-color: rgba(255,255,255,0.04); }
            QTableWidget::item { padding: 5px 8px; }
            QHeaderView::section { background: rgba(255,255,255,0.03); color: rgba(255,255,255,0.35); border: none; padding: 6px 8px; font-size: 11px; font-weight: 600; letter-spacing: 0.3px; }
        """)

        for i, (wrong, correct) in enumerate(terms.items()):
            table.setItem(i, 0, QTableWidgetItem(wrong))
            table.setItem(i, 1, QTableWidgetItem(correct))
        layout.addWidget(table, 1)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_add = QPushButton("+ 추가")
        btn_add.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_add.clicked.connect(lambda: (table.insertRow(table.rowCount()),
                                         table.scrollToBottom()))
        btn_del = QPushButton("선택 삭제")
        btn_del.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_del.clicked.connect(lambda: table.removeRow(table.currentRow())
                                if table.currentRow() >= 0 else None)
        btn_row.addWidget(btn_add)
        btn_row.addWidget(btn_del)
        btn_row.addStretch()

        btn_cancel = QPushButton("취소")
        btn_cancel.clicked.connect(dlg.reject)

        btn_save = QPushButton("저장")
        btn_save.setObjectName("primaryBtn")

        def _save():
            new_terms = {}
            for row in range(table.rowCount()):
                w_item = table.item(row, 0)
                c_item = table.item(row, 1)
                if w_item and c_item and w_item.text().strip() and c_item.text().strip():
                    new_terms[w_item.text().strip()] = c_item.text().strip()
            existing = d.get_all_terms() if hasattr(d, 'get_all_terms') else {}
            for wrong in list(existing.keys()):
                if wrong not in new_terms:
                    d.remove_term(wrong)
            for wrong, correct in new_terms.items():
                d.add_term(wrong, correct)
            dlg.accept()
            self.statusBar().showMessage(f"용어 사전 저장: {len(new_terms)}개 항목")

        btn_save.clicked.connect(_save)
        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(btn_save)
        layout.addLayout(btn_row)

        dlg.exec()

    # ==================== Export / Backup ====================

    def _export(self, fmt):
        if self._panel._mid is None:
            QMessageBox.warning(self, "내보내기", "회의를 먼저 선택하세요.")
            return

        m = self._db.get_meeting(self._panel._mid)
        default_name = (m.get("title") or "meeting") + f".{fmt}"
        if fmt == "docx":
            default_name = (m.get("title") or "meeting") + ".docx"

        ext_map = {"html": "HTML (*.html)", "markdown": "Markdown (*.md)",
                   "txt": "텍스트 (*.txt)", "csv": "CSV (*.csv)",
                   "docx": "Word (*.docx)", "pdf": "PDF (*.pdf)"}

        path, _ = QFileDialog.getSaveFileName(
            self, "내보내기", default_name, ext_map.get(fmt, "All (*)")
        )
        if not path:
            return

        try:
            export_meeting(self._db, self._panel._mid, fmt, path)
            self.statusBar().showMessage(f"내보내기 완료: {path}")
        except Exception as e:
            QMessageBox.critical(self, "내보내기 오류", str(e))

    def _backup(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "백업", f"meeting-recorder-backup-{datetime.now().strftime('%Y%m%d')}.zip",
            "ZIP (*.zip)"
        )
        if not path:
            return

        import zipfile
        data_dir = Path.home() / ".meeting-recorder"
        with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as zf:
            for f in data_dir.rglob("*"):
                if f.is_file():
                    arcname = f.relative_to(data_dir)
                    zf.write(f, arcname)
        self.statusBar().showMessage(f"백업 완료: {path}")

    def _restore(self):
        path, _ = QFileDialog.getOpenFileName(self, "복원", "", "ZIP (*.zip)")
        if not path:
            return

        reply = QMessageBox.question(
            self, "복원 확인",
            "현재 데이터를 덮어씁니다. 계속하시겠습니까?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        import zipfile
        data_dir = Path.home() / ".meeting-recorder"
        self._db.close()
        with zipfile.ZipFile(path, 'r') as zf:
            zf.extractall(data_dir)
        self._db.connect()
        self._sidebar.refresh()
        self.statusBar().showMessage("복원 완료")

    # ==================== Zoom ====================

    def _zoom(self, factor):
        if factor is None:
            self._panel.setStyleSheet("")
            return
        current = self._panel.font().pointSizeF()
        new_size = max(8, min(24, current * factor))
        self._panel.setStyleSheet(f"font-size: {new_size:.1f}pt;")

    # ==================== Status Bar ====================

    def _update_status_bar(self):
        try:
            dict_path = Path.home() / ".meeting-recorder" / "dictionary.json"
            if dict_path.exists():
                d = json.loads(dict_path.read_text(encoding="utf-8"))
                count = len(d.get("terms", {}))
                self.statusBar().showMessage(f"준비 · 사전 {count:,}개 용어")
            else:
                self.statusBar().showMessage("준비")
        except Exception:
            self.statusBar().showMessage("준비")

    # ==================== Close ====================

    def _setup_tray(self):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            self._tray = None
            return
        pix = QPixmap(32, 32)
        pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setBrush(_QColor("#2383e2"))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(0, 0, 32, 32, 7, 7)
        p.setBrush(_QColor("white"))
        p.drawRoundedRect(11, 4, 10, 15, 5, 5)
        p.setPen(QPen(_QColor("white"), 1.5))
        p.setBrush(Qt.BrushStyle.NoBrush)
        from PyQt6.QtCore import QRect as _QRect
        p.drawArc(_QRect(8, 10, 16, 14), 0, -180 * 16)
        p.drawLine(16, 24, 16, 28)
        p.drawLine(12, 28, 20, 28)
        p.end()
        icon = QIcon(pix)
        self._tray = QSystemTrayIcon(icon, self)
        tray_menu = QMenu()
        tray_menu.addAction("열기", self._tray_restore)
        tray_menu.addSeparator()
        tray_menu.addAction("업데이트 확인", self._tray_update_check)
        tray_menu.addSeparator()
        tray_menu.addAction("종료", self._force_close)
        self._tray.setContextMenu(tray_menu)
        self._tray.activated.connect(self._on_tray_activated)
        self._tray.setToolTip("AI Meeting Notes")
        self._tray.show()

    def _on_floating_stop(self):
        self._panel._stop_recording()
        self._floating.hide()
        self._float_timer.stop()

    def _update_floating_elapsed(self):
        if self._panel.is_recording():
            import time as _t
            elapsed = int(_t.time() - self._panel._rec_start - getattr(self._panel, '_pause_elapsed', 0))
            self._floating.set_elapsed(max(0, elapsed))

    def _force_close(self):
        self._force_quit = True
        self.close()

    def _tray_update_check(self):
        from core.updater import check_delta_update, get_update_url
        url = get_update_url()
        if not url:
            if self._tray:
                self._tray.showMessage("AI Meeting Notes", "업데이트 URL이 설정되지 않았습니다.\n앱을 열어 도움말 → 업데이트 URL 설정에서 설정해주세요.",
                                       QSystemTrayIcon.MessageIcon.Warning, 5000)
            return
        if self._tray:
            self._tray.showMessage("AI Meeting Notes", "업데이트 확인 중...", QSystemTrayIcon.MessageIcon.Information, 2000)
        check_delta_update(callback=self._on_delta_check_result)

    def _on_delta_check_result(self, has_update, changed_files, remote_commit):
        if not has_update:
            msg = "현재 최신 버전입니다."
            if remote_commit and not remote_commit.isalnum():
                msg = f"업데이트 확인 실패: {remote_commit}"
            if self._tray:
                QTimer.singleShot(0, lambda: self._tray.showMessage(
                    "AI Meeting Notes", msg, QSystemTrayIcon.MessageIcon.Information, 5000))
            return
        self._pending_delta = (changed_files, remote_commit)
        QTimer.singleShot(0, self._do_delta_update)

    def _do_delta_update(self):
        if not hasattr(self, '_pending_delta'):
            return
        changed_files, remote_commit = self._pending_delta
        del self._pending_delta
        n = len(changed_files)
        names = ", ".join(f["path"] for f in changed_files[:5])
        if n > 5:
            names += f" 외 {n-5}개"
        if self._tray:
            self._tray.showMessage("AI Meeting Notes", f"{n}개 파일 업데이트 시작...\n{names}",
                                   QSystemTrayIcon.MessageIcon.Information, 3000)
        from core.updater import apply_delta_update
        apply_delta_update(changed_files, remote_commit, on_progress=self._on_delta_progress)

    def _on_delta_progress(self, state, detail, pct):
        if not self._tray:
            return
        if state == "downloading":
            self._tray.setToolTip(f"AI Meeting Notes — 업데이트 {pct}%")
            QTimer.singleShot(0, lambda: self._tray.showMessage(
                "AI Meeting Notes", f"다운로드 중... {detail} ({pct}%)",
                QSystemTrayIcon.MessageIcon.Information, 2000))
        elif state == "done":
            QTimer.singleShot(0, lambda: self._tray.showMessage(
                "AI Meeting Notes", f"업데이트 완료!\n{detail}\n3초 후 자동 재시작합니다.",
                QSystemTrayIcon.MessageIcon.Information, 3000))
            self._tray.setToolTip("AI Meeting Notes — 재시작 중...")
            QTimer.singleShot(3000, self._auto_restart)
        elif state == "error":
            QTimer.singleShot(0, lambda: self._tray.showMessage(
                "AI Meeting Notes", f"업데이트 실패: {detail}",
                QSystemTrayIcon.MessageIcon.Critical, 5000))

    def _auto_update_check(self):
        from core.updater import check_delta_update, get_update_url
        if not get_update_url():
            return
        check_delta_update(callback=self._on_auto_update_result)

    def _on_auto_update_result(self, has_update, changed_files, remote_commit):
        if not has_update:
            return
        self._pending_delta = (changed_files, remote_commit)
        n = len(changed_files)
        if self._tray:
            QTimer.singleShot(0, lambda: self._tray.showMessage(
                "AI Meeting Notes", f"새 업데이트 발견! {n}개 파일 자동 업데이트를 진행합니다.",
                QSystemTrayIcon.MessageIcon.Information, 5000))
        QTimer.singleShot(3000, self._do_delta_update)

    def _auto_restart(self):
        from core.updater import restart_app
        restart_app()

    def _tray_restore(self):
        self.showNormal()
        self.activateWindow()
        self._floating.hide()
        self._float_timer.stop()

    def _on_tray_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self._tray_restore()

    def _on_status_message(self, msg):
        self.statusBar().showMessage(msg)
        if not self._tray:
            return
        # 최소화 상태일 때 주요 상태를 트레이 툴팁 + 알림으로
        state = ""
        if "녹음 중" in msg or "녹음 시작" in msg:
            state = "recording"
            self._tray.setToolTip("AI Meeting Notes — 녹음 중")
        elif "전사 중" in msg or "화자분리" in msg or "문법 교정" in msg or "최종 처리" in msg:
            state = "processing"
            self._tray.setToolTip(f"AI Meeting Notes — {msg}")
        elif "완료" in msg:
            state = "done"
            self._tray.setToolTip("AI Meeting Notes — 완료")
        elif "요약" in msg:
            state = "summarizing"
            self._tray.setToolTip(f"AI Meeting Notes — {msg}")

        # 플로팅 인디케이터 업데이트 (최소화/숨김 시)
        if state:
            is_hidden = self.isMinimized() or not self.isVisible()
            if is_hidden:
                self._floating.set_state(state, msg)
            elif state == "idle":
                self._floating.set_state("idle")

        if state and state != self._last_tray_state:
            self._last_tray_state = state
            if self.isMinimized() or not self.isVisible():
                if state == "recording":
                    self._tray.showMessage("AI Meeting Notes", "녹음이 시작되었습니다",
                        QSystemTrayIcon.MessageIcon.Information, 2000)
                elif state == "processing":
                    self._tray.showMessage("AI Meeting Notes", msg,
                        QSystemTrayIcon.MessageIcon.Information, 2000)
                elif state == "done":
                    self._tray.showMessage("AI Meeting Notes",
                        "회의 요약 정리가 완료되었어요\n내용을 확인해주세요",
                        QSystemTrayIcon.MessageIcon.Information, 5000)
                elif state == "summarizing":
                    self._tray.showMessage("AI Meeting Notes", "요약을 생성하고 있습니다",
                        QSystemTrayIcon.MessageIcon.Information, 2000)

    def changeEvent(self, event):
        from PyQt6.QtCore import QEvent
        if event.type() == QEvent.Type.WindowStateChange:
            if self.isMinimized():
                if self._tray:
                    self._tray.setToolTip("AI Meeting Notes — 백그라운드")
                if self._panel.is_recording():
                    self._floating.set_state("recording")
                    self._float_timer.start()
            else:
                self._floating.hide()
                self._float_timer.stop()
        super().changeEvent(event)

    def closeEvent(self, event):
        # X 버튼 → 트레이로 최소화 (트레이가 있으면)
        if self._tray and self._tray.isVisible() and not getattr(self, '_force_quit', False):
            if self._panel.is_recording():
                self.hide()
                self._floating.set_state("recording")
                self._float_timer.start()
                self._tray.showMessage("AI Meeting Notes",
                    "녹음이 계속 진행 중입니다.\n트레이 아이콘을 더블클릭하면 복원됩니다.",
                    QSystemTrayIcon.MessageIcon.Information, 3000)
                event.ignore()
                return
            self.hide()
            event.ignore()
            return

        # 실제 종료
        if self._panel.is_recording():
            reply = QMessageBox.question(
                self, "녹음 중",
                "녹음이 진행 중입니다. 정말 종료하시겠습니까?\n녹음이 중지되고 저장됩니다.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self._panel._stop_recording()

        if self._tray:
            self._tray.hide()
        self._floating.hide()
        self._floating.close()
        self._db.close()
        event.accept()


def main():
    app = QApplication(sys.argv)
    app.setStyleSheet(STYLE)
    app.setApplicationName("AI Meeting Notes")

    from PyQt6.QtGui import QPalette, QColor
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor("#1b1b1b"))
    palette.setColor(QPalette.ColorRole.WindowText, QColor("#e0ded9"))
    palette.setColor(QPalette.ColorRole.Base, QColor("#1e1e1e"))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor("#222222"))
    palette.setColor(QPalette.ColorRole.Text, QColor("#e0ded9"))
    palette.setColor(QPalette.ColorRole.Button, QColor("#242424"))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor("#e0ded9"))
    palette.setColor(QPalette.ColorRole.Highlight, QColor("#2383e2"))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    app.setPalette(palette)

    # Windows 작업표시줄 아이콘을 앱 고유 아이콘으로 표시
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("AIMeetingNotes.1.0")
    except Exception:
        pass

    # 커스텀 앱 아이콘 생성 (마이크 모양)
    from PyQt6.QtGui import QPixmap, QPainter, QIcon, QBrush, QPen
    from PyQt6.QtCore import QRect
    pix = QPixmap(64, 64)
    pix.fill(QColor(0, 0, 0, 0))
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QBrush(QColor("#2383e2")))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(0, 0, 64, 64, 14, 14)
    p.setBrush(QBrush(QColor("#ffffff")))
    p.drawRoundedRect(22, 8, 20, 30, 10, 10)
    p.setPen(QPen(QColor("#ffffff"), 3))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawArc(QRect(16, 20, 32, 28), 0, -180 * 16)
    p.drawLine(32, 48, 32, 56)
    p.drawLine(24, 56, 40, 56)
    p.end()
    app_icon = QIcon(pix)
    app.setWindowIcon(app_icon)

    # 윈도우 다크 타이틀바 (Windows 10/11)
    try:
        import ctypes
        ctypes.windll.dwmapi
        _HAS_DWM = True
    except Exception:
        _HAS_DWM = False

    window = MainWindow()

    if _HAS_DWM:
        try:
            hwnd = int(window.winId())
            DWMWA_USE_IMMERSIVE_DARK_MODE = 20
            value = ctypes.c_int(1)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE,
                ctypes.byref(value), ctypes.sizeof(value)
            )
            DWMWA_CAPTION_COLOR = 35
            caption_color = 0x001B1B1B  # BGR: #1b1b1b
            color_val = ctypes.c_int(caption_color)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, DWMWA_CAPTION_COLOR,
                ctypes.byref(color_val), ctypes.sizeof(color_val)
            )
        except Exception:
            pass

    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
