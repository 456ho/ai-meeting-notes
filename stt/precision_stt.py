"""정밀 STT: 녹음 종료 후 전체 오디오를 최고 정확도로 전사.

faster-whisper large-v3-turbo, beam=3, VAD 필터, 청크 분할 병렬 처리.
"""

import re
import os
import numpy as np
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

from stt.audio_loader import load_audio_file

CHUNK_SEC = 30
OVERLAP_SEC = 2
SR = 16000


class PrecisionSTT:
    def __init__(self, model_size="small", device="cpu", language="ko"):
        self.model_size = model_size
        self.device = device
        self.language = language
        self._model = None
        self.custom_terms = ""

    def load_model(self, on_progress=None):
        if self._model is not None:
            return
        from faster_whisper import WhisperModel
        if on_progress:
            on_progress(f"정밀 STT 모델({self.model_size}) 로딩 중...")
        compute = "int8" if self.device == "cpu" else "float16"
        cpu_threads = os.cpu_count() or 4
        self._model = WhisperModel(
            self.model_size, device=self.device, compute_type=compute,
            cpu_threads=cpu_threads,
        )
        if on_progress:
            on_progress("모델 준비 완료")

    def _transcribe_chunk_with_model(self, model, audio_chunk, offset_sec, dictionary=None):
        """지정된 모델로 단일 오디오 청크 전사."""
        prompt = self.custom_terms if self.custom_terms else None

        segments_iter, info = model.transcribe(
            audio_chunk,
            language=self.language,
            beam_size=1,
            best_of=1,
            temperature=0,
            vad_filter=True,
            vad_parameters=dict(
                min_silence_duration_ms=400,
                speech_pad_ms=300,
            ),
            word_timestamps=False,
            condition_on_previous_text=False,
            no_speech_threshold=0.5,
            compression_ratio_threshold=2.0,
            initial_prompt=prompt,
        )

        segments = []
        for seg in segments_iter:
            text = seg.text.strip()
            if not text:
                continue
            avg_logprob = seg.avg_logprob if hasattr(seg, "avg_logprob") else 0
            if avg_logprob < -1.5:
                continue
            if re.fullmatch(r'[\s\.,!?\-–—…:;\'\"()\[\]{}<>/@#$%^&*_+=~`]+', text):
                continue
            if re.search(r'(.{4,30}?)[,\s]+\1(?:[,\s]+\1){1,}', text):
                text = re.sub(r'(.{4,30}?)(?:[,\s]+\1){2,}', r'\1', text)
            text = re.sub(r'([^.!?]{8,60}[.!?])\s*\1(?:\s*\1)*', r'\1', text)
            text = text.strip()
            if not text or len(re.sub(r'[0-9.\s]', '', text)) < 3:
                continue
            if dictionary:
                text = dictionary.apply(text)

            segments.append({
                "start": seg.start + offset_sec,
                "end": seg.end + offset_sec,
                "text": text,
                "language": info.language,
                "confidence": avg_logprob,
                "words": [],
            })
        return segments

    def _transcribe_chunk(self, audio_chunk, offset_sec, dictionary=None):
        """기본 모델로 전사 (호환성 유지)."""
        return self._transcribe_chunk_with_model(self._model, audio_chunk, offset_sec, dictionary)

    def transcribe(self, audio_path, dictionary=None, on_progress=None):
        """WAV 파일을 N개 모델로 병렬 전사 (시간대 분할).

        Returns:
            segments: [{id, start, end, text, language, confidence, words}]
            info: {language, duration, language_probability}
        """
        from faster_whisper import WhisperModel
        import threading

        self.load_model(on_progress)
        if on_progress:
            on_progress("음성 인식 중...")

        audio = load_audio_file(audio_path)
        total_samples = len(audio)
        total_sec = total_samples / SR

        NUM_WORKERS = 3
        cpu_per_worker = max(2, (os.cpu_count() or 4) // NUM_WORKERS)
        compute = "int8" if self.device == "cpu" else "float16"

        if on_progress:
            on_progress(f"병렬 전사 준비: {NUM_WORKERS}개 워커 모델 로딩 중...")

        models = [self._model]
        for i in range(NUM_WORKERS - 1):
            if on_progress:
                on_progress(f"추가 모델 {i+2}/{NUM_WORKERS} 로딩 중...")
            m = WhisperModel(
                self.model_size, device=self.device,
                compute_type=compute, cpu_threads=cpu_per_worker,
            )
            models.append(m)

        samples_per_worker = total_samples // NUM_WORKERS
        chunk_samples = CHUNK_SEC * SR
        overlap_samples = OVERLAP_SEC * SR

        worker_ranges = []
        for i in range(NUM_WORKERS):
            start = i * samples_per_worker
            end = total_samples if i == NUM_WORKERS - 1 else (i + 1) * samples_per_worker + overlap_samples
            worker_ranges.append((start, min(end, total_samples)))

        all_results = [[] for _ in range(NUM_WORKERS)]
        done_count = [0]
        total_chunks = max(1, int(np.ceil(total_samples / (chunk_samples - overlap_samples))))
        lock = threading.Lock()

        def _worker(worker_id, model, start_sample, end_sample, result_list):
            pos = start_sample
            while pos < end_sample:
                chunk_end = min(pos + chunk_samples, end_sample)
                chunk = audio[pos:chunk_end]
                offset_sec = pos / SR
                segs = self._transcribe_chunk_with_model(model, chunk, offset_sec, dictionary)
                result_list.extend(segs)
                pos += chunk_samples - overlap_samples
                with lock:
                    done_count[0] += 1
                    if on_progress:
                        pct = int((done_count[0] / total_chunks) * 100)
                        on_progress(f"병렬 전사 중... {pct}%")

        threads = []
        for i in range(NUM_WORKERS):
            s, e = worker_ranges[i]
            t = threading.Thread(target=_worker, args=(i, models[i], s, e, all_results[i]), daemon=True)
            threads.append(t)
            t.start()

        for t in threads:
            t.join()

        for m in models[1:]:
            del m

        all_segments = []
        for result in all_results:
            all_segments.extend(result)

        all_segments.sort(key=lambda s: s["start"])
        deduped = []
        for seg in all_segments:
            if deduped:
                prev = deduped[-1]
                if seg["start"] < prev["end"] - 0.5:
                    prev_text = re.sub(r'\s+', '', prev["text"])
                    seg_text = re.sub(r'\s+', '', seg["text"])
                    if seg_text in prev_text or prev_text in seg_text:
                        if len(seg["text"]) > len(prev["text"]):
                            deduped[-1] = seg
                        continue
            deduped.append(seg)

        for i, seg in enumerate(deduped):
            seg["id"] = i

        if on_progress:
            on_progress(f"전사 완료: {len(deduped)}개 세그먼트")

        return deduped, {
            "language": self.language,
            "duration": total_sec,
            "language_probability": 1.0,
        }

    @staticmethod
    def segments_to_text(segments):
        lines = []
        for s in segments:
            m, sec = divmod(int(s["start"]), 60)
            lines.append(f"[{m:02d}:{sec:02d}] {s['text']}")
        return "\n".join(lines)

    def transcribe_meeting(self, db, meeting_id, audio_dir, on_progress=None):
        """회의 오디오를 전사하고 DB에 저장.
        마이크/시스템 오디오가 분리되어 있으면 각각 전사 후 타임스탬프 병합."""
        audio_dir = Path(audio_dir)

        mic_file = audio_dir / "mic_full.wav"
        sys_file = audio_dir / "sys_full.wav"
        has_separate = mic_file.exists() and sys_file.exists()

        if has_separate:
            wav_files = [mic_file, sys_file]
            track_labels = ["mic", "sys"]
        else:
            mixed = audio_dir / "mixed.wav"
            if mixed.exists():
                wav_files = [mixed]
            else:
                full_files = sorted(audio_dir.glob("*_full.wav"))
                if full_files:
                    wav_files = full_files
                else:
                    wav_files = sorted(audio_dir.glob("*.wav"))
            track_labels = [None] * len(wav_files)

        if not wav_files:
            if on_progress:
                on_progress("전사할 오디오 파일이 없습니다")
            return

        from stt.dictionary import TermDictionary
        try:
            dictionary = TermDictionary()
        except Exception:
            dictionary = None

        all_segments = []
        for wf, label in zip(wav_files, track_labels):
            if on_progress:
                on_progress(f"전사 중: {wf.name}")
            try:
                segments, info = self.transcribe(str(wf), dictionary=dictionary, on_progress=on_progress)
                if label:
                    for seg in segments:
                        seg["track"] = label
                all_segments.extend(segments)
            except Exception as e:
                if on_progress:
                    on_progress(f"전사 오류 ({wf.name}): {e}")

        all_segments.sort(key=lambda s: s["start"])

        self.segments_to_utterances(all_segments, meeting_id, db)
        if on_progress:
            on_progress(f"전사 완료: {len(all_segments)}개 세그먼트")

    @staticmethod
    def segments_to_utterances(segments, meeting_id, db):
        """세그먼트를 DB utterances로 저장."""
        for seg in segments:
            db.add_utterance(
                meeting_id,
                seg["start"],
                seg["end"],
                seg["text"],
                language=seg.get("language"),
                confidence=seg.get("confidence", 0),
            )
