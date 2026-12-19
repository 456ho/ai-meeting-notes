"""자동 업데이트 — GitHub 기반 델타 업데이트 (변경 파일만 다운로드)."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from urllib.request import urlopen, Request
from urllib.error import URLError

APP_VERSION = "1.0.0"

CONFIG_PATH = Path.home() / ".meeting-recorder" / "update_config.json"
LOCAL_HASH_PATH = Path.home() / ".meeting-recorder" / "file_hashes.json"
OVERLAY_DIR = Path.home() / ".meeting-recorder" / "src_overlay"

def _load_config():
    if CONFIG_PATH.exists():
        try:
            return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}

def _save_config(cfg):
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")

DEFAULT_UPDATE_URL = "https://github.com/456ho/ai-meeting-notes"

def get_update_url():
    cfg = _load_config()
    return cfg.get("update_url", DEFAULT_UPDATE_URL)

def set_update_url(url: str):
    cfg = _load_config()
    cfg["update_url"] = url
    _save_config(cfg)

def _get_repo_info(url: str):
    """GitHub URL에서 owner/repo 추출."""
    url = url.rstrip("/")
    if "github.com/" in url:
        parts = url.split("github.com/")[1].split("/")
        if len(parts) >= 2:
            return parts[0], parts[1].replace(".git", "")
    return None, None

def _github_api(endpoint: str):
    req = Request(
        f"https://api.github.com{endpoint}",
        headers={"Accept": "application/vnd.github.v3+json", "User-Agent": "AIMeetingNotes"}
    )
    with urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))

def _load_local_hashes():
    if LOCAL_HASH_PATH.exists():
        try:
            return json.loads(LOCAL_HASH_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"commit": "", "files": {}}

def _save_local_hashes(data):
    LOCAL_HASH_PATH.parent.mkdir(parents=True, exist_ok=True)
    LOCAL_HASH_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

def _is_newer(remote: str, local: str) -> bool:
    try:
        r_parts = [int(x) for x in remote.split(".")]
        l_parts = [int(x) for x in local.split(".")]
        return r_parts > l_parts
    except Exception:
        return False

def check_for_update(callback=None):
    """업데이트 확인. callback(has_update, version, download_url, description)"""
    def _check():
        try:
            cfg = _load_config()
            update_url = cfg.get("update_url", "")
            if not update_url:
                if callback:
                    callback(False, APP_VERSION, "", "")
                return

            owner, repo = _get_repo_info(update_url)
            if not owner:
                if callback:
                    callback(False, APP_VERSION, "", "Invalid URL")
                return

            release = _github_api(f"/repos/{owner}/{repo}/releases/latest")
            remote_version = release.get("tag_name", "").lstrip("v")
            description = release.get("body", "")

            if not remote_version or not _is_newer(remote_version, APP_VERSION):
                if callback:
                    callback(False, APP_VERSION, "", "")
                return

            download_url = ""
            for asset in release.get("assets", []):
                name = asset.get("name", "").lower()
                if name.endswith(".exe") and "setup" in name:
                    download_url = asset.get("browser_download_url", "")
                    break

            if callback:
                callback(True, remote_version, download_url, description)

        except Exception as e:
            if callback:
                callback(False, APP_VERSION, "", str(e))

    t = threading.Thread(target=_check, daemon=True)
    t.start()

def check_delta_update(callback=None):
    """델타 업데이트 확인. callback(has_update, changed_files, remote_commit)
    changed_files: [{"path": "app.py", "sha": "abc...", "download_url": "..."}]
    """
    def _check():
        try:
            cfg = _load_config()
            update_url = cfg.get("update_url", "")
            if not update_url:
                if callback:
                    callback(False, [], "")
                return

            owner, repo = _get_repo_info(update_url)
            if not owner:
                if callback:
                    callback(False, [], "")
                return

            # 최신 커밋 가져오기
            commits = _github_api(f"/repos/{owner}/{repo}/commits?sha=main&per_page=1")
            if not commits:
                if callback:
                    callback(False, [], "")
                return
            remote_commit = commits[0]["sha"]

            local = _load_local_hashes()
            if local["commit"] == remote_commit:
                if callback:
                    callback(False, [], remote_commit)
                return

            # 소스 파일 목록 가져오기 (tree API)
            tree = _github_api(f"/repos/{owner}/{repo}/git/trees/main?recursive=1")
            py_files = []
            for item in tree.get("tree", []):
                if item["type"] == "blob" and item["path"].endswith(".py"):
                    py_files.append(item)

            # 로컬 해시와 비교
            changed = []
            for f in py_files:
                remote_sha = f["sha"]
                local_sha = local["files"].get(f["path"], "")
                if remote_sha != local_sha:
                    raw_url = f"https://raw.githubusercontent.com/{owner}/{repo}/main/{f['path']}"
                    changed.append({
                        "path": f["path"],
                        "sha": remote_sha,
                        "download_url": raw_url,
                    })

            if callback:
                callback(len(changed) > 0, changed, remote_commit)

        except Exception as e:
            if callback:
                callback(False, [], str(e))

    t = threading.Thread(target=_check, daemon=True)
    t.start()

def apply_delta_update(changed_files, remote_commit, on_progress=None):
    """변경된 파일만 다운로드하여 overlay에 저장."""
    def _apply():
        try:
            total = len(changed_files)
            OVERLAY_DIR.mkdir(parents=True, exist_ok=True)
            local = _load_local_hashes()

            for i, f in enumerate(changed_files):
                path = f["path"]
                url = f["download_url"]

                if on_progress:
                    on_progress("downloading", f"{path} ({i+1}/{total})", int(((i+1) / total) * 100))

                req = Request(url, headers={"User-Agent": "AIMeetingNotes"})
                with urlopen(req, timeout=30) as resp:
                    content = resp.read()

                # overlay 디렉토리에 저장
                dest = OVERLAY_DIR / path
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(content)

                # 설치 디렉토리에도 직접 덮어쓰기 (PyInstaller _internal)
                _overwrite_installed(path, content)

                local["files"][path] = f["sha"]

            local["commit"] = remote_commit
            _save_local_hashes(local)

            # 마지막 업데이트 시간 저장
            from datetime import datetime
            cfg = _load_config()
            cfg["last_update"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            _save_config(cfg)

            if on_progress:
                on_progress("done", f"{total}개 파일 업데이트 완료", 100)

        except Exception as e:
            if on_progress:
                on_progress("error", str(e), 0)

    t = threading.Thread(target=_apply, daemon=True)
    t.start()

def _overwrite_installed(rel_path: str, content: bytes):
    """실행 중인 앱의 src/ 디렉토리에 파일 덮어쓰기."""
    if getattr(sys, 'frozen', False):
        base = Path(sys.executable).parent / "src"
        if not base.exists():
            base = Path(sys.executable).parent / "_internal" / "src"
    else:
        base = Path(__file__).parent.parent
    dest = base / rel_path
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(content)
    except PermissionError:
        pass

def restart_app():
    """앱 자동 재시작."""
    if getattr(sys, 'frozen', False):
        exe = sys.executable
    else:
        exe = sys.executable
        args = [exe] + sys.argv
        subprocess.Popen(args)
        sys.exit(0)
        return
    subprocess.Popen([exe])
    sys.exit(0)

def init_overlay():
    """앱 시작 시 overlay 디렉토리를 sys.path 맨 앞에 추가."""
    if OVERLAY_DIR.exists():
        overlay_str = str(OVERLAY_DIR)
        if overlay_str not in sys.path:
            sys.path.insert(0, overlay_str)

def download_and_install(download_url: str, on_progress=None):
    """풀 설치파일 다운로드 후 실행 (대규모 업데이트용 폴백)."""
    def _download():
        try:
            if on_progress:
                on_progress("downloading", 0)

            req = Request(download_url, headers={"User-Agent": "AIMeetingNotes"})
            with urlopen(req, timeout=300) as resp:
                total = int(resp.headers.get("Content-Length", 0))
                tmp_dir = tempfile.mkdtemp()
                tmp_file = os.path.join(tmp_dir, "AI_Meeting_Notes_Setup.exe")

                downloaded = 0
                with open(tmp_file, "wb") as f:
                    while True:
                        chunk = resp.read(1024 * 256)
                        if not chunk:
                            break
                        f.write(chunk)
                        downloaded += len(chunk)
                        if on_progress and total > 0:
                            pct = int(downloaded / total * 100)
                            on_progress("downloading", pct)

            if on_progress:
                on_progress("installing", 100)

            subprocess.Popen([tmp_file, "/SILENT", "/RESTARTAPPLICATIONS"], shell=False)
            sys.exit(0)

        except Exception as e:
            if on_progress:
                on_progress("error", str(e))

    t = threading.Thread(target=_download, daemon=True)
    t.start()
