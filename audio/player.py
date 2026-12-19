"""오디오 재생 및 시간 탐색.

WAV 파일을 로드하고 특정 시간으로 탐색하여 재생할 수 있다.
PyQt6 QThread와 함께 사용하도록 설계.
"""

import numpy as np
import scipy.io.wavfile as wavfile
import threading
import time
from pathlib import Path


class AudioPlayer:
    def __init__(self):
        self._audio = None
        self._sr = None
        self._position = 0
        self._is_playing = False
        self._thread = None
        self._lock = threading.Lock()
        self.on_position = None
        self.on_finished = None

    def load(self, wav_path):
        path = Path(wav_path)
        if not path.exists():
            raise FileNotFoundError(f"파일을 찾을 수 없습니다: {wav_path}")
        sr, data = wavfile.read(str(path))
        if data.dtype == np.int16:
            data = data.astype(np.float32) / 32768.0
        elif data.dtype == np.int32:
            data = data.astype(np.float32) / 2147483648.0
        if data.ndim > 1:
            data = data.mean(axis=1)
        self._audio = data
        self._sr = sr
        self._position = 0

    @property
    def duration(self):
        if self._audio is None:
            return 0.0
        return len(self._audio) / self._sr

    @property
    def position(self):
        return self._position / self._sr if self._sr else 0.0

    @property
    def is_playing(self):
        return self._is_playing

    def seek(self, time_sec):
        if self._audio is None:
            return
        sample = int(time_sec * self._sr)
        sample = max(0, min(sample, len(self._audio) - 1))
        with self._lock:
            self._position = sample

    def play(self):
        if self._audio is None:
            return
        if self._is_playing:
            return

        self._is_playing = True
        self._thread = threading.Thread(target=self._play_loop, daemon=True)
        self._thread.start()

    def stop(self):
        self._is_playing = False
        if self._thread:
            self._thread.join(timeout=2)
            self._thread = None

    def _play_loop(self):
        p = None
        stream = None
        try:
            try:
                import pyaudiowpatch as pyaudio
            except ImportError:
                import pyaudio

            p = pyaudio.PyAudio()
            stream = p.open(
                format=pyaudio.paFloat32,
                channels=1,
                rate=self._sr,
                output=True,
                frames_per_buffer=1024,
            )

            while self._is_playing:
                with self._lock:
                    pos = self._position

                if pos >= len(self._audio):
                    break

                end = min(pos + 1024, len(self._audio))
                chunk = self._audio[pos:end]

                stream.write(chunk.tobytes())

                with self._lock:
                    self._position = end

                if self.on_position:
                    self.on_position(end / self._sr)

        except Exception as e:
            import traceback
            traceback.print_exc()
        finally:
            if stream:
                try:
                    stream.stop_stream()
                    stream.close()
                except Exception:
                    pass
            if p:
                try:
                    p.terminate()
                except Exception:
                    pass

            self._is_playing = False
            if self.on_finished:
                self.on_finished()
