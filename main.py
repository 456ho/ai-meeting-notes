import sys
import os
import tempfile
from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import Qt, QTimer, QThread, pyqtSignal
from PyQt6.QtGui import QFont, QIcon, QTextCursor
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSplitter,
    QStatusBar,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from audio_recorder import AudioRecorder
from config import load_config, save_config
from exporter import export_html
from summarizer import Summarizer
from transcriber import Transcriber

STYLE = """
QMainWindow, QDialog {
    background-color: #0f0f1a;
}
QWidget {
    color: #e2e8f0;
    font-family: 'Segoe UI', sans-serif;
}
QLabel {
    color: #e2e8f0;
}
QLabel#title {
    font-size: 20px;
    font-weight: bold;
    color: #f1f5f9;
}
QLabel#timer {
    font-size: 32px;
    font-weight: bold;
    font-family: 'Consolas', monospace;
    color: #c4b5fd;
}
QPushButton {
    background-color: #2d2d44;
    color: #e2e8f0;
    border: 1px solid #3d3d5c;
    border-radius: 8px;
    padding: 10px 20px;
    font-size: 14px;
    font-weight: 600;
}
QPushButton:hover {
    background-color: #3d3d5c;
}
QPushButton:disabled {
    background-color: #1e1e2e;
    color: #475569;
    border-color: #2d2d44;
}
QPushButton#record {
    background-color: #22c55e;
    color: #0f0f1a;
    border: none;
    min-width: 100px;
}
QPushButton#record:hover {
    background-color: #16a34a;
}
QPushButton#record:disabled {
    background-color: #1e3a2a;
    color: #475569;
}
QPushButton#stop {
    background-color: #ef4444;
    color: white;
    border: none;
    min-width: 100px;
}
QPushButton#stop:hover {
    background-color: #dc2626;
}
QPushButton#pause {
    background-color: #f59e0b;
    color: #0f0f1a;
    border: none;
    min-width: 100px;
}
QPushButton#pause:hover {
    background-color: #d97706;
}
QPushButton#export_btn {
    background-color: #7c3aed;
    color: white;
    border: none;
}
QPushButton#export_btn:hover {
    background-color: #6d28d9;
}
QComboBox {
    background-color: #1e1e2e;
    color: #e2e8f0;
    border: 1px solid #3d3d5c;
    border-radius: 6px;
    padding: 6px 10px;
    min-width: 250px;
}
QComboBox QAbstractItemView {
    background-color: #1e1e2e;
    color: #e2e8f0;
    selection-background-color: #7c3aed;
}
QTextEdit {
    background-color: #1e1e2e;
    color: #cbd5e1;
    border: 1px solid #2d2d44;
    border-radius: 8px;
    padding: 12px;
    font-size: 13px;
    line-height: 1.6;
}
QProgressBar {
    background-color: #1e1e2e;
    border: none;
    border-radius: 4px;
    height: 6px;
    text-align: center;
}
QProgressBar::chunk {
    background-color: #7c3aed;
    border-radius: 4px;
}
QLineEdit {
    background-color: #1e1e2e;
    color: #e2e8f0;
    border: 1px solid #3d3d5c;
    border-radius: 6px;
    padding: 8px 12px;
}
QStatusBar {
    background-color: #0f0f1a;
    color: #64748b;
    border-top: 1px solid #1e1e2e;
}
"""


class TranscribeWorker(QThread):
    progress = pyqtSignal(str)
    finished = pyqtSignal(list, dict)
    error = pyqtSignal(str)

    def __init__(self, audio_path, model_size, language):
        super().__init__()
        self.audio_path = audio_path
        self.model_size = model_size
        self.language = language

    def run(self):
        try:
            t = Transcriber(model_size=self.model_size, language=self.language)
            segments, info = t.transcribe(self.audio_path, on_progress=lambda m: self.progress.emit(m))
            self.finished.emit(segments, info)
        except Exception as e:
            self.error.emit(str(e))


