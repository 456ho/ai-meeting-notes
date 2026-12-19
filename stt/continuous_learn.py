"""지속 학습 모드 — 시간당 50개 영상을 무한 반복 학습.

Whisper 모델을 한 번 로드하고, 매 시간 새 영상을 검색하여 사전을 계속 보강합니다.
사용법: python -m stt.continuous_learn [--per-hour 50] [--stop-after 24]
"""

import subprocess
import sys
import io
import json
import gc
import time
import random
import tempfile
import traceback
from pathlib import Path
from datetime import datetime

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

QUERY_POOL = [
    # === 수동 자막이 많은 소스 (우선) ===
    "TEDx 한국어", "TED 한국어 강연", "세바시 강연",
    "EBS 다큐멘터리", "EBS 클래스", "EBS 특강",
    "KBS 다큐", "SBS 스페셜", "JTBC 차이나는 클라스",
    "tvN 알쓸신잡", "tvN 어쩌다 어른", "MBC 다큐",
    "국립국어원", "한국어 교육", "TOPIK 한국어",
    "한국 대학 공개강의", "KOCW 강의", "K-MOOC 강의",

    # === 뉴스 공식 채널 (CC 자막) ===
    "KBS 뉴스 자막", "JTBC 뉴스룸 자막", "SBS 뉴스 자막",
    "YTN 뉴스 자막", "MBC 뉴스 자막", "채널A 뉴스 자막",

    # === 토론/대담 ===
    "대담 한국어 자막", "패널 토론 자막", "국회 대정부질문 자막",
    "시사 토론 자막", "공청회 자막",

    # === 인터뷰 ===
    "인터뷰 한국어 자막", "라디오 인터뷰 자막",

    # === 드라마/예능 ===
    "한국 드라마 공식 자막", "예능 공식 자막",
    "넷플릭스 한국 자막", "디즈니플러스 한국 자막",

    # === 비즈니스/회의 ===
    "컨퍼런스 발표 한국어 자막", "세미나 한국어 자막",
    "스타트업 발표 자막", "기업 IR 발표 자막",

    # === 추가: 다양한 주제 ===
    "한국어 팟캐스트", "한국어 오디오북", "과학 강연 한국어",
    "경제 강의 한국어", "법률 강의 한국어", "의학 강의 한국어",
    "IT 기술 강연 한국어", "보안 세미나 한국어", "AI 강연 한국어",
    "사이버보안 발표", "클라우드 컨퍼런스 한국어",
    "정치 토론 2024", "대선 토론 한국어", "경제 토론 2024",
    "한국 역사 다큐", "한국 문화 다큐", "한국 음식 다큐",
    "유튜브 한국어 자막 뉴스 2024", "유튜브 한국어 자막 뉴스 2025",
    "한국어 TTS 비교", "한국어 음성인식 테스트",
    "국회 국정감사 자막", "청와대 브리핑 자막",
    "한국 경제 뉴스 2025", "한국 사회 뉴스 2025",
    "한국 스포츠 뉴스", "한국 연예 뉴스",
    "한국어 영화 리뷰", "한국어 도서 리뷰",
    "한국어 여행 브이로그 자막", "한국어 먹방 자막",
    "한국어 교양 프로그램", "한국어 시사 프로그램",
    "삼프로TV", "슈카월드", "안될과학", "과학쿠키",
    "김미경TV", "세바시", "체인지그라운드",
]

LOG_FILE = Path.home() / ".meeting-recorder" / "continuous_learn_log.txt"
PROGRESS_FILE = Path.home() / ".meeting-recorder" / "calibrate_progress.json"
DICT_FILE = Path.home() / ".meeting-recorder" / "dictionary.json"


def log(msg):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{ts}] {msg}"
    print(line, flush=True)
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def load_done_set():
    if PROGRESS_FILE.exists():
        try:
            with open(PROGRESS_FILE, "r", encoding="utf-8") as f:
                return set(json.load(f).get("done", []))
        except Exception:
            pass
    return set()


def save_done(done_set, total_corrections, total_processed):
    try:
        with open(PROGRESS_FILE, "w", encoding="utf-8") as f:
            json.dump({
                "done": list(done_set),
                "total_corrections": total_corrections,
                "videos_processed": total_processed,
            }, f, ensure_ascii=False)
    except Exception:
        pass


def search_videos(query, count=20):
    cmd = [
        "yt-dlp", f"ytsearch{count}:{query}",
        "--flat-playlist", "--print", "%(id)s",
        "--match-filter", "duration>60 & duration<300",
        "--no-download",
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=30,
                                encoding='utf-8', errors='replace')
        return [l.strip() for l in result.stdout.strip().split('\n')
                if l.strip() and len(l.strip()) == 11]
    except Exception:
        return []


