#!/usr/bin/env python3
"""Aggregate the dataset produced by fetch_ephemeral.py into the Hegotá impact
report: how much same-tx create+SELFDESTRUCT (ephemeral contract) behavior
exists since Dencun, who drives it, and which part becomes unavailable when
EIP-4758 ships (destruct mode gone) vs merely more expensive.

Classification per event (priority order):
  recycled   - the address hosts more than one create+destroy event in the
               dataset. These flows REQUIRE deletion (the next cycle would
               collide, EIP-684): hard-broken under 4758 / in 8141 frames.
  force_send - initcode <= 25 bytes (0x73<addr>ff force-send, 0x41ff pay-
               coinbase, variants) at a fresh address: under 4758 the transfer
               still works (SENDALL fires in the constructor); it just leaves
               an empty nonce-1 account. Degraded, not broken.
  jit        - from a factory with high initcode diversity (per-transaction
               code, intent executors): works as CREATE-and-abandon under
               4758 but pays full state gas per execution. Degraded; TCREATE
               (EIP-8360) is the designed fix.
  template   - fixed-code sweepers etc. at (so far) unrecycled addresses:
               works under 4758 with a one-off corpse per address; operators
               should migrate to persistent sweeper proxies.

Usage: python3 report_ephemeral.py  (after fetch_ephemeral.py; writes
results/ephemeral_report.md and prints the summary)
"""

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

BASE = Path(__file__).resolve().parent
RESULTS = BASE / "results"

DENCUN = 19_426_587
# two time anchors for approximate block->date (slot time + missed slots)
T0 = (DENCUN, datetime(2024, 3, 13, 13, 55, tzinfo=timezone.utc))
T1 = (26_680_374, datetime(2026, 12, 21, 18, 0, tzinfo=timezone.utc))
SPB = (T1[1] - T0[1]).total_seconds() / (T1[0] - T0[0])  # seconds per block

LABELS = {  # Sourcify / manual identification (2026-12-20)
    "0x7c5a71c9fefbc7691f9d4ac7baf70c743792f716": "Factory (verified; deposit-sweep farm)",
    "0xbccfef37a529c1e9244b5c63ddb6cc5ee74938bb": "zero-value address recycler (token sweeps)",
    "0x0ace98069f75358b01966fdf453be41ed0bf6fcb": "EphemeralFactory (verified; JIT intent executors)",
    "0xf2455a4ea5067da02e057315331aae905db6df0a": "Solady forceSafeTransferETH CREATE-fallback dispatcher",
    "0x2f6430e7ddaf95de115c2326d0a48f6863aa644c": "0x41ff builder payments (Titan fee recipient)",
    "0x76ecb32b8941b648c480fba29ee3eeece94a8943": "Factory (verified; sweep farm)",
    "0x6dd1ad99c9f93beb6e3a9ddfa6fbe4827809300e": "Factory (verified; heavy recycler)",
    "0x0000000000004946c0e9f43f4dee607b0ef1fa1c": "CHI gas token",
    "0x0000000000b3f879cb30fe243b4dfee438691c04": "GST2 gas token",
}


def blk_date(b):
    return T0[1] + timedelta(seconds=(b - DENCUN) * SPB)


