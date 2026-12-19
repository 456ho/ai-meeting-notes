"""실시간 화자 식별 — SpeechBrain ECAPA-TDNN 임베딩 + 코사인 유사도 클러스터링.

최대 9명까지 구분. 새 목소리가 들리면 자동으로 화자 추가.
"""

import threading
import numpy as np

_lock = threading.Lock()
_encoder = None
_encoder_loading = False


def _get_encoder():
    global _encoder, _encoder_loading
    if _encoder is not None:
        return _encoder
    with _lock:
        if _encoder is not None:
            return _encoder
        if _encoder_loading:
            return None
        _encoder_loading = True
    try:
        import torch
        from speechbrain.inference.speaker import EncoderClassifier
        _encoder = EncoderClassifier.from_hparams(
            source="speechbrain/spkrec-ecapa-voxceleb",
            run_opts={"device": "cpu"},
        )
    except Exception as e:
        print(f"[SpeakerID] Model load failed: {e}")
        _encoder_loading = False
        return None
    _encoder_loading = False
    return _encoder


def _cosine_sim(a, b):
    dot = np.dot(a, b)
    na = np.linalg.norm(a)
    nb = np.linalg.norm(b)
    if na < 1e-9 or nb < 1e-9:
        return 0.0
    return float(dot / (na * nb))


SPEAKER_COLORS = [
    "#4FC3F7",  # 화자 1 — 하늘
    "#81C784",  # 화자 2 — 초록
    "#FFB74D",  # 화자 3 — 주황
    "#F06292",  # 화자 4 — 핑크
    "#BA68C8",  # 화자 5 — 보라
    "#4DB6AC",  # 화자 6 — 청록
    "#FF8A65",  # 화자 7 — 코랄
    "#AED581",  # 화자 8 — 연두
    "#FFD54F",  # 화자 9 — 금색
]


class SpeakerIdentifier:
    MAX_SPEAKERS = 9
    SIMILARITY_THRESHOLD = 0.72
    MIN_AUDIO_SEC = 0.8
    EMBED_HISTORY = 5

    def __init__(self):
        self._profiles = []  # list of {"label": str, "embeddings": list[np.ndarray], "color": str}
        self._lock = threading.Lock()
        self._encoder = None
        self._ready = False
        self._loading = False

    def warm_up(self):
        if self._ready or self._loading:
            return
        self._loading = True

        def _load():
            self._encoder = _get_encoder()
            self._ready = self._encoder is not None
            self._loading = False

        threading.Thread(target=_load, daemon=True).start()

    @property
    def ready(self):
        return self._ready

    @property
    def speaker_count(self):
        with self._lock:
            return len(self._profiles)

    def reset(self):
        with self._lock:
            self._profiles = []

    def identify(self, audio_float32, sr=16000):
        if not self._ready or self._encoder is None:
            return "참석자", "#9b9a97"

        if len(audio_float32) < int(sr * self.MIN_AUDIO_SEC):
            return self._last_or_default()

        emb = self._extract_embedding(audio_float32, sr)
        if emb is None:
            return self._last_or_default()

        with self._lock:
            best_idx = -1
            best_sim = 0.0

            for i, profile in enumerate(self._profiles):
                centroid = np.mean(profile["embeddings"], axis=0)
                sim = _cosine_sim(emb, centroid)
                if sim > best_sim:
                    best_sim = sim
                    best_idx = i

            if best_sim >= self.SIMILARITY_THRESHOLD and best_idx >= 0:
                profile = self._profiles[best_idx]
                if len(profile["embeddings"]) < self.EMBED_HISTORY:
                    profile["embeddings"].append(emb)
                else:
                    worst_idx = 0
                    worst_sim = 1.0
                    centroid = np.mean(profile["embeddings"], axis=0)
                    for j, e in enumerate(profile["embeddings"]):
                        s = _cosine_sim(e, centroid)
                        if s < worst_sim:
                            worst_sim = s
                            worst_idx = j
                    if _cosine_sim(emb, centroid) > worst_sim:
                        profile["embeddings"][worst_idx] = emb
                return profile["label"], profile["color"]

            if len(self._profiles) < self.MAX_SPEAKERS:
                idx = len(self._profiles)
                label = f"화자 {idx + 1}"
                color = SPEAKER_COLORS[idx % len(SPEAKER_COLORS)]
                self._profiles.append({
                    "label": label,
                    "embeddings": [emb],
                    "color": color,
                })
                return label, color

            if best_idx >= 0:
                profile = self._profiles[best_idx]
                return profile["label"], profile["color"]

            return "참석자", "#9b9a97"

    def rename_speaker(self, old_label, new_name):
        with self._lock:
            for profile in self._profiles:
                if profile["label"] == old_label:
                    profile["label"] = new_name
                    return True
        return False

    def get_speakers(self):
        with self._lock:
            return [(p["label"], p["color"]) for p in self._profiles]

    def _last_or_default(self):
        with self._lock:
            if self._profiles:
                p = self._profiles[-1]
                return p["label"], p["color"]
        return "참석자", "#9b9a97"

    def _extract_embedding(self, audio, sr):
        try:
            import torch
            if sr != 16000:
                import scipy.signal
                audio = scipy.signal.resample(audio, int(len(audio) * 16000 / sr))
            tensor = torch.tensor(audio, dtype=torch.float32).unsqueeze(0)
            with torch.no_grad():
                emb = self._encoder.encode_batch(tensor)
            return emb.squeeze().cpu().numpy()
        except Exception as e:
            print(f"[SpeakerID] Embedding failed: {e}")
            return None
