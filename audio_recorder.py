import time
import threading
import numpy as np
import scipy.io.wavfile as wavfile
from pathlib import Path

try:
    import pyaudiowpatch as pyaudio
    _HAS_WPATCH = True
except ImportError:
    import pyaudio
    _HAS_WPATCH = False


class AudioRecorder:
    """마이크(콜백) + 시스템 오디오(블로킹 루프백) 동시 녹음.

    PyAudio 단일 인스턴스, 메인 스레드에서 초기화.
    """

    def __init__(self, sample_rate=16000):
        self.sample_rate = sample_rate
        self.is_recording = False
        self.is_paused = False
        self.record_mic = True
        self.record_system = True
        self.on_level = None

        self._mic_frames = []
        self._sys_frames = []
        self._lock = threading.Lock()
        self._start_time = None
        self._elapsed = 0.0
        self._chunk_cursor_mic = 0
        self._chunk_cursor_sys = 0
        self._pa = None
        self._mic_stream = None
        self._sys_stream = None
        self._sys_thread = None
        self._sys_rate = None
        self._sys_channels = None

    @staticmethod
    def detect_devices():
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

    def _mic_callback(self, in_data, frame_count, time_info, status):
        if not self.is_paused:
            arr = np.frombuffer(in_data, dtype=np.float32)
            with self._lock:
                self._mic_frames.append(arr.copy())
            if self.on_level:
                self.on_level(float(np.sqrt(np.mean(arr**2))))

        return (None, pyaudio.paContinue)

    def _sys_read_loop(self):
        while self.is_recording:
            if self.is_paused:
                time.sleep(0.01)
                continue
            try:
                data = self._sys_stream.read(1024, exception_on_overflow=False)
                arr = np.frombuffer(data, dtype=np.float32)
                if self._sys_channels > 1:
                    arr = arr.reshape(-1, self._sys_channels).mean(axis=1)
                if self._sys_rate != self.sample_rate:
                    from scipy.signal import resample
                    new_len = int(len(arr) * self.sample_rate / self._sys_rate)
                    if new_len > 0:
                        arr = resample(arr, new_len).astype(np.float32)
                with self._lock:
                    self._sys_frames.append(arr)
            except Exception:
                break

    def start(self):
        self._mic_frames = []
        self._sys_frames = []
        self._chunk_cursor_mic = 0
        self._chunk_cursor_sys = 0
        self._elapsed = 0.0

        self._pa = pyaudio.PyAudio()
        streams_opened = 0

        if self.record_mic:
            try:
                self._mic_stream = self._pa.open(
                    format=pyaudio.paFloat32,
                    channels=1,
                    rate=self.sample_rate,
                    input=True,
                    frames_per_buffer=1024,
                    stream_callback=self._mic_callback,
                )
                streams_opened += 1
            except Exception as e:
                print(f"마이크 시작 실패: {e}")

        if self.record_system:
            lb_info = self._find_loopback_device(self._pa)
            if lb_info:
                try:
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
                    self._sys_thread = threading.Thread(
                        target=self._sys_read_loop, daemon=True
                    )
                    streams_opened += 1
                except Exception as e:
                    print(f"시스템 오디오 시작 실패: {e}")
            else:
                print("루프백 장치를 찾을 수 없습니다")

        if streams_opened == 0:
            self._pa.terminate()
            self._pa = None
            raise RuntimeError("녹음 가능한 오디오 장치를 찾을 수 없습니다.")

        self.is_recording = True
        self.is_paused = False
        self._start_time = time.time()

        if self._sys_thread:
            self._sys_thread.start()

    def pause(self):
        if self.is_recording and not self.is_paused:
            self.is_paused = True
            self._elapsed += time.time() - self._start_time

    def resume(self):
        if self.is_recording and self.is_paused:
            self.is_paused = False
            self._start_time = time.time()

    def stop(self):
        self.is_recording = False
        if not self.is_paused and self._start_time:
            self._elapsed += time.time() - self._start_time

        if self._sys_thread:
            self._sys_thread.join(timeout=3)
            self._sys_thread = None

        if self._mic_stream:
            self._mic_stream.stop_stream()
            self._mic_stream.close()
            self._mic_stream = None

        if self._sys_stream:
            self._sys_stream.stop_stream()
            self._sys_stream.close()
            self._sys_stream = None

        if self._pa:
            self._pa.terminate()
            self._pa = None

    @property
    def duration(self):
        if self.is_recording and not self.is_paused and self._start_time:
            return self._elapsed + (time.time() - self._start_time)
        return self._elapsed

    def get_recent_chunk(self):
        with self._lock:
            mic_new = self._mic_frames[self._chunk_cursor_mic:]
            sys_new = self._sys_frames[self._chunk_cursor_sys:]
            self._chunk_cursor_mic = len(self._mic_frames)
            self._chunk_cursor_sys = len(self._sys_frames)

        mic = np.concatenate(mic_new) if mic_new else np.array([])
        sys_ = np.concatenate(sys_new) if sys_new else np.array([])

        if len(mic) == 0 and len(sys_) == 0:
            return None

        if len(mic) > 0 and len(sys_) > 0:
            min_len = min(len(mic), len(sys_))
            mixed = mic[:min_len] * 0.5 + sys_[:min_len] * 0.5
            longer = mic[min_len:] if len(mic) > min_len else sys_[min_len:]
            if len(longer) > 0:
                mixed = np.concatenate([mixed, longer * 0.5])
        elif len(mic) > 0:
            mixed = mic
        else:
            mixed = sys_

        return mixed

    def save_chunk_wav(self, audio_data, filepath):
        audio_int16 = np.clip(audio_data * 32767, -32768, 32767).astype(np.int16)
        path = Path(filepath)
        path.parent.mkdir(parents=True, exist_ok=True)
        wavfile.write(str(path), self.sample_rate, audio_int16)

    def save_wav(self, filepath):
        with self._lock:
            mic = np.concatenate(self._mic_frames) if self._mic_frames else np.array([])
            sys_ = np.concatenate(self._sys_frames) if self._sys_frames else np.array([])

        if len(mic) == 0 and len(sys_) == 0:
            return False

        if len(mic) > 0 and len(sys_) > 0:
            min_len = min(len(mic), len(sys_))
            mixed = mic[:min_len] * 0.5 + sys_[:min_len] * 0.5
            longer = mic[min_len:] if len(mic) > min_len else sys_[min_len:]
            if len(longer) > 0:
                mixed = np.concatenate([mixed, longer * 0.5])
        elif len(mic) > 0:
            mixed = mic
        else:
            mixed = sys_

        audio_int16 = np.clip(mixed * 32767, -32768, 32767).astype(np.int16)
        path = Path(filepath)
        path.parent.mkdir(parents=True, exist_ok=True)
        wavfile.write(str(path), self.sample_rate, audio_int16)
        return True
