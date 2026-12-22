# Making frame transactions (EIP-8141) compatible with a live, destructive SELFDESTRUCT

*Working note, 2026-12-22. Context: Hegotá is expected to focus on PQ encryption/authentication upgrades, so EIP-8360 (TCREATE) — and possibly EIP-4758 — may not ship there. Frame transactions must therefore be safe in the presence of EIP-6780 SELFDESTRUCT semantics, without assuming a replacement primitive lands in the next fork.*

Companion documents: `eip-8141-selfdestruct-impact.md` (measured ephemeral-pattern usage since Dencun, rerunnable scripts in `mainnet-bytecode/ephemeral/`).

## 1. Where the spec stands today

PR #13001 (merged 2026-12-21, commit `19ca3abf6`) removed EIP-8141's blanket SELFDESTRUCT ban in frame transactions **and put nothing in its place**:

- The normative rule ("executing `SELFDESTRUCT` at any call depth reverts the current EVM call frame") is gone.
- The entire rationale section "Disabling `SELFDESTRUCT` in frame transactions" is gone, including its description of the replay attack.
- `4758` is **not** in 8141's `requires` list, and no activation-ordering constraint was added.

The removal therefore relies on an unstated assumption that EIP-4758 (deactivate SELFDESTRUCT everywhere) activates at or before 8141. If 4758 slips out of the fork that ships frames, the spec as written is exploitable.

## 2. The attack the ban existed for

A frame transaction can deploy its own sender (counterfactual deployment):

1. `tx.sender` is a counterfactual CREATE2 address; `tx.nonce = 0`; the account does not exist.
2. A frame deploys the sender's code via CREATE2. The account is now in EIP-6780's created-accounts set for this transaction.
3. The sender executes `APPROVE` (or the default-code approval path). This increments the sender's nonce — the transaction's **only** replay guard — and collects `max_cost` from the payer (eip-8141.md, approval steps).
4. Later in the same transaction, the sender executes `SELFDESTRUCT`. Because it was created in the same transaction, EIP-6780 deletes the account entirely at end of transaction: code, storage, balance, **and nonce**.
5. Post-transaction, `state[tx.sender]` does not exist. The identical transaction (`tx.nonce == 0`) passes validation again; the CREATE2 succeeds again (no collision — the account is gone); the payer's approval logic re-runs deterministically and pays again. Repeatable every block, or multiple times per block.

Legacy transaction types are immune automatically: their sender must pre-exist and its nonce is bumped upfront, and a pre-existing account is never in the 6780 created set. The exposure is specific to 8141's combination of counterfactual sender deployment and deferred (approval-time) nonce increment.

## 3. The invariant

Everything below is derived from one sentence:

> **Nothing may erase `state[tx.sender].nonce` within the transaction.**

Under live EIP-6780 semantics, exactly one mechanism can: same-transaction creation + SELFDESTRUCT **of the sender itself**. No other account's nonce guards anything:

- **Payer deletion is not a vector.** The sender's nonce still blocks replay, and the payer runs its own code by choice.
- Deleting any non-sender account (ephemeral executors, factories, sweepers) never touches the replay guard.

So the problem is far narrower than "SELFDESTRUCT in frame transactions": it is "SELFDESTRUCT of the frame transaction's sender".

## 4. EVM-side options

### Option A — Revert #13001: restore the full ban

`SELFDESTRUCT` at any call depth in a frame transaction reverts the current EVM call frame.

