#!/usr/bin/env python3
"""Fetch the same-transaction create+SELFDESTRUCT (ephemeral contract) population
from Xatu ClickHouse (via the ethpandaops `panda` CLI), from Dencun onward.

This is the population whose destruct mode disappears under EIP-4758 / is banned
by EIP-8141 frames — i.e. the behavior unavailable in Hegotá. Everything is
derived from `default.canonical_execution_traces` alone (create + suicide traces
matched per transaction server-side; no JOINs, which the cluster denies).

Resumable: work is split into fixed 100k-block grid chunks; a chunk that was
fully fetched is skipped on rerun. Rerun the script any time to extend the
dataset to the current head ("live tracking"). Then run report_ephemeral.py.

Usage:
  python3 fetch_ephemeral.py                 # backfill/extend Dencun -> head
  python3 fetch_ephemeral.py --to 20000000   # explicit upper bound
  python3 fetch_ephemeral.py --compact-only  # just rebuild results/*.parquet

Requires: `panda` CLI authenticated; pandas + pyarrow.
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

import pandas as pd

DENCUN = 19_426_587  # mainnet Dencun activation block (2024-03-13), EIP-6780 live
CHUNK = 100_000
CLUSTER = "clickhouse-raw"
BASE = Path(__file__).resolve().parent
CHUNKS = BASE / "chunks"
RESULTS = BASE / "results"
STATE = BASE / "state.json"

# One row per (transaction, address) that is BOTH successfully created and
# successfully self-destructed in that transaction. Rows are deduplicated with
# LIMIT 1 BY (the table has no FINAL; replicas duplicate rows).
EVENTS_SQL = """
SELECT
  block_number,
  transaction_hash,
  if(action_type='suicide', action_from, result_address) AS addr,
  countIf(action_type='create' AND error IS NULL) AS n_create,
  countIf(action_type='suicide' AND error IS NULL) AS n_suicide,
  anyIf(action_from, action_type='create' AND error IS NULL) AS factory,
  anyIf(toUInt32((length(action_init)-2)/2), action_type='create' AND error IS NULL) AS init_bytes,
  anyIf(substring(action_init,1,18), action_type='create' AND error IS NULL) AS init_prefix,
  anyIf(cityHash64(action_init), action_type='create' AND error IS NULL) AS init_hash,
  anyIf(cityHash64(coalesce(result_code,'')), action_type='create' AND error IS NULL) AS code_hash,
  anyIf(toUInt32((length(coalesce(result_code,'0x'))-2)/2), action_type='create' AND error IS NULL) AS code_bytes,
  sumIf(action_value, action_type='suicide' AND error IS NULL) AS sd_value,
  anyIf(action_to, action_type='suicide' AND error IS NULL) AS beneficiary
FROM (
  SELECT * FROM default.canonical_execution_traces
  WHERE meta_network_name='mainnet'
    AND block_number BETWEEN {a} AND {b}
    AND action_type IN ('create','suicide')
  LIMIT 1 BY transaction_hash, internal_index
)
GROUP BY block_number, transaction_hash, addr
HAVING n_create > 0 AND n_suicide > 0
"""

# Per-chunk totals over ALL successful suicides (ephemeral + reused SENDALL),
# for the "share of SELFDESTRUCT traffic" split in the report.
TOTALS_SQL = """
SELECT
  count() AS sd_total,
  uniqExact(transaction_hash) AS sd_txs,
  uniqExact(action_from) AS sd_contracts,
  sum(action_value) AS sd_wei
FROM (
  SELECT transaction_hash, internal_index, action_from, action_value
  FROM default.canonical_execution_traces
  WHERE meta_network_name='mainnet'
    AND block_number BETWEEN {a} AND {b}
    AND action_type = 'suicide' AND error IS NULL
  LIMIT 1 BY transaction_hash, internal_index
)
"""


def ch(sql: str) -> dict:
    """Run a query through panda; strip any non-JSON trailer (upgrade notices)."""
    out = subprocess.run(
        ["panda", "clickhouse", "query-raw", CLUSTER, sql, "-o", "json"],
        capture_output=True, text=True, timeout=600,
    )
    txt = out.stdout
    start, end = txt.find("{"), txt.rfind("}")
    if start < 0 or end < 0:
        raise RuntimeError(f"panda query failed: {out.stderr[:500]} {txt[:500]}")
    return json.loads(txt[start:end + 1])


def head_block() -> int:
    r = ch("SELECT max(block_number) FROM default.canonical_execution_traces "
           "WHERE meta_network_name='mainnet'")
    return int(r["rows"][0][0])


def to_df(res: dict) -> pd.DataFrame:
    return pd.DataFrame(res["rows"], columns=res["columns"])


def fetch_chunk(a: int, b: int) -> None:
    ev = to_df(ch(EVENTS_SQL.format(a=a, b=b)))
    if len(ev):
        for col in ("block_number", "n_create", "n_suicide", "init_bytes",
                    "code_bytes"):
            ev[col] = pd.to_numeric(ev[col])
        # wei values exceed float64 precision; keep the string, add float ETH
        ev["sd_eth"] = ev["sd_value"].astype(float) / 1e18
    ev.to_parquet(CHUNKS / f"events_{a}.parquet", index=False)

    tot = to_df(ch(TOTALS_SQL.format(a=a, b=b)))
    tot.insert(0, "from_block", a)
    tot.insert(1, "to_block", b)
    tot.to_parquet(CHUNKS / f"totals_{a}.parquet", index=False)


def compact() -> None:
    RESULTS.mkdir(exist_ok=True)
    ev_files = sorted(CHUNKS.glob("events_*.parquet"))
    tot_files = sorted(CHUNKS.glob("totals_*.parquet"))
    if not ev_files:
        print("nothing to compact")
        return
    ev = pd.concat([pd.read_parquet(f) for f in ev_files], ignore_index=True)
    ev.sort_values(["block_number", "transaction_hash"], inplace=True)
    ev.to_parquet(RESULTS / "ephemeral_events.parquet", index=False)
    tot = pd.concat([pd.read_parquet(f) for f in tot_files], ignore_index=True)
    tot.sort_values("from_block", inplace=True)
    tot.to_parquet(RESULTS / "suicide_totals.parquet", index=False)
    print(f"compacted: {len(ev):,} events, {len(tot)} chunk totals -> {RESULTS}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="frm", type=int, default=DENCUN)
    ap.add_argument("--to", dest="to", type=int, default=None)
    ap.add_argument("--compact-only", action="store_true")
    args = ap.parse_args()

    CHUNKS.mkdir(exist_ok=True)
    if args.compact_only:
        compact()
        return

    head = args.to or head_block()
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    done = state.get("complete", {})  # grid_start(str) -> fetched_to(int)

    grid = range(args.frm - args.frm % CHUNK, head + 1, CHUNK)
    todo = []
    for g in grid:
        a, b = max(g, args.frm), min(g + CHUNK - 1, head)
        if a > b:
            continue
        if done.get(str(g), -1) >= b:   # fully covered by an earlier run
            continue
        todo.append((g, a, b))

    print(f"range {args.frm:,} -> {head:,}: {len(todo)} chunk(s) to fetch")
    for i, (g, a, b) in enumerate(todo, 1):
        fetch_chunk(a, b)
        done[str(g)] = b
        STATE.write_text(json.dumps({"complete": done, "head": head}, indent=1))
        print(f"[{i}/{len(todo)}] {a:,}-{b:,} done", flush=True)

    compact()


if __name__ == "__main__":
    main()
