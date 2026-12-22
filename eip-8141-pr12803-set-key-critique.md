# PR 12803 (set a key for the default code): critique against the EIP-8298 and EIP-7851 work

Working document, 2026-12-04. Sources: PR 12803 at head 8241aa4c (nerolation, opened 2026-12-03; the two commits "set a key for the default code" and "rename key_hash to key_id" sit on the PROOF-frame branch of PR 12714 at 44613661, so nearly all of the 1,500-line diff against `master` is PR 12714, and only 98 lines are this PR). PR 12506 (AnkushinDaniil, "set code from the default code in SENDER mode", head 50649115). PR 12716 at 8e888ebe for EIP-8298. EIP-7851 on `master`, PR 12797, and `eip-7851-revised-draft.md`. EIP-3607, EIP-7702, EIP-7819, EIP-8151 on `master`. Our documents: `eip-8298-vs-7851-way-forward.md`, `EIP-8298-findings.md` sections 8 and 11, `eip-8298-migration-scheme.md`. Jochem's review on the PR is pending and unsubmitted; its two comments concern Solidity metadata in the CanonicalPaymaster asset, not the set-key design.

The message that raised it:

> this might be the minimal ecdsa deactivate we can do: https://github.com/ethereum/EIPs/pull/12803
> basically in the default code of frames, we allow users to set a pq_key_hash that is written into the account's storage and at the same time write some marker into the account's code (to identify it as ecdsa-turned-off). As of then, the account can use the leanSPINCS (or whatever pq scheme) and secp256k1 is deactivated.

## 1. What the PR does, and whether the summary is right

The mechanism, from the PR text:

- A `SENDER` frame whose resolved target is `tx.sender`, under the default code, with `frame.data = 0x01 ‖ key_id` (33 bytes), performs the set-key operation. `key_id = keccak256(verifier ‖ key)`, with `verifier` a verifier address left-padded to 32 bytes. Any verifier qualifies: the three protocol verifiers (`SECP256K1`, `P256`, `LEANSPHINCS`) or a contract verifier.
- The transaction must prove the new `key_id`: some proof frame's verifier and key must hash to it, over `compute_sig_hash(tx)`. Since that hash covers the set-key frame and the chain id, the old key and the new key both sign the same object, in the same transaction. Rotation is the same operation, proved by the current key.
- On the first set-key the account's code becomes `0xef0102` (3 bytes, charged 3 × CPSB state gas), and `key_id` is written to `KEY_SLOT = keccak256("EIP8141_KEY")` as an ordinary `SSTORE` by the sender. The slot value checks: `0x08e943f8…4e3872`.
- Afterwards the default `VERIFY` code no longer accepts a `SECP256K1_VERIFIER` claim for the address; it reads `KEY_SLOT` and requires a claim matching it. The indicator is permanent: nothing changes or removes it.
- "Everywhere else its code is not empty": EIP-3607 rejects every other transaction type from the account, and an EIP-7702 authorization with the account as authority is skipped. "Every instruction that executes or reads the code of a keyed account must treat that code as empty."
- A delegated account "has to clear the delegation first".
- Mempool: the set-key frame is a `SENDER` frame, so it is in the execution body of any recognised prefix; `KEY_SLOT` of a sender or payer is a tracked dependency; pools should apply the one-in-flight rule across transaction types to a sender with a pending set-key.
- Example 1c: `proof(secp256k1)`, `proof(leanSPHINCS, new key)`, `self_verify` (default code, approved by the secp256k1 claim), `SENDER` set-key.

The chat summary is accurate on the mechanism. Three precisions:

1. The marker does not turn ECDSA off by itself. EIP-3607 (already in `requires`), EIP-7702's authority check and the default-code dispatch do; the marker is what makes them fire. That matters for section 3.3, because EIP-8151 is a fourth consumer of the marker and the PR gets it wrong.
2. "The account can use leanSPHINCS (or whatever pq scheme)": any verifier, including `SECP256K1_VERIFIER` with the account's own address as the key. A keyed account is not necessarily post-quantum; the PR's Security section says so.
3. The base changes a premise of our whole session. PR 12714 replaces the signature list with proof frames and ships leanSPHINCS as a native protocol verifier at 13,200 gas, with `HASCLAIM` at 3 gas. That resolves, for every design, the finding that a PQ precompile gates public-mempool viability (way-forward section 1, findings 11.2, scheme section 7): a leanSPHINCS-validated validation prefix costs on the order of 20,000 gas and fits `MAX_VERIFY_GAS`. An EIP-8298 template gets this equally, with the Example 4 pattern `HASCLAIM(LEANSPHINCS_VERIFIER, stored_pk, TXPARAM(0x08))`. It is PR 12714's contribution, not PR 12803's, and it should not be credited to the set-key design.

