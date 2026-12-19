import numpy as np
import scipy.io.wavfile as wavfile


def _load_audio(path, target_sr=16000):
    """WAV 파일을 float32 numpy 배열로 로드 (av 우회)."""
    sr, data = wavfile.read(str(path))
    if data.dtype == np.int16:
        data = data.astype(np.float32) / 32768.0
    elif data.dtype == np.int32:
        data = data.astype(np.float32) / 2147483648.0
    elif data.dtype != np.float32:
        data = data.astype(np.float32)

    if data.ndim > 1:
        data = data.mean(axis=1)

    if sr != target_sr:
        from scipy.signal import resample
        new_len = int(len(data) * target_sr / sr)
        data = resample(data, new_len).astype(np.float32)

    return data


class Transcriber:
    def __init__(self, model_size="large-v3", device="cpu", language=None):
        self.model_size = model_size
        self.device = device
        self.language = language
        self._model = None

    def _ensure_model(self, on_progress=None):
        if self._model is not None:
            return
        from faster_whisper import WhisperModel

        if on_progress:
            on_progress("Whisper 모델 로딩 중...")
        compute = "int8" if self.device == "cpu" else "float16"
        self._model = WhisperModel(self.model_size, device=self.device, compute_type=compute)
        if on_progress:
            on_progress("모델 준비 완료")

    def transcribe(self, audio_path, on_progress=None):
        self._ensure_model(on_progress)
        if on_progress:
            on_progress("음성 인식 중...")

        audio = _load_audio(audio_path)

        lang = self.language if self.language else None
        segments_iter, info = self._model.transcribe(
            audio,
            language=lang,
            beam_size=5,
            vad_filter=True,
            vad_parameters=dict(min_silence_duration_ms=300),
        )

        segments = []
        for seg in segments_iter:
            segments.append({"start": seg.start, "end": seg.end, "text": seg.text.strip()})
            if on_progress:
                on_progress(f"인식 중... {seg.end:.0f}초")

        return segments, {"language": info.language, "duration": info.duration}

    @staticmethod
    def segments_to_text(segments):
        lines = []
        for s in segments:
            m, sec = divmod(int(s["start"]), 60)
            lines.append(f"[{m:02d}:{sec:02d}] {s['text']}")
        return "\n".join(lines)
