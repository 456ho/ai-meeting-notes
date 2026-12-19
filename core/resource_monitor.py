import os
import platform

try:
    import psutil
    _HAS_PSUTIL = True
except ImportError:
    _HAS_PSUTIL = False


def _get_cpu_name():
    name = platform.processor()
    if name:
        return name
    try:
        with open("/proc/cpuinfo") as f:
            for line in f:
                if line.startswith("model name"):
                    return line.split(":", 1)[1].strip()
    except Exception:
        pass
    return platform.machine() or "Unknown"


def _get_ram_gb():
    if _HAS_PSUTIL:
        return round(psutil.virtual_memory().total / (1024**3), 1)
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemTotal"):
                    kb = int(line.split()[1])
                    return round(kb / (1024**2), 1)
    except Exception:
        pass
    return 0


def _get_available_ram_gb():
    if _HAS_PSUTIL:
        return round(psutil.virtual_memory().available / (1024**3), 1)
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemAvailable"):
                    kb = int(line.split()[1])
                    return round(kb / (1024**2), 1)
    except Exception:
        pass
    return 0


def get_system_info():
    ram_total = _get_ram_gb()
    ram_avail = _get_available_ram_gb()
    cpu_name = _get_cpu_name()
    cpu_logical = os.cpu_count() or 1
    cpu_physical = cpu_logical
    if _HAS_PSUTIL:
        cpu_physical = psutil.cpu_count(logical=False) or cpu_logical

    try:
        disk_free = round(os.statvfs("/").f_bavail * os.statvfs("/").f_frsize / (1024**3), 1)
    except Exception:
        disk_free = 0

    return {
        "os": f"{platform.system()} {platform.version()}",
        "cpu": cpu_name,
        "cpu_name": cpu_name,
        "cpu_physical": cpu_physical,
        "cpu_logical": cpu_logical,
        "ram_gb": ram_total,
        "ram_total_gb": ram_total,
        "ram_available_gb": ram_avail,
        "gpu": _detect_gpu(),
        "disk_free_gb": disk_free,
    }


def _detect_gpu():
    try:
        import torch
        if torch.cuda.is_available():
            return {
                "name": torch.cuda.get_device_name(0),
                "vram_gb": round(torch.cuda.get_device_properties(0).total_mem / (1024**3), 1),
            }
    except Exception:
        pass
    return None


def get_resource_snapshot():
    if _HAS_PSUTIL:
        mem = psutil.virtual_memory()
        return {
            "cpu_percent": psutil.cpu_percent(interval=0.1),
            "ram_used_percent": mem.percent,
            "ram_available_gb": round(mem.available / (1024**3), 1),
        }
    total = _get_ram_gb()
    avail = _get_available_ram_gb()
    used_pct = ((total - avail) / total * 100) if total > 0 else 50
    return {
        "cpu_percent": 0,
        "ram_used_percent": round(used_pct, 1),
        "ram_available_gb": avail,
    }


def select_profile(sys_info=None):
    """사용 가능한 리소스에 따라 모델 프로필 선택."""
    if sys_info is None:
        sys_info = get_system_info()

    ram = sys_info["ram_available_gb"]
    has_gpu = sys_info["gpu"] is not None

    if ram >= 12 or has_gpu:
        return "accuracy"
    elif ram >= 6:
        return "balanced"
    else:
        return "speed"


PROFILES = {
    "speed": {
        "stt_realtime": "tiny",
        "stt_final": "base",
        "summary_realtime": "Qwen2.5-0.5B-Instruct",
        "summary_final": "Qwen2.5-0.5B-Instruct",
        "max_ram_percent": 80,
    },
    "balanced": {
        "stt_realtime": "base",
        "stt_final": "medium",
        "summary_realtime": "Qwen2.5-0.5B-Instruct",
        "summary_final": "Qwen2.5-1.5B-Instruct",
        "max_ram_percent": 85,
    },
    "accuracy": {
        "stt_realtime": "base",
        "stt_final": "large-v3",
        "summary_realtime": "Qwen2.5-1.5B-Instruct",
        "summary_final": "Qwen2.5-1.5B-Instruct",
        "max_ram_percent": 90,
    },
}


def should_defer_task():
    """RAM 사용률이 높으면 작업을 보류."""
    snap = get_resource_snapshot()
    profile = select_profile()
    threshold = PROFILES[profile]["max_ram_percent"]
    return snap["ram_used_percent"] > threshold