## 2. What it gets right, measured against our findings

| Our finding | How PR 12803 handles it |
| --- | --- |
| Proof of possession before the key is written (findings 11.3 item 7, 11.5 row 1) | By construction. Both keys sign `compute_sig_hash(tx)`, which covers `key_id`. A mistyped key cannot be installed. Stronger than EIP-8298, where this is a template obligation, and than master EIP-7851, which has nothing. |
| Front-running and tuple theft (findings 8.1, 8.5) | No tuple, no calldata of unstated origin. The key id is inside the signed frame. Jochem's review point on PR 12716 about `userPubkey` from calldata has no counterpart here. |
| Hostile storage left by an earlier delegate (findings 8.4) | The protocol writes `KEY_SLOT` unconditionally before it is ever read. The salted namespace is not needed. The PR's argument for this is correct. |
| The key commitment where the protocol can read it (way-forward section 4 item 4, retracted in 7.3) | Achieved in a fixed storage slot, without the 55-byte indicator and without breaking any 23-byte check. This confirms the 7.3 retraction: the commitment never needed to live in code. |
| Code hash without bytes, BAL, snap/2, pruning (findings section 7, way-forward 7.1) | Does not arise. Three bytes inline. Nothing from our month on the BAL applies. |
| Mass VERIFY-frame invalidation (our EIP-8141 discussion) | Set-key runs after `payer` is set; `KEY_SLOT` is named as a dependency; the cross-type one-in-flight rule is stated; a key change invalidates at most the one pending frame transaction of that sender. |
| Replay across transactions or chains | Covered by the signature hash (chain id and frames). |
| The eleven brick vectors (findings 11.5) | Nine have no template to brick. What remains: key lost; the same address on another chain; pre-signed `permit` and Permit2 approvals. |
| Deferred write (findings fix 5, way-forward section 1) | Not needed here, and the PR is right not to have it: the code that runs before and after is the default code, and EXTCODE* observers see "empty" both before and after. Our deferral protects against observable code changing mid-frame; nothing observable changes. |

So on the ledger that cost EIP-8298 most of its review effort, the PR is clean. The problems are elsewhere.

## 3. Where it is wrong, incomplete, or in conflict

### 3.1 The keyed account is a dead end

"Only the set-key operation writes it, and nothing changes or removes it." Every exit is closed:

- EIP-7702: the authorization is skipped, by the PR's own rule.
- `SETCODEFROM`: the own-code table in PR 12716 requires the account's own code to execute the instruction. The default code is not EVM code and has no row.
- `SETDELEGATE` (EIP-7819) or `CREATE2` in a deploy frame: EIP-7819 step 6 halts unless the code at the location is empty or `0xef0100`; creation at an address with a non-zero nonce fails; and the deploy frame runs before approval in any case.

After the first set-key the account is, forever: one key id, stateless validation, no code. The Rationale sentence "An account that wants programmable validation deploys or delegates to a smart account instead" is true only before set-key. The text should say that set-key is terminal, or the PR should add an exit (PR 12506 is one; section 3.6).

What a keyed account cannot do, compared with the migrated account of findings section 11:

- **Sign for any contract.** It has no code, so EIP-1271 `isValidSignature` is not callable; its ECDSA key is retired. No `permit`, no Permit2, no Seaport order, no on-chain SIWE, no meta-transaction scheme. The EIP-8298 template and the EIP-7851 delegate implement EIP-1271 with the PQ scheme (findings 11.3 item 3).
- **Stateful validation policy.** No time-locked recovery, no guardians with on-chain revocation, no spending limits, no session keys with on-chain expiry. Stateless policy is possible and the PR undersells it: `key_id` commits to a verifier address and a key, a contract verifier may be any pure function of `(key, msg, proof)`, so a Merkle root of several keys with a threshold, or a scheme the protocol does not know, is one set-key away. Anything that needs state is not.
- **Recovery.** "If the key is lost, the account is lost." Rotation needs the current key.
- **An exit to a smart account later**, including to an EIP-8298 template.
- **Acting on a chain without EIP-8141**: no ERC-4337 path. Irrelevant on mainnet once EIP-8141 is live, relevant for the same address on a chain without it.

### 3.2 No path for delegated EOAs

