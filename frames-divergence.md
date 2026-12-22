# EIP-8141: frame/legacy divergence and the state-gas fix

## Context

EIP-8141 frame transactions will coexist with legacy transactions (all types ≤ 4, including the untyped one) for a migration period. The concern is that contracts and apps end up with different logic depending on the transaction type, and that frame-only EVM parameters become hard to change later. Two points in particular:

- State gas is introspectable from the EVM in a frame transaction.
- The EVM charges state gas differently in the two transaction types. In a legacy transaction a state charge can be paid from the state reservoir and from execution gas. In a frame transaction it can only be paid from the frame's state budget, and the operation runs out of gas otherwise.

Constraints assumed here:

- The legacy state-gas behaviour of EIP-8037 ships in Glamsterdam and cannot change.
- The EVM should not be able to read live state gas.
- Reading the static per-frame limit from the transaction is acceptable.

The second constraint is no longer common ground: an author response of 2026-12-14 (quoted in section 1) prefers strict pools, expects developers to adapt and read live state gas through the new opcode, and states that state gas is permanent, with separate fees to follow. The spill proposal of section 1 is kept as written; the two subsections at the end of section 1 analyse what follows under the author's position.

Sources: EIP-8141 at commit `2a8d5a46622e01fe04eb602965c33fdd1cc6d57f` (master as of 2026-12-14; line references are against this version), EIP-8037 and EIP-2780 as in this repository, and the frame branch of the execution-specs (`eips/bogota/eip-8141`). The three EIP-8141 commits merged since this review began — the set-delegate operation in the default code (`3e077bf4a`), the byte-based calldata floor (`4ac9c0fd0`), and the leanSPHINCS re-parameterisation to 36-byte keys with `key = keccak256(pk)` (`2a8d5a466`) — change none of the state-gas accounting, introspection, `ORIGIN` or legacy-halt text that section 1 and section 4 rest on. Nothing was executed or tested. Statements about deployed contract patterns (forwarders, Safe, ERC-4337, bridges) come from general knowledge of those patterns and were not checked against their code. The [Ethereum Magicians thread](https://ethereum-magicians.org/t/frame-transaction/27617) was read up to post #209 on 2026-12-14 and is cited by post number below; section 7 maps which of these concerns it already contains.

## Summary

- Let frames use EIP-8037's charging rule unchanged: state budget first, then `gas_left`. A legacy transaction is then exactly a one-frame transaction whose split is derived instead of declared.
- This is what makes it safe to remove live state-gas introspection. With strict pools and no introspection, a submitter can starve a call of state gas and the contract cannot reliably detect it.
- The price is the exact per-dimension block reservation, plus a change to the payer bound.
- Many other divergences remain by design (`ORIGIN`, transient storage, atomicity, no contract creation, claim-only signature verification). They are listed below with their consequences for contract developers.
- The starvation attack and the reservoir divergence were already raised on Magicians ([#173](https://ethereum-magicians.org/t/frame-transaction/27617/173), [#190](https://ethereum-magicians.org/t/frame-transaction/27617/190), [#199](https://ethereum-magicians.org/t/frame-transaction/27617/199)) without an author response. The spill rule, the coupling argument, and the L2 analysis of sections 5 and 6 do not appear there. Section 7 has the full map.
- An author response of 2026-12-14, given outside the thread, defends strict pools, expects developers to use the new opcode, and calls state gas permanent, with separate fees to follow. Separate fees foreclose spill in the long run, since spill needs the two dimensions to be fungible. If strict pools stay, the ask becomes a first-class `STATEGAS` opcode with one meaning in both envelopes, shipped with EIP-8037 so code deployed before frames can already use it. "Devs will adapt" does not cover already-deployed contracts; the starvation exposure of sections 1 and 6 stands for them. See the last two subsections of section 1.

## 1. The state-gas fix

### Proposed rule

A frame starts with `gas_left = limits.execution` and `state_gas_reservoir = limits.state`. A state charge draws from the reservoir first and then from `gas_left`. This document calls the second step *spill*, as the reference spec does. Every other opcode-level rule of EIP-8037 applies as written: the reservoir is passed whole to child calls, refills are last-in first-out, and a revert or halt restores the reservoir to its baseline.

The current text is called *strict pools* below: "Execution gas can never be spent on state charges" ([eip-8141.md:581](EIPS/eip-8141.md#L581)).

### Why removing the opcode parameter alone is not enough

The two concerns are coupled.

- **Strict pools need introspection.** Under strict pools a `gasleft() >= X` check says nothing about the state pool.
- **Starvation attack.** Some contracts check the available gas and then treat a failure of the inner call as final. Examples are ERC-2771 forwarders, Safe `safeTxGas`, ERC-4337 `callGasLimit` and bridge `callWithMinGas`. Whoever submits the transaction can set `limits.state = 0`. The gas check passes, the inner call fails on state gas, and the nonce or withdrawal is consumed. wighawag described the same attack independently ([#190](https://ethereum-magicians.org/t/frame-transaction/27617/190)): the submitter picks a state budget so the inner call halts on its first new slot while the outer contract records the failure, naming Safes, ERC-2771 forwarders and the ERC-4337 entry point. [#199](https://ethereum-magicians.org/t/frame-transaction/27617/199) adds the converse, a callee hoarding the shared pool. Neither has an author response in the thread; the out-of-thread response of 2026-12-14 (below) takes a design position but does not address these deployed-contract cases.
- **Only reliable defence today.** `TXPARAM_STATE_GAS_LEFT` ([eip-8141.md:832](EIPS/eip-8141.md#L832)) is the only non-destructive way a contract can detect this. The static limit (`FRAMEPARAM` `0x09`) does not help: the submitter can burn the pool before the call, so the limit says nothing about what remains. A try/catch probe on a sacrificial state-writing subcall detects exhaustion, but burns gas and cannot tell state exhaustion from any other halt. Removing the parameter while keeping strict pools therefore leaves the attack without a practical defence.
- **With spill, the check is sufficient again.** `gasleft() >= X` covers both dimensions in both transaction types. Live state-gas introspection then has no remaining use.

This coupling also inverts the ossification argument. Under strict pools the live counter is load-bearing: every defensively written forwarder, wallet and bridge *must* read it to be safe, so the ecosystem is guaranteed to hardcode the current state-gas semantics into deployed contracts — the concern raised in [#199](https://ethereum-magicians.org/t/frame-transaction/27617/199) and, for multidimensional gas (EIP-7999), in [#172](https://ethereum-magicians.org/t/frame-transaction/27617/172). Under spill no contract has a reason to read state gas at all, so the reliance never forms. The author response below accepts the binding as intended — state gas is to be kept — which turns the question from whether deployed code may bind to the state dimension into what exactly it binds to; the last subsection of this section argues for a meaning, not the current accounting.

The reference spec shows the split concretely. On the frame branch, `charge_state_gas` in `vm/gas.py`, the SSTORE refill in `vm/instructions/storage.py`, and three places in `vm/instructions/system.py` branch on `frame_context is None`. With the unified rule those branches go away.

### Changes this forces in EIP-8141

- **Block inclusion.** The state reservation becomes Σ(`limits.execution` + `limits.state`). This is the same conservatism legacy has with `tx.gas <= state_gas_available`. It gives up an advertised win of the envelope ("makes block reservations exact", [eip-8141.md:1367](EIPS/eip-8141.md#L1367)) and is the objection to expect first. The reply: any block containing legacy transactions already lacks exact reservations, for the whole migration period.
- **Payer bound.** With `gas_used = max(exec, floor) + state`, spilled state gas can exceed `max_gas` when the calldata floor binds. Either adopt EIP-8037's transaction-total floor or raise the second term of `max_gas` ([eip-8141.md:545](EIPS/eip-8141.md#L545)). Adopting the EIP-8037 rule is preferred, because it also removes a pricing difference between the two transaction types. The rationale of the reverted commit `67d3e90c` ("charge the EIP-8037 legacy share as extra execution gas") describes the same overflow. Note that this reverses a deliberate choice: the rationale ([eip-8141.md:1375](EIPS/eip-8141.md#L1375)) rejects the transaction-total floor so that state growth "never rides free under the data floor". That argument must be engaged, or the `max_gas` variant should lead.
- **Cross-frame refills.** To keep SSTORE free of frame awareness, credit the refill to the executing frame's reservoir as EIP-8037 does, instead of attributing it to the frame that paid ([eip-8141.md:603-606](EIPS/eip-8141.md#L603-L606)). Receipts then become final at frame exit. A frame can end with negative net state usage, which needs a rule. This too reverses an explicit rationale ([eip-8141.md:1397](EIPS/eip-8141.md#L1397): crediting the executing frame "would hand it budget it never declared"). Frame isolation itself survives, since every frame still starts from its own `limits.state`; what needs defending is only the refill crediting and the negative-net rule.
- **Mempool rule 6.** `MAX_VERIFY_STATE_GAS` must bound execution plus state limits of the validation prefix ([eip-8141.md:1020](EIPS/eip-8141.md#L1020)).
- **Receipts.** `gas_used.state` can exceed `limits.state`.

### What is lost

- The exact per-dimension block reservation ([eip-8141.md:697-701](EIPS/eip-8141.md#L697-L701)).
- The guarantee that `limits.state` alone bounds a frame's state growth. The bound becomes `limits.execution + limits.state`.

### Introspection after the change

- **Remove** `TXPARAM` `0x0B` (live state gas).
- **Merge** `FRAMEPARAM` `0x0A` and `0x0B` into one total gas used, final at frame exit. `0x0B` is also live accounting: it can change after the frame completes ([eip-8141.md:892](EIPS/eip-8141.md#L892)). EIP-8288 references both parameters by name ([eip-8288.md:498](EIPS/eip-8288.md#L498), as of master 2026-12-14) and pins dependency-frame receipts to `gas_used.execution = limits.execution`, `gas_used.state = 0` ([eip-8288.md:70](EIPS/eip-8288.md#L70)), so the merge needs a coordinated edit there.
- **Keep** `FRAMEPARAM` `0x09` (static state limit).

Removing the parameter does not make the pool unobservable. State exhaustion is catchable by a parent call, so the pool can be probed. Under spill the probe is a `GAS` delta, which legacy already exposes, so no new surface is added.

### Alternative considered: strict pools with uncatchable exhaustion

Strict pools could be kept without introspection if state exhaustion aborted the whole frame instead of the current call. That prevents silent starvation, because the write that marks the operation as done is rolled back too. It also gives any callee a way to abort its caller that neither a gas limit nor a try/catch can stop, since the caller cannot ration the shared pool. Fixing that needs a per-call state-gas limit, which is more new surface. Spill avoids both.

### Author response (2026-12-14)

The author responded to the starvation and ossification points. The response was given outside the Magicians thread — the thread stands at post #209, checked 2026-12-14, with no matching post — and is quoted here lightly copy-edited:

> The fact that frames have independent limits for state and execution is an improvement in my opinion. It will require devs to adapt (and use the new opcode), but I think it is much cleaner than the reservoir dynamics. Also, I am fairly certain we want to keep state gas in the future. In fact, the future will be not only separate gas but also separate fees.

What this settles and what it leaves open:

- **The binding is intended.** "We want to keep state gas in the future" answers the ossification concern by accepting it: deployed code is supposed to rely on the state dimension. The question is then no longer whether deployed code binds to state gas but what it binds to. The next subsection argues: a meaning, not the current accounting.
- **Separate fees foreclose spill.** Spill needs the two dimensions to be fungible: one price, so that a state charge can be paid from execution gas. A separate fee market ends that, exactly as execution gas cannot pay for blob gas today. If separate fees are firm, the spill rule above is a migration-era device that would have to be removed again at the fee split — a second divergence event. Under the author's direction, strict pools are the forward-compatible choice, and this section's ask shifts from "adopt spill" to "make the introspection uniform".
- **"Devs will adapt" covers new code only.** Deployed forwarders, Safes, the ERC-4337 entry point and the OP Stack portal (section 6) cannot adapt. The starvation attack against them stands under strict pools whatever opcode ships. It needs its own mitigation, or an explicit acceptance under Backwards Compatibility.
- **An opcode that exists in one envelope doubles code paths.** During the migration a defensive contract serves both envelopes. If the counterpart works only in frame transactions, "use the new opcode" forces exactly the per-envelope logic this document is about — [#190](https://ethereum-magicians.org/t/frame-transaction/27617/190)'s point that a contract serving both envelopes cannot use the frame opcodes at all.

### If strict pools stay: the shape of the counterpart

If state gas is permanent and live introspection is wanted, the counterpart of `GAS` should look as follows.

- **A first-class environment opcode, defined in every transaction type.** Call it `STATEGAS`; base tier (2 gas); the slot next to `BLOBBASEFEE`, `0x4B`, is unassigned today. `TXPARAM` `0x0B` is then dropped as redundant: one canonical read. A `TXPARAM` sub-key cannot be that read, because `TXPARAM` halts in legacy transactions and defining it there drags the whole key space along (the section 4 decision); a standalone opcode sidesteps that. The precedent is the blob dimension: `BLOBHASH` and `BLOBBASEFEE` are defined in every transaction type and degrade instead of halting.
- **Ship it with EIP-8037, one fork before frames.** State gas arrives in Glamsterdam for legacy transactions; frames come later. Deployed code is immutable, so only an opcode that already exists lets a forwarder deployed between the forks be frame-safe the day frames arrive. Adding a read changes none of EIP-8037's accounting, so the first constraint at the top of this document holds.
- **Semantics by meaning: the largest state charge that can succeed at this point.** In a frame, the remaining pool — what `TXPARAM` `0x0B` returns today. In a legacy transaction, `state_gas_reservoir + gas_left`, because a state charge draws the reservoir first and spills into `gas_left` ([eip-8037.md:113](EIPS/eip-8037.md#L113)). Meaning-based wording is what survives accounting changes — `GAS` survived EIP-1559, EIP-2929 and EIP-4844 because "execution gas remaining from here" is accounting-agnostic — and it is the answer to "what does deployed code bind to".
- **The rejected semantics: dedicated budget only.** Returning the reservoir in legacy transactions reads naturally but is useless: the reservoir is zero for every transaction with `tx.gas` at or below the EIP-7825 cap ([eip-8037.md:97-98](EIPS/eip-8037.md#L97-L98)), so a `stategas() >= X` check would fail for essentially all legacy traffic.
- **The uniform check, and its price.** With max-payable semantics, `gasleft() >= X_exec && stategas() >= X_exec + X_state` is sufficient in both envelopes. In legacy it is exact: the two reads give `gas_left >= X_exec` and `gas_left + reservoir >= X_exec + X_state`, which is precisely the condition for the combined workload. In a frame it over-asks the state budget by `X_exec`. No pair of point reads is exact in both envelopes: legacy shares `gas_left` between the dimensions and strict pools do not, so this residue of the divergence does not go away, it moves into the check. The naive `stategas() >= X_state && gasleft() >= X_exec` is exact in frames but unsound in legacy: with an empty reservoir, execution and state both draw `gas_left`, and the two checks double-count it.
- **Revealing the reservoir is not new surface.** EIP-8037 hides the reservoir from `GAS` ([eip-8037.md:116](EIPS/eip-8037.md#L116)), but the initial split is statically derivable from `tx.gas` ([eip-8037.md:97-98](EIPS/eip-8037.md#L97-L98)) and the live value is observable by a destructive probe. The opcode adds convenience, not observability. Like `GAS`, the value can increase through refills ([eip-8037.md:505](EIPS/eip-8037.md#L505)), so the two-read metering caveat carries over unchanged.
- **If fees split, the companion set is the blob one.** A `STATEBASEFEE` beside it; receipts and settlement per dimension (EIP-8141's two-dimensional receipts already fit; legacy receipts would need the split surfaced). `GASPRICE` stays execution-only.
- **What the opcode does not fix.** Containment: a caller still cannot ration the shared pool — `CALL` caps execution gas, nothing caps a callee's state spend, and the 63/64 rule has no state analog ([eip-8037.md:115](EIPS/eip-8037.md#L115); problem 1 in section 3). With separate fees the callee spends the payer's state money uncapped, so a spend-side counterpart, a per-call state-gas limit, becomes the next demand — the same new surface the alternative above tried to avoid. The installed base: previous subsection. Threshold rot: `stategas() >= X` invites hardcoded `X` in immutable code, and a CPSB or metric change reprices every deployed threshold — the 2300-stipend failure mode. The meaning-based spec bounds what ossifies to "largest payable charge"; the constants still ossify. That is the cost the author's position accepts, and it belongs in the EIP's Rationale explicitly.

## 2. Other legacy/frame divergences

| Aspect | Legacy | Frame |
|---|---|---|
| `ORIGIN` | signer | `0xaa` in `DEFAULT`/`VERIFY`, sender in `SENDER` |
| Top-level `CALLER` | EOA or EIP-7702 account | `0xaa`, or a sender with real contract code |
| Transient storage | whole transaction | cleared between frames |
| Atomicity | all-or-nothing, one status | per frame; later frames still run unless `ATOMIC_BATCH` |
| New opcodes | exceptional halt | defined, so a guarded sub-call is a transaction-type oracle |
| Contract creation | `to = null` | none, factory only |
| Insufficient balance for value | transaction invalid | frame reverts, transaction included |
| `GASPRICE` | effective price | lower bound |
| `GAS` | includes state gas when there is no reservoir; can increase | execution only |
| Warm set | `to` pre-warmed, access list | no access list; `ORIGIN` cold in `DEFAULT`/`VERIFY` |
| Fee debit, nonce bump | at start, from sender | at `APPROVE`, from payer |
| Self-call with `0xca5eb5e1` from a codeless account | no-op | irreversible set-delegate |
| Calldata floor payment | `max(total, floor)` | `max(exec, floor) + state` |
| EIP-7702 authorization list | yes | no |

Inside one frame transaction the scopes are mixed. Warm/cold status, SSTORE original values, the refund counter and the EIP-6780 created set span the transaction. Transient storage, gas and `ORIGIN` are per frame.

## 3. Problems for contract developers and users

1. **Gas-limited calls do not bound state spending.** The pool is shared by all call depths, so a callee can draw from it whatever gas it was forwarded. A 24,576-byte code deposit draws about 37.6M state gas; the execution gas needed is estimated at a few tens of thousands. Under strict pools the caller's later writes then halt. Under spill it only costs money. Legacy has the same issue once a reservoir exists.
2. **`msg.sender == ENTRY_POINT` is not authentication.** Anyone can send a `DEFAULT` frame to any target. The ERC-4337 `onlyEntryPoint` habit therefore becomes an open `execute`. Anything credited to `0xaa` as sender or origin is public property, and `tx.origin == msg.sender` passes for it.
3. **Frames are not a multicall.** ERC-7674 temporary approvals and EIP-8151 vouches live in transient storage and vanish between frames. Batches are non-atomic by default.
4. **App-level signatures depend on the submitter's transaction type.** Protocol verifiers are claim-only and `HASCLAIM` halts outside frame transactions. A post-quantum account's ERC-1271 or permit check only passes if the relayer sends a frame transaction carrying the proof frames. A plain `eth_call` cannot check it.
5. **Existing EIP-7702 accounts are stuck until they re-delegate.** Default code only runs for empty code, so a delegate without `APPROVE` cannot validate a frame transaction. In the other direction, `0xef0101` and contract senders can never use legacy types again.
6. **Set-delegate phishing.** A batch containing a self-call with the set-delegate selector hands over a codeless account permanently ([eip-8141.md:724-725](EIPS/eip-8141.md#L724-L725); the operation itself at [eip-8141.md:731-743](EIPS/eip-8141.md#L731-L743)). The operation is gated on a secp256k1 claim of the sender over the signature hash ([eip-8141.md:736](EIPS/eip-8141.md#L736)), but a phished signature satisfies that claim, so the gate does not mitigate phishing: wallets must decode it. The spec now documents the irreversibility and failed-setup hazards itself ("Accounts After Set-delegate", [eip-8141.md:1729](EIPS/eip-8141.md#L1729)) and prescribes `ATOMIC_BATCH_FLAG` plus a wallet-setup call.
7. **Estimation.** Limits are per frame and two-dimensional. They must cover peak state gas, not the net figure in receipts. Under strict pools a single unexpected new slot burns the frame's whole execution budget.
8. **Deployment.** Constructors see the factory as `msg.sender`, and addresses differ from legacy deployments.
9. **Throughput.** The public mempool keeps one pending frame transaction per sender ([eip-8141.md:1148](EIPS/eip-8141.md#L1148)). DanielVF measured 17.8% of senders sending more than one transaction per block and raised this in March ([#63](https://ethereum-magicians.org/t/frame-transaction/27617/63)), without an author response.
10. **Tooling.** Receipts have no status or `to`. Indexers and rollup derivation keyed on `from`/`to`/`input` break. The transaction hash is malleable for contract verifiers. Tooling churn was raised in [#21](https://ethereum-magicians.org/t/frame-transaction/27617/21) and answered only for log indexing ([#22](https://ethereum-magicians.org/t/frame-transaction/27617/22)); derivation and status mapping were not covered.
11. **Cross-frame visibility.** Any contract can read other frames' targets, data and status. This invites logic gated on transaction composition. The mechanism is intended ([#5](https://ethereum-magicians.org/t/frame-transaction/27617/5), [#22](https://ethereum-magicians.org/t/frame-transaction/27617/22)); the hazard is not discussed in the thread.
12. **Cost gap.** A leanSPHINCS transaction pays a calldata floor estimated at roughly 380k gas (12,000 base plus 64 gas per encoded frame byte, [eip-8141.md:543](EIPS/eip-8141.md#L543), with a 5,682-byte proof carrying the 36-byte public key before the 5,646-byte signature), against 21k for a legacy transfer. This lengthens the mixed period.

## 4. Open decisions

Both will be hard to change once deployed.

- **`ORIGIN` in `DEFAULT`/`VERIFY` frames.** Returning `tx.sender` in every frame would stop the public `0xaa` caller passing `tx.origin == msg.sender`. It does not help for contract senders; see section 5. How much deployed `tx.origin` logic breaks was asked in [#165](https://ethereum-magicians.org/t/frame-transaction/27617/165), without an answer.
- **Read-only frame opcodes in legacy transactions.** They can keep halting, or be defined by treating a legacy transaction as one frame. Either way `TXPARAM_TYPE` is a pure type discriminator and could be dropped. The halt rule was added in EIPs PR 11870 without a stated reason, and the spec gives none either: the normative text is one sentence ([eip-8141.md:803](EIPS/eip-8141.md#L803)), the Rationale motivates only the parameters' existence — paymasters checking budgets because "`GAS` never reports state gas" ([eip-8141.md:1369](EIPS/eip-8141.md#L1369)), a need that under EIP-8037 exists in legacy transactions too — and Backwards Compatibility does not mention the halt. It was raised in [#176](https://ethereum-magicians.org/t/frame-transaction/27617/176); [#174](https://ethereum-magicians.org/t/frame-transaction/27617/174) notes `ORIGIN == ENTRY_POINT` is the only in-EVM frame test, and [#190](https://ethereum-magicians.org/t/frame-transaction/27617/190) that a contract serving both envelopes cannot use the opcodes at all. None has an author response.

## 5. The `0xaa` caller and `tx.origin == msg.sender`

Question: does anything already rely on `0x00000000000000000000000000000000000000aa`, so that letting anyone call as that address is a breach?

Checked on 2026-12-14: the client codebases and execution-specs next to this repository, the EIPs repository, public RPC endpoints for mainnet, OP Mainnet, Base and Arbitrum One, and the current sources of the OP Stack portal (`OptimismPortal2.sol`, `EOA.sol`) and the Arbitrum inbox (`Inbox.sol`, `AbsInbox.sol`). Anything that needs an indexer was not checked; see the end of this section.

### No known privileged role

- `0xaa` is not a precompile or system address in any of the clients.
- Other account-abstraction proposals use different addresses: EIP-7701 uses `0x7701`, EIP-2938 used `0xffff…ffff`.
- The Holesky and Hoodi genesis states allocate it 1 wei.

### It is not empty

| Chain | ETH | Tokens |
|---|---|---|
| Mainnet | 7,495 wei | 42.35 USDT and 3.011782 USDC, out of nine major tokens checked |
| OP Mainnet | 1 wei | not checked |
| Base | 1 wei | not checked |
| Arbitrum One | 0 | not checked |

Nonce is 0 and there is no code on all four. Anyone can move the tokens with a `DEFAULT` frame. The ETH on L1 stays locked, because only `SENDER` frames carry value.

### The check it passes

At the top level of a `DEFAULT` frame, `CALLER == ORIGIN == 0xaa`. The address therefore passes every `tx.origin == msg.sender` check, with no authentication.

The OP Stack portal relies on that check. `EOA.isSenderEOA()` returns true when `msg.sender == tx.origin`, and `OptimismPortal2.depositTransaction` then skips address aliasing. With frame transactions on L1, anyone can send L2 transactions from `0xaa` on every OP Stack chain. That includes spending its L2 ETH through `_value` and creating contracts from it.

### The same check with contract senders

This is not specific to `0xaa` and is the more serious case.

- EIP-3607 guaranteed that `tx.origin` never has code other than an EIP-7702 delegation. EIP-8141 lifts it: in a `SENDER` frame, `CALLER == ORIGIN == tx.sender`, and the sender can be a real contract. Lifting it was proposed and accepted on Magicians ([#26](https://ethereum-magicians.org/t/frame-transaction/27617/26), [#35](https://ethereum-magicians.org/t/frame-transaction/27617/35); the objection was withdrawn in [#36](https://ethereum-magicians.org/t/frame-transaction/27617/36)). The aliasing consequence below was not discussed there.
- Such a contract calling the portal directly is treated as an EOA and is not aliased. An L1 contract at address A then acts as address A on L2.
- Aliasing exists to prevent exactly this. Whoever can put code at A on L1 can drain whatever lives at A on L2, without running the L2 code. Examples are a deployer key for a nonce-deployed or CREATE3-deployed L2 contract, and a counterfactual smart account whose owners differ between the chains.
- EIP-7702 did not cause this, because a delegated EOA is still controlled by the same key on both chains.

zkSync (`Mailbox`) and Scroll (`EnforcedTxGateway.sendTransaction`) make the same origin-only aliasing decision as the OP Stack; see section 6.

Arbitrum does not have the aliasing problem. The normal inbox paths always alias, and `depositEth` also checks for code. The `...ToFork` functions rely on `msg.sender == tx.origin` alone, but only run after a chain-ID change. Arbitrum relies on the origin check for a different purpose, also covered in section 6.

### Options

- **`ORIGIN = tx.sender` in every frame.** Fixes the `0xaa` case only.
- **Keep the EIP-3607 invariant for `ORIGIN`.** Let `ORIGIN == CALLER` hold at the top level only when the sender could also originate a legacy transaction, that is, its code is empty or an EIP-7702 delegation. For other senders `ORIGIN` returns a different address, for example `ENTRY_POINT`. This covers both cases. It is an option to evaluate, not a worked-out design.
- **Bridge upgrades.** The portals are proxies and can add a code check before the fork. Immutable contracts with the same check cannot.

### Not checked

These need an indexer such as Dune:

- ownership transfers, role grants, token approvals and operator approvals that name `0xaa`;
- NFTs, ENS names and other ERC-20 tokens held by `0xaa`;
- chains other than the four above.

## 6. L2 assumptions and outreach

Nothing in this section is exploitable before L1 ships frame transactions, so it can be discussed in the open. Sources were read on 2026-12-14 from the default branches of `ethereum-optimism/optimism`, `matter-labs/era-contracts`, `scroll-tech/scroll-contracts` and `OffchainLabs/nitro-contracts`. Deployed versions may differ. Node software other than op-node was not read.

### Addresses the EIP introduces

| Address | Role | Why it matters to L2s |
|---|---|---|
| `0xaa` (`ENTRY_POINT`) | caller of `DEFAULT`, `VERIFY` and `PROOF` frames | the only address anyone can call *as* |
| `0x81a1`, `0x81a3` (protocol verifiers, provisional) | claim-only: any call to them halts, whatever code or balance is there | final addresses must lie in `0x0`–`0xffff`, the range L2s use for their own precompiles |
| `0x8141…FfFf` (expiry verifier) | ordinary contract, deployed by a presigned transaction | deployment is sized to mainnet gas prices |

The verifier and expiry addresses are empty on mainnet, OP Mainnet, Base and Arbitrum One today. `0xaa` holds 1 wei on Linea and nothing on zkSync Era and Scroll.

The presigned expiry-verifier deployment has a gas limit of 250,000. A hand calculation under EIP-2780 and EIP-8037 puts its cost at about 248,000. If that is right, a `CPSB` above roughly 1,543, or a chain with a different state-gas price, makes it run out of gas. The synthetic sender's nonce is then consumed and the address can never be deployed that way.

The larger change is not an address at all: with EIP-3607 lifted, any contract can be `tx.origin`.

### What `tx.origin == msg.sender` is taken to mean

| Meaning | Where (verified in source) | What breaks it |
|---|---|---|
| The caller is an EOA with the same controller on L2, so do not alias | OP Stack `EOA.isSenderEOA()`; zkSync `Mailbox`; Scroll `EnforcedTxGateway.sendTransaction` | `0xaa` in a `DEFAULT` frame; a contract sender in a `SENDER` frame |
| `msg.data` equals the transaction's data, so nodes can read it from the transaction | Arbitrum `CallerChecker.isCallerCodelessOrigin()`, used by `sendL2MessageFromOrigin` and `addSequencerL2BatchFromOrigin` | any frame transaction: `0xaa` in a `DEFAULT` frame, a codeless sender in a `SENDER` frame |
| The contract is called at most once per transaction | the same Arbitrum check | several frames calling the same function |

The Arbitrum check also requires the caller to have no code, so contract senders fail it. Its two documented guarantees are still false for frame transactions.

### Other verified dependencies

- **zkSync low addresses.** `isSystemContract(addr)` is `addr <= 0xffff`, and `onlyCallFromSystemContract` checks only that. An unaliased L1-to-L2 transaction from `0xaa` passes it. One function was found gated this way, `L1Messenger.sendL2ToL1Log`. The impact was not assessed, and the VM-level rules for that address range were not read.
- **OP Stack deposits.** op-node `UserDeposits` skips every receipt whose status is not successful. A frame receipt has no transaction-level status. If a client maps it to "not successful", deposits made inside a frame transaction are dropped: the ETH is locked on L1 and nothing is minted on L2. If derivation implementations map it differently, the L2 forks.
- **OP Stack batcher.** op-node `isValidBatchTx` rejects every transaction type above the blob type. A batcher cannot use frame transactions, so it cannot move to a post-quantum key without a derivation change.
- **Arbitrum batch accounting.** `SequencerInbox` records `tx.origin` as the account that paid for the batch.
- **Withdrawal finalization.** The min-gas guard problem from section 1 applies to the OP Stack portal, under the current strict-pool text only.
  - `OptimismPortal2.finalizeWithdrawalTransaction` marks the withdrawal finalized, then calls the target through `SafeCall.callWithMinGas`. That helper reverts unless `gas()` can guarantee the user's `gasLimit` to the target.
  - If the call fails and the withdrawal did not come from the L2 cross-domain messenger, the portal still finalizes it. It cannot be replayed.
  - Anyone can finalize. In a frame with `limits.state = 0` the gas check passes, a target that creates state halts on state gas, and the withdrawal is finalized as failed.
  - Two cases are not affected. Messenger withdrawals revert in the portal and stay replayable. Value sent to an empty account is charged in the portal's own call frame, so the whole finalization reverts.
  - `callWithMinGas` already reserves 183,600 extra gas for EIP-8037's new-account charge. That adaptation assumes state gas can be paid from `gas()`.

### What the EIP can do

- **Adopt the `ORIGIN` rule from section 5.** `ORIGIN == CALLER` only for senders that could also send a legacy transaction, and `ORIGIN = tx.sender` in `DEFAULT` and `VERIFY` frames. This restores the first meaning for all three bridges without an upgrade on their side. It does not restore the two Arbitrum meanings, because a codeless EOA in a `SENDER` frame still passes.
- **Define the receipt status.** Specify one canonical derived status, and state that every log in a frame receipt comes from a committed frame.
- **Coordinate the final verifier addresses** with L2s, through EIP-7587 and the RollCall process.
- **List these cases** under Backwards Compatibility.

### Questions for L2 teams

1. Where do your contracts or nodes use `tx.origin == msg.sender`, and which of the three meanings do they rely on?
2. Does any contract or VM rule treat an address range containing `0xaa`, `0x81a1` or `0x81a3` as privileged or reserved?
3. How does derivation handle an unknown L1 transaction type, the new receipt encoding, and a receipt without a status?
4. Does any node read call data from the L1 transaction body instead of from logs?
5. How will a post-quantum account force-include an L2 transaction? The unaliased path assumes the same controller on both chains, which does not hold for contract accounts.
6. If you adopt EIP-8141 yourselves: are transaction type `0x06` and opcodes `0xaa` and `0xb0`–`0xb4` free, and can the expiry verifier be deployed at its address?

### Who to contact

- **Verified dependency:** OP Stack (Optimism, Base and forks), zkSync, Scroll, Arbitrum.
- **Not checked:** Linea, Starknet, Polygon, Taiko, and older or unmaintained OP Stack forks.
- **Long tail:** immutable L1 contracts cannot be upgraded. Their number can be estimated by scanning deployed bytecode for the `ORIGIN CALLER EQ` sequence and ranking the matches by value held.

## 7. Coverage in the Magicians thread

Checked against [the EIP-8141 thread](https://ethereum-magicians.org/t/frame-transaction/27617), posts #1–#209, on 2026-12-14. The author response quoted in section 1 is not among them; the latest post, [#209](https://ethereum-magicians.org/t/frame-transaction/27617/209), is a devnet gas measurement for an SLH-DSA contract verifier. Summaries are from a read of the whole thread; the links are authoritative.

### Raised there, no author response

- Reservoir divergence between envelopes, "the same contract behaves differently depending on the envelope": [#172](https://ethereum-magicians.org/t/frame-transaction/27617/172), [#173](https://ethereum-magicians.org/t/frame-transaction/27617/173), [#199](https://ethereum-magicians.org/t/frame-transaction/27617/199).
- Starvation by state-budget choice, with the same contract examples as section 1: [#190](https://ethereum-magicians.org/t/frame-transaction/27617/190); the hoarding variant: [#199](https://ethereum-magicians.org/t/frame-transaction/27617/199).
- State-gas introspection ossifying future gas changes: [#199](https://ethereum-magicians.org/t/frame-transaction/27617/199); interaction with multidimensional gas (EIP-7999): [#172](https://ethereum-magicians.org/t/frame-transaction/27617/172).
- Frame opcodes halting in legacy transactions, added in PR 11870 without a stated reason, and `ORIGIN == ENTRY_POINT` as the only (spoofable in `eth_call`) in-EVM frame test: [#174](https://ethereum-magicians.org/t/frame-transaction/27617/174), [#176](https://ethereum-magicians.org/t/frame-transaction/27617/176), [#190](https://ethereum-magicians.org/t/frame-transaction/27617/190).
- How much deployed `tx.origin` logic breaks: [#165](https://ethereum-magicians.org/t/frame-transaction/27617/165).
- One pending transaction per sender, with mainnet data (17.8% of senders exceed it): [#63](https://ethereum-magicians.org/t/frame-transaction/27617/63).
- The five-opcode footprint and `FRAMEDATACOPY`'s out-of-bounds revert: [#149](https://ethereum-magicians.org/t/frame-transaction/27617/149).

### Raised there and answered

- Lifting EIP-3607 for frame transactions: proposed in [#26](https://ethereum-magicians.org/t/frame-transaction/27617/26)/[#35](https://ethereum-magicians.org/t/frame-transaction/27617/35), objection withdrawn in [#36](https://ethereum-magicians.org/t/frame-transaction/27617/36). The consequences in section 5 were not discussed.
- Receipt and tooling churn: raised in [#21](https://ethereum-magicians.org/t/frame-transaction/27617/21), answered for log indexing in [#22](https://ethereum-magicians.org/t/frame-transaction/27617/22). Derivation and status mapping were not covered.
- Cross-frame visibility as intended behaviour: [#5](https://ethereum-magicians.org/t/frame-transaction/27617/5), [#22](https://ethereum-magicians.org/t/frame-transaction/27617/22), [#43](https://ethereum-magicians.org/t/frame-transaction/27617/43), [#85](https://ethereum-magicians.org/t/frame-transaction/27617/85).
- Early complexity objections that led to spec changes: the `value` field ([#124](https://ethereum-magicians.org/t/frame-transaction/27617/124)–[#139](https://ethereum-magicians.org/t/frame-transaction/27617/139)), dropping native P256 from the default account ([#94](https://ethereum-magicians.org/t/frame-transaction/27617/94)–[#100](https://ethereum-magicians.org/t/frame-transaction/27617/100)).

### Not discussed there

- The spill rule of section 1, its costs, and the coupling between strict pools and introspection (the closest is [#172](https://ethereum-magicians.org/t/frame-transaction/27617/172)'s scalar-budget sketch, which is not a spill rule).
- Transient storage cleared between frames; EIP-1153 and ERC-7674 are never mentioned.
- The `0xaa` token balances, `tx.origin == msg.sender` in bridges, L2 deposit aliasing, and everything in section 6.
- Set-delegate phishing; the selector appears once, in [#202](https://ethereum-magicians.org/t/frame-transaction/27617/202), as a migration idea.
- Insufficient balance for value making the frame revert but the transaction includable (closest: [#5](https://ethereum-magicians.org/t/frame-transaction/27617/5) on not invalidating partly executed transactions).
- The expiry verifier's deployment gas margin.
