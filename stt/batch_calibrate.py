"""200개 YouTube 영상 배치 캘리브레이션.

Whisper 모델을 한 번만 로드하고, 200개 영상을 순차 처리합니다.
사용법: python -m stt.batch_calibrate [--max 200] [--resume]
"""

import subprocess
import sys
import io
import json
import os
import gc
import time
import tempfile
import traceback
from pathlib import Path
from datetime import datetime

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

SEARCH_QUERIES = [
    ("KBS 뉴스 단독 보도", 15),
    ("SBS 8뉴스 단독", 15),
    ("JTBC 뉴스룸 팩트체크", 10),
    ("MBC 뉴스데스크", 10),
    ("YTN 뉴스 자막뉴스", 10),
    ("한국 경제 뉴스 증시 분석", 10),
    ("부동산 경제 뉴스", 8),
    ("IT 기술 뉴스 AI 반도체", 10),
    ("사이버 보안 해킹 뉴스", 8),
    ("과학 연구 발견 뉴스 한국", 8),
    ("의학 건강 뉴스", 8),
    ("사회 이슈 뉴스 보도", 10),
    ("사건사고 뉴스 경찰 검찰", 8),
    ("국제 뉴스 미국 중국 외교", 10),
    ("문화 예술 뉴스 한국", 8),
    ("스포츠 뉴스 축구 야구 올림픽", 8),
    ("교육 뉴스 대학 입시", 8),
    ("법률 판결 뉴스 대법원", 8),
    ("환경 기후변화 뉴스", 8),
    ("국방 안보 군사 뉴스", 8),
    ("자동차 전기차 뉴스", 8),
    ("반도체 삼성 SK 뉴스", 8),
]

PROGRESS_FILE = Path.home() / ".meeting-recorder" / "calibrate_progress.json"
LOG_FILE = Path.home() / ".meeting-recorder" / "calibrate_log.txt"


def log(msg):
    ts = datetime.now().strftime("%H:%M:%S")
    line = f"[{ts}] {msg}"
    print(line, flush=True)
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def load_progress():
    if PROGRESS_FILE.exists():
        try:
            with open(PROGRESS_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"done": [], "total_corrections": 0, "videos_processed": 0}


def save_progress(progress):
    try:
        with open(PROGRESS_FILE, "w", encoding="utf-8") as f:
            json.dump(progress, f, ensure_ascii=False)
    except Exception:
        pass


def search_videos(query, count):
    cmd = [
        "yt-dlp",
        f"ytsearch{count}:{query}",
        "--flat-playlist",
        "--print", "%(id)s",
        "--match-filter", "duration>60 & duration<300",
        "--no-download",
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=30,
                                encoding='utf-8', errors='replace')
        ids = [line.strip() for line in result.stdout.strip().split('\n')
               if line.strip() and len(line.strip()) == 11]
        return ids
    except Exception as e:
        log(f"  search error: {e}")
        return []


