"""Real-time local hardware inspection and sovereign model sizing advisor."""

from __future__ import annotations

import ctypes
import os
import platform
import shutil
import subprocess
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from ..config import DATA_DIR


@dataclass
class HardwareSnapshot:
    os_name: str
    os_release: str
    architecture: str
    cpu_model: str
    cpu_cores_logical: int
    ram_total_gb: float
    ram_available_gb: float
    ram_used_pct: float
    gpus: list[dict[str, Any]]
    vram_max_gb: float
    disk_path: str
    disk_total_gb: float
    disk_free_gb: float
    acceleration_tier: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _windows_memory_gb() -> tuple[float, float, float]:
    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [
            ("dwLength", ctypes.c_ulong),
            ("dwMemoryLoad", ctypes.c_ulong),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]

    stat = MEMORYSTATUSEX()
    stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
    if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):  # type: ignore[attr-defined]
        total = round(stat.ullTotalPhys / (1024**3), 2)
        avail = round(stat.ullAvailPhys / (1024**3), 2)
        return total, avail, float(stat.dwMemoryLoad)
    return 0.0, 0.0, 0.0


def _read_memory_gb() -> tuple[float, float, float]:
    if os.name == "nt":
        try:
            return _windows_memory_gb()
        except Exception:
            pass
    meminfo = Path("/proc/meminfo")
    if meminfo.exists():
        try:
            vals: dict[str, int] = {}
            for line in meminfo.read_text(encoding="utf-8", errors="ignore").splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    num = int(v.strip().split()[0])
                    vals[k] = num
            total_kb = vals.get("MemTotal", 0)
            avail_kb = vals.get("MemAvailable", vals.get("MemFree", 0))
            if total_kb > 0:
                used_pct = round(100.0 * (total_kb - avail_kb) / total_kb, 1)
                return round(total_kb / (1024**2), 2), round(avail_kb / (1024**2), 2), used_pct
        except Exception:
            pass
    return 0.0, 0.0, 0.0


@lru_cache(maxsize=1)
def _cached_cpu_and_gpus() -> tuple[str, list[dict[str, Any]], float]:
    cpu_name = platform.processor() or platform.machine() or "Unknown CPU"
    gpus: list[dict[str, Any]] = []
    max_vram = 0.0

    if os.name == "nt":
        try:
            ps_cmd = (
                "$c=(Get-CimInstance Win32_Processor | Select-Object -First 1 -ExpandProperty Name);"
                "$g=Get-CimInstance Win32_VideoController | ForEach-Object { \"$($_.Name)|$($_.AdapterRAM)|$($_.DriverVersion)\" };"
                "Write-Output \"CPU::$c\"; $g | ForEach-Object { Write-Output \"GPU::$_\" }"
            )
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps_cmd],
                capture_output=True,
                text=True,
                timeout=4,
                check=False,
            )
            if proc.returncode == 0:
                for line in proc.stdout.splitlines():
                    if line.startswith("CPU::") and line[5:].strip():
                        cpu_name = line[5:].strip()
                    elif line.startswith("GPU::"):
                        parts = line[5:].split("|", 2)
                        name = parts[0].strip()
                        try:
                            vram_gb = round(int(parts[1].strip()) / (1024**3), 2) if len(parts) > 1 and parts[1].strip() else 0.0
                        except Exception:
                            vram_gb = 0.0
                        drv = parts[2].strip() if len(parts) > 2 else ""
                        if name:
                            gpus.append({"name": name, "vram_gb": vram_gb, "driver": drv})
                            if vram_gb > max_vram:
                                max_vram = vram_gb
        except Exception:
            pass

    nvidia_smi = shutil.which("nvidia-smi")
    if nvidia_smi:
        try:
            proc = subprocess.run(
                [nvidia_smi, "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader,nounits"],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                smi_gpus = []
                for line in proc.stdout.strip().splitlines():
                    cols = [c.strip() for c in line.split(",")]
                    if len(cols) >= 2:
                        vram_gb = round(float(cols[1]) / 1024.0, 2)
                        smi_gpus.append({"name": cols[0], "vram_gb": vram_gb, "driver": cols[2] if len(cols) > 2 else ""})
                        max_vram = max(max_vram, vram_gb)
                if smi_gpus:
                    # Prefer nvidia-smi accuracy for NVIDIA adapter while retaining non-NVIDIA adapters
                    others = [g for g in gpus if "nvidia" not in g["name"].lower()]
                    gpus = smi_gpus + others
        except Exception:
            pass

    return cpu_name, gpus, round(max_vram, 2)


def collect_hardware_profile(target_dir: Path | None = None) -> HardwareSnapshot:
    check_path = target_dir if target_dir and target_dir.exists() else DATA_DIR
    if not check_path.exists():
        check_path = Path.cwd()
    disk = shutil.disk_usage(str(check_path))
    ram_total, ram_avail, ram_pct = _read_memory_gb()
    cpu_name, gpus, max_vram = _cached_cpu_and_gpus()

    if max_vram >= 6.0:
        tier = "gpu_mid_vram"
    elif max_vram >= 2.0 and ram_total >= 12.0:
        tier = "hybrid_low_vram_16gb_ram"
    elif ram_total >= 16.0:
        tier = "cpu_16gb_ram"
    else:
        tier = "cpu_constrained"

    return HardwareSnapshot(
        os_name=f"{platform.system()} {platform.release()}",
        os_release=platform.version(),
        architecture=platform.machine(),
        cpu_model=cpu_name,
        cpu_cores_logical=os.cpu_count() or 1,
        ram_total_gb=ram_total,
        ram_available_gb=ram_avail,
        ram_used_pct=ram_pct,
        gpus=gpus,
        vram_max_gb=max_vram,
        disk_path=str(check_path),
        disk_total_gb=round(disk.total / (1024**3), 2),
        disk_free_gb=round(disk.free / (1024**3), 2),
        acceleration_tier=tier,
    )


def recommend_models_for_hardware(hw: HardwareSnapshot) -> list[dict[str, Any]]:
    """Recommend local open-weight models matched to actual host RAM/VRAM without downloading."""
    from .providers import LOCAL_MODEL_CATALOG

    recommendations: list[dict[str, Any]] = []
    for entry in LOCAL_MODEL_CATALOG:
        min_ram = float(entry["min_ram_gb"])
        ideal_vram = float(entry["ideal_vram_gb"])
        disk_gb = float(entry["disk_size_gb"])
        if hw.disk_free_gb < disk_gb + 5.0:
            fit = "insufficient_disk"
            note = f"Needs ~{disk_gb:.1f} GB model storage + headroom."
        elif hw.ram_total_gb >= min_ram and hw.vram_max_gb >= ideal_vram:
            fit = "recommended_gpu_hybrid"
            note = "Fits comfortably in system RAM with partial/full GPU offload."
        elif hw.ram_total_gb >= min_ram:
            fit = "compatible_cpu_ram"
            note = (
                f"Fits in {hw.ram_total_gb:.1f} GB system RAM; runs primarily on CPU "
                f"(exceeds {hw.vram_max_gb:.1f} GB VRAM for full GPU residency)."
            )
        else:
            fit = "not_recommended"
            note = f"Requires at least {min_ram:.0f} GB system RAM for stable execution."

        recommendations.append({
            **entry,
            "hardware_fit": fit,
            "hardware_note": note,
        })
    return recommendations
