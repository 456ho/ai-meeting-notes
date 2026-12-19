"""배치 완료 감시 → 지속 학습 자동 시작.

현재 실행 중인 batch_calibrate가 끝나면 continuous_learn을 자동 실행합니다.
"""
import subprocess
import sys
import io
import time
import os
from pathlib import Path
from datetime import datetime

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

LOG = Path.home() / ".meeting-recorder" / "auto_learn_log.txt"
BATCH_PID = 15212


def log(msg):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{ts}] {msg}"
    print(line, flush=True)
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def is_pid_alive(pid):
    try:
        result = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}"],
            capture_output=True, text=True, encoding='utf-8', errors='replace'
        )
        return str(pid) in result.stdout
    except Exception:
        return False


def main():
    log(f"=== Auto Learn Watcher Started ===")
    log(f"Watching batch PID {BATCH_PID}, will start continuous_learn when it finishes")

    while is_pid_alive(BATCH_PID):
        log(f"  Batch PID {BATCH_PID} still running, checking again in 60s...")
        time.sleep(60)

    log(f"Batch PID {BATCH_PID} finished!")
    log(f"Starting continuous learning (50/hr, infinite)...")

    script_dir = Path(__file__).parent.parent
    subprocess.run(
        [sys.executable, "-u", "-m", "stt.continuous_learn", "--per-hour", "50"],
        cwd=str(script_dir),
    )


if __name__ == "__main__":
    main()