def main():
    ev = pd.read_parquet(RESULTS / "ephemeral_events.parquet")
    tot = pd.read_parquet(RESULTS / "suicide_totals.parquet")

    ev["date"] = ev["block_number"].map(blk_date)
    ev["year"] = ev["date"].map(lambda d: d.year)
    ev["ym"] = ev["date"].map(lambda d: f"{d.year}-{d.month:02d}")

    # --- recycling: order events per address
    ev.sort_values("block_number", inplace=True)
    ev["cycle"] = ev.groupby("addr").cumcount()
    addr_events = ev.groupby("addr").size()
    recycled_addrs = addr_events[addr_events > 1]

    # --- jit factories: initcode diversity
    fac = ev.groupby("factory").agg(
        events=("addr", "size"), txs=("transaction_hash", "nunique"),
        addrs=("addr", "nunique"), initcodes=("init_hash", "nunique"),
        codes=("code_hash", "nunique"), eth=("sd_eth", "sum"),
        med_init=("init_bytes", "median"),
        first=("date", "min"), last=("date", "max"),
    )
    fac["recycles"] = fac["events"] - fac["addrs"]
    fac["diversity"] = fac["initcodes"] / fac["events"]
    jit_factories = set(fac[(fac.events >= 20) & (fac.diversity > 0.5)
                            & (fac.med_init > 100)].index)

    # --- impact class per event
    def classify(r):
        if addr_events[r.addr] > 1:
            return "recycled (broken under 4758/frames)"
        if r.init_bytes <= 25:
            return "force_send (works; +state-gas corpse)"
        if r.factory in jit_factories:
            return "jit (works; loses economics; wants TCREATE)"
        return "template (works; one-off corpse per address)"
    ev["impact"] = ev.apply(classify, axis=1)

    # --- totals & shares
    tot_all = tot[["sd_total", "sd_txs", "sd_wei"]].astype(float).sum()
    n, ntx, naddr = len(ev), ev.transaction_hash.nunique(), ev.addr.nunique()
    eth = ev.sd_eth.sum()
    days = (ev.date.max() - ev.date.min()).days or 1

    per_year = ev.groupby("year").agg(
        events=("addr", "size"), txs=("transaction_hash", "nunique"),
        addrs=("addr", "nunique"), eth=("sd_eth", "sum"))
    per_class = ev.groupby(["impact", "year"]).size().unstack(fill_value=0)
    class_tot = ev.groupby("impact").agg(
        events=("addr", "size"), eth=("sd_eth", "sum"))

    top = fac.sort_values("events", ascending=False).head(25).copy()
    top["label"] = [LABELS.get(a, "") for a in top.index]

    lines = []
    w = lines.append
    w("# Ephemeral contracts since Dencun — the Hegotá-unavailable population")
    w("")
    w(f"Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC by "
      "`report_ephemeral.py`; data from `fetch_ephemeral.py` "
      f"(blocks {ev.block_number.min():,}–{ev.block_number.max():,}, "
      f"{ev.date.min():%Y-%m-%d} – {ev.date.max():%Y-%m-%d}, dates "
      "approximated linearly from block numbers).")
    w("")
    w("An *event* is one contract successfully created AND self-destructed in "
      "the same transaction — the EIP-6780 deletion population, i.e. the only "
      "SELFDESTRUCT behavior that EIP-4758 removes and the EIP-8141 frame ban "
      "additionally reverts.")
    w("")
    w("## Headline")
    w("")
    w(f"- **{n:,} events** in {ntx:,} transactions at {naddr:,} addresses "
      f"(~{n/days:,.0f}/day average), moving **{eth:,.0f} ETH**")
    sd_total = int(tot_all.sd_total)
    w(f"- All successful SELFDESTRUCTs in the period: {sd_total:,} — "
      f"ephemeral share **{n/sd_total:.1%}** of executions "
      f"(the rest is reused-contract SENDALL, untouched by 4758)")
    w(f"- Recycled addresses: **{len(recycled_addrs):,}** host more than one "
      f"event; **{int((addr_events-1).clip(lower=0).sum()):,} events "
      f"({(n-naddr)/n:.1%})** landed on an address freed by a prior same-tx "
      f"destruct — flows that collide (EIP-684) once deletion is gone. "
      f"Max cycles at one address: {addr_events.max():,}")
    w("")
    w("## Per year")
    w("")
    w(per_year.to_markdown(floatfmt=",.0f"))
    w("")
    w("## Impact classes (what Hegotá changes)")
    w("")
    w(class_tot.to_markdown(floatfmt=",.1f"))
    w("")
    w("Per year:")
    w("")
    w(per_class.to_markdown())
    w("")
    w("## Top 25 factories")
    w("")
    w(top[["label", "events", "txs", "addrs", "recycles", "initcodes",
           "codes", "eth", "med_init", "first", "last"]]
      .to_markdown(floatfmt=",.1f"))
    w("")
    w("## Monthly series (events / ETH)")
    w("")
    monthly = ev.groupby("ym").agg(events=("addr", "size"),
                                   eth=("sd_eth", "sum"))
    w(monthly.to_markdown(floatfmt=",.1f"))
    w("")

    out = RESULTS / "ephemeral_report.md"
    out.write_text("\n".join(lines))
    ev.to_parquet(RESULTS / "ephemeral_events_classified.parquet", index=False)
    print("\n".join(lines[:40]))
    print(f"\nfull report -> {out}")


if __name__ == "__main__":
    main()