class RealtimeTranscribeWorker(QThread):
    """녹음 중 실시간으로 오디오 청크를 전사."""
    text_chunk = pyqtSignal(str)

    def __init__(self, recorder, language=None):
        super().__init__()
        self.recorder = recorder
        self.language = language
        self._running = True
        self._transcriber = None

    def preload(self):
        """녹음 시작 전에 호출하여 모델을 미리 로드."""
        self._transcriber = Transcriber(model_size="base", language=self.language)
        self._transcriber._ensure_model()

    def run(self):
        import time as _time
        if self._transcriber is None:
            try:
                self._transcriber = Transcriber(model_size="base", language=self.language)
            except Exception:
                return
        tmp_dir = tempfile.mkdtemp(prefix="mr_rt_")

        chunk_idx = 0
        while self._running:
            for _ in range(50):
                if not self._running:
                    break
                _time.sleep(0.1)
            if not self._running:
                break
            if not self.recorder.is_recording:
                break
            if self.recorder.is_paused:
                continue

            try:
                chunk = self.recorder.get_recent_chunk()
            except Exception:
                continue
            if chunk is None or len(chunk) < self.recorder.sample_rate:
                continue

            chunk_path = os.path.join(tmp_dir, f"chunk_{chunk_idx}.wav")
            try:
                self.recorder.save_chunk_wav(chunk, chunk_path)
                segments, _ = self._transcriber.transcribe(chunk_path)
                text = " ".join(s["text"].strip() for s in segments if s["text"].strip())
                if text:
                    self.text_chunk.emit(text)
            except Exception:
                pass
            finally:
                try:
                    os.remove(chunk_path)
                except OSError:
                    pass
                chunk_idx += 1

        try:
            import shutil
            shutil.rmtree(tmp_dir, ignore_errors=True)
        except Exception:
            pass

    def stop(self):
        self._running = False


class SummarizeWorker(QThread):
    progress = pyqtSignal(str)
    finished = pyqtSignal(str)
    error = pyqtSignal(str)

    def __init__(self, transcript_text):
        super().__init__()
        self.transcript_text = transcript_text

    def run(self):
        try:
            s = Summarizer()
            result = s.summarize(self.transcript_text, on_progress=lambda m: self.progress.emit(m))
            self.finished.emit(result)
        except Exception as e:
            self.error.emit(str(e))


