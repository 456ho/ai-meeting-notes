"""스크립트 매니저: STT 세그먼트 + 화자 분리를 발화별로 통합.

사용자 수정을 자동 후처리가 덮어쓰지 않도록 보호한다.
"""


class ScriptManager:
    def __init__(self, db, meeting_id):
        self._db = db
        self._mid = meeting_id

    def build_script(self, stt_segments, speaker_segments=None):
        """STT 세그먼트에 화자 정보를 매핑하여 DB에 저장.

        Args:
            stt_segments: [{id, start, end, text, language, confidence, words}]
            speaker_segments: [{start, end, speaker_label, track_source, overlap, confidence}]

        Returns:
            utterance_ids: [int]
        """
        speaker_map = self._register_speakers(speaker_segments)
        utterance_ids = []

        for seg in stt_segments:
            speaker_id = None
            if speaker_segments:
                speaker_id = self._find_speaker(
                    seg["start"], seg["end"], speaker_segments, speaker_map
                )

            uid = self._db.add_utterance(
                self._mid,
                seg["start"],
                seg["end"],
                seg["text"],
                speaker_id=speaker_id,
                language=seg.get("language"),
                confidence=seg.get("confidence", 0),
            )
            utterance_ids.append(uid)

        return utterance_ids

    def _register_speakers(self, speaker_segments):
        """화자 라벨을 DB speakers에 등록하고 label→id 맵 반환."""
        if not speaker_segments:
            return {}

        label_map = {}
        for seg in speaker_segments:
            label = seg["speaker_label"]
            if label not in label_map:
                sid = self._db.add_speaker(
                    self._mid, label,
                    track_source=seg.get("track_source", "unknown"),
                )
                label_map[label] = sid
        return label_map

    def _find_speaker(self, start, end, speaker_segments, speaker_map):
        """발화 시간 구간에 가장 많이 겹치는 화자를 찾는다."""
        best_overlap = 0
        best_id = None

        for seg in speaker_segments:
            overlap_start = max(start, seg["start"])
            overlap_end = min(end, seg["end"])
            overlap = max(0, overlap_end - overlap_start)

            if overlap > best_overlap:
                best_overlap = overlap
                label = seg["speaker_label"]
                best_id = speaker_map.get(label)

        return best_id

    def update_utterance_text(self, utterance_id, new_text):
        """사용자가 발화 텍스트를 수정. is_user_edited 플래그로 보호."""
        self._db.update_utterance(
            utterance_id,
            corrected_text=new_text,
            is_user_edited=1,
        )

    def confirm_utterance(self, utterance_id):
        """사용자가 발화를 확정. 자동 후처리 대상에서 제외."""
        self._db.update_utterance(utterance_id, is_confirmed=1)

    def get_script(self):
        """전체 스크립트를 시간순으로 조회. 사용자 수정본 우선."""
        utterances = self._db.get_utterances(self._mid)
        speakers = {s["id"]: s for s in self._db.get_speakers(self._mid)}

        script = []
        for u in utterances:
            text = u["corrected_text"] if u["corrected_text"] else u["original_text"]
            speaker = speakers.get(u["speaker_id"])
            speaker_name = None
            if speaker:
                speaker_name = speaker["display_name"] or speaker["label"]

            script.append({
                "id": u["id"],
                "start": u["start_time"],
                "end": u["end_time"],
                "text": text,
                "original_text": u["original_text"],
                "speaker": speaker_name,
                "speaker_id": u["speaker_id"],
                "language": u["language"],
                "is_user_edited": bool(u["is_user_edited"]),
                "is_confirmed": bool(u["is_confirmed"]),
            })

        return script

    def rename_speaker(self, speaker_id, display_name):
        """사용자가 화자 이름을 수정. 재인식 후에도 보존."""
        speakers = self._db.get_speakers(self._mid)
        for s in speakers:
            if s["id"] == speaker_id:
                self._db._conn.execute(
                    "UPDATE speakers SET display_name=? WHERE id=?",
                    (display_name, speaker_id),
                )
                self._db._conn.commit()
                return True
        return False

    def safe_update_stt(self, stt_segments, speaker_segments=None):
        """재전사 결과를 적용하되, 사용자가 수정/확정한 발화는 보호.

        Returns:
            updated_count: 갱신된 발화 수
            skipped_count: 보호된 발화 수
        """
        existing = self._db.get_utterances(self._mid)
        protected = {
            u["id"] for u in existing
            if u["is_user_edited"] or u["is_confirmed"]
        }

        speaker_map = self._register_speakers(speaker_segments) if speaker_segments else {}

        updated = 0
        skipped = 0

        for seg in stt_segments:
            matched = self._find_matching_utterance(seg, existing)
            if matched and matched["id"] in protected:
                skipped += 1
                continue

            speaker_id = None
            if speaker_segments:
                speaker_id = self._find_speaker(
                    seg["start"], seg["end"], speaker_segments, speaker_map
                )

            if matched:
                self._db.update_utterance(
                    matched["id"],
                    original_text=seg["text"],
                    language=seg.get("language"),
                    confidence=seg.get("confidence", 0),
                    speaker_id=speaker_id,
                )
                updated += 1
            else:
                self._db.add_utterance(
                    self._mid, seg["start"], seg["end"], seg["text"],
                    speaker_id=speaker_id,
                    language=seg.get("language"),
                    confidence=seg.get("confidence", 0),
                )
                updated += 1

        return updated, skipped

    def _find_matching_utterance(self, seg, existing):
        """시간 범위가 겹치는 기존 발화를 찾는다."""
        best = None
        best_overlap = 0
        for u in existing:
            overlap_start = max(seg["start"], u["start_time"])
            overlap_end = min(seg["end"], u["end_time"])
            overlap = max(0, overlap_end - overlap_start)
            if overlap > best_overlap:
                best_overlap = overlap
                best = u
        return best if best_overlap > 0 else None
