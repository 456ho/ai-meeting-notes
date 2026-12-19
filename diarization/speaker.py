"""화자 분리: SpeechBrain ECAPA-TDNN 임베딩 + 클러스터링.

별도 마이크/시스템 트랙 정보를 활용한다.
마이크 트랙 → 항상 "참석자 1" (본인).
시스템 트랙 → 임베딩 클러스터링으로 여러 화자 구분.
화자 분리는 실제 신원 식별이 아니며, 임시 라벨을 부여한다.
"""

import numpy as np
from pathlib import Path


EMBED_MODEL_SOURCE = "speechbrain/spkrec-ecapa-voxceleb"
EMBED_MODEL_DIR = str(Path.home() / ".cache" / "meeting-recorder" / "ecapa")
SEGMENT_DURATION = 1.5  # 임베딩 추출 단위 (초)
SAMPLE_RATE = 16000


class SpeakerDiarizer:
    def __init__(self, num_speakers=None, min_speakers=2, max_speakers=8):
        self.num_speakers = num_speakers
        self.min_speakers = min_speakers
        self.max_speakers = max_speakers
        self._encoder = None

    def load_model(self, on_progress=None):
        if self._encoder is not None:
            return
        import shutil
        from pathlib import Path as _Path
        from speechbrain.inference.speaker import EncoderClassifier

        _orig_symlink = _Path.symlink_to

        def _copy_fallback(self_path, target, target_is_directory=False):
            try:
                _orig_symlink(self_path, target, target_is_directory)
            except OSError:
                src = _Path(target)
                dst = _Path(self_path)
                dst.parent.mkdir(parents=True, exist_ok=True)
                if src.is_dir():
                    shutil.copytree(str(src), str(dst), dirs_exist_ok=True)
                else:
                    shutil.copy2(str(src), str(dst))

        _Path.symlink_to = _copy_fallback

        if on_progress:
            on_progress("화자 분리 모델 로딩 중...")
        try:
            self._encoder = EncoderClassifier.from_hparams(
                source=EMBED_MODEL_SOURCE,
                savedir=EMBED_MODEL_DIR,
                run_opts={"device": "cpu"},
            )
        finally:
            _Path.symlink_to = _orig_symlink

        if on_progress:
            on_progress("화자 분리 모델 준비 완료")

    def diarize(self, audio_float32, track_source="unknown", on_progress=None):
        """오디오를 화자별 세그먼트로 분리.

        Args:
            audio_float32: 16kHz mono float32 numpy 배열
            track_source: "mic" 또는 "system"

        Returns:
            segments: [{start, end, speaker_label, track_source, confidence}]
        """
        self.load_model(on_progress)
        if on_progress:
            on_progress("화자 임베딩 추출 중...")

        if track_source == "mic":
            duration = len(audio_float32) / SAMPLE_RATE
            return [{
                "start": 0.0,
                "end": duration,
                "speaker_label": "참석자 1",
                "track_source": "mic",
                "confidence": 1.0,
            }]

        embeddings, timestamps = self._extract_embeddings(audio_float32)

        if len(embeddings) == 0:
            return []

        if len(embeddings) == 1:
            return [{
                "start": timestamps[0][0],
                "end": timestamps[0][1],
                "speaker_label": "참석자 2",
                "track_source": track_source,
                "confidence": 0.5,
            }]

        if on_progress:
            on_progress("화자 클러스터링 중...")

        labels = self._cluster(embeddings)

        segments = self._build_segments(labels, timestamps, track_source)

        if on_progress:
            on_progress(f"화자 {len(set(labels))}명 감지됨")

        return segments

    def _extract_embeddings(self, audio):
        import torch

        seg_samples = int(SEGMENT_DURATION * SAMPLE_RATE)
        embeddings = []
        timestamps = []

        for start_sample in range(0, len(audio) - seg_samples // 2, seg_samples):
            end_sample = min(start_sample + seg_samples, len(audio))
            chunk = audio[start_sample:end_sample]

            rms = float(np.sqrt(np.mean(chunk ** 2)))
            if rms < 0.003:
                continue

            waveform = torch.tensor(chunk).unsqueeze(0)
            with torch.no_grad():
                emb = self._encoder.encode_batch(waveform)
            embeddings.append(emb.squeeze().numpy())
            timestamps.append((
                start_sample / SAMPLE_RATE,
                end_sample / SAMPLE_RATE,
            ))

        return embeddings, timestamps

    def _cluster(self, embeddings):
        from sklearn.cluster import AgglomerativeClustering

        X = np.array(embeddings)

        if self.num_speakers is not None:
            n = self.num_speakers
        else:
            n = self._estimate_num_speakers(X)

        n = max(1, min(n, len(X)))

        if n == 1:
            return [0] * len(X)

        clustering = AgglomerativeClustering(
            n_clusters=n,
            metric="cosine",
            linkage="average",
        )
        return clustering.fit_predict(X).tolist()

    def _estimate_num_speakers(self, X):
        """코사인 거리 기반으로 화자 수를 추정."""
        from sklearn.metrics.pairwise import cosine_distances

        if len(X) < 2:
            return 1

        dist = cosine_distances(X)
        mean_dist = np.mean(dist[np.triu_indices_from(dist, k=1)])

        if mean_dist < 0.25:
            return 1
        elif mean_dist < 0.45:
            return 2
        elif mean_dist < 0.65:
            return min(3, self.max_speakers)
        else:
            return min(4, self.max_speakers)

    def _build_segments(self, labels, timestamps, track_source):
        label_map = {}
        next_id = 2  # 참석자 1은 마이크용으로 예약

        label_counts = {}
        for label in labels:
            label_counts[label] = label_counts.get(label, 0) + 1

        segments = []
        prev_label = None
        seg_start = None
        seg_end = None

        for i, (label, (start, end)) in enumerate(zip(labels, timestamps)):
            if label not in label_map:
                label_map[label] = f"참석자 {next_id}"
                next_id += 1

            if label == prev_label and seg_start is not None:
                seg_end = end
            else:
                if prev_label is not None and seg_start is not None:
                    conf = 0.4 if label_counts.get(prev_label, 0) == 1 else 0.7
                    segments.append({
                        "start": seg_start,
                        "end": seg_end,
                        "speaker_label": label_map[prev_label],
                        "track_source": track_source,
                        "confidence": conf,
                    })
                seg_start = start
                seg_end = end
                prev_label = label

        if prev_label is not None and seg_start is not None:
            conf = 0.4 if label_counts.get(prev_label, 0) == 1 else 0.7
            segments.append({
                "start": seg_start,
                "end": seg_end,
                "speaker_label": label_map[prev_label],
                "track_source": track_source,
                "confidence": conf,
            })

        MIN_SEGMENT_DURATION = 0.5
        merged = []
        for seg in segments:
            if seg["end"] - seg["start"] < MIN_SEGMENT_DURATION and merged:
                merged[-1]["end"] = seg["end"]
            else:
                merged.append(seg)

        return merged

    def merge_tracks(self, mic_segments, sys_segments):
        """마이크 세그먼트와 시스템 세그먼트를 시간순으로 병합.

        겹친 구간은 둘 다 유지하되 overlap 플래그를 추가한다.
        """
        all_segs = []
        for s in mic_segments:
            s = dict(s)
            s["overlap"] = False
            all_segs.append(s)
        for s in sys_segments:
            s = dict(s)
            s["overlap"] = False
            all_segs.append(s)

        all_segs.sort(key=lambda x: x["start"])

        for i in range(len(all_segs)):
            for j in range(i + 1, len(all_segs)):
                si, sj = all_segs[i], all_segs[j]
                if sj["start"] >= si["end"]:
                    break
                if si["track_source"] != sj["track_source"]:
                    si["overlap"] = True
                    sj["overlap"] = True

        return all_segs

    def diarize_meeting(self, db, meeting_id, audio_dir, on_progress=None):
        """회의 오디오 디렉토리를 화자 분리하고 DB에 저장."""
        from pathlib import Path
        from stt.audio_loader import load_audio_file
        audio_dir = Path(audio_dir)

        tracks = []
        seen_sources = set()
        for name, source in [("mic_full.wav", "mic"), ("mic.wav", "mic"),
                             ("system_full.wav", "system"), ("system.wav", "system"),
                             ("mixed.wav", "system")]:
            p = audio_dir / name
            if p.exists() and source not in seen_sources:
                tracks.append((p, source))
                seen_sources.add(source)

        if not tracks:
            wav_files = sorted(audio_dir.glob("*.wav"))
            for wf in wav_files:
                tracks.append((wf, "system"))

        if not tracks:
            if on_progress:
                on_progress("화자 분리할 오디오 파일이 없습니다")
            return

        all_segments = []
        for path, source in tracks:
            try:
                audio = load_audio_file(str(path))
                segs = self.diarize(audio, track_source=source, on_progress=on_progress)
                all_segments.extend(segs)
            except Exception as e:
                if on_progress:
                    on_progress(f"화자 분리 오류 ({path.name}): {e}")

        if all_segments:
            self.segments_to_utterances(all_segments, meeting_id, db)
            if on_progress:
                on_progress(f"화자 분리 완료: {len(set(s['speaker_label'] for s in all_segments))}명 감지")

    @staticmethod
    def segments_to_utterances(segments, meeting_id, db):
        """화자 세그먼트를 DB speakers 테이블에 저장하고 speaker_id를 반환."""
        speaker_map = {}
        for seg in segments:
            label = seg["speaker_label"]
            if label not in speaker_map:
                sid = db.add_speaker(
                    meeting_id, label,
                    display_name=None,
                    track_source=seg["track_source"],
                )
                speaker_map[label] = sid
        return speaker_map
