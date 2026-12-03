"""Resource sampler (PLAN.md §9.4, R13): GPU/VRAM via NVML + Windows PDH (per process), CPU/RAM via psutil.

Per-process VRAM and GPU engine use come from the Windows GPU performance counters, because NVML's per-process
memory is usually unavailable under WDDM. Only OS-level counters are read; no process memory is touched.
"""

from __future__ import annotations

import re
import statistics
import threading
import time
from dataclasses import dataclass, field

import psutil
import pynvml
import win32pdh

_PID_RE = re.compile(r"pid_(\d+)_")


def _pdh_array(counter) -> dict[str, float]:
    try:
        return win32pdh.GetFormattedCounterArray(counter, win32pdh.PDH_FMT_DOUBLE)
    except Exception:
        return {}


@dataclass
class Sampler:
    targets: dict[str, int]                 # label -> pid
    interval_s: float = 0.25
    samples: list[dict] = field(default_factory=list)

    def __post_init__(self) -> None:
        pynvml.nvmlInit()
        self._gpu = pynvml.nvmlDeviceGetHandleByIndex(0)
        self._q = win32pdh.OpenQuery()
        self._c_mem = win32pdh.AddCounter(self._q, r"\GPU Process Memory(*)\Dedicated Usage")
        self._c_eng = win32pdh.AddCounter(self._q, r"\GPU Engine(*)\Utilization Percentage")
        win32pdh.CollectQueryData(self._q)  # rate counters need two collections
        self._procs = {k: psutil.Process(p) for k, p in self.targets.items()}
        for p in self._procs.values():
            p.cpu_percent(None)
        psutil.cpu_percent(None)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def _one(self) -> dict:
        win32pdh.CollectQueryData(self._q)
        mem = pynvml.nvmlDeviceGetMemoryInfo(self._gpu)
        util = pynvml.nvmlDeviceGetUtilizationRates(self._gpu)
        try:
            power = pynvml.nvmlDeviceGetPowerUsage(self._gpu) / 1000
        except pynvml.NVMLError:
            power = None
        per_pid_vram: dict[int, float] = {}
        for inst, v in _pdh_array(self._c_mem).items():
            m = _PID_RE.search(inst)
            if m:
                pid = int(m.group(1))
                per_pid_vram[pid] = per_pid_vram.get(pid, 0.0) + v
        per_pid_eng: dict[int, float] = {}
        for inst, v in _pdh_array(self._c_eng).items():
            m = _PID_RE.search(inst)
            if m:
                pid = int(m.group(1))
                per_pid_eng[pid] = max(per_pid_eng.get(pid, 0.0), v)  # Task-Manager style: busiest engine
        vm = psutil.virtual_memory()
        s = {
            "t": time.time(),
            "sys": {"cpu_pct": psutil.cpu_percent(None), "ram_used_mb": (vm.total - vm.available) / 2**20,
                    "gpu_vram_used_mb": mem.used / 2**20, "gpu_util_pct": util.gpu, "gpu_power_w": power},
            "proc": {},
        }
        ncpu = psutil.cpu_count()
        for label, p in self._procs.items():
            try:
                s["proc"][label] = {
                    "cpu_pct_of_machine": p.cpu_percent(None) / ncpu,
                    "rss_mb": p.memory_info().rss / 2**20,
                    "vram_mb": per_pid_vram.get(p.pid, 0.0) / 2**20,
                    "gpu_engine_pct": per_pid_eng.get(p.pid, 0.0),
                }
            except psutil.Error:
                s["proc"][label] = None
        return s

    def run_for(self, seconds: float) -> list[dict]:
        t_end = time.perf_counter() + seconds
        time.sleep(self.interval_s)  # let rate counters settle
        while time.perf_counter() < t_end and not self._stop.is_set():
            self.samples.append(self._one())
            time.sleep(self.interval_s)
        return self.samples

    def start(self) -> None:
        self._thread = threading.Thread(target=lambda: self.run_for(1e9), daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(2)

    def close(self) -> None:
        win32pdh.CloseQuery(self._q)
        pynvml.nvmlShutdown()


def _stats(values: list[float]) -> dict:
    v = [x for x in values if x is not None]
    if not v:
        return {}
    v.sort()
    return {"mean": round(statistics.fmean(v), 2), "p95": round(v[min(len(v) - 1, int(0.95 * len(v)))], 2),
            "max": round(v[-1], 2)}


def summarize(samples: list[dict]) -> dict:
    out = {"n": len(samples), "sys": {}, "proc": {}}
    for k in ("cpu_pct", "ram_used_mb", "gpu_vram_used_mb", "gpu_util_pct", "gpu_power_w"):
        out["sys"][k] = _stats([s["sys"][k] for s in samples])
    labels = {lab for s in samples for lab in s["proc"]}
    for lab in sorted(labels):
        rows = [s["proc"][lab] for s in samples if s["proc"].get(lab)]
        out["proc"][lab] = {k: _stats([r[k] for r in rows]) for k in ("cpu_pct_of_machine", "rss_mb", "vram_mb", "gpu_engine_pct")}
    return out
