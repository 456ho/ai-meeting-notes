"""YouTube 자막 기반 STT 캘리브레이션 도구.

YouTube 영상의 자막(정답)과 Whisper 출력을 비교하여
오인식 패턴을 자동으로 사전에 추가한다.

사용법:
    python -m stt.calibrate https://www.youtube.com/watch?v=XXXXX
    python -m stt.calibrate https://www.youtube.com/watch?v=XXXXX --dry-run
"""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from difflib import SequenceMatcher
from pathlib import Path


def download_youtube(url, output_dir, manual_only=False):
    """YouTube에서 오디오 + 자막 다운로드.
    manual_only=True: 수동 자막 우선, 없으면 자동 자막 폴백 (중복 제거 적용).
    """
    audio_path = os.path.join(output_dir, "audio.wav")
    sub_path = os.path.join(output_dir, "subs")
    is_manual_sub = False

    print(f"[1/4] 자막 다운로드 중...")
    # 1차: 수동 자막만 시도
    sub_cmd = [
        "yt-dlp",
        "--write-sub",
        "--sub-lang", "ko-orig,ko",
        "--sub-format", "vtt",
        "--skip-download",
        "-o", sub_path,
        url,
    ]
    try:
        subprocess.run(sub_cmd, capture_output=True, text=True, timeout=30)
    except subprocess.TimeoutExpired:
        pass

    vtt_files = list(Path(output_dir).glob("*.vtt"))
    if not vtt_files:
        vtt_files = [p for p in Path(output_dir).iterdir() if p.suffix == '.vtt']

    if vtt_files:
        is_manual_sub = True
        print("  [수동 자막 발견]")
    else:
        # 2차: 자동 자막 폴백
        sub_cmd_auto = [
            "yt-dlp",
            "--write-auto-sub",
            "--sub-lang", "ko-orig,ko",
            "--sub-format", "vtt",
            "--skip-download",
            "-o", sub_path,
            url,
        ]
        try:
            subprocess.run(sub_cmd_auto, capture_output=True, text=True, timeout=30)
        except subprocess.TimeoutExpired:
            pass
        vtt_files = list(Path(output_dir).glob("*.vtt"))
        if not vtt_files:
            vtt_files = [p for p in Path(output_dir).iterdir() if p.suffix == '.vtt']

    if not vtt_files:
        print("  오류: 자막을 찾을 수 없습니다.")
        return None, None, False

    print(f"[2/4] 오디오 다운로드 중 (최대 3분)...")
    audio_template = os.path.join(output_dir, "audio.%(ext)s")
    audio_cmd = [
        "yt-dlp",
        "--extract-audio",
        "--audio-format", "wav",
        "--download-sections", "*0:00-3:00",
        "-o", audio_template,
        url,
    ]
    try:
        result = subprocess.run(audio_cmd, capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        return None, None, False

    if result.returncode != 0:
        audio_cmd = [
            "yt-dlp",
            "--extract-audio",
            "-o", audio_template,
            url,
        ]
        try:
            subprocess.run(audio_cmd, capture_output=True, text=True, timeout=120)
        except subprocess.TimeoutExpired:
            return None, None, False

    audio_files = sorted(Path(output_dir).glob("audio.*"), key=lambda f: f.stat().st_size, reverse=True)
    actual_audio = None
    for f in audio_files:
        if f.suffix in ('.wav', '.webm', '.m4a', '.mp3', '.opus', '.ogg'):
            actual_audio = str(f)
            break

    if actual_audio and not actual_audio.endswith('.wav'):
        wav_out = os.path.join(output_dir, "audio_16k.wav")
        try:
            conv = subprocess.run(
                ["ffmpeg", "-i", actual_audio, "-ar", "16000", "-ac", "1", wav_out, "-y"],
                capture_output=True, text=True, timeout=60
            )
            if conv.returncode == 0 and os.path.exists(wav_out):
                actual_audio = wav_out
        except Exception:
            pass

    if actual_audio:
        print(f"  오디오 파일: {Path(actual_audio).name}")
    else:
        print("  오류: 오디오 다운로드 실패")

    return actual_audio, str(vtt_files[0]), is_manual_sub


def _dedup_auto_sub(text):
    """자동 자막의 반복 패턴 제거. '혹시 여러분 ott 혹시 여러분 ott' → '혹시 여러분 ott'"""
    if len(text) < 10:
        return text
    for chunk_len in range(len(text) // 2, 4, -1):
        prefix = text[:chunk_len]
        if text.count(prefix) >= 2:
            return prefix.strip()
    return text


def parse_vtt(vtt_path, dedup_repeats=True):
    """VTT 자막 파일을 (start_sec, end_sec, text) 리스트로 파싱."""
    segments = []
    with open(vtt_path, "r", encoding="utf-8") as f:
        content = f.read()

    content = re.sub(r'<[^>]+>', '', content)

    blocks = re.split(r'\n\n+', content)
    seen_texts = set()

    for block in blocks:
        lines = block.strip().split('\n')
        time_line = None
        text_lines = []

        for line in lines:
            if '-->' in line:
                time_line = line
            elif time_line and line.strip() and not line.strip().startswith('WEBVTT') and not re.match(r'^\d+$', line.strip()):
                text_lines.append(line.strip())

        if time_line and text_lines:
            match = re.match(
                r'(\d{1,2}):(\d{2}):(\d{2})[\.,](\d{3})\s*-->\s*(\d{1,2}):(\d{2}):(\d{2})[\.,](\d{3})',
                time_line.strip()
            )
            if match:
                h1, m1, s1, ms1, h2, m2, s2, ms2 = match.groups()
                start = int(h1) * 3600 + int(m1) * 60 + int(s1) + int(ms1) / 1000
                end = int(h2) * 3600 + int(m2) * 60 + int(s2) + int(ms2) / 1000
                text = ' '.join(text_lines)
                text = re.sub(r'\s+', ' ', text).strip()
                if dedup_repeats:
                    text = _dedup_auto_sub(text)
                if text and text not in seen_texts:
                    seen_texts.add(text)
                    segments.append((start, end, text))

    return segments


def _load_audio_as_numpy(audio_path):
    """오디오 파일을 16kHz mono float32 numpy 배열로 로드."""
    import numpy as np

    if audio_path.endswith('.wav'):
        import scipy.io.wavfile as wavfile
        sr, data = wavfile.read(audio_path)
        if data.dtype == np.int16:
            data = data.astype(np.float32) / 32768.0
        elif data.dtype == np.int32:
            data = data.astype(np.float32) / 2147483648.0
        if len(data.shape) > 1:
            data = data.mean(axis=1)
    else:
        import av
        container = av.open(audio_path, mode="r")
        stream = container.streams.audio[0]
        frames = []
        for frame in container.decode(stream):
            arr = frame.to_ndarray().mean(axis=0) if frame.to_ndarray().ndim > 1 else frame.to_ndarray().flatten()
            frames.append(arr.astype(np.float32))
        container.close()
        data = np.concatenate(frames)
        sr = stream.rate or stream.codec_context.sample_rate or 48000
        if data.max() > 1.0:
            data = data / 32768.0
    if sr != 16000:
        from scipy.signal import resample
        data = resample(data, int(len(data) * 16000 / sr)).astype(np.float32)
    print(f"  오디오 로드: {len(data)/16000:.1f}초")
    return data


_cached_model = None
_cached_model_size = None


def _get_model(model_size="medium"):
    global _cached_model, _cached_model_size
    if _cached_model is not None and _cached_model_size == model_size:
        return _cached_model
    from faster_whisper import WhisperModel
    _cached_model = WhisperModel(model_size, device="cpu", compute_type="int8")
    _cached_model_size = model_size
    return _cached_model


def transcribe_audio(audio_path, model_size="medium"):
    """Whisper로 오디오 전사."""
    print(f"[3/4] Whisper ({model_size}) 전사 중...")
    sys.path.insert(0, str(Path(__file__).parent.parent))

    audio_np = _load_audio_as_numpy(audio_path)

    model = _get_model(model_size)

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

    results = []
    for seg in segments_iter:
        text = seg.text.strip()
        if text and len(text) >= 2:
            results.append((seg.start, seg.end, text))

    print(f"  Whisper 세그먼트: {len(results)}개")
    return results


def align_and_compare(ref_segments, hyp_segments, min_similarity=0.5):
    """자막(정답)과 Whisper(가설)를 시간 기준으로 정렬하고 비교."""
    pairs = []

    for r_start, r_end, r_text in ref_segments:
        best_match = None
        best_overlap = 0

        for h_start, h_end, h_text in hyp_segments:
            overlap_start = max(r_start, h_start)
            overlap_end = min(r_end, h_end)
            overlap = max(0, overlap_end - overlap_start)

            if overlap > best_overlap:
                best_overlap = overlap
                best_match = (h_start, h_end, h_text)

        if best_match and best_overlap > 0.3:
            pairs.append((r_text, best_match[2]))

    return pairs


def find_misrecognitions(pairs):
    """정답과 Whisper 출력의 차이에서 오인식 패턴 추출."""
    corrections = {}
    word_corrections = {}

    for ref_text, hyp_text in pairs:
        ref_words = ref_text.split()
        hyp_words = hyp_text.split()

        matcher = SequenceMatcher(None, hyp_words, ref_words)
        for op, h_start, h_end, r_start, r_end in matcher.get_opcodes():
            if op == 'replace':
                hyp_phrase = ' '.join(hyp_words[h_start:h_end])
                ref_phrase = ' '.join(ref_words[r_start:r_end])

                if len(hyp_phrase) >= 2 and len(ref_phrase) >= 2:
                    if hyp_phrase != ref_phrase:
                        char_sim = SequenceMatcher(None, hyp_phrase, ref_phrase).ratio()
                        if char_sim > 0.15 and char_sim < 1.0:
                            key = hyp_phrase
                            if key not in corrections:
                                corrections[key] = {}
                            corrections[key][ref_phrase] = corrections[key].get(ref_phrase, 0) + 1

    confirmed = {}
    for wrong, candidates in corrections.items():
        best = max(candidates, key=candidates.get)
        count = candidates[best]
        if wrong == best:
            continue
        if any(c in wrong for c in '.,!?;:') or any(c in best for c in '.,!?;:'):
            continue
        if len(wrong) > 25 or len(best) > 25:
            continue
        if len(best) > len(wrong) * 2:
            continue
        if wrong.replace(' ', '') == best.replace(' ', ''):
            continue
        confirmed[wrong] = best

    return confirmed


def update_dictionary(new_terms, dry_run=False):
    """사전에 새 용어 추가."""
    dict_path = Path.home() / ".meeting-recorder" / "dictionary.json"
    if dict_path.exists():
        with open(dict_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    else:
        data = {"terms": {}}

    added = 0
    for wrong, correct in sorted(new_terms.items()):
        if wrong in data["terms"]:
            if data["terms"][wrong] == correct:
                continue
            print(f"  기존: [{wrong}] => [{data['terms'][wrong]}] (스킵, 이미 다른 값 있음)")
            continue

        if len(wrong) <= 1:
            continue

        print(f"  {'(DRY)' if dry_run else '추가'}: [{wrong}] => [{correct}]")
        if not dry_run:
            data["terms"][wrong] = correct
        added += 1

    if not dry_run and added > 0:
        with open(dict_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    return added


def calibrate(url, model_size="medium", dry_run=False):
    """메인 캘리브레이션 파이프라인."""
    print(f"=== STT 캘리브레이션 ===")
    print(f"URL: {url}")
    print(f"모델: {model_size}")
    print(f"모드: {'시뮬레이션' if dry_run else '실제 적용'}\n")

    with tempfile.TemporaryDirectory() as tmp:
        audio_path, vtt_path = download_youtube(url, tmp)
        if not audio_path or not vtt_path:
            print("다운로드 실패. 종료.")
            return

        ref_segments = parse_vtt(vtt_path)
        print(f"  자막 세그먼트: {len(ref_segments)}개")

        if not ref_segments:
            print("자막이 비어있습니다. 종료.")
            return

        hyp_segments = transcribe_audio(audio_path, model_size)

        if not hyp_segments:
            print("전사 결과가 비어있습니다. 종료.")
            return

        print(f"\n[4/4] 비교 분석 중...")
        pairs = align_and_compare(ref_segments, hyp_segments)
        print(f"  매칭된 쌍: {len(pairs)}개")

        corrections = find_misrecognitions(pairs)
        print(f"  발견된 오인식: {len(corrections)}개\n")

        if corrections:
            print("--- 오인식 패턴 ---")
            added = update_dictionary(corrections, dry_run=dry_run)
            print(f"\n총 {added}개 {'발견' if dry_run else '추가'}됨")
        else:
            print("오인식 패턴이 발견되지 않았습니다. 정확도가 양호합니다!")

        print("\n--- 비교 샘플 (처음 10개) ---")
        for i, (ref, hyp) in enumerate(pairs[:10]):
            match = "O" if ref == hyp else "X"
            print(f"  {match} sub: {ref[:60]}")
            if ref != hyp:
                print(f"    stt: {hyp[:60]}")


if __name__ == "__main__":
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    parser = argparse.ArgumentParser(description="YouTube STT calibration")
    parser.add_argument("url", help="YouTube 영상 URL")
    parser.add_argument("--model", default="medium", help="Whisper 모델 (default: medium)")
    parser.add_argument("--dry-run", action="store_true", help="사전에 추가하지 않고 결과만 보기")
    args = parser.parse_args()

    calibrate(args.url, args.model, args.dry_run)