class LevelBar(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedHeight(8)
        self._level = 0.0

    def set_level(self, v):
        self._level = min(1.0, v * 10)
        self.update()

    def paintEvent(self, event):
        from PyQt6.QtGui import QPainter, QColor, QLinearGradient
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        h = self.height()
        p.setBrush(QColor("#1e1e2e"))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(0, 0, w, h, 4, 4)
        fill_w = int(w * self._level)
        if fill_w > 0:
            g = QLinearGradient(0, 0, fill_w, 0)
            g.setColorAt(0, QColor("#22c55e"))
            g.setColorAt(0.7, QColor("#f59e0b"))
            g.setColorAt(1, QColor("#ef4444"))
            p.setBrush(g)
            p.drawRoundedRect(0, 0, fill_w, h, 4, 4)
        p.end()


class SettingsDialog(QDialog):
    def __init__(self, config, parent=None):
        super().__init__(parent)
        self.setWindowTitle("설정")
        self.setFixedSize(500, 280)
        self.config = config.copy()

        layout = QFormLayout(self)
        layout.setSpacing(14)
        layout.setContentsMargins(24, 24, 24, 24)

        self.model_combo = QComboBox()
        models = ["tiny", "base", "small", "medium", "large-v3"]
        self.model_combo.addItems(models)
        current = self.config.get("whisper_model", "base")
        if current in models:
            self.model_combo.setCurrentText(current)
        layout.addRow("Whisper 모델:", self.model_combo)

        self.lang_combo = QComboBox()
        self.lang_combo.addItems(["ko", "en", "ja", "zh", "auto"])
        self.lang_combo.setCurrentText(self.config.get("language", "ko"))
        layout.addRow("언어:", self.lang_combo)

        self.output_dir_input = QLineEdit(self.config.get("output_dir", ""))
        layout.addRow("저장 경로:", self.output_dir_input)

        btn_row = QHBoxLayout()
        save_btn = QPushButton("저장")
        save_btn.setObjectName("export_btn")
        save_btn.clicked.connect(self._save)
        cancel_btn = QPushButton("취소")
        cancel_btn.clicked.connect(self.reject)
        btn_row.addStretch()
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(save_btn)
        layout.addRow(btn_row)

    def _save(self):
        self.config["whisper_model"] = self.model_combo.currentText()
        self.config["language"] = self.lang_combo.currentText()
        self.config["output_dir"] = self.output_dir_input.text().strip()
        self.accept()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Meeting Recorder")
        self.setMinimumSize(900, 700)

        self.config = load_config()
        self.recorder = AudioRecorder(sample_rate=self.config["sample_rate"])
        self.recorder.on_level = self._on_audio_level
        self._segments = []
        self._transcript_text = ""
        self._summary_text = ""
        self._last_wav = None
        self._duration = 0.0
        self._worker = None
        self._rt_worker = None

        self._build_ui()

        self.timer = QTimer()
        self.timer.timeout.connect(self._tick)

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(24, 20, 24, 16)
        root.setSpacing(16)

        # --- Header ---
        header = QHBoxLayout()
        title = QLabel("Meeting Recorder")
        title.setObjectName("title")
        header.addWidget(title)
        header.addStretch()

        self.settings_btn = QPushButton("설정")
        self.settings_btn.clicked.connect(self._open_settings)
        header.addWidget(self.settings_btn)
        root.addLayout(header)

        # --- Audio source toggles ---
        src_row = QHBoxLayout()
        self.mic_check = QCheckBox("마이크")
        self.mic_check.setChecked(True)
        self.mic_check.setStyleSheet("font-size:13px;")
        self.sys_check = QCheckBox("시스템 오디오 (PC 소리)")
        self.sys_check.setChecked(True)
        self.sys_check.setStyleSheet("font-size:13px;")
        src_row.addWidget(self.mic_check)
        src_row.addWidget(self.sys_check)
        src_row.addStretch()
        root.addLayout(src_row)

        self.device_info = QLabel("")
        self.device_info.setStyleSheet("color: #64748b; font-size: 12px;")
        root.addWidget(self.device_info)
        self._detect_devices()

        # --- Timer + Level ---
        timer_row = QHBoxLayout()
        timer_row.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.timer_label = QLabel("00:00:00")
        self.timer_label.setObjectName("timer")
        self.timer_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        timer_row.addWidget(self.timer_label)
        root.addLayout(timer_row)

        self.level_bar = LevelBar()
        root.addWidget(self.level_bar)

        # --- Controls ---
        ctrl = QHBoxLayout()
        ctrl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ctrl.setSpacing(12)

        self.record_btn = QPushButton("녹음 시작")
        self.record_btn.setObjectName("record")
        self.record_btn.clicked.connect(self._on_record)

        self.pause_btn = QPushButton("일시정지")
        self.pause_btn.setObjectName("pause")
        self.pause_btn.setEnabled(False)
        self.pause_btn.clicked.connect(self._on_pause)

        self.stop_btn = QPushButton("중지")
        self.stop_btn.setObjectName("stop")
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self._on_stop)

        ctrl.addWidget(self.record_btn)
        ctrl.addWidget(self.pause_btn)
        ctrl.addWidget(self.stop_btn)
        root.addLayout(ctrl)

        # --- Progress ---
        self.progress_label = QLabel("")
        self.progress_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.progress_label.setStyleSheet("color: #94a3b8; font-size: 13px;")
        root.addWidget(self.progress_label)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 0)
        self.progress_bar.hide()
        root.addWidget(self.progress_bar)

        # --- Transcript / Summary ---
        splitter = QSplitter(Qt.Orientation.Horizontal)

        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 4, 0)
        transcript_header = QHBoxLayout()
        transcript_header.addWidget(QLabel("녹취록"))
        self.rt_indicator = QLabel("● 실시간")
        self.rt_indicator.setStyleSheet("color: #22c55e; font-size: 12px; font-weight: bold;")
        self.rt_indicator.hide()
        transcript_header.addWidget(self.rt_indicator)
        transcript_header.addStretch()
        left_layout.addLayout(transcript_header)
        self.transcript_edit = QTextEdit()
        self.transcript_edit.setReadOnly(True)
        self.transcript_edit.setPlaceholderText("녹음을 시작하면 실시간으로 텍스트가 표시됩니다...")
        left_layout.addWidget(self.transcript_edit)
        splitter.addWidget(left)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(4, 0, 0, 0)
        right_layout.addWidget(QLabel("AI 요약"))
        self.summary_edit = QTextEdit()
        self.summary_edit.setReadOnly(True)
        self.summary_edit.setPlaceholderText("전사 완료 후 자동으로 요약합니다...")
        right_layout.addWidget(self.summary_edit)
        splitter.addWidget(right)

        splitter.setSizes([450, 450])
        root.addWidget(splitter, 1)

        # --- Bottom buttons ---
        bottom = QHBoxLayout()
        self.export_btn = QPushButton("HTML로 내보내기")
        self.export_btn.setObjectName("export_btn")
        self.export_btn.setEnabled(False)
        self.export_btn.clicked.connect(self._on_export)
        bottom.addStretch()
        bottom.addWidget(self.export_btn)
        root.addLayout(bottom)

        # --- Status bar ---
        self.status = QStatusBar()
        self.setStatusBar(self.status)
        self.status.showMessage("준비됨")

    def _detect_devices(self):
        try:
            devs = AudioRecorder.detect_devices()
            parts = []
            if devs.get("mic"):
                parts.append(f"마이크: {devs['mic']}")
            if devs.get("speaker"):
                parts.append(f"시스템: {devs['speaker']}")
            self.device_info.setText(" | ".join(parts) if parts else "오디오 장치를 찾을 수 없습니다")
        except Exception:
            self.device_info.setText("오디오 장치 감지 실패")

    def _on_record(self):
        self.recorder.record_mic = self.mic_check.isChecked()
        self.recorder.record_system = self.sys_check.isChecked()

        if not self.recorder.record_mic and not self.recorder.record_system:
            QMessageBox.warning(self, "녹음 오류", "마이크 또는 시스템 오디오 중 하나 이상을 선택하세요.")
            return

        try:
            self.recorder.start()
        except Exception as e:
            QMessageBox.critical(self, "녹음 오류", str(e))
            return

        self.record_btn.setEnabled(False)
        self.pause_btn.setEnabled(True)
        self.stop_btn.setEnabled(True)
        self.mic_check.setEnabled(False)
        self.sys_check.setEnabled(False)
        self.export_btn.setEnabled(False)
        self.transcript_edit.clear()
        self.summary_edit.clear()
        self.timer.start(100)
        self.status.showMessage("녹음 중...")

        self.rt_indicator.show()
        lang = self.config.get("language", "auto")
        self._rt_worker = RealtimeTranscribeWorker(
            self.recorder, language=None if lang == "auto" else lang
        )
        self._rt_worker.preload()
        self._rt_worker.text_chunk.connect(self._on_realtime_text)
        self._rt_worker.start()

    def _on_pause(self):
        if self.recorder.is_paused:
            self.recorder.resume()
            self.pause_btn.setText("일시정지")
            self.status.showMessage("녹음 중...")
        else:
            self.recorder.pause()
            self.pause_btn.setText("재개")
            self.status.showMessage("일시정지됨")

    def _on_realtime_text(self, text):
        self.transcript_edit.moveCursor(QTextCursor.MoveOperation.End)
        if self.transcript_edit.toPlainText():
            self.transcript_edit.insertPlainText(" ")
        self.transcript_edit.insertPlainText(text)
        self.transcript_edit.moveCursor(QTextCursor.MoveOperation.End)

    def _on_stop(self):
        self.recorder.stop()

        if self._rt_worker:
            self._rt_worker.stop()
            self._rt_worker.wait(8000)
            self._rt_worker = None
        self.rt_indicator.hide()
        self.timer.stop()
        self._duration = self.recorder.duration
        self._update_timer()

        self.record_btn.setEnabled(True)
        self.pause_btn.setEnabled(False)
        self.pause_btn.setText("일시정지")
        self.stop_btn.setEnabled(False)
        self.mic_check.setEnabled(True)
        self.sys_check.setEnabled(True)
        self.level_bar.set_level(0)

        output_dir = Path(self.config["output_dir"])
        output_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        wav_path = output_dir / f"meeting_{stamp}.wav"

        if not self.recorder.save_wav(str(wav_path)):
            self.status.showMessage("녹음 데이터 없음")
            return

        self._last_wav = wav_path
        self.status.showMessage(f"저장됨: {wav_path.name}")
        self._start_transcription(wav_path)

    def _start_transcription(self, wav_path):
        self.progress_bar.show()
        self.progress_label.setText("음성 인식 준비 중...")

        lang = self.config.get("language", "auto")
        self._worker = TranscribeWorker(
            str(wav_path),
            self.config.get("whisper_model", "large-v3"),
            None if lang == "auto" else lang,
        )
        self._worker.progress.connect(self._on_transcribe_progress)
        self._worker.finished.connect(self._on_transcribe_done)
        self._worker.error.connect(self._on_transcribe_error)
        self._worker.start()

    def _on_transcribe_progress(self, msg):
        self.progress_label.setText(msg)

    def _on_transcribe_done(self, segments, info):
        self._segments = segments
        self._transcript_text = Transcriber.segments_to_text(segments)
        self.transcript_edit.setPlainText(self._transcript_text)
        self.progress_bar.hide()
        self.progress_label.setText(f"전사 완료 — {len(segments)}개 세그먼트")
        self.status.showMessage("전사 완료")

        self._start_summary()

    def _on_transcribe_error(self, err):
        self.progress_bar.hide()
        self.progress_label.setText("")
        QMessageBox.warning(self, "전사 오류", f"음성 인식 중 오류:\n{err}")
        self.status.showMessage("전사 실패")

    def _start_summary(self):
        self.progress_bar.show()
        self.progress_label.setText("AI 요약 생성 중...")

        self._worker = SummarizeWorker(self._transcript_text)
        self._worker.progress.connect(self._on_transcribe_progress)
        self._worker.finished.connect(self._on_summary_done)
        self._worker.error.connect(self._on_summary_error)
        self._worker.start()

    def _on_summary_done(self, summary):
        self._summary_text = summary
        self.summary_edit.setPlainText(summary)
        self.progress_bar.hide()
        self.progress_label.setText("요약 완료!")
        self.export_btn.setEnabled(True)
        self.status.showMessage("완료 — HTML로 내보내기 가능")

    def _on_summary_error(self, err):
        self.progress_bar.hide()
        self.progress_label.setText("")
        QMessageBox.warning(self, "요약 오류", f"AI 요약 중 오류:\n{err}")
        self.export_btn.setEnabled(True)
        self.status.showMessage("요약 실패 — 녹취록만 내보내기 가능")

    def _on_export(self):
        default_name = f"회의록_{datetime.now().strftime('%Y%m%d_%H%M')}.html"
        path, _ = QFileDialog.getSaveFileName(
            self, "HTML로 내보내기", default_name, "HTML (*.html)"
        )
        if not path:
            return

        title = f"회의록 {datetime.now().strftime('%Y-%m-%d %H:%M')}"
        transcript = self._transcript_text or "(녹취록 없음)"
        summary = self._summary_text or "(요약 없음)"

        try:
            export_html(title, transcript, summary, self._duration, path)
            self.status.showMessage(f"내보내기 완료: {path}")
            import subprocess, sys as _sys
            if _sys.platform == "win32":
                os.startfile(path)
            elif _sys.platform == "darwin":
                subprocess.Popen(["open", path])
            else:
                subprocess.Popen(["xdg-open", path])
        except Exception as e:
            QMessageBox.warning(self, "내보내기 오류", str(e))

    def _on_audio_level(self, level):
        self.level_bar.set_level(level)

    def _tick(self):
        self._update_timer()

    def _update_timer(self):
        d = self.recorder.duration if self.recorder.is_recording else self._duration
        h = int(d // 3600)
        m = int((d % 3600) // 60)
        s = int(d % 60)
        self.timer_label.setText(f"{h:02d}:{m:02d}:{s:02d}")

    def _open_settings(self):
        dlg = SettingsDialog(self.config, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.config = dlg.config
            save_config(self.config)
            self.status.showMessage("설정 저장됨")


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)

    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
