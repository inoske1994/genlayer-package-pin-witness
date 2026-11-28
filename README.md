# PackagePinWitness

A GenLayer Intelligent Contract that pins one npm package version to the integrity digest the registry publishes for it, tells the caller whether their expectation matches, and can prove later whether the registry still reports the same digest.

## What it records

Two kinds of record, both written under consensus.

A `pin` fixes a name, a version and an expectation:

```json
{
  "id": "1",
  "pin": {
    "kind": "pin",
    "name": "lodash",
    "version": "4.17.21",
    "integrity": "sha512-v2kDEe57lecTulaDIuNTPy3Ry4gLGJ6Z1O3vE1krgXZNrsQ+LFTGHVxVjcXPs17LhbZVGedAJv8XZ1tvj5FvSg==",
    "expected_integrity": "sha512-v2kDEe57lecTulaDIuNTPy3Ry4gLGJ6Z1O3vE1krgXZNrsQ+LFTGHVxVjcXPs17LhbZVGedAJv8XZ1tvj5FvSg==",
    "shasum": "679591c564c3bffaae8454cf0b3df370c3d6911c",
    "tarball": "https://registry.npmjs.org/lodash/-/lodash-4.17.21.tgz",
    "source": "registry.npmjs.org",
    "verdict": "MATCH"
  },
  "record_key": "pin|lodash|4.17.21|sha512-v2kDEe57..."
}
```

A `recheck` re-reads the same package version and compares it with the digest stored in the pin:

```json
{
  "id": "3",
  "recheck": {
    "kind": "recheck",
    "name": "lodash",
    "version": "4.17.21",
    "pin_id": "1",
    "pinned_integrity": "sha512-v2kDEe57...",
    "current_integrity": "sha512-v2kDEe57...",
    "outcome": "UNCHANGED",
    "source": "registry.npmjs.org"
  },
  "record_key": "recheck|1|3"
}
```

| Method | Question it answers | Outcomes |
| --- | --- | --- |
| `pin(name, version, expected_integrity)` | Does the registry publish the digest my build expects? | `MATCH` or `MISMATCH` |
| `recheck(record_id)` | Is the digest still the one that was pinned? | `UNCHANGED`, `CHANGED` or `GONE` |

## Why a version number is not a proof

A lockfile entry such as `lodash@4.17.21` is a name. It says which row of a registry to read, not which bytes arrive. Integrity checking solves this inside the toolchain: npm stores a `sha512` digest next to every version and refuses a tarball that does not hash to it. What the toolchain cannot do is hand a counterparty a proof that the digest it trusts was the published one at a given moment.

That gap matters whenever an on chain artifact depends on off chain code: a bounty that funds a package, a registry that records which versions a project approved, an audit that has to show years later which bytes were signed off. In all three cases the useful statement is not "we used version 4.17.21", it is "the registry reported this digest on this day, and here is a record that validators agreed on".

The second method is the one that ages well. Pinning is a snapshot of an assumption. `recheck` turns that assumption into a claim that can be tested later, and the answer `CHANGED` is exactly the event a dependency policy wants to know about.

## Consensus design

There is no language model in this contract. Every stored value is a string from one HTTP response, or a comparison between two strings, so the only non deterministic step is the fetch.

Both write methods run inside `gl.vm.run_nondet`. The leader fetches the registry, extracts the digest, compares, and returns a JSON object. The validator fetches the registry itself, repeats the whole computation, and accepts only on full equality:

```python
def validator_fn(leaders_res) -> bool:
    if not isinstance(leaders_res, gl.vm.Return):
        return False
    try:
        proposed = json.loads(leaders_res.calldata)
        checked = json.loads(leader_fn())
    except Exception:
        return False
    if not isinstance(proposed, dict):
        return False
    return proposed == checked
```

Every field is inside that comparison: the digest, the expectation, the shasum, the tarball address, the verdict, the source name. No field is decided by the leader alone, which was the failure mode in an earlier project of mine and the reason it was rejected.

`recheck` adds a dependency on state, so it needs one extra sentence. The pinned digest is read from storage before the non deterministic block runs. Both the leader and the validator then compare the registry against that stored value, and both close over the same value, so the state read is not a leader privilege. The comparison still covers every field of the new record.

Five paths revert instead of writing: a registry answering with an error status, an answer that is not JSON, an answer for a different name or version, a version without a usable digest, and a malformed expectation from the caller. A pin is never written for a package that could not be read, and `GONE` is only recorded for a pin that exists, never for a fresh lookup.

## Live runs on Studionet

