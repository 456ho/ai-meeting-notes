"""Simulate real-time STT: feed audio in 8-second chunks, only transcribe new audio each cycle."""
import sys, time, numpy as np
sys.path.insert(0, '.')
from stt.realtime_stt import RealtimeSTT
from stt.dictionary import TermDictionary
import soundfile as sf

audio, sr_orig = sf.read(r'C:\Users\c\.meeting-recorder\test_news.wav')
if len(audio.shape) > 1:
    audio = audio.mean(axis=1)
if sr_orig != 16000:
    from scipy.signal import resample
    audio = resample(audio, int(len(audio) * 16000 / sr_orig)).astype(np.float32)
else:
    audio = audio.astype(np.float32)
print(f'Audio: {len(audio)/16000:.1f}s')

stt = RealtimeSTT(model_size='large-v3-turbo', device='cpu', language='ko')
stt.preload()
print('Model ready. Simulating real-time feed...\n')
dic = TermDictionary()

sr = 16000
OVERLAP = int(2.0 * sr)
AUTO_BREAK = int(8.0 * sr)
MAX_CHUNK = int(10 * sr)
FEED_STEP = int(0.8 * sr)  # feed 0.8s at a time, transcribe each time

buf = np.array([], dtype=np.float32)
confirmed_text = ""
confirmed_pos = 0
pos = 0
bn = 0
total_trans_time = 0
all_blocks = []
seg_start_sec = 0

while pos < len(audio):
    # Feed 0.8s of audio
    end = min(pos + FEED_STEP, len(audio))
    chunk = audio[pos:end]
    buf = np.concatenate([buf, chunk])
    pos = end
    buf_sec = len(buf) / sr
    new_sec = (len(buf) - confirmed_pos) / sr

    # Only transcribe if we have >= 1.0s of new audio
    if new_sec < 1.0:
        continue

    # Check if we should break
    should_break = buf_sec >= 8.0

    # Transcribe only new audio (with overlap context)
    sp = max(0, confirmed_pos - OVERLAP)
    sl = buf[sp:]
    if len(sl) > MAX_CHUNK:
        sl = sl[-MAX_CHUNK:]

    t0 = time.time()
    text, _ = stt.transcribe_chunk(sl, dictionary=dic, draft=True)
    dt = time.time() - t0
    total_trans_time += dt

    if text and text.strip():
        text = text.strip()
        # Simple dedup
        if confirmed_text:
            pw = confirmed_text.split()
            nw = text.split()
            best = 0
            for n in range(1, min(12, len(pw), len(nw)) + 1):
                if pw[-n:] == nw[:n]:
                    best = n
            if best > 0:
                new_part = ' '.join(nw[best:])
            else:
                new_part = text
        else:
            new_part = text

        if new_part:
            confirmed_text = (confirmed_text + " " + new_part).strip() if confirmed_text else new_part
            confirmed_pos = len(buf)

    # Auto-break
    if should_break and confirmed_text:
        # Apply dictionary correction
        polished = dic.apply(confirmed_text)
        ts = seg_start_sec
        print(f'Block {bn} [{ts:.0f}s-{pos/sr:.0f}s] ({dt:.1f}s):')
        print(f'  {polished}')
        all_blocks.append(polished)
        bn += 1
        confirmed_text = ""
        confirmed_pos = 0
        buf = buf[-OVERLAP:].copy() if len(buf) > OVERLAP else np.array([], dtype=np.float32)
        seg_start_sec = pos / sr

# Final block
if confirmed_text:
    polished = dic.apply(confirmed_text)
    print(f'Block {bn} [{seg_start_sec:.0f}s-{pos/sr:.0f}s]:')
    print(f'  {polished}')
    all_blocks.append(polished)

audio_len = len(audio) / sr
print(f'\n=== PERFORMANCE ===')
print(f'Audio: {audio_len:.1f}s')
print(f'Transcription time: {total_trans_time:.1f}s')
print(f'Ratio: {total_trans_time/audio_len:.2f}x (needs < 1.0 for real-time)')
print(f'\n=== FULL OUTPUT ===')
print('\n'.join(all_blocks))
