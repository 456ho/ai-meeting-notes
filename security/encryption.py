"""회의 데이터 암호화: AES-256-GCM.

키 관리: Windows에서는 DPAPI로 마스터 키 보호, Linux/WSL에서는 파일 권한(0600) 기반 보호.
파일 암호화: AES-256-GCM으로 녹음/백업 파일 암호화.
"""

import os
import sys
import json
import hashlib
import stat
from pathlib import Path
from base64 import b64encode, b64decode

try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    HAS_CRYPTO = True
except ImportError:
    HAS_CRYPTO = False

_IS_WINDOWS = sys.platform == "win32"

KEY_DIR = Path.home() / ".meeting-recorder" / ".keys"
MASTER_KEY_FILE = KEY_DIR / "master.key"

if _IS_WINDOWS:
    import ctypes
    import ctypes.wintypes

    class _DPAPI:
        """Windows DPAPI 래퍼."""

        class DATA_BLOB(ctypes.Structure):
            _fields_ = [
                ("cbData", ctypes.wintypes.DWORD),
                ("pbData", ctypes.POINTER(ctypes.c_char)),
            ]

        @staticmethod
        def protect(data: bytes) -> bytes:
            blob_in = _DPAPI.DATA_BLOB()
            blob_in.cbData = len(data)
            blob_in.pbData = ctypes.cast(ctypes.create_string_buffer(data, len(data)),
                                          ctypes.POINTER(ctypes.c_char))
            blob_out = _DPAPI.DATA_BLOB()

            ok = ctypes.windll.crypt32.CryptProtectData(
                ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out)
            )
            if not ok:
                raise OSError("DPAPI CryptProtectData failed")

            result = ctypes.string_at(blob_out.pbData, blob_out.cbData)
            ctypes.windll.kernel32.LocalFree(blob_out.pbData)
            return result

        @staticmethod
        def unprotect(data: bytes) -> bytes:
            blob_in = _DPAPI.DATA_BLOB()
            blob_in.cbData = len(data)
            blob_in.pbData = ctypes.cast(ctypes.create_string_buffer(data, len(data)),
                                          ctypes.POINTER(ctypes.c_char))
            blob_out = _DPAPI.DATA_BLOB()

            ok = ctypes.windll.crypt32.CryptUnprotectData(
                ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out)
            )
            if not ok:
                raise OSError("DPAPI CryptUnprotectData failed")

            result = ctypes.string_at(blob_out.pbData, blob_out.cbData)
            ctypes.windll.kernel32.LocalFree(blob_out.pbData)
            return result
else:
    _DPAPI = None


class EncryptionManager:
    def __init__(self):
        self._master_key = None
        KEY_DIR.mkdir(parents=True, exist_ok=True)
        if not _IS_WINDOWS:
            try:
                KEY_DIR.chmod(stat.S_IRWXU)
            except OSError:
                pass

    def initialize(self):
        if MASTER_KEY_FILE.exists():
            self._load_master_key()
        else:
            self._generate_master_key()

    def _generate_master_key(self):
        self._master_key = os.urandom(32)
        if _IS_WINDOWS and _DPAPI is not None:
            protected = _DPAPI.protect(self._master_key)
            MASTER_KEY_FILE.write_bytes(protected)
        else:
            MASTER_KEY_FILE.write_bytes(self._master_key)
            try:
                MASTER_KEY_FILE.chmod(stat.S_IRUSR | stat.S_IWUSR)
            except OSError:
                pass

    def _load_master_key(self):
        protected = MASTER_KEY_FILE.read_bytes()
        if _IS_WINDOWS and _DPAPI is not None:
            self._master_key = _DPAPI.unprotect(protected)
        else:
            self._master_key = protected

    def encrypt_file(self, src_path, dst_path=None):
        if not HAS_CRYPTO:
            raise ImportError("cryptography 패키지 필요: pip install cryptography")
        if self._master_key is None:
            self.initialize()

        src = Path(src_path)
        dst = Path(dst_path) if dst_path else src.with_suffix(src.suffix + ".enc")

        plaintext = src.read_bytes()
        nonce = os.urandom(12)
        aesgcm = AESGCM(self._master_key)
        ciphertext = aesgcm.encrypt(nonce, plaintext, None)

        with open(dst, "wb") as f:
            f.write(b"MR_ENC\x01")  # magic + version
            f.write(nonce)
            f.write(ciphertext)

        return str(dst)

    def decrypt_file(self, src_path, dst_path=None):
        if not HAS_CRYPTO:
            raise ImportError("cryptography 패키지 필요: pip install cryptography")
        if self._master_key is None:
            self.initialize()

        src = Path(src_path)
        dst = Path(dst_path) if dst_path else src.with_suffix("")

        data = src.read_bytes()
        if data[:6] != b"MR_ENC" or data[6:7] != b"\x01":
            raise ValueError("유효하지 않은 암호화 파일")

        nonce = data[7:19]
        ciphertext = data[19:]
        aesgcm = AESGCM(self._master_key)
        plaintext = aesgcm.decrypt(nonce, ciphertext, None)

        Path(dst).write_bytes(plaintext)
        return str(dst)

    def encrypt_bytes(self, data: bytes) -> bytes:
        if not HAS_CRYPTO:
            raise ImportError("cryptography 패키지 필요")
        if self._master_key is None:
            self.initialize()

        nonce = os.urandom(12)
        aesgcm = AESGCM(self._master_key)
        ciphertext = aesgcm.encrypt(nonce, data, None)
        return b"MR_ENC\x01" + nonce + ciphertext

    def decrypt_bytes(self, data: bytes) -> bytes:
        if not HAS_CRYPTO:
            raise ImportError("cryptography 패키지 필요")
        if self._master_key is None:
            self.initialize()

        if data[:7] != b"MR_ENC\x01":
            raise ValueError("유효하지 않은 암호화 데이터")

        nonce = data[7:19]
        ciphertext = data[19:]
        aesgcm = AESGCM(self._master_key)
        return aesgcm.decrypt(nonce, ciphertext, None)

    def file_checksum(self, path):
        h = hashlib.sha256()
        with open(path, "rb") as f:
            while True:
                chunk = f.read(8192)
                if not chunk:
                    break
                h.update(chunk)
        return h.hexdigest()

    def verify_model(self, model_path, expected_hash):
        actual = self.file_checksum(model_path)
        return actual == expected_hash

    @staticmethod
    def secure_delete(path):
        p = Path(path)
        if not p.exists():
            return
        if p.is_file():
            size = p.stat().st_size
            with open(p, "r+b") as f:
                f.write(os.urandom(size))
                f.flush()
                os.fsync(f.fileno())
            p.unlink()
        elif p.is_dir():
            import shutil
            for f in p.rglob("*"):
                if f.is_file():
                    EncryptionManager.secure_delete(f)
            shutil.rmtree(p, ignore_errors=True)
