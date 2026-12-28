"""What this PC has: graphics card, memory, processor and disk space."""

from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import psutil

_cache: tuple[float, dict] | None = None


def _run(cmd: list[str]) -> str:
    try:
        kw = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
        return subprocess.run(cmd, capture_output=True, stdin=subprocess.DEVNULL, encoding="utf-8", errors="replace", timeout=6, **kw).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def cpu_name() -> str:
    try:
        m = re.search(r"model name\s*:\s*(.+)", Path("/proc/cpuinfo").read_text())
        if m:
            return re.sub(r"\((?:R|TM)\)|CPU|@.*|\s{2,}", lambda x: " " if x[0].isspace() else "", m[1]).strip()
    except OSError:
        pass
    name = _run(["/usr/sbin/sysctl", "-n", "machdep.cpu.brand_string"]).strip() if sys.platform == "darwin" else ""
    if sys.platform == "win32":
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
                name = str(winreg.QueryValueEx(k, "ProcessorNameString")[0]).strip()
        except OSError:
            pass
    return name or platform.processor() or platform.machine()


def gpus() -> list[dict]:
    out = []
    exe = shutil.which("nvidia-smi")
    if exe:
        for line in _run([exe, "--query-gpu=name,memory.total,memory.used,utilization.gpu,driver_version", "--format=csv,noheader,nounits"]).splitlines():
            f = [x.strip() for x in line.split(",")]
            if len(f) >= 5 and f[1].isdigit():
                out.append({"name": f[0], "vram_gb": round(int(f[1]) / 1024, 1), "used_gb": round(int(f[2] or 0) / 1024, 1) if f[2].isdigit() else 0.0,
                            "busy": int(f[3]) if f[3].isdigit() else None, "driver": f[4], "vendor": "nvidia"})
    if sys.platform == "darwin" and platform.machine() == "arm64":  # one memory for everything; the system lets graphics have about two thirds of it
        out.append({"name": cpu_name(), "vram_gb": round(psutil.virtual_memory().total / 1024**3 * 2 / 3, 1), "used_gb": 0.0, "busy": None, "driver": "", "vendor": "apple"})
    for card in sorted(Path("/sys/class/drm").glob("card[0-9]")) if sys.platform.startswith("linux") else []:
        try:
            if (card / "device" / "vendor").read_text().strip() == "0x1002":
                total = int((card / "device" / "mem_info_vram_total").read_text()) / 1024**3
                if total > 1:
                    out.append({"name": "AMD graphics", "vram_gb": round(total, 1), "used_gb": round(int((card / "device" / "mem_info_vram_used").read_text()) / 1024**3, 1), "busy": None, "driver": "", "vendor": "amd"})
        except (OSError, ValueError):
            continue
    return out


def threads() -> int:
    """Processor threads for each speech model: enough to be quick, never all of them."""
    cores = psutil.cpu_count(logical=False) or os.cpu_count() or 2
    return max(2, min(6, cores // 2))


def profile(fresh: bool = False) -> dict:
    global _cache
    if _cache and not fresh and time.monotonic() - _cache[0] < 5:
        return _cache[1]
    vm = psutil.virtual_memory()
    g = gpus()
    d = {"cpu": cpu_name(), "cores": psutil.cpu_count(logical=False) or os.cpu_count(), "threads": os.cpu_count(), "cpu_busy": psutil.cpu_percent(),
         "ram_gb": round(vm.total / 1024**3, 1), "ram_free_gb": round(vm.available / 1024**3, 1), "gpus": g, "gpu_gb": max((x["vram_gb"] for x in g), default=0.0),
         "os": f"{platform.system()} {platform.release()}", "python": platform.python_version()}
    _cache = (time.monotonic(), d)
    return d