def clean_dictionary():
    dict_path = Path.home() / ".meeting-recorder" / "dictionary.json"
    if not dict_path.exists():
        return 0
    try:
        with open(dict_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return 0

    terms = data.get("terms", {})
    orig = len(terms)

    to_remove = []
    for wrong, correct in list(terms.items()):
        if len(wrong) > 25 or len(correct) > 25:
            to_remove.append(wrong)
        elif len(correct) > len(wrong) * 2:
            to_remove.append(wrong)
        elif wrong.replace(' ', '') == correct.replace(' ', ''):
            to_remove.append(wrong)
        elif correct.endswith('.') or correct.endswith(','):
            to_remove.append(wrong)
        elif len(wrong) <= 1 or len(correct) <= 1:
            to_remove.append(wrong)

    for k in set(to_remove):
        if k in terms:
            del terms[k]

    data["terms"] = terms
    with open(dict_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    return orig - len(terms)


def run_single_calibration(video_id, model):
    """단일 영상 캘리브레이션 — 모델 재사용."""
    from stt.calibrate import (
        download_youtube, parse_vtt, transcribe_audio,
        align_and_compare, find_misrecognitions, update_dictionary,
        _load_audio_as_numpy
    )

    url = f"https://www.youtube.com/watch?v={video_id}"
    corrections_count = 0

    try:
        with tempfile.TemporaryDirectory() as tmp:
            audio_path, vtt_path, is_manual = download_youtube(url, tmp)
            if not audio_path or not vtt_path:
                return -1, "no audio/subs"

            ref_segments = parse_vtt(vtt_path)
            if not ref_segments:
                return -1, "no VTT segments"

            audio_np = _load_audio_as_numpy(audio_path)

            segments_iter, info = model.transcribe(
                audio_np,
                language="ko",
                beam_size=5,
                temperature=0,
                condition_on_previous_text=False,
                no_speech_threshold=0.6,
                compression_ratio_threshold=1.8,
                vad_filter=True,
                vad_parameters=dict(
                    min_silence_duration_ms=500,
                    speech_pad_ms=300,
                    threshold=0.3,
                ),
            )

            hyp_segments = []
            for seg in segments_iter:
                text = seg.text.strip()
                if text and len(text) >= 2:
                    hyp_segments.append((seg.start, seg.end, text))

            if not hyp_segments:
                return 0, "no whisper output"

            pairs = align_and_compare(ref_segments, hyp_segments)
            corrections = find_misrecognitions(pairs)

            if corrections:
                added = update_dictionary(corrections)
                corrections_count = added

            del audio_np
            gc.collect()

            return corrections_count, f"subs={len(ref_segments)} hyp={len(hyp_segments)} pairs={len(pairs)} new={corrections_count}"

    except Exception as e:
        return -1, str(e)[:100]


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Batch STT calibration")
    parser.add_argument("--max", type=int, default=200, help="Max videos")
    parser.add_argument("--resume", action="store_true", help="Resume from progress")
    args = parser.parse_args()

    progress = load_progress() if args.resume else {"done": [], "total_corrections": 0, "videos_processed": 0}

    log(f"=== Batch Calibration Start (max={args.max}) ===")

    # Step 1: Search
    all_ids = []
    log("Step 1: Searching videos...")
    for query, count in SEARCH_QUERIES:
        ids = search_videos(query, count)
        new_ids = [vid for vid in ids if vid not in progress["done"] and vid not in all_ids]
        all_ids.extend(new_ids)
        log(f"  '{query}': {len(ids)} found, {len(new_ids)} new")

    all_ids = all_ids[:args.max]
    log(f"Total videos to process: {len(all_ids)}")

    # Step 2: Load model ONCE
    log("\nStep 2: Loading Whisper model (medium)...")
    from faster_whisper import WhisperModel
    model = WhisperModel("medium", device="cpu", compute_type="int8")
    log("  Model loaded!")

    # Step 3: Process
    log("\nStep 3: Calibrating...")
    success = 0
    fail = 0
    total_new = 0

    for i, vid in enumerate(all_ids):
        log(f"  [{i+1}/{len(all_ids)}] {vid}")
        count, detail = run_single_calibration(vid, model)

        if count >= 0:
            success += 1
            total_new += count
            progress["done"].append(vid)
            progress["total_corrections"] += count
            progress["videos_processed"] += 1
            log(f"    OK: {detail}")
        else:
            fail += 1
            log(f"    FAIL: {detail}")

        if (i + 1) % 20 == 0:
            save_progress(progress)
            removed = clean_dictionary()
            dict_path = Path.home() / ".meeting-recorder" / "dictionary.json"
            with open(dict_path, "r", encoding="utf-8") as f:
                current_size = len(json.load(f).get("terms", {}))
            log(f"  === Checkpoint {i+1}: {success} ok, {fail} fail, +{total_new} new, -{removed} cleaned, dict={current_size} ===")
            gc.collect()

    # Step 4: Final cleanup
    log("\nStep 4: Final cleanup...")
    removed = clean_dictionary()
    save_progress(progress)

    dict_path = Path.home() / ".meeting-recorder" / "dictionary.json"
    with open(dict_path, "r", encoding="utf-8") as f:
        final_count = len(json.load(f).get("terms", {}))

    log(f"\n{'='*50}")
    log(f"=== COMPLETE ===")
    log(f"Videos processed: {success}/{len(all_ids)} (fail: {fail})")
    log(f"New corrections: {total_new}")
    log(f"Bad removed: {removed}")
    log(f"Final dictionary: {final_count} terms")
    log(f"Log: {LOG_FILE}")


if __name__ == "__main__":
    main()
