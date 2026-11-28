# { "Depends": "py-genlayer:1jb45aa8ynh2a9c9xn3b7qqh8sm5q93hwfp7jqmwsfhh8jpz09h6" }
"""PackagePinWitness: pin a package version to the digest a registry publishes.

A version number is a name, not a proof. Two builds that ask for the same
version can end up with different bytes if a registry entry changes, and a
manifest that records only "lodash 4.17.21" cannot tell the difference.

This contract pins one name and version to the integrity digest that the npm
registry publishes for it, answers whether the caller's expectation matches, and
can be asked again later whether the registry still reports the same digest.
The second question is the useful one: it turns an assumption about immutable
packages into a record with a timestamp.

No language model is involved. Validators re-run every fetch and comparison
themselves and must reproduce the record exactly.
"""

from genlayer import *
import json

REGISTRY = "https://registry.npmjs.org/"
SOURCE = "registry.npmjs.org"
NAME_CHARS = "abcdefghijklmnopqrstuvwxyz0123456789-._"
VERSION_CHARS = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ.-+"
INTEGRITY_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/="
MAX_NAME_CHARS = 214
MAX_VERSION_CHARS = 64


def _is_segment(value: str) -> bool:
    if len(value) < 1:
        return False
    for ch in value:
        if ch not in NAME_CHARS:
            return False
    if value[0] == "." or value[0] == "_":
        return False
    if value == "." or value == "..":
        return False
    return True


def _is_name(value: str) -> bool:
    if len(value) < 1 or len(value) > MAX_NAME_CHARS:
        return False
    if value.startswith("@"):
        parts = value[1:].split("/")
        if len(parts) != 2:
            return False
        return _is_segment(parts[0]) and _is_segment(parts[1])
    return _is_segment(value)


def _is_version(value: str) -> bool:
    if len(value) < 3 or len(value) > MAX_VERSION_CHARS:
        return False
    for ch in value:
        if ch not in VERSION_CHARS:
            return False
    if value[0] not in "0123456789":
        return False
    if "." not in value:
        return False
    return True


def _is_integrity(value: str) -> bool:
    if value.startswith("sha512-"):
        body = value[7:]
        if len(body) != 88:
            return False
    elif value.startswith("sha1-"):
        body = value[5:]
        if len(body) != 28:
            return False
    else:
        return False
    for ch in body:
        if ch not in INTEGRITY_CHARS:
            return False
    if not body.endswith("="):
        return False
    return True


def _url(name: str, version: str) -> str:
    if name.startswith("@"):
        parts = name[1:].split("/")
        path = "%40" + parts[0] + "%2F" + parts[1]
    else:
        path = name
    return REGISTRY + path + "/" + version


def _dist(payload: dict, name: str, version: str) -> dict:
    if payload.get("name") != name or payload.get("version") != version:
        raise gl.vm.UserError("registry answered for a different package or version")
    dist = payload.get("dist")
    if not isinstance(dist, dict):
        raise gl.vm.UserError("registry answer has no dist block")
    integrity = dist.get("integrity")
    if not isinstance(integrity, str) or not _is_integrity(integrity):
        raise gl.vm.UserError("registry has no usable integrity digest for this version")
    shasum = dist.get("shasum")
    if not isinstance(shasum, str):
        shasum = ""
    tarball = dist.get("tarball")
    if not isinstance(tarball, str):
        tarball = ""
    return {"integrity": integrity, "shasum": shasum, "tarball": tarball}


