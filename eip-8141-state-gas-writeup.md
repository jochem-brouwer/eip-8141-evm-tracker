# EIP-8141: attacker-controlled state gas breaks `gasleft()`-based assumptions in the execution body

## TL;DR

Frame transactions give each frame a separate, non-fungible state-gas pool with no reservoir fallback, no 63/64 forwarding, and a size chosen by the transaction author. In the execution body (after `payer` is set) this pool is exactly readable by the sender via `TXPARAM_STATE_GAS_LEFT` but invisible to any callee using the `GAS` opcode. Because a create-then-clear of a fresh slot refills state gas to the same frame at zero net cost, the sender can set `state_gas_left` to any value, call a victim contract, deterministically decide whether a `SSTORE` deep inside that victim succeeds or halts, observe the result, and reset and retry within the same transaction.

The consequence is a semantic divergence: a state write that is *always affordable* under any normal EIP-8037 transaction becomes *affordable only when the attacker permits it* under a frame transaction, with no change to the victim's bytecode and no way for the victim to detect the context. This generalises and sharpens the try/catch gas-repricing concern raised in ChainSecurity's Glamsterdam-gas analysis.

This is for a future fork; nothing here is shipped. The intent is to document the property and discuss mitigations before it is.

## Background: two gas dimensions, two different models

EIP-8037 introduces execution gas and state gas. For ordinary (non-frame) transactions it retrofits the split onto a single `tx.gas` field using a **reservoir model**: state charges draw from `state_gas_reservoir` first and from `gas_left` once the reservoir is empty. With a large `tx.gas`, a new-slot `SSTORE` is therefore essentially always affordable.

EIP-8141 deliberately does **not** use that model. From the Gas Accounting section:

> Where EIP-8037 retrofits the split onto envelopes carrying a single gas field via the reservoir model, the frame transaction declares both budgets explicitly: `frame.limits.execution` bounds a frame's execution gas and `frame.limits.state` bounds its state gas. **The reservoir model — including the `state_gas_reservoir` split and the `state_gas_from_gas_left` accounting — does not apply within frame transactions.**

## The four properties that combine into a primitive

All quotes are from the EIP-8141 Gas Accounting section.

1. **Separate pool, no fallback.**
   > A charge exceeding its remaining pool is an exceptional halt of the current callframe, with ordinary out-of-gas semantics. **Execution gas can never be spent on state charges.**

   A state-gas OOG halts the frame while execution gas is still abundant. Under EIP-8037's reservoir the same charge would fall back to `gas_left` and succeed.

2. **No 63/64 rule in the state dimension.**
   > State-gas draws from `state_gas_left` only. `state_gas_left` is frame-scoped. EVM call frames at any depth within the frame draw from it directly. **It is not forwarded, split, or divided per callframe like execution gas.**

   A child call can consume the entire pool. The EIP-150 guarantee that a caller retains 1/64 to clean up after a child OOG does not hold for state gas.

3. **`gasleft()` is blind to state gas.**
   > The `GAS` instruction returns the current callframe's `gas_left` and **never observes `state_gas_left`**.

   A victim measuring `gasleft()` cannot see the dimension the attacker controls. Note `TXPARAM` does not exist outside a frame transaction, so a contract cannot portably read state gas even if it wanted to.

4. **Recyclable at zero net state cost.**
   > If `owner == current_frame_index`, also credit the amount to the current frame's `state_gas_left`.

   A slot that is zero at transaction start costs `STATE_BYTES_PER_STORAGE_SET × CPSB` (64 × 1530 = 97,920) to create and refills the same amount when cleared in the same transaction. Net state-gas cost of hoard-then-release is zero; only the `SSTORE` execution gas is spent. The attacker holds a fixed set of slots as working capital and resets the state-gas level arbitrarily and repeatedly.

Additionally, in the execution body the opcode restrictions of the validation prefix do not apply, so `TXPARAM(0x0C)` = `TXPARAM_STATE_GAS_LEFT` gives the sender an exact, live reading of the pool, and the sender chooses each frame's `limits.state`. The attacker therefore both sets the ceiling and measures the level exactly, while the victim can do neither.

## Illustrative frame layout (conceptual, not an exploit)

A single frame transaction whose execution-body frame is controlled by the sender:

| Frame | Mode   | Target        | What its code does                                                                 |
|-------|--------|---------------|-----------------------------------------------------------------------------------|
| ...   | ...    | ...           | Validation prefix: prove the sender's key, approve execution and payment.          |
| k     | SENDER | sender        | 1. Read `state_gas_left` via `TXPARAM(0x0C)`. 2. Create new slots until the pool sits just below the victim's state-creating step. 3. Call the victim. The victim's new-slot `SSTORE` halts on state gas while its `gasleft()` looks healthy. 4. Observe the outcome. 5. Clear the slots to refill `state_gas_left`. 6. Repeat with a different level if needed. |

