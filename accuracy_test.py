import sys, json, time, re, difflib, tempfile, subprocess
sys.path.insert(0, r'C:\Users\c\AppData\Roaming\Claude\scratch-workspaces\5244c990-a910-4f33-863d-d2dc73216d53\5f8e3b8b-4573-4b6f-8de7-c709d54228c6\scratch-2026-12-13-6ccca5\meeting-recorder')

from stt.calibrate import _get_model, _load_audio_as_numpy, download_youtube, parse_vtt
from stt.dictionary import TermDictionary

d = json.load(open(r'C:\Users\c\.meeting-recorder\dictionary.json', encoding='utf-8'))
term_count = len(d.get("terms", {}))
print(f"Dictionary: {term_count} terms")

progress = json.load(open(r'C:\Users\c\.meeting-recorder\calibrate_progress.json', encoding='utf-8'))
done_ids = set(progress.get('done', []))
print(f"Trained on: {len(done_ids)} videos")

model = _get_model('medium')
td = TermDictionary()

queries = [
    'ytsearch3:KBS 뉴스 보도 한국어자막',
    'ytsearch3:JTBC 뉴스 단독 한국어자막',
    'ytsearch3:SBS 뉴스 보도 한국어자막',
    'ytsearch3:세바시 강연 한국어자막',
    'ytsearch3:TED 한국어 강연 자막',
]

total_ref = 0
total_match = 0
total_wer_err = 0
total_wer_total = 0
tested = 0

def clean(t):
    t = re.sub(r'[\[\]\(\)\{\}\n\r]', '', t)
    return re.sub(r'\s+', ' ', t).strip()

for q in queries:
    if tested >= 5:
        break
    try:
        r = subprocess.run(
            ['yt-dlp', q, '--flat-playlist', '--print', '%(id)s',
             '--no-download', '--match-filter', 'duration>60 & duration<300'],
            capture_output=True, text=True, timeout=15
        )
        vids = [v.strip() for v in r.stdout.strip().split('\n') if v.strip()]
        for vid in vids:
            if not vid or vid in done_ids or tested >= 5:
                continue
            try:
                with tempfile.TemporaryDirectory() as tmp:
                    audio_path, sub_path = download_youtube(
                        f'https://www.youtube.com/watch?v={vid}', tmp
                    )
                    if not sub_path:
                        print(f"  [{vid}] No subs, skip")
                        continue

                    subs = parse_vtt(sub_path)
                    if not subs:
                        continue

                    audio = _load_audio_as_numpy(audio_path)
                    if audio is None:
                        continue

                    segs, _ = model.transcribe(
                        audio, language='ko', beam_size=5,
                        vad_filter=True, condition_on_previous_text=False, temperature=0
                    )
                    hyp = ' '.join(s.text.strip() for s in segs if s.text.strip())
                    hyp = td.apply(hyp)

                    ref = ' '.join(s[2] for s in subs if len(s) >= 3 and s[2])

                    ref_c = clean(ref)
                    hyp_c = clean(hyp)

                    if not ref_c:
                        continue

                    sm = difflib.SequenceMatcher(None, ref_c, hyp_c)
                    ratio = sm.ratio()

                    rw = ref_c.split()
                    hw = hyp_c.split()
                    sm2 = difflib.SequenceMatcher(None, rw, hw)
                    matches = sum(b.size for b in sm2.get_matching_blocks())
                    wer = 1.0 - (matches / max(len(rw), 1))

                    total_ref += len(ref_c)
                    total_match += int(len(ref_c) * ratio)
                    total_wer_err += (len(rw) - matches)
                    total_wer_total += len(rw)
                    tested += 1

                    print(f"  [{tested}] {vid}: accuracy={ratio:.1%} WER={wer:.1%} ({len(ref_c)} chars)")
            except Exception as e2:
                print(f"  Skip {vid}: {e2}")
    except Exception as e:
        print(f"  Query skip: {e}")

if tested > 0:
    acc = total_match / max(total_ref, 1)
    wer = total_wer_err / max(total_wer_total, 1)
    print()
    print(f"=== RESULT ({tested} fresh videos) ===")
    print(f"Character Accuracy: {acc:.1%}")
    print(f"Character Error Rate (CER): {1-acc:.1%}")
    print(f"Word Error Rate (WER): {wer:.1%}")
    print(f"Word Accuracy: {1-wer:.1%}")
else:
    print("No videos tested")