"An account with an EIP-7702 delegation indicator runs its delegated code and not the default code, so it has to clear the delegation first." The users who already run a smart account by delegation must give it up: a type-4 transaction to address zero signed by the ECDSA key, a window as a bare ECDSA EOA, then a one-key account with none of the wallet's features. Both primitives we compared keep the wallet: EIP-8298 adopts the delegate's code (own-code table, delegated row), EIP-7851 keeps the delegate behind `0xef0101`. "Minimal" is minimal because it serves the plain EOA with one key and nothing else.

### 3.3 EIP-8151 is contradicted, not integrated

The PR's Security section: "`ecrecover` still recovers the address, so signatures of the old key stay usable where contracts accept them."

EIP-8151 as on `master` reads the raw code of the recovered address from state and returns the address only when that code is empty or exactly `0xef0100 ‖ address`. `0xef0102` is rejected. Under EIP-8151 the sentence is false, and the hole it concedes is the hole EIP-8151 exists to close.

But the PR also says "Every instruction that executes or reads the code of a keyed account must treat that code as empty." If a client reads that to include the precompile's code read, EIP-8151 is silently defeated for exactly the accounts it was written for. The PR has to choose. The right choice: EIP-8151's raw-code read applies, the treat-as-empty rule is scoped to EVM instructions, and EIP-8151 is named (PR 12506 does this: "Unless EIP-8151 is active, `ecrecover` still recovers the account's address"). Our finding stands unchanged: EIP-8151 is required for any key retirement, and this PR is written as if it did not exist.

### 3.4 `HASCLAIM` leaves a hole EIP-8151 cannot close, and the account cannot be told apart

`HASCLAIM(SECP256K1_VERIFIER, A, msg)` returns 1 for a retired key forever, because claims are pure by design and cannot depend on state. The PR says "contracts must not read such a claim as the account's approval", but gives them no way to apply the rule: `EXTCODESIZE`, `EXTCODEHASH` and `EXTCODECOPY` must report empty. A contract cannot distinguish a keyed account from an EOA. Under EIP-8298 the account has code and `EXTCODEHASH` is the template's hash; under EIP-7851 the indicator is visible through EXTCODE* as EIP-7702 indicators are.

Recommendation: do what EIP-7702 does. Let EXTCODE* return the three bytes and make only execution dispatch to the default code. "Is this a contract" checks then see three bytes and take the EIP-1271 branch, which fails, which is the correct outcome, and a contract that needs to know whether a key is retired can check for the prefix. The inverted rule (hidden from instructions, visible to the protocol) is new in the EVM and buys only the sentence "to contracts, a keyed account is an account without code", which is also the sentence that makes a keyed account undetectable.

### 3.5 A third `0xef01xx` kind, borne by every consumer

The way-forward's section 7.2 counted "no new permanent account class" as the strongest long-term argument for EIP-8298 over EIP-7851. The same cost arrives here, at a worse ratio. Every client must special-case the indicator in EXTCODESIZE, EXTCODEHASH, EXTCODECOPY, call dispatch, creation collision, EIP-7702 processing, EIP-3607, EIP-8151, `eth_getCode`, tracers, the block access list, and anything that checks code against the state root: the trie holds `keccak256(0xef0102) = 0xd28a38c9…36409d` while instructions must answer with the empty-code hash `0xc5d24601…85a470`, and the PR does not say which one `EXTCODEHASH` returns. In exchange the account gets no programmability. EIP-7851 at least rides the existing `0xef01` dispatch path and keeps a wallet.

The prefix namespace now reads: `0xef0100` EIP-7702; `0xef0101` EIP-7851 and EIP-8164, colliding; `0xef0102` this PR; `0xef02` the Public Key Aliases sketch in the same document. Nobody allocates it.

### 3.6 Selector collision with PR 12506, and what 12506 changes

Both PRs define selector `0x01` for a `SENDER` frame to self under the default code: set-key with 33 bytes of data, set-code with 53. Different authors, both open, both edit the same paragraph. They are complementary, since 12506 is the exit 12803 lacks, and they should become one selector table.

PR 12506 also changes a premise of the way-forward's section 1. With it, the EIP-8298 migration is one frame transaction and no type-4 tuple:

| Frame | Mode | Code that runs | Does |
| --- | --- | --- | --- |
| 0 | PROOF | `SECP256K1_VERIFIER` | ECDSA claim for A over the signature hash |
| 1 | VERIFY, scope 0x3 | default code | approves on the secp256k1 claim |
| 2 | SENDER, atomic batch | default code | set-code `0x01 ‖ T ‖ T.codeHash`; `SETCODEFROM` applied to A |
| 3 | SENDER | `T` as A's own code | `init(pq_pk, pq_proof)` with `CALLER == ADDRESS`: proof of possession, `ROOT.*` writes, self-check; a revert unrolls frame 2 |

