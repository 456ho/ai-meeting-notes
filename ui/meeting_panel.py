"""AI Meeting Notes - Notion-style main panel with tabs."""

import html
import json
import re
import time
import threading
from pathlib import Path
from datetime import datetime

# 디버그 로그 (파일에 직접 쓰기)
_LOG_PATH = Path.home() / ".meeting-recorder" / "stt_debug.log"
def _dbg(msg):
    try:
        with open(_LOG_PATH, "a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%H:%M:%S')}] {msg}\n")
    except Exception:
        pass

from PyQt6.QtCore import Qt, QTimer, pyqtSignal, QObject, QSize, QRect, QPoint
from PyQt6.QtGui import QPainter, QColor, QLinearGradient, QPen, QPolygon, QTextCursor
from PyQt6.QtWidgets import (
    QHBoxLayout, QLabel, QLineEdit, QMessageBox,
    QPushButton, QTextEdit, QVBoxLayout, QWidget, QScrollArea,
    QFrame, QSizePolicy, QStackedWidget, QPlainTextEdit,
)


class WorkerSignals(QObject):
    progress = pyqtSignal(str)
    finished = pyqtSignal(object)
    error = pyqtSignal(str)
    realtime_text = pyqtSignal(str, float, str, str, str)


class WaveformWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("waveformArea")
        self.setMinimumHeight(56)
        self.setMaximumHeight(56)
        self._bars = [0.0] * 80
        self._active = False

    def set_active(self, active):
        self._active = active
        if not active:
            self._bars = [0.0] * 80
        self.update()

    def update_level(self, level):
        import random
        self._bars.pop(0)
        base = max(0.02, min(1.0, level * 14))
        self._bars.append(base * (0.3 + 0.7 * random.random()))
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        mid = h / 2
        n = len(self._bars)
        bar_w = max(2, (w / n) * 0.45)
        gap = w / n

        p.setPen(Qt.PenStyle.NoPen)
        for i, val in enumerate(self._bars):
            x = int(i * gap + (gap - bar_w) / 2)
            bar_h = max(1, int(val * mid * 0.75))
            if self._active:
                alpha = int(80 + 175 * val)
                p.setBrush(QColor(255, 255, 255, alpha))
            else:
                p.setBrush(QColor(255, 255, 255, 15))
            p.drawRoundedRect(x, int(mid - bar_h), int(bar_w), int(bar_h * 2), 1, 1)
        p.end()