- **For:** zero design work; already-reviewed text; trivially complete.
- **Against:** it is maximally blunt. Measured since Dencun (blocks 19,426,587–26,681,298): 945,716 same-transaction create+SELFDESTRUCT events — **10.4% of all successful SELFDESTRUCTs** — growing 109,746 (2024) → 273,536 (2025) → 562,434 (2026). Every protocol built on the pattern (Enso's intent executors, address-recycling settlement farms, Solady-style force-send fallbacks) becomes unreachable from frame transactions. Smart-wallet users get a bifurcated ecosystem on day one: any call tree that touches a self-destructing contract fails for them and works for everyone else.
- **Verdict:** safe fallback of last resort; it re-creates the composability split the ban was already criticized for.

### Option B — Narrow ban: revert only when the executing account is `tx.sender`

> In a frame transaction, executing `SELFDESTRUCT` reverts the current EVM call frame if and only if the executing account is `tx.sender`.

- **For:** complete — it closes the only erasure path (§3). It is the old ban's revert machinery plus one address comparison. It only ever fires on attacker-chosen code: a legitimate sender has no reason to self-destruct mid-transaction. Ephemeral factories are untouched, because their executors are never the frame sender — and the one case where someone deliberately makes the executor the sender *is* the attack.
- **Against:** introduces a new sender-only failure mode (a wallet whose delegate code reaches SELFDESTRUCT reverts instead of sweeping); diverges from where SELFDESTRUCT semantics are headed (4758).
- **Verdict:** solid fallback if client teams reject Option C's special case.

### Option C — Sender exemption: SENDALL-for-`tx.sender` (recommended)

> In a frame transaction, `SELFDESTRUCT` executed by `tx.sender` transfers the account's balance to the beneficiary but does not mark the account for deletion: `tx.sender` is never added to the EIP-6780 deletion set. Gas, warm/cold access, and block-access-list rules are unchanged.

Equivalently implementable at finalization: when applying end-of-transaction 6780 deletions, skip `tx.sender`.

- **Completeness:** same as B — the only nonce-erasure path is closed; every other account keeps full 6780 semantics.
- **No new failure mode:** code that sweeps-and-destructs still sweeps; execution continues. Nothing reverts that works today.
- **It is exactly EIP-4758's semantics applied early to one account.** When 4758 ships, the special case becomes the general rule and this text deletes itself. We stage the semantics we already advocate instead of inventing a third behavior.
- **Fixes the durability hole too:** a counterfactually deployed keyed account that reaches SELFDESTRUCT (buggy or malicious delegate code) keeps its code, `KEY_SLOT` storage, and nonce instead of silently evaporating — set-key and set-delegate operations stay durable.
- **`DELEGATECALL` covered for free:** SELFDESTRUCT acts on the executing account, so the sender delegatecalling into a self-destructing library hits the exemption; another account doing the same does not.
- **On the historical objection:** the rationale text #13001 deleted considered this exact option and rejected it — *"Exempting `tx.sender` from deletion would require a special case."* That judgment was made when the alternative was a full ban. Now the alternative is shipping the replay. The special case is one membership check at a single point in the deletion pass; the trade has changed and the old conclusion does not carry over.
- **Edge cases:** SELFDESTRUCT-to-self by the sender leaves the balance in place (no burn), matching 4758's handling. State-gas accounting is unaffected — EIP-8037 assigns no refill to SELFDESTRUCT either way (eip-8141.md line ~655 already states this).

### Option D — Per-frame EIP-6780 scoping (rejected)

Treat each frame as the "transaction" for 6780's created set: delete only accounts created and destructed within the same frame.

- The deleted rationale already rejected it for requiring deletion tracking at every frame boundary.
- It should be rejected harder: **it does not close the hole.** A single DEFAULT frame carrying approval scope can create the sender, call into it to APPROVE, and destruct it — all within one frame. The replay survives.

### Option E — Approval-side guard (rejected)

`APPROVE` / set-delegate / set-key exceptionally halt if `tx.sender` is in the transaction's 6780 created-accounts set.

- Complete, but it bans deploying a wallet and transacting from it in the same transaction — the headline counterfactual-deployment feature of 8141. Every ordinary CREATE2 wallet deployment would be blocked from approving.
- *Not to be confused* with the TCREATE sender-approval guard proposed for EIP-8360: there the guard fires only when the sender is a **TCREATE** account, which is never a legitimate durable wallet. Here it would fire for every legitimate deployment. The 8360 guard remains the right design for the TCREATE interaction when that EIP is eventually scheduled; this transplant of it is not.

## 5. Scheduling-side options (no new EVM rule)

### Option F — Ship EIP-4758 in the same fork as 8141

Then frames never coexist with destructive SELFDESTRUCT and no guard is needed.

- **The supporting logic:** EIP-8037 already retires the ephemeral pattern *economically* in that fork — 183,600+ state gas per create cycle with no refill on destruction is merged spec text, not a proposal. 4758's marginal breakage (loss of address recycling for ~20% of ephemeral events at the event level, ~60% of the large factories) lands at the same moment the pattern stops being affordable anyway.
- **The cost:** the ephemeral population loses deletion with no TCREATE landing zone until a later fork. One-shot addresses strand late-arriving funds for recovery-by-re-execution designs (e.g. Enso's refund path) in the interim.
- Compatible with Option C: shipping C costs nothing if F also happens, and saves the fork if F slips.

### Option G — Add `4758` to 8141's `requires` list (minimum hygiene)

If the position is "frames are only safe with 4758", the spec must say so. An explicit requires/activation constraint turns #13001's silent assumption into a checkable dependency instead of a trap for fork planners. This should happen even if an EVM-side guard also ships, unless the guard makes the dependency moot (Option C does).

## 6. Recommendation

**Option C, plus two sentences of insurance:**

1. **Restore a short normative section in 8141** specifying the sender exemption (SENDALL-for-`tx.sender`), with the replay attack as its stated rationale — essentially resurrecting the deleted rationale with the opposite conclusion, reflecting the changed alternative.
2. **Write the invariant into 8141's Security Considerations:**
   > The sender's account nonce is the transaction's only replay guard. Any mechanism, present or future, that clears account state must exempt the frame transaction's sender, or the approval must exceptionally halt.

   This sentence is what protects the protocol at the fork after Hegotá: TCREATE's end-of-transaction finalization is **not** SELFDESTRUCT, so Option C alone does not cover it. With the invariant written down, EIP-8360's authors inherit a requirement (the TCREATE sender-approval guard) instead of rediscovering the replay.
3. **Keep pushing 4758 on its own merits**, decoupled from TCREATE, using the measured-impact data. With Option C in place, 4758 stops being a *safety dependency* of frames and becomes pure cleanup — an easier ACD sell in whichever fork it lands.

**Fallback:** Option B if client teams reject the SENDALL special case — strictly less disruptive than the full ban ever was.

**Do not do:** nothing (current spec is exploitable if 4758 slips), Option D (doesn't close the hole), Option E (kills counterfactual deployment).

## 7. Test coverage to request

- EELS/EEST test mirroring `test_self_destructed_sender_replays_sponsored_transaction`: counterfactually deployed sender APPROVEs, then SELFDESTRUCTs; assert the account (and its nonce) survives end-of-transaction (Option C) or the call frame reverts (Option B); assert the identical transaction is invalid afterwards.
- Variant via `DELEGATECALL` into a self-destructing library from the sender.
- Variant where the create + approve + destruct all occur within a single DEFAULT frame (the case that defeats Option D).
- Negative control: a non-sender ephemeral account created and destructed in the same frame transaction is deleted normally, with no refill (eip-8141.md ~655).
- Durability: sender performs set-key, then reaches SELFDESTRUCT; assert `KEY_SLOT` and the `0xef0101` indicator survive (Option C).
