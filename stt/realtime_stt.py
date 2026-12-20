"""실시간 STT: 녹음 중 오디오 청크를 빠르게 전사.

faster-whisper medium, beam_size=3, 한국어 고정, 환각 필터, 용어 사전 후처리.
모델은 녹음 시작 전에 메인 스레드에서 미리 로드하여 segfault 방지.
오디오 전처리: 볼륨 정규화 + 고주파 노이즈 제거.
"""

import numpy as np
import re
import tempfile
import scipy.io.wavfile as wavfile
from pathlib import Path

HALLUCINATION_PATTERNS = re.compile(
    r'(^[\s\.!?,;:·…\-—]+$'
    r'|MBC\s*뉴스|구독과\s*좋아요'
    r'|자막\s*제공|시청해\s*주셔서'
    r'|thank\s*you\s*for\s*watching'
    r'|please\s*subscribe'
    r'|이\s*시각\s*세계였습니다'
    r'|한국어\s*자막'
    r'|자막\s*:\s*'
    r'|영상이\s*도움이\s*되셨다면)',
    re.IGNORECASE
)

# Whisper 한국어 환각 단어 — 무의미하게 반복 삽입되는 패턴
WHISPER_KO_HALLUC_WORDS = re.compile(
    r'록이|지구에\s*그|타워\s*가립니다|타워\s*갑니다'
    r'|인공지능\s*협회|낙하채'
)

REPEAT_PATTERN_SHORT = re.compile(r'(.{2,15}?)\1{2,}')
REPEAT_PATTERN_LONG = re.compile(r'(.{8,60}?)\1{1,}')
REPEAT_PATTERN_COMMA = re.compile(r'([\w가-힣]{1,10}[,،、]\s*)\1{2,}')

PROMPT_LEAK_PHRASES = [
    "회의 녹취록", "받아쓰기", "녹취록을 받아",
    "meeting transcript", "accurate dictation",
    "한국어는 한글로", "영어는 영문으로",
]

CJK_NON_KOREAN = re.compile(r'[一-鿿぀-ゟ゠-ヿ]')


def _is_hallucination(text):
    if not text or len(text.strip()) < 2:
        return True
    if HALLUCINATION_PATTERNS.search(text):
        return True
    cjk_chars = len(CJK_NON_KOREAN.findall(text))
    total_chars = len(text.replace(" ", ""))
    if total_chars > 0 and cjk_chars / total_chars > 0.5:
        return True
    for phrase in PROMPT_LEAK_PHRASES:
        if phrase in text:
            return True
    return False


def _clean_repetition(text):
    """반복 구문 제거: '기술을 통해 기술을 통해 기술을 통해' → '기술을 통해'"""
    cleaned = REPEAT_PATTERN_COMMA.sub(r'\1', text)
    cleaned = REPEAT_PATTERN_LONG.sub(r'\1', cleaned)
    cleaned = REPEAT_PATTERN_SHORT.sub(r'\1', cleaned)
    # Whisper 한국어 환각 단어 제거
    cleaned = WHISPER_KO_HALLUC_WORDS.sub('', cleaned)
    cleaned = re.sub(r'\s{2,}', ' ', cleaned)
    if len(cleaned.strip()) < 3 and len(text) > 20:
        return ""
    return cleaned.strip()


def _preprocess_audio(audio_float32):
    """오디오 전처리: 볼륨 정규화 + DC 오프셋 제거."""
    if len(audio_float32) < 100:
        return audio_float32

    audio = audio_float32.copy()
    audio -= np.mean(audio)

    max_val = np.max(np.abs(audio))
    if max_val > 0.01:
        target_rms = 0.1
        current_rms = np.sqrt(np.mean(audio ** 2))
        if current_rms > 0.001:
            gain = min(target_rms / current_rms, 5.0)
            audio = audio * gain
            audio = np.clip(audio, -1.0, 1.0)

    return audio


