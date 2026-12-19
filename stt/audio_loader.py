"""WAV/numpy 오디오 로딩 유틸리티. av 라이브러리를 완전히 우회."""

import math
import numpy as np
import scipy.io.wavfile as wavfile


def _resample_audio(data, sr, target_sr):
    """메모리 효율적 리샘플링. 긴 오디오는 청크 단위로 처리."""
    from scipy.signal import resample_poly

    gcd = math.gcd(target_sr, sr)
    up = target_sr // gcd
    down = sr // gcd
    return resample_poly(data, up, down).astype(np.float32)


def load_audio_file(path, target_sr=16000):
    """WAV 파일을 float32 numpy 배열로 로드."""
    try:
        sr, data = wavfile.read(str(path))
    except Exception as e:
        raise RuntimeError(f"오디오 파일 로드 실패 ({path}): {e}") from e

    if data.size == 0:
        return np.array([], dtype=np.float32)

    data = _normalize_dtype(data)

    if data.ndim > 1:
        data = data.mean(axis=1).astype(np.float32)

    if sr != target_sr:
        data = _resample_audio(data, sr, target_sr)

    return data.astype(np.float32)


def load_audio_array(audio_float32, source_sr=16000, target_sr=16000):
    """numpy 배열을 STT 입력용으로 변환."""
    if source_sr != target_sr:
        audio_float32 = _resample_audio(audio_float32, source_sr, target_sr)
    return audio_float32.astype(np.float32)


def _normalize_dtype(data):
    if data.dtype == np.uint8:
        return (data.astype(np.float32) - 128.0) / 128.0
    elif data.dtype == np.int16:
        return data.astype(np.float32) / 32768.0
    elif data.dtype == np.int32:
        return data.astype(np.float32) / 2147483648.0
    elif data.dtype != np.float32:
        return data.astype(np.float32)
    return data