class PackagePinWitness(gl.Contract):
    next_id: u256
    records: TreeMap[str, str]
    order: DynArray[str]

    def __init__(self):
        self.next_id = u256(1)

    @gl.public.write
    def pin(self, name: str, version: str, expected_integrity: str) -> str:
        if not _is_name(name):
            raise gl.vm.UserError("name is not a valid npm package name")
        if not _is_version(version):
            raise gl.vm.UserError("version must look like 4.17.21")
        if not _is_integrity(expected_integrity):
            raise gl.vm.UserError(
                "expected_integrity must look like sha512- followed by 88 base64 characters"
            )

        record_key = "pin|" + name + "|" + version + "|" + expected_integrity
        if self.records.get(record_key, "") != "":
            raise gl.vm.UserError("this package, version and expectation are already pinned")

        url = _url(name, version)

        def leader_fn() -> str:
            response = gl.nondet.web.get(url)
            if response.status != 200:
                raise gl.vm.UserError("registry answered with status " + str(response.status))
            try:
                payload = json.loads(response.body.decode("utf-8", "replace"))
            except Exception:
                raise gl.vm.UserError("registry answer is not valid JSON")
            if not isinstance(payload, dict):
                raise gl.vm.UserError("registry answer is not a JSON object")

            dist = _dist(payload, name, version)
            if dist["integrity"] == expected_integrity:
                verdict = "MATCH"
            else:
                verdict = "MISMATCH"

            return json.dumps(
                {
                    "kind": "pin",
                    "name": name,
                    "version": version,
                    "integrity": dist["integrity"],
                    "shasum": dist["shasum"],
                    "tarball": dist["tarball"],
                    "expected_integrity": expected_integrity,
                    "verdict": verdict,
                    "source": SOURCE,
                },
                sort_keys=True,
            )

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

        result = json.loads(gl.vm.run_nondet(leader_fn, validator_fn))

        record_id = str(int(self.next_id))
        record = {"id": record_id, "record_key": record_key, "pin": result}
        self.records[record_key] = json.dumps(record, sort_keys=True)
        self.order.append(record_key)
        self.next_id = u256(int(self.next_id) + 1)
        return record_id

    @gl.public.write
    def recheck(self, record_id: str) -> str:
        position = self._position(record_id)
        pin_key = self.order[position]
        pin_record = json.loads(self.records[pin_key])
        pinned = pin_record.get("pin")
        if not isinstance(pinned, dict):
            raise gl.vm.UserError("this record is not a pin")

        name = pinned["name"]
        version = pinned["version"]
        pinned_integrity = pinned["integrity"]
        url = _url(name, version)

        def leader_fn() -> str:
            response = gl.nondet.web.get(url)
            if response.status == 404:
                return json.dumps(
                    {
                        "kind": "recheck",
                        "name": name,
                        "version": version,
                        "pin_id": record_id,
                        "pinned_integrity": pinned_integrity,
                        "current_integrity": "",
                        "outcome": "GONE",
                        "source": SOURCE,
                    },
                    sort_keys=True,
                )
            if response.status != 200:
                raise gl.vm.UserError("registry answered with status " + str(response.status))
            try:
                payload = json.loads(response.body.decode("utf-8", "replace"))
            except Exception:
                raise gl.vm.UserError("registry answer is not valid JSON")
            if not isinstance(payload, dict):
                raise gl.vm.UserError("registry answer is not a JSON object")

            dist = _dist(payload, name, version)
            if dist["integrity"] == pinned_integrity:
                outcome = "UNCHANGED"
            else:
                outcome = "CHANGED"

            return json.dumps(
                {
                    "kind": "recheck",
                    "name": name,
                    "version": version,
                    "pin_id": record_id,
                    "pinned_integrity": pinned_integrity,
                    "current_integrity": dist["integrity"],
                    "outcome": outcome,
                    "source": SOURCE,
                },
                sort_keys=True,
            )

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

        result = json.loads(gl.vm.run_nondet(leader_fn, validator_fn))

        record_key = "recheck|" + record_id + "|" + str(int(self.next_id))
        new_id = str(int(self.next_id))
        record = {"id": new_id, "record_key": record_key, "recheck": result}
        self.records[record_key] = json.dumps(record, sort_keys=True)
        self.order.append(record_key)
        self.next_id = u256(int(self.next_id) + 1)
        return new_id

    def _position(self, record_id: str) -> int:
        index = record_id.strip()
        if not index.isdigit():
            raise gl.vm.UserError("record id must be a number")
        position = int(index) - 1
        if position < 0 or position >= len(self.order):
            raise gl.vm.UserError("unknown record")
        return position

    @gl.public.view
    def get_record(self, record_id: str) -> str:
        index = record_id.strip()
        if not index.isdigit():
            return "{}"
        position = int(index) - 1
        if position < 0 or position >= len(self.order):
            return "{}"
        return self.records.get(self.order[position], "{}")

    @gl.public.view
    def count(self) -> u32:
        return len(self.order)

    @gl.public.view
    def get_key(self, position: int) -> str:
        if position < 0 or position >= len(self.order):
            return ""
        return self.order[position]