PR 12506 has no proof of possession in the protocol; the template's init frame has to do it, and the atomic batch gives the fail-closed test. If 12506 and 12803 land together, the right shape for 12803 is "set-key for codeless accounts, set-code for codeless and keyed accounts", which turns the dead end into a staged path: key first, code later. That also settles section 3.2 for plain EOAs, not for delegated ones.

### 3.7 Smaller points

- A set-key with `SECP256K1_VERIFIER` and the sender's own address as the key retires nothing; it only blocks other transaction types. Refuse it, or say that it is allowed and pointless.
- Step 2's new-account state-gas charge is reachable only outside the recognised prefixes, since `APPROVE_PAYMENT` creates the sender before any `SENDER` frame in those. Harmless; worth a sentence so implementers do not look for the case.
- Staged entry is absent. The proof of possession shows the key is right; it does not show the user's wallet software can keep producing valid signatures, which operating under the new scheme before retiring would. With set-code available, staging is possible; without it, it is not.
- A keyed account that chose a contract verifier is bound to that address. Under EIP-8298 a verifier whose code contains `SETCODEFROM` can change code, as the PR's own Verifier Trust section says. Security should say that rotation is the only remedy.
- Every transaction from a leanSPHINCS-keyed account carries a 7,740-byte proof at the calldata floor and consumes one of the key's 2^30 signatures. Every leanSPHINCS design shares this; a smart account can also batch, use session keys, or move to another scheme in code, a keyed account can only rotate.
- Backwards Compatibility says "Tools that read code from the state must handle the default-code indicator". It is clients, not tools (section 3.5).
- `requires` does not list EIP-8151, on which the key-retirement claim depends (section 3.3).

## 4. Side by side

| | PR 12803 keyed account | EIP-8298, PR 12716 (path B; one transaction with PR 12506) | EIP-7851 revised (PR 12797 key hash) |
| --- | --- | --- | --- |
| Account afterwards | `0xef0102`, key id in `KEY_SLOT`, default code | Regular code `T` | `0xef0101 ‖ delegate ‖ key_hash`, 55 bytes |
| What stops ECDSA origination | EIP-3607 via "not empty everywhere else" | EIP-3607, unchanged | A new EIP-3607 twin for the prefix |
| `ecrecover` after retirement | PR says still recovers; EIP-8151 on master rejects `0xef0102` unless the treat-as-empty rule swallows the precompile | EIP-8151 rejects regular code | EIP-8151 rejects `0xef0101` |
| Detectable by a contract | No (EXTCODE* must lie) | Yes, by code hash | Yes, by prefix |
| EIP-1271, signing for dapps | Impossible | Template | Delegate |
| Validation policy | Stateless only, via contract verifier | Anything | Anything |
| Recovery, guardians, time locks | None | In the template | In the delegate |
| Later change | Rotate key id only | `SETCODEFROM(T2)` by own code | `SETSELFDELEGATE(W2, c)` by own code |
| Exit to another model | None | `SETCODEFROM` | `SETSELFDELEGATE` |
| Delegated EOA path | Clear delegation, lose the wallet | Adopt the delegate's code | Keep the delegate |
| Transactions to migrate | 1 | 2 under master EIP-8141; 1 with PR 12506 | 2 |
| Proof of possession | Protocol, by construction | Template obligation | Delegate obligation |
| Fail-closed test | Not needed (nothing but the key) | Frame 3 of the batch | Frame 2 of the batch |
| BAL and sync | 3 bytes inline | Hash form; fetch by hash | 55 bytes inline |
| Consumer special-casing | New: non-empty for the protocol, empty for the EVM | None | Length and prefix change on the `0xef01` path |
| Public mempool after migration | Yes with a protocol verifier (PR 12714) | Same, via `HASCLAIM` | Same |
| Protocol surface | 1 selector, 1 indicator, 1 slot, a visibility rule, EIP-3607/7702/8151 hooks | One opcode, deferred write, own-code table, source rule, hash-form BAL, sync rule | One prefix, one opcode, deferred write, own-code row, EIP-3607 twin |
| Implementations | None | EELS, STEEL, go-ethereum | None |

## 5. Does it change the decision?

