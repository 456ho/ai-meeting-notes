"""내구성 있는 청크 기반 오디오 기록기.

5초 단위로 WAV 청크를 디스크에 플러시하고, 메타데이터를 DB에 기록한다.
비정상 종료 시 마지막 정상 청크까지 복원 가능.
"""

import hashlib
import time
import threading
import numpy as np
import scipy.io.wavfile as wavfile
from pathlib import Path


CHUNK_DURATION_SEC = 5
FLUSH_INTERVAL_SEC = 1


class ChunkWriter:
    def __init__(self, track_dir, source_name, sample_rate=16000, db=None, track_id=None):
        self._dir = Path(track_dir)
        self._dir.mkdir(parents=True, exist_ok=True)
        self._source = source_name
        self._sr = sample_rate
        self._db = db
        self._track_id = track_id

        self._buffer = []
        self._buffer_samples = 0
        self._chunk_index = 0
        self._total_samples = 0
        self._lock = threading.Lock()
        self._running = False
        self._flush_thread = None
        self._lost_ranges = []

    def start(self):
        self._running = True
        self._flush_thread = threading.Thread(target=self._flush_loop, daemon=True)
        self._flush_thread.start()

    def stop(self):
        self._running = False
        if self._flush_thread:
            self._flush_thread.join(timeout=10)
            self._flush_thread = None
        self._flush_remaining()

    @property
    def _buffered_samples(self):
        with self._lock:
            return self._buffer_samples

    def feed(self, audio_float32):
        """오디오 데이터를 버퍼에 추가. 녹음 콜백에서 호출."""
        with self._lock:
            self._buffer.append(audio_float32.copy())
            self._buffer_samples += len(audio_float32)

    def record_loss(self, start_time, end_time, reason="device_error"):
        with self._lock:
            self._lost_ranges.append({
                "start": start_time,
                "end": end_time,
                "reason": reason,
            })

    @property
    def duration(self):
        return self._total_samples / self._sr

    @property
    def lost_ranges(self):
        with self._lock:
            return list(self._lost_ranges)

    @property
    def chunk_count(self):
        return self._chunk_index

    def _flush_loop(self):
        chunk_samples = int(CHUNK_DURATION_SEC * self._sr)
        while self._running:
            time.sleep(FLUSH_INTERVAL_SEC)
            while self._running and self._buffered_samples >= chunk_samples:
                self._write_chunk(chunk_samples)

    def _flush_remaining(self):
        chunk_samples = int(CHUNK_DURATION_SEC * self._sr)
        with self._lock:
            if not self._buffer:
                return
            audio = np.concatenate(self._buffer)
            self._buffer.clear()
            self._buffer_samples = 0

        offset = 0
        while offset + chunk_samples <= len(audio):
            self._save_chunk(audio[offset:offset + chunk_samples])
            offset += chunk_samples
        if offset < len(audio):
            self._save_chunk(audio[offset:])

    def _write_chunk(self, target_samples):
        with self._lock:
            if not self._buffer:
                return
            audio = np.concatenate(self._buffer)
            if len(audio) < target_samples:
                return
            chunk = audio[:target_samples]
            remainder = audio[target_samples:]
            self._buffer.clear()
            if len(remainder) > 0:
                self._buffer.append(remainder)
                self._buffer_samples = len(remainder)
            else:
                self._buffer_samples = 0

        self._save_chunk(chunk)

    def _save_chunk(self, audio):
        start_time = self._total_samples / self._sr
        self._total_samples += len(audio)
        end_time = self._total_samples / self._sr

        filename = f"{self._source}_chunk_{self._chunk_index:06d}.wav"
        filepath = self._dir / filename

        audio_int16 = np.clip(audio * 32767, -32768, 32767).astype(np.int16)
        wavfile.write(str(filepath), self._sr, audio_int16)

        checksum = hashlib.md5(audio_int16.tobytes()).hexdigest()
        size_bytes = filepath.stat().st_size

        if self._db and self._track_id:
            try:
                self._db.add_chunk(
                    self._track_id,
                    self._chunk_index,
                    start_time,
                    str(filepath),
                    end_time=end_time,
                    size_bytes=size_bytes,
                    checksum=checksum,
                )
            except Exception:
                pass

        self._chunk_index += 1

    def recover_from_chunks(self):
        """기존 청크 파일에서 전체 오디오를 복원."""
        chunks = sorted(self._dir.glob(f"{self._source}_chunk_*.wav"))
        if not chunks:
            return None

        parts = []
        for chunk_path in chunks:
            try:
                sr, data = wavfile.read(str(chunk_path))
                if data.dtype == np.int16:
                    data = data.astype(np.float32) / 32768.0
                parts.append(data)
            except Exception:
                self.record_loss(
                    len(parts) * CHUNK_DURATION_SEC,
                    (len(parts) + 1) * CHUNK_DURATION_SEC,
                    "corrupted_chunk",
                )

        if not parts:
            return None
        return np.concatenate(parts)

    def merge_to_wav(self, output_path):
        """모든 청크를 하나의 WAV로 병합."""
        audio = self.recover_from_chunks()
        if audio is None:
            return False
        audio_int16 = np.clip(audio * 32767, -32768, 32767).astype(np.int16)
        wavfile.write(str(output_path), self._sr, audio_int16)
        return True
