"""별도 트랙 보존, 청크 기반 내구성 녹음기.

마이크와 시스템 오디오를 개별 트랙으로 저장하고,
ChunkWriter를 통해 주기적으로 디스크에 플러시한다.
비정상 종료 시 마지막 정상 청크까지 복원 가능.

오디오 백엔드 우선순위:
  1. pyaudiowpatch — Windows WASAPI 루프백 (시스템 오디오 캡처)
  2. pyaudio — 범용 PortAudio 바인딩 (마이크 녹음)
  3. 둘 다 없으면 start() 시 안내 메시지와 함께 RuntimeError
"""

import sys
import time
import threading
import numpy as np
import shutil
from pathlib import Path
from datetime import datetime

from audio.chunk_writer import ChunkWriter

_HAS_WPATCH = False
_HAS_PYAUDIO = False
pyaudio = None

try:
    import pyaudiowpatch as pyaudio
    _HAS_WPATCH = True
    _HAS_PYAUDIO = True
except ImportError:
    try:
        import pyaudio as pyaudio
        _HAS_PYAUDIO = True
    except ImportError:
        pass

SAMPLE_RATE = 16000


class DurableRecorder:
    def __init__(self, meeting_dir, db=None, meeting_id=None, sample_rate=SAMPLE_RATE):
        self._meeting_dir = Path(meeting_dir)
        self._meeting_dir.mkdir(parents=True, exist_ok=True)
        self._db = db
        self._meeting_id = meeting_id
        self._sr = sample_rate

        self.record_mic = True
        self.record_system = True
        self.on_level = None
        self.on_device_warning = None

        self._mic_writer = None
        self._sys_writer = None
        self._mic_track_id = None
        self._sys_track_id = None

        self._pa = None
        self._mic_stream = None
        self._sys_stream = None
        self._sys_thread = None
        self._sys_rate = None
        self._sys_channels = None

        self._is_recording = False
        self._is_paused = False
        self._start_time = None
        self._elapsed = 0.0
        self._lock = threading.Lock()

        self._recent_mic = []
        self._recent_sys = []
        self._recent_cursor_mic = 0
        self._recent_cursor_sys = 0
        from collections import deque
        self._stt_mic_queue = deque(maxlen=300)
        self._stt_sys_queue = deque(maxlen=300)

    @staticmethod
    def detect_devices():
        if not _HAS_PYAUDIO:
            return {"mic": None, "speaker": None}
        p = pyaudio.PyAudio()
        result = {"mic": None, "speaker": None}
        try:
            mic_info = p.get_default_input_device_info()
            result["mic"] = mic_info["name"]
        except Exception:
            pass
        if _HAS_WPATCH:
            try:
                for i in range(p.get_host_api_count()):
                    info = p.get_host_api_info_by_index(i)
                    if info["type"] == pyaudio.paWASAPI:
                        spk = p.get_device_info_by_index(info["defaultOutputDevice"])
                        result["speaker"] = spk["name"]
                        break
            except Exception:
                pass
        else:
            try:
                out_info = p.get_default_output_device_info()
                result["speaker"] = out_info["name"]
            except Exception:
                pass
        p.terminate()
        return result

    def _find_loopback_device(self, p):
        if not _HAS_WPATCH:
            return None
        for i in range(p.get_host_api_count()):
            info = p.get_host_api_info_by_index(i)
            if info["type"] == pyaudio.paWASAPI:
                default_spk = p.get_device_info_by_index(info["defaultOutputDevice"])
                if default_spk.get("isLoopbackDevice"):
                    return default_spk
                for lb in p.get_loopback_device_info_generator():
                    if lb["name"].startswith(default_spk["name"]):
                        return lb
                break
        return None

    @property
    def is_recording(self):
        return self._is_recording

    @property
    def is_paused(self):
        return self._is_paused

    @property
    def duration(self):
        if self._is_recording and not self._is_paused and self._start_time:
            return self._elapsed + (time.time() - self._start_time)
        return self._elapsed

    def _check_disk_space(self):
        try:
            usage = shutil.disk_usage(str(self._meeting_dir))
            free_mb = usage.free / (1024 * 1024)
            if free_mb < 100:
                if self.on_device_warning:
                    self.on_device_warning("disk_low", f"디스크 여유 공간 부족: {free_mb:.0f}MB")
                return False
        except Exception:
            pass
        return True

    def start(self):
        if not _HAS_PYAUDIO:
            raise RuntimeError(
                "오디오 녹음 라이브러리가 설치되지 않았습니다.\n"
                "pip install PyAudioWPatch  (Windows)\n"
                "pip install pyaudio        (Linux/macOS)"
            )
        if not self._check_disk_space():
            raise RuntimeError("디스크 공간이 부족합니다 (100MB 미만)")

        if self._db and self._meeting_id:
            if self.record_mic:
                self._mic_track_id = self._db.create_track(self._meeting_id, "mic", self._sr, 1)
            if self.record_system:
                self._sys_track_id = self._db.create_track(self._meeting_id, "system", self._sr, 1)

        if self.record_mic:
            mic_dir = self._meeting_dir / "mic"
            self._mic_writer = ChunkWriter(
                mic_dir, "mic", self._sr,
                db=self._db, track_id=self._mic_track_id,
            )

        if self.record_system:
            sys_dir = self._meeting_dir / "system"
            self._sys_writer = ChunkWriter(
                sys_dir, "system", self._sr,
                db=self._db, track_id=self._sys_track_id,
            )

        self._pa = pyaudio.PyAudio()
        streams_opened = 0

        # 마이크를 먼저 열어 녹음 즉시 시작
        if self.record_mic:
            try:
                self._mic_stream = self._pa.open(
                    format=pyaudio.paFloat32,
                    channels=1,
                    rate=self._sr,
                    input=True,
                    frames_per_buffer=1024,
                    stream_callback=self._mic_callback,
                )
                streams_opened += 1
            except Exception as e:
                if self.on_device_warning:
                    self.on_device_warning("mic_fail", f"마이크 시작 실패: {e}")

        # 시스템 오디오(WASAPI 루프백)는 별도 스레드에서 연결
        if self.record_system and _HAS_WPATCH:
            def _init_loopback():
                try:
                    lb_info = self._find_loopback_device(self._pa)
                    if lb_info:
                        self._sys_channels = lb_info["maxInputChannels"]
                        self._sys_rate = int(lb_info["defaultSampleRate"])
                        self._sys_stream = self._pa.open(
                            format=pyaudio.paFloat32,
                            channels=self._sys_channels,
                            rate=self._sys_rate,
                            input=True,
                            input_device_index=lb_info["index"],
                            frames_per_buffer=1024,
                        )
                        self._sys_thread = threading.Thread(target=self._sys_read_loop, daemon=True)
                        if self._is_recording:
                            self._sys_thread.start()
                    elif self.on_device_warning:
                        self.on_device_warning("no_loopback", "루프백 장치를 찾을 수 없습니다")
                except Exception as e:
                    if self.on_device_warning:
                        self.on_device_warning("sys_fail", f"시스템 오디오 시작 실패: {e}")
            threading.Thread(target=_init_loopback, daemon=True).start()
        elif self.record_system:
            if self.on_device_warning:
                self.on_device_warning("no_loopback", "루프백 장치를 찾을 수 없습니다 (pyaudiowpatch 필요)")

        if streams_opened == 0:
            self._pa.terminate()
            self._pa = None
            raise RuntimeError("녹음 가능한 오디오 장치를 찾을 수 없습니다.")

        self._is_recording = True
        self._is_paused = False
        self._start_time = time.time()
        self._recent_mic = []
        self._recent_sys = []
        self._recent_cursor_mic = 0
        self._recent_cursor_sys = 0
        self._stt_mic_queue.clear()
        self._stt_sys_queue.clear()

        if self._mic_writer:
            self._mic_writer.start()
        if self._sys_writer:
            self._sys_writer.start()
        if self._sys_thread and not self._sys_thread.is_alive():
            self._sys_thread.start()

    def _mic_callback(self, in_data, frame_count, time_info, status):
        if not self._is_recording:
            return (None, pyaudio.paComplete)
        if not self._is_paused:
            arr = np.frombuffer(in_data, dtype=np.float32)
            with self._lock:
                self._recent_mic.append(arr.copy())
                max_chunks = int(60 * self._sr / len(arr)) if len(arr) > 0 else 960
                if len(self._recent_mic) > max_chunks:
                    self._recent_mic = self._recent_mic[-max_chunks:]
                self._stt_mic_queue.append(arr.copy())
            if self._mic_writer:
                self._mic_writer.feed(arr)
            if self.on_level:
                self.on_level(float(np.sqrt(np.mean(arr ** 2))))
        return (None, pyaudio.paContinue)

    def _sys_read_loop(self):
        consecutive_errors = 0
        stream = self._sys_stream
        while self._is_recording and stream:
            if self._is_paused:
                time.sleep(0.01)
                continue
            try:
                if not self._is_recording:
                    break
                data = stream.read(1024, exception_on_overflow=False)
                if not self._is_recording:
                    break
                arr = np.frombuffer(data, dtype=np.float32)
                if self._sys_channels > 1:
                    arr = arr.reshape(-1, self._sys_channels).mean(axis=1)
                if self._sys_rate != self._sr:
                    from scipy.signal import resample
                    new_len = int(len(arr) * self._sr / self._sys_rate)
                    if new_len > 0:
                        arr = resample(arr, new_len).astype(np.float32)
                with self._lock:
                    self._recent_sys.append(arr)
                    max_chunks = int(60 * self._sr / max(len(arr), 1))
                    if len(self._recent_sys) > max_chunks:
                        self._recent_sys = self._recent_sys[-max_chunks:]
                    self._stt_sys_queue.append(arr)
                if self._sys_writer:
                    self._sys_writer.feed(arr)
                consecutive_errors = 0
            except Exception:
                if not self._is_recording:
                    break
                consecutive_errors += 1
                if consecutive_errors > 50:
                    break
                time.sleep(0.01)

    def pause(self):
        if self._is_recording and not self._is_paused:
            self._is_paused = True
            self._elapsed += time.time() - self._start_time

    def resume(self):
        if self._is_recording and self._is_paused:
            self._is_paused = False
            self._start_time = time.time()

    def stop(self):
        # 1. 플래그 먼저 — 모든 루프/콜백이 이걸 보고 종료 판단
        self._is_recording = False
        if not self._is_paused and self._start_time:
            self._elapsed += time.time() - self._start_time

        # 2. 스트림 stop_stream() — read() 블로킹을 즉시 깨움
        #    close()는 아직 안 함. stop만 하면 read()가 에러로 빠져나옴
        if self._mic_stream:
            try:
                self._mic_stream.stop_stream()
            except Exception:
                pass

        if self._sys_stream:
            try:
                self._sys_stream.stop_stream()
            except Exception:
                pass

        # 3. 스레드 join — stop_stream() 덕분에 read()가 즉시 에러 → 루프 break → 종료
        if self._sys_thread:
            self._sys_thread.join(timeout=3)
            self._sys_thread = None

        # 4. 스레드 완전 종료 후 스트림 close()
        if self._mic_stream:
            try:
                self._mic_stream.close()
            except Exception:
                pass
            self._mic_stream = None

        if self._sys_stream:
            try:
                self._sys_stream.close()
            except Exception:
                pass
            self._sys_stream = None

        # 5. ChunkWriter 종료
        if self._mic_writer:
            self._mic_writer.stop()
        if self._sys_writer:
            self._sys_writer.stop()

        if self._pa:
            self._pa.terminate()
            self._pa = None

        if self._db and self._meeting_id:
            self._db.update_meeting(
                self._meeting_id,
                duration_sec=self._elapsed,
                ended_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            )

    def get_recent_audio(self, seconds=1.0):
        """파형/실시간 STT용: 최근 N초 오디오를 혼합하여 반환."""
        samples_needed = int(self._sr * seconds)
        with self._lock:
            mic_flat = np.concatenate(self._recent_mic) if self._recent_mic else np.array([], dtype=np.float32)
            sys_flat = np.concatenate(self._recent_sys) if self._recent_sys else np.array([], dtype=np.float32)

        mic_tail = mic_flat[-samples_needed:] if len(mic_flat) > 0 else mic_flat
        sys_tail = sys_flat[-samples_needed:] if len(sys_flat) > 0 else sys_flat

        if len(mic_tail) == 0 and len(sys_tail) == 0:
            return None

        if len(mic_tail) > 0 and len(sys_tail) > 0:
            min_len = min(len(mic_tail), len(sys_tail))
            mixed = mic_tail[-min_len:] * 0.5 + sys_tail[-min_len:] * 0.5
        elif len(mic_tail) > 0:
            mixed = mic_tail
        else:
            mixed = sys_tail
        return mixed

    def get_recent_chunk(self):
        """실시간 전사용: 마지막 호출 이후의 새 오디오를 혼합하여 반환."""
        with self._lock:
            mic_chunks = list(self._stt_mic_queue)
            sys_chunks = list(self._stt_sys_queue)
            self._stt_mic_queue.clear()
            self._stt_sys_queue.clear()

        mic = np.concatenate(mic_chunks) if mic_chunks else np.array([], dtype=np.float32)
        sys_ = np.concatenate(sys_chunks) if sys_chunks else np.array([], dtype=np.float32)

        if len(mic) == 0 and len(sys_) == 0:
            return None

        if len(mic) > 0 and len(sys_) > 0:
            min_len = min(len(mic), len(sys_))
            mixed = mic[:min_len] + sys_[:min_len]
            peak = np.max(np.abs(mixed)) if len(mixed) > 0 else 0
            if peak > 1.0:
                mixed = mixed / peak
            longer = mic[min_len:] if len(mic) > min_len else sys_[min_len:]
            if len(longer) > 0:
                mixed = np.concatenate([mixed, longer])
        elif len(mic) > 0:
            mixed = mic
        else:
            mixed = sys_

        return mixed

    def get_final_audio_paths(self):
        """최종 전사용: 별도 트랙 WAV 파일 경로를 반환."""
        result = {}
        if self._mic_writer:
            path = self._meeting_dir / "mic_full.wav"
            if self._mic_writer.merge_to_wav(path):
                result["mic"] = str(path)
        if self._sys_writer:
            path = self._meeting_dir / "system_full.wav"
            if self._sys_writer.merge_to_wav(path):
                result["system"] = str(path)

        if "mic" in result and "system" in result:
            mixed_path = self._meeting_dir / "mixed.wav"
            self._mix_tracks(result["mic"], result["system"], str(mixed_path))
            result["mixed"] = str(mixed_path)
        elif "mic" in result:
            result["mixed"] = result["mic"]
        elif "system" in result:
            result["mixed"] = result["system"]

        return result

    def _mix_tracks(self, mic_path, sys_path, out_path):
        import scipy.io.wavfile as wavfile
        _, mic_data = wavfile.read(mic_path)
        _, sys_data = wavfile.read(sys_path)
        mic_f = mic_data.astype(np.float32) / 32768.0
        sys_f = sys_data.astype(np.float32) / 32768.0
        min_len = min(len(mic_f), len(sys_f))
        mixed = mic_f[:min_len] * 0.5 + sys_f[:min_len] * 0.5
        longer = mic_f[min_len:] if len(mic_f) > min_len else sys_f[min_len:]
        if len(longer) > 0:
            mixed = np.concatenate([mixed, longer * 0.5])
        mixed_int16 = np.clip(mixed * 32767, -32768, 32767).astype(np.int16)
        wavfile.write(out_path, self._sr, mixed_int16)

    def get_stats(self):
        """현재 녹음 통계."""
        stats = {
            "duration": self.duration,
            "is_recording": self._is_recording,
            "is_paused": self._is_paused,
        }
        if self._mic_writer:
            stats["mic_chunks"] = self._mic_writer.chunk_count
            stats["mic_duration"] = self._mic_writer.duration
            stats["mic_lost"] = self._mic_writer.lost_ranges
        if self._sys_writer:
            stats["sys_chunks"] = self._sys_writer.chunk_count
            stats["sys_duration"] = self._sys_writer.duration
            stats["sys_lost"] = self._sys_writer.lost_ranges
        return stats

    def save_chunk_wav(self, audio_data, filepath):
        """실시간 전사용 임시 청크 저장."""
        import scipy.io.wavfile as wavfile
        audio_int16 = np.clip(audio_data * 32767, -32768, 32767).astype(np.int16)
        path = Path(filepath)
        path.parent.mkdir(parents=True, exist_ok=True)
        wavfile.write(str(path), self._sr, audio_int16)

    @classmethod
    def recover_meeting(cls, meeting_dir):
        """크래시 후 복구: 기존 청크에서 트랙 복원."""
        meeting_dir = Path(meeting_dir)
        if not meeting_dir.exists():
            return None

        result = {}
        for source in ("mic", "system"):
            track_dir = meeting_dir / source
            if track_dir.exists():
                writer = ChunkWriter(track_dir, source, SAMPLE_RATE)
                audio = writer.recover_from_chunks()
                if audio is not None:
                    out_path = meeting_dir / f"{source}_recovered.wav"
                    writer.merge_to_wav(out_path)
                    result[source] = {
                        "path": str(out_path),
                        "duration": len(audio) / SAMPLE_RATE,
                        "chunks": writer.chunk_count,
                        "lost": writer.lost_ranges,
                    }

        return result if result else None
