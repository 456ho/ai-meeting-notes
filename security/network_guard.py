"""네트워크 차단 가드: 런타임 외부 통신 금지 검증."""

import socket
import sys


_ALLOWED_HOSTS = {"127.0.0.1", "localhost", "::1", "0.0.0.0", ""}
_IS_WINDOWS = sys.platform == "win32"


def check_no_outbound():
    results = []
    test_hosts = [
        ("api.anthropic.com", 443),
        ("api.openai.com", 443),
        ("huggingface.co", 443),
    ]

    for host, port in test_hosts:
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.settimeout(2)
            s.connect((host, port))
            s.close()
            results.append((host, True, "연결됨 — 차단 필요"))
        except (socket.timeout, ConnectionRefusedError, OSError):
            results.append((host, False, "차단됨"))

    all_blocked = all(not connected for _, connected, _ in results)
    return all_blocked, results


def verify_loopback_only(port):
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(1)
        s.connect(("127.0.0.1", port))
        s.close()
        return True
    except (socket.timeout, ConnectionRefusedError, OSError):
        return False


def get_listening_ports():
    import subprocess
    try:
        if _IS_WINDOWS:
            kwargs = {"creationflags": subprocess.CREATE_NO_WINDOW}
            out = subprocess.check_output(
                ["netstat", "-an"], text=True, timeout=10, **kwargs,
            )
            listening = []
            for line in out.splitlines():
                if "LISTENING" in line:
                    parts = line.split()
                    if len(parts) >= 2:
                        addr = parts[1]
                        host, _, port = addr.rpartition(":")
                        if host not in _ALLOWED_HOSTS and host != "*":
                            listening.append((host, port, "외부 바인딩 감지"))
            return listening
        else:
            out = subprocess.check_output(
                ["ss", "-tlnH"], text=True, timeout=10,
            )
            listening = []
            for line in out.splitlines():
                parts = line.split()
                if len(parts) >= 4:
                    addr = parts[3]
                    host, _, port = addr.rpartition(":")
                    if host not in _ALLOWED_HOSTS and host != "*":
                        listening.append((host, port, "외부 바인딩 감지"))
            return listening
    except Exception:
        return []
