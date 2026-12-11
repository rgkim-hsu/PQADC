# -*- coding: utf-8 -*-
"""실행 환경 표시용: GPU·VRAM, Ollama 상태, 외부 네트워크 연결."""
from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import urllib.request

from .config import CFG


def gpu() -> dict | None:
    exe = shutil.which("nvidia-smi")
    if not exe:
        for p in (r"C:\Windows\System32\nvidia-smi.exe",
                  r"C:\Program Files\NVIDIA Corporation\NVSMI\nvidia-smi.exe"):
            if os.path.exists(p):
                exe = p
                break
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "--query-gpu=name,memory.total,memory.used,utilization.gpu",
                              "--format=csv,noheader,nounits"], capture_output=True, text=True,
                             timeout=5, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        name, tot, used, util = [s.strip() for s in out.stdout.strip().splitlines()[0].split(",")]
        return {"name": name, "mem_total_mb": int(tot), "mem_used_mb": int(used), "util_pct": int(util)}
    except Exception:
        return None


def _get(path: str, timeout: float = 2.0):
    with urllib.request.urlopen(CFG["ollama_url"].rstrip("/") + path, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def ollama() -> dict:
    try:
        tags = _get("/api/tags")
        names = [m["name"] for m in tags.get("models", [])]
    except Exception as e:
        return {"ok": False, "error": str(e), "url": CFG["ollama_url"]}
    try:
        ps = _get("/api/ps")
        running = [{"name": m["name"], "size_vram_mb": int(m.get("size_vram", 0) / 2**20)}
                   for m in ps.get("models", [])]
    except Exception:
        running = []
    try:
        ver = _get("/api/version").get("version")
    except Exception:
        ver = None
    need = CFG["models"]
    return {"ok": True, "url": CFG["ollama_url"], "version": ver, "installed": names,
            "running": running,
            "models": {k: {"tag": v, "installed": v in names} for k, v in need.items()}}


def external_connections() -> dict:
    """데모 앱 프로세스의 원격 연결 중 루프백이 아닌 것 (Ollama 호출은 127.0.0.1)."""
    try:
        import psutil
    except ImportError:
        return {"available": False}
    pids = {os.getpid()}
    ext, closed, local = [], [], 0
    for pid in pids:
        try:
            pr = psutil.Process(pid)
            conns = (pr.net_connections if hasattr(pr, "net_connections") else pr.connections)(kind="inet")
        except Exception:
            continue
        for c in conns:
            if not c.raddr:
                continue
            ip = c.raddr.ip
            if ip.startswith("127.") or ip in ("::1", "localhost"):
                local += 1
            elif c.status in ("ESTABLISHED", "SYN_SENT"):
                ext.append(f"{ip}:{c.raddr.port} ({c.status})")
            else:
                closed.append(f"{ip}:{c.raddr.port} ({c.status})")
    return {"available": True, "external": sorted(set(ext)), "closed": sorted(set(closed)), "loopback": local}


def host() -> dict:
    return {"os": f"{platform.system()} {platform.release()} ({platform.version()})",
            "machine": platform.machine(), "python": platform.python_version(),
            "node": platform.node()}
