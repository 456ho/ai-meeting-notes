"""자동 업데이트 — GitHub Releases 또는 커스텀 URL 기반."""
import json
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from urllib.request import urlopen, Request
from urllib.error import URLError

APP_VERSION = "1.0.0"

CONFIG_PATH = Path.home() / ".meeting-recorder" / "update_config.json"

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

def get_update_url():
    cfg = _load_config()
    return cfg.get("update_url", "")

def set_update_url(url: str):
    cfg = _load_config()
    cfg["update_url"] = url
    _save_config(cfg)

def check_for_update(callback=None):
    """백그라운드에서 업데이트 확인. callback(has_update, version, download_url, description)"""
    def _check():
        try:
            cfg = _load_config()
            update_url = cfg.get("update_url", "")
            if not update_url:
                if callback:
                    callback(False, APP_VERSION, "", "")
                return

            if "github.com" in update_url or "api.github.com" in update_url:
                _check_github(update_url, callback)
            else:
                _check_custom(update_url, callback)
        except Exception as e:
            if callback:
                callback(False, APP_VERSION, "", str(e))

    t = threading.Thread(target=_check, daemon=True)
    t.start()

def _check_github(url: str, callback):
    if "/releases" not in url:
        if url.endswith("/"):
            url = url[:-1]
        api_url = url.replace("github.com", "api.github.com/repos") + "/releases/latest"
    else:
        api_url = url

    req = Request(api_url, headers={"Accept": "application/vnd.github.v3+json", "User-Agent": "AIMeetingNotes"})
    with urlopen(req, timeout=10) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    remote_version = data.get("tag_name", "").lstrip("v")
    description = data.get("body", "")

    if not remote_version or not _is_newer(remote_version, APP_VERSION):
        if callback:
            callback(False, APP_VERSION, "", "")
        return

    download_url = ""
    for asset in data.get("assets", []):
        name = asset.get("name", "").lower()
        if name.endswith(".exe") and "setup" in name:
            download_url = asset.get("browser_download_url", "")
            break

    if callback:
        callback(True, remote_version, download_url, description)

def _check_custom(url: str, callback):
    req = Request(url, headers={"User-Agent": "AIMeetingNotes"})
    with urlopen(req, timeout=10) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    remote_version = data.get("version", "")
    download_url = data.get("download_url", "")
    description = data.get("description", "")

    if not remote_version or not _is_newer(remote_version, APP_VERSION):
        if callback:
            callback(False, APP_VERSION, "", "")
        return

    if callback:
        callback(True, remote_version, download_url, description)

def _is_newer(remote: str, local: str) -> bool:
    try:
        r_parts = [int(x) for x in remote.split(".")]
        l_parts = [int(x) for x in local.split(".")]
        return r_parts > l_parts
    except Exception:
        return False

def download_and_install(download_url: str, on_progress=None):
    """설치파일 다운로드 후 실행."""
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
