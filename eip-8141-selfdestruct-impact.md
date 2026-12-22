# EIP-8141: the SELFDESTRUCT ban in frame transactions — app-layer impact and blast radius

## Context

EIP-8141 (frame transactions, SFI for Hegotá per [eip-8081.md](EIPS/eip-8081.md)) disables `SELFDESTRUCT` inside the new envelope:

> In a frame transaction, executing `SELFDESTRUCT` (`0xFF`) at any call depth reverts the current EVM call frame with empty return data, before it reads the stack or charges gas. Other transaction types are unaffected. ([eip-8141.md:507](EIPS/eip-8141.md#L507))

Mechanics that matter for the app layer:

- It is a **revert of the current call frame**, not an exceptional halt: forwarded gas is returned to the caller ([eip-8141.md:1375](EIPS/eip-8141.md#L1375)). From the caller's view it is indistinguishable from the callee executing `REVERT` with no data.
- It applies at **any call depth**, including inside initcode of a `CREATE`/`CREATE2` launched from a frame, and inside code running for a `TCREATE` account if EIP-8360 ships (see section 7).
- **The balance is not transferred**, even when the opcode is used purely as a balance push ([eip-8141.md:1663](EIPS/eip-8141.md#L1663)).
- Independently, `SELFDESTRUCT` is on the banned-opcode list for the `VERIFY` validation prefix ([eip-8141.md:1098](EIPS/eip-8141.md#L1098)) — a mempool rule, minor by comparison.
- The stated rationale ([eip-8141.md:1371-1377](EIPS/eip-8141.md#L1371-L1377)) is a replay attack: a frame transaction can deploy its own sender; if the sender SELFDESTRUCTs in the same transaction, EIP-6780 deletes it, erasing the nonce increment, and a `tx.nonce == 0` transaction can charge the payer again. Reverting was chosen over exempting `tx.sender` (special case) and over per-frame EIP-6780 (deletion tracking at frame boundaries).

Fork landscape around it:

| EIP | What | Status for the relevant fork |
|---|---|---|
| EIP-8037 / EIP-8246 | state gas; remove remaining SELFDESTRUCT burn | Glamsterdam ([eip-7773.md](EIPS/eip-7773.md)) |
| EIP-8141 | frames; FF reverts in frames | **SFI Hegotá** |
| EIP-4758 | SELFDESTRUCT → SENDALL in all transactions | PFI Hegotá only |
| EIP-5920 | PAY opcode (frame-compatible push payment) | DFI for Hegotá |
| EIP-8360 | TCREATE (native ephemeral contracts) | DFI for Hegotá |

So as scheduled today, **the ban ships without any of its three complements**: no SENDALL unification (4758), no replacement push-payment (5920), no replacement ephemeral primitive (8360).

The post-quantum coupling: an account that upgrades to a PQ wallet gets the ECDSA-disabled delegation `0xef0101 || delegate` — via EIP-8141's own set-delegate operation ([eip-8141.md:739](EIPS/eip-8141.md#L739)) or EIP-7851's `SETSELFDELEGATE` — and such an account can **never send a non-frame transaction again** ([eip-8141.md:1175](EIPS/eip-8141.md#L1175), [eip-8141.md:1731](EIPS/eip-8141.md#L1731)). For these accounts the ban is not "use the other envelope", it is permanent. The same holds for contract senders (`SENDER` frames), and for everyone once ECDSA is eventually retired, which is the point of the migration.

The EIP's Backwards Compatibility covers all of this in one sentence ([eip-8141.md:1663](EIPS/eip-8141.md#L1663)). This document measures what that sentence covers.

Sources: EIPs master `d80f23fc5` (2026-12-18); Xatu `canonical_execution_traces` / `canonical_execution_contracts` (mainnet, via panda ClickHouse, read 2026-12-18; `ETH_MOVER` trace queries and per-contract 2026 traffic 2026-12-19; full post-Dencun ephemeral extraction 2026-12-21 via the rerunnable scripts in `mainnet-bytecode/ephemeral/`, dataset in its `results/`); the local bytecode corpus in `mainnet-bytecode/` (110,937,172 creations, blocks 47,205–26,574,997, 3,038,606 unique runtime codes, 15.4 GB — the EIP-8151 scan corpus); mainnet RPC spot checks and balance reads via publicnode (2026-12-19); contract identities via Sourcify verified metadata (2026-12-19); library sources from GitHub (2026-12-18); [the ephemeral-accounts thread](https://ethereum-magicians.org/t/arguments-for-ephemeral-accounts-and-implementation-approaches/29524) (3 posts, read 2026-12-18). Nothing here was executed on-chain; scanner method and limits in section 5.

## Summary

- Post-EIP-6780, `SELFDESTRUCT` has exactly two remaining uses: **SENDALL** (push the whole balance without running recipient code — the de-facto PAY opcode) and **same-transaction ephemeral contracts** (the EIP-6780-preserved deletion path). The frame ban removes both, in the envelope that is supposed to become the default and, for PQ-upgraded accounts, the only one.
- Usage is growing, not fading. 2026 is SELFDESTRUCT's biggest year on record: 7,734,421 successful executions in ~2.07M transactions, from ~3.65M distinct contracts, moving ~242,000 ETH (section 4). About 89% of current traffic is *reused* SENDALL contracts; ~11% is the same-tx ephemeral pattern (~2,600 tx/day).
- A payment-rail ecosystem of SENDALL forwarder singletons was deployed **in 2026** (timestamp-gated payers, `selfdestruct(calldataload)` movers, batchers on top). The biggest single contract made 1.51M payouts (44,494 ETH) since July 2026, to ~10k distinct recipients — consistent with builder payout infrastructure, which uses SENDALL precisely because a hostile recipient cannot grief it. Every call to these rails reverts in a frame transaction.
- Solady's `SafeTransferLib` — the dominant modern utility library — has four `force*ETH` functions and a `safeMoveETH` that all end in SELFDESTRUCT paths (its `ETH_MOVER` singleton, runtime `0x3d35ff`, is live on mainnet — deployed Aug 2025 and trace-verified **never called**, so the mover-first generation is entirely ahead). In frames the whole fallback chain reverts: mover call reverts, `CREATE` of the 22-byte `PUSH20‖to‖SELFDESTRUCT` contract returns zero because the initcode reverts, and the library reverts. 408 distinct deployed mainnet codes embed the force pattern (509 deployments, 165 of them in 2026); 97% of them compile in the default 100,000-gas first-attempt stipend, which EIP-8037 breaks for the exact recipient it was sized for, routing *more* traffic into the SELFDESTRUCT fallback at Glamsterdam, before the frame ban even lands (section 3). The population was identified via Sourcify: 165 of the 408 are live in 2026 with 7.5M calls, dominated by reward/reflection tokens whose ETH payout is inline with token operations — in frames, a third party can make such a *token itself* partially unusable by planting one reject-all recipient in the holder set (section 3b). Solmate, OpenZeppelin, Solady SSTORE2/ERC4337 are clean (verified).
- Corpus scan: **55,487 unique runtime codes (1.8% of every unique code ever deployed) can execute SELFDESTRUCT from their entry point, carried by 25,101,343 deployments (22.6% of all creations)**. The bulk is the pre-Dencun gas-token and exchange-sweeper era; 638,945 of those deployments are post-Dencun and 26,646 are from 2026 — new deployment of FF code has collapsed even as usage of existing FF code hits all-time highs (section 5).
- The divergence is attack-shaped in the same way as the state-gas starvation already documented in `frames-divergence.md` §1, but **deterministic and cheaper**: whoever picks the envelope can make any FF-reaching inner call fail while outer bookkeeping commits (Safe nonce burned, 4337 op consumed, OP-portal withdrawal finalized-as-failed). No budget tuning needed, and since FF *reverts* rather than halts, the attack costs little gas (section 6).
- Ephemeral accounts (the Magicians-29524 proposal) are built on CREATE+SELFDESTRUCT-same-tx; frames ban them outright. EIP-8360 `TCREATE` is the designed replacement and is only CFI — and its own SELFDESTRUCT handling contradicts 8141's inside frames (section 7). If EIP-4758 ships instead of the frame ban, this same-tx population is the *entire* impact set — measured since Dencun and named per factory in section 7a: 945,716 events (10.4% of all SELFDESTRUCT executions, growing every year, rerunnable scripts in `mainnet-bytecode/ephemeral/`), of which ~20% is CREATE2 address-recycling (hard-broken), ~56% fixed-template sweeps and ~24% JIT executors (keep working as CREATE-and-abandon, degraded until TCREATE), and under 1% force-send/builder payments (keep working, pay a state-gas corpse).
- The replay attack that motivates the ban is a **deletion** artifact. A SENDALL-in-frames semantics (transfer + halt, never delete) kills the replay vector with no tracking, preserves the dominant live use, and makes frames match the EIP-4758 endgame instead of diverging from it. If the blanket revert stays, the coordination ask is: ship PAY (5920) no later than frames, ship TCREATE, resolve the 4758 conflict, and name the breakage classes in Backwards Compatibility (section 8).

## 1. What SELFDESTRUCT still does today (the baseline being banned)

Since EIP-6780 (Dencun, block 19,426,587), `SELFDESTRUCT`:

- always transfers the account's entire balance to the beneficiary, without invoking it (no code runs, no reentrancy, cannot revert, cannot be griefed);
- deletes code/storage/nonce only when the account was created in the same transaction;
- gives no gas refund (since EIP-3529) and, after EIP-8246 (Glamsterdam, Last Call), no longer burns the balance in the self-beneficiary case.

So the two load-bearing behaviors in current deployed code are (a) **SENDALL**: unconditional balance push, and (b) **ephemeral contracts**: create → use → destroy within one transaction, including the CREATE2 address-reuse cycle (sweep a deposit address by re-instantiating a forwarder at it and destroying it in the same transaction, leaving the address free for the next cycle). EIP-8141 removes both inside frames; it also removes SELFDESTRUCT-based *cleanup* (the EIP itself relies on 6780-deletion being available in legacy envelopes when it warns about set-delegate targets created in the same transaction, [eip-8141.md:1731](EIPS/eip-8141.md#L1731)).

## 2. Exact failure semantics, and what callers observe

In a frame transaction:

- A contract that executes `SELFDESTRUCT` directly has its current call frame revert. Its caller sees a failed call with empty return data — the same observation as the callee running `revert(0,0)`.
- Solady-style force-send: the mover call reverts (mover's whole code is the FF path); the `CREATE` fallback's initcode (`PUSH20 to; SELFDESTRUCT`) reverts, so `CREATE` returns 0 and charges the initcode gas; the library then reverts the caller. Net: `forceSafeTransferETH` reverts exactly when its reason to exist triggers (recipient refused a plain transfer).
- A caller **cannot distinguish** "recipient refused payment" from "the envelope banned the push". Retry logic, griefing-protection logic, and `try/catch` fallbacks all take the recipient-hostile path for an envelope artifact.
- Because the failure is a revert and not out-of-gas, probing is cheap, and any deployed SENDALL forwarder becomes an **envelope oracle** after Hegotá: `call(mover, …)` succeeds in a legacy transaction and reverts in a frame. Combined with the frame-only opcodes that halt in legacy transactions ([eip-8141.md:817](EIPS/eip-8141.md#L817)), code can cheaply branch on the envelope in both directions — the transaction-type-dependent behavior the migration period was supposed to avoid.

## 3. Library and pattern triage

Verified against current sources on 2026-12-18:

| Library / pattern | SELFDESTRUCT use | Frame behavior | Notes |
|---|---|---|---|
| **Solady `SafeTransferLib`** | `forceSafeTransferETH` ×2, `forceSafeTransferAllETH` ×2: try call → `ETH_MOVER` → `CREATE(PUSH20‖to‖FF)`; `safeMoveETH` routes through `ETH_MOVER` | force path reverts whenever the plain call fails; `safeMoveETH` depends on mover availability | `ETH_MOVER` = `0x00000000000073c48c8055bD43D1A53799176f0D`, runtime `0x3d35ff` (= `selfdestruct(calldataload(0))`), deployed at block 23,167,813 (Aug 2025) via the Arachnid CREATE2 factory and **never called** (zero incoming call traces, zero SENDALL traces, zero bytecode references, balance 0 — checked 2026-12-19): pre-positioned infrastructure whose dependents are all still to come. The library forwards full gas to it (`call(gas(), mover, …)`), so no caller-side gas-limit hazard exists by design. Header comment says "future compatible with SENDALL (EIP-4758)" — not with 8141 |
| **Solmate `SafeTransferLib`** | none (raw `call`) | unaffected | verified |
| **OpenZeppelin `Address`** | none (`call`-based `sendValue`) | unaffected | verified |
| **Solady `SSTORE2`, `ERC4337`** | none (0xff bytes there are CREATE2 hash prefixes) | unaffected | verified |
| SENDALL forwarder singletons | whole contract is the FF path | every call reverts | live zoo beyond Solady's mover: `0x5f35ff`, `0x600035ff`, `0x60043560601cff`, timestamp-gated payers (section 4) |
| Exchange / payment sweep farms | CREATE2 forwarder at deposit address → sweep → FF same tx (address freed for reuse) | `CREATE2` works in frames, the FF ending reverts: the whole sweep pattern is unusable | ~29k distinct same-tx-destroyed contracts per 14 days today |
| MEV / aggregator one-shot executors | deploy, execute, FF (sometimes to `block.coinbase`) | unusable in frames | sampled live: aggregator route executors ("flashnet") |
| EIP-7702 delegate wallets that sweep via FF | `0xef0100…` EOA whose delegate SELFDESTRUCTs the EOA's balance out | breaks exactly for accounts most likely to go frame-only | seen live at scale (section 4); mitigable by swapping delegate before PQ upgrade |
| Owner-gated kill switches / fund recovery (`selfdestruct(owner)`) | classic pre-0.8 pattern, still deployed widely | unreachable by any PQ-upgraded owner, ever (section 6) | beneficiary classes quantified in section 5 |
| Metamorphic contracts, gas tokens (GST2/CHI), redeploy-based upgrade | already dead since EIP-6780/EIP-3529 | no additional change (their children remain SENDALL-able in legacy only) | large share of historical FF deployments |
| OpenZeppelin ≤2.x `Destructible`-era code | `selfdestruct(owner)` | as owner-gated above | long tail of old deployments |

Vyper's `selfdestruct` builtin compiles to the same opcode and is covered by the corpus numbers; no attempt was made to attribute flagged codes to specific Vyper projects.

### 3a. Glamsterdam side-note: EIP-8037 and the Solady gas stipends

A claim circulating in the Glamsterdam discussion — that EIP-8037 makes Solady transfers fail whenever the target account does not exist, because account creation (183,600 state gas = `STATE_BYTES_PER_NEW_ACCOUNT` 120 × `CPSB` 1,530) exceeds the 100,000-gas stipend — is **wrong in its mechanism**. The account-creation charge is applied *in the calling frame, before gas is forwarded* ([eip-8037.md:146](EIPS/eip-8037.md#L146), [eip-8037.md:150](EIPS/eip-8037.md#L150)), exactly where today's 25,000 `G_newaccount` lives; the stipend bounds only what the recipient's code may execute, and a non-existent account has none. For an ordinary transaction the reservoir is empty from the start (`gas_left = min(TX_MAX_GAS_LIMIT − intrinsic, tx.gas − intrinsic)`, [eip-8037.md:94-98](EIPS/eip-8037.md#L94-L98)), so the charge simply lands on the caller's `gas_left`. Transfers to fresh accounts don't fail — they cost 7.3× more, and `eth_estimateGas` absorbs that at the top level.

Two related breakages are real, though:

- **On-chain fixed gas budgets around the caller.** Any outer context that hands the transferring frame a budget sized to pre-8037 costs — a router's `call(150_000, …)`, a 4337 `callGasLimit`, a pre-fork Safe `safeTxGas`, a per-item cap in a batch distributor — now OOGs when the recipient happens to be fresh. The failure is an **exceptional halt of the calling frame**, not a failed inner call, so Solady's `if iszero(call(...))` fallback never runs; and the fallback couldn't help anyway (the `CREATE(73‖to‖ff)` route pays the same 183,600 for the beneficiary plus 183,600 for the temp contract, refill-less unless the EIPs-PR-12892 refill ships).
- **The stipend calibration breaks for exactly its design case.** `GAS_STIPEND_NO_GRIEF = 100_000` was sized for "a proxy plus one `SSTORE`" in the recipient. Under 8037 a first `SSTORE` to a fresh slot costs `STATE_BYTES_PER_STORAGE_SET` 64 × `CPSB` 1,530 = **97,920 state gas**, drawn (empty reservoir) from the recipient frame's `gas_left` — the stipend. 97,920 + proxy overhead + the `SSTORE` execution cost exceeds 100,000, so a smart wallet that writes one slot on receive fails the first attempt at Glamsterdam activation, immutably, in every stipend-compiled contract. Each such failure then routes into the SELFDESTRUCT fallback: a SENDALL in legacy envelopes (at +183,600 for the temp account), a **revert in frame transactions** under the 8141 ban. 8037 thus *increases* the deployed base's reliance on the FF fallback one fork before 8141 removes it.

How many contracts carry the constants (bytecode scan of the 408 force-pattern codes; 407 retrievable, one in a stored-blob gap): **393 (97%) embed `PUSH3 100000`** (the default stipend), 24 contain `PUSH2 2300` (upper bound — the same bytes solc emits for `.transfer()`), 12 embed neither (runtime-supplied stipends or optimizer-transformed constants), and 0 reference the mover. Raising the library's default stipend only helps contracts compiled after the change, so the fix window is before Glamsterdam, not after.

### 3b. Who the 408 force-pattern contracts are (identity and footprint)

To size the players behind the Solady population, each flagged code's sample address was measured for current balance (publicnode, 2026-12-19), 2026 incoming call traffic (Xatu traces), and identity (Sourcify verified metadata — which resolved nearly all of the top contracts by name). Results: **165 of 408 have 2026 traffic, totaling 7.5M calls** (top ten ≈ 95% of it); 33 hold more than 0.01 ETH; sampled balances total **758 ETH**, 472 of it in one contract. Per-contract data: `mainnet-bytecode/results/solady_contracts.parquet`.

| Context | Verified examples (2026 calls / balance) | Role of the force path |
|---|---|---|
| **Reward / reflection tokens** (dominant traffic) | `FWAToken`+`FWARewards`+`FWAV2Rewards`+`CollectionFloorOracle`+`FWAVotingRewardRouter` (~5.6M calls combined), `TenThousandTokens` (681k), `ReflectionLib` (67k), `DWAToken` | ETH rewards pushed to holders inline with token operations; force-send chosen so a hostile holder cannot block the token |
| **Fee / royalty splitters** | `FeeSplit` (62 ETH), `FundingWorks` (45 ETH), `Splitter` ×2 (113 + 23 ETH), `FeeSplitter`, `OwnerSplitter`, `NormiesRevenuePool`/`RoyaltySplitter` | permissionless `distribute()` force-sends shares to payees |
| **NFT treasuries / strategies** | `BonklerNFT` (**472 ETH** — Vectorized's own project, so Solady's author is his own largest exposed user), `PunkStrategy` (519k calls, 15 ETH) | redemption / payout of reserve ETH |
| **Infra** | `GasZipRouter` (the Gas.zip cross-chain gas bridge), `WalletFactory`, `SAM` marketplace module | payout / refund legs of bridges and wallet tooling |
| **Uniswap v4 hooks / misc** | `SlopPoolHook` (245k calls) | ETH payouts from pool hooks |

Reading: no systemic DeFi core, but a broad mid-tier — the memecoin reward economy, NFT revenue plumbing, one real bridge, wallet factories — several hundred distinct small protocols, with the active traffic dominated by 2025–26 deployments (the population is growing, matching section 4's trend). Three severity tiers for the frame ban:

- **Tier 1 — inline-reward tokens (worst, and the biggest traffic).** The ETH payout is coupled to token operations, so in a frame transaction a token transfer or claim can revert because some unrelated reward recipient refuses plain ETH — and the holder set is permissionless, so **a third party can plant a reject-all contract and make the token partially unusable in frame transactions** for everyone. A Class A/B hybrid (section 6) carrying ~5–6M calls/year today.
- **Tier 2 — splitters and treasuries.** `distribute()`/redeem fails in frames whenever a payee refuses a plain transfer. Mitigating: these functions are typically permissionless, so any legacy-capable account can still trigger them — nothing strands until ECDSA sunset. Exposure is the ~758 ETH sampled plus flow-through and anything composed on top.
- **Tier 3 — the EIP-7851 ratchet barely binds *here*.** The force paths in this population are rarely sender-gated, so a PQ-upgraded caller loses little: someone else can call. The permanently-disabled-owner scenario (Class D, section 6) lives instead in the 11,018 storage-read-beneficiary codes of section 5 — owner kill-switches and `selfdestruct(owner)` recovery behind access control — where the only safe orderings are *execute or re-own the FF paths before upgrading*, or *delegate to code that can itself re-delegate* (`SETSELFDELEGATE`-capable). Balance-ranking that class is section 9 item 1.

## 4. Live usage on mainnet (it is growing, not dying)

Successful `SELFDESTRUCT` executions (trace-level, `error IS NULL`), mainnet via Xatu:

| Year | executions | transactions | distinct contracts | ETH moved |
|---|---|---|---|---|
| 2023 | 1,033,197 | 124,247 | 418,808 | 29,463 |
| 2024 | 6,216,870 | 169,145 | 2,741,033 | 20,969 |
| 2025 | 1,884,292 | 176,789 | 893,645 | 272,845 |
| 2026 (to 12-18) | 7,734,421 | 2,070,192 | 3,652,664 | 242,276 |

2026 is the largest year on record on every axis, nearly three years after EIP-6780 "deprecated" the opcode. Monthly 2026 numbers rise from 122k executions (Jan) to a 1.19M peak (Jul); from July on, transaction counts jump an order of magnitude (up to 500k tx/month) as reused single-shot SENDALL payers come online.

Split over the last ~14 days (blocks 26,559,000–26,659,800): 348,509 successful executions, of which

- **reused SENDALL contracts: 311,295 (89%)** — 163,055 txs, 90,316 distinct pre-existing contracts;
- **same-tx created+destroyed (ephemeral): 37,214 (11%)** — 35,916 txs, 29,325 contracts (~2,600 tx/day; the figure the ephemeral-accounts thread cites from chfast's data, 8–14k per 100k blocks, has roughly tripled).

The top of the reused class is new, purpose-built payment infrastructure (all deployed via the Arachnid CREATE2 factory `0x4e59…956c`):

| Contract | Runtime (decoded) | Activity since deployment | Reading |
|---|---|---|---|
| `0xfeeeeee44046c3f61a8cc081e0918ef0de0a7ffc` (deployed Jul 2026) | require `calldata[0:4] == timestamp`, then `selfdestruct(calldata-derived address)` | 1,513,734 payouts in 1,477,288 txs, 44,494 ETH; last 5 weeks: 319k payouts to 10,464 distinct recipients, avg 0.063 ETH | timestamp-bound push payments at block cadence to many recipients — consistent with builder payout plumbing; SENDALL chosen because a reverting fee recipient cannot block it |
| `0xfeeeeee0e9c10f0484111144ba82788e0b550d91` (Oct 2026) | `0x5f3560601cff` = `selfdestruct(calldataload(0) >> 96)` | 109,408 payouts, 3,184 ETH | generic PAY-as-a-contract |
| `0xfeeeeeeaea9b3ce71ce8a252aaa11d2dc439cc69` (Oct 2026) | timestamp-gated batcher that calls the above per recipient, FF fallback | 90,937 | batch push payments |
| `0xf000000000ae9a463979125d6c3df571d9853200`, `0xd000000000d826d1525e0d209d7ac8c3b15d2c47` (Nov 2026) | `0x5f35ff`; timestamp-gated router with `extcodesize` branch | active | another operator, same architecture |
| `0x04ec5ff770ac30a431da1c907746408e296dc10c` (Oct 2024) | `0x60043560601cff` | 1,463 payouts, 405 ETH | generic forwarder |
| `0xa2233dbf022f6ee1026976691d0c4fc23937d2d2` | EIP-7702 delegated EOA (`0xef0100…`), delegate sweeps via FF | 8,446 sweeps | the delegated-wallet sweep pattern |
| `0x…73c48c8055bD43D1A53799176f0D` (Solady `ETH_MOVER`) | `0x3d35ff` | deployed block 23,167,813 (Aug 2025); **zero calls to date** (trace-checked 2026-12-19) | first fallback of every current-Solady force/move path, ahead of the `CREATE` route; its traffic is all future |

Every row of this table reverts on every call inside a frame transaction. The operators control their own envelopes today (they will simply keep using legacy transactions), so nothing breaks at Hegotá activation; the break comes for (a) anything *composed* on top of these rails that a third party can invoke from a frame, (b) the operators themselves when they move to PQ accounts, and (c) everyone at ECDSA sunset.

## 5. Corpus scan: deployed code containing SELFDESTRUCT

Method. Every unique runtime bytecode ever deployed on mainnet (3,038,606 codes, 15.4 GB, deduplicated by keccak over the 110.9M-creation corpus) was scanned with the two-engine analyzer from the EIP-8151 ecrecover study (`mainnet-bytecode/scan_selfdestruct.py`): a linear sweep with block-local stacks over metadata-stripped code, plus a path-sensitive constant-stack DFS (entry walk + seeded JUMPDESTs) for every code where the sweep found an FF opcode position or a fingerprint hit. At each executed `0xFF` the beneficiary operand is classified (constant address / caller / self / origin / coinbase / storage-read / calldata-derived / unknown). Byte-level fingerprints catch deployers of ephemeral FF contracts: the Solady force-send `mstore8` pair, the `ETH_MOVER` address, and `PUSH22..32` immediates holding `73‖addr20‖ff`. Flags are lifted from unique code to Xatu `code_hash` (immutables do not change the opcode skeleton) and joined to all creation rows for counts and era splits.

Results (3,038,606 unique codes scanned, 246,785 flagged in some bucket):

| Category | Unique codes | Creations (all-time) | post-Dencun | 2026 |
|---|---|---|---|---|
| **entry-reachable SELFDESTRUCT** (the contract itself can execute FF) | **55,487** | **25,101,343** | **638,945** | **26,646** |
| seeded-walk only (dead code / data, upper bound) | 12,935 | 654,711 | — | — |
| linear-sweep only (noise-dominated residual) | 177,892 | 290,301 | — | — |
| ephemeral-FF deployer fingerprints (Solady force + `PUSH`-embedded `73‖addr‖ff` initcode) | 926 | 1,046 | 934 | 580 |
| of which Solady `force*ETH` | 408 | 509 | 430 | 165 |
| `ETH_MOVER` references (20-byte and `PUSH14` forms) | 0 | 0 | 0 | 0 |

For scale: the corpus has 110,937,172 creations, 45.0M post-Dencun, 19.2M in 2026. Cross-validation: every forwarder/payer contract in the section-4 table was found by the scanner as entry-reachable with the expected beneficiary class (the 7702-delegated EOA aside, which carries no code of its own); the `ETH_MOVER` reference search was additionally repeated in the `PUSH14` leading-zero-optimized form before concluding zero.

Beneficiary classes among entry-reachable codes (a code can appear in several):

| Beneficiary of the FF | Unique codes | Reading |
|---|---|---|
| constant address | 23,470 | hardcoded vault / burn target |
| unknown (not statically resolved) | 14,040 | includes calldata-derived values obscured by shifts |
| storage-read | 11,018 | owner-configured recovery and kill switches — the class that strands PQ-upgraded owners (section 6) |
| `msg.sender` | 7,932 | sweeper / gas-token child shape |
| calldata-derived | 3,426 | generic SENDALL forwarder rails |
| `tx.origin` | 418 | sweeper variant |
| self | 367 | burn-to-self (a no-op transfer after EIP-8246) |
| `block.coinbase` | 70 | MEV payout code |

What the 25.1M deployments are. The all-time number is dominated by two dead ecosystems: CHI gas-token children (factory `0x0000000000004946…`, 10.59M 21-byte `selfdestruct(msg.sender)` contracts) and GST2 children (`0x0000000000b3f879…`, 6.89M), plus millions of exchange deposit-sweeper forwarders from 2017–2021 (several vanity-zero factories with 21–27-byte caller-beneficiary children at 0.3–1.6M deployments each, and a 670-byte storage-beneficiary forwarder family at 306k from 2017). Gas refunds died in 2021 and redeploy-deletion in 2024, so these populations are inert — though oddly not quite: GST2 minted 18,540 new children and CHI 1,885 during 2026, which together are ~77% of all 2026 FF deployments. Netting those out, genuinely new FF code lands on mainnet at roughly 6k deployments per year — the forward-looking cost of the ban is small and shrinking, while the backward-looking cost (sections 4 and 6) is carried by the stock of live code and the handful of heavily-used rails deployed since 2024.

The Solady force-pattern population (408 codes, 509 deployments) is the opposite shape: no mass families (largest is 17 deployments), mostly 6–24 KB protocol contracts deployed one-at-a-time through CREATE2 deployment frameworks — i.e. several hundred individual protocols whose ETH-payout fallback silently stops working in frames (identified and sized in section 3b). A follow-up pass over these 408 codes (407 retrievable) for the library's compiled-in gas stipends: 393 embed `PUSH3 100000` (`GAS_STIPEND_NO_GRIEF`), 24 contain `PUSH2 2300` (upper bound; same bytes as solc's `.transfer()` stipend), 12 neither — the EIP-8037 interaction in section 3a applies to essentially the whole population. The mover-first Solady variant postdates the corpus: zero deployed references to `ETH_MOVER` exist at the cutoff, and trace queries (2026-12-19) confirm the singleton — deployed at block 23,167,813 via the Arachnid factory — has never been called and has never executed its SENDALL, so its dependents are all post-cutoff or still to come.

Limitations. (1) Reachability is static: "entry-reachable" over-approximates (a path may be gated by conditions never true in practice) and the seeded/linear-only buckets include dead code and data misread as code; the headline uses the entry bucket only. (2) A code whose only FF sits at positions the linear sweep reads as PUSH immediates, with no fingerprint, is missed (hand-packed layouts); accepted. (3) Creation counts include contracts destroyed before Dencun (gas-token children dominate the pre-2024 numbers); the post-Dencun columns are the honest "still alive modulo same-tx ephemerals" figures. (4) Variant coverage of a `code_hash` follows the stored-blob gaps documented in `mainnet-bytecode/README.md`.

## 6. Divergence and attack surface

The user-facing hazard is not "SELFDESTRUCT stops working"; it is that **the same call succeeds or fails depending on who chose the envelope**, during a migration designed to make envelopes interchangeable.

**Class A — rails fail closed.** Every contract in section 4's table, and every library path ending in one, reverts in frames. Self-inflicted for rail operators, but composable: any contract whose payout path is `forceSafeTransferETH` (or calls a mover) inherits the failure when *its* caller arrives via a frame. The sharpest composition is section 3b's Tier 1: reward tokens whose ETH payout is inline with token operations, where a third party can plant one reject-all recipient in the permissionless holder set and thereby make the *token itself* revert in frame transactions for every user.

**Class B — envelope-downgrade against wrappers that record failure.** The shape documented for state-gas starvation in `frames-divergence.md` §1 applies with less effort. The submitter of the envelope — a relayer, bundler, or anyone finalizing on behalf of others — runs the victim flow in a frame transaction; the inner call reaches an FF (its own force-send fallback, a mover, a sweep); the inner call reverts; the outer contract records the failure irreversibly:

- an ERC-2771 forwarder or Safe `execTransaction` consumes the nonce and signatures and records `ExecutionFailure`;
- an ERC-4337 bundle consumes the operation and the prefund;
- `OptimismPortal2.finalizeWithdrawalTransaction` marks a non-messenger withdrawal finalized-and-failed, unreplayably (`frames-divergence.md` §6) — and here no attacker is needed: an honest finalizer on a PQ-upgraded account produces the same loss by accident, because for that account *every* transaction is a frame transaction.

Unlike the state-gas variant, this needs no budget tuning (the failure is unconditional in frames), and costs the submitter almost nothing (revert, not out-of-gas — the gas comes back). Unlike the state-gas variant, it only bites flows that actually reach an FF, so the exposed set is section 5's, not "everything".

**Class C — silent fallback divergence.** Code that wraps force-send in success checks takes its alternate branch (e.g. wrap-as-WETH-and-transfer, escrow-for-pull). Funds end up in a different place or form depending on the envelope. Auditors must now review every FF-adjacent branch twice.

**Class D — the PQ-account ratchet (the EIP-7851 / set-delegate coupling).** For an account with `0xef0101` code there is no legacy fallback, ever:

- Any owner-gated function that reaches `SELFDESTRUCT` — admin kill switches, `selfdestruct(owner)` fund recovery, sweep endpoints — becomes permanently unreachable *by that owner* the moment the owner upgrades. The contract is fine; the authorized caller can no longer produce an envelope in which the call executes. Mitigations exist per contract (transfer ownership to a non-upgraded account, execute the FF-dependent operation before upgrading, upgrade the contract, or delegate only to `SETSELFDELEGATE`-capable code that can re-route later) but someone has to know in advance: **wallets performing the PQ upgrade should scan contracts owned/administered by the account for reachable FF first.** Note the population split (section 3b, Tier 3): the Solady force-send contracts are mostly *not* sender-gated, so this ratchet barely binds there; its real domain is the 11,018 storage-read-beneficiary codes of section 5.
- The live `0xef0100` delegate-sweeper pattern (section 4) must swap delegates before, not after, disabling ECDSA.
- At full ECDSA retirement every entry in section 5 is dead code, and a contract whose *only* path to its balance is FF-based strands its funds. The corpus numbers bound how much code that is; ranking it by balance is follow-up work (section 9).

## 7. Ephemeral accounts and TCREATE

The [ephemeral-accounts proposal](https://ethereum-magicians.org/t/arguments-for-ephemeral-accounts-and-implementation-approaches/29524) (Helkomine, Aug 2026) is explicitly built on today's CREATE/CREATE2 + same-tx SELFDESTRUCT path, argues current usage (~8–14k such txs per 100k blocks, now ~37k) is demand-constrained by cost, and explores cost reductions — deferred refunds, end-of-frame charging, `TCREATE`. Inside frame transactions the entire construction is impossible: the deletion path is gone with the opcode. The user's observation is confirmed, with one nuance — the thread's own framing already treats SELFDESTRUCT semantics as doomed (citing EIP-4758 "in Hegotá", which overstates: 4758 is CFI), and its native answer is EIP-8360 `TCREATE`.

Two coordination points follow:

- **If 8141 ships without 8360**, frames have no ephemeral-contract story at all for at least one more fork: no sweep-cycle, no one-shot executors, no state-channel containers, and the ~2,600 ephemeral txs/day cannot migrate envelopes.
- **EIP-8360 conflicts with EIP-8141 as written.** 8360 specifies that in the context of a `TCREATE` account, `SELFDESTRUCT` "behaves as specified in EIP-6780 for an account that was not created in the current transaction: it transfers the entire balance … and halts the current execution frame" ([eip-8360.md:97](EIPS/eip-8360.md#L97)), and markets itself as "a gradual migration path away from SELFDESTRUCT" ([eip-8360.md:24](EIPS/eip-8360.md#L24)). 8141 says FF reverts at any call depth in a frame transaction, unconditionally. If both activate at Hegotá, TCREATE-account code behaves differently per envelope unless one text yields. Whichever way it is resolved, it should be resolved on purpose.

### 7a. If EIP-4758 ships: the impacted accounts, measured

The proposal on the table (ship EIP-4758, drop the 8141 frame ban) leaves the SENDALL mode intact in every envelope, so the **only** users impacted are those relying on the destruct mode — same-transaction create + SELFDESTRUCT. 4758's own Backwards Compatibility names the breaking case in one line ("where a contract is re-created at the same address using `CREATE2`", [eip-4758.md:39](EIPS/eip-4758.md#L39)); this section names the accounts actually doing it.

**Full post-Dencun history** (blocks 19,426,587–26,681,298, 2024-03-13 → 2026-12-21; extracted 2026-12-21). The complete population since EIP-6780 made same-tx creation the only deletion case, built from `canonical_execution_traces` alone (create and suicide traces matched per transaction server-side). The extraction and classification are **rerunnable scripts** — `mainnet-bytecode/ephemeral/fetch_ephemeral.py` (resumable 100k-block chunks; rerunning extends the dataset to the current head) and `report_ephemeral.py` (regenerates `results/ephemeral_report.md`) — so this population can be live-tracked up to the Hegotá decision points; see `mainnet-bytecode/ephemeral/README.md`.

- **945,716 events** (one contract created **and** destructed in the same transaction) in 709,684 transactions at 803,234 addresses — **10.4%** of the 9,123,279 successful SELFDESTRUCT executions since Dencun; the other ~90% is reused-contract SENDALL, untouched by 4758.
- **Growing every year**: 109,746 events (2024, from activation) → 273,536 (2025) → 562,434 (2026). The current rate (~2,500/day in the December window below) is ~2.7× the period average of ~934/day.
- **Recycling — the strictly deletion-dependent share**: 45,483 addresses host more than one create+destroy cycle; **142,482 events (15.1%) landed on an address freed by a prior same-tx destruct**, i.e. would have collided (EIP-684) had deletion not happened. One token-sweep address was cycled **871 times** (zero value — pure address-freeing). This is a lower bound: an address whose next cycle lies beyond the dataset isn't counted, and the biggest farm (`0x7c5a71…`, 153,624 creations since March 2026) already shows a 31% within-dataset recycle rate.
- **Impact classes** (event-level; thresholds in `report_ephemeral.py`): *recycled* — hard-broken under 4758/frames — 187,965 events (19.9%; 128,143 of them in 2026 and accelerating); *template* (fixed-code sweepers at so-far-fresh addresses; work under 4758 with a one-off corpse each) 528,869 (55.9%); *jit* (per-transaction initcode; work as CREATE-and-abandon, want TCREATE) 223,639 (23.6% — inflated by July-2025 burst factories, one of which minted 32,025 unique-initcode executors in 231 transactions within a day; the verified `EphemeralFactory` adds 14,638 since Sep 2026); *force_send* (≤25-byte `0x73‖to‖ff`/`0x41ff` initcode; keep working, pay the corpse) 5,243 — of which 4,999 in 2026: the Solady-fallback population is new and growing.
- **ETH caveat**: the period total, 240,958 ETH of destructed value, is per-hop and whale-dominated — the top five single events (two chained ~30,790 and ~30,743 ETH consolidation pairs in May 2025, where each hop re-pushes the same balance, plus one 17,781 ETH event) carry ~141k of it. The steady-state flow is better read from 2026 alone: 101,730 ETH/year.
- Two sweep operators have run continuously since Dencun day one: `0x9fa5c5733b53814692de4fb31fd592070de5f5f0` (144,040 events, 6,778 ETH) and `0xc77ad0a71008d7094a62cfbd250a2eb2afdf2776` (53,769 events, 3,017 ETH) — both single-template (one initcode) farms, both still active in December 2026.

**14-day identity snapshot** (mainnet blocks 26,572,000–26,672,000, ~14 days to 2026-12-19; Xatu `canonical_execution_traces` × `canonical_execution_contracts` matched on (tx, address); factory identities via Sourcify, 2026-12-20): **37,369 same-tx created+destroyed contracts** in 35,314 transactions (~2,500/day) at 29,636 addresses, moving 3,319 ETH (reused SENDALL moved 6,464 ETH in the same window). 98.3% are constructor-suicides — the FF runs inside initcode and no runtime code is ever deposited. Code is templated, not one-off: 1,911 distinct runtime codes and 7,872 distinct initcode hashes across the 37k creations. **29.5% of creations land on recycled addresses**: 3,275 addresses were create+destroy-cycled more than once in the window, up to 65 times — the CREATE2 deposit-sweep cycle, live and dominant. (The window's 29.5% exceeds the 15.1% full-period share because recycling is measured within the observation span and the recycling farms' traffic share has grown through 2026.)

Top factories in the window:

| Factory | Identity (Sourcify) | Creations | Initcodes / runtime codes | Addresses (re-used) | ETH swept | Pattern |
|---|---|---|---|---|---|---|
| `0x7c5a71c9fefbc7691f9d4ac7baf70c743792f716` | `Factory` (verified) | 12,267 | 2 / 2 | 7,983 (4,284 re-uses) | 675.9, 99.8% to one collector (`0xc6acbee42e9e323140c1ed060c2f6ea9cc3b4b75`) | deposit-sweep farm, CREATE2 address recycling |
| `0xbccfef37a529c1e9244b5c63ddb6cc5ee74938bb` | unverified | 9,433 | 2 / 2 | 7,873 (1,560 re-uses) | **0** | zero-value destructs: FF used purely to free the address for the next cycle (token sweeps) |
| `0x0ace98069f75358b01966fdf453be41ed0bf6fcb` | `EphemeralFactory` (verified: `executeIntent`, `executorCode`, `getAddress`, `router`) | 2,413 | 1,848 / 567 | 2,413 (0 re-uses) | — | JIT per-intent executors, ~7.3 KB avg initcode, 1,646 distinct beneficiaries |
| `0xf2455a4ea5067da02e057315331aae905db6df0a` | unverified | 1,785 | 1,083 / 1 | 1,785 (0) | 22 | 22-byte `0x73‖to‖ff` initcode — the Solady `forceSafeTransferETH` CREATE fallback (largest of **31 factories, 2,247 such creations** in the window) |
| `0x76ecb32b8941b648c480fba29ee3eeece94a8943` | `Factory` (verified) | 1,458 | 2 / 2 | 1,314 (144) | 32.7 | sweep farm |
| `0x6dad7a06e0ef64104e4802d163142cb99b0f4f94` | unverified | 759 (in 109 txs) | 733 / 28 | 759 (0) | — | batched JIT executors |
| `0x6dd1ad99c9f93beb6e3a9ddfa6fbe4827809300e` | `Factory` (verified) | 602 | 2 / 2 | **110 (492 re-uses)** | — | heaviest recycler: 602 cycles over 110 addresses |
| `0xb459f8559a543dc32ac690708dbcf77aba426d4a` | unverified | 602 (381 txs) | 2 / 2 | 204 | 221.1 | sweep farm |
| `0x2f6430e7ddaf95de115c2326d0a48f6863aa644c` | unverified | 29 | 1 (`0x41ff`) / 0 | — | **2,350.1** | `COINBASE; SELFDESTRUCT` — builder payments, to Titan Builder's fee recipient `0x4838b106fce9647bdf1e7877bf73ce8b0bad5f97` |

Under 4758, `SELFDESTRUCT` in initcode still pushes the balance and halts, but the creation then completes with empty code: the account persists with nonce 1 and no code, which EIP-161 never cleans and which collides with every later creation at that address (EIP-684). That single mechanic splits the population into three impact classes:

- **Broken: the CREATE2 recycling farms (~60% of creations).** `0x7c5a71…`, `0xbccfef…`, `0x6dd1ad99…`, `0x76ecb32b…` and kin. The *first* post-fork sweep of each deposit address still delivers its ETH, and then permanently burns the address: every later cycle collides, in every envelope. The 5,973 value-carrying destructs (3,319 ETH/14d) get one last ride; the 29.5% recycled-address traffic — including `0xbccfef…`'s 9,433 zero-value destructs, whose *only* purpose is freeing the address — simply ends. Migration paths exist (rotate the salt so each cycle gets a fresh deposit address, breaking the stable-address product assumption; or leave a persistent sweeper proxy at each address, at a one-time ~183,600+ state gas per address — the §7 recipe), but both require operator action **before activation**, and a factory whose cycle is hard-coded in immutable bytecode must be redeployed. Unlike the frame ban, which these operators could dodge by staying on legacy envelopes, 4758 reaches them at fork activation.
- **Degraded, not broken: force-send and builder payments (~6%).** The Solady CREATE-fallback population (2,247 creations, 31 factories) and the `0x41ff` coinbase-payment ephemerals (29 creations, 2,350 ETH to Titan) keep working unchanged — SENDALL in the constructor is exactly what they want, and they use fresh nonce-derived addresses, so nothing collides. Cost: one empty nonce-1 corpse per use, +183,600 state gas each once EIP-8037 is live. No code change needed.
- **Degraded: JIT intent executors (~15%).** `EphemeralFactory` and kin become CREATE-and-abandon: fully functional (they never recycle — 2,413 creations, 2,413 distinct addresses), but every execution pays full account-creation plus code-deposit state gas and leaves a permanent corpse (2,413 of them per two weeks from one factory). This is the population whose economics only `TCREATE` restores (section 7).
- The residual **deployed-then-destroyed tail** (623 contracts, 1.7%) keeps its runtime code forever; any flow that re-creates at the same CREATE2 address joins the broken class, the rest is residue.

Net: shipping 4758 trades the merged ban's loss of *both* modes in frames for a hard break of one sub-population — the address-recycling flows, a measured 15–20% of ephemeral events since Dencun (a lower bound; at factory level, ~60% of the current ~2,500 tx/day is operated by recycling-capable sweep farms, in the hands of a small set of identifiable operators) — plus a state-gas surcharge on force-sends and JIT executors. Those operators (section 9 item 3) are the outreach list for a 4758 ship decision, and the `mainnet-bytecode/ephemeral/` scripts re-measure all of the above on demand.

## 8. Options for the EIP

Ordered by how much of the breakage they remove.

1. **SENDALL-in-frames instead of revert.** Define FF in frame transactions as: transfer the full balance to the beneficiary, halt the current call frame successfully, never delete. This kills the replay vector in the rationale with no frame-boundary tracking — the replay is a *deletion* artifact (nonce erasure), and this semantics never deletes. It preserves 89% of live usage (every SENDALL rail, every Solady force path), removes Class A–C divergence against the EIP-4758 endgame (which is the same semantics globally, and which EIP-8141's rationale already points at, [eip-8141.md:1377](EIPS/eip-8141.md#L1377)), and resolves the 8360 conflict for free. What it costs: frames keep an opcode the authors want to ratchet out, and same-tx deletion still differs from legacy until 4758 ships (ephemeral patterns still die in frames — TCREATE remains the answer there). The state-gas charge for creating the beneficiary account already has defined accounting ([eip-8360.md:97](EIPS/eip-8360.md#L97) cross-references it).
2. **If the revert stays: ship the replacements in the same fork.** The deployed-code argument is the same one made for `STATEGAS` in `frames-divergence.md` §1: code is immutable, so a replacement that arrives *with or after* the ban cannot help anything deployed before it. Concretely: SFI EIP-5920 (PAY is frame-compatible — its only context restriction is static frames, [eip-5920.md:49](EIPS/eip-5920.md#L49)) no later than Hegotá so libraries can ship PAY-based force-send before frames activate; SFI or clearly schedule EIP-8360; state the 4758 interaction (if 4758 later makes legacy FF a pure SENDALL while frames revert, the envelopes diverge *more*, not less).
3. **Expand Backwards Compatibility.** One sentence today. It should name: force-send libraries (Solady by name; its comment claims EIP-4758 compatibility, which the frame rule breaks), SENDALL payment rails, CREATE2 sweep cycles, same-tx ephemeral executors, owner-gated FF paths under PQ-upgraded owners, and the wrapper-records-failure hazard (Class B), with the mitigation for each.
4. **Wallet guidance for the upgrade path.** The set-delegate operation is irreversible; the spec already documents delegate-selection hazards ([eip-8141.md:1729](EIPS/eip-8141.md#L1729)). Add: before writing `0xef0101`, enumerate the account's admin roles and check the gated code for reachable `SELFDESTRUCT`; execute or re-own those paths first.
5. **Keep the VERIFY-prefix ban regardless** — nothing here argues against it; validation-prefix determinism is a separate concern.

## 9. Follow-up plan

Measurement (can start now, local + panda):

1. **Balance-weighted blast radius**: join entry-reachable flagged addresses against current state balances; rank. Separately rank by 2026 call traffic (`canonical_execution_transaction.to_address`) to find FF contracts third parties actually call — the Class B exposure list. Done for the Solady population (section 3b, `mainnet-bytecode/results/solady_contracts.parquet`); the storage-read-beneficiary class (the Class D ratchet's domain) is the remaining priority.
2. **Exact alive set**: subtract addresses destroyed pre-Dencun (suicide traces < 19,426,587 without later recreation) from the flagged-creations set, instead of the post-Dencun proxy used here.
3. **Identify operators** of the section 4 rails (cluster deployers/funders; the `feeeee` family and the `d000/f000` pair are two operators) and the sweep-farm owners behind the 90k reused sweepers; they need redesigned flows before any PQ move.
4. **Source-verify the top flagged families** (Sourcify/Etherscan) to name patterns precisely in the Magicians post.

Outreach (draft, not sent — per the no-posting rule):

5. **Solady**: issue/PR — force paths need a PAY branch (if 5920 ships) or an explicit frame-transaction behavior note; the "future compatible with SENDALL (EIP-4758)" comment is wrong under 8141 as scheduled. Separately and more urgently (Glamsterdam precedes Hegotá): `GAS_STIPEND_NO_GRIEF = 100_000` stops covering its own design case under EIP-8037 (section 3a) — the default needs raising to ≳ 2×`STATE_BYTES_PER_STORAGE_SET`×`CPSB` plus execution headroom *before* Glamsterdam, since the 393 already-deployed stipends are immutable.
6. **8141 authors / Magicians thread**: sections 6–8 of this document; none of the thread's 209 posts discuss the SELFDESTRUCT ban's app-layer surface (the set-delegate/6780 interplay appears only as a delegate-selection hazard).
7. **EIP-8360 author**: the §7 conflict.
8. **Wallet teams building the PQ upgrade flow**: the Class D pre-upgrade scan.
9. **OP Stack / bridges**: extend the `frames-divergence.md` §6 outreach with the FF variant of the finalize-as-failed case.

Monitoring:

10. Re-run the live-usage queries at Glamsterdam activation and before Hegotá client releases; if the 2026 growth trend holds, the population at risk is still expanding. For the ephemeral (destruct-mode) population this is now a one-command rerun: `mainnet-bytecode/ephemeral/fetch_ephemeral.py` extends the since-Dencun dataset to the current head incrementally, and `report_ephemeral.py` regenerates the impact-class report (§7a).

## Open questions

- Is the revert-vs-halt choice itself right if the ban stays? Revert makes the attack in Class B cheap, but halt would burn honest users' gas on accidental FF paths; neither dominates.
- Should the mover-style singletons be treated as de-facto infrastructure and given a protocol answer (PAY), or is their existence an argument that the market will re-route around the ban (they would migrate to PAY in weeks if it existed)?
- Does any L2 plan to adopt frame transactions with the ban intact, and what does that do to L2-deployed sweep farms (several of the section 4 operators run the same architecture on L2s)?