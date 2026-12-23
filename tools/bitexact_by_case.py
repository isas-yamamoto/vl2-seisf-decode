#!/usr/bin/env python3
"""
Archive-wide bit-exact failure rates for all three page-readout cases.

Every SEISF frame (vkg.1-29) whose 108-byte engineering header also occurs in
VUS (vkg.47-56) is decoded and its 2048 science bits are compared with VUS.
Results are grouped by matv: <503, =503 and >503.

If a header has several distinct VUS frames, a match with any of them counts.
An isolated base (no other accepted base a multiple of 224 halfwords away in
the same record) that fails the comparison is treated as a coincidental header
match: it is left out of the rate and reported separately as "excluded".

  python3 tools/bitexact_by_case.py                 # full archive
  python3 tools/bitexact_by_case.py --files 1 2     # selected SEISF files
  python3 tools/bitexact_by_case.py --workers 4

Output: out/bitexact_by_case.json (totals and the list of failing frames).
"""

from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import os
import sys
from collections import Counter
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from seisf_decode import (  # noqa: E402
    estimate_q_from_matv,
    iter_seisf_frames,
    map_unscramble_best_vs_ref,
)
from vkg_format import open_vkg  # noqa: E402
from vus_decode import make_bit_stream  # noqa: E402

UTIG = ROOT / "utig"
OUT_JSON = ROOT / "out" / "bitexact_by_case.json"
CASES = ("matv<503", "matv=503", "matv>503")
VUS_FILES = range(47, 57)

# 108-byte header -> distinct 450-byte VUS frames. Inherited by forked
# workers; built by load_vus() in each worker under other start methods.
VUS: Dict[bytes, List[bytes]] = {}


def load_vus() -> None:
    if VUS:
        return
    for n in VUS_FILES:
        _, subgroups = open_vkg(str(UTIG / f"vkg.{n}"))
        for hdr, body in subgroups:
            rlen = hdr.record_length
            for pos in range(0, len(body) - rlen + 1, rlen):
                for j in range(0, (rlen // 450) * 450, 450):
                    frame = bytes(body[pos + j : pos + j + 450])
                    frames = VUS.setdefault(frame[:108], [])
                    if frame not in frames:
                        frames.append(frame)


def scan_file(n: int) -> Tuple[int, Counter, List[dict]]:
    counts: Counter = Counter()
    fails: List[dict] = []
    path = str(UTIG / f"vkg.{n}")
    for loc, hs, header, chained in iter_seisf_frames(path):
        frames = VUS.get(bytes(header))
        if not frames:
            continue
        base = loc.halfword_offset
        _q, matv = estimate_q_from_matv(hs, base)
        case = CASES[(matv >= 503) + (matv > 503)]
        mism = 2048
        for frame in frames:
            _bits, m, _mode = map_unscramble_best_vs_ref(
                hs,
                base,
                make_bit_stream(frame)[648 : 648 + 2048],
                record_halfwords=loc.record_halfwords,
                trailing_all_ones=loc.trailing_all_ones,
            )
            mism = min(mism, m)
            if mism == 0:
                break
        if mism and not chained:
            counts[case, "excluded"] += 1
            continue
        counts[case, "checked"] += 1
        if mism:
            counts[case, "failed"] += 1
            fails.append(
                {
                    "file": f"vkg.{n}",
                    "sg": loc.subgroup,
                    "rec": loc.record_index,
                    "base": base,
                    "matv": matv,
                    "mism": mism,
                }
            )
    return n, counts, fails


def main() -> int:
    ap = argparse.ArgumentParser(description="Bit-exact failure rate per readout case")
    ap.add_argument("--files", type=int, nargs="+", default=list(range(1, 30)))
    ap.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    args = ap.parse_args()

    missing = [
        f"vkg.{n}"
        for n in [*args.files, *VUS_FILES]
        if not (UTIG / f"vkg.{n}").is_file()
    ]
    if missing:
        print(f"missing under {UTIG}: {', '.join(missing)}", file=sys.stderr)
        return 1

    load_vus()
    total: Counter = Counter()
    fails: List[dict] = []
    method = "fork" if sys.platform.startswith("linux") else None
    with mp.get_context(method).Pool(args.workers, initializer=load_vus) as pool:
        for n, counts, file_fails in pool.imap_unordered(scan_file, args.files):
            total.update(counts)
            fails += file_fails
            print(f"  vkg.{n} done", file=sys.stderr, flush=True)

    summary = {}
    for case in CASES:
        checked, failed = total[case, "checked"], total[case, "failed"]
        pct = round(100.0 * failed / checked, 3) if checked else None
        summary[case] = {
            "checked": checked,
            "failed": failed,
            "failed_pct": pct,
            "excluded": total[case, "excluded"],
        }
        print(f"{case}: {failed} / {checked} failed ({pct}%), "
              f"{total[case, 'excluded']} excluded")
    fails.sort(key=lambda r: (int(r["file"][4:]), r["sg"], r["rec"], r["base"]))
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(
        json.dumps({"files": args.files, "summary": summary, "failures": fails}, indent=1)
        + "\n",
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
