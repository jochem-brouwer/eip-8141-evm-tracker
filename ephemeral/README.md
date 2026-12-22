# Ephemeral-contract tracking (the Hegotá-unavailable SELFDESTRUCT population)

Tracks every mainnet contract that is **created and self-destructed in the same
transaction** since Dencun (block 19,426,587, where EIP-6780 made same-tx
creation the *only* case in which SELFDESTRUCT still deletes). This is exactly
the behavior that disappears in Hegotá under the "ship EIP-4758, drop the
EIP-8141 frame ban" proposal — the SENDALL mode survives, the destruct mode
does not — so this dataset is the live measure of who is impacted.

Companion write-up: `EIPs/eip-8141-selfdestruct-impact.md` §7a.

## Scripts

- `fetch_ephemeral.py` — pulls the data from Xatu ClickHouse
  (`default.canonical_execution_traces` on `clickhouse-raw`, via the
  authenticated `panda` CLI). Matches `create` and `suicide` traces per
  transaction server-side with a GROUP BY (the cluster denies JOINs) and
  dedupes replica duplicates with `LIMIT 1 BY transaction_hash,
  internal_index`. Works in fixed 100k-block grid chunks (~2 s each),
  recorded in `state.json`, so **rerunning it only fetches new blocks** —
  that is the live-tracking loop. Writes `chunks/*.parquet` and compacts to
  `results/ephemeral_events.parquet` (one row per event: block, tx, address,
  factory, initcode size/prefix/hash, deployed-code size/hash, destructed
  value, beneficiary) and `results/suicide_totals.parquet` (per-chunk totals
  over *all* successful SELFDESTRUCTs, for the ephemeral-vs-reused split).
- `report_ephemeral.py` — classifies every event into the four Hegotá impact
  classes (recycled = hard-broken; force_send / jit / template = keep working
  but degraded; thresholds documented in the script header) and writes
  `results/ephemeral_report.md` plus
  `results/ephemeral_events_classified.parquet`.

## Rerunning (live tracking)

```sh
# run from the live working copy (this tracker copy is for reference; the
# dataset, chunks/ and state.json live in mainnet-bytecode/ephemeral/)
cd /media/jochem/research-disk/mainnet-bytecode/ephemeral
# use that repo's venv (system python3 has no pandas/pyarrow)
../.venv/bin/python fetch_ephemeral.py     # extends the dataset to the current head
../.venv/bin/python report_ephemeral.py    # regenerates results/ephemeral_report.md
```

Rerun before each fork-planning checkpoint (Glamsterdam activation, Hegotá
client releases). A full backfill from scratch takes a few minutes; an
incremental update, seconds. If the trace table backfills or re-orgs history
(it should not — it is canonical), delete the affected `chunks/events_*.parquet`
and the matching `state.json` entries and rerun.

## Semantics notes

- Dates in the report are linear interpolations from block numbers (two
  anchors in `report_ephemeral.py`), accurate to within hours.
- "Recycled" is measured within the dataset: an address with >1 lifetime
  event. An address recycled only before Dencun, or destined to be recycled
  after the data ends, is not counted — the recycled share is a lower bound.
- `sd_value` is the wei string as summed over that address's suicide traces in
  the transaction; `sd_eth` is its float approximation.
- Factory identities in the report's label column were resolved via Sourcify
  on 2026-12-20 (`LABELS` in `report_ephemeral.py`); extend that map as new
  factories show up.
