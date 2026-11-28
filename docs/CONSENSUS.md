# Consensus

This document explains what validators check in both methods, why the rule is shaped this way, and what it cannot catch.

## One rule, applied twice

Both write methods fetch one JSON document, take three strings out of it, compare two of those strings, and store the result. The leader returns a JSON object. The validator repeats the entire computation from its own fetch and compares:

```python
return proposed == checked
```

For `pin`, that equality covers `name`, `version`, `integrity`, `shasum`, `tarball`, `expected_integrity`, `verdict` and `source`. For `recheck`, it covers `name`, `version`, `pin_id`, `pinned_integrity`, `current_integrity`, `outcome` and `source`. No field is decided by the leader alone, and nothing is merged across nodes.

## The state read in recheck

`recheck` depends on a value written by an earlier transaction, so the record is not a pure function of the current fetch. That dependency is handled before the non deterministic block: the pinned record is read from storage, and the name, version and pinned digest are copied into local variables that both the leader and the validator close over. Every node runs the same comparison against the same stored digest, so the state read gives the leader no advantage and adds no unverified input.

The alternative, letting the leader choose which package to re-read, would be a leader controlled input that changes the stored outcome. That is the defect to avoid, and the shape above avoids it.

## Why there is no model

A digest is a string. Comparing it with another string is not a judgement, and asking a language model to do it would only add a source of disagreement between nodes. The interesting part of this contract is agreeing on one simultaneous read of a public registry, which is what GenLayer provides.

## Determinism boundaries

| Value | Deterministic | Under consensus |
| --- | --- | --- |
| the registry response | no | yes, through equality of every derived field |
| `integrity`, `shasum`, `tarball` | given the response | yes |
| `MATCH` and `MISMATCH` | yes, string equality | yes |
| `UNCHANGED` and `CHANGED` | yes, string equality against stored state | yes |
| `GONE` | yes, from a 404 status | yes, both nodes must see the 404 |
| caller inputs | yes, validated before any fetch | yes, part of the record |

There is no floating point anywhere in this contract. Every value is a string, a 404 status, or a record identifier.

## What this rule stops

| Attempted by a leader | Stopped by |
| --- | --- |
| Report a digest the registry did not publish | full equality against the validator's own fetch |
| Claim `MATCH` when the strings differ | full equality |
| Claim `UNCHANGED` after a real change | full equality, and the current digest is stored |
| Report `GONE` for a version that exists | the status code is part of the comparison |
| Re-read a different package than the one pinned | the name and version come from storage, not from the leader |
| Swap the source, for example claim another registry | `source` is part of the comparison |
| Return a stale record from an earlier call | every field is recomputed from a fresh fetch |
| Write anything when validators disagree | state is written only after `run_nondet` returns |

Five of these are exercised in the direct mode tests: tampered digest, flipped verdict, changed source, flipped recheck outcome, and a failed leader.

## What it cannot catch

One authority is trusted. Both nodes read `registry.npmjs.org`. If that host serves a wrong digest consistently, the record faithfully preserves the wrong digest, and consensus adds no protection because consensus here means agreement on what the registry said, not agreement on what the code should have been. Reaching the same fact from a second independent source, or verifying the tarball bytes against the digest, would close that gap. Neither is implemented.

The byte level claim is missing by design. The contract reads a published digest; it does not fetch the tarball and recompute the hash. So a `MATCH` means the registry's claim equals the caller's expectation, which is exactly what a lockfile already stores, now with a record that several nodes signed. It does not mean a local file has been checked.

Timing is not protected. `recheck` compares the moment of the recheck with the moment of the pin. A registry that changed and changed back between the two calls is reported as `UNCHANGED`, and the contract has no way to see the interval.

Policy is outside the contract. `CHANGED` and `GONE` are facts. Whether they should fail a build, freeze a bounty, or trigger nothing at all belongs to whatever reads the record.

Test coverage stops at the real registry for two outcomes. `CHANGED` and `GONE` are covered by direct mode tests with mocked responses, because a live registry will not cooperate in producing them. They are implemented and validated, but they are not demonstrated on chain, and the README says so.

## A note on an earlier design

An earlier contract of mine stored an uncertainty flag that validators never recomputed, so the stored result could be cleaner than the checked one, and it was rejected for that reason. This contract was written with that critique in mind. The validator derives every stored field itself, including the comparison against stored state, so there is nothing left for the leader to decide.
