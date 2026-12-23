# Optional inventory tools

Full-archive inventory and probes (not required for everyday decode).

Run from the **repository root** with `utig/` (and optionally `nssdc/`) present:

```bash
python3 tools/bitexact_by_case.py
python3 tools/coverage_dual_archive.py --no-bits
python3 tools/coverage_nssdc.py --no-seisf
python3 tools/probe_vus_only_neighbours.py
```

`bitexact_by_case.py` compares the science bits of every header-matched SEISF frame with VUS and reports failure rates for all three page-readout cases (matv < 503, = 503, > 503). `coverage_dual_archive.py` reports header coverage; its own bit check covers matv < 503 only.

Outputs are written under `out/` (gitignored).