No new opcode and no working attack contract is needed to see the shape: the lever is entirely "pre-spend state gas, call, then refund yourself." The point of interest is step 3, where the victim's branch depends on a resource it cannot measure and the attacker fully controls.

## User-land patterns affected

The common thread: the victim branches on, or ignores, sub-call success, or self-assesses capacity with `gasleft()`. Ordered roughly by exposure.

- **`gasleft()` guards and the 63/64 defense.** `require(gasleft() > T)` before an external call; meta-transaction relayers that forward a gas amount and verify it afterwards (ERC-2771 forwarders, GSN, Safe-style `execTransaction` gas checks); anything relying on the 1/64 reserve to finish after a child OOG. All measure execution gas only.
- **try/catch where either branch writes new state.** The attacker can force the child to fail specifically on a state charge, indistinguishable in the catch from a genuine revert, and can select the branch with a reversible probe. Using try/catch to tell OOG from a real revert becomes unreliable.
- **Best-effort callbacks and hooks.** ERC-777 `tokensReceived`, ERC-1363, wrapped `onERC721Received` / `onERC1155Received`, staking/reward notifications, oracle callbacks. A hook wrapped in try/catch for resilience can be forced to fail selectively, so "notified" bookkeeping diverges from reality while the main path proceeds.
- **Ignored-return low-level calls.** `target.call(data);` without checking success silently drops the callee's effects whenever the attacker starves that subtree, at a moment the attacker picks.
- **Gas-bounded batch/loop processing.** Keeper "process until gas is low" loops, auto-compounders, liquidation batchers. The `gasleft()` loop condition misjudges capacity for a state-creating iteration, producing a mid-batch halt or an inconsistent partial result instead of a clean stop.
- **Post-call finalization that writes a new slot.** Cleanup or accounting that performs a fresh `SSTORE` after a possibly-failing external call can be driven to OOG, because the parent may hold near-zero state gas after the child returns.

### What is not affected

For calibration: reentrancy locks built on `TSTORE` (no state-gas charge), writes to slots non-zero at transaction start (no charge), and any contract that does `require(success)` on every call with no try/catch and no ignored returns, which merely reverts the attacker's own transaction. The interesting cases are third-party or multi-party contracts where the attacker profits from the victim taking a failure or best-effort branch.

## Relation to the ChainSecurity Glamsterdam-gas analysis

Same family, strictly sharper. That analysis is about execution-gas repricing shifting the economics of gas-sniping try/catch (catch paths now fit on cheaper execution gas). This is a second, orthogonal gas axis that is invisible to `gasleft()`, carries no 63/64 floor, is recyclable at zero net cost, and is exactly observable by the attacker. It turns a probabilistic griefing setup into deterministic, repeatable, binary-searchable control over whether a chosen sub-operation completes.

## Why this is a frame-transaction-specific divergence

Under EIP-8037 a state charge with an empty reservoir falls back to `gas_left`, so with a large `tx.gas` the write succeeds. Under EIP-8141 there is no reservoir, no fallback, the pool is non-fungible with execution gas, and its size is attacker-chosen. The same victim bytecode therefore behaves differently depending only on whether it is reached inside a frame transaction's execution body, which the victim cannot detect. That is the core concern: audited, widely-deployed code tested under normal transactions can be driven into states unreachable under normal transactions.

## Suggested directions

- Document explicitly that in the execution body state gas is an adversarially controllable, `gasleft()`-invisible resource, and that `gasleft()`-based reasoning about sub-call completion is unsound there.
- Consider a 63/64-style floor, or a per-child state-gas forwarding cap, so a child cannot strand the parent at zero state gas. This is a real design change with its own costs, worth weighing.
- Consider whether a same-frame create-then-clear should re-credit spendable `state_gas_left` mid-execution at all, versus only crediting settlement. Same-frame recycling is what makes the oracle free and repeatable.
- App-layer guidance (durable regardless of the above): post-EIP-8037 contracts must not treat `gasleft()` as a proxy for "can I complete a state write," and best-effort external-call patterns are manipulable by the caller.

## To verify before relying on the repeatability claim

The "reset and retry within the same transaction" step rests on the same-frame refill re-crediting `state_gas_left` mid-execution, as the Gas Accounting text reads. This should be confirmed empirically on a devnet implementation rather than from the spec text alone. If a same-frame refill in practice only credits settlement and not the live pool, the one-shot manipulation (set a tight `limits.state`, hoard once, call once) still stands, but the free repeatable oracle does not.
