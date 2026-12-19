import sys, json, re, difflib, tempfile
sys.path.insert(0, r'C:\Users\c\AppData\Roaming\Claude\scratch-workspaces\5244c990-a910-4f33-863d-d2dc73216d53\5f8e3b8b-4573-4b6f-8de7-c709d54228c6\scratch-2026-12-13-6ccca5\meeting-recorder')
from stt.calibrate import _get_model, _load_audio_as_numpy, download_youtube, parse_vtt
from stt.dictionary import TermDictionary

model = _get_model('medium')
td = TermDictionary()

def clean(t):
    t = re.sub(r'[\[\]\(\)\{\}\n\r]', '', t)
    return re.sub(r'\s+', ' ', t).strip()

with tempfile.TemporaryDirectory() as tmp:
    audio_path, sub_path = download_youtube('https://www.youtube.com/watch?v=wTIb3fDYi1Q', tmp)
    if not audio_path:
        print('Download failed')
        sys.exit(1)
    subs = parse_vtt(sub_path)
    audio = _load_audio_as_numpy(audio_path)

    segs, _ = model.transcribe(audio, language='ko', beam_size=5, vad_filter=True, condition_on_previous_text=False, temperature=0)
    hyp = td.apply(' '.join(s.text.strip() for s in segs if s.text.strip()))
    ref = ' '.join(s[2] for s in subs if len(s) >= 3 and s[2])

    ref_c = clean(ref)
    hyp_c = clean(hyp)

    print("=== YouTube auto-sub (first 400 chars) ===")
    print(ref_c[:400])
    print()
    print("=== Whisper + dict (first 400 chars) ===")
    print(hyp_c[:400])

    print()
    print("=== DIFFS (first 10 replacements) ===")
    rw = ref_c.split()
    hw = hyp_c.split()
    sm = difflib.SequenceMatcher(None, rw, hw)
    count = 0
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == 'replace' and count < 10:
            yt_part = ' '.join(rw[i1:i2])
            wh_part = ' '.join(hw[j1:j2])
            print(f"  YT: {yt_part}")
            print(f"  WH: {wh_part}")
            print()
            count += 1
