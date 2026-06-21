"""
Carving hot-path benchmark (Sprint 3, item 2.5 — "measure, don't guess").

A full disk scan reads the drive and runs `_scan_block_for_matches` over every
block. The current matcher loops over each of the ~40 signatures calling
`bytes.find` — i.e. ~40 linear C scans of every block, even though almost all
bytes match nothing. This script measures that cost on synthetic blocks and
compares candidate single-pass matchers, asserting they return *identical*
results before reporting their speed.

Run:  .venv\\Scripts\\python.exe bench\\bench_carving.py
"""
import hashlib
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import random  # noqa: E402

import core.carving_engine as ce  # noqa: E402

try:
    import ahocorasick  # C-extension Aho-Corasick
except ImportError:
    ahocorasick = None

SEED = 20240620
BLOCK = 1024 * 1024
N_BLOCKS = 64
PLANTED_PER_BLOCK = 24  # sparse, realistic-ish signature density
REPEATS = 5

rnd = random.Random(SEED)
SIGS = list(ce.FILE_SIGNATURES.keys())


def make_block(size, n_planted):
    buf = bytearray(rnd.randbytes(size))
    for _ in range(n_planted):
        sig = rnd.choice(SIGS)
        pos = rnd.randrange(0, size - len(sig))
        buf[pos:pos + len(sig)] = sig
    # plant a few container headers too (RIFF/WAVE, ftyp/M4A)
    for header in (b"RIFF\x24\x08\x00\x00WAVE", b"\x00\x00\x00\x20ftypM4A "):
        pos = rnd.randrange(0, size - len(header))
        buf[pos:pos + len(header)] = header
    return bytes(buf)


# ---- Candidate B: single-pass regex (lookahead alternation), cached ----------
_RX_CACHE = {}


def regex_scan(block, base_offset, direct_sigs, container_patterns):
    matches = []
    if direct_sigs:
        key = frozenset(direct_sigs)
        rx = _RX_CACHE.get(key)
        if rx is None:
            rx = re.compile(b"(?=(" + b"|".join(re.escape(s) for s in direct_sigs) + b"))")
            _RX_CACHE[key] = rx
        for m in rx.finditer(block):
            matches.append((base_offset + m.start(), direct_sigs[m.group(1)]))
    for pattern, offset_delta, dispatcher in container_patterns:
        pos = 0
        plen = len(pattern)
        while True:
            i = block.find(pattern, pos)
            if i < 0:
                break
            file_pos = i + offset_delta
            if file_pos >= 0 and file_pos + 32 <= len(block):
                info = dispatcher(block[file_pos:file_pos + 32])
                if info is not None:
                    matches.append((base_offset + file_pos, info))
            pos = i + plen
    matches.sort(key=lambda x: x[0])
    return matches


# ---- Candidate C: Aho-Corasick C extension, cached (latin1 byte mapping) -----
_AHO_CACHE = {}


def aho_scan(block, base_offset, direct_sigs, container_patterns):
    matches = []
    if direct_sigs:
        key = frozenset(direct_sigs)
        A = _AHO_CACHE.get(key)
        if A is None:
            A = ahocorasick.Automaton()
            for sig in direct_sigs:
                A.add_word(sig.decode("latin1"), (len(sig), direct_sigs[sig]))
            A.make_automaton()
            _AHO_CACHE[key] = A
        for end_idx, (slen, info) in A.iter(block.decode("latin1")):
            matches.append((base_offset + end_idx - slen + 1, info))
    for pattern, offset_delta, dispatcher in container_patterns:
        pos = 0
        plen = len(pattern)
        while True:
            i = block.find(pattern, pos)
            if i < 0:
                break
            file_pos = i + offset_delta
            if file_pos >= 0 and file_pos + 32 <= len(block):
                info = dispatcher(block[file_pos:file_pos + 32])
                if info is not None:
                    matches.append((base_offset + file_pos, info))
            pos = i + plen
    matches.sort(key=lambda x: x[0])
    return matches


def bench(fn, blocks, index):
    direct, containers = index
    best = float("inf")
    for _ in range(REPEATS):
        t0 = time.perf_counter()
        total = 0
        for b in blocks:
            total += len(fn(b, 0, direct, containers))
        dt = time.perf_counter() - t0
        best = min(best, dt)
    mb = (BLOCK * len(blocks)) / (1024 * 1024)
    return best, mb / best, total


def main():
    print(f"Building {N_BLOCKS} x {BLOCK // 1024} KB synthetic blocks "
          f"({N_BLOCKS * BLOCK // (1024 * 1024)} MB)…")
    blocks = [make_block(BLOCK, PLANTED_PER_BLOCK) for _ in range(N_BLOCKS)]

    scenarios = {
        "all types": ce._build_scan_index(),
        "JPEG only": ce._build_scan_index(["JPEG"]),
        "audio set": ce._build_scan_index(["MP3", "FLAC", "OGG", "WAV", "M4A"]),
    }

    candidates = [("regex single-pass", regex_scan)]
    if ahocorasick is not None:
        candidates.append(("aho-corasick (C) ", aho_scan))
    else:
        print("  (pyahocorasick not installed — skipping that candidate)")

    for label, index in scenarios.items():
        direct, containers = index
        t_cur, mbps_cur, n = bench(ce._scan_block_for_matches, blocks, index)
        print(f"\n[{label}]  direct sigs={len(direct)}  matches/run={n}")
        print(f"  current (per-sig find): {mbps_cur:7.1f} MB/s  ({t_cur * 1000:7.1f} ms)")
        for cand_label, fn in candidates:
            # Equivalence gate: candidate must match current exactly.
            mismatch = False
            for b in blocks:
                a = ce._scan_block_for_matches(b, 0, direct, containers)
                c = fn(b, 0, direct, containers)
                if a != c:
                    mismatch = True
                    print(f"  {cand_label}: MISMATCH (current={len(a)} cand={len(c)}) — NOT equivalent")
                    break
            if mismatch:
                continue
            t_c, mbps_c, _ = bench(fn, blocks, index)
            speedup = t_cur / t_c if t_c else 0
            print(f"  {cand_label}    : {mbps_c:7.1f} MB/s  ({t_c * 1000:7.1f} ms)  -> {speedup:.2f}x")

    # ---- Hashing micro-benchmark (item 2.3) ----
    print("\nHashing throughput (4 MB buffer):")
    buf = rnd.randbytes(4 * 1024 * 1024)
    for algo in ("md5", "sha1", "blake2b", "sha256"):
        best = float("inf")
        for _ in range(REPEATS):
            t0 = time.perf_counter()
            hashlib.new(algo, buf).hexdigest()
            best = min(best, time.perf_counter() - t0)
        print(f"  {algo:8s}: {4 / best:7.1f} MB/s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