class RealtimeSTT:
    def __init__(self, model_size="large-v3-turbo", device="cpu", language="ko"):
        self.model_size = model_size
        self.device = device
        self.language = language
        self.custom_terms = ""
        self._model = None
        self._fast_model = None
        self._accumulated_text = []
        self._cpu_threads = 4
        self._recent_context = []

    def stop(self):
        self._accumulated_text = []
        self._recent_context = []
        import gc
        m = self._model
        fm = self._fast_model
        self._model = None
        self._fast_model = None
        del m, fm
        gc.collect()

    def preload(self, on_progress=None):
        if self._model is not None:
            return
        from faster_whisper import WhisperModel
        import os
        cpus = os.cpu_count() or 4
        self._cpu_threads = cpus
        compute = "int8" if self.device == "cpu" else "float16"

        model_name = "large-v3-turbo"
        hf_repo = "Systran/faster-whisper-large-v3-turbo"

        # 모델 다운로드 여부 확인
        model_downloaded = False
        try:
            from huggingface_hub import scan_cache_dir
            cache_info = scan_cache_dir()
            model_downloaded = any(
                "large-v3-turbo" in str(r.repo_id) for r in cache_info.repos
            )
        except Exception:
            pass

        if not model_downloaded:
            if on_progress:
                on_progress("STT 모델 다운로드 준비 중... (최초 1회)")
            try:
                from huggingface_hub import snapshot_download, hf_hub_url
                from huggingface_hub.utils import tqdm as hf_tqdm
                import urllib.request
                import json as _json

                # 파일 목록 + 크기 조회
                api_url = f"https://huggingface.co/api/models/{hf_repo}"
                req = urllib.request.Request(api_url, headers={"User-Agent": "AIMeetingNotes"})
                with urllib.request.urlopen(req, timeout=10) as resp:
                    model_info = _json.loads(resp.read().decode("utf-8"))

                siblings = model_info.get("siblings", [])
                total_size = sum(s.get("size", 0) for s in siblings if s.get("size"))
                if total_size == 0:
                    total_size = 1_500_000_000

                if on_progress:
                    total_mb = total_size / (1024 * 1024)
                    on_progress(f"STT 모델 다운로드 중... 0% (0/{total_mb:.0f}MB)")

                downloaded_size = [0]
                last_pct = [0]

                _orig_urlretrieve = urllib.request.urlretrieve
                def _patched_urlretrieve(url, filename=None, reporthook=None, data=None):
                    def _hook(block_num, block_size, file_total):
                        downloaded_size[0] += block_size
                        pct = min(int(downloaded_size[0] / total_size * 100), 99)
                        if pct != last_pct[0] and on_progress:
                            dl_mb = downloaded_size[0] / (1024 * 1024)
                            total_mb = total_size / (1024 * 1024)
                            on_progress(f"STT 모델 다운로드 중... {pct}% ({dl_mb:.0f}/{total_mb:.0f}MB)")
                            last_pct[0] = pct
                        if reporthook:
                            reporthook(block_num, block_size, file_total)
                    return _orig_urlretrieve(url, filename, _hook, data)

                urllib.request.urlretrieve = _patched_urlretrieve
                try:
                    snapshot_download(hf_repo)
                finally:
                    urllib.request.urlretrieve = _orig_urlretrieve

                if on_progress:
                    on_progress("모델 다운로드 완료!")
            except Exception:
                if on_progress:
                    on_progress("다운로드 실패, 직접 로딩 시도...")

        if on_progress:
            on_progress("모델 로딩 0%")

        import threading, time
        _load_done = threading.Event()
        _load_result = [None]

        def _do_load():
            _load_result[0] = WhisperModel(
                model_name, device=self.device, compute_type=compute,
                cpu_threads=self._cpu_threads,
            )
            _load_done.set()

        t = threading.Thread(target=_do_load, daemon=True)
        t.start()

        # 로딩 시간 추정 (CPU: ~120초, 이전 로딩이 있으면 더 짧음)
        est_seconds = 120
        elapsed = 0
        while not _load_done.is_set():
            time.sleep(1)
            elapsed += 1
            pct = min(int(elapsed / est_seconds * 100), 99)
            if on_progress:
                on_progress(f"모델 로딩 {pct}%")

        self._model = _load_result[0]
        self._fast_model = self._model
        if on_progress:
            on_progress("모델 로딩 100%")

    def _build_prompt(self):
        """사전 용어 + 최근 컨텍스트로 initial_prompt 구성."""
        parts = []
        if self.custom_terms:
            parts.append(self.custom_terms)
        if self._recent_context:
            context = " ".join(self._recent_context[-3:])
            if len(context) > 200:
                context = context[-200:]
            parts.append(context)
        prompt = ". ".join(parts) if parts else None
        if prompt and len(prompt) > 400:
            prompt = prompt[-400:]
        return prompt

    def _transcribe_fast(self, model, audio, draft=False):
        lang = self.language
        if lang == "ko+en":
            lang = None

        audio = _preprocess_audio(audio)
        prompt = self._build_prompt()

        # 실시간: 속도 최우선, beam=1 greedy decoding
        beam = 1
        temp = 0

        segments_iter, info = model.transcribe(
            audio,
            language=lang,
            beam_size=beam,
            best_of=1,
            temperature=temp,
            word_timestamps=False,
            condition_on_previous_text=False,
            no_speech_threshold=0.5,
            compression_ratio_threshold=2.4,
            vad_filter=True,
            vad_parameters=dict(
                min_silence_duration_ms=300,
                speech_pad_ms=200,
            ),
            initial_prompt=prompt,
        )
        segs = []
        for seg in segments_iter:
            text = seg.text.strip()
            if not text or _is_hallucination(text):
                continue
            text = _clean_repetition(text)
            if not text or len(text.strip()) < 2:
                continue
            if hasattr(seg, 'avg_logprob') and seg.avg_logprob < -1.8:
                continue
            segs.append((text, seg.start, seg.end, seg.avg_logprob))
        return segs, info

    def transcribe_chunk(self, audio_float32, dictionary=None, draft=False):
        if draft and self._fast_model is not None:
            model = self._fast_model
        else:
            model = self._model
        if model is None:
            return "", None

        if len(audio_float32) < 1600:
            return "", None

        segs, info = self._transcribe_fast(model, audio_float32, draft=draft)

        parts = []
        for text, _, _, _ in segs:
            if dictionary:
                text = dictionary.apply(text)
            parts.append(text)

        result = " ".join(parts)
        if result:
            self._accumulated_text.append(result)
            self._recent_context.append(result)
            if len(self._recent_context) > 5:
                self._recent_context = self._recent_context[-5:]

        detected_lang = getattr(info, "language", "ko") if info else None
        return result, detected_lang if result else None

    def transcribe_segments(self, audio_float32, dictionary=None):
        model = self._model
        if model is None:
            return [], None

        if len(audio_float32) < 1600:
            return [], None

        segs, info = self._transcribe_fast(model, audio_float32)

        result = []
        for text, start, end, _ in segs:
            if dictionary:
                text = dictionary.apply(text)
            result.append((text, start, end))

        detected_lang = getattr(info, "language", "ko") if info else None
        return result, detected_lang if result else None

    def transcribe_chunk_from_wav(self, wav_path, dictionary=None):
        """WAV 파일을 전사."""
        from stt.audio_loader import load_audio_file
        audio = load_audio_file(wav_path)
        return self.transcribe_chunk(audio, dictionary)

    def get_accumulated_text(self):
        """지금까지 누적된 전체 텍스트."""
        return "\n".join(self._accumulated_text)

    def reset(self):
        """새 녹음 시작 시 누적 텍스트 초기화."""
        self._accumulated_text = []
        self._recent_context = []