Chain `61999`, contract [`0x40FC264ddBcce7636C91396f5a9E84f0a72282AA`](https://explorer-studio.genlayer.com/address/0x40FC264ddBcce7636C91396f5a9E84f0a72282AA), deployer `0x264465Ee4bCe6E6ba6be6c976dE8CfccA2148B09`. Every call used 0 GEN in execution mode `Normal (Full Consensus)`.

| Step | Transaction | Consensus | Result |
| --- | --- | --- | --- |
| Deploy | [`0x6f8b82d9...3b80be57a`](https://explorer-studio.genlayer.com/tx/0x6f8b82d9ba5b4978a3be5683a63df8426d82f6e030c0b9e0e272fad3b80be57a) | Finalized, rotation 0, validators agree | contract created |
| `pin` lodash 4.17.21, real digest | [`0x44fbab7b...dbe8994153d`](https://explorer-studio.genlayer.com/tx/0x44fbab7b81c14e980553088a06362de31a3fff2c9d580c9c6bbb2dbe8994153d) | Finalized, rotation 0 | record `1`, `MATCH` |
| `pin` lodash 4.17.21, digest with one character changed | [`0x382acacc...56caf550ee5`](https://explorer-studio.genlayer.com/tx/0x382acacc739c62638c2326ac71f9fabe0c8a4b73a8e0baa8776f556caf550ee5) | Finalized, rotation 0 | record `2`, `MISMATCH` |
| `recheck` record 1 | [`0x2a58ee95...11335ceec`](https://explorer-studio.genlayer.com/tx/0x2a58ee9528a2730e97a1994dc4067f6c88ac012cf021af9a6881bc011335ceec) | Finalized, rotation 0 | record `3`, `UNCHANGED` |
| `pin` @babel/core 7.24.0, scoped name | [`0x36377ac7...899697414c`](https://explorer-studio.genlayer.com/tx/0x36377ac7f71571aefe93de553c681b41a07773236b3eb2f5af7ad1789697414c) | Finalized, rotation 0 | record `4`, `MATCH` |

Two of these are worth reading side by side. In record `1` the caller's expectation equals the published digest, and the contract says `MATCH`. In record `2` the caller's expectation differs by one character, `e57` against `e58`, and the contract says `MISMATCH` while still storing what the registry actually publishes. The verdict never rewrites the evidence.

The fourth call pins `@babel/core`, which exercises the scoped name path, where the registry expects the scope and package separated by an encoded slash.

## Deploy and call

1. In [Studio](https://studio.genlayer.com), paste `contracts/package_pin_witness.py` and deploy with `Normal (Full Consensus)`.
2. Call `pin` with `lodash`, `4.17.21`, and the digest shown in the record above. It returns `1` after roughly 20 to 60 seconds.
3. Call `recheck` with `1`. It returns `2` and stores `UNCHANGED`.
4. Read `get_record("1")`, `count()`, or `get_key(0)`.

Arguments:

| Argument | Rule |
| --- | --- |
| `name` | Lowercase npm name, or `@scope/name`. Uppercase, leading dot, leading underscore and spaces are rejected |
| `version` | Exact version such as `4.17.21`. Ranges, tags and `latest` are rejected |
| `expected_integrity` | `sha512-` followed by 88 base64 characters, or `sha1-` followed by 28. Anything else is rejected before any fetch |

Only exact versions are accepted, because a range is a question about a moveable target and a pin is a statement about a fixed one.

## Tests

```
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest tests/direct -q
```

22 direct mode tests, all passing on the code that is deployed. They cover the matching pin, the mismatching pin, the same version pinned against two different expectations, duplicate rejection, the scoped name path, four failure paths, eight input validations, `UNCHANGED`, `CHANGED` and `GONE`, repeated rechecks, rejected recheck targets, the three views, and five validator rejections including a flipped verdict and a flipped recheck outcome.

`CHANGED` and `GONE` are exercised in direct mode only. A live registry does not change a published digest and does not drop a version on demand, so those two outcomes cannot be produced honestly against the real registry and are not claimed as live results.

Direct mode replaces the registry with a mock payload. It proves the contract logic and the validator rule, not that five validators agree. The live table above is the evidence for the network side.

## What this does not prove

- The contract stores what the registry says. It does not download the tarball and hash the bytes, so it proves agreement on a published claim, not that any local file matches it.
- One authority is trusted. If the registry serves a wrong digest to all validators, the record preserves the wrong digest faithfully. Comparing against a second registry or a mirror would be the natural next step and is not implemented.
- Immutability of npm versions is a policy, not a law. Unpublishing and republishing exist within limits, and registry entries have been compromised before. That is the reason `recheck` exists, not a guarantee that it will catch everything.
- The stored `shasum` is SHA-1 and is kept only for compatibility. Decisions use `integrity`, which is SHA-512. SHA-1 is not treated as good enough to decide anything.
- No signature or provenance attestation is checked. The registry's claim is accepted as the registry's claim.
- No dependency graph. Pinning a package says nothing about what that package depends on, so a transitive dependency is invisible here.
- It is not a policy engine. The contract records facts; whether `CHANGED` should block a deployment is a decision for the caller.

More detail, including what the consensus rule cannot catch, is in [docs/CONSENSUS.md](docs/CONSENSUS.md).

## Layout

```
contracts/package_pin_witness.py   the contract, one file, only json imported
tests/direct/                      22 direct mode tests
docs/CONSENSUS.md                  consensus rule, threat table, and its limits
requirements-dev.txt               pinned test toolchain
```

## Data

The source is the public npm registry at `registry.npmjs.org`, read at `/<name>/<version>`, with scoped names encoded as `%40scope%2Fname`. The fields used are `name`, `version`, and `dist` containing `integrity`, `shasum` and `tarball`. The registry is free to read and needs no key.

MIT licensed.
