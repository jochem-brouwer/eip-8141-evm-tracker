# EIP-8141 Frame Transaction: EVM impact, risks and open questions

Reference document for the session that finalises the EVM-facing parts of EIP-8141. Compiled on 2026-12-15.

It collects, in one place:

- every change in EIP-8141 that EVM bytecode can observe, with what is likely wrong or risky from the contract-developer and application side (section 3);
- the Ethereum Magicians thread: what was answered, and what users and app developers asked that is still open (section 4);
- the open "Update EIP-8141" pull requests that change EVM behaviour, with their reasoning and where they contradict each other (section 5).

The bar used here is deliberately low: an item is listed if it adds attack surface, breaks an assumption deployed contracts make, or adds a rule that contract developers must know. Minor items are included and marked as such.

**At a glance.** 50 findings, 10 of them marked P1; 15 text rows (K1 and K2 are gaps rather than contradictions, and K11 is resolved on the `devnets/hegota/0` reference branch, which leaves 12 live inconsistencies); 32 answered thread topics and 37 open questions from the thread; 45 open pull requests, of which 24 change EVM behaviour, with 9 conflicts between them. An independent review ([eip-8141-evm-impact-review.md](eip-8141-evm-impact-review.md), 2026-12-15) checked every finding against the reference spec and ran tests for several; its verdict is in section 6.4, and a `review:` tag on each finding header carries its result. Two draft "Update EIP-8141" pull requests opened from that review on a fork — [fselmo/EIPs PR 2](https://github.com/fselmo/EIPs/pull/2) (behaviour changes) and [PR 3](https://github.com/fselmo/EIPs/pull/3) (clarifications) — propose text for several findings; section 5.4 lists them. The ten P1 findings:

| Finding | In one line |
|---|---|
| A1 | State-creating code behaves differently in a frame transaction: state gas comes from a per-frame pool only, so a submitter can starve a callee and a callee can drain its caller. No pull request addresses it |
| A2 | Remaining state gas becomes readable on chain, which freezes the state-gas model into deployed code |
| B1 | `APPROVE` changes the sender's nonce and a balance inside a `STATICCALL`, in every frame mode; the reference tests pin this |
| B2 | A contract that runs supplied code, even in a read-only sandbox, can be named the sender of a frame transaction and then run as the sender in every later `SENDER` frame; its loss as payer is bounded only by `max_fee`, up to its whole balance |
| B3 | Approval is allowed in `DEFAULT` and `SENDER` frames, which no example in the EIP uses |
| C1 | `tx.origin == msg.sender` holds for `0xaa` and for contract senders; the L1 bridges of several L2s skip address aliasing on that check |
| D1 | The six new opcodes halt outside frame transactions, so code cannot be shared between transaction types and cannot cleanly test which type it runs in |
| E1 | Transient storage is cleared between frames, which turns per-transaction guards into per-frame guards |
| E3 | A transaction whose sender is created in it and then self-destructs can be included again; the reference tests pin this |
| G2 | One signature permanently hands an account without code to a delegate, under a code prefix that deployed contracts do not recognise |

Section 1 turns these and the P2 findings into 15 decisions. Section 6 states what was verified and how. Section 7 holds the references.

## 0. Scope, sources and conventions

**In scope.** New opcodes, changed semantics of existing opcodes and invariants, new special addresses and account kinds, and transaction-level behaviour that contracts or apps observe. Mempool policy, networking and pricing are covered only where they change what a contract can do or must defend against.

**Sources.**

| Source | Version | Coverage |
|---|---|---|
| [EIPS/eip-8141.md](EIPS/eip-8141.md) | commit `2a8d5a46` (2026-12-11), equal to the upstream head on 2026-12-15 | read in full |
| [EIPS/eip-7851.md](EIPS/eip-7851.md) (required by 8141) | as in this repository | read in full |
| EIP-8037, 8298, 8151, 8250, 7906, 7819 | as in this repository | consulted for single facts only |
| Reference spec, `execution-specs` branch `forks/bogota` | commit `0e5e8db25a` (2026-12-15) | frame code read: the files listed in section 7.2 |
| Reference spec, `execution-specs` branch `devnets/hegota/0` | commit `e11f917531` | read with `git` (not checked out) for the set-delegate operation, EIP-7851 and EIP-8151, which `forks/bogota` lacks: findings F1, G1, G2, G6 (section 7.2) |
| Reference tests, `tests/bogota/eip8141_frame_transactions` in the same repository | same commit; 27 test files, 241 test functions | names and descriptions of all tests read; 78 test functions were run against the reference spec for this document and passed (section 7.3) |
| [Magicians thread](https://ethereum-magicians.org/t/frame-transaction/27617) | 203 posts, numbered #1 to #210, 2026-01-29 to 2026-12-15 | read in full |
| Open pull requests on `ethereum/EIPs` | 45 open on 2026-12-15. All 648 open PRs were checked for ones that touch `eip-8141` files; none is missing | all descriptions and review threads read; diffs read for the PRs in section 5.1 |
| [eip-8141-frame-legacy-divergence.md](eip-8141-frame-legacy-divergence.md) | local | distilled into findings A and C; referenced for detail that is not repeated here |
| [eip-8141-evm-impact-review.md](eip-8141-evm-impact-review.md) | local, 2026-12-15 | independent review of this document: corrections, a per-finding verdict, four findings it ran, five new items; incorporated throughout and summarised in section 6.4 |
| Test branches and draft PRs on forks (`fselmo/execution-specs`, `fselmo/EIPs`) | heads of 2026-12-16 | the review's committed tests and two draft "Update EIP-8141" pull requests; their code, docstrings and diffs read, not executed or filled here (sections 5.4 and 6.4) |

**Evidence labels.** Each finding says where it comes from:

- `spec`: confirmed by reading the Bogota reference spec (file and lines given).
- `text`: follows from the EIP text; the reference spec does not implement it or was not checked for it.
- `reported`: stated by a thread or PR participant; not checked independently.
- `analysis`: reasoning in this document; not tested.

Where a test of the reference suite pins a finding, the test is named. "Pinned" means that the test asserts this behaviour, so changing the rule means changing the test.

**Not done.** No new test was written and no client was run. The only execution was running existing reference tests against the Bogota spec (section 7.3). No deployed contract was read for this document: statements about deployed contracts come from the divergence document (which states what it checked) or from PR reviewers, and are labelled. EIP-8037, 8151, 8298, 8250, 7906 and 7819 were not read in full. The independent review summarised in section 6.4 did write and fill tests; this document reads their code and the two draft pull requests but did not re-run them. Section 6 has the full list.

**Conventions.**

- `L581` is a line of [EIPS/eip-8141.md](EIPS/eip-8141.md) at commit `2a8d5a46`.
- `M#173` is post 173 of the Magicians thread. `#12898` is one of the 45 open pull requests on `ethereum/EIPs`. All are links; the targets are listed in section 7.5.
- `PR 11297`, without a link, is a pull request that is not among those 45: merged, closed, or about another EIP. It is on `ethereum/EIPs` unless another repository is named.
- `spec:gas.py` and similar are files of the Bogota reference spec, relative to `../execution-specs/src/ethereum/forks/bogota/`.
- `test:approval_edges` and similar are files of the reference tests: `../execution-specs/tests/bogota/eip8141_frame_transactions/test_approval_edges.py`.
- Kind of concern: **S** security or attack surface, **D** new rule a developer must know, **C** compatibility with deployed contracts or tooling, **F** forward compatibility (hard to change later), **T** text or spec inconsistency.
- Priority: **P1** decide in the session, **P2** should be fixed or stated before the spec is frozen, **P3** minor, listed for completeness.
- `review:` on a finding's header line records the independent review's verdict for it (section 6.4): **filled** a committed reference test of the review asserts it, **run** a throwaway test the review filled once, **read** the review confirmed it by reading the code and the EIP line, **stale** true on `forks/bogota` but not on `devnets/hegota/0`, **quotes hold** only the EIP quotes were checked. These are the review's own checks; this document read its test code and its two draft pull requests but reproduced none of its test runs (section 6.4).
- `fselmo/EIPs PR 2` and `PR 3`, and the `fselmo/execution-specs` test branches, are on forks and are not upstream. Devnet-branch spec lines are cited by inline link to `execution-specs` at commit `e11f917531`; a `spec:` label in brackets, such as [spec:gas.py], always means the `forks/bogota` commit above.

## 1. Decisions for the session

Ordered by how hard the item is to change once contracts are deployed against it.

| # | Decision | Options on the table | Findings |
|---|---|---|---|
| 1 | **State gas inside frames.** Keep strict pools, or use EIP-8037's rule (state budget first, then `gas_left`)? Tied to it: may the EVM read live state gas? | spill as in EIP-8037; strict pools with whole-frame abort; strict pools plus a per-call state-gas requirement (EIP-1930); keep. No open PR | A1, A2, A4 |
| 2 | **Where `APPROVE` may run.** Only in `VERIFY` frames? In a static context? At any call depth? The reference tests pin today's behaviour: approval inside a `STATICCALL` counts in every mode | [#12907] (= fork PR 2 commit 2), [#12827], [#12839] (these three conflict), make `VERIFY` non-static ([M#202]); none closes the B2 takeover, since a `VERIFY` frame can target any contract (6.4) | B1, B2, B3 |
| 3 | **`ORIGIN`.** Accept that `tx.origin == msg.sender` holds for `0xaa` and for contract senders, or change what `ORIGIN` returns | `ORIGIN = tx.sender` in every frame; keep the EIP-3607 invariant for `ORIGIN`; status quo plus outreach | C1, C2, C3 |
| 4 | **Replay through `SELFDESTRUCT` of the sender.** A reference test expects the same transaction to be valid in two consecutive blocks | [#12898] (EIP-6780 per frame); never delete `tx.sender`; note the conflict with [#12893] | E3 |
| 5 | **Frame opcodes outside frame transactions.** Keep the halt, or define the read-only ones for every transaction type? Keep `TXPARAM_TYPE`? | keep and add [#12870]; define for all types; drop the type parameter | D1, D2 |
| 6 | **Retired ECDSA keys still prove claims**, and one forgeable message value | [#12505], [#12851] | D5, F3 |
| 7 | **Set-delegate in the default code** and the EIP-7851 dependency: keep the selector special case? Which of the competing designs? The `devnets/hegota/0` branch implements both; `forks/bogota` does not (G1) | status quo; [#12803], [#12838], [#12506], [#12865]; default account as one-off migration ([M#202]) | G1, G2, G3 |
| 8 | **Transient storage cleared between frames.** Confirm, and list what it breaks | keep and document; clear at a coarser boundary | E1 |
| 9 | **What other frames may read.** Forward introspection of later frames, status semantics, payer | restrict frame-data reads; fix or document status of unrolled frames; expose `payer` or allow one payment frame only | B4, D3, D4 |
| 10 | **Interfaces that pending PRs would change**: `HASCLAIM` operands, the signature hash, the null target | [#12930], [#12931], [#12932], [#12882], [#12845] | D5, D6, H3 |
| 11 | **Pure context and claim-only addresses** as permanent EVM concepts; final verifier addresses | accept; reduce to protocol verifiers only in the first version; coordinate addresses with L2s | F1, F2 |
| 12 | **Expiry verifier frame** as a consensus rule tied to one contract address. Its presigned deployment uses 247,960 of 250,000 gas | move the rules to the mempool or into the bytecode; drop "at most one"; [#12252] | F7 |
| 13 | **Nonce rules**: increment at `APPROVE`, plus two per transaction, overflow, contract senders | [#12864]; state the rule | B5 |
| 14 | **Emptied payer**: deletion and re-creation inside one transaction | specify | B6 |
| 15 | **`GASPRICE`** as a lower bound that depends on declared limits | keep and document; [#12642] | I1 |

### 1.1 Smallest-surface choice per topic

This is an assessment made for this document, not a position anyone has taken in the thread unless cited. The goal assumed is the one stated for the session: no new attack surface and as few new rules for developers as possible.

| Topic | Smallest surface | What it costs |
|---|---|---|
| State gas | One charging rule for all transaction types (EIP-8037 spill) and no live state-gas parameter | exact per-dimension block reservation; changes listed in the divergence document, section 1 |
| `APPROVE` | Valid only in `VERIFY` frames ([#12907]). `STATICCALL` then keeps its meaning everywhere else | stateful approvals in private pools, which no example uses; it does not close the B2 takeover, which a `VERIFY` frame still allows (6.4) |
| `ORIGIN` | Never let `ORIGIN == CALLER` hold for an address that could not send a legacy transaction | a rule for which address is returned instead |
| Replay | EIP-6780 per frame ([#12898]) | a contract created in one frame and destroyed in a later one stays |
| Introspection | Remove what no protocol-defined flow needs: `TXPARAM_TYPE`, live state gas, reads of later frames by third-party contracts (fork PR 2 commits 4 and 5 draft the last two) | flexibility for paymasters that inspect the whole transaction; needs a check of the canonical paymaster |
| Claims | Bind secp256k1 claims to key authority ([#12505]) and reject the zero message ([#12851]) | a state read for the signer account |
| Default code | No selector special case in the first version; migration by a dedicated mechanism decided together with EIP-7851 and EIP-8298 | accounts without code cannot disable ECDSA in the first version |
| Expiry | Rules in the mempool, contract unchanged | invalid expiry frames are valid on chain |

## 2. Catalogue of EVM-visible changes

### 2.1 New opcodes

All six halt exceptionally outside a frame transaction (finding D1). Confirmed in `frame_transaction_context`, [spec:frame.py] L71-79.

| Opcode | Stack in | Gas | Behaviour | Text | Spec | Findings |
|---|---|---|---|---|---|---|
| `APPROVE` `0xaa` | offset, length, scope | memory expansion only | Ends the call frame successfully with return data, like `RETURN`. Sets `sender_approved` and/or `payer`. Payment approval increments the sender's nonce and debits `max_cost` from the frame's target. Reverts unless `ADDRESS` is the frame's resolved target and the scope is allowed by the frame's flags | [L745-797](EIPS/eip-8141.md#L745-L797) | [spec:frame.py] L82-127, [spec:vm] L374-451 | B1 to B8 |
| `TXPARAM` `0xb0` | param | 2 | Transaction fields: type, nonce, sender, fees, blob count, signature hash, frame count, current frame index, remaining state gas | [L817-835](EIPS/eip-8141.md#L817-L835) | [spec:frame.py] L130-173 | A2, D1, D2, D6 |
| `FRAMEDATALOAD` `0xb1` | offset, frameIndex | 3 | `CALLDATALOAD` on another frame's `data` | [L837-849](EIPS/eip-8141.md#L837-L849) | [spec:frame.py] L199-220 | D4, D7 |
| `FRAMEDATACOPY` `0xb2` | memOffset, dataOffset, length, frameIndex | as `CALLDATACOPY` | `CALLDATACOPY` on another frame's `data` | [L851-868](EIPS/eip-8141.md#L851-L868) | [spec:frame.py] L223-258 | D4, D7 |
| `FRAMEPARAM` `0xb3` | frameIndex, param | 2 | Frame fields: target, limits, mode, flags, data length, value; for completed frames also status and gas used | [L870-895](EIPS/eip-8141.md#L870-L895) | [spec:frame.py] L261-335 | A2, A4, D2, D3, D4 |
| `HASCLAIM` `0xb4` | verifier, key, msg | 3 | 1 if some proof frame proves the claim | [L898-914](EIPS/eip-8141.md#L898-L914) | [spec:frame.py] L338-373 | D5 |

EIP-8141 also requires EIP-7851, which adds `SETSELFDELEGATE` (`0xA7`) and the code prefix `0xef0101`. Neither is in the `forks/bogota` reference spec; both are implemented on the `devnets/hegota/0` branch (finding G1).

### 2.2 Existing opcodes and invariants that behave differently in a frame transaction

| Item | Other transaction types | Frame transaction | Text | Evidence | Findings |
|---|---|---|---|---|---|
| `ORIGIN` | the signer | the frame's caller at every depth: `0xaa` in `DEFAULT`, `VERIFY`, `PROOF`; `tx.sender` in `SENDER` | [L451](EIPS/eip-8141.md#L451) | spec: [spec:frame_interpreter.py] L772-777 | C1, C3 |
| Top-level `CALLER` | an account without code, or with an EIP-7702 delegation | `0xaa`, or a sender that may hold real contract code | [L445-450](EIPS/eip-8141.md#L445-L450), [L1171-1175](EIPS/eip-8141.md#L1171-L1175) | spec: [spec:frame_interpreter.py] L294 | C1, C2 |
| State-gas charges (`SSTORE`, `CALL` with value, `CREATE`, code deposit, `SELFDESTRUCT`) | state reservoir, then `gas_left` | the frame's state pool only; otherwise the call frame halts | [L577-581](EIPS/eip-8141.md#L577-L581) | spec: [spec:gas.py] L607-631 | A1 |
| `GAS` | can pay state charges; can increase on a state refund | execution gas only | [L579](EIPS/eip-8141.md#L579) | spec: [spec:gas.py] L805-830 | A3 |
| `GASPRICE` | effective gas price | lower bound, depends on declared limits | [L566](EIPS/eip-8141.md#L566) | spec: [spec:frame_processing.py] L207-213 | I1 |
| `STATICCALL` guarantee | no state change | `APPROVE` changes the sender's nonce and the target's balance inside a static context | [L462-463](EIPS/eip-8141.md#L462-L463) | spec: no static check in [spec:frame.py] L82-127 | B1 |
| `TSTORE` / `TLOAD` | live for the whole transaction | cleared between frames | [L492](EIPS/eip-8141.md#L492) | spec: [spec:frame_interpreter.py] L769-770 | E1 |
| `SELFDESTRUCT` (EIP-6780) | deletes a contract created in the same transaction | same, where "same transaction" spans all frames; can reset the sender's nonce | [L617](EIPS/eip-8141.md#L617) | spec: [spec:system.py] L802-804 | E3 |
| Warm and cold access | `to`, sender, coinbase, precompiles and the access list are warm | sender, coinbase and precompiles are warm; no access list; `0xaa` is cold; warmth from earlier successful frames carries over | [L488-490](EIPS/eip-8141.md#L488-L490) | spec: [spec:frame_interpreter.py] L539-551, L721 | E2, H4 |
| `SSTORE` original value, refund counter | per transaction | per transaction, across frames; state-gas refills are attributed to the frame that paid | [L594-606](EIPS/eip-8141.md#L594-L606), [L643](EIPS/eip-8141.md#L643) | spec: [spec:storage.py] L142-175 | A4, E2 |
| Value transfer without enough balance | transaction invalid | frame reverts, transaction is included and paid for | [L453](EIPS/eip-8141.md#L453) | spec: [spec:frame_interpreter.py] L608-622 | H1 |
| Contract creation by transaction | `to` empty | none; an empty target means `tx.sender` | [L442](EIPS/eip-8141.md#L442) | spec: [spec:frame_transaction.py] L373-380 | G5, H3 |
| Sender nonce increment, fee debit | at the start, from the sender | at `APPROVE`, from the payer | [L786-793](EIPS/eip-8141.md#L786-L793) | spec: [spec:vm] L440-449 | B5, B6 |
| Call to an address without code | succeeds | succeeds, except: `VERIFY` runs the default code, and a self-call with selector `0xca5eb5e1` sets a delegation | [L712-743](EIPS/eip-8141.md#L712-L743) | `forks/bogota` implements the `VERIFY` case only; `devnets/hegota/0` implements the set-delegate case too (G1) | G1, G2 |
| Calldata floor | `max(total, floor)` | `max(execution, floor) + state` | [L645-656](EIPS/eip-8141.md#L645-L656) | spec: [spec:gas.py] L1475-1560 | A6 |
| Atomicity | one status, all or nothing | per frame; later frames run after a failure unless batched | [L460](EIPS/eip-8141.md#L460), [L468-474](EIPS/eip-8141.md#L468-L474) | spec: [spec:frame_interpreter.py] L683-855 | E4, E5 |

### 2.3 New addresses and account kinds

| Address or kind | What it is | What contracts observe | Text | Findings |
|---|---|---|---|---|
| `ENTRY_POINT`, `0x00…aa` | caller of `DEFAULT`, `VERIFY` and `PROOF` frames | an address anyone can call *as*; no code; holds 7,495 wei, 42.35 USDT and 3.011782 USDC on mainnet (divergence document, section 5) | [L39](EIPS/eip-8141.md#L39), [L449-450](EIPS/eip-8141.md#L449-L450) | C1, C2 |
| Protocol verifiers `0x81a1` (secp256k1), `0x81a3` (leanSPHINCS), provisional | claim-only addresses, evaluated natively by a proof frame | every message call to them halts in the callee, whatever code or balance is there | [L235-283](EIPS/eip-8141.md#L235-L283) | F2 |
| `EXPIRY_VERIFIER`, `0x8141…FfFf` | ordinary contract, deployed by a presigned transaction | a `VERIFY` frame targeting it is subject to extra validity rules | [L332-422](EIPS/eip-8141.md#L332-L422) | F7 |
| Account without code | gets "default code" in a frame transaction | can validate with a secp256k1 claim, pay for others, and set a delegation by a self-call | [L712-743](EIPS/eip-8141.md#L712-L743) | G2, G3 |
| Account with code `0xef0101` followed by an address | ECDSA-disabled delegation (EIP-7851) | delegated code runs; the key can no longer send other transaction types | [L743](EIPS/eip-8141.md#L743), [L1175](EIPS/eip-8141.md#L1175) | G2 |
| Contract as transaction sender | EIP-3607 is lifted for frame transactions | `tx.origin` can be a contract with real code | [L1171-1175](EIPS/eip-8141.md#L1171-L1175) | C1, B5 |
| Pure context | execution mode of a contract verifier in a proof frame | stricter than `STATICCALL`: own code, input, gas and precompiles only | [L223-233](EIPS/eip-8141.md#L223-L233) | F1 |

### 2.4 Lifetime of state inside one frame transaction

Confirmed in the reference spec except where noted.

| Lifetime | What |
|---|---|
| Call frame | execution gas forwarded by `CALL`; rollback of state, approval context and state-gas pool on revert or halt ([spec:interpreter.py] L452-453, L517-519) |
| Frame | transient storage; `ORIGIN` and top-level `CALLER`; both gas pools; `TXPARAM` current frame index |
| Atomic batch | rollback of state, logs, warm set, refund counter and state-gas attribution when a frame of the batch fails ([spec:frame_interpreter.py] L201-244) |
| Transaction | warm addresses and slots left by successful frames; `SSTORE` original values; refund counter; EIP-6780 created set and pending deletions; `payer` and `sender_approved`; the set of proven claims |

## 3. Findings

Each finding has an identifier, the kind of concern, a priority and the evidence label from section 0.

### A. State gas

#### A1. Strict state-gas pools: the same bytecode behaves differently per transaction type

**S D C · P1 · spec · review: filled**

- **Rule.** In a frame transaction a state charge draws only from the frame's `state_gas_left`: "Execution gas can never be spent on state charges" ([L581](EIPS/eip-8141.md#L581)). In every other transaction type EIP-8037 lets the charge draw from the reservoir and then from `gas_left`. The reference spec branches on the transaction type in `charge_state_gas` ([spec:gas.py] L607-631; legacy path L504-534, frame path L537-558).
- The pool is shared by all call depths of the frame and is not forwarded or capped per call ([L580](EIPS/eip-8141.md#L580)). Exhausting it is an exceptional halt of the current call frame, so the execution gas forwarded to that call is lost as well.

Problems:

1. **Starvation by the submitter.** `limits.state` is chosen by whoever builds the transaction. A contract that checks `gasleft()` and then treats a failed inner call as final can be made to record a failure: the gas check passes and the inner call halts on its first new slot. Named examples are ERC-2771 forwarders, Safe `safeTxGas`, ERC-4337 `callGasLimit` and the OP Stack `callWithMinGas` (divergence document, sections 1 and 6; [M#190]). The deployed code was not re-read for this document.
2. **Hoarding by a callee.** The gas given to a call no longer bounds the state the callee can create. A callee that returns successfully can drain the frame's pool, after which the caller's own state-creating writes halt ([M#172], citing the review on PR 12062; [M#199]; [M#190]). A maximal code deposit draws `MAX_CODE_SIZE × CPSB` state gas: Bogota raised `MAX_CODE_SIZE` to 65,536 bytes ([spec:interpreter.py] L93), so 100,270,080 state gas (the review's correction; the 37,601,280 figure was the Osaka 24,576-byte limit).
3. **Behaviour depends on the envelope.** [M#173] asked "the same contract behaves differently depending on the envelope, was that intended?". No author answered. [M#190]: "it needs an answer before Hegotá".
4. **Cost of a wrong estimate.** One unexpected new slot halts the call frame; at the top level that burns the frame's whole `limits.execution` (divergence document, section 3.7).

Options:

- (a) Use EIP-8037's rule in frames. Consequences are worked out in the divergence document, section 1: block state reservation becomes the sum of both limits, the payer bound changes, refills go to the executing frame, mempool rule 6 changes, and a receipt's state usage can exceed `limits.state`.
- (b) Keep strict pools and make exhaustion abort the whole frame. This prevents silent starvation and gives every callee a way to abort its caller.
- (c) Keep strict pools and add a per-call requirement: EIP-1930 `STRICTCALL` with a `state_gas` operand ([M#190]). It is a floor and not a cap, so it addresses problem 1 and not problem 2.
- (d) Keep and document.

No open pull request changes this rule.

#### A2. Live state-gas introspection

**F D · P1 · spec · review: read**

- `TXPARAM(0x0B)` returns the executing frame's remaining state gas ([L832](EIPS/eip-8141.md#L832); [spec:frame.py] L164-166). `FRAMEPARAM(0x0B)` returns a completed frame's state gas used, which "may subsequently decrease … or be restored" ([L892](EIPS/eip-8141.md#L892)).
- It is a second `GAS`-like observable. Contracts will hard-code state-gas amounts, so changing `CPSB` or the accounting model later (the EIP-7999 direction raised in [M#172]) becomes a compatibility break ([M#199]).
- It halts outside frame transactions, so a contract that runs under both envelopes cannot use it as its defence against A1 ([M#190]).
- By difference it reveals how much state a sub-call created ([M#199]).
- **Coupling with A1.** Under strict pools this parameter is the only on-chain defence against starvation. Removing it is safe only together with option (a) or (b) of A1.

Options, from the divergence document: remove `TXPARAM` `0x0B`; merge `FRAMEPARAM` `0x0A` and `0x0B` into one total that is final at frame exit; keep the static limit `0x09`. That document notes that EIP-8288 references `0x0A` and `0x0B`.

#### A3. `GAS` means different things per transaction type

**D · P3 · spec · review: filled**

In other transaction types `gas_left` pays state charges once the reservoir is empty and increases when a state refund returns spilled gas ([spec:gas.py] L805-830, L833-868). In a frame it is execution gas only ([L579](EIPS/eip-8141.md#L579)). Gas-reservation arithmetic written for one envelope is wrong for the other.

#### A4. A completed frame's state usage keeps changing, and `SSTORE` becomes frame-aware

**D · P2 · spec · review: read**

- When a later frame clears a slot that an earlier frame created, the earlier frame's `gas_used.state` is lowered ([L596-606](EIPS/eip-8141.md#L596-L606); [spec:gas.py] L561-604). `SSTORE` records and looks up the owning frame of each outstanding charge ([spec:storage.py] L157-175).
- A post-operation frame that bills the user from `FRAMEPARAM(0x0B)` bills a number that a later frame can still lower. Two reads in one frame can differ.
- With A1 option (a) the refill goes to the executing frame and receipts are final at frame exit.

#### A5. The sender-creation charge lands in the frame that approves payment

**D · P3 · spec · review: read**

- If `tx.sender` does not exist when payment is approved, `APPROVE` charges 183,600 state gas (120 bytes at 1,530) from the approving frame's pool ([L786](EIPS/eip-8141.md#L786), [L792](EIPS/eip-8141.md#L792); [spec:vm] L441-442). For a sponsored first transaction that is the sponsor's `VERIFY` frame.
- If the pool is short the `APPROVE` call frame halts. The transaction is invalid only when that halt is at the top of a `VERIFY` frame, so that the frame itself fails; a halt in a nested call, or in a `DEFAULT` frame, leaves the transaction able to settle through another payer. The review corrects an earlier reading here: `test_approve_sender_creation_unaffordable` ([test:state_gas] L351) pins the invalid case (approval at the top of a `VERIFY` frame), while `test_sender_creation_shortfall_halts_payment_approval` ([test:approval_edges] L1089) approves in a nested self-call of a `DEFAULT` frame, where the transaction stays valid and a second payer approves (both read, not run here).
- Whether the sender exists depends on its balance at inclusion, so the state limit a validation frame needs can change while the transaction is pending. The EIP lists the sender's balance as a mempool dependency for this reason ([L1042](EIPS/eip-8141.md#L1042)).

#### A6. Calldata floor is paid differently

**D · P3 · spec · review: read**

A frame transaction pays `max(execution, floor) + state` ([L645-656](EIPS/eip-8141.md#L645-L656)); EIP-8037 keeps `max(total, floor)`. The rationale accepts the difference ([L1371-1375](EIPS/eip-8141.md#L1371-L1375)). Estimators need both formulas, and the same workload costs differently per envelope.

### B. `APPROVE`

#### B1. `APPROVE` changes state inside a static context

**S · P1 · spec · review: read**

- The text says a `VERIFY` frame runs as a `STATICCALL` and "Only `APPROVE` can modify the state" there ([L462-463](EIPS/eip-8141.md#L462-L463)). The instruction's own behaviour ([L771-793](EIPS/eip-8141.md#L771-L793)) checks neither the static flag nor the frame mode.
- The reference spec has no such check either ([spec:frame.py] L82-127; `attempt_approval` in [spec:vm] L374-451), and child calls inherit the static flag as usual ([spec:system.py] L452).
- The reference tests pin this as intended, in every mode: `test_approve_inside_staticcall` and `test_approve_payment_inside_staticcall` ([test:frame_transactions] L524, L605) cover `VERIFY`, `DEFAULT` and `SENDER` frames. The first one's description: "the approval's effects are exempt from the static restriction wherever the approval runs, not only at the top of a `VERIFY` frame." Either option below therefore changes tests as well as text.
- Trace from [#12827]: a `DEFAULT` frame with `APPROVE_PAYMENT` in its flags targets `T`. `T` runs `STATICCALL(T, …)`. Inside it `ADDRESS == resolved_target`, so `APPROVE(0x1)` increments the sender's nonce and debits `max_cost` from `T`, within a static call.
- Effect: the EIP-214 guarantee that a `STATICCALL` changes no state stops holding for the nonce of `tx.sender` and the balance of the frame's target. In a `VERIFY` frame this is intended; code called during validation still sees a balance and a nonce change across a nested static call.

Options:

- [#12827]: `APPROVE` halts in a static context unless the frame mode is `VERIFY`.
- [#12907]: approval scope flags are valid only on `VERIFY` frames, so the case outside `VERIFY` cannot arise. It makes [#12827] unnecessary.
- [M#202], item 2, goes the other way: make `VERIFY` non-static and leave write bans to the mempool rules, because "there are two different static call contexts in the protocol".
- [#12839] widens the flags row to every mode but `PROOF`, for the EIP-7906 `ASSERT` mode. It conflicts with [#12907].

#### B2. Any code running as the frame's target can approve, at any depth

**S D · P1 · spec · review: run**

- The checks are: `ADDRESS` is the frame's resolved target, the scope is within the frame's flags, and the state conditions hold. Target and flags are chosen by whoever builds the transaction.
- `DELEGATECALL` and `CALLCODE` preserve `ADDRESS` ([L1321](EIPS/eip-8141.md#L1321)), and a re-entrant call into the target satisfies the check too. There is no depth restriction ([spec:frame.py] L114-121). Pinned by `test_approve_reached_through_another_contract` ("`APPROVE` checks only `ADDRESS`, not the call chain") and `test_approve_in_library_code` ([test:approval_edges] L59, L127).

Consequences:

1. **A contract can be made the payer, and its loss is bounded only by `max_fee`.** A contract that runs caller-supplied code through `DELEGATECALL`, even behind a static context or post-condition checks, becomes the payer of any frame transaction when that code executes `APPROVE(0x1)`. The charge is `max_cost`, which the fee budget caps at `tx.fees.max_fee` ([L1743-1745](EIPS/eip-8141.md#L1743-L1745)) and which can reach the payer's whole balance: the base fee is burned and the rest, up to `max_cost - base_fee_paid`, is paid to the block's coinbase as the tip ([spec:frame_processing.py] L236-248). The review corrects the earlier "loss bounded by gas used times price": the tip per unit of `gas_used` is uncapped, so fjl's "there is no way to drain these funds into another account" ([M#39]) does not hold — a builder that is the coinbase collects it. The emptied-payer case is pinned by a filled test (B6).
2. **A contract with reachable `APPROVE(APPROVE_EXECUTION)` is an account.** Whoever passes its validation can call anything *as* that contract in `SENDER` frames. [M#37] and [M#40] (thegaram33): `APPROVE` in a dapp's bytecode is an alternative control path, comparable to a backdoor function. fjl agreed and wrote "I'll put something about it in the EIP" ([M#41]). Security Considerations has no such note today.
3. **No survey of deployed bytecode.** Opcodes `0xaa` and `0xb0` to `0xb4` are undefined today. Deployed code that reaches them halts now and will execute them after the fork. Backwards Compatibility ([L1657-1665](EIPS/eip-8141.md#L1657-L1665)) contains no scan; EIP-8298 has one for `0xA7`.

**A read-only sandbox does not stop a takeover.** The review ran a throwaway test of the following against the reference spec, with its building blocks pinned by committed tests of theirs. A contract that evaluates supplied code "read-only" — calling itself with `STATICCALL` and running the supplied code with `DELEGATECALL` inside that static call — can be named as `tx.sender`, not merely made the payer. The supplied code calls `APPROVE` inside the `STATICCALL`; the approval counts (B1), so the contract is taken over. Every later `SENDER` frame then runs the contract's own code with `CALLER == ORIGIN ==` the contract, so a validation habit of "only accept calls from myself" does not hold either (C4). The contract-sender caller values are pinned by `test_origin_and_caller_of_a_contract_sender` and `test_sender_frame_calls_the_sender_as_itself` on the review's [`tests/frames-accepted-semantics`](https://github.com/fselmo/execution-specs/commits/tests/frames-accepted-semantics) branch (read here, not run). Restricting approval to `VERIFY` frames ([#12907]) does not close it, because a `VERIFY` frame can target any contract and the supplied code approves inside it.

Options: add the note promised in [M#41]; add a bytecode scan; restrict `APPROVE` to the top-level call of the frame. The last option breaks proxy accounts that reach their validation code through `DELEGATECALL`, which is why the current rule exists ([L1321](EIPS/eip-8141.md#L1321); [M#42], [M#46], [M#48]). Note that [#12907] does not remove consequence 1, because a `VERIFY` frame can still target any contract.

#### B3. Approval scope is valid on `DEFAULT` and `SENDER` frames

**S D · P1 · text · review: filled**

- The flags table allows approval scope with `DEFAULT`, `VERIFY` and `SENDER` ([L132](EIPS/eip-8141.md#L132)); the static constraints accept it on every frame that is not a proof frame ([L175](EIPS/eip-8141.md#L175)). The review notes these name the same set — approval on any non-proof frame — so this is a design choice, not a text inconsistency (K2 is withdrawn).
- History: [M#73] (frangio) asked what `APPROVE` does outside `VERIFY`. [M#74] (matt): it "behaves normally outside `VERIFY` frames". [M#76] (derek): the co-authors are "fine to disallow `APPROVE` in `SENDER` frames" and may keep it in `DEFAULT` frames for stateful approvals in private pools. The merged text still allows `SENDER`.
- `APPROVE_EXECUTION` in a `SENDER` frame can never succeed, since a `SENDER` frame requires prior approval ([L779](EIPS/eip-8141.md#L779)).
- Approval in a non-static frame allows validation with side effects and payment approval after execution. No example in the EIP uses it: in all seven frame tables the approval flags sit on `VERIFY` frames only ([L1457-1562](EIPS/eip-8141.md#L1457-L1562)). [#12907] adds that no public-mempool prefix uses it either. It is also the source of B1. The review fills `test_payer_writes_storage_before_approving_in_default_frame`: a payer writes storage and then approves payment in a `DEFAULT` frame, and because the frame is not static the write stays.

Options: [#12907] (its description says at least 10 execution-specs test functions approve from `DEFAULT` frames, and EIP-7906 needs a one-line follow-up); [#12839]; status quo.

#### B4. `payer` and `sender_approved` cannot be read

**D · P2 · spec · review: read**

- No `TXPARAM` returns the payer, the approval flags, `max_cost` or `max_gas` ([L821-832](EIPS/eip-8141.md#L821-L832); [spec:frame.py] L34-48).
- Several frames may carry `APPROVE_PAYMENT` scope, but a frame cannot ask whether payment is already approved, and `APPROVE` reverts if it is ([L783](EIPS/eip-8141.md#L783)). A "fallback paymaster" therefore needs a nested call that tries and reverts ([M#202], item 1, unanswered).
- Earlier answer on the base case ([M#2], [M#3]): only the first approval counts and a later one reverts its frame, without making the transaction invalid. That last part no longer holds for `VERIFY` frames: a `VERIFY` frame that reverts makes the transaction invalid ([L464](EIPS/eip-8141.md#L464); the review corrects the earlier citation of L463, which is the static/`APPROVE` exemption).
- Contracts cannot find out who pays. `tx.origin` is not the payer (C3).
- A post-operation frame can only infer that it is the payer from frame structure and status.

Options ([M#202]): expose `payer`, or allow exactly one frame with payment scope.

#### B5. Nonce rules

**D C · P2 · spec · review: filled**

The account nonce is compared once at the start ([L431](EIPS/eip-8141.md#L431)) and incremented when payment is approved ([L786-793](EIPS/eip-8141.md#L786-L793)).

1. Sender code that runs before approval, for example in a deploy frame, and executes `CREATE` raises the nonce first. The transaction then raises it by two: the reference spec has no second nonce comparison at approval and only increments ([spec:vm] L441-443). [M#183], item 8, reports this reading. The review now fills it: on its [`tests/frames-replay-nonce`](https://github.com/fselmo/execution-specs/commits/tests/frames-replay-nonce) branch, `test_deployed_account_next_nonce` deploys the sender in its first transaction and shows the account at nonce 2, or 3 when its code runs `CREATE` before approving, and `test_second_transaction_nonce` checks that the next transaction must carry that nonce. Nonce tracking that assumes one increment per transaction is wrong.
2. The static check is `tx.nonce < 2**64 - 1` ([L148](EIPS/eip-8141.md#L148); pinned by `test_nonce_at_maximum`, [test:admission_validity] L109), but after such a `CREATE` the increment can overflow. The review ran this and found the reference spec raises a bare `OverflowError` when a contract sender at `2**64 - 2` runs `CREATE` and then approves (`block_access_lists.py` line 797, the `U64(post_nonce)` conversion); the control at `2**64 - 3` fills. [#12864] makes payment approval halt in that case and defines the result.
3. For a contract sender the account nonce is its `CREATE` counter. Every frame transaction it sends shifts the addresses of its future `CREATE` children (analysis).
4. Replay protection rests on this single increment; see E3.
5. `TXPARAM(0x01)` may stop being the account nonce if keyed nonces (EIP-8250) activate ([L1739-1741](EIPS/eip-8141.md#L1739-L1741)).
6. `APPROVE` increments the nonce; it does not set it from `tx.nonce` ([spec:vm] L441-443). The review observes that a variant which set it to `tx.nonce + 1` instead would move the nonce *backward* after a `CREATE` in an earlier frame, so the increment is load-bearing. Fork PR 3 commit 8 documents the rule in the EIP.

#### B6. Payer balance: read at `APPROVE`, held in escrow, and the emptied payer

**D T · P2 · spec · review: filled**

- The payer's balance is read and reduced by `max_cost` when `APPROVE` runs, not at the start ([L784-787](EIPS/eip-8141.md#L784-L787); [M#183], item 8). The unused part returns after the last frame, without code execution.
- During the execution frames `BALANCE(payer)` is lower by the unspent escrow. This now applies to contract payers whose accounting reads their own balance.
- If `max_cost` equals the whole balance of a payer with nonce 0 and no code, the reference spec deletes the account at once (`modify_state`, [spec:state_tracker.py] L591) and the settlement refund re-creates it ([spec:frame_processing.py] L248). In between the payer does not exist, so a value transfer to it pays the new-account charge. The EIP text does not cover this ([M#183], item 7; [M#199], which also asks how the state-gas journal should treat it). A rule is needed. The review fills it on its [`tests/frames-destroy-settlement`](https://github.com/fselmo/execution-specs/commits/tests/frames-destroy-settlement) branch: `test_payer_left_with_nothing` leaves an EOA payer that held exactly `max_cost` with nothing back, so the account ceases to exist; and a frame that then transfers value to the emptied payer is charged the new-account state gas and halts if its pool is one unit short (the review's "ran tonight" B6).

#### B7. Execution approval covers every later `SENDER` frame

**D · P2 · text · review: filled**

`sender_approved` is one flag for the transaction ([L1721-1727](EIPS/eip-8141.md#L1721-L1727)). Validation code that approves on anything other than a proof over the canonical signature hash authorises an open-ended list of frames, and an observer can reuse that approval with other `SENDER` frames. The EIP states this; it is listed here because the protocol does not enforce it and every account author must get it right. [M#200] and [M#201] ask how an account binds a second approval to exact actions; unanswered.

#### B8. Rollback wording

**T · P3 · spec · review: read**

[L460](EIPS/eip-8141.md#L460) says the approval context is discarded when a frame *reverts*. The reference spec restores it on an exceptional halt too ([spec:interpreter.py] L500-519). [#12776] aligns the wording ([M#183], item 3).

### C. `ORIGIN`, `CALLER` and `ENTRY_POINT`

#### C1. `tx.origin == msg.sender` holds at the top of every frame

**S C · P1 · spec · review: filled**

- `ORIGIN` returns the frame's caller at every depth ([L451](EIPS/eip-8141.md#L451); [spec:frame_interpreter.py] L772-777 and L294; [spec:environment.py] L89-109). EIP-3607 is lifted for frame transactions ([L1171-1175](EIPS/eip-8141.md#L1171-L1175)).
- EIP-7702 already lets code at a delegated account pass this check. What is new:
  1. `0xaa` passes it for anyone, with no authentication.
  2. A sender with real contract code passes it. Its controller need not be the same on another chain.
  3. The check no longer implies that a function is called once per transaction, or that `msg.data` equals the transaction's data.
- Dependencies verified in source by the divergence document (sections 5 and 6, read on 2026-12-14): OP Stack `EOA.isSenderEOA()` and `OptimismPortal2.depositTransaction` skip address aliasing on this check; zkSync `Mailbox` and Scroll `EnforcedTxGateway` decide the same way; Arbitrum `CallerChecker.isCallerCodelessOrigin()` relies on it for two other meanings; zkSync treats addresses up to `0xffff` as system contracts, which an unaliased `0xaa` passes.
- [M#165] asked whether anyone measured how much deployed `tx.origin` logic this breaks. Unanswered. Backwards Compatibility says only that the pattern is discouraged ([L1659](EIPS/eip-8141.md#L1659)). Fork PR 3 commit 6 expands it to list the `ORIGIN`, call-gas, `GAS` and access-list assumptions that do not hold in a frame transaction.
- The review fills the caller values directly: `test_origin_and_caller_of_a_contract_sender` and `test_origin_of_a_contract_sender_in_a_nested_call` (on `tests/frames-accepted-semantics`) show `ORIGIN == CALLER ==` the contract sender at the top of a `SENDER` frame, and `ORIGIN` still the frame's caller one call deeper — which the EIP-8141 directory had pinned only through warmth.

Options (divergence document, section 5): return `tx.sender` in every frame, which fixes the `0xaa` case only; keep the EIP-3607 invariant for `ORIGIN`, so that `ORIGIN == CALLER` holds at the top level only for a sender that could also send a legacy transaction; rely on bridge upgrades, which does not help immutable contracts.

#### C2. `msg.sender == ENTRY_POINT` is not authentication

**S D · P2 · spec · review: filled**

- Anyone can send a `DEFAULT` frame to any target with any data, and the caller is `0xaa`. The ERC-4337 `onlyEntryPoint` habit becomes an open function (divergence document, section 3.2).
- Whatever `0xaa` owns is public. The divergence document (section 5) checked mainnet on 2026-12-14 and found 42.35 USDT and 3.011782 USDC among nine major tokens. Approvals, roles and other assets naming `0xaa` were not checked there or here.
- ETH at `0xaa` is locked (7,495 wei on mainnet, same source), because `DEFAULT` frames carry no value ([L163](EIPS/eip-8141.md#L163)).
- `eth_call` with `from` set to `0xaa` produces `ORIGIN == CALLER == 0xaa` outside a frame transaction ([M#176]).
- Open question: should the EIP reserve `ENTRY_POINT` for frame transactions ([#12870], question 2)? Fork PR 3 commit 5 adds a Security Considerations note that `ENTRY_POINT` identifies no one and nothing should be granted to it.

#### C3. `tx.origin` is neither the signer nor the fee payer

**D C · P2 · analysis · review: read**

- A contract that sends gas refunds or rewards to `tx.origin` pays `0xaa` in a `DEFAULT` frame: the ETH is locked and tokens can be taken by anyone. In a `SENDER` frame of a sponsored transaction it refunds the sender for gas the sponsor paid. Arbitrum's `SequencerInbox` records `tx.origin` as the account that paid for a batch (divergence document, section 6). Deployed refund patterns were not surveyed.
- In `DEFAULT` and `VERIFY` frames the real sender is readable only through `TXPARAM(0x02)`, which halts outside frame transactions (D1).
- `ORIGIN` is cold in `DEFAULT` and `VERIFY` frames ([L488](EIPS/eip-8141.md#L488)) and warm in other transaction types.

#### C4. A `SENDER` frame targeting the account itself passes `msg.sender == address(this)` guards

**S D · P2 · spec · review: filled**

A `SENDER` frame whose resolved target is `tx.sender` runs the account's own code with `CALLER == ORIGIN == ADDRESS` ([L445-451](EIPS/eip-8141.md#L445-L451)), at the top of the frame and in a nested self-call alike (`test_sender_frame_calls_the_sender_as_itself`, on the review's `tests/frames-accepted-semantics` branch, read here). Normally that equality arises only when a contract calls itself. A guard of the form `require(msg.sender == address(this))`, used to gate an internal entry point — multicall dispatch, a self-only configuration function — therefore holds at the top of such a frame. Whoever can make the account approve, including through the B2 takeover, can reach that entry point directly. The review raises this as a new item: "a `SENDER` frame aimed at the account itself passes 'only self' guards."

### D. New opcodes and introspection

#### D1. The new opcodes halt outside frame transactions

**D F · P1 · spec · review: read**

[L773](EIPS/eip-8141.md#L773), [L803](EIPS/eip-8141.md#L803); [spec:frame.py] L71-79.

1. There is no clean test for "am I in a frame transaction". `TXPARAM(0x00)` halts in other types. The only test without a sub-call is `ORIGIN == ENTRY_POINT`, which fails in `SENDER` frames and can be produced by `eth_call` ([M#174], [M#176]). A guarded sub-call works as a transaction-type oracle, although it cannot tell the halt from running out of gas ([#12870]).
2. Signature validation built on `HASCLAIM`, such as ERC-1271 for a post-quantum account, works only inside a frame transaction that carries the proof frame. A relayer using another transaction type cannot satisfy it and a plain `eth_call` cannot check it (divergence document, section 3.4; benaadams in the review of [#12803]).
3. Libraries cannot be shared between envelopes, and the on-chain defence against A1 is unavailable to contracts that run under both ([M#190]).
4. If a later fork defines these opcodes for other transaction types, deployed code that relies on the halt changes behaviour ([#12870]).

Unanswered questions to the authors: is the halt by design, and what is the reason for it? It came in with PR 11870 without a stated reason ([M#174], [M#176], [#12870] questions 1 to 3).

Options: keep the halt and add the text of [#12870]; define the read-only opcodes for every transaction type by treating a legacy transaction as one frame; drop `TXPARAM_TYPE`, which is a pure type discriminator in either case (divergence document, section 4). Fork PR 2 commit 5 takes a middle path: `TXPARAM(0x00)` answers in every transaction type while the rest keep halting, giving code a clean type test; its open point is the value during a protocol call that has no transaction.

#### D2. Undefined parameters halt, undefined modes invalidate the transaction, and both get defined later

**F · P2 · text · review: read**

- Undefined `TXPARAM` and `FRAMEPARAM` parameters halt ([L835](EIPS/eip-8141.md#L835), [L893](EIPS/eip-8141.md#L893)). An undefined `mode`, by contrast, does not halt: it fails the static constraint `frame.mode in (DEFAULT, VERIFY, SENDER, PROOF)` ([L160](EIPS/eip-8141.md#L160)), so the whole transaction is invalid. The review corrects the earlier wording that said undefined modes halt.
- Already proposed: `TXPARAM` `0x0C` to `0x0F` (EIP-8250, [#12855]), `TXPARAM` `0x10` ([#12931]), and a new mode value (EIP-7906 `ASSERT`; [L123](EIPS/eip-8141.md#L123)). `TXPARAM` `0x05` and `0x06` are unassigned.
- The extension policy for modes is already stated ([L124](EIPS/eip-8141.md#L124): a new mode adds its value to the set and does not change how existing values are checked). The gap the session should close is the parameter side: deployed code that relies on a halt for an unknown `TXPARAM`/`FRAMEPARAM` value changes meaning when a later fork defines it, and the specification does not state an extension policy there.

#### D3. A frame's status does not say that its effects exist

**D S · P2 · spec · review: filled**

1. A frame that succeeded and was then rolled back with its atomic batch keeps status 1, in the receipt and through `FRAMEPARAM`, with empty logs and zero state gas ([L471](EIPS/eip-8141.md#L471); [spec:frame_interpreter.py] L201-244). Code that reads `status(i) == 1` must also check that no later frame of the same batch failed. [M#197] raises this for wallets and explorers; unanswered. The review pins the `FRAMEPARAM` side too (only the receipt side was pinned before). Fork PR 2 commit 1 proposes a new status `0x3` for a frame that succeeded and was then unrolled, which would let a reader tell it from one whose effects stayed.
2. Status reflects the top-level call only. An ERC-20 `transfer` that returns `false` leaves status 1 ([M#180]). In Example 3 ([L1520-1538](EIPS/eip-8141.md#L1520-L1538)) the user's call runs at the sponsor's expense if the fee transfer failed ([M#178]). matt acknowledged it in [M#181]; the example is unchanged. The review goes further: the sender builds every frame of Example 3, including the payment frame the sponsor checks, so the payment can be undone or starved four ways after the sponsor has approved — an `ATOMIC_BATCH_FLAG` on the payment frame that a later frame unrolls, too little execution gas, too little state gas, or a value the sender cannot pay — and the sponsor pays each time (`test_sponsor_checks_the_next_frame_before_approving` on `tests/frames-accepted-semantics`, read here; K10, E5). Fork PR 3 commit 9 has the example's sponsor check the whole payment frame, not only its target and data.
3. A call to an address without code succeeds ([L726-727](EIPS/eip-8141.md#L726-L727)), so a mistyped or not yet deployed target yields status 1.
4. Reading status or gas used of the current or a later frame halts instead of returning a sentinel ([L881](EIPS/eip-8141.md#L881), [L886-887](EIPS/eip-8141.md#L886-L887)).
5. A frame's return data cannot be read by other frames. [M#137] asked for `FRAMERETURNDATASIZE` and `FRAMERETURNDATACOPY`; unanswered. A similar request was withdrawn in [M#131].
6. Status has three values, not two: 0 failed, 1 succeeded, 2 skipped because its atomic batch failed ([L295](EIPS/eip-8141.md#L295), [L891](EIPS/eip-8141.md#L891)). A check written as `status != 0` counts a skipped frame as a success (analysis).

#### D4. Every contract can read every other frame

**S D · P2 · spec · review: read**

- `FRAMEPARAM` works at any call depth in any non-proof frame and reads the fields of any frame, a proof frame included: its target, limits, mode, flags, data length, value, and for completed frames status and gas used ([L870-896](EIPS/eip-8141.md#L870-L896)). `FRAMEDATALOAD` and `FRAMEDATACOPY` read another frame's `data`, and halt when the executing frame or the target frame is a proof frame ([L799-815](EIPS/eip-8141.md#L799-L815); [spec:frame.py] L176-258). The review corrects the earlier reading that no opcode reads a proof frame: `FRAMEPARAM` does (target, limits, flags, data length and the rest); only the two data-reading opcodes refuse a proof frame, and only for its `data`.
- New surface: a contract the user calls in one frame can read the target, value and calldata of the user's later frames and act on them in the same transaction. Today a callee sees only its own calldata. The EIP mentions this for paymasters ([L1699-1701](EIPS/eip-8141.md#L1699-L1701)) and not for third-party contracts.
- The fields of a later frame say nothing about whether it will run: it can fail, be skipped, or run on other state. [M#171] asked whether forward introspection is intentional and can be relied on; unanswered.

Options: restrict frame-data reads to `VERIFY` frames, or to earlier frames; keep and document. Fork PR 2 commit 4 restricts all three instructions to code that executes as the frame's resolved target (and the helpers it reaches by `DELEGATECALL`), hiding the frame list from any contract the target merely calls.

#### D5. Rules a developer must follow when using `HASCLAIM`

**S D · P2 · spec, except where noted · review: read**

1. A result of 1 means only that the named verifier's call succeeded. Any contract can be a verifier, and one that returns `false` instead of reverting accepts every proof ([L1747-1749](EIPS/eip-8141.md#L1747-L1749)). Passing an untrusted `verifier` bypasses authentication.
2. Claims belong to the whole transaction. Any contract in any frame can test any claim, so a proof over an explicit `msg` made for one contract satisfies every contract that accepts the same triple. Separating domains inside `msg` is the application's job. The result does not depend on how many frames prove a claim, so threshold logic must count distinct keys ([L912](EIPS/eip-8141.md#L912)).
3. A zero `msg` means the signature hash inside a proof frame and the digest zero as a `HASCLAIM` operand ([L910](EIPS/eip-8141.md#L910)).
4. **A retired key still proves claims.** `HASCLAIM(SECP256K1_VERIFIER, X, m)` returns 1 after `X` disabled ECDSA or holds code ([L1737](EIPS/eip-8141.md#L1737)). The canonical paymaster keeps accepting such a key. [#12505] would reject built-in signatures from accounts that retired key authority; tcoratger notes in its review that the gap is still open on master.
5. **One forgeable message.** For an explicit `msg` equal to the curve order, anyone who knows the public key can produce a valid proof ([#12851]; reported with a script, not re-checked).
6. Proof bytes are not signed, and the transaction hash is malleable for a verifier that accepts several proofs of one claim ([L1703-1705](EIPS/eip-8141.md#L1703-L1705)). Code must rely on claims and never on proof bytes.
7. The operands may change: [#12930] replaces the three stack words by `(verifier, offset, length)` over memory.

#### D6. Three competing definitions of the signature hash

**F · P2 · text · review: read**

`TXPARAM(0x08)` returns a 32-byte Keccak hash today. [#12931] makes the signing hash 40 bytes and adds `TXPARAM(0x10)` for the rest; [#12845] replaces it by an SSZ `hash_tree_root` under SHA-256; [#12882] changes its preimage. Account code that stores or compares the signature hash depends on the outcome.

#### D7. Smaller items

**P3 · review: read**

- `FRAMEDATALOAD` and `FRAMEDATACOPY` halt for a frame index out of range or a proof frame, even for a zero-length copy, while a data offset out of range reads zeros, as in `CALLDATACOPY` ([L805-815](EIPS/eip-8141.md#L805-L815); [spec:frame.py] L199-258). The second part settles the out-of-bounds question in [M#149] (SamWilsn). The other question there, whether this many opcode slots is acceptable, got no reply; the count is now six, plus `0xA7` from EIP-7851.
- Fee parameters may be as large as `2**256 - 1` ([L149-150](EIPS/eip-8141.md#L149-L150)), so on-chain fee arithmetic can overflow. [#12863] caps them at `2**128`; [#12775] bounds the product.
- Solidity cannot emit the new opcodes ([L1109](EIPS/eip-8141.md#L1109)). The canonical paymaster reaches them through a Yul helper called by `DELEGATECALL`, which is the pattern of B2.
- EIP-7851 `SETSELFDELEGATE` and EIP-8298 `SETCODEFROM` both claim opcode `0xA7` ([eip-7851.md L32](EIPS/eip-7851.md#L32), [eip-8298.md L34](EIPS/eip-8298.md#L34)). EIP-8141 requires the first and refers to the second.

### E. What frames share and what they do not

#### E1. Transient storage is cleared between frames

**S D C · P1 · spec · review: read**

[L492](EIPS/eip-8141.md#L492); [spec:frame_interpreter.py] L769-770. The clearing also applies between the frames of an atomic batch.

1. Frames are not a multicall. ERC-7674 temporary approvals, EIP-8151 vouches and any hand-off through `TSTORE` do not reach the next frame (divergence document, section 3.3).
2. Guards that mean "per transaction" and use transient storage become "per frame": one action per transaction, detection of a deposit and withdrawal in the same transaction, per-transaction caches. The action can be split over frames, atomically with a batch (analysis; deployed uses were not surveyed).
3. Reentrancy locks are not affected, because frames do not nest.

Options: keep and list it under Backwards Compatibility; clear at a coarser boundary, for example only when the caller changes.

#### E2. Mixed lifetimes

**D · P3 · spec · review: read**

Section 2.4 lists what lives per call, per frame, per batch and per transaction. One consequence: the gas a frame needs depends on whether earlier frames succeeded, because a failed frame's warm accesses are discarded ([L490](EIPS/eip-8141.md#L490)). A later frame can run out of gas because an earlier one failed.

#### E3. Replay: a transaction can reset its own sender's nonce

**S · P1 · spec · review: filled**

- The EIP-6780 created set is transaction-scoped ([spec:state_tracker.py] L96; [spec:system.py] L802-804). Deletion at the end of the transaction clears nonce and code but preserves the balance (`clear_account_preserving_balance`, [spec:frame_processing.py] L331-332; [spec:state_tracker.py] L494-515).
- A transaction that deploys its own sender and has it self-destruct, in a later frame or in the deploy frame, ends with sender nonce 0. The same transaction, with the same hash, is valid again and charges its payer each time. With the canonical paymaster one owner signature is enough and it cannot be revoked ([#12898]; first reported by soispoke in a review of PR 12714).
- The reference tests pin the replay as current behaviour: `test_self_destructed_new_account_replays_its_transaction` includes one sponsored transaction in two consecutive blocks and expects both to be valid ([test:proof_accounts] L322). The review corrects the attribution: the test came with execution-specs PR 4123, not PR 4166 (which is open and adds a paymaster sponsor).
- **Self-beneficiary replay (new in the review).** When the self-destructing sender is also its own `SELFDESTRUCT` beneficiary, the balance-preserving deletion leaves it enough to pay for the next copy, so the sender itself — not only a sponsor — pays for every replay. The review extends the chfast case ([#12898]) with this and fills the settlement on its replay-nonce and destroy-settlement branches (`test_self_destructed_sender_pays_for_its_own_replay`, `test_created_payer_self_destructs`, read here).

Options:

- [#12898]: apply EIP-6780 per frame. A contract created in one frame and self-destructed in a later one is then no longer deleted.
- `SELFDESTRUCT` never deletes `tx.sender`. Rejected in [#12898] because it makes the opcode depend on the transaction context.
- [#12893] (draft) adds a transaction-level state-gas refill for contracts created and destroyed in one transaction. It assumes the transaction-scoped rule and needs to be reconciled with [#12898].

Related: the review corrects a claim here. A contract's code is not gone in a later frame through `SELFDESTRUCT`: an account self-destructed in one frame keeps its code until the transaction ends ([spec:system.py] L802-804; the deletion runs after the last frame). Code does disappear between frames only through a batch unroll, which undoes the frame that created it. A delegate created in the same transaction can still be removed ([L1731](EIPS/eip-8141.md#L1731)).

#### E4. Atomic batches

**S D · P2 · spec · review: read**

1. Every account, including one without code, gets an all-or-nothing sequence of calls in which `tx.origin == msg.sender` holds at each step (analysis). EIP-7702 is the precedent.
2. Frames rolled back with the batch keep status 1 (D3), and their execution gas is still charged.
3. [M#189] asked whether a failing frame unwinds value moved by earlier frames of the batch. It does: the whole batch state is restored ([spec:frame_interpreter.py] L232). Nobody answered in the thread.
4. `VERIFY` frames and approval scopes are excluded from batches ([L181-190](EIPS/eip-8141.md#L181-L190)).

#### E5. No atomicity by default

**D · P2 · text · review: filled**

A failed frame neither undoes earlier frames nor stops later ones ([L460](EIPS/eip-8141.md#L460), [L474](EIPS/eip-8141.md#L474)). An approval followed by a failed swap stays in place unless the two are batched. [M#77] expects many developers to assume atomic `SENDER` frames. The EIP's own Example 3 shows how easily this goes wrong (D3).

### F. Proof frames, pure context and protocol verifiers

#### F1. The pure context is a new, permanent execution mode

**F D · P2 · spec · review: read**

- The text lists what is banned ([L227-229](EIPS/eip-8141.md#L227-L229)); the reference spec lists what is admitted ([spec:instructions] L402-432, enforced in [spec:interpreter.py] L491-494 and [spec:system.py] L931-933). The reference test `test_pure_context_opcodes` ([test:proof_frames] L1570) names the same 31 banned instructions as the text and asserts that every other instruction valid on the fork is admitted; it passes against the spec.
- "An instruction introduced by a later EIP results in an exceptional halt unless that EIP permits it" ([L229](EIPS/eip-8141.md#L229)). Every future opcode and precompile EIP must classify itself for this mode.
- `GAS` is admitted, so a verifier's result may depend on the frame's `limits.execution` ([L1295](EIPS/eip-8141.md#L1295)).
- A verifier is one contract within the code size limit that can call only precompiles ([L1299](EIPS/eip-8141.md#L1299)). Schemes that do not fit are pushed towards protocol verifiers (F6).
- The rule for "a precompile that reads state, such as `ECRECOVER` when EIP-8151 is active" ([L228](EIPS/eip-8141.md#L228)) has no counterpart in the `forks/bogota` reference spec. The review found it on `devnets/hegota/0`, where the pure context also rejects state-reading precompiles ([`system.py` L942-948](https://github.com/ethereum/execution-specs/blob/e11f9175311b0889344d6abc3dfc9724dd815bca/src/ethereum/forks/bogota/vm/instructions/system.py#L942-L948), the `STATE_READING_PRE_COMPILED_CONTRACTS` set). A contract verifier that calls `ecrecover` thus works on `forks/bogota` and halts on the devnet branch — the kind of divergence G1 warns about.

#### F2. Claim-only addresses are a new class of address

**C D · P2 · spec · review: read**

- Any message call to a protocol verifier address halts in the callee, whatever code or balance is there, and a value transfer is rolled back ([L239](EIPS/eip-8141.md#L239); [spec:interpreter.py] L471-477). An EIP-7702 delegation to one resolves to empty code ([L241](EIPS/eip-8141.md#L241)); the review places this rule precisely in [spec:interpreter.py] L471-477 (a call reaching a verifier through a delegation runs nothing), while [spec:eoa_delegation.py] L103, L187 cover the distinct case of a delegation designation stored *at* the verifier's own address. The address may be a `SELFDESTRUCT` beneficiary ([L245](EIPS/eip-8141.md#L245)). It is not pre-warmed outside proof frames ([L233](EIPS/eip-8141.md#L233)), unlike a precompile.
- The halt takes all gas forwarded to the call. A transaction of any other type sent to the address is included, fails and uses its whole gas limit (`test_verifier_call_consumes_forwarded_gas`, `test_transaction_to_verifier`; [test:protocol_verifier_calls] L172, L549).
- Consequences: a plain transfer to the address succeeds before the fork and fails from the activation block on (pinned by `test_protocol_verifier_address_across_the_fork`, [test:fork_transition] L126); ETH that arrives through `SELFDESTRUCT` cannot leave (analysis); `EXTCODESIZE` is 0 while every call fails, which matches neither "contract" nor "account without code" (analysis).
- `0x81a1` and `0x81a3` are provisional ([L49](EIPS/eip-8141.md#L49)). Final addresses must lie in the EIP-1352 range `0x0` to `0xffff` ([L237](EIPS/eip-8141.md#L237)), the range L2s use for their own precompiles (divergence document, section 6).

#### F3. Two meanings of "valid secp256k1 signature of account X"

**S · P2 · text · review: filled**

`ecrecover` and `SECP256K1_VERIFIER` claims diverge. With EIP-8151, `ecrecover` returns nothing for an account with regular code unless the account vouches, and vouches are transient (E1). Claims ignore the account's code (D5, item 4) and apply different encoding rules ([L257-268](EIPS/eip-8141.md#L257-L268)). The EIP describes the effect for migrated accounts ([L1735-1737](EIPS/eip-8141.md#L1735-L1737)). An application must know which of the two it relies on.

#### F4. A proof frame is charged its full execution limit

**D · P3 · spec · review: read**

[L219](EIPS/eip-8141.md#L219), [L626](EIPS/eip-8141.md#L626); [spec:frame_interpreter.py] L787-798. Every other frame gets unused gas back. For schemes whose verification cost varies per signature the signer must compute the limit before signing or overpay: [M#208] measured a spread of 126,780 gas for an SLH-DSA-128s contract verifier. The limit is covered by the signature hash, so it cannot be adjusted afterwards.

#### F5. leanSPHINCS

**S D · P2 · reported · review: quotes hold**

- The verifier signs the 32-byte `msg` followed by four zero bytes ([L278](EIPS/eip-8141.md#L278)). The draft stack [#12930], [#12931], [#12932] moves to pinned parameters with a 40-byte key, a 40-byte message and a 6,772-byte signature. [#12931] gives the reason: "Padding or rehashing a 32-byte digest would preserve every collision in it."
- [#12932] adds that the scheme is under audit and that its analysis "describes a failure of message binding well below `2**100` work. Accounts must check the expected key and the full message, not use a signature as a unique identifier." Not assessed here.
- A key supports a limited number of signatures, and the protocol does not count them ([L1751-1753](EIPS/eip-8141.md#L1751-L1753)). A paymaster that signs an explicit message per sponsored transaction must count its own.
- A leanSPHINCS transfer was measured at 385,056 gas ([M#205]).

#### F6. Stateful hash-based schemes do not fit the public mempool

**D · P3 · reported · review: quotes hold**

- Contract verifiers measured in the thread: LMS H10/W4 at 181,653 to 212,188 gas ([M#204]); SLH-DSA-128s at 767,408 to 894,188 gas ([M#208], [M#209]). `MAX_VERIFY_GAS` is 100,000 ([L926](EIPS/eip-8141.md#L926)).
- Unanswered question to the authors ([M#204], [M#205]): are such checks meant to be valid but not public, or is a protocol verifier for a stateful scheme planned?
- Accounts that use the nonce as a one-time-key index ([M#192], [M#194]) depend on the nonce rules of B5. A fee bump signs a second message with the same leaf.

#### F7. The expiry verifier frame is a consensus rule tied to one contract address

**C T · P2 · spec · review: filled**

- A `VERIFY` frame whose target is `EXPIRY_VERIFIER` must have zero flags, value and state limit and 8 bytes of data, and a transaction may contain at most one ([L332-343](EIPS/eip-8141.md#L332-L343); [spec:frame_transaction.py] L667-680). Transaction validity thus depends on a frame naming one specific ordinary contract.
- Raised in [M#199], unanswered:
  - the runtime bytecode does enforce the 8-byte data length and the deadline (`CALLDATASIZE == 8`, then `TIMESTAMP > expiry → revert`), but the flags, the zero state limit and "at most one" are not in the bytecode and are extra client-side validation (the review's correction of "not enforced by the bytecode");
  - "at most one" protects nothing, since the lowest deadline governs;
  - the runtime code uses `PUSH0` ([L353](EIPS/eip-8141.md#L353)), which a chain adopting frames must have;
  - the suggestion is to move the rules to the mempool or into the bytecode.
- Clients may skip the EVM execution when "the externally observable result is identical", and the text itself warns about chains with another contract at that address ([L395](EIPS/eip-8141.md#L395)).
- **Before the contract is deployed (new in the review).** `EXPIRY_VERIFIER` holds no code until the presigned transaction lands, so an expiry frame runs the default code, which reverts for a `VERIFY` frame without approval scope — the whole transaction is invalid. A client that takes the L395 native shortcut and checks the expiry directly would instead accept it: a consensus split for the window between activation and deployment. The review fills `test_expiry_frame_without_the_verifier_contract`, and fork PR 3 commit 11 adds the warning to the EIP.
- The presigned deployment has a gas limit of 250,000 ([L406](EIPS/eip-8141.md#L406)). Running the reference test `test_expiry_verifier_deployment` ([test:contract_deployment] L52) for this document shows what it pays when the address does not exist yet: 247,960 gas, of which 24,580 is execution gas and 223,380 is state gas (146 bytes at 1,530). The margin is 2,040 gas. With a `CPSB` of 1,544 or more, or on a chain with a higher state-gas price, the transaction runs out of gas; the synthetic sender's nonce is then used up and the address cannot be deployed that way (divergence document, section 6, which had estimated about 248,000 by hand). The same test shows a way around it: when the address already holds a balance the deployment pays 64,360 gas, because the new-account charge of 183,600 falls away.
- [#12252] (draft) adds `valid_after` with a new runtime; a reviewer asks whether it is still wanted.

#### F8. Stale reference

**T · P3 · text · review: read**

`P256_VERIFIER` appears at [L1427](EIPS/eip-8141.md#L1427) and is defined nowhere. The reference tests treat it as removed (`test_call_runs_code_at_removed_p256_verifier`, [test:verifier_address_state] L398). The diff of [#12851] also edits a `p256_verifier` that is not on master. Fork PR 3 commit 1 drops the stale `P256_VERIFIER` from the `ECRECOVER` rationale (K5).

### G. Default code, set-delegate and EIP-7851

#### G1. Set-delegate and EIP-7851 are on the devnet branch, not on `forks/bogota`

**T · P2 · spec · review: stale**

The `forks/bogota` spec that this document otherwise pins against implements the default code for `VERIFY` frames only ([spec:frame_interpreter.py] L352-384, L568-573). It has no set-delegate operation, no `SETSELFDELEGATE` and no `0xef0101` prefix; its delegation marker is `0xef0100` alone ([spec:eoa_delegation.py] L37), and opcode `0xA7` is not in its instruction table. Its tests match it: outside a `VERIFY` frame the default code "returns like empty code" (`test_default_code_approves_only_in_verify_frame`, `test_default_code_takes_data_outside_verify_frame`; [test:approval_edges] L896, L941), and the one migration test delegates through EIP-7702 (`test_eoa_migrates_to_account`, [test:proof_accounts] L513).

The review found that the `devnets/hegota/0` branch (commit `e11f917531`) does implement both — which is why the original "the reference spec implements neither" is marked stale. On that branch the set-delegate operation is `execute_default_set_delegate_code` ([`frame_interpreter.py` L410-457](https://github.com/ethereum/execution-specs/blob/e11f9175311b0889344d6abc3dfc9724dd815bca/src/ethereum/forks/bogota/vm/frame_interpreter.py#L410-L457)), `SETSELFDELEGATE` is at `0xA7` ([`system.py` L1064-1115](https://github.com/ethereum/execution-specs/blob/e11f9175311b0889344d6abc3dfc9724dd815bca/src/ethereum/forks/bogota/vm/instructions/system.py#L1064-L1115)), the marker is `0xef0101` ([`eoa_delegation.py` L40](https://github.com/ethereum/execution-specs/blob/e11f9175311b0889344d6abc3dfc9724dd815bca/src/ethereum/forks/bogota/vm/eoa_delegation.py#L40)), and five EIP-7851 test modules sit under `tests/bogota/eip7851_code_controlled_delegation/`. So G1 is a "which branch is authoritative" matter, not a missing implementation: G2 and G6 now hold against actual code (read by the review), and the two branches have diverged substantially since their merge base. This is also why [M#204]'s geth hegota-devnet-0 image already performs the migration. The decision for the session is which branch the finalised EVM text tracks, not whether the behaviour exists.

#### G2. The set-delegate operation

**S D C · P1 · spec · review: read**

In a `SENDER` frame whose resolved target is `tx.sender`, if the sender has no code and the data starts with `0xca5eb5e1`, the protocol writes `0xef0101` followed by the delegate address as the sender's code ([L724-725](EIPS/eip-8141.md#L724-L725), [L731-743](EIPS/eip-8141.md#L731-L743)). The review read this on the `devnets/hegota/0` implementation ([`frame_interpreter.py` L410-457](https://github.com/ethereum/execution-specs/blob/e11f9175311b0889344d6abc3dfc9724dd815bca/src/ethereum/forks/bogota/vm/frame_interpreter.py#L410-L457)), so the finding now rests on code, not only text (G1).

1. One ECDSA signature permanently disables ECDSA for the account and hands control to the delegate. It cannot be undone ([L1731](EIPS/eip-8141.md#L1731)). Every wallet and batching interface must decode self-calls (divergence document, section 3.6).
2. Apart from a zero delegate, which the operation rejects (the review, reading the devnet `execute_default_set_delegate_code`, which fails on a length other than 24 or a zero address), the delegate is not checked. A precompile or a delegated account bricks the sender. A delegate without code leaves the sender to whoever deploys there, including a delegate created and self-destructed in the same transaction ([L1731](EIPS/eip-8141.md#L1731)).
3. A self-call from an account without code now depends on its first four bytes: with the selector and a length other than 24 it reverts ([L735](EIPS/eip-8141.md#L735)); with any other data it succeeds.
4. Deployed contracts recognise `0xef0100` and not `0xef0101`. A review comment by CPerezz on [#12803], which uses the same prefix, reports a scan of mainnet runtime code: 486 distinct codes deployed since Prague push `0xef0100` as a constant and none pushes `0xef0101` (reported). Examples given there:
   - OUSD and OETH: `_autoMigrate` moves an account that is neither code-less nor an EIP-7702 account out of rebasing, so the holder stops earning yield at its next transfer.
   - Across `SpokePool`: a recipient with code that is not an EIP-7702 wallet is paid WETH instead of ETH.
   - ERC-4337 EntryPoint v0.8 and Biconomy Nexus key their EIP-7702 paths on `0xef0100`.
   - Arbitrum `Inbox.depositEth` aliases any sender with code.
   - The code is 23 bytes long, like an EIP-7702 indicator, so a check on length alone mistakes one for the other (siriusthemaster on [#12803]).
5. Application signatures after migration ([L1735](EIPS/eip-8141.md#L1735)): without EIP-8151, `ecrecover`-based permits stay valid, "also for anyone who breaks the key"; with EIP-8151 they fail unless the wallet vouches. Claims keep working either way (D5, item 4).
6. The sender's code changes between two frames of one transaction ([L743](EIPS/eip-8141.md#L743)).
7. It is a one-way door: an account with `0xef0101` code, like a contract sender, can never use another transaction type again ([L1175](EIPS/eip-8141.md#L1175)).

Open alternatives:

| PR | State | Design | Review status |
|---|---|---|---|
| [#12803] | draft | "set-key": default code stores a key at a fixed slot and gives the account code `0xef0101` followed by `0x8141`; default code answers ERC-721, ERC-1155, ERC-165 and ERC-1271 calls natively | objections from benaadams (new legacy account type, mempool invalidation, ERC-1271 unusable through `eth_call`), CPerezz (item 4 above; one signature can hand the account to a transaction builder's key), akrusz (canonical paymaster keeps accepting the retired key) |
| [#12838] | draft | set-code operation in the default code | fselmo: "can probably be closed" after the PQ EL call |
| [#12506] | open | default code runs `SETCODEFROM` (EIP-8298) for selector `0x01` | lightclient: keep open until `SETCODEFROM` is scheduled; gurukamath prefers a flag over a selector whose meaning depends on state |
| [#12865] | draft | `ALLOWSETCODE` marker opcode to identify mutable code | |

[M#202], item 3, questions the premise: ECDSA verifiers are "legacy on arrival", and the default account could be a one-off migration script instead of a long-term feature. Unanswered.

#### G3. Accounts that cannot use frame transactions as they are

**C · P2 · text · review: read**

The default code runs only for the empty code hash ([L458](EIPS/eip-8141.md#L458)). An existing EIP-7702 account whose delegate has no `APPROVE` cannot validate a frame transaction until it delegates again; a valid proof of its own key does not help, because the `VERIFY` frame follows the delegation (pinned by `test_verify_frame_account_delegated_to_codeless_target`, [test:target_resolution] L934). DanielVF asked repeatedly for an explicit frame flag that selects the default-code signature path ([M#111], [M#120], [M#122], [M#140], [M#142], [M#145]). No resolution.

#### G4. Naming

**T · P3 · review: read**

"`DEFAULT` mode" and "default code" are unrelated. [M#73] and [M#77] ask for a rename; matt is open to it in [M#74]. Unresolved. [M#77] also notes that calling the protocol behaviour "code" suggests deployed code.

#### G5. Deploy frames run before the sender is authenticated

**D · P3 · text · review: read**

Initcode must be safe to deploy by anyone, and a front-run deployment makes the deploy frame fail ([L1691-1693](EIPS/eip-8141.md#L1691-L1693)). Constructors see the factory as `msg.sender`, and addresses differ from deployments by a creation transaction (divergence document, section 3.8).

#### G6. What EIP-7851 adds to the EVM on its own

**S F D · P2 · spec · review: filled**

EIP-8141 requires [EIP-7851](EIPS/eip-7851.md) (status Draft), so its changes ship with frame transactions. The text below cites the EIP; the review read the same behaviour in the `devnets/hegota/0` code, where EIP-7851 is implemented ([`eoa_delegation.py` L40](https://github.com/ethereum/execution-specs/blob/e11f9175311b0889344d6abc3dfc9724dd815bca/src/ethereum/forks/bogota/vm/eoa_delegation.py#L40), with five test modules under `tests/bogota/eip7851_set_self_delegate/`), and filled tests for the deferred write and for the surviving secp256k1 claim (`test_the_secp256k1_claim_still_holds_after_the_operation`).

- **New opcode `SETSELFDELEGATE` (`0xA7`).** It works only in an account whose code is a delegation indicator, ends the call frame like `RETURN`, halts in a static context, and records `0xef0101` followed by the delegate as the account's new code ([eip-7851.md L42-78](EIPS/eip-7851.md#L42-L78)).
- **Deployed delegates.** A contract that an EIP-7702 account delegates to and that can reach byte `0xA7` halts there today. After the fork the same code permanently disables the account's ECDSA key and sets the delegate to whatever is on the stack (analysis). EIP-7851's Backwards Compatibility covers accounts with regular code only ([eip-7851.md L112](EIPS/eip-7851.md#L112)). [#12865] names the need to check "existing EIP-7702 delegation targets with reachable `0xA7` instructions"; no scan is published.
- **Deferred write.** The new indicator is written when the top-level frame ends, and every frame of a frame transaction counts as one ([eip-7851.md L70](EIPS/eip-7851.md#L70)). Inside one frame the old delegate keeps running; from the next frame on the new one does.
- **Assumptions developers are told to drop.** EIP-7851 lists four things that "contracts that cannot be upgraded should not rely on", because a later fork may change them ([eip-7851.md L132-137](EIPS/eip-7851.md#L132-L137)):
  - the code of an ECDSA-disabled account is a 23-byte indicator from which the delegate can be read;
  - code that is not a delegation indicator never changes after the transaction that deployed it;
  - the storage of an account with regular code was written only by its initcode and that code;
  - an account with regular code never had an ECDSA key.
- **Opcode number.** `0xA7` is also claimed by EIP-8298 (D7).
- **Dependencies.** EIP-7851 requires EIP-8038, which EIP-8141 does not list itself.

### H. Value and targets

#### H1. Not enough balance for a frame's value

**D · P3 · spec · review: filled**

The frame reverts and the transaction is included and paid for ([L453](EIPS/eip-8141.md#L453); [spec:frame_interpreter.py] L608-622). In other transaction types the transaction is invalid.

#### H2. Value sent to an address that does not exist

**D · P3 · spec · review: read**

The frame needs a state limit of at least 183,600 ([L454](EIPS/eip-8141.md#L454); [spec:frame_interpreter.py] L272-275). Otherwise it halts and burns its execution gas. Whether the target exists is decided at inclusion.

#### H3. The empty target

**D · P2 · text · review: read**

An empty `target` means `tx.sender`, not contract creation ([L442](EIPS/eip-8141.md#L442)). [#12845] replaces the empty target by the zero address: "The zero address … means no target". A frame could then no longer call or pay the zero address, and a transfer meant for it would resolve to the sender (analysis of the PR text).

#### H4. No access list

**C · P3 · text · review: read**

[L1331-1335](EIPS/eip-8141.md#L1331-L1335). A contract that needs an address or slot pre-warmed to stay inside a fixed gas stipend cannot get that from an access list. Warmth left by an earlier successful frame does carry over ([L489](EIPS/eip-8141.md#L489)). [M#44] argued for keeping access lists on performance grounds; the only reply came from a non-author ([M#45]).

### I. Fee values that contracts read

#### I1. `GASPRICE` is a lower bound and depends on declared limits

**S D · P2 · spec · review: filled**

- `GASPRICE` returns the base fee plus `max_priority_fee // max_gas` ([L566](EIPS/eip-8141.md#L566); [spec:frame_processing.py] L207-213), where `max_gas` is built from the declared limits and not from gas used. The review filled `test_full_tip_while_gasprice_reports_the_base_fee` for the case where the full tip is paid while `GASPRICE` reports only the base fee.
- The tip actually paid per unit of gas used can be higher, up to `max_priority_fee_per_gas`, because unused gas backs the tip ([L1385](EIPS/eip-8141.md#L1385)).
- Reimbursements of `gas * tx.gasprice` refund too little ([L1661](EIPS/eip-8141.md#L1661)).
- A guard of the form `tx.gasprice <= cap` can be passed while paying a higher effective tip, by declaring large unused limits under a tight `max_fee` (analysis).
- Blob fees lower the reported value further ([#12642]).

#### I2. One fee budget

**D · P3 · text · review: read**

There is no per-gas fee cap, and execution, state and blob gas share `max_fee` ([L552-566](EIPS/eip-8141.md#L552-L566)). The EIP says a paymaster "should" bound its exposure against `TXPARAM(0x04)` and not against a per-gas rate ([L1743-1745](EIPS/eip-8141.md#L1743-L1745)) — the review notes the word is "should", not a hard requirement.

### J. Receipts and tooling

Not EVM semantics, but each of these changes what applications and indexers must handle.

- **No transaction-level status** ([L297](EIPS/eip-8141.md#L297)) **and no single `to`**: targets are per frame. op-node `UserDeposits` skips receipts that are not successful, and `isValidBatchTx` rejects transaction types above the blob type (divergence document, sections 3.10 and 6).
- **Status pitfalls**: see D3.
- **The payer** is in the receipt only ([L1323-1325](EIPS/eip-8141.md#L1323-L1325)); see B4.
- **The transaction hash is not the signature hash** and is malleable for verifiers that accept several proofs ([L330](EIPS/eip-8141.md#L330), [L1705](EIPS/eip-8141.md#L1705)).
- **One pending frame transaction per sender** in the public mempool ([L1148](EIPS/eip-8141.md#L1148)). [M#63] measured that 17.8% of transactions come from senders with more than one transaction in a block; [M#66] answers in part.
- **Cost gap**: about 385k gas for a leanSPHINCS transfer ([M#205]) against 21k for a legacy transfer, which lengthens the period in which both transaction families coexist (divergence document, section 3.12).

### K. Text and specification inconsistencies

| # | Where | Issue | Related |
|---|---|---|---|
| K1 | [L463](EIPS/eip-8141.md#L463) against [L771-793](EIPS/eip-8141.md#L771-L793) | "Only `APPROVE` can modify the state … in `VERIFY`", but `APPROVE` has no static or mode check. The review reads this as a gap in the prose rather than a contradiction: the static-write exemption and the "only `APPROVE`" statement sit in different places but do not conflict | B1, [#12827] |
| K2 | [L132](EIPS/eip-8141.md#L132) against [L175](EIPS/eip-8141.md#L175) | flags table names three modes; the constraints accept scope on every frame that is not a proof frame. The review withdraws this one: both describe the same set of modes, so it is a wording gap, not a contradiction | B3, [#12839], [#12907] |
| K3 | [L460](EIPS/eip-8141.md#L460) | rollback described for reverts only | B8, [#12776] |
| K4 | [L332-343](EIPS/eip-8141.md#L332-L343) against [L145-197](EIPS/eip-8141.md#L145-L197) | expiry-frame validity rules are outside the constraints block | F7 |
| K5 | [L1427](EIPS/eip-8141.md#L1427) | undefined `P256_VERIFIER` | F8 |
| K6 | [L1052](EIPS/eip-8141.md#L1052), [L1080](EIPS/eip-8141.md#L1080) | `SETDELEGATE` (EIP-7819) is named in the mempool rules; EIP-7819 is not required and not otherwise referenced | |
| K7 | [L718](EIPS/eip-8141.md#L718), [L761](EIPS/eip-8141.md#L761), examples | `APPROVE_NONE` and `APPROVE_SCOPE_NONE` are both used | [#12821] and [#12909] fix it in opposite directions |
| K8 | [L1395](EIPS/eip-8141.md#L1395) against [L612](EIPS/eip-8141.md#L612) | rationale says creation charges are undone only by rolling back the frame; the specification undoes them when the call fails | [M#183] item 6, [#12776] |
| K9 | [L146](EIPS/eip-8141.md#L146) | `chain_id < 2**256`; the reference spec decodes 64 bits | [M#183] item 2, [#12775] |
| K10 | [L1520-1538](EIPS/eip-8141.md#L1520-L1538) | Example 3 has no check that the fee transfer succeeded | D3, [M#178], [M#181] |
| K11 | [L724-743](EIPS/eip-8141.md#L724-L743) | set-delegate and EIP-7851 are not in the `forks/bogota` reference spec. Stale: both are implemented on `devnets/hegota/0` (commit `e11f917531`), so this is now a question of which branch the finalised text tracks, not a missing behaviour | G1 |
| K12 | [L784-787](EIPS/eip-8141.md#L784-L787) | fate of a payer whose balance becomes zero is not specified | B6, [M#183] item 7 |
| K13 | [L145-197](EIPS/eip-8141.md#L145-L197) | no order is given for which validity error wins when several apply | [M#183] item 4 |
| K14 | [L1657-1665](EIPS/eip-8141.md#L1657-L1665) | Backwards Compatibility lists `ORIGIN`, `GASPRICE` and estimation only; it omits transient storage, the EIP-3607 lift, the static-call exception, `0xef0101`, the new opcodes in deployed bytecode and claim-only addresses | B2, C1, E1, F2, G2 |
| K15 | [L959](EIPS/eip-8141.md#L959), [L1495](EIPS/eip-8141.md#L1495); [L228](EIPS/eip-8141.md#L228), [L1735](EIPS/eip-8141.md#L1735); [L1055](EIPS/eip-8141.md#L1055), [L1749](EIPS/eip-8141.md#L1749); [L1277](EIPS/eip-8141.md#L1277) | the text leans on EIP-7997 (factory predeploy) and has conditional rules for EIP-8151, EIP-8298 and EIP-8038. None is in `requires` (EIP-8038 comes in only through EIP-7851), so a reader cannot tell which behaviour ships with the fork | [#12905] drops the EIP-8298 conditionals |

## 4. Ethereum Magicians thread

[The thread](https://ethereum-magicians.org/t/frame-transaction/27617) has 203 posts, numbered #1 to #210, from 2026-01-29 to 2026-12-15. Usernames are given so that people can be asked directly.

How posts were sorted:

- **Answered** (4.1): an EIP author replied, or the current text settles the point. The outcome is recorded so that it is not reopened by accident. The last column says where a later change to the EIP overtook the answer.
- **Open** (4.2): no author reply, or an acknowledgement without a change to the text.
- **General debate** (4.3): summarised, not itemised.

EIP authors who posted in the thread: matt, fjl, derek, alex-forshtat-tbk, dror.

### 4.1 Answered: outcomes to carry forward

| # | Topic | Posts | Outcome | Current text and findings |
|---|---|---|---|---|
| 1 | Why frames and a new transaction type, instead of a router contract or new authorization schemes | [M#6], [M#9] to [M#15] (Helkomine, matt) | Frames let the protocol, not only the EVM, reason about validation and payment and bound the work of validating. Origination by code needs `APPROVE`. EIP-2938 failed for lack of this introspection | unchanged |
| 2 | Several approvals in one transaction | [M#2] (thegaram33), [M#3] (fjl) | Only the first approval of a scope counts; a later one reverts its frame | Still so, with two refinements. The refused `APPROVE` reverts the call frame that issued it, not necessarily the whole frame ([L783](EIPS/eip-8141.md#L783); pinned by `test_refused_approval_reverts_only_its_call_frame`, [test:frame_transactions] L675). And a `VERIFY` frame that does revert makes the transaction invalid (B4) |
| 3 | Atomic multi-call | [M#4], [M#5], [M#72], [M#140], [M#154] (thegaram33, fjl, DanielVF, derek) | First only by reading the status of earlier frames; then added as `ATOMIC_BATCH_FLAG` (PR 11395, PR 11652) | E4, E5. [M#154] announced batching for any frame; the constraints now exclude `VERIFY` frames again ([L181-190](EIPS/eip-8141.md#L181-L190)) |
| 4 | Return data and propagation of `APPROVE` | [M#16] to [M#18], [M#20], [M#25], [M#27], [M#28], [M#30] to [M#32], [M#46], [M#48], [M#51] (nlordell, frangio, fjl, alex-forshtat-tbk, matt, derek) | Approval never propagates through `RETURN`. PR 11297 made it an effect on the transaction instead of a return code, so `CALL` still returns only 0 or 1. PR 11344 fixed the caller check | [L1317-1321](EIPS/eip-8141.md#L1317-L1321); B2 |
| 5 | The word "frame" is already used for call frames | [M#20], [M#24] (frangio, fjl) | Intended: a frame transaction has several top-level call frames | unchanged |
| 6 | Unsigned data in `VERIFY` frames | [M#21], [M#22] (thegaram33, fjl) | fjl: a `VERIFY` frame cannot change the outcome beyond validity, and its data is not readable by frames with write access | Overtaken. `VERIFY` data is now signed and readable by other frames; only proof bytes are unsigned ([L299-315](EIPS/eip-8141.md#L299-L315); D4, D5) |
| 7 | Purpose of several `SENDER` frames | [M#21], [M#22] | Native batching, with a receipt entry per frame | J |
| 8 | Builders or nodes dropping a signature scheme; censorship | [M#15], [M#21], [M#22] (matt, thegaram33, fjl) | Restrictions are mempool policy; any valid transaction may be in a block. FOCIL is the intended partner | out of scope here |
| 9 | Why `VERIFY` is static | [M#23], [M#150], [M#152] (fjl, alex-forshtat-tbk, derek) | A transaction must do the same with its `VERIFY` frames removed, so that builders can aggregate them | Questioned again after proof frames ([M#202] item 2; open, 4.2) |
| 10 | EIP-3607 | [M#26], [M#29], [M#35], [M#36] (thegaram33, Helkomine) | Lifted for frame transactions; no objection remained | [L1171-1175](EIPS/eip-8141.md#L1171-L1175). The consequences in C1 were not discussed in the thread |
| 11 | `APPROVE` in a dapp's bytecode | [M#37], [M#39] to [M#41] (thegaram33, fjl) | Only the frame's target can approve. fjl agreed the risk deserves a note in the EIP | The note is not in the text (B2) |
| 12 | Proxy accounts that reach validation code by `DELEGATECALL` | [M#42], [M#46], [M#48] (nlordell, matt) | Supported since PR 11297 | [L1321](EIPS/eip-8141.md#L1321); B2 |
| 13 | Paying only if execution went as intended (`VERIFY` after `SENDER`) | [M#43], [M#84] to [M#88] (nlordell, 0xrcinus, matt, derek) | Intended: assertions after execution, protection against unbundling, sponsors that are paid during execution | Valid on chain; not one of the public-mempool prefixes |
| 14 | Cost of checking whether a transaction can be included | [M#79], [M#82], [M#112] (DanielVF, alex-forshtat-tbk, derek) | Mempool rules with a bounded validation prefix were added (PR 11415) | [L916-1169](EIPS/eip-8141.md#L916-L1169) |
| 15 | Replay protection | [M#91] to [M#93] (DanielVF, 0xrcinus) | The sender's nonce is in the signature hash and is incremented on payment approval | True in general; E3 is the exception |
| 16 | Accounts without code | [M#60] to [M#62], [M#64] to [M#66] (derek, bbjubjub, DanielVF, matt) | Default code added (PR 11379) so that an EOA needs no delegation | G2, G3 |
| 17 | P256 in the default code | [M#78], [M#81], [M#94], [M#98] to [M#101] (frangio, shemnon, derek, alex-forshtat-tbk) | Removed: no key rotation and no migration path | A stale `P256_VERIFIER` remains (F8) |
| 18 | Accounts without code as payers | [M#114] to [M#118] (DanielVF, 0xrcinus, derek) | Allowed (PR 11415) | [L712-729](EIPS/eip-8141.md#L712-L729) |
| 19 | `value` on frames | [M#124] to [M#134], [M#139] (rmeissner, frangio, DanielVF, 0xrcinus, derek, matt) | Added, for `SENDER` frames only. The alternative, `DELEGATECALL` into a precompile, was dropped | [L163](EIPS/eip-8141.md#L163); H1, H2 |
| 20 | Who pays; RLP-encoded `calls`; default code for targets other than the sender | [M#73], [M#74], [M#76] (frangio, matt, derek) | Payer wording to be clarified; `calls` replaced by frame batching; matt preferred default code for any target | [L458](EIPS/eip-8141.md#L458) |
| 21 | `APPROVE` outside `VERIFY` frames | [M#73], [M#74], [M#76] | Two different answers (B3) | Open again through [#12907] |
| 22 | ERC-20 sponsor cannot check a balance in the public mempool | [M#156], [M#158], [M#159] (trebor, matt) | The sponsor checks off-chain and carries the front-running risk. Gating validity on token state is postponed | Example 3 now says so ([L1538](EIPS/eip-8141.md#L1538)) |
| 23 | Signature schemes other than the built-in ones | [M#161] to [M#164] (nlordell, DanielVF, matt) | matt: a mistake in the signature-list revision | Replaced by proof frames |
| 24 | Unsigned bytes are billed to the payer | [M#167] to [M#170] (brettf, matt) | Commit to the length of the unsigned bytes | Done ([L299-315](EIPS/eip-8141.md#L299-L315)) |
| 25 | EIP-8151 makes `ecrecover` in validation depend on a third account's code | [M#179], [M#182], [M#184] to [M#186] (nezu511, mannangoyal, colinlyguo) | Track recovered addresses as a dependency. Implemented in Nethermind; EIP-8151 PR 12653 | The matching EIP-8141 entries are not written yet |
| 26 | Paymaster keeps the difference between `max_cost` and gas used | [M#52] (sm-stack) | No reply in the thread | Frame gas used is readable now ([L886-895](EIPS/eip-8141.md#L886-L895)); A4 |
| 27 | How much gas validation may use; ERC-7562 | [M#64], [M#66], [M#105] (DanielVF, matt, doublespending) | No protocol limit; the mempool follows rules like ERC-7562 | `MAX_VERIFY_GAS` is 100,000 ([L926](EIPS/eip-8141.md#L926)); [#12644] proposes 300,000 |
| 28 | One `max_fee` for all resources | [M#172] (aelowsson) | No reply in the thread | Adopted ([L552-566](EIPS/eip-8141.md#L552-L566); I2). The other points of that post are open |
| 29 | Nonce bound | [M#183] item 1 (mannangoyal) | none in the thread | Text now has `tx.nonce < 2**64 - 1` ([L148](EIPS/eip-8141.md#L148)) |
| 30 | At most two `VERIFY` frames | [M#135], [M#136] (node.cm) | True when every `VERIFY` frame had to approve (PR 11488) | Overtaken: a `VERIFY` frame only has to succeed ([L464](EIPS/eip-8141.md#L464), the review's corrected citation); the expiry frame does not approve |
| 31 | Validation that expires at a deadline could flood the mempool | [M#34] (vincentcaptain) | No reply in the thread | `TIMESTAMP` is banned in validation except in the expiry verifier ([L1065-1066](EIPS/eip-8141.md#L1065-L1066)); F7 |
| 32 | Base cost | [M#103] (Helkomine) | No reply in the thread | The intrinsic cost is EIP-2780's `TX_BASE_COST` ([L1401](EIPS/eip-8141.md#L1401)) |

### 4.2 Open questions from users and app developers

Ordered roughly by how directly they concern the EVM.

| # | Question | Asked by | State | Findings |
|---|---|---|---|---|
| 1 | Is it intended that the same contract behaves differently in a frame transaction and in other types, because of state gas? | AnkushinDaniil [M#173]; aelowsson [M#172]; zhev [M#175]; wighawag [M#190]; jochem-brouwer [M#199] | no author reply. [M#190]: "it needs an answer before Hegotá" | A1 |
| 2 | How does a contract that executes work for someone else protect itself when the submitter chooses `limits.state`? Proposal: EIP-1930 `STRICTCALL` with a `state_gas` operand | wighawag [M#190] | no reply | A1 |
| 3 | Should remaining state gas be readable at all? | jochem-brouwer [M#199] | no reply | A2 |
| 4 | Is the halt of `TXPARAM(0x00)` outside frame transactions by design? Should the text say that `ORIGIN == ENTRY_POINT` holds nowhere else, or should the halt be relaxed? Why did PR 11870 add it? | pdobacz [M#174]; AnkushinDaniil [M#176] | no author reply; followed up in [#12870] | D1, C2 |
| 5 | Has anyone measured how much deployed `tx.origin` logic this breaks? | novenrizkia856-ui [M#165] | no reply | C1 |
| 6 | Is reading the fields of frames that have not run yet intended, and can applications rely on it? | KBryan [M#171] | no reply | D4 |
| 7 | Several payment frames are allowed, but a frame cannot read `payer`. Expose it, or allow one payment frame only? | alex-forshtat-tbk [M#202] item 1 | no reply | B4 |
| 8 | Should `VERIFY` stay static now that proof frames exist? Should the state changes of `APPROVE` be described differently? | alex-forshtat-tbk [M#155], [M#202] item 2 | no reply | B1 |
| 9 | Are the ECDSA verifier and the default account worth enshrining ("legacy on arrival")? Could the default account be a one-off migration script? | alex-forshtat-tbk [M#202] item 3 | no reply | G2 |
| 10 | Can an account with an EIP-7702 delegation keep using the built-in signature path? Request for an explicit frame flag | DanielVF [M#111], [M#120], [M#122], [M#140], [M#142], [M#145] | discussed by derek [M#143] and alex-forshtat-tbk [M#144]; unresolved | G3 |
| 11 | Expiry frame: move its rules out of consensus, drop "at most one", avoid `PUSH0` | jochem-brouwer [M#199] | no reply | F7 |
| 12 | A payer that ends up empty: is it deleted, and how is its state gas journaled? | mannangoyal [M#183] item 7; jochem-brouwer [M#199] | no reply | B6 |
| 13 | Which validity error wins when several apply? Is a nonce rising by two intended? Is the payer balance meant to be read at `APPROVE`? | mannangoyal [M#183] items 4 and 8 | no reply in the thread. Items 2, 3, 5 and 6 went into [#12775], [#12776], [#12863] | K13, B5, B6 |
| 14 | A frame rolled back with its batch still shows status 1. Add a receipt note to Example 2 | Delaube923 [M#197] | no reply | D3 |
| 15 | Example 3: the user's call still runs if the fee transfer failed; `transfer` may return `false` | karlb [M#178]; ted0x [M#180] | acknowledged by matt [M#181]; example unchanged | D3 |
| 16 | Does a failing frame of an atomic batch unwind value moved by earlier frames? | GitBodda [M#189] | no reply. The reference spec restores the whole batch | E4 |
| 17 | Access to a frame's return data (`FRAMERETURNDATASIZE`, `FRAMERETURNDATACOPY`) | jacopo-eth [M#137] | no reply | D3 |
| 18 | Is it acceptable to use this many opcode slots? | SamWilsn [M#149] | no reply | D7 |
| 19 | Does a frame transaction get around the EIP-7825 gas cap? | Helkomine [M#50], [M#160] (asked twice) | no reply. The text answers it: intrinsic gas plus all execution limits must fit the cap, state gas is outside it ([L192-196](EIPS/eip-8141.md#L192-L196), [L1409](EIPS/eip-8141.md#L1409)) | none |
| 20 | Are the validation frames of all transactions in a block run first, as in ERC-4337? | fvictorio [M#138] | no reply. The reference spec runs each transaction's frames in order ([spec:frame_interpreter.py] L683-855) | none |
| 21 | Removing access lists costs performance at high throughput | DanielVF [M#44] | only a non-author replied ([M#45]: block-level access lists replace them) | H4 |
| 22 | Asynchronous execution (EIP-7886): validation frames would run in the validation pipeline, on stale state | pdobacz [M#53], [M#55]; DanielVF [M#119], [M#120], [M#123] | derek asked for references ([M#121]); no position | none |
| 23 | One pending transaction per sender, while 17.8% of transactions come from senders with several per block | DanielVF [M#63] | partial: matt in [M#66] expects such senders to batch. EIP-8250 is the proposed follow-up | J |
| 24 | Paymaster reservation under contention: can eviction and replacement be used for fee-bump griefing? | novenrizkia856-ui [M#165] | no reply | mempool |
| 25 | A sponsor that keeps quotas on chain cannot read its own storage in the public mempool. A busy payer makes its sponsored transactions sequential. A sponsor without code cannot sign for unknown calldata | code-tsao [M#188] | no reply | B6 |
| 26 | A guarantor or `POST_TX` mode: a frame that can revert everything while fees are still paid | alex-forshtat-tbk [M#166] | no reply | none |
| 27 | An example for payment approval after execution | 0xrcinus [M#89] | no reply | none |
| 28 | Two modes instead of three, `APPROVE` without scope, groups instead of a batch flag | 0xrcinus [M#104]; DanielVF [M#106] | no author reply. [#12907] takes up "approve only in `VERIFY`" | B3 |
| 29 | Naming: `DEFAULT` mode against default code | frangio [M#73]; 0xrcinus [M#77] | matt open to a rename ([M#74]); unchanged | G4 |
| 30 | Updating signers in a frame before validation, for accounts on several chains; canonical wallet bytecode | chunter [M#110], [M#113] | no reply | none |
| 31 | Crypto-agility through EIP-7932 | SirSpudlington [M#102] | no reply | none |
| 32 | A precompile for cheaper proof verification | vincentcaptain [M#33] | no reply | none |
| 33 | Stateful hash-based schemes: valid but not public, or a protocol verifier? | ariutokintumi [M#204]; KBryan [M#205], [M#207] | no author reply | F6 |
| 34 | Is spending a fresh stealth output through a sponsor frame an intended use? | siriusthemaster [M#191] | no reply | none |
| 35 | Can an account bind a second approval to exact actions (review window, veto)? | ganadara135 [M#200], [M#201] | no reply | B7 |
| 36 | State limits in bytes instead of gas; how were reservation needs weighed against the EIP-7999 accounting models? | aelowsson [M#172]; zhev [M#175] | no reply | A1, A2 |
| 37 | Benchmarks of validation-frame gas accounting | fevofuga [M#187] | no reply in the thread; measurements are in [#12644] | none |

### 4.3 General debate

- **Adoption and complexity.** DanielVF argued in [M#56], [M#59], [M#64], [M#79] and [M#120] that validation by arbitrary EVM code is costly for mempools, hard to combine with asynchronous execution and unlikely to be adopted, and proposed a simpler transaction type. derek and matt replied in [M#65] and [M#66]. The default code for EOAs and the mempool rules came out of this exchange; DanielVF's later posts ([M#80], [M#114]) support the result while keeping the long-term objection.
- **Transaction assertions.** alex-forshtat-tbk pointed to EIP-7906 in [M#95]; frangio considers assertions out of scope ([M#96]).
- **Constructions built on the nonce.** [M#192] and [M#194] use the nonce as the index of a one-time key. They are observations, not questions, but they depend on the nonce rules in B5 staying as they are.
- **Posts without a question for the EIP:** [M#148] (comparison with a contract-level framework), [M#157] (paymaster flexibility), [M#195], [M#196] (pointer to [#12845]).

## 5. Open pull requests

45 pull requests on `ethereum/EIPs` were open on 2026-12-15 with "8141" in the title or a change to an `eip-8141` file. 24 change, or are needed to decide, what the EVM does (5.1). The other 21 concern the mempool, pricing or wording (5.3). "ready" means not marked as draft; it does not mean approved.

### 5.1 Pull requests that change EVM behaviour

#### Approval and `SELFDESTRUCT`

| PR | Author, state | Proposed change | Reasoning given | Notes |
|---|---|---|---|---|
| [#12898] | chfast, ready | Apply EIP-6780 per frame: `SELFDESTRUCT` deletes only an account created in the same frame, and marked accounts are processed when the frame ends | The sender's nonce is the only state that binds a frame transaction to one inclusion. A sender that is deployed and self-destructs in the same transaction ends with nonce 0, so the transaction is valid again and charges its payer each time. With the canonical paymaster one owner signature suffices and cannot be revoked. Frames already isolate transient storage this way | E3. A prototype passes the other EIP-8141 tests and the EIP-6780 tests. Side effect: a contract created in one frame and destroyed in a later one stays. Rejected alternative: never delete `tx.sender` |
| [#12907] | chfast, ready | Approval scope flags are valid only on `VERIFY` frames. `APPROVE` itself is unchanged | Simplifies the first version. No public-mempool prefix and no example approves elsewhere. A paymaster can approve in a `VERIFY` frame and collect in a later one. A later fork can lift the rule without changing any transaction valid under it | B1, B3. Gives up frames that change state and approve, which lightclient wanted to keep for builders in PR 11344. At least 10 spec tests approve from `DEFAULT` frames. EIP-7906 needs a follow-up |
| [#12827] | tcoratger, ready | `APPROVE` halts in a static context unless the frame mode is `VERIFY` | The text exempts only `VERIFY` frames from the static restrictions, but the instruction never checks the static flag. Trace in B1 | B1. Unnecessary if [#12907] is merged |
| [#12839] | tcoratger, ready | Flags table: approval scope valid on every mode except `PROOF` | PR 12714 narrowed the row to three modes and so made EIP-7906 `ASSERT` frames with scope flags invalid, while EIP-7906 and the static checks accept them | B3, K2. Opposite direction to [#12907] |
| [#12864] | soispoke, ready | Payment `APPROVE` halts when the sender's nonce is `2**64 - 1` | The static nonce check runs before execution; sender code can `CREATE` first and push the nonce to the maximum before the increment | B5 |
| [#12893] | milonite, draft | A transaction-level `selfdestruct_refill`: state gas for a contract created and destroyed in the same transaction is returned at settlement. Frame receipts and `FRAMEPARAM` values stay as they are | Consistency with a proposed EIP on state-gas refills for `SELFDESTRUCT` (PR 12892, no number yet). Example: header gas used falls from 902,700 to 685,440 | E3, A4. Assumes creation and destruction anywhere in the transaction count, which [#12898] removes. The author lists textual conflicts with [#12776] and [#12845] |

#### Claims, proofs and hashes

| PR | Author, state | Proposed change | Reasoning given | Notes |
|---|---|---|---|---|
| [#12851] | soispoke, ready | The secp256k1 verifier returns false when `msg` is zero modulo the curve order | ECDSA reduces the message modulo the order, so for `msg` equal to the order anyone who knows the public key can produce a valid signature. Exactly one explicit `msg` is rejected | D5. Checked by the author with a script. The diff also edits a P-256 verifier that is not on master (F8) |
| [#12505] | Marchhill, ready; diff predates proof frames | Reject built-in signatures from accounts that gave up key authority by adopting regular code; price and record the read of the signer account | A retired key must stop authorising | D5 item 4, F3. tcoratger (2026-12-05): still open on master for `HASCLAIM(SECP256K1_VERIFIER, X, msg)`. Suggested form: a transaction whose secp256k1 claim names an address with regular code is invalid, checked against state before the first frame that is not a proof frame. This gives claims a state dependency (analysis) |
| [#12930] | soispoke, draft | `key` and `msg` may each be 32 to 64 bytes, with two length bytes in front of the claim. `HASCLAIM` takes `(verifier, offset, length)` and compares a memory slice with the claim | Use public keys directly instead of hashing them (leanSPHINCS keys are longer than 32 bytes) and allow longer digests | D5 item 7. Changes the operands of an opcode. lightclient and the author both doubted the need for variable-length claims in the discussion of [#12882] |
| [#12931] | soispoke, draft, on top of [#12930] | The signing hash becomes 40 bytes, read from the same Keccak state. `TXPARAM(0x08)` returns bytes 0 to 31 and a new `TXPARAM(0x10)` returns bytes 8 to 39. A `msg` of 40 zero bytes selects the full hash | The new leanSPHINCS parameters take a 40-byte message. "Padding or rehashing a 32-byte digest would preserve every collision in it" | D2, D6 |
| [#12932] | soispoke, draft, on top of [#12931] | The leanSPHINCS verifier takes a 40-byte key and message directly, a 6,772-byte signature, and costs 23,500 gas | Follows the pinned leanSPHINCS parameters. Meant to activate together with [#12931], not as a second version at the same address | F5. Signature limits change to 130,687 per standard key and 33,981,680 per automated key |
| [#12882] | soispoke, draft | The transaction hash no longer covers proof bytes: it is the hash of the transaction with each proof replaced by its length. The signature hash gets a separate prefix. A reserved flag bit `0x40` marks the elided form and is invalid in a real transaction | A third party can no longer change the transaction hash by swapping a proof, and a removed proof leaves nothing in the block | D6, J. An earlier version also changed the claim layout; after comments by lightclient and nerolation it was cut down to the hash change. antoniolocascio and shamatar ask for an encoding that needs one hash pass, for zkVMs. AnkushinDaniil notes on [#12930] that the two do not compose as written |
| [#12845] | etan-status, ready | Transaction, frames and receipt become SSZ types, and their hashes become tree hashes with SHA-256. SSZ has no null, so "no target" becomes the zero address and "no payer" becomes `payer` equal to the zero address. Proofs move to a separate list | A single field, frame or log can be proven against the hashes with a Merkle proof, and proofs can leave the transaction while its root stays | D6, H3. lightclient asked for one frame type. Unanswered there: KBryan asks whether a 32-byte SHA-256 hash is the long-term choice, since accounts will read it |

#### Wording that pins behaviour, and bounds

| PR | Author, state | Proposed change | Reasoning given | Notes |
|---|---|---|---|---|
| [#12776] | Mannan-Goyal, ready | State that an exceptional halt is rolled back like a revert (approval context, warm and cold status, refund counter), that an unrolled batch restores warm and cold status, and correct the rationale on creation charges | Follows [M#183] and a conversation with lightclient. The reference spec already behaves this way | B8, K3, K8 |
| [#12775] | Mannan-Goyal, ready | `chain_id < 2**64`; new constraint that the priority fee times `max_gas` stays below `2**256` | The spec types `chain_id` as 64 bits. The product can approach `2**320` | K9, D7. The second part is redundant if [#12863] is merged |
| [#12863] | soispoke, ready | `max_fee` and `max_priority_fee_per_gas` below `2**128` | Far above any real fee; keeps fee values within 128 bits | D7 |
| [#12870] | mf-pdobacz, ready | New Security Considerations text advising against behaviour that depends on being in a frame transaction, and why each available test is unreliable | No rule change. Relaxing `TXPARAM(0x00)` "has not gained traction". Three questions to the authors: is this their position, should `ENTRY_POINT` be reserved, why the halt | D1, C2 |
| [#12855] | soispoke, draft; changes EIP-8250 | EIP-8250 builds on the reserved `nonce_keys` field. At its activation `TXPARAM` `0x0C` to `0x0F` stop halting and nodes must revalidate pending transactions | Avoids a new format and re-signing at the later fork | D2, B5 |

#### Default code, migration and the expiry verifier

| PR | Author, state | Proposed change | Reasoning given | Notes |
|---|---|---|---|---|
| [#12803] | nerolation, draft | Set-key: the default code stores a key identifier and gives the account the code `0xef0101` followed by `0x8141`. From then on the default code validates against the stored key and answers some interface calls itself | No wallet contract needed; the key can be replaced; works with any verifier | G2. Objections in review are listed there |
| [#12838] | nerolation, draft | Set-code: a self-call gives an account without code the code of a source contract, in an atomic batch with a following frame that runs the new code | One transaction with proof of possession, instead of EIP-7702 plus a migrator | G2. fselmo (2026-12-08): "can probably be closed for now" |
| [#12506] | AnkushinDaniil, ready | Default code runs `SETCODEFROM` (EIP-8298) for selector `0x01` | No new flag; adds EIP-8298 to `requires` | G2. lightclient keeps it open until `SETCODEFROM` is scheduled. gurukamath: the meaning of the selector depends on whether the sender has code at that moment; a flag would make it static |
| [#12865] | benaadams, draft; mostly EIP-8298 | New opcode `ALLOWSETCODE` (`0xA6`) at byte zero marks code that may use `SETCODEFROM`. The mempool checks byte zero instead of scanning code | Cheaper identification of mutable code | G6, D7. Says deployed code starting with `0xA6` and delegation targets with reachable `0xA7` must be checked |
| [#12905] | nerolation, ready | Remove the conditional references to EIP-8298 | "remove references to eip-8298" | K15 |
| [#12252] | nerolation, draft | Expiry frame data becomes 16 bytes with a `valid_after` bound; new 37-byte runtime | Lets a transaction say when it starts to be valid | F7. spencer-tb asks whether it is still wanted |

### 5.2 Where open pull requests conflict

| Topic | Pull requests | Conflict |
|---|---|---|
| Where approval is valid | [#12907], [#12839], [#12827] | [#12907] restricts scope to `VERIFY`; [#12839] widens the table to every mode except `PROOF`; [#12827] matters only if scope stays valid outside `VERIFY` |
| `SELFDESTRUCT` | [#12898], [#12893] | per-frame EIP-6780 against a refill that assumes transaction-wide EIP-6780 |
| Signature hash, transaction hash, proof encoding | [#12882], [#12845], [#12930], [#12931], [#12932] | three definitions of the hashes and two of the claim layout; none is written against the others |
| Empty target | [#12845] against master | zero address as "no target" (H3) |
| Migration of accounts without code | [#12803], [#12838], [#12506], [#12865], [#12905] against the merged set-delegate | four designs, and one PR that removes the EIP-8298 references the others build on |
| Name of the zero scope | [#12821], [#12909] | one renames the uses, the other the definition |
| Fee bounds | [#12775], [#12863] | overlap; the author of the first will drop its fee part if the second is merged |
| Rollback wording | [#12776], [#12893], [#12845] | same lines |
| `MAX_VERIFY_GAS` | [#12301], [#12644], [#12617] | floor or maximum; 100,000 or 300,000; what counts against it |

### 5.3 Mempool, pricing and editorial pull requests

| PR | Author, state | Summary |
|---|---|---|
| [#12301] | AnkushinDaniil, ready | `MAX_VERIFY_GAS` becomes a floor that every public-mempool node honours; a node may accept more |
| [#12644] | AnkushinDaniil, ready | Raise `MAX_VERIFY_GAS` to 300,000, with benchmarks from seven clients. lightclient (2026-12-09) prefers to wait until the day-one mempool scope is settled |
| [#12617] | nerolation, draft | Intrinsic gas, and so the bytes of a proof, does not count against `MAX_VERIFY_GAS` |
| [#12321] | sm-stack, ready | Structural checks before signature verification; payer balance changes without re-simulation; evict when a default-code payer acquires code; deploy target must not be delegated |
| [#12494] | Marchhill, ready | Trace rules: transient storage is not a state read or write; a deploy target must be an existing contract without delegation |
| [#12596] | yperbasis, ready | Ban `EXTCODEHASH` of precompiles during validation: an empty precompile account returns 0 and one wei sent to it changes the result |
| [#12819] | tcoratger, ready | Treat a contract whose code contains `SETCODEFROM` as mutable in the `CALL` trace rule |
| [#12537] | soispoke, ready | Wording: storage refunds lower what the payer pays, not what the block counts |
| [#12642] | AnkushinDaniil, ready | Note that a higher blob base fee can lower `GASPRICE` (I1) |
| [#12656] | AnkushinDaniil, ready | Note that a `SENDER` frame with no earlier frame carrying `APPROVE_EXECUTION` always fails, so builders may drop such a transaction unexecuted |
| [#12919] | nerolation, draft | Proof bytes for protocol verifiers cost 44 instead of 64 gas per byte in the floor; a leanSPHINCS transfer falls from about 385,000 to 272,000 gas |
| [#12820] | tcoratger, ready | Corrects the data-efficiency tables |
| [#12821] | tcoratger, ready | Rename every use of `APPROVE_SCOPE_NONE` to the defined `APPROVE_NONE` |
| [#12909] | chfast, ready | Rename the definition to `APPROVE_SCOPE_NONE` instead |
| [#12834] | tcoratger, ready | Announced size and blob elision for blob-carrying frame transactions on the wire |
| [#12041] | Marchhill, ready | Assembled canonical paymaster runtime (355 bytes) and its code hash |
| [#12872] | gcolvin, draft | Non-normative overview with diagrams, titled "DO NOT MERGE" |
| [#12616] | lightclient, draft | leanSPHINCS as a signature scheme in the earlier signature-list design; superseded by proof frames |
| [#12668] | nerolation, draft | SPHINCS note for the earlier signature-list design; superseded |
| [#12708] | soispoke, ready | Restricts reads of unsigned signature bytes in the earlier design; gurukamath asks whether it can be closed |
| [#12657] | AnkushinDaniil, ready; changes EIP-8288 | leanSPHINCS scheme identifier by reference to EIP-8141 |

### 5.4 The reviewer's two draft pull requests

The independent review (6.4) comes with two draft pull requests on the `fselmo/EIPs` fork, not yet opened against `ethereum/EIPs`. They are not in the counts above. Both branch from the same base as the EIP file read here. The first proposes behaviour changes; the second only restates what the reference spec already does. Commit order is given because the findings cite commits by number.

**[Fork PR 2](https://github.com/fselmo/EIPs/pull/2) — branch `eip-8141-proposals`, "behavior changes to discuss"** (5 commits):

1. An unrolled frame reports status 3, instead of keeping the status it ran with (D3).
2. Approval scope is valid only on `VERIFY` frames — the same restriction as [#12907] (B1, B3).
3. The tip is paid at the rate `GASPRICE` reports, so unused declared gas no longer raises the effective tip (I1, and it closes the price half of the B2 takeover).
4. Only a frame's own target may read that frame's parameters (D4).
5. `TXPARAM(0x00)` returns a value everywhere instead of halting outside frame transactions (D1, C2).

**[Fork PR 3](https://github.com/fselmo/EIPs/pull/3) — branch `eip-8141-clarify`, "state what the spec does"** (11 commits, no behaviour change):

1. Drop the undefined `P256_VERIFIER` constant (F8, K5).
2. State that an exceptional halt discards state the way a revert does (B8).
3. A scope table that matches the constraints (B3, K2).
4. State that a claim naming an address that has disabled ECDSA still verifies (D5 item 4, F3).
5. Note that the caller of the first frame is `ENTRY_POINT` and that `ORIGIN == ENTRY_POINT` holds nowhere else (C2, D1).
6. Note which assumptions existing contracts must drop (C1, and the EIP-7851 list in G6).
7. Note that `GASPRICE` reports the base fee while the full tip may be paid (I1).
8. Note that the nonce after the transaction depends on what the frames execute (B5).
9. Example 3 checks the whole frame succeeded, not only the fee transfer's return value (D3, K10).
10. State that the callee of a frame, not only its target, can read later frames' parameters (D4).
11. Note that the expiry verifier leaves a gas margin before the deadline (F7).

Read here from the fork's branch trees and commit diffs; not run. The behaviour each commit of PR 3 describes is the behaviour the reference tests already pin (section 7.3).

## 6. Verification status and follow-up checks

### 6.1 What was run

78 existing test functions of the reference suite were run with `fill` against the Bogota reference spec at commit `0e5e8db25a`. They produced 1,744 fixtures and all passed. Section 7.3 lists them per finding.

- A pass means that the reference spec does what the test describes. It does not mean the behaviour is intended: B1 and E3 are pinned by tests and are still open decisions.
- One number in this document comes from such a run and not from reading: the cost of the presigned expiry verifier deployment (F7).
- To repeat a run, in the `execution-specs` checkout: `uv run fill tests/bogota/eip8141_frame_transactions --until Bogota -k <test name>`.

### 6.2 Not verified

- **No new tests.** Traces labelled `analysis`, and traces quoted from pull requests, were not turned into tests.
- **No client.** No client implementation was read or run. G1 compares the EIP with the reference spec and its tests only.
- **Deployed contracts.** None was read for this document. Statements about the OP Stack, zkSync, Scroll, Arbitrum, Safe, ERC-2771 forwarders and the ERC-4337 EntryPoint come from the divergence document, as do the balances of `0xaa`. The mainnet bytecode scan and the OUSD, Across and Nexus examples in G2 come from review comments on [#12803].
- **Reported numbers.** Gas measurements from the thread (F4, F5, F6), the forgeable message value (D5, item 5) and the message-binding estimate for leanSPHINCS (F5) were not reproduced.
- **Other EIPs.** Only EIP-8141 and EIP-7851 were read in full. The others in section 7.4 were consulted for the facts cited.
- **Tests outside the EIP-8141 directory.** Every state test of the suite is also filled as a variant whose transaction is rewritten as a frame transaction. Those variants were not looked at, so "no test" in this document means no test in the EIP-8141 directory.
- **Cut-off.** Thread posts and pull-request activity after the download on 2026-12-15 are not included.

### 6.3 Checks that would settle open points

| # | Check | Settles |
|---|---|---|
| 1 | Scan deployed runtime code for reachable `0xaa` and `0xb0` to `0xb4`, and current EIP-7702 delegation targets for reachable `0xA7` | B2 (consequence 3), G6, K14 |
| 2 | Scan deployed code for `ORIGIN CALLER EQ` and rank the hits by value held | C1; the question in [M#165] |
| 3 | Survey contracts that send refunds or rewards to `tx.origin` | C3 |
| 4 | Survey per-transaction guards and caches built on `TSTORE` | E1 |
| 5 | Reproduce the scan reported on [#12803]: checks on the `0xef0100` prefix and on a code length of 23 bytes | G2 (item 4) |
| 6 | New test: the sender's code runs `CREATE` before approval. Expected nonce after the transaction, also when it starts at `2**64 - 2` | B5 (items 1 and 2), [#12864] |
| 7 | New test: a payer whose whole balance equals `max_cost`, followed by a value transfer to it in a later frame | B6, K12 |
| 8 | New test: the values of `ORIGIN` and `CALLER` at call depth 2 in each frame mode. The EIP-8141 directory pins `ORIGIN` only through its warmth | C1 |
| 9 | Add set-delegate and EIP-7851 to the reference spec, or compare the text with a client that has them | G1, G2, G6 |
| 10 | List which `TXPARAM` and `FRAMEPARAM` values the canonical paymaster and the recognized validation prefixes read | A2, D4, section 1.1 |
| 11 | Send the questions in section 6 of the divergence document to L2 teams | C1, F2, F7, J |
| 12 | Reproduce the forged proof for a message equal to the curve order | D5 (item 5), [#12851] |
| 13 | Put the unanswered questions of section 4.2 to the authors, starting with rows 1 to 4 | A1, A2, D1 |
| 14 | New test: a frame of an atomic batch moves value, then a later frame of the batch fails; check every transfer in the batch is unwound | E4 |
| 15 | New test: under [#12845], an empty `target` resolved to the zero address — a frame that tries to call or pay the zero address, and a transfer meant for it | H3 |
| 16 | New test: the expiry verifier reaches its deadline with just too little gas left to finish — the margin F7 describes | F7 |
| 17 | New test: Example 3 run four ways — the fee transfer reverts, returns false, halts, or succeeds — checking the user's call does not run when the fee was not paid | D3, K10 |
| 18 | New test: a deploy frame front-run by a plain deployment at the same address | G5 |

Rows 14 to 18 are the checks the independent review (6.4) listed as worth a test; its other two suggestions already sit in rows 10 (A2) and 12 (D5). The review has filled tests for several of the findings these rows touch (6.4); the rows name the specific cases it had not yet pinned when it was written.

### 6.4 Independent review

A separate review ([eip-8141-evm-impact-review.md](eip-8141-evm-impact-review.md), dated 2026-12-15) went through this document against the same two reference-spec branches it uses — `forks/bogota` at `0e5e8db25a` and `devnets/hegota/0` at `e11f917531` — and over one evening wrote tests, ran some throwaway checks, and read the rest. Its corrections and its per-finding verdicts are folded into sections 1 through 5 above. This subsection records the review as a whole and marks what rests on its work rather than on a check repeated here.

**The `review:` label on each finding** (defined in section 0) says how firmly the review stands behind that finding:

- **filled** (17): A1, A3, B3, B5, B6, B7, C1, C2, C4, D3, E3, E5, F3, F7, G6, H1, I1 — a test the review committed to one of its branches.
- **run** (1): B2 — checked with a throwaway script, not committed.
- **read** (29): A2, A4, A5, A6, B1, B4, B8, C3, D1, D2, D4, D5, D6, D7, E1, E2, E4, F1, F2, F4, F8, G2, G3, G4, G5, H2, H3, H4, I2 — read in the EIP text or the spec code, not separately tested.
- **quotes hold** (2): F5, F6 — the figures quoted from the thread were checked for internal consistency, not reproduced.
- **stale** (1): G1 — true against `forks/bogota`, overtaken by `devnets/hegota/0`.

**Checks the review ran that evening**: the B2 takeover (a read-only sandbox that is nonetheless named `tx.sender` and taken over through `APPROVE`); the B5 nonce overflow crash (`CREATE` to `2**64 - 1` then the increment, which overflows in the reference spec); the emptied payer of B6; and the unrolled-frame status of D3.

**Points the review raised that were not in this document before**, now written into the findings:

1. A newly created account that self-destructs can name *itself* as the replay's beneficiary, not only re-run for a sponsor (E3).
2. Example 3 should be tested four ways — the fee transfer reverts, returns false, halts, or succeeds (D3, and row 17 of 6.3).
3. A `SENDER` frame aimed at the account itself passes `msg.sender == address(this)` "only self" guards — added as finding C4.
4. The expiry verifier must leave a gas margin *before* the deadline, which also bears on its pre-deployment window (F7).
5. The nonce is *set* for a created sender and *incremented* for an existing one, which is what makes the B5 overflow reachable (B5).

**Corrections applied**: twelve to the catalogue and findings (the deposit figure in A1; the invalid-only-at-a-`VERIFY`-frame-top distinction in A5; the loss bound in B2; undefined modes against undefined parameters in D2; `FRAMEPARAM` does read proof frames, D4; the replay attribution and surviving balance in E3; the state-reading precompile is rejected on the devnet branch, F1; what the expiry bytecode actually enforces, F7; G1 and K11 are stale, not missing; K1 and K2 are gaps, not contradictions) and three minor ones (cite L464 not L463 in B4 and in 4.1 row 30; the EIP's word in I2 is "should"; the F2 rule lives in the interpreter).

**What was confirmed here, and what was not.** The corrections above are read-only facts, and each was checked against the EIP text and the two spec branches directly. The review's branches were read: the five test branches and the two fork PRs (5.4) were pulled, their diffs and test docstrings read, and the patched files' git blob hashes matched the branch heads, so the branches do contain the code the review describes. **The tests themselves were not executed for this document.** Running `fill` from a working copy was declined in this environment, and an attempt to reproduce the B2 takeover as a fresh test was stopped by a safety check. So every **filled** and **run** verdict rests on the review's own runs plus the committed code read here, not on a run repeated for this document; the 78 tests in section 6.3/7.3 that *were* run are a different, pre-existing set. Where a decision turns on a **filled** or **run** result, re-running that test against the chosen branch is the way to confirm it.

## 7. References

### 7.1 EIP-8141 by section

Line numbers of [EIPS/eip-8141.md](EIPS/eip-8141.md) at commit `2a8d5a46` (1,757 lines).

| Lines | Section | Cited by |
|---|---|---|
| [L32-66](EIPS/eip-8141.md#L32-L66) | Constants | F2 |
| [L68-139](EIPS/eip-8141.md#L68-L139) | Frame transaction: payload, fields, modes, flags | B3, D2, K2 |
| [L141-197](EIPS/eip-8141.md#L141-L197) | Constraints | B3, B5, C2, D2, D7, E4, K2, K4, K9, K13 |
| [L199-221](EIPS/eip-8141.md#L199-L221) | Proof frames | F4 |
| [L223-233](EIPS/eip-8141.md#L223-L233) | Pure context | F1, F2, K15 |
| [L235-283](EIPS/eip-8141.md#L235-L283) | Protocol verifiers | F2, F3, F5 |
| [L285-297](EIPS/eip-8141.md#L285-L297) | Receipt encoding | D3, J |
| [L299-330](EIPS/eip-8141.md#L299-L330) | Signature hash, transaction hash | J; subject of D6 |
| [L332-422](EIPS/eip-8141.md#L332-L422) | Expiry verifier frame and its deployment | F7, K4 |
| [L424-476](EIPS/eip-8141.md#L424-L476) | Behavior: frame execution, callers, rollback, atomic batches | B1, B4, B5, B8, C1, C4, D3, E5, G3, H1, H2, H3, K1, K3 |
| [L478-482](EIPS/eip-8141.md#L478-L482) | Validation prefix and execution body | |
| [L484-492](EIPS/eip-8141.md#L484-L492) | Cross-frame interactions | C3, E1, E2, H4 |
| [L494-701](EIPS/eip-8141.md#L494-L701) | Gas accounting: fee budget, frame pools, refills, settlement, block accounting | A1, A3, A4, A6, F4, I1, I2, K8 |
| [L703-710](EIPS/eip-8141.md#L703-L710) | Blob handling | |
| [L712-729](EIPS/eip-8141.md#L712-L729) | Default code | D3, G2, K7, K11 |
| [L731-743](EIPS/eip-8141.md#L731-L743) | Set-delegate operation | G2, K11 |
| [L745-797](EIPS/eip-8141.md#L745-L797) | `APPROVE` | A5, B1, B3, B4, B5, B6, D1, K1, K7, K12 |
| [L799-914](EIPS/eip-8141.md#L799-L914) | Introspection: `TXPARAM`, `FRAMEDATALOAD`, `FRAMEDATACOPY`, `FRAMEPARAM`, `HASCLAIM` | A2, B4, D1, D2, D3, D4, D5, D7 |
| [L916-1175](EIPS/eip-8141.md#L916-L1175) | Mempool, including banned opcodes ([L1058-1092](EIPS/eip-8141.md#L1058-L1092)) and transaction origination ([L1171-1175](EIPS/eip-8141.md#L1171-L1175)) | A5, C1, D7, F6, G2, J, K6, K15 |
| [L1177-1197](EIPS/eip-8141.md#L1177-L1197) | Networking | not covered |
| [L1199-1455](EIPS/eip-8141.md#L1199-L1455) | Rationale | A6, B2, F1, F8, H4, I1, J, K5, K8, K15 |
| [L1457-1562](EIPS/eip-8141.md#L1457-L1562) | Examples 1 to 4 | B3, D3, K10, K15 |
| [L1564-1655](EIPS/eip-8141.md#L1564-L1655) | Data efficiency, blob support | not covered |
| [L1657-1665](EIPS/eip-8141.md#L1657-L1665) | Backwards Compatibility | B2, C1, I1, K14 |
| [L1671-1753](EIPS/eip-8141.md#L1671-L1753) | Security Considerations | B2, B5, B7, D4, D5, E3, F3, F5, G2, G5, I2, J, K15 |

### 7.2 Reference spec files

`execution-specs`, branch `forks/bogota`, commit `0e5e8db25a`. Paths are relative to `../execution-specs/src/ethereum/forks/bogota/`.

| Label | File | Read for |
|---|---|---|
| [spec:frame.py] | `vm/instructions/frame.py` | the six new instructions; the check that halts them outside frame transactions |
| [spec:vm] | `vm/__init__.py` | `attempt_approval`: checks, nonce increment, payer debit, sender-creation charge |
| [spec:frame_interpreter.py] | `vm/frame_interpreter.py` | frame loop, callers and `ORIGIN`, transient storage reset, atomic batches, default code, value transfer, proof frames |
| [spec:interpreter.py] | `vm/interpreter.py` | message calls, rollback of the approval context, pure context, protocol verifier addresses |
| [spec:gas.py] | `vm/gas.py` | state-gas charging per transaction type, refills, calldata floor |
| [spec:system.py] | `vm/instructions/system.py` | static flag in child calls, `SELFDESTRUCT`, calls in the pure context |
| [spec:storage.py] | `vm/instructions/storage.py` | `SSTORE` state-gas ownership per frame |
| [spec:environment.py] | `vm/instructions/environment.py` | `ORIGIN` |
| [spec:instructions] | `vm/instructions/__init__.py` | instruction table; pure-context allow-list |
| [spec:eoa_delegation.py] | `vm/eoa_delegation.py` | delegation marker; delegation to a protocol verifier |
| [spec:frame_processing.py] | `frame_processing.py` | fee budget, `GASPRICE`, settlement, account deletion at the end of the transaction |
| [spec:frame_transaction.py] | `transactions/frame_transaction.py` | static validity, expiry frame rules, target resolution |
| [spec:state_tracker.py] | `state_tracker.py` | created-accounts set, account deletion, empty-account handling |

Searched for and not found in the `forks/bogota` tree at `0e5e8db25a`: `0xef0101`, `SETSELFDELEGATE`, the set-delegate selector `0xca5eb5e1`, opcode `0xA7` (finding G1).

On the `devnets/hegota/0` branch (commit `e11f917531`, same `forks/bogota` path) all four are present, which is why G1 and K11 are marked stale. Files read there, through the review (6.4):

| File | Read for |
|---|---|
| [`vm/frame_interpreter.py` L410-457](https://github.com/ethereum/execution-specs/blob/e11f9175311b0889344d6abc3dfc9724dd815bca/src/ethereum/forks/bogota/vm/frame_interpreter.py#L410-L457) | `execute_default_set_delegate_code`: the set-delegate operation, including the length-24 and zero-address checks (G2) |
| [`vm/instructions/system.py` L1064-1115](https://github.com/ethereum/execution-specs/blob/e11f9175311b0889344d6abc3dfc9724dd815bca/src/ethereum/forks/bogota/vm/instructions/system.py#L1064-L1115) | `SETSELFDELEGATE` `0xA7` (G6) |
| [`vm/instructions/system.py` L942-948](https://github.com/ethereum/execution-specs/blob/e11f9175311b0889344d6abc3dfc9724dd815bca/src/ethereum/forks/bogota/vm/instructions/system.py#L942-L948) | the pure-context ban on state-reading precompiles (F1) |
| [`vm/eoa_delegation.py` L40](https://github.com/ethereum/execution-specs/blob/e11f9175311b0889344d6abc3dfc9724dd815bca/src/ethereum/forks/bogota/vm/eoa_delegation.py#L40) | the `0xef0101` indicator (G1, G6) |
| `tests/bogota/eip7851_set_self_delegate/` (five modules) | EIP-7851 test coverage on the branch (G6) |

### 7.3 Reference tests run for this document

`tests/bogota/eip8141_frame_transactions` at the same commit. All tests below were run against the reference spec and passed. "Pins" means the test asserts the behaviour described in the finding.

| Finding | Tests | File |
|---|---|---|
| A1 | `test_state_gas_exhaustion`: one unit of state gas short halts the frame and takes its whole execution budget | [test:state_gas] L260 |
| A2 | `test_txparam_state_gas_left`, `test_frameparam_gas_used` | [test:introspection] L143, L344 |
| A4 | `test_cross_frame_refill` | [test:state_gas] L165 |
| A5 | `test_approve_creates_sender`; `test_sender_creation_shortfall_halts_payment_approval` | [test:state_gas] L307; [test:approval_edges] L1089 |
| B1 | `test_approve_inside_staticcall`, `test_approve_payment_inside_staticcall`: pin approval inside a `STATICCALL` in every mode | [test:frame_transactions] L524, L605 |
| B1 | `test_verify_frame_runs_as_staticcall`, `test_verify_frame_nested_call_is_static` | [test:verify_frame_static] L121, L187 |
| B2 | `test_approve_reached_through_another_contract`, `test_approve_in_library_code` | [test:approval_edges] L59, L127 |
| B3 | `test_sender_frame_before_approval` | [test:frame_transactions] L194 |
| B4 | `test_second_payment_approval_refused`; `test_refused_approval_reverts_only_its_call_frame`, `test_verify_frame_reverts` | [test:approval_edges] L253; [test:frame_transactions] L675, L275 |
| B5 | `test_nonce_at_maximum` | [test:admission_validity] L109 |
| B6 | `test_max_cost_collected_at_payment_approval`; `test_payer_balance_covers_max_cost` | [test:approval_edges] L980; [test:approve_balance] L165 |
| B8 | `test_frame_revert_discards_the_approval_it_granted`: covers revert and exceptional halt | [test:frame_transactions] L327 |
| C1, C3 | `test_origin_warmth_by_frame_mode`: `ORIGIN` is the entry point and cold in `DEFAULT` and `VERIFY` frames, the sender and warm in `SENDER` frames | [test:warmth] L1248 |
| D1 | `test_account_attests_hash`: ERC-1271 through `HASCLAIM`, inside a frame transaction | [test:proof_accounts] L442 |
| D2, D3 | `test_frameparam_halts`, `test_introspection_halts` | [test:introspection] L427, L497 |
| D3, E4 | `test_atomic_batch_rollback`: an unrolled frame keeps its status; a skipped frame has status 2 | [test:frame_transactions] L131 |
| D4 | `test_verify_frame_cannot_read_proof`, `test_verify_frame_cannot_read_proof_in_nested_call`, `test_non_verify_frame_cannot_read_proof`, `test_non_verify_frame_cannot_read_proof_in_nested_call`, `test_frameparam_of_proof_frames` | [test:proof_frames] L2265, L2349, L2400, L2448, L2176 |
| D5 | `test_contract_verifier_outcome`: a claim holds if the verifier call succeeds, whatever it returns | [test:proof_frames] L1326 |
| D5 | `test_account_rejects_other_claims`, `test_threshold_account_counts_signers` | [test:proof_accounts] L390, L610 |
| D5 | `test_hasclaim_in_nested_call`, `test_hasclaim_claim_set` | [test:hasclaim] L434, L497 |
| D5 | `test_secp256k1_proof_of_another_account`, `test_secp256k1_claim_proved_by_two_signatures` | [test:proof_frames] L824, L901 |
| D6 | `test_sig_hash_elides_proofs` | [test:proof_frames] L1756 |
| D7 | `test_framedataload`, `test_framedatacopy` | [test:introspection] L545, L569 |
| E1 | `test_transient_storage_discarded_between_frames`, `..._between_atomic_batch_frames`, `..._after_failed_frame`, `..._before_verify_frame`, `..._for_called_account` | [test:transient_storage] L127, L174, L231, L303, L354 |
| E2, H4 | `test_warmth_carry_to_next_frame`, `test_earlier_warmth_survives_failed_frame`, `test_entry_halt_discards_target_warmth` | [test:warmth] L642, L883, L1079 |
| E3 | `test_self_destructed_new_account_replays_its_transaction`: pins the replay | [test:proof_accounts] L322 |
| F1 | `test_pure_context_opcodes`, `test_pure_context_staticcall`, `test_pure_context_staticcall_to_protocol_verifier`, `test_contract_verifier_without_code` | [test:proof_frames] L1570, L1619, L1681, L1204 |
| F2 | `test_verifier_call_fails`, `test_verifier_call_consumes_forwarded_gas`, `test_transaction_to_verifier` | [test:protocol_verifier_calls] L100, L172, L549 |
| F2 | `test_protocol_verifier_address_across_the_fork`; `test_selfdestruct_to_verifier`; `test_protocol_verifier_target`, `test_protocol_verifier_target_unrolls_batch` | [test:fork_transition] L126; [test:verifier_address_state] L62; [test:target_resolution] L580, L661 |
| F4 | `test_leading_proof_frames`, `test_protocol_verifier_gas` | [test:proof_frames] L405, L768 |
| F7 | `test_expiry_verifier_deployment`: source of the measured deployment cost | [test:contract_deployment] L52 |
| F7 | `test_expiry_verifier_frame`; `test_expiry_verifier_constraints`, `test_expiry_verifier_constraints_transaction` | [test:expiry_verifier] L56; [test:static_validity] L770, L799 |
| F8 | `test_call_runs_code_at_removed_p256_verifier` | [test:verifier_address_state] L398 |
| G1 | `test_default_code_approves_only_in_verify_frame`, `test_default_code_takes_data_outside_verify_frame`; `test_eoa_migrates_to_account`; `test_default_code_frame_data` | [test:approval_edges] L896, L941; [test:proof_accounts] L513; [test:proof_frames] L2027 |
| G3 | `test_verify_frame_account_delegated_to_codeless_target` | [test:target_resolution] L934 |
| H1 | `test_value_transfer_exceeding_balance`, `test_value_transfer_exceeding_balance_to_precompile_delegate` | [test:value_transfer] L146, L184 |
| H2 | `test_dead_target_entry_charge` | [test:target_resolution] L283 |
| I1 | `test_gasprice` | [test:fee_budget] L349 |
| 4.2, row 19 | `test_gas_limit_cap_exempts_state_gas`, `test_gas_limit_cap_exempts_state_gas_transaction` | [test:static_validity] L916, L953 |

By name and description, no test in *this* directory, at this commit, covers: the set-delegate operation or EIP-7851 (G1); a `CREATE` by the sender before approval (B5); a value transfer to a payer that approval emptied (B6); the value of `ORIGIN` or `CALLER` below the top-level call (C1).

The review (6.4) has since filled tests for each of these on its own branches — `test_the_secp256k1_claim_still_holds_after_the_operation` and the EIP-7851 modules for G1 and G6, `test_second_transaction_nonce` and `test_deployed_account_next_nonce` for B5, `test_payer_left_with_nothing` for B6, and `test_origin_and_caller_of_a_contract_sender` for C1 — read here from the branch diffs but not run for this document (6.4).

### 7.4 Related EIPs

Status as in this repository on 2026-12-15. "Required" means listed in the `requires` header of EIP-8141.

| EIP | Title | Status | Relation |
|---|---|---|---|
| [214](EIPS/eip-214.md) | New opcode STATICCALL | Final | the guarantee `APPROVE` makes an exception to (B1) |
| [1352](EIPS/eip-1352.md) | Specify restricted address range for precompiles/system contracts | Stagnant | range for final protocol verifier addresses (F2) |
| [1930](EIPS/eip-1930.md) | CALLs with strict gas semantic. Revert if not enough gas available. | Stagnant | proposed base for a per-call state-gas requirement (A1) |
| [2780](EIPS/eip-2780.md) | Resource-Based Intrinsic Transaction Gas | Last Call | required; intrinsic cost |
| [2938](EIPS/eip-2938.md) | Account Abstraction | Withdrawn | predecessor discussed in the thread (4.1, row 1) |
| [3607](EIPS/eip-3607.md) | Reject transactions from senders with deployed code | Final | required; lifted for frame transactions (C1) |
| [6780](EIPS/eip-6780.md) | SELFDESTRUCT only in same transaction | Final | not required; its transaction scope enables the replay (E3) |
| [7702](EIPS/eip-7702.md) | Set Code for EOAs | Final | required; `0xef0100` delegations (G2, G3) |
| [7819](EIPS/eip-7819.md) | SETDELEGATE instruction | Draft | not required; named in the mempool rules (K6) |
| [7825](EIPS/eip-7825.md) | Transaction Gas Limit Cap | Final | required; cap on intrinsic plus execution gas |
| [7851](EIPS/eip-7851.md) | Code-Controlled EOA Delegation | Draft | required; `SETSELFDELEGATE` `0xA7` and `0xef0101` (G1, G2, G6) |
| [7886](EIPS/eip-7886.md) | Delayed execution | Stagnant | raised in the thread (4.2, row 22) |
| [7906](EIPS/eip-7906.md) | Transaction Assertions via State Diff Opcode | Draft | requires 8141; adds an `ASSERT` mode (B3, D2) |
| [7932](EIPS/eip-7932.md) | Secondary Signature Algorithms | Draft | raised in the thread (4.2, row 31) |
| [7997](EIPS/eip-7997.md) | Deterministic Factory Contract | Last Call | not required; used by the deploy examples (K15) |
| [7999](EIPS/eip-7999.md) | Unified multidimensional fee market | Draft | alternative accounting raised in the thread (A2) |
| [8037](EIPS/eip-8037.md) | State Creation Gas Cost Increase | Last Call | required; the state-gas rule frames deviate from (A1) |
| [8038](EIPS/eip-8038.md) | State-Access Gas Cost Update | Last Call | required only through EIP-7851 (G6, K15) |
| [8151](EIPS/eip-8151.md) | Account Code Restricted ecRecover | Draft | not required; conditional rules in the text (F1, F3, G2, K15) |
| [8250](EIPS/eip-8250.md) | Keyed Nonces for Frame Transactions | Draft | requires 8141; would use `nonce_keys` and new `TXPARAM` values (B5, D2) |
| [8288](EIPS/eip-8288.md) | In-mempool signature and proof aggregation | Draft | requires 8141; refers to `FRAMEPARAM` `0x05`, `0x0A` and `0x0B` (A2) |
| [8298](EIPS/eip-8298.md) | SETCODEFROM Code Reuse Instruction | Draft | not required; conditional rules in the text; claims opcode `0xA7` as well (D7, G2, K15) |

Also required by EIP-8141 and not discussed here: EIP-1559, 2718, 3529, 4844, 7594, 7708, 7778, 7976. ERC-165, 721, 1155, 1271, 2771, 4337, 7562 and 7674 are mentioned by number only; they live in the `ethereum/ERCs` repository.

### 7.5 Local documents and link targets

- [eip-8141-frame-legacy-divergence.md](eip-8141-frame-legacy-divergence.md): state gas in detail (its section 1), the divergence table (2), twelve developer problems (3), open decisions (4), the `0xaa` caller (5), L2 assumptions and questions for L2 teams (6).
- [eip-8141-evm-impact-review.md](eip-8141-evm-impact-review.md): the independent review folded into this document (6.4) — its corrections, per-finding verdicts, five independent finds, and "worth a test" list.
- [EIPS/eip-8141.md](EIPS/eip-8141.md), [EIPS/eip-7851.md](EIPS/eip-7851.md).
- Thread: <https://ethereum-magicians.org/t/frame-transaction/27617>. Open pull requests: <https://github.com/ethereum/EIPs/pulls?q=is%3Apr+is%3Aopen+8141>.

Link targets used in this document:

[M#2]: https://ethereum-magicians.org/t/frame-transaction/27617/2
[M#3]: https://ethereum-magicians.org/t/frame-transaction/27617/3
[M#4]: https://ethereum-magicians.org/t/frame-transaction/27617/4
[M#5]: https://ethereum-magicians.org/t/frame-transaction/27617/5
[M#6]: https://ethereum-magicians.org/t/frame-transaction/27617/6
[M#9]: https://ethereum-magicians.org/t/frame-transaction/27617/9
[M#15]: https://ethereum-magicians.org/t/frame-transaction/27617/15
[M#16]: https://ethereum-magicians.org/t/frame-transaction/27617/16
[M#18]: https://ethereum-magicians.org/t/frame-transaction/27617/18
[M#20]: https://ethereum-magicians.org/t/frame-transaction/27617/20
[M#21]: https://ethereum-magicians.org/t/frame-transaction/27617/21
[M#22]: https://ethereum-magicians.org/t/frame-transaction/27617/22
[M#23]: https://ethereum-magicians.org/t/frame-transaction/27617/23
[M#24]: https://ethereum-magicians.org/t/frame-transaction/27617/24
[M#25]: https://ethereum-magicians.org/t/frame-transaction/27617/25
[M#26]: https://ethereum-magicians.org/t/frame-transaction/27617/26
[M#27]: https://ethereum-magicians.org/t/frame-transaction/27617/27
[M#28]: https://ethereum-magicians.org/t/frame-transaction/27617/28
[M#29]: https://ethereum-magicians.org/t/frame-transaction/27617/29
[M#30]: https://ethereum-magicians.org/t/frame-transaction/27617/30
[M#32]: https://ethereum-magicians.org/t/frame-transaction/27617/32
[M#33]: https://ethereum-magicians.org/t/frame-transaction/27617/33
[M#34]: https://ethereum-magicians.org/t/frame-transaction/27617/34
[M#35]: https://ethereum-magicians.org/t/frame-transaction/27617/35
[M#36]: https://ethereum-magicians.org/t/frame-transaction/27617/36
[M#37]: https://ethereum-magicians.org/t/frame-transaction/27617/37
[M#39]: https://ethereum-magicians.org/t/frame-transaction/27617/39
[M#40]: https://ethereum-magicians.org/t/frame-transaction/27617/40
[M#41]: https://ethereum-magicians.org/t/frame-transaction/27617/41
[M#42]: https://ethereum-magicians.org/t/frame-transaction/27617/42
[M#43]: https://ethereum-magicians.org/t/frame-transaction/27617/43
[M#44]: https://ethereum-magicians.org/t/frame-transaction/27617/44
[M#45]: https://ethereum-magicians.org/t/frame-transaction/27617/45
[M#46]: https://ethereum-magicians.org/t/frame-transaction/27617/46
[M#48]: https://ethereum-magicians.org/t/frame-transaction/27617/48
[M#50]: https://ethereum-magicians.org/t/frame-transaction/27617/50
[M#51]: https://ethereum-magicians.org/t/frame-transaction/27617/51
[M#52]: https://ethereum-magicians.org/t/frame-transaction/27617/52
[M#53]: https://ethereum-magicians.org/t/frame-transaction/27617/53
[M#55]: https://ethereum-magicians.org/t/frame-transaction/27617/55
[M#56]: https://ethereum-magicians.org/t/frame-transaction/27617/56
[M#59]: https://ethereum-magicians.org/t/frame-transaction/27617/59
[M#60]: https://ethereum-magicians.org/t/frame-transaction/27617/60
[M#62]: https://ethereum-magicians.org/t/frame-transaction/27617/62
[M#63]: https://ethereum-magicians.org/t/frame-transaction/27617/63
[M#64]: https://ethereum-magicians.org/t/frame-transaction/27617/64
[M#65]: https://ethereum-magicians.org/t/frame-transaction/27617/65
[M#66]: https://ethereum-magicians.org/t/frame-transaction/27617/66
[M#72]: https://ethereum-magicians.org/t/frame-transaction/27617/72
[M#73]: https://ethereum-magicians.org/t/frame-transaction/27617/73
[M#74]: https://ethereum-magicians.org/t/frame-transaction/27617/74
[M#76]: https://ethereum-magicians.org/t/frame-transaction/27617/76
[M#77]: https://ethereum-magicians.org/t/frame-transaction/27617/77
[M#78]: https://ethereum-magicians.org/t/frame-transaction/27617/78
[M#79]: https://ethereum-magicians.org/t/frame-transaction/27617/79
[M#80]: https://ethereum-magicians.org/t/frame-transaction/27617/80
[M#81]: https://ethereum-magicians.org/t/frame-transaction/27617/81
[M#82]: https://ethereum-magicians.org/t/frame-transaction/27617/82
[M#84]: https://ethereum-magicians.org/t/frame-transaction/27617/84
[M#88]: https://ethereum-magicians.org/t/frame-transaction/27617/88
[M#89]: https://ethereum-magicians.org/t/frame-transaction/27617/89
[M#91]: https://ethereum-magicians.org/t/frame-transaction/27617/91
[M#93]: https://ethereum-magicians.org/t/frame-transaction/27617/93
[M#94]: https://ethereum-magicians.org/t/frame-transaction/27617/94
[M#95]: https://ethereum-magicians.org/t/frame-transaction/27617/95
[M#96]: https://ethereum-magicians.org/t/frame-transaction/27617/96
[M#98]: https://ethereum-magicians.org/t/frame-transaction/27617/98
[M#101]: https://ethereum-magicians.org/t/frame-transaction/27617/101
[M#102]: https://ethereum-magicians.org/t/frame-transaction/27617/102
[M#103]: https://ethereum-magicians.org/t/frame-transaction/27617/103
[M#104]: https://ethereum-magicians.org/t/frame-transaction/27617/104
[M#105]: https://ethereum-magicians.org/t/frame-transaction/27617/105
[M#106]: https://ethereum-magicians.org/t/frame-transaction/27617/106
[M#110]: https://ethereum-magicians.org/t/frame-transaction/27617/110
[M#111]: https://ethereum-magicians.org/t/frame-transaction/27617/111
[M#112]: https://ethereum-magicians.org/t/frame-transaction/27617/112
[M#113]: https://ethereum-magicians.org/t/frame-transaction/27617/113
[M#114]: https://ethereum-magicians.org/t/frame-transaction/27617/114
[M#118]: https://ethereum-magicians.org/t/frame-transaction/27617/118
[M#119]: https://ethereum-magicians.org/t/frame-transaction/27617/119
[M#120]: https://ethereum-magicians.org/t/frame-transaction/27617/120
[M#121]: https://ethereum-magicians.org/t/frame-transaction/27617/121
[M#122]: https://ethereum-magicians.org/t/frame-transaction/27617/122
[M#123]: https://ethereum-magicians.org/t/frame-transaction/27617/123
[M#124]: https://ethereum-magicians.org/t/frame-transaction/27617/124
[M#131]: https://ethereum-magicians.org/t/frame-transaction/27617/131
[M#134]: https://ethereum-magicians.org/t/frame-transaction/27617/134
[M#135]: https://ethereum-magicians.org/t/frame-transaction/27617/135
[M#136]: https://ethereum-magicians.org/t/frame-transaction/27617/136
[M#137]: https://ethereum-magicians.org/t/frame-transaction/27617/137
[M#138]: https://ethereum-magicians.org/t/frame-transaction/27617/138
[M#139]: https://ethereum-magicians.org/t/frame-transaction/27617/139
[M#140]: https://ethereum-magicians.org/t/frame-transaction/27617/140
[M#142]: https://ethereum-magicians.org/t/frame-transaction/27617/142
[M#143]: https://ethereum-magicians.org/t/frame-transaction/27617/143
[M#144]: https://ethereum-magicians.org/t/frame-transaction/27617/144
[M#145]: https://ethereum-magicians.org/t/frame-transaction/27617/145
[M#148]: https://ethereum-magicians.org/t/frame-transaction/27617/148
[M#149]: https://ethereum-magicians.org/t/frame-transaction/27617/149
[M#150]: https://ethereum-magicians.org/t/frame-transaction/27617/150
[M#152]: https://ethereum-magicians.org/t/frame-transaction/27617/152
[M#154]: https://ethereum-magicians.org/t/frame-transaction/27617/154
[M#155]: https://ethereum-magicians.org/t/frame-transaction/27617/155
[M#156]: https://ethereum-magicians.org/t/frame-transaction/27617/156
[M#157]: https://ethereum-magicians.org/t/frame-transaction/27617/157
[M#158]: https://ethereum-magicians.org/t/frame-transaction/27617/158
[M#159]: https://ethereum-magicians.org/t/frame-transaction/27617/159
[M#160]: https://ethereum-magicians.org/t/frame-transaction/27617/160
[M#161]: https://ethereum-magicians.org/t/frame-transaction/27617/161
[M#164]: https://ethereum-magicians.org/t/frame-transaction/27617/164
[M#165]: https://ethereum-magicians.org/t/frame-transaction/27617/165
[M#166]: https://ethereum-magicians.org/t/frame-transaction/27617/166
[M#167]: https://ethereum-magicians.org/t/frame-transaction/27617/167
[M#170]: https://ethereum-magicians.org/t/frame-transaction/27617/170
[M#171]: https://ethereum-magicians.org/t/frame-transaction/27617/171
[M#172]: https://ethereum-magicians.org/t/frame-transaction/27617/172
[M#173]: https://ethereum-magicians.org/t/frame-transaction/27617/173
[M#174]: https://ethereum-magicians.org/t/frame-transaction/27617/174
[M#175]: https://ethereum-magicians.org/t/frame-transaction/27617/175
[M#176]: https://ethereum-magicians.org/t/frame-transaction/27617/176
[M#178]: https://ethereum-magicians.org/t/frame-transaction/27617/178
[M#179]: https://ethereum-magicians.org/t/frame-transaction/27617/179
[M#180]: https://ethereum-magicians.org/t/frame-transaction/27617/180
[M#181]: https://ethereum-magicians.org/t/frame-transaction/27617/181
[M#182]: https://ethereum-magicians.org/t/frame-transaction/27617/182
[M#183]: https://ethereum-magicians.org/t/frame-transaction/27617/183
[M#184]: https://ethereum-magicians.org/t/frame-transaction/27617/184
[M#186]: https://ethereum-magicians.org/t/frame-transaction/27617/186
[M#187]: https://ethereum-magicians.org/t/frame-transaction/27617/187
[M#188]: https://ethereum-magicians.org/t/frame-transaction/27617/188
[M#189]: https://ethereum-magicians.org/t/frame-transaction/27617/189
[M#190]: https://ethereum-magicians.org/t/frame-transaction/27617/190
[M#191]: https://ethereum-magicians.org/t/frame-transaction/27617/191
[M#192]: https://ethereum-magicians.org/t/frame-transaction/27617/192
[M#194]: https://ethereum-magicians.org/t/frame-transaction/27617/194
[M#195]: https://ethereum-magicians.org/t/frame-transaction/27617/195
[M#196]: https://ethereum-magicians.org/t/frame-transaction/27617/196
[M#197]: https://ethereum-magicians.org/t/frame-transaction/27617/197
[M#199]: https://ethereum-magicians.org/t/frame-transaction/27617/199
[M#200]: https://ethereum-magicians.org/t/frame-transaction/27617/200
[M#201]: https://ethereum-magicians.org/t/frame-transaction/27617/201
[M#202]: https://ethereum-magicians.org/t/frame-transaction/27617/202
[M#204]: https://ethereum-magicians.org/t/frame-transaction/27617/204
[M#205]: https://ethereum-magicians.org/t/frame-transaction/27617/205
[M#207]: https://ethereum-magicians.org/t/frame-transaction/27617/207
[M#208]: https://ethereum-magicians.org/t/frame-transaction/27617/208
[M#209]: https://ethereum-magicians.org/t/frame-transaction/27617/209

[#12041]: https://github.com/ethereum/EIPs/pull/12041
[#12252]: https://github.com/ethereum/EIPs/pull/12252
[#12301]: https://github.com/ethereum/EIPs/pull/12301
[#12321]: https://github.com/ethereum/EIPs/pull/12321
[#12494]: https://github.com/ethereum/EIPs/pull/12494
[#12505]: https://github.com/ethereum/EIPs/pull/12505
[#12506]: https://github.com/ethereum/EIPs/pull/12506
[#12537]: https://github.com/ethereum/EIPs/pull/12537
[#12596]: https://github.com/ethereum/EIPs/pull/12596
[#12616]: https://github.com/ethereum/EIPs/pull/12616
[#12617]: https://github.com/ethereum/EIPs/pull/12617
[#12642]: https://github.com/ethereum/EIPs/pull/12642
[#12644]: https://github.com/ethereum/EIPs/pull/12644
[#12656]: https://github.com/ethereum/EIPs/pull/12656
[#12657]: https://github.com/ethereum/EIPs/pull/12657
[#12668]: https://github.com/ethereum/EIPs/pull/12668
[#12708]: https://github.com/ethereum/EIPs/pull/12708
[#12775]: https://github.com/ethereum/EIPs/pull/12775
[#12776]: https://github.com/ethereum/EIPs/pull/12776
[#12803]: https://github.com/ethereum/EIPs/pull/12803
[#12819]: https://github.com/ethereum/EIPs/pull/12819
[#12820]: https://github.com/ethereum/EIPs/pull/12820
[#12821]: https://github.com/ethereum/EIPs/pull/12821
[#12827]: https://github.com/ethereum/EIPs/pull/12827
[#12834]: https://github.com/ethereum/EIPs/pull/12834
[#12838]: https://github.com/ethereum/EIPs/pull/12838
[#12839]: https://github.com/ethereum/EIPs/pull/12839
[#12845]: https://github.com/ethereum/EIPs/pull/12845
[#12851]: https://github.com/ethereum/EIPs/pull/12851
[#12855]: https://github.com/ethereum/EIPs/pull/12855
[#12863]: https://github.com/ethereum/EIPs/pull/12863
[#12864]: https://github.com/ethereum/EIPs/pull/12864
[#12865]: https://github.com/ethereum/EIPs/pull/12865
[#12870]: https://github.com/ethereum/EIPs/pull/12870
[#12872]: https://github.com/ethereum/EIPs/pull/12872
[#12882]: https://github.com/ethereum/EIPs/pull/12882
[#12893]: https://github.com/ethereum/EIPs/pull/12893
[#12898]: https://github.com/ethereum/EIPs/pull/12898
[#12905]: https://github.com/ethereum/EIPs/pull/12905
[#12907]: https://github.com/ethereum/EIPs/pull/12907
[#12909]: https://github.com/ethereum/EIPs/pull/12909
[#12919]: https://github.com/ethereum/EIPs/pull/12919
[#12930]: https://github.com/ethereum/EIPs/pull/12930
[#12931]: https://github.com/ethereum/EIPs/pull/12931
[#12932]: https://github.com/ethereum/EIPs/pull/12932

[spec:environment.py]: ../execution-specs/src/ethereum/forks/bogota/vm/instructions/environment.py
[spec:eoa_delegation.py]: ../execution-specs/src/ethereum/forks/bogota/vm/eoa_delegation.py
[spec:frame.py]: ../execution-specs/src/ethereum/forks/bogota/vm/instructions/frame.py
[spec:frame_interpreter.py]: ../execution-specs/src/ethereum/forks/bogota/vm/frame_interpreter.py
[spec:frame_processing.py]: ../execution-specs/src/ethereum/forks/bogota/frame_processing.py
[spec:frame_transaction.py]: ../execution-specs/src/ethereum/forks/bogota/transactions/frame_transaction.py
[spec:gas.py]: ../execution-specs/src/ethereum/forks/bogota/vm/gas.py
[spec:instructions]: ../execution-specs/src/ethereum/forks/bogota/vm/instructions/__init__.py
[spec:interpreter.py]: ../execution-specs/src/ethereum/forks/bogota/vm/interpreter.py
[spec:state_tracker.py]: ../execution-specs/src/ethereum/forks/bogota/state_tracker.py
[spec:storage.py]: ../execution-specs/src/ethereum/forks/bogota/vm/instructions/storage.py
[spec:system.py]: ../execution-specs/src/ethereum/forks/bogota/vm/instructions/system.py
[spec:vm]: ../execution-specs/src/ethereum/forks/bogota/vm/__init__.py

[test:admission_validity]: ../execution-specs/tests/bogota/eip8141_frame_transactions/test_admission_validity.py
[test:approval_edges]: ../execution-specs/tests/bogota/eip8141_frame_transactions/test_approval_edges.py
[test:approve_balance]: ../execution-specs/tests/bogota/eip8141_frame_transactions/test_approve_balance.py
[test:contract_deployment]: ../execution-specs/tests/bogota/eip8141_frame_transactions/test_contract_deployment.py
[test:expiry_verifier]: ../execution-specs/tests/bogota/eip8141_frame_transactions/test_expiry_verifier.py
[test:fee_budget]: ../execution-specs/tests/bogota/eip8141_frame_transactions/test_fee_budget.py
[test:fork_transition]: ../execution-specs/tests/bogota/eip8141_frame_transactions/test_fork_transition.py
[test:frame_transactions]: ../execution-specs/tests/bogota/eip8141_frame_transactions/test_frame_transactions.py
[test:hasclaim]: ../execution-specs/tests/bogota/eip8141_frame_transactions/test_hasclaim.py
[test:introspection]: ../execution-specs/tests/bogota/eip8141_frame_transactions/test_introspection.py
[test:proof_accounts]: ../execution-specs/tests/bogota/eip8141_frame_transactions/test_proof_accounts.py
[test:proof_frames]: ../execution-specs/tests/bogota/eip8141_frame_transactions/test_proof_frames.py
[test:protocol_verifier_calls]: ../execution-specs/tests/bogota/eip8141_frame_transactions/test_protocol_verifier_calls.py
[test:state_gas]: ../execution-specs/tests/bogota/eip8141_frame_transactions/test_state_gas.py
[test:static_validity]: ../execution-specs/tests/bogota/eip8141_frame_transactions/test_static_validity.py
[test:target_resolution]: ../execution-specs/tests/bogota/eip8141_frame_transactions/test_target_resolution.py
[test:transient_storage]: ../execution-specs/tests/bogota/eip8141_frame_transactions/test_transient_storage.py
[test:value_transfer]: ../execution-specs/tests/bogota/eip8141_frame_transactions/test_value_transfer.py
[test:verifier_address_state]: ../execution-specs/tests/bogota/eip8141_frame_transactions/test_verifier_address_state.py
[test:verify_frame_static]: ../execution-specs/tests/bogota/eip8141_frame_transactions/test_verify_frame_static.py
[test:warmth]: ../execution-specs/tests/bogota/eip8141_frame_transactions/test_warmth.py