def clean_dictionary():
    if not DICT_FILE.exists():
        return 0
    try:
        with open(DICT_FILE, "r", encoding="utf-8") as f:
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
    with open(DICT_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return orig - len(terms)


def run_calibration(video_id, model):
    from stt.calibrate import (
        download_youtube, parse_vtt,
        align_and_compare, find_misrecognitions, update_dictionary,
        _load_audio_as_numpy
    )

    url = f"https://www.youtube.com/watch?v={video_id}"
    try:
        with tempfile.TemporaryDirectory() as tmp:
            log(f"    [{video_id}] downloading...")
            audio_path, vtt_path, is_manual = download_youtube(url, tmp)
            if not audio_path or not vtt_path:
                log(f"    [{video_id}] no audio/subs")
                return -1

            ref_segments = parse_vtt(vtt_path)
            if not ref_segments:
                log(f"    [{video_id}] no vtt segments")
                return -1

            log(f"    [{video_id}] transcribing ({'manual' if is_manual else 'auto'} sub)...")
            audio_np = _load_audio_as_numpy(audio_path)
            segments_iter, _ = model.transcribe(
                audio_np, language="ko", beam_size=5, temperature=0,
                condition_on_previous_text=False,
                no_speech_threshold=0.6, compression_ratio_threshold=1.8,
                vad_filter=True,
                vad_parameters=dict(min_silence_duration_ms=500, speech_pad_ms=300, threshold=0.3),
            )
            hyp = [(s.start, s.end, s.text.strip()) for s in segments_iter if s.text.strip() and len(s.text.strip()) >= 2]
            if not hyp:
                return 0

            pairs = align_and_compare(ref_segments, hyp)
            corrections = find_misrecognitions(pairs)
            added = update_dictionary(corrections) if corrections else 0
            log(f"    [{video_id}] done: +{added}")

            del audio_np
            gc.collect()
            return added
    except Exception as e:
        log(f"    [{video_id}] error: {e}")
        return -1


def get_dict_size():
    try:
        with open(DICT_FILE, "r", encoding="utf-8") as f:
            return len(json.load(f).get("terms", {}))
    except Exception:
        return 0


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--per-hour", type=int, default=50)
    parser.add_argument("--stop-after", type=int, default=0, help="Stop after N hours (0=infinite)")
    args = parser.parse_args()

    log(f"=== Continuous Learning Started (target: {args.per_hour}/hr) ===")
    log(f"Stop after: {'infinite' if args.stop_after == 0 else f'{args.stop_after}h'}")

    from faster_whisper import WhisperModel
    log("Loading Whisper medium model...")
    model = WhisperModel("medium", device="cpu", compute_type="int8")
    log("Model loaded!")

    done_set = load_done_set()
    total_corrections = 0
    total_processed = len(done_set)
    round_num = 0

    while True:
        round_num += 1
        round_start = time.time()

        queries = random.sample(QUERY_POOL, min(8, len(QUERY_POOL)))
        videos = []
        for q in queries:
            ids = search_videos(q, 8)
            for vid in ids:
                if vid not in done_set and vid not in videos:
                    videos.append(vid)
            if len(videos) >= args.per_hour:
                break

        videos = videos[:args.per_hour]
        log(f"\n--- Round {round_num}: {len(videos)} videos ---")

        ok = 0
        fail = 0
        round_new = 0

        for i, vid in enumerate(videos):
            added = run_calibration(vid, model)
            done_set.add(vid)
            if added >= 0:
                ok += 1
                round_new += added
                total_corrections += added
                total_processed += 1
            else:
                fail += 1

            if (i + 1) % 5 == 0:
                log(f"  [{i+1}/{len(videos)}] ok={ok} fail={fail} +{round_new}")

        removed = clean_dictionary()
        dict_size = get_dict_size()
        save_done(done_set, total_corrections, total_processed)

        elapsed = time.time() - round_start
        log(f"  Round {round_num} done: {ok}/{len(videos)} ok, +{round_new} new, -{removed} cleaned")
        log(f"  Dictionary: {dict_size} terms | Total processed: {total_processed} | Elapsed: {elapsed/60:.1f}min")

        if args.stop_after > 0 and round_num >= args.stop_after:
            log(f"\n=== Stopped after {round_num} rounds ===")
            break

        time.sleep(5)


if __name__ == "__main__":
    main()