No. PR 12803 does not compete with EIP-8298 for the migration we discussed. It cannot carry a delegated EOA, keeps no wallet, and ends in an account that can never become anything else. It competes with doing nothing: a plain EOA with no wallet that wants to stop being ECDSA-signable with the least ceremony. For that user it beats both primitives on the brick-vector ledger (nothing to audit, proof of possession by construction, no storage to poison) and loses on everything after (no EIP-1271, no recovery, no exit).

For the stated end goal, an EOA that becomes a post-ECDSA account with a viable path including EIP-8141, the ranking is: EIP-8298 with PR 12506 for codeless accounts; then revised EIP-7851; then PR 12803 as written. PR 12803 plus an exit through set-code is a reasonable first rung of the same ladder, and the cheapest way to get the long tail of dormant plain EOAs out of ECDSA.

Conditions under which PR 12803 is acceptable as a Draft update:

1. EIP-8151 named and the treat-as-empty rule scoped to EVM instructions, so the raw-code read in EIP-8151 rejects `0xef0102` (3.3).
2. The indicator visible to EXTCODE* like EIP-7702's, or a stated reason for hiding it and a way for contracts to detect a keyed account (3.4).
3. "Terminal" stated plainly, or an exit defined, preferably by reconciling with PR 12506 into one selector table (3.1, 3.6).
4. The delegated-EOA case stated as out of scope, with a pointer to the primitive that covers it (3.2).
5. `EXTCODEHASH` of a keyed account specified (3.5).
6. The `0xef01xx` allocation settled with EIP-7851 and EIP-8164 (3.5).
7. Non-PQ verifiers refused or the pointless case named (3.7).

## 6. What this forces us to update in our own documents (not applied)

- `eip-8298-vs-7851-way-forward.md` section 1: "two transactions" holds under master EIP-8141 only; PR 12506 makes it one. "A PQ precompile decides public-mempool viability" is superseded by PR 12714's protocol verifiers for every design. Section 6 (native keys as a third option) gains PR 12803 as a fourth, in the "no wallet code" family with EIP-8164 but without the 1.3 KiB key and without a new transaction type.
- `eip-8298-migration-scheme.md` sections 4, 6, 7: signature list to proof frames; `SIGPARAM`/`SIGDATACOPY` to `HASCLAIM`; precompile `P` to `LEANSPHINCS_VERIFIER`; the template's bootstrap branch becomes `HASCLAIM(SECP256K1_VERIFIER, ADDRESS, TXPARAM(0x08))`; the state machine gains the keyed-account branch as a terminal side path.
- `eip-7851-revised-draft.md` Usage: the `ARBITRARY` entry becomes a proof frame.
- `HANDOFF-eip-8298-migration-playground.md` sections 2, 5 and 9: add PRs 12714, 12506 and 12803 as sources; add the one-transaction variant and the keyed-account side path as scenarios.

## 7. Draft review comments for PR 12803 (for copy-paste; nothing posted)

**On the Security paragraph "ecrecover still recovers the address":** Under EIP-8151 as on master this is not the case: the precompile reads the raw code in state and returns the address only for empty code or exactly `0xef0100 || address`, so `0xef0102` is rejected. Unless "every instruction that reads the code of a keyed account must treat that code as empty" is meant to cover the precompile, in which case EIP-8151 would be defeated for exactly these accounts. Could the text pick one, preferably the former, scope the treat-as-empty rule to EVM instructions, and name EIP-8151?

**On "To contracts, a keyed account is an account without code":** this makes a keyed account indistinguishable from an EOA, while the same section asks contracts not to read a `SECP256K1_VERIFIER` claim for it as approval. A contract cannot follow that instruction if EXTCODE* report empty. EIP-7702 shows the alternative: EXTCODE* return the indicator bytes and only execution dispatches elsewhere. Is there a reason not to do the same here?

**On "nothing changes or removes it":** after the first set-key there is no exit from the keyed state: EIP-7702 is skipped, `SETCODEFROM` needs the account's own code, EIP-7819 halts on code that is neither empty nor `0xef0100`. The Rationale's "deploys or delegates to a smart account instead" only holds before set-key. Either say that the state is terminal (no EIP-1271, no recovery, no later code) or define an exit. PR 12506 defines a set-code operation under the same selector `0x01`; the two should be one table, and set-code could be allowed for keyed accounts.

**On "it has to clear the delegation first":** this means a delegated EOA gives up its wallet, passes through a bare-ECDSA window and ends with none of the wallet's features. Worth stating that delegated accounts are out of scope here and which primitive covers them.

**On `EXTCODEHASH`:** the state holds `keccak256(0xef0102)`; the treat-as-empty rule implies the empty-code hash. Which does the instruction return?
