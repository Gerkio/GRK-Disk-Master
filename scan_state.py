"""
Scan checkpoint persistence for pause/resume.

Each carving session writes a JSON snapshot to
    %APPDATA%\\GRKDataRecovery\\scans\\<disk_idx>_<started>.json

State schema (versioned):
    {
        "version": 1,
        "disk":    {"index": int, "model": str, "size": int},
        "config":  {"start_byte": int, "end_byte": int,
                     "allowed_types": [str, ...],
                     "n_workers": int, "block_mb": int},
        "progress":{"bytes_read": int, "files_found": int,
                     "started": float, "elapsed_s": float},
        "found":   [ {sector, offset, type, ext, size, valid, md5, category}, ... ],
        "status":  "paused" | "cancelled" | "done" | "running"
    }
"""
from __future__ import annotations

import os
import json
import time
import glob
from typing import Optional


VERSION = 1


def _scans_dir() -> str:
    base = os.environ.get('APPDATA') or os.path.expanduser('~')
    d = os.path.join(base, 'GRKDataRecovery', 'scans')
    try:
        os.makedirs(d, exist_ok=True)
    except OSError:
        pass
    return d


def make_path(disk_index: int, started: float) -> str:
    fname = f'{disk_index}_{int(started)}.json'
    return os.path.join(_scans_dir(), fname)


def save(state: dict) -> Optional[str]:
    """Persist a state dict. Returns the path on success."""
    state.setdefault('version', VERSION)
    disk = state.get('disk') or {}
    progress = state.get('progress') or {}
    path = make_path(int(disk.get('index', 0)),
                       float(progress.get('started', time.time())))
    try:
        # Atomic-ish: write to .tmp then rename
        tmp = path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(state, f, ensure_ascii=False, indent=2,
                        default=lambda o: str(o))
        os.replace(tmp, path)
        return path
    except OSError:
        return None


def load(path: str) -> Optional[dict]:
    try:
        with open(path, 'r', encoding='utf-8') as f:
            d = json.load(f)
        if isinstance(d, dict) and d.get('version') == VERSION:
            return d
    except (OSError, json.JSONDecodeError):
        pass
    return None


def list_for_disk(disk_index: Optional[int] = None) -> list[dict]:
    """Return [{path, mtime, ...summary fields...}] sorted newest first."""
    out = []
    for p in glob.glob(os.path.join(_scans_dir(), '*.json')):
        try:
            st = os.stat(p)
        except OSError:
            continue
        d = load(p)
        if not d:
            continue
        idx = d.get('disk', {}).get('index')
        if disk_index is not None and idx != disk_index:
            continue
        prog = d.get('progress', {})
        out.append({
            'path':       p,
            'mtime':      st.st_mtime,
            'disk_index': idx,
            'disk_model': d.get('disk', {}).get('model', '—'),
            'disk_size':  d.get('disk', {}).get('size', 0),
            'started':    prog.get('started', 0),
            'bytes_read': prog.get('bytes_read', 0),
            'files_found': prog.get('files_found', 0),
            'status':     d.get('status', '?'),
            'config':     d.get('config', {}),
        })
    out.sort(key=lambda e: e['mtime'], reverse=True)
    return out


def delete(path: str) -> bool:
    try:
        os.remove(path)
        return True
    except OSError:
        return False


def prune(max_keep: int = 20):
    """Keep only the `max_keep` most recent checkpoints overall."""
    items = list_for_disk()  # all disks, newest first
    for it in items[max_keep:]:
        delete(it['path'])