class MeetingPanel(QWidget):
    status_message = pyqtSignal(str)
    meeting_state_changed = pyqtSignal()
    title_changed = pyqtSignal(int, str)

    def __init__(self, db, parent=None):
        super().__init__(parent)
        self._db = db
        self._mid = None
        self._recorder = None
        self._recording = False
        self._stt_thread_alive = False
        self._final_audio_paths = {}
        self._paused = False
        self._pause_elapsed = 0
        self._rec_start = 0
        self._realtime_stt = None
        self._has_draft_block = False
        self._utterance_list = []
        self._signals = WorkerSignals()
        self._signals.progress.connect(self._on_progress)
        self._signals.finished.connect(self._on_finished)
        self._signals.error.connect(self._on_error)
        self._signals.realtime_text.connect(self._on_realtime_text)
        self.setObjectName("content")
        self._current_tab = 0
        self._build_ui()
        self._timer = QTimer()
        self._timer.timeout.connect(self._update_timer)
        self._wave_timer = QTimer()
        self._wave_timer.timeout.connect(self._update_waveform)
        self._blink_timer = QTimer()
        self._blink_timer.timeout.connect(self._blink_rec)
        self._blink_state = True

    def _build_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Empty state
        self._empty_state = QWidget()
        self._empty_state.setStyleSheet("background: #1b1b1b;")
        es_layout = QVBoxLayout(self._empty_state)
        es_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        es_icon = QLabel("◉")
        es_icon.setStyleSheet("font-size: 48px; color: rgba(35,131,226,0.3);")
        es_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        es_layout.addWidget(es_icon)
        es_layout.addSpacing(12)
        es_title = QLabel("AI Meeting Notes")
        es_title.setStyleSheet(
            "color: rgba(255,255,255,0.45); font-size: 18px; font-weight: 600; "
            "font-family: 'Pretendard', 'Apple SD Gothic Neo', 'Malgun Gothic', sans-serif;"
        )
        es_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        es_layout.addWidget(es_title)
        es_layout.addSpacing(6)
        es_text = QLabel("새 회의를 만들거나 왼쪽에서 회의를 선택하세요")
        es_text.setStyleSheet(
            "color: rgba(255,255,255,0.2); font-size: 13px; "
            "font-family: 'Pretendard', 'Apple SD Gothic Neo', 'Malgun Gothic', sans-serif;"
        )
        es_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        es_layout.addWidget(es_text)
        outer.addWidget(self._empty_state)

        # Main content scroll area
        self._content_area = QScrollArea()
        self._content_area.setWidgetResizable(True)
        self._content_area.setFrameShape(QFrame.Shape.NoFrame)
        self._content_area.setStyleSheet("background: #1b1b1b; border: none;")
        self._content_area.setVisible(False)

        container = QWidget()
        container.setStyleSheet("background: #1b1b1b;")
        container_outer = QHBoxLayout(container)
        container_outer.setContentsMargins(0, 0, 0, 0)
        container_outer.addStretch(1)

        inner = QWidget()
        inner.setMaximumWidth(760)
        inner.setMinimumWidth(420)
        layout = QVBoxLayout(inner)
        layout.setContentsMargins(32, 40, 32, 56)
        layout.setSpacing(0)
        container_outer.addWidget(inner, 5)
        container_outer.addStretch(1)

        # Breadcrumb
        breadcrumb = QLabel("Meeting Notes")
        breadcrumb.setStyleSheet(
            "color: rgba(255,255,255,0.25); font-size: 11px; font-weight: 500; "
            "letter-spacing: 0.5px; text-transform: uppercase; "
            "font-family: 'Pretendard', 'Apple SD Gothic Neo', 'Malgun Gothic', sans-serif;"
        )
        layout.addWidget(breadcrumb)
        layout.addSpacing(20)

        # Title row with icon and state chip
        title_row = QHBoxLayout()
        title_row.setSpacing(10)
        page_icon = QLabel("◈")
        page_icon.setStyleSheet("font-size: 22px; color: rgba(35,131,226,0.6);")
        page_icon.setFixedWidth(32)
        title_row.addWidget(page_icon, 0, Qt.AlignmentFlag.AlignTop)

        # Title + date stacked
        title_stack = QVBoxLayout()
        title_stack.setSpacing(2)

        self._title_edit = QLineEdit()
        self._title_edit.setObjectName("editableTitle")
        self._title_edit.setPlaceholderText("제목 없음")
        self._title_edit.setStyleSheet("""
            QLineEdit {
                background: transparent; border: none;
                color: rgba(255,255,255,0.9); font-size: 24px; font-weight: 700;
                padding: 2px 0;
                font-family: 'Pretendard', 'Apple SD Gothic Neo', 'Malgun Gothic', sans-serif;
            }
            QLineEdit:focus {
                border-bottom: 1px solid rgba(255,255,255,0.15);
            }
        """)
        self._title_edit.editingFinished.connect(self._on_title_changed)
        title_stack.addWidget(self._title_edit)

        # Date + state chip row
        meta_row = QHBoxLayout()
        meta_row.setSpacing(10)
        self._date_label = QLabel("")
        self._date_label.setStyleSheet(
            "color: rgba(255,255,255,0.3); font-size: 12px; "
            "font-family: 'Pretendard', 'Apple SD Gothic Neo', 'Malgun Gothic', sans-serif;"
        )
        meta_row.addWidget(self._date_label)

        self._state_chip = QLabel("")
        self._state_chip.setVisible(False)
        meta_row.addWidget(self._state_chip)
        meta_row.addStretch()
        title_stack.addLayout(meta_row)

        title_row.addLayout(title_stack, 1)
        layout.addLayout(title_row)
        layout.addSpacing(24)

        # Recording controls
        self._controls = QWidget()
        self._controls.setStyleSheet(
            "background: rgba(255,255,255,0.02); "
            "border: 1px solid rgba(255,255,255,0.06); border-radius: 12px;"
        )
        ctrl_layout = QVBoxLayout(self._controls)
        ctrl_layout.setContentsMargins(20, 14, 20, 14)
        ctrl_layout.setSpacing(10)

        # Waveform
        self._waveform = WaveformWidget()
        ctrl_layout.addWidget(self._waveform)

        # Button row
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)

        self._btn_record = QPushButton("  ●  녹음 시작")
        self._btn_record.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_record.setStyleSheet("""
            QPushButton {
                background-color: rgba(220,76,71,0.9); color: #ffffff; border: none;
                border-radius: 18px; font-size: 13px; font-weight: 600;
                padding: 9px 22px;
                font-family: 'Pretendard', 'Apple SD Gothic Neo', 'Malgun Gothic', sans-serif;
            }
            QPushButton:hover { background-color: rgba(220,76,71,1.0); }
            QPushButton:pressed { background-color: rgba(185,60,56,1.0); }
            QPushButton:disabled { background-color: rgba(255,255,255,0.04); color: rgba(255,255,255,0.15); }
        """)
        self._btn_record.clicked.connect(self._start_recording)
        btn_row.addWidget(self._btn_record)

        self._btn_pause = QPushButton("❚❚")
        self._btn_pause.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_pause.setFixedSize(36, 36)
        self._btn_pause.setStyleSheet("""
            QPushButton {
                background: rgba(255,255,255,0.06); color: rgba(255,255,255,0.5);
                border: none; border-radius: 18px; font-size: 10px; letter-spacing: -1px;
            }
            QPushButton:hover { background: rgba(255,255,255,0.1); color: rgba(255,255,255,0.8); }
        """)
        self._btn_pause.setToolTip("일시정지")
        self._btn_pause.clicked.connect(self._toggle_pause)
        self._btn_pause.setVisible(False)
        btn_row.addWidget(self._btn_pause)

        self._btn_stop = QPushButton("■")
        self._btn_stop.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_stop.setFixedSize(36, 36)
        self._btn_stop.setStyleSheet("""
            QPushButton {
                background: rgba(220,76,71,0.1); color: rgba(220,76,71,0.8);
                border: none; border-radius: 18px; font-size: 10px;
            }
            QPushButton:hover { background: rgba(220,76,71,0.2); color: rgba(220,76,71,1.0); }
        """)
        self._btn_stop.setToolTip("중지")
        self._btn_stop.clicked.connect(self._stop_recording)
        self._btn_stop.setVisible(False)
        btn_row.addWidget(self._btn_stop)

        btn_row.addSpacing(8)

        self._rec_dot = QLabel("●")
        self._rec_dot.setStyleSheet("color: rgba(220,76,71,0.9); font-size: 9px;")
        self._rec_dot.setVisible(False)
        btn_row.addWidget(self._rec_dot)

        self._timer_label = QLabel("00:00:00")
        self._timer_label.setStyleSheet(
            "font-size: 13px; font-family: 'SF Mono', 'Consolas', 'D2Coding', monospace; "
            "color: rgba(255,255,255,0.45); letter-spacing: 0.5px;"
        )
        self._timer_label.setVisible(False)
        btn_row.addWidget(self._timer_label)

        btn_row.addStretch()

        # Device indicators
        self._mic_status = QLabel("MIC")
        self._mic_status.setStyleSheet(
            "color: rgba(255,255,255,0.2); font-size: 9px; font-weight: 600; "
            "letter-spacing: 0.5px; padding: 2px 6px; "
            "background: rgba(255,255,255,0.04); border-radius: 3px;"
        )
        self._mic_status.setToolTip("마이크")
        btn_row.addWidget(self._mic_status)
        self._sys_status = QLabel("SYS")
        self._sys_status.setStyleSheet(
            "color: rgba(255,255,255,0.2); font-size: 9px; font-weight: 600; "
            "letter-spacing: 0.5px; padding: 2px 6px; "
            "background: rgba(255,255,255,0.04); border-radius: 3px;"
        )
        self._sys_status.setToolTip("PC 오디오")
        btn_row.addWidget(self._sys_status)

        ctrl_layout.addLayout(btn_row)
        layout.addWidget(self._controls)
        layout.addSpacing(28)

        # Content card with tabs (Notion-style)
        self._card = QWidget()
        self._card.setObjectName("contentCard")
        card_layout = QVBoxLayout(self._card)
        card_layout.setContentsMargins(0, 0, 0, 0)
        card_layout.setSpacing(0)

        # Tab bar — Notion underline style
        tab_bar = QWidget()
        tab_bar.setStyleSheet("background: transparent; border-bottom: 1px solid rgba(255,255,255,0.06);")
        tab_layout = QHBoxLayout(tab_bar)
        tab_layout.setContentsMargins(0, 0, 0, 0)
        tab_layout.setSpacing(0)

        TAB_STYLE_ACTIVE = """
            QPushButton {
                background: transparent; border: none;
                color: rgba(255,255,255,0.9); font-size: 13px; font-weight: 600;
                padding: 10px 16px 8px 16px;
                border-bottom: 2px solid rgba(255,255,255,0.8);
                font-family: 'Pretendard', 'Apple SD Gothic Neo', 'Malgun Gothic', sans-serif;
            }
        """
        TAB_STYLE_INACTIVE = """
            QPushButton {
                background: transparent; border: none;
                color: rgba(255,255,255,0.35); font-size: 13px; font-weight: 500;
                padding: 10px 16px 8px 16px;
                border-bottom: 2px solid transparent;
                font-family: 'Pretendard', 'Apple SD Gothic Neo', 'Malgun Gothic', sans-serif;
            }
            QPushButton:hover { color: rgba(255,255,255,0.6); }
        """
        self._tab_style_active = TAB_STYLE_ACTIVE
        self._tab_style_inactive = TAB_STYLE_INACTIVE

        self._tab_btns = []
        tab_defs = [
            ("받아쓰기", 0),
            ("요약", 1),
            ("메모", 2),
        ]
        for label, idx in tab_defs:
            btn = QPushButton(label)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setStyleSheet(TAB_STYLE_INACTIVE)
            btn.clicked.connect(lambda _, i=idx: self._switch_tab(i))
            self._tab_btns.append(btn)
            tab_layout.addWidget(btn)

        tab_layout.addStretch()

        # Language toggle
        self._lang_btn = QPushButton("KO")
        self._lang_btn.setToolTip("언어 전환")
        self._lang_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._lang_btn.setFixedSize(36, 22)
        self._lang_btn.setStyleSheet("""
            QPushButton {
                background: rgba(255,255,255,0.04); color: rgba(255,255,255,0.3);
                border: none; border-radius: 4px; font-size: 10px; font-weight: 600;
                letter-spacing: 0.5px;
            }
            QPushButton:hover { background: rgba(255,255,255,0.08); color: rgba(255,255,255,0.55); }
        """)
        self._lang_btn.clicked.connect(self._toggle_language)
        self._current_lang = "ko"
        tab_layout.addWidget(self._lang_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        card_layout.addWidget(tab_bar)

        # Stacked content
        self._stack = QStackedWidget()
        self._stack.setStyleSheet("background: transparent;")

        # Tab 0: Transcript
        transcript_page = QWidget()
        t_layout = QVBoxLayout(transcript_page)
        t_layout.setContentsMargins(0, 0, 0, 0)
        t_layout.setSpacing(0)

        # 글자 크기 선택 바
        from PyQt6.QtWidgets import QComboBox
        font_bar = QWidget()
        font_bar_layout = QHBoxLayout(font_bar)
        font_bar_layout.setContentsMargins(20, 6, 20, 4)
        font_bar_layout.setSpacing(8)
        font_bar_layout.addStretch()
        font_label = QLabel("글자 크기")
        font_label.setStyleSheet("color: rgba(255,255,255,0.4); font-size: 11px;")
        font_bar_layout.addWidget(font_label)
        self._font_size_combo = QComboBox()
        self._font_size_combo.addItems(["11", "12", "13", "14", "15", "16", "18", "20"])
        self._font_size_combo.setCurrentText("14")
        self._font_size_combo.setStyleSheet(
            "QComboBox { background: rgba(255,255,255,0.06); color: rgba(255,255,255,0.7); "
            "border: 1px solid rgba(255,255,255,0.1); border-radius: 4px; padding: 2px 8px; "
            "font-size: 11px; min-width: 50px; }"
            "QComboBox::drop-down { border: none; }"
            "QComboBox QAbstractItemView { background: #2b2b2b; color: rgba(255,255,255,0.8); "
            "selection-background-color: rgba(255,255,255,0.1); border: 1px solid rgba(255,255,255,0.1); }"
        )
        self._font_size_combo.currentTextChanged.connect(self._on_font_size_changed)
        font_bar_layout.addWidget(self._font_size_combo)
        t_layout.addWidget(font_bar)

        self._transcript_font_size = 14
        self._transcript = QTextEdit()
        self._transcript.setReadOnly(True)
        self._transcript.setStyleSheet(
            "QTextEdit { font-size: 14px; background: transparent; "
            "border: none; color: rgba(255,255,255,0.82); padding: 12px 24px; "
            "font-family: 'Pretendard', 'Apple SD Gothic Neo', 'Malgun Gothic', sans-serif; }"
        )
        self._transcript.setPlaceholderText("녹음을 시작하면 여기에 실시간으로 표시됩니다...")
        self._auto_scroll = True
        self._transcript.verticalScrollBar().valueChanged.connect(self._on_scroll_changed)
        t_layout.addWidget(self._transcript)

        # 상태 오버레이 배너 + 프로그레스 바
        from PyQt6.QtWidgets import QProgressBar
        self._progress_container = QWidget()
        self._progress_container.setStyleSheet("background: transparent;")
        pc_layout = QVBoxLayout(self._progress_container)
        pc_layout.setContentsMargins(24, 12, 24, 4)
        pc_layout.setSpacing(6)

        self._status_banner = QLabel("")
        self._status_banner.setAlignment(Qt.AlignmentFlag.AlignLeft)
        self._status_banner.setStyleSheet(
            "QLabel { color: rgba(255,255,255,0.75); font-size: 13px; font-weight: 500; "
            "font-family: 'Pretendard', 'Apple SD Gothic Neo', 'Malgun Gothic', sans-serif; }"
        )
        self._status_banner.setWordWrap(True)
        pc_layout.addWidget(self._status_banner)

        self._progress_bar = QProgressBar()
        self._progress_bar.setRange(0, 100)
        self._progress_bar.setValue(0)
        self._progress_bar.setTextVisible(True)
        self._progress_bar.setFormat("%p%")
        self._progress_bar.setFixedHeight(6)
        self._progress_bar.setStyleSheet(
            "QProgressBar { background: rgba(255,255,255,0.06); border: none; border-radius: 3px; }"
            "QProgressBar::chunk { background: qlineargradient(x1:0,y1:0,x2:1,y2:0,"
            "stop:0 #2383e2, stop:1 #34c759); border-radius: 3px; }"
        )
        pc_layout.addWidget(self._progress_bar)

        self._progress_step_label = QLabel("")
        self._progress_step_label.setAlignment(Qt.AlignmentFlag.AlignRight)
        self._progress_step_label.setStyleSheet(
            "QLabel { color: rgba(255,255,255,0.35); font-size: 11px; "
            "font-family: 'Pretendard', 'Apple SD Gothic Neo', 'Malgun Gothic', sans-serif; }"
        )
        pc_layout.addWidget(self._progress_step_label)

        self._progress_container.setVisible(False)
        t_layout.insertWidget(0, self._progress_container)

        self._stack.addWidget(transcript_page)

        # Tab 1: Summary
        summary_page = QWidget()
        s_layout = QVBoxLayout(summary_page)
        s_layout.setContentsMargins(24, 20, 24, 20)
        s_layout.setSpacing(14)

        # 상단 버튼 바
        sum_btn_row = QHBoxLayout()
        sum_btn_row.setSpacing(8)

        self._btn_auto_summary = QPushButton("즉시 요약")
        self._btn_auto_summary.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_auto_summary.setStyleSheet("""
            QPushButton {
                background: rgba(52,199,89,0.15); color: rgba(52,199,89,0.9);
                border: 1px solid rgba(52,199,89,0.25); border-radius: 6px;
                padding: 8px 18px; font-size: 12px; font-weight: 600;
                font-family: 'Pretendard', 'Apple SD Gothic Neo', 'Malgun Gothic', sans-serif;
            }
            QPushButton:hover { background: rgba(52,199,89,0.25); color: rgba(52,199,89,1.0); }
            QPushButton:disabled { background: rgba(255,255,255,0.03); color: rgba(255,255,255,0.15); border-color: rgba(255,255,255,0.05); }
        """)
        self._btn_auto_summary.setToolTip("받아쓰기를 즉시 분석하여 요약합니다 (로컬, 2-5초)")
        self._btn_auto_summary.clicked.connect(self._run_auto_summary)
        sum_btn_row.addWidget(self._btn_auto_summary)

        self._btn_copy_transcript = QPushButton("받아쓰기 복사")
        self._btn_copy_transcript.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_copy_transcript.setStyleSheet("""
            QPushButton {
                background: rgba(255,255,255,0.05); color: rgba(255,255,255,0.65);
                border: 1px solid rgba(255,255,255,0.08); border-radius: 6px;
                padding: 8px 16px; font-size: 12px; font-weight: 500;
                font-family: 'Pretendard', 'Apple SD Gothic Neo', 'Malgun Gothic', sans-serif;
            }
            QPushButton:hover { background: rgba(255,255,255,0.1); color: rgba(255,255,255,0.9); }
        """)
        self._btn_copy_transcript.setToolTip("받아쓰기 텍스트를 클립보드에 복사합니다.\nChatGPT, Claude 등에 붙여넣어 요약하세요.")
        self._btn_copy_transcript.clicked.connect(self._copy_transcript_to_clipboard)
        sum_btn_row.addWidget(self._btn_copy_transcript)

        self._btn_copy_with_prompt = QPushButton("AI 요약용 복사")
        self._btn_copy_with_prompt.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_copy_with_prompt.setStyleSheet("""
            QPushButton {
                background: rgba(35,131,226,0.12); color: rgba(35,131,226,0.85);
                border: 1px solid rgba(35,131,226,0.2); border-radius: 6px;
                padding: 8px 16px; font-size: 12px; font-weight: 500;
                font-family: 'Pretendard', 'Apple SD Gothic Neo', 'Malgun Gothic', sans-serif;
            }
            QPushButton:hover { background: rgba(35,131,226,0.2); color: #2383e2; }
        """)
        self._btn_copy_with_prompt.setToolTip("요약 프롬프트 + 받아쓰기를 함께 복사합니다.\nAI에 그대로 붙여넣으면 회의록이 생성됩니다.")
        self._btn_copy_with_prompt.clicked.connect(self._copy_with_prompt)
        sum_btn_row.addWidget(self._btn_copy_with_prompt)
        sum_btn_row.addStretch()
        s_layout.addLayout(sum_btn_row)

        sum_guide = QLabel(
            "즉시 요약: 로컬에서 2-5초 내 완료  |  AI 요약용 복사: ChatGPT/Claude에 붙여넣어 고품질 요약"
        )
        sum_guide.setStyleSheet(
            "color: rgba(255,255,255,0.22); font-size: 11px; "
            "font-family: 'Pretendard', 'Apple SD Gothic Neo', 'Malgun Gothic', sans-serif;"
        )
        sum_guide.setWordWrap(True)
        s_layout.addWidget(sum_guide)

        # Progress indicator
        self._progress_label = QLabel("")
        self._progress_label.setStyleSheet("color: rgba(255,255,255,0.3); font-size: 12px;")
        self._progress_label.setVisible(False)
        s_layout.addWidget(self._progress_label)

        self._summary_text = QTextEdit()
        self._summary_text.setReadOnly(False)
        self._summary_text.setStyleSheet(
            "QTextEdit { background: rgba(255,255,255,0.02); "
            "border: 1px solid rgba(255,255,255,0.05); "
            "border-radius: 8px; color: rgba(255,255,255,0.82); font-size: 14px; padding: 20px; "
            "font-family: 'Pretendard', 'Apple SD Gothic Neo', 'Malgun Gothic', sans-serif; }"
            "QTextEdit:focus { border: 1px solid rgba(55,135,195,0.3); }"
        )
        self._summary_text.setPlaceholderText(
            "AI 요약 결과를 여기에 붙여넣으세요...\n\n"
            "위 버튼으로 받아쓰기를 복사한 뒤\n"
            "ChatGPT / Claude에서 요약을 생성하세요."
        )
        self._summary_text.textChanged.connect(self._save_summary_text)
        s_layout.addWidget(self._summary_text, 3)

        self._stack.addWidget(summary_page)

        # Tab 2: Notes
        notes_page = QWidget()
        n_layout = QVBoxLayout(notes_page)
        n_layout.setContentsMargins(24, 20, 24, 20)
        self._notes_edit = QPlainTextEdit()
        self._notes_edit.setStyleSheet(
            "QPlainTextEdit { background: transparent; border: none; "
            "color: rgba(255,255,255,0.82); font-size: 14px; padding: 0; "
            "font-family: 'Pretendard', 'Apple SD Gothic Neo', 'Malgun Gothic', sans-serif; }"
        )
        self._notes_edit.setPlaceholderText("여기에 메모를 작성하세요...\n\n슬래시(/)로 블록을 추가할 수 있습니다.")
        self._notes_edit.textChanged.connect(self._save_notes)
        n_layout.addWidget(self._notes_edit)
        self._stack.addWidget(notes_page)

        card_layout.addWidget(self._stack, 1)
        layout.addWidget(self._card, 1)

        self._content_area.setWidget(container)
        outer.addWidget(self._content_area)

        self._switch_tab(0)
        self._set_enabled(False)

    def _switch_tab(self, idx):
        self._current_tab = idx
        self._stack.setCurrentIndex(idx)
        for i, btn in enumerate(self._tab_btns):
            if i == idx:
                btn.setStyleSheet(self._tab_style_active)
            else:
                btn.setStyleSheet(self._tab_style_inactive)

    def _save_notes(self):
        if self._mid is None:
            return
        try:
            self._db.update_meeting(self._mid, notes=self._notes_edit.toPlainText())
        except Exception:
            pass

    def load_meeting(self, meeting_id):
        old_mid = self._mid
        was_recording = self._recording
        recording_mid = getattr(self, '_active_recording_mid', None) or (old_mid if was_recording else None)

        # 녹음 중이면 현재 utterance를 캐시에 저장
        if old_mid is not None and old_mid != meeting_id and self._utterance_list:
            if not hasattr(self, '_utterance_cache'):
                self._utterance_cache = {}
            self._utterance_cache[old_mid] = list(self._utterance_list)

        # 녹음 중인 미팅 ID 추적
        if was_recording and old_mid is not None:
            self._active_recording_mid = old_mid

        self._mid = meeting_id
        m = self._db.get_meeting(meeting_id)
        if not m:
            return

        self._empty_state.setVisible(False)
        self._content_area.setVisible(True)

        self._title_edit.setText(m.get("title") or "")
        created = (m.get("created_at") or "")[:10]
        self._date_label.setText(created)

        state = m.get("state", "idle")

        # 녹음 중인 미팅 ID 판별
        is_viewing_recording = was_recording and recording_mid == meeting_id
        is_viewing_other = was_recording and recording_mid != meeting_id

        if is_viewing_recording:
            state = "recording"
            self._recording = True
        elif is_viewing_other:
            # STT 루프용 _recording은 유지하되 화면에는 이 미팅의 실제 상태 표시
            pass
        else:
            self._recording = state == "recording"

        # 다른 미팅을 보고 있으면 그 미팅의 DB 상태로 chip 표시
        if is_viewing_other:
            self._update_state_chip(state)
        else:
            self._update_state_chip(state)

        self._set_enabled(True)
        self._update_ui_state(is_viewing_other=is_viewing_other)

        cached = getattr(self, '_utterance_cache', {}).get(meeting_id)
        if cached and (state == "recording" or meeting_id == recording_mid):
            self._utterance_list = cached
            self._has_draft_block = any(item[-1] == "draft" for item in cached)
            self._rebuild_transcript()
        else:
            self._load_transcript()
        self._load_summary()

        try:
            notes = m.get("notes") or ""
            self._notes_edit.blockSignals(True)
            self._notes_edit.setPlainText(notes)
            self._notes_edit.blockSignals(False)
        except Exception:
            pass

    def _update_state_chip(self, state):
        chips = {
            "completed": ("완료", "rgba(255,255,255,0.5)", "rgba(255,255,255,0.04)"),
            "partial": ("부분 완료", "#e8a317", "rgba(232,163,23,0.08)"),
            "finalizing": ("처리 중", "rgba(255,255,255,0.4)", "rgba(255,255,255,0.04)"),
            "recording": ("녹음 중", "#c3423f", "rgba(195,66,63,0.1)"),
        }
        if state in chips:
            text, color, bg = chips[state]
            self._state_chip.setText(text)
            self._state_chip.setStyleSheet(
                f"color: {color}; background-color: {bg}; font-size: 12px; "
                f"font-weight: 500; padding: 2px 8px; border-radius: 3px;"
            )
            self._state_chip.setVisible(True)
        else:
            self._state_chip.setVisible(False)

    def _on_scroll_changed(self, value):
        sb = self._transcript.verticalScrollBar()
        if sb.maximum() == 0:
            return
        at_bottom = value >= sb.maximum() - 40
        if at_bottom:
            self._auto_scroll = True
        elif self._recording and not getattr(self, '_rebuilding', False):
            self._auto_scroll = False

    def _on_font_size_changed(self, size_text):
        try:
            self._transcript_font_size = int(size_text)
        except ValueError:
            self._transcript_font_size = 14
        self._transcript.setStyleSheet(
            f"QTextEdit {{ font-size: {self._transcript_font_size}px; background: transparent; "
            f"border: none; color: rgba(255,255,255,0.82); padding: 12px 24px; "
            f"font-family: 'Pretendard', 'Apple SD Gothic Neo', 'Malgun Gothic', sans-serif; }}"
        )
        self._rebuild_transcript()

    def _on_title_changed(self):
        if self._mid is None:
            return
        new_title = self._title_edit.text().strip()
        if new_title:
            self._db.update_meeting(self._mid, title=new_title)
            self.title_changed.emit(self._mid, new_title)
            self.meeting_state_changed.emit()

    def clear_panel(self):
        self._mid = None
        self._recording = False
        self._utterance_list = []
        self._has_draft_block = False
        self._transcript.clear()
        self._transcript.setPlaceholderText("녹음을 시작하면 여기에 실시간으로 표시됩니다...")
        self._title_edit.setText("")
        self._timer_label.setText("00:00")
        self._timer_label.setVisible(False)
        self._rec_dot.setVisible(False)
        self._waveform.set_active(False)
        self._blink_timer.stop()
        self._btn_record.setVisible(True)
        self._btn_pause.setVisible(False)
        self._btn_stop.setVisible(False)
        self._update_state_chip("idle")
        self._progress_label.setVisible(False)
        if hasattr(self, '_summary_text'):
            self._summary_text.clear()
        # 콘텐츠 숨기고 빈 화면 표시
        self._content_area.setVisible(False)
        self._empty_state.setVisible(True)

    def _set_enabled(self, enabled):
        self._btn_record.setEnabled(enabled)
        self._title_edit.setEnabled(enabled)

    def _update_ui_state(self, is_viewing_other=False):
        recording_mid = getattr(self, '_active_recording_mid', None)
        viewing_recording_meeting = (
            self._recording and not is_viewing_other
            and (recording_mid is None or recording_mid == self._mid)
        )

        if viewing_recording_meeting:
            self._btn_record.setVisible(False)
            self._btn_pause.setVisible(True)
            self._btn_stop.setVisible(True)
            self._rec_dot.setVisible(True)
            self._timer_label.setVisible(True)
            if self._paused:
                self._btn_pause.setText("▶")
                self._btn_pause.setToolTip("재개")
                self._waveform.set_active(False)
                self._blink_timer.stop()
            else:
                self._btn_pause.setText("⏸")
                self._btn_pause.setToolTip("일시정지")
                self._waveform.set_active(True)
                self._blink_timer.start(600)
            self._update_state_chip("recording")
        else:
            self._btn_record.setVisible(True)
            self._btn_pause.setVisible(False)
            self._btn_stop.setVisible(False)
            self._rec_dot.setVisible(False)
            self._timer_label.setVisible(False)
            self._waveform.set_active(False)
            self._blink_timer.stop()

    def _blink_rec(self):
        self._blink_state = not self._blink_state
        self._rec_dot.setVisible(self._blink_state)

    def _toggle_pause(self):
        if not self._recording:
            return
        if self._paused:
            self._paused = False
            self._rec_start = time.time() - self._pause_elapsed
            self._timer.start(1000)
            self._wave_timer.start(80)
            if self._recorder:
                try:
                    self._recorder.resume()
                except Exception:
                    pass
            self.status_message.emit("녹음 재개")
        else:
            self._paused = True
            self._pause_elapsed = time.time() - self._rec_start
            self._timer.stop()
            self._wave_timer.stop()
            if self._recorder:
                try:
                    self._recorder.pause()
                except Exception:
                    pass
            self.status_message.emit("일시정지")
        self._update_ui_state()

    def _start_recording(self):
        if self._mid is None:
            QMessageBox.warning(self, "녹음", "회의를 먼저 선택하세요.")
            return

        self._recording = True
        self._paused = False
        self._pause_elapsed = 0
        self._active_recording_mid = self._mid
        self._rec_start = time.time()
        self._timer.start(1000)
        self._wave_timer.start(80)
        self._update_ui_state()
        self.status_message.emit("오디오 장치 준비 중...")
        self._update_state_chip("recording")
        self._switch_tab(0)

        # DB 먼저 업데이트 → 사이드바 refresh가 올바른 state를 읽음
        self._db.update_meeting(self._mid, state="recording",
                                started_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        self.meeting_state_changed.emit()

        def _init_audio():
            try:
                from audio.recorder import DurableRecorder
                meeting_dir = Path.home() / ".meeting-recorder" / "audio" / str(self._mid)
                self._recorder = DurableRecorder(meeting_dir, db=self._db, meeting_id=self._mid)
                self._recorder.record_mic = True
                self._recorder.record_system = True
                self._recorder.start()
                self._signals.progress.emit("오디오 장치 준비 완료")
            except Exception as e:
                self._signals.error.emit(f"녹음 시작 실패: {e}")
                self._recording = False
                self._db.update_meeting(self._mid, state="idle")
                QTimer.singleShot(0, self._update_ui_state)
                return
            self._start_realtime_stt()

        threading.Thread(target=_init_audio, daemon=True).start()

    def _stop_recording(self):
        self._recording = False
        self._active_recording_mid = None
        self._timer.stop()
        self._wave_timer.stop()
        self._blink_timer.stop()
        self._update_ui_state()
        self._update_state_chip("finalizing")
        self.status_message.emit("녹음 종료 중...")
        # DB 먼저 업데이트 → 사이드바가 올바른 state 표시
        try:
            self._db.update_meeting(self._mid, state="finalizing")
        except Exception:
            pass
        self.meeting_state_changed.emit()
        self._signals.progress.emit("녹음 종료 — 최종 처리를 준비합니다")
        self._progress_label.setText("처리 중...")
        self._progress_label.setVisible(True)

        def _background_stop():
            for _ in range(50):
                if not getattr(self, '_stt_thread_alive', False):
                    break
                time.sleep(0.1)

            stt = self._realtime_stt
            # large-v3-turbo ≠ small → 재활용 안 함
            self._saved_stt_model = None
            self._realtime_stt = None
            if stt:
                try:
                    stt.stop()
                except Exception:
                    pass

            recorder = self._recorder
            self._recorder = None
            if recorder:
                try:
                    recorder.stop()
                except Exception:
                    import traceback
                    traceback.print_exc()
                try:
                    self._final_audio_paths = recorder.get_final_audio_paths()
                except Exception:
                    self._final_audio_paths = {}
                try:
                    self._db.update_meeting(
                        self._mid, state="finalizing",
                        ended_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        duration_sec=recorder.duration
                    )
                except Exception:
                    pass

        def _run_bg():
            try:
                _background_stop()
            except Exception:
                import traceback
                traceback.print_exc()
            finally:
                QTimer.singleShot(0, self._run_finalization)

        threading.Thread(target=_run_bg, daemon=True).start()

    def _update_timer(self):
        elapsed = int(time.time() - self._rec_start)
        h, r = divmod(elapsed, 3600)
        m, s = divmod(r, 60)
        self._timer_label.setText(f"{h:02d}:{m:02d}:{s:02d}")

    def _update_waveform(self):
        rec = self._recorder
        if rec and self._recording:
            try:
                audio = rec.get_recent_audio(0.1)
                if audio is not None and len(audio) > 0:
                    import numpy as np
                    level = float(np.sqrt(np.mean(audio ** 2)))
                    self._waveform.update_level(level)
                    return
            except Exception:
                pass
        self._waveform.update_level(0)

    def _start_realtime_stt(self):
        try:
            from stt.realtime_stt import RealtimeSTT
            from stt.dictionary import TermDictionary

            # 앱 시작 시 백그라운드 프리로드된 모델 재사용
            main_win = self.window()
            preloaded = getattr(main_win, '_preloaded_stt', None)
            _dbg(f"[REC] main_win type={type(main_win).__name__}, id={id(main_win)}, preloaded={preloaded is not None}, model={preloaded._model is not None if preloaded else 'N/A'}")
            if preloaded and preloaded._model is not None:
                self._realtime_stt = preloaded
                self._realtime_stt.language = self._current_lang
                main_win._preloaded_stt = None
                _dbg("[REC] reusing preloaded STT model")
            else:
                self._realtime_stt = RealtimeSTT(language=self._current_lang)

            try:
                self._stt_dictionary = TermDictionary()
                terms = self._stt_dictionary.get_all_terms()
                correct_words = set(terms.values())
                top_terms = sorted(correct_words, key=len, reverse=True)[:80]
                if top_terms:
                    self._realtime_stt.custom_terms = ", ".join(top_terms)
            except Exception:
                self._stt_dictionary = None
            self._speaker_id = None

            if self._realtime_stt._model is None:
                _dbg("[REC] preload START")
                self._signals.progress.emit("STT 모델 로딩 중... 잠시만 기다려주세요")
                self._realtime_stt.preload(
                    on_progress=lambda m: self._signals.progress.emit(m)
                )
            _dbg("[REC] preload DONE, starting stt_loop")
            self._signals.progress.emit("녹음 중 — 지금부터 받아쓰기를 시작합니다")
            self._stt_thread_alive = True

            def _stt_loop():
                _dbg("[STT] _stt_loop STARTED")
                import numpy as np, traceback, threading as _th
                from queue import Queue, Empty
                sr = 16000
                SILENCE_THRESHOLD = 0.005
                SILENCE_SEC = 0.6
                MAX_SEG = int(sr * 10)
                MIN_SEG = int(sr * 2.0)
                spk = ""
                col = "#9b9a97"

                correct_q = Queue()
                polish_q = Queue()
                transcribe_q = Queue()

                from stt.dictionary import KoreanPolisher
                _polisher = KoreanPolisher()
                _recent_texts = []

                # === T1: 오디오 수집 + 세그먼트 분할 (절대 블로킹 없음) ===
                def _capture_and_segment():
                    buf = np.array([], dtype=np.float32)
                    seg_start = 0.0

                    def _tail_sil(audio):
                        if len(audio) < sr // 10:
                            return 0.0
                        w = int(sr * 0.08)
                        c = 0
                        p = len(audio) - w
                        while p >= 0:
                            if float(np.sqrt(np.mean(audio[p:p+w] ** 2))) < SILENCE_THRESHOLD:
                                c += w; p -= w
                            else:
                                break
                        return c / sr

                    _dbg("[T1] capture loop started")
                    _chunk_count = 0
                    while self._recording:
                        time.sleep(0.02)
                        if self._paused:
                            continue
                        rec = self._recorder
                        if rec is None:
                            continue
                        try:
                            chunk = rec.get_recent_chunk()
                        except Exception:
                            continue
                        if chunk is None or len(chunk) == 0:
                            continue
                        _chunk_count += 1
                        if _chunk_count <= 3 or _chunk_count % 50 == 0:
                            _dbg(f"[T1] chunk#{_chunk_count} len={len(chunk)} max={np.max(np.abs(chunk)):.4f}")

                        elapsed = time.time() - self._rec_start
                        buf = np.concatenate([buf, chunk])
                        buf_sec = len(buf) / sr

                        if seg_start == 0.0 and buf_sec > 0:
                            seg_start = max(0, elapsed - buf_sec)

                        if buf_sec < 1.0:
                            continue

                        tail = _tail_sil(buf)
                        is_sil = tail >= SILENCE_SEC and buf_sec >= 1.0
                        should_break = buf_sec >= 5.0

                        if is_sil or should_break:
                            _dbg(f"[SEG] {buf_sec:.1f}s → transcribe queue")
                            transcribe_q.put((buf.copy(), seg_start))
                            buf = np.array([], dtype=np.float32)
                            seg_start = elapsed
                        elif buf_sec >= 3.0 and int(buf_sec) % 2 == 0:
                            # 녹음 중 표시 — 아직 무음이 안 왔으면 "듣는 중..." 표시
                            self._signals.realtime_text.emit("...", seg_start, "draft", spk, col)

                    # 종료 — 남은 버퍼
                    if len(buf) > MIN_SEG:
                        transcribe_q.put((buf.copy(), seg_start))

                # === T2: 싱글 모델 전사 (large-v3-turbo, CPU 전체 사용) ===
                def _transcriber():
                    while self._recording or not transcribe_q.empty():
                        try:
                            audio, seg_start_t = transcribe_q.get(timeout=0.5)
                        except Empty:
                            continue
                        try:
                            stt = self._realtime_stt
                            if stt is None:
                                _dbg("[T2] stt is None, skip")
                                continue
                            if len(audio) > MAX_SEG:
                                audio = audio[-MAX_SEG:]
                            _dbg(f"[T2] start transcribe {len(audio)/sr:.1f}s audio")
                            t0 = time.time()
                            text, _ = stt.transcribe_chunk(audio, dictionary=self._stt_dictionary, draft=False)
                            dt = time.time() - t0
                            _dbg(f"[T2] done in {dt:.1f}s → '{text[:60] if text else '(empty)'}'")
                            if not text or not text.strip():
                                continue
                            text = text.strip().replace('�', '').replace('\xef\xbf\xbd', '')
                            if not text or len(text) < 2:
                                continue
                            if MeetingPanel._is_hallucination(text):
                                text = MeetingPanel._clean_hallucination(text)
                                if not text or len(text) < 3:
                                    continue
                            is_dup = False
                            for prev in _recent_texts[-5:]:
                                if MeetingPanel._is_dup_of(text, prev):
                                    is_dup = True
                                    break
                            if is_dup:
                                continue
                            _recent_texts.append(text)
                            if len(_recent_texts) > 20:
                                _recent_texts.pop(0)
                            self._signals.realtime_text.emit(text, seg_start_t, "finalized", spk, col)
                            correct_q.put((text, seg_start_t, spk, col))
                        except Exception:
                            traceback.print_exc()

                # === T3: 사전 교정 ===
                _corrected_ts = set()
                def _corrector():
                    while self._recording or not correct_q.empty():
                        try:
                            text, ts, s, c = correct_q.get(timeout=0.3)
                        except Empty:
                            continue
                        ts_key = f"{ts:.2f}" if isinstance(ts, float) else str(ts)
                        if ts_key in _corrected_ts:
                            continue
                        _corrected_ts.add(ts_key)
                        try:
                            dic = self._stt_dictionary
                            if dic:
                                corrected = dic.apply(text)
                                if corrected and corrected != text:
                                    self._signals.realtime_text.emit(corrected, ts, "polished", s, c)
                                    text = corrected
                            polish_q.put((text, ts, s, c))
                        except Exception:
                            pass

                # === T4: 한국어 보정 ===
                def _polisher_worker():
                    while self._recording or not polish_q.empty():
                        try:
                            text, ts, s, c = polish_q.get(timeout=0.3)
                        except Empty:
                            continue
                        try:
                            polished = _polisher.polish(text)
                            if polished and polished != text:
                                self._signals.realtime_text.emit(polished, ts, "polished", s, c)
                                text = polished
                            dic = self._stt_dictionary
                            if dic:
                                final = dic.apply(text)
                                if final and final != text:
                                    self._signals.realtime_text.emit(final, ts, "polished", s, c)
                        except Exception:
                            pass

                workers = []
                t = _th.Thread(target=_capture_and_segment, daemon=True); t.start(); workers.append(t)
                # 전사 워커 1개 — CPU 독점으로 최고 품질, 경합 방지
                t = _th.Thread(target=_transcriber, daemon=True); t.start(); workers.append(t)
                t = _th.Thread(target=_corrector, daemon=True); t.start(); workers.append(t)
                t = _th.Thread(target=_polisher_worker, daemon=True); t.start(); workers.append(t)

                try:
                    while self._recording:
                        time.sleep(0.1)
                    for w in workers:
                        w.join(timeout=15)

                finally:
                    self._stt_thread_alive = False

            threading.Thread(target=_stt_loop, daemon=True).start()
        except Exception:
            self._stt_thread_alive = False

    # --- 실시간 반복 감지 ---
    @staticmethod
    def _is_hallucination(text):
        """무한 반복 환각 감지 — 3회 이상 반복만"""
        if not text or len(text) < 15:
            return False
        import re as _re
        # "X, X, X" 패턴 (3회 이상)
        m = _re.search(r'(.{4,30}?)[,.\s·]+\1[,.\s·]+\1', text)
        if m:
            return True
        # 단어 블록 3회+ 반복
        words = text.split()
        if len(words) >= 9:
            for wlen in range(2, 8):
                for start in range(len(words) - wlen * 3):
                    chunk = words[start:start+wlen]
                    count = 1
                    pos = start + wlen
                    while pos + wlen <= len(words):
                        if words[pos:pos+wlen] == chunk:
                            count += 1
                            pos += wlen
                        else:
                            break
                    if count >= 3:
                        return True
        return False

    @staticmethod
    def _clean_hallucination(text):
        """반복 구절을 1회로 줄임"""
        import re as _re
        text = _re.sub(r'(.{4,30}?)(?:[,.\s·]+\1){2,}', r'\1', text)
        text = _re.sub(r'([^.!?]{8,60}[.!?])\s*\1(?:\s*\1)*', r'\1', text)
        text = _re.sub(r'[��]+', '', text)
        return text.strip()

    @staticmethod
    def _is_dup_of(new_text, existing_text):
        """두 텍스트가 완전히 같거나 한쪽이 다른쪽에 포함되면 중복"""
        if not new_text or not existing_text:
            return False
        import re as _re
        a = _re.sub(r'\s+', '', new_text)
        b = _re.sub(r'\s+', '', existing_text)
        if len(a) < 5 or len(b) < 5:
            return False
        # 완전 동일
        if a == b:
            return True
        # 한쪽이 다른쪽에 포함
        if a in b or b in a:
            return True
        # 90% 이상 문자 겹침만 중복 (기존 85%→90%로 완화)
        shorter = min(len(a), len(b))
        overlap = sum(1 for x, y in zip(a, b) if x == y)
        return overlap / shorter > 0.90

    def _on_realtime_text(self, text, elapsed, status, speaker, color):
        # 다른 미팅을 보고 있으면 녹음 중인 미팅의 캐시에만 저장
        rec_mid = getattr(self, '_active_recording_mid', None)
        if rec_mid and self._mid != rec_mid and status in ("draft", "finalized", "polished"):
            if not hasattr(self, '_utterance_cache'):
                self._utterance_cache = {}
            cache = self._utterance_cache.setdefault(rec_mid, [])
            h = int(elapsed) // 3600
            m_ = (int(elapsed) % 3600) // 60
            s_ = int(elapsed) % 60
            ts_ = f"{h:02d}:{m_:02d}:{s_:02d}"
            cache.append((ts_, speaker, text, status, color))
            return

        h = int(elapsed) // 3600
        m = (int(elapsed) % 3600) // 60
        s = int(elapsed) % 60
        ts = f"{h:02d}:{m:02d}:{s:02d}"

        if status == "rebuild":
            self._rebuild_transcript()
            return

        if not text or not text.strip():
            return

        text = text.strip()

        # "..." 드래프트 플레이스홀더는 저장하지 않음
        if text == "...":
            return

        # 반복 환각 감지 및 정리
        if self._is_hallucination(text):
            text = self._clean_hallucination(text)
            if not text or len(text) < 3:
                return

        # 직전 확정 항목과 완전 동일한 경우만 중복 처리 (실시간 중 누락 방지)
        if status in ("finalized", "polished") and self._utterance_list:
            for i in range(len(self._utterance_list) - 1, max(-1, len(self._utterance_list) - 3), -1):
                _, _, prev_text, prev_st, _ = self._utterance_list[i]
                if prev_st == "finalized":
                    import re as _re2
                    a = _re2.sub(r'\s+', '', text)
                    b = _re2.sub(r'\s+', '', prev_text)
                    if a == b:
                        return
                    if len(a) > 5 and len(b) > 5 and (a in b or b in a):
                        if len(text) > len(prev_text):
                            self._utterance_list[i] = (self._utterance_list[i][0], self._utterance_list[i][1], text, "finalized", self._utterance_list[i][4])
                            self._rebuild_transcript()
                        return

        if status == "draft":
            # draft는 같은 타임스탬프의 기존 draft만 업데이트, 없으면 새로 추가
            updated = False
            for i in range(len(self._utterance_list) - 1, max(-1, len(self._utterance_list) - 5), -1):
                item_ts, _, _, item_st, _ = self._utterance_list[i]
                if item_ts == ts and item_st == "draft":
                    if len(text) >= len(self._utterance_list[i][2]) * 0.5:
                        self._utterance_list[i] = (ts, speaker, text, "draft", color)
                    updated = True
                    break
            if not updated:
                self._utterance_list.append((ts, speaker, text, "draft", color))
                self._has_draft_block = True
        elif status == "polished":
            matched = False
            for i in range(len(self._utterance_list) - 1, max(-1, len(self._utterance_list) - 12), -1):
                item_ts, item_spk, item_text, item_st, item_color = self._utterance_list[i]
                if item_ts == ts and item_st == "finalized":
                    self._utterance_list[i] = (item_ts, item_spk, text, "finalized", item_color)
                    matched = True
                    break
            if not matched:
                return
        elif status == "merge":
            if self._utterance_list:
                # draft 제거 후 마지막 finalized에 병합
                while self._utterance_list and self._utterance_list[-1][3] == "draft":
                    self._utterance_list.pop()
                if self._utterance_list:
                    prev_ts, prev_spk, prev_text, prev_st, prev_color = self._utterance_list[-1]
                    if prev_st == "finalized":
                        merged = prev_text.rstrip() + " " + text.lstrip()
                        self._utterance_list[-1] = (prev_ts, prev_spk, merged, "finalized", prev_color)
                    else:
                        self._utterance_list.append((ts, speaker, text, "finalized", color))
                else:
                    self._utterance_list.append((ts, speaker, text, "finalized", color))
            else:
                self._utterance_list.append((ts, speaker, text, "finalized", color))
            self._has_draft_block = any(item[3] == "draft" for item in self._utterance_list[-3:]) if self._utterance_list else False
            if self._mid is not None:
                try:
                    self._db.add_utterance(self._mid, start_time=elapsed, end_time=elapsed + 1.0, original_text=text.strip())
                except Exception:
                    pass
        else:
            # finalized — 같은 타임스탬프의 draft를 찾아서 교체, 없으면 새 항목 추가
            replaced = False
            for i in range(len(self._utterance_list) - 1, max(-1, len(self._utterance_list) - 10), -1):
                item_ts, _, item_text, item_st, _ = self._utterance_list[i]
                if item_ts == ts and item_st == "draft":
                    final_text = text if len(text) >= len(item_text) * 0.5 else item_text
                    self._utterance_list[i] = (ts, speaker, final_text, "finalized", color)
                    replaced = True
                    break
            if not replaced:
                # 같은 ts의 draft가 없으면 새 항목으로 추가 (다른 세그먼트의 draft를 건드리지 않음)
                self._utterance_list.append((ts, speaker, text, "finalized", color))
            self._has_draft_block = any(item[3] == "draft" for item in self._utterance_list[-5:]) if self._utterance_list else False
            if self._mid is not None:
                try:
                    self._db.add_utterance(self._mid, start_time=elapsed, end_time=elapsed + 1.0, original_text=text.strip())
                except Exception:
                    pass

        self._rebuild_transcript()

    def _rebuild_transcript(self):
        if not self._utterance_list:
            return
        self._rebuilding = True
        sb = self._transcript.verticalScrollBar()
        old_value = sb.value()

        # 확정된 항목만 타임스탬프 순으로 정렬 (draft는 항상 마지막)
        finalized = [(i, item) for i, item in enumerate(self._utterance_list) if item[3] != "draft"]
        drafts = [item for item in self._utterance_list if item[3] == "draft"]
        finalized.sort(key=lambda x: x[1][0])  # ts 기준 정렬
        sorted_list = [item for _, item in finalized] + drafts
        self._utterance_list = sorted_list

        html_parts = [
            '<div style="font-family: Pretendard, Apple SD Gothic Neo, Malgun Gothic, sans-serif;">'
        ]
        for i, item in enumerate(self._utterance_list):
            if len(item) == 5:
                ts, speaker, text, status, color = item
            elif len(item) == 4:
                ts, speaker, text, status = item
                color = "#777"
            else:
                ts, text, status = item
                speaker = "참석자"
                color = "#777"

            if status == "draft":
                txt_color = "rgba(255,255,255,0.32)"
                font_style = "font-style: italic;"
            else:
                txt_color = "rgba(255,255,255,0.85)"
                font_style = ""

            fs = self._transcript_font_size
            html_parts.append(
                f'<div style="margin-top: {2 if i > 0 else 0}px; padding: 1px 0;">'
                f'<div style="color: {txt_color}; font-size: {fs}px; line-height: 1.35; {font_style}">{text}</div>'
                f'</div>'
            )
        html_parts.append('</div>')
        self._transcript.setHtml("".join(html_parts))

        if self._auto_scroll:
            sb.setValue(sb.maximum())
        else:
            sb.setValue(old_value)
        self._rebuilding = False

    def _run_finalization(self):
        self._progress_label.setText("최종 처리 중...")
        self._progress_label.setVisible(True)
        self.status_message.emit("최종 처리 중...")

        def _worker():
            import traceback
            meeting_dir = Path.home() / ".meeting-recorder" / "audio" / str(self._mid)
            audio_paths = getattr(self, '_final_audio_paths', {})
            audio_dir = audio_paths.get("mixed")
            audio_dir_path = Path(audio_dir).parent if audio_dir else meeting_dir

            stt_segments = []
            try:
                self._signals.progress.emit("⏳ 1/4 — 고품질 전체 재전사 준비 중...")

                # 오디오 파일 찾기
                mixed = audio_dir_path / "mixed.wav"
                if mixed.exists():
                    audio_file = str(mixed)
                else:
                    full_files = sorted(audio_dir_path.glob("*_full.wav"))
                    if full_files:
                        audio_file = str(full_files[0])
                    else:
                        wav_files = sorted(audio_dir_path.glob("*.wav"))
                        audio_file = str(wav_files[0]) if wav_files else None

                from stt.dictionary import TermDictionary
                try:
                    dictionary = TermDictionary()
                except Exception:
                    dictionary = None

                if audio_file:
                    # === 항상 전체 재전사 (실시간 base 결과 대체) ===
                    self._signals.progress.emit("⏳ 1/4 — 고품질 전체 재전사 시작...")
                    try:
                        self._db.clear_meeting_data(self._mid)
                    except Exception:
                        pass
                    from stt.precision_stt import PrecisionSTT
                    stt = PrecisionSTT()
                    saved_model = getattr(self, '_saved_stt_model', None)
                    if saved_model is not None:
                        stt._model = saved_model
                        self._saved_stt_model = None
                    stt_segments, _ = stt.transcribe(
                        audio_file, dictionary=dictionary,
                        on_progress=lambda m: self._signals.progress.emit(m),
                    )
            except Exception as e:
                traceback.print_exc()
                self._signals.progress.emit(f"전사 오류: {e}")

            speaker_segments = []
            skip_diarize = not stt_segments
            try:
                if skip_diarize:
                    self._signals.progress.emit("⏳ 2/4 — 화자 분리 건너뜀 (실시간 결과 활용)")
                    import time as _t; _t.sleep(0.2)
                else:
                    self._signals.progress.emit("⏳ 2/4 — 화자 분리 중...")
                from diarization.speaker import SpeakerDiarizer
                from stt.audio_loader import load_audio_file
                diarizer = SpeakerDiarizer()

                if not skip_diarize:
                    mic_path = sys_path = None
                    for name in ["mic_full.wav", "mic.wav"]:
                        p = audio_dir_path / name
                        if p.exists():
                            mic_path = p; break
                    for name in ["system_full.wav", "system.wav"]:
                        p = audio_dir_path / name
                        if p.exists():
                            sys_path = p; break

                    if mic_path:
                        try:
                            mic_audio = load_audio_file(str(mic_path))
                            speaker_segments.extend(diarizer.diarize(mic_audio, track_source="mic",
                                on_progress=lambda m: self._signals.progress.emit(m)))
                        except Exception:
                            traceback.print_exc()
                    if sys_path:
                        try:
                            sys_audio = load_audio_file(str(sys_path))
                            speaker_segments.extend(diarizer.diarize(sys_audio, track_source="system",
                                on_progress=lambda m: self._signals.progress.emit(m)))
                        except Exception:
                            traceback.print_exc()
                    if not speaker_segments:
                        mixed_f = audio_dir_path / "mixed.wav"
                        if mixed_f.exists():
                            try:
                                mixed_audio = load_audio_file(str(mixed_f))
                                speaker_segments = diarizer.diarize(mixed_audio, track_source="system",
                                    on_progress=lambda m: self._signals.progress.emit(m))
                            except Exception:
                                traceback.print_exc()
            except Exception as e:
                traceback.print_exc()

            if stt_segments:
                try:
                    from diarization.script_manager import ScriptManager
                    script_mgr = ScriptManager(self._db, self._mid)
                    script_mgr.build_script(stt_segments, speaker_segments if speaker_segments else None)
                except Exception:
                    traceback.print_exc()
                    from stt.precision_stt import PrecisionSTT as _P
                    _P.segments_to_utterances(stt_segments, self._mid, self._db)

            # 한국어 문법 교정 패스: DB에 저장된 utterance를 한 문장씩 교정
            try:
                self._signals.progress.emit("⏳ 3/4 — 맞춤법 및 내용 교정 중...")
                from stt.dictionary import TermDictionary, KoreanPolisher
                try:
                    td = TermDictionary()
                except Exception:
                    td = None
                polisher = KoreanPolisher()

                utterances = self._db.get_utterances(self._mid)
                total = len(utterances)
                corrected_count = 0
                deleted_count = 0

                # 1단계: 병렬 교정 (CPU-bound 작업을 배치로)
                from concurrent.futures import ThreadPoolExecutor, as_completed

                def _correct_one(u):
                    orig = u.get("original_text") or ""
                    if not orig.strip():
                        return (u["id"], None, "empty")
                    text = orig
                    text = self._clean_hallucination(text)
                    if td:
                        text = td.apply(text)
                    text = polisher.polish(text)
                    text = re.sub(r'\s+', ' ', text).strip()
                    if self._is_hallucination(text):
                        text = self._clean_hallucination(text)
                    clean = re.sub(r'[0-9.\s]', '', text)
                    if len(clean) < 3:
                        return (u["id"], None, "short")
                    return (u["id"], text, "ok" if text != orig else "same")

                self._signals.progress.emit(f"문법 교정 중... 0/{total}")
                results = []
                batch_size = 8
                with ThreadPoolExecutor(max_workers=4) as pool:
                    for batch_start in range(0, total, batch_size):
                        batch = utterances[batch_start:batch_start + batch_size]
                        futures = {pool.submit(_correct_one, u): u for u in batch}
                        for f in as_completed(futures):
                            results.append(f.result())
                        done = min(batch_start + batch_size, total)
                        self._signals.progress.emit(f"문법 교정 중... {done}/{total}")

                # 2단계: 중복 제거 + DB 업데이트 (순차, 순서 보장)
                id_to_result = {r[0]: r for r in results}
                seen_texts = []
                for u in utterances:
                    uid = u["id"]
                    if uid not in id_to_result:
                        continue
                    uid, text, status = id_to_result[uid]
                    if status in ("empty", "short"):
                        try:
                            self._db.delete_utterance(uid)
                            deleted_count += 1
                        except Exception:
                            pass
                        continue
                    text_key = re.sub(r'\s+', '', text)
                    is_dup = False
                    for seen in seen_texts[-20:]:
                        if len(text_key) < 5 or len(seen) < 5:
                            continue
                        if text_key == seen:
                            is_dup = True; break
                        if text_key in seen or seen in text_key:
                            is_dup = True; break
                        shorter = min(len(text_key), len(seen))
                        overlap = sum(1 for a, b in zip(text_key, seen) if a == b)
                        if overlap / shorter > 0.75:
                            is_dup = True; break
                    if is_dup:
                        try:
                            self._db.delete_utterance(uid)
                            deleted_count += 1
                        except Exception:
                            pass
                        continue
                    seen_texts.append(text_key)
                    if status == "ok":
                        try:
                            self._db.update_utterance(uid, corrected_text=text)
                            corrected_count += 1
                        except Exception:
                            pass

                msg_parts = []
                if corrected_count > 0:
                    msg_parts.append(f"{corrected_count}문장 교정")
                if deleted_count > 0:
                    msg_parts.append(f"{deleted_count}문장 제거(중복/조각)")
                if msg_parts:
                    self._signals.progress.emit(f"교정 완료: {', '.join(msg_parts)}")
            except Exception:
                traceback.print_exc()

            # 4/4: 교정 완료된 텍스트를 기반으로 요약 생성
            self._signals.progress.emit("⏳ 4/4 — 요약본을 생성하고 있습니다...")
            try:
                final_utterances = self._db.get_utterances(self._mid)
                speakers = {s["id"]: s for s in self._db.get_speakers(self._mid)}
                utt_list = []
                for u in final_utterances:
                    speaker = speakers.get(u.get("speaker_id"))
                    name = speaker.get("display_name") or speaker.get("label") or "참석자" if speaker else "참석자"
                    text = u.get("corrected_text") or u.get("original_text") or ""
                    if text.strip():
                        st = u.get("start_time", 0)
                        ts = f"{int(st)//3600:02d}:{(int(st)%3600)//60:02d}:{int(st)%60:02d}"
                        utt_list.append((ts, name, text, "finalized", "#9b9a97"))

                if utt_list:
                    from stt.summarizer import FastSummarizer
                    summarizer = FastSummarizer(num_workers=4)
                    result = summarizer.summarize(
                        utt_list,
                        on_progress=lambda m: self._signals.progress.emit(f"요약: {m}"),
                    )
                    import json as _json
                    self._db.add_summary(
                        self._mid, summary_type="auto",
                        content=_json.dumps(result, ensure_ascii=False),
                        evidence_ids="[]", version=1,
                    )
                    self._signals.progress.emit("요약 생성 완료")
            except Exception:
                traceback.print_exc()

            final_state = "completed" if stt_segments else "partial"
            self._db.update_meeting(self._mid, state=final_state)
            self._signals.finished.emit(final_state)

        threading.Thread(target=_worker, daemon=True).start()

    # 단계별 % 매핑 (각 단계가 차지하는 비율)
    _STEP_PERCENT = {
        "1/4": (0, 30, "받아쓰기 품질 검사 및 재전사"),
        "2/4": (30, 40, "화자 분리"),
        "3/4": (40, 75, "맞춤법 및 내용 교정"),
        "4/4": (75, 95, "요약본 생성"),
    }

    def _on_progress(self, msg):
        self.status_message.emit(msg)
        self._progress_label.setText(msg)

        import re as _re

        # 녹음 시작/녹음 중 — 프로그레스 바 숨김
        if "녹음 시작" in msg or "녹음 중" in msg:
            self._progress_container.setVisible(False)
            return

        # 단계별 프로그레스 바 처리
        step_match = None
        for key in self._STEP_PERCENT:
            if key in msg:
                step_match = key
                break

        if step_match:
            start_pct, end_pct, step_name = self._STEP_PERCENT[step_match]
            self._progress_bar.setValue(start_pct)
            self._status_banner.setText(msg.replace("⏳ ", ""))
            self._status_banner.setStyleSheet(
                "QLabel { color: rgba(255,255,255,0.75); font-size: 13px; font-weight: 500; "
                "font-family: 'Pretendard', 'Apple SD Gothic Neo', 'Malgun Gothic', sans-serif; }"
            )
            self._progress_step_label.setText(f"{step_name} · {start_pct}%")
            self._progress_container.setVisible(True)
            return

        # 문법 교정 중 N/M — 세부 진행률 계산
        m = _re.search(r'(\d+)/(\d+)', msg)
        if m and ("교정" in msg or "전사" in msg):
            cur, total = int(m.group(1)), int(m.group(2))
            if total > 0:
                # 현재 단계 찾기
                if "교정" in msg:
                    s, e, name = self._STEP_PERCENT["3/4"]
                elif "전사" in msg:
                    s, e, name = self._STEP_PERCENT["1/4"]
                else:
                    s, e, name = 0, 100, ""
                pct = s + int((cur / total) * (e - s))
                self._progress_bar.setValue(min(pct, e))
                self._progress_step_label.setText(f"{name} · {pct}%")
                self._status_banner.setText(msg.replace("⏳ ", ""))
                self._progress_container.setVisible(True)
            return

        # 완료 메시지
        if "교정 완료" in msg:
            self._progress_bar.setValue(85)
            self._status_banner.setText(msg)
            self._progress_step_label.setText("교정 완료 · 85%")
            return

        # 요약 진행 메시지
        if msg.startswith("요약:") or "요약 생성" in msg:
            pct = 90  # 요약 단계 85~95%
            self._progress_bar.setValue(pct)
            self._status_banner.setText(msg)
            self._progress_step_label.setText(f"요약본 생성 · {pct}%")
            self._progress_container.setVisible(True)
            return

        # 기타 주요 메시지
        if any(kw in msg for kw in ["모델 로딩", "로딩 중", "최종 처리", "처리 중", "녹음 종료"]):
            self._status_banner.setText(msg)
            self._progress_container.setVisible(True)

    def _on_finished(self, result):
        if isinstance(result, tuple):
            pass
        else:
            state = result if isinstance(result, str) else "completed"
            self._progress_label.setVisible(False)
            self._update_state_chip(state)
            # 프로그레스 바 100% + 완료 메시지
            self._progress_bar.setValue(100)
            self._progress_bar.setStyleSheet(
                "QProgressBar { background: rgba(255,255,255,0.06); border: none; border-radius: 3px; }"
                "QProgressBar::chunk { background: #34c759; border-radius: 3px; }"
            )
            self._status_banner.setText("✓ 회의 요약 정리가 완료되었어요 — 내용을 확인해주세요")
            self._status_banner.setStyleSheet(
                "QLabel { color: rgba(52,199,89,0.95); font-size: 14px; font-weight: 600; "
                "font-family: 'Pretendard', 'Apple SD Gothic Neo', 'Malgun Gothic', sans-serif; }"
            )
            self._progress_step_label.setText("완료 · 100%")
            self._progress_container.setVisible(True)
            QTimer.singleShot(6000, self._hide_progress)
            self.status_message.emit("✓ 완료 — 받아쓰기와 요약을 확인하세요")
            self._load_transcript()
            self._load_summary()
            self.meeting_state_changed.emit()

    def _hide_progress(self):
        self._progress_container.setVisible(False)
        self._progress_bar.setValue(0)
        self._progress_bar.setStyleSheet(
            "QProgressBar { background: rgba(255,255,255,0.06); border: none; border-radius: 3px; }"
            "QProgressBar::chunk { background: qlineargradient(x1:0,y1:0,x2:1,y2:0,"
            "stop:0 #2383e2, stop:1 #34c759); border-radius: 3px; }"
        )

    def _on_error(self, msg):
        self._progress_label.setVisible(False)
        self._update_state_chip("partial")
        self.status_message.emit(f"오류: {msg}")
        self.meeting_state_changed.emit()

    def _load_transcript(self):
        if self._mid is None:
            return
        self._transcript.clear()
        self._utterance_list = []
        self._has_draft_block = False
        try:
            utterances = self._db.get_utterances(self._mid)
            speakers = {s["id"]: s for s in self._db.get_speakers(self._mid)}
        except Exception:
            utterances = []
            speakers = {}

        if not utterances:
            self._transcript.setPlaceholderText("녹음을 시작하면 여기에 실시간으로 표시됩니다...")
            return

        for u in utterances:
            speaker = speakers.get(u.get("speaker_id"))
            name = speaker.get("display_name") or speaker.get("label") or "참석자" if speaker else "참석자"
            text = u.get("corrected_text") or u.get("original_text") or ""
            st = u.get("start_time", 0)
            ts = f"{int(st)//3600:02d}:{(int(st)%3600)//60:02d}:{int(st)%60:02d}"
            self._utterance_list.append((ts, name, text, "finalized", "#9b9a97"))

        self._rebuild_transcript()

    def _run_auto_summary(self):
        """즉시 요약 — 로컬 추출형 요약 (2-5초)."""
        if not self._utterance_list:
            self.status_message.emit("요약할 받아쓰기가 없습니다")
            return

        self._btn_auto_summary.setEnabled(False)
        self._btn_auto_summary.setText("요약 중...")
        self._progress_label.setText("요약 분석 중...")
        self._progress_label.setVisible(True)

        def _worker():
            try:
                from stt.summarizer import FastSummarizer
                summarizer = FastSummarizer(num_workers=4)
                result = summarizer.summarize(
                    self._utterance_list,
                    on_progress=lambda m: self._signals.progress.emit(m),
                )
                html = summarizer.to_html(result)
                text = summarizer.to_text(result)

                def _update_ui():
                    self._summary_text.blockSignals(True)
                    self._summary_text.setHtml(html)
                    self._summary_text.blockSignals(False)
                    self._btn_auto_summary.setEnabled(True)
                    self._btn_auto_summary.setText("즉시 요약")
                    self._progress_label.setVisible(False)
                    self.status_message.emit("요약 완료")
                    # DB에 저장
                    if self._mid is not None:
                        try:
                            import json
                            self._db.add_summary(
                                self._mid, summary_type="auto",
                                content=json.dumps(result, ensure_ascii=False),
                                evidence_ids="[]", version=1,
                            )
                        except Exception:
                            pass

                QTimer.singleShot(0, _update_ui)
            except Exception as e:
                import traceback
                traceback.print_exc()
                def _error():
                    self._btn_auto_summary.setEnabled(True)
                    self._btn_auto_summary.setText("즉시 요약")
                    self._progress_label.setVisible(False)
                    self.status_message.emit(f"요약 오류: {e}")
                QTimer.singleShot(0, _error)

        threading.Thread(target=_worker, daemon=True).start()

    def _copy_transcript_to_clipboard(self):
        """받아쓰기 텍스트를 클립보드에 복사."""
        from PyQt6.QtWidgets import QApplication
        lines = []
        for item in self._utterance_list:
            ts = item[0] if len(item) >= 1 else ""
            text = item[2] if len(item) >= 3 else ""
            if text and text.strip():
                lines.append(f"[{ts}] {text.strip()}")
        if not lines:
            self.status_message.emit("복사할 받아쓰기가 없습니다")
            return
        full = "\n".join(lines)
        QApplication.clipboard().setText(full)
        self.status_message.emit(f"받아쓰기 {len(lines)}줄 복사됨 — AI에 붙여넣어 요약하세요")

    def _copy_with_prompt(self):
        """요약 프롬프트 + 받아쓰기를 함께 복사."""
        from PyQt6.QtWidgets import QApplication
        lines = []
        for item in self._utterance_list:
            ts = item[0] if len(item) >= 1 else ""
            text = item[2] if len(item) >= 3 else ""
            if text and text.strip():
                lines.append(f"[{ts}] {text.strip()}")
        if not lines:
            self.status_message.emit("복사할 받아쓰기가 없습니다")
            return
        prompt = (
            "아래는 회의 녹음의 받아쓰기(전사) 결과입니다.\n"
            "다음 형식으로 회의록을 작성해주세요:\n\n"
            "## 회의 요약\n"
            "- 핵심 내용 2-3문장\n\n"
            "## 주요 논의사항\n"
            "- 각 안건별 논의 내용\n\n"
            "## 결정사항\n"
            "- 확정된 사항들\n\n"
            "## 액션 아이템\n"
            "- [ ] 할 일 (담당자, 기한)\n\n"
            "## 미결 사항\n"
            "- 추가 논의 필요한 사항\n\n"
            "규칙:\n"
            "- 전사에 명시된 내용만 쓸 것\n"
            "- 담당자나 기한이 언급되지 않았으면 '미정'으로 쓸 것\n"
            "- 명백한 음성 인식 오류만 고치고, 내용을 추가·삭제하지 말 것\n"
            "- 한국어로 작성하되 고유명사/전문용어는 원문 유지\n\n"
            "---\n\n"
        )
        full = prompt + "\n".join(lines)
        QApplication.clipboard().setText(full)
        self.status_message.emit(f"프롬프트 + 받아쓰기 {len(lines)}줄 복사됨 — AI에 붙여넣으세요")

    def _save_summary_text(self):
        """요약 텍스트 변경 시 디바운스 저장."""
        if self._mid is None:
            return
        if not hasattr(self, '_summary_save_timer'):
            self._summary_save_timer = QTimer()
            self._summary_save_timer.setSingleShot(True)
            self._summary_save_timer.timeout.connect(self._do_save_summary)
        self._summary_save_timer.start(1000)

    def _do_save_summary(self):
        if self._mid is None:
            return
        text = self._summary_text.toPlainText().strip()
        if not text:
            return
        try:
            self._db.add_summary(
                self._mid, summary_type="user",
                content=text, evidence_ids="[]", version=1,
            )
        except Exception:
            pass

    def _load_summary(self):
        if self._mid is None:
            return
        self._summary_text.blockSignals(True)
        self._summary_text.clear()

        # 먼저 user 타입 요약 (직접 붙여넣기한 것)
        try:
            summary = self._db.get_latest_summary(self._mid, "user")
            if summary:
                self._summary_text.setText(summary.get("content", ""))
                self._summary_text.blockSignals(False)
                return
        except Exception:
            pass

        # 그 다음 auto/final/realtime
        try:
            summary = self._db.get_latest_summary(self._mid, "auto")
            if summary is None:
                summary = self._db.get_latest_summary(self._mid, "final")
            if summary is None:
                summary = self._db.get_latest_summary(self._mid, "realtime")
        except Exception:
            summary = None

        if summary is None:
            self._summary_text.blockSignals(False)
            return

        try:
            content = summary.get("content", "")
            data = json.loads(content) if isinstance(content, str) else content
            if isinstance(data, dict):
                self._summary_text.setHtml(self._summary_to_html(data))
            else:
                self._summary_text.setText(str(content))
        except (json.JSONDecodeError, TypeError):
            self._summary_text.setText(str(summary.get("content", "")))
        self._summary_text.blockSignals(False)

    def _summary_to_html(self, data):
        p = []
        font = "font-family: Pretendard, Apple SD Gothic Neo, Malgun Gothic, sans-serif;"

        topics = data.get("topics", data.get("agenda_items", []))
        if topics:
            p.append(f"<p style='{font} font-weight:600; color:rgba(255,255,255,0.9); font-size:15px; margin-bottom:8px;'>주요 논의사항</p>")
            p.append(f"<ul style='{font} color:rgba(255,255,255,0.75); margin:0 0 12px 0; padding-left:18px;'>")
            for t in topics:
                topic = t.get("topic", t.get("title", ""))
                p.append(f"<li style='margin-bottom:4px; font-size:14px;'>{topic}</li>")
            p.append("</ul>")

        decisions = data.get("decisions", [])
        if decisions:
            p.append(f"<p style='{font} font-weight:600; color:rgba(255,255,255,0.9); font-size:15px; margin-top:16px; margin-bottom:8px;'>결정사항</p>")
            p.append(f"<ul style='{font} color:rgba(255,255,255,0.75); margin:0 0 12px 0; padding-left:18px;'>")
            for d in decisions:
                p.append(f"<li style='font-size:14px;'>{d.get('decision', '')}</li>")
            p.append("</ul>")

        actions = data.get("action_items", [])
        if actions:
            p.append(f"<p style='{font} font-weight:600; color:rgba(255,255,255,0.9); font-size:15px; margin-top:16px; margin-bottom:8px;'>후속 조치사항</p>")
            for a in actions:
                assignee = a.get("assignee") or ""
                task = a.get("task", "")
                prefix = f"<span style='font-weight:600;'>{assignee}</span> · " if assignee else ""
                p.append(f"<div style='{font} color:rgba(255,255,255,0.75); margin-left:12px; margin-bottom:6px; font-size:14px;'>☐ {prefix}{task}</div>")

        unresolved = data.get("unresolved", [])
        if unresolved:
            p.append(f"<p style='{font} font-weight:600; color:#e8a317; font-size:15px; margin-top:16px; margin-bottom:8px;'>미결 사항</p>")
            p.append(f"<ul style='{font} color:rgba(255,255,255,0.75); margin:0; padding-left:18px;'>")
            for u in unresolved:
                p.append(f"<li style='font-size:14px;'>{u.get('issue', '')}</li>")
            p.append("</ul>")

        return "".join(p)

    def _toggle_language(self):
        cycle = {"ko": ("ko+en", "KO+EN"), "ko+en": ("en", "EN"), "en": ("ko", "KO")}
        next_lang, label = cycle.get(self._current_lang, ("ko", "KO"))
        self._current_lang = next_lang
        self._lang_btn.setText(label)
        stt = self._realtime_stt
        if stt:
            stt.language = next_lang

    def is_recording(self):
        return self._recording
