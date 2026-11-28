import json

CONTRACT = "contracts/package_pin_witness.py"
REGISTRY_PATTERN = r".*registry\.npmjs\.org.*"

LODASH = "lodash"
VERSION = "4.17.21"
GOOD = "sha512-v2kDEe57lecTulaDIuNTPy3Ry4gLGJ6Z1O3vE1krgXZNrsQ+LFTGHVxVjcXPs17LhbZVGedAJv8XZ1tvj5FvSg=="
OTHER = GOOD.replace("v2kDEe57", "v2kDEe58")
SHASUM = "679591c564c3bffaae8454cf0b3df370c3d6911c"
TARBALL = "https://registry.npmjs.org/lodash/-/lodash-4.17.21.tgz"


def registry_payload(name=LODASH, version=VERSION, integrity=GOOD):
    return {
        "name": name,
        "version": version,
        "dist": {"integrity": integrity, "shasum": SHASUM, "tarball": TARBALL},
    }


def install(direct_vm, payload=None, status=200):
    direct_vm.clear_mocks()
    direct_vm.mock_web(
        REGISTRY_PATTERN,
        {"method": "GET", "status": status, "body": json.dumps(payload or registry_payload())},
    )


def test_pin_matches_the_published_digest(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm)
    record_id = contract.pin(LODASH, VERSION, GOOD)
    assert record_id == "1"

    pin = json.loads(contract.get_record("1"))["pin"]
    assert pin["integrity"] == GOOD
    assert pin["expected_integrity"] == GOOD
    assert pin["verdict"] == "MATCH"
    assert pin["shasum"] == SHASUM
    assert pin["tarball"] == TARBALL
    assert pin["source"] == "registry.npmjs.org"


def test_pin_reports_a_mismatch(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm)
    contract.pin(LODASH, VERSION, OTHER)

    pin = json.loads(contract.get_record("1"))["pin"]
    assert pin["integrity"] == GOOD
    assert pin["expected_integrity"] == OTHER
    assert pin["verdict"] == "MISMATCH"


def test_same_version_can_be_pinned_against_another_expectation(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm)
    contract.pin(LODASH, VERSION, GOOD)
    contract.pin(LODASH, VERSION, OTHER)

    first = json.loads(contract.get_record("1"))["pin"]
    second = json.loads(contract.get_record("2"))["pin"]
    assert first["integrity"] == second["integrity"] == GOOD
    assert first["verdict"] == "MATCH"
    assert second["verdict"] == "MISMATCH"
    assert contract.count() == 2


def test_duplicate_pin_is_rejected(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm)
    contract.pin(LODASH, VERSION, GOOD)
    with direct_vm.expect_revert("already pinned"):
        contract.pin(LODASH, VERSION, GOOD)


def test_scoped_name_is_accepted(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    scoped = "@babel/core"
    install(direct_vm, registry_payload(name=scoped, version="7.24.0"))
    contract.pin(scoped, "7.24.0", GOOD)

    record = json.loads(contract.get_record("1"))
    assert record["pin"]["name"] == scoped
    assert record["record_key"].startswith("pin|@babel/core|7.24.0|")


def test_missing_version_reverts(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm, {"error": "version not found"}, status=404)
    with direct_vm.expect_revert("status 404"):
        contract.pin(LODASH, "9.9.9", GOOD)
    assert contract.count() == 0


def test_registry_answering_another_package_reverts(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm, registry_payload(name="left-pad"))
    with direct_vm.expect_revert("different package"):
        contract.pin(LODASH, VERSION, GOOD)
    assert contract.count() == 0


def test_registry_without_integrity_reverts(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    payload = registry_payload()
    payload["dist"].pop("integrity")
    install(direct_vm, payload)
    with direct_vm.expect_revert("no usable integrity"):
        contract.pin(LODASH, VERSION, GOOD)
    assert contract.count() == 0


def test_input_validation(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm)

    with direct_vm.expect_revert("valid npm package name"):
        contract.pin("Lodash", VERSION, GOOD)
    with direct_vm.expect_revert("valid npm package name"):
        contract.pin(".hidden", VERSION, GOOD)
    with direct_vm.expect_revert("valid npm package name"):
        contract.pin("@scope", VERSION, GOOD)
    with direct_vm.expect_revert("valid npm package name"):
        contract.pin("bad name", VERSION, GOOD)
    with direct_vm.expect_revert("version must look like"):
        contract.pin(LODASH, "latest", GOOD)
    with direct_vm.expect_revert("version must look like"):
        contract.pin(LODASH, "4", GOOD)
    with direct_vm.expect_revert("expected_integrity"):
        contract.pin(LODASH, VERSION, "sha512-tooshort")
    with direct_vm.expect_revert("expected_integrity"):
        contract.pin(LODASH, VERSION, "md5-" + GOOD[7:])


def test_recheck_reports_unchanged(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm)
    contract.pin(LODASH, VERSION, GOOD)

    check_id = contract.recheck("1")
    assert check_id == "2"

    record = json.loads(contract.get_record("2"))
    check = record["recheck"]
    assert check["outcome"] == "UNCHANGED"
    assert check["pinned_integrity"] == GOOD
    assert check["current_integrity"] == GOOD
    assert check["pin_id"] == "1"
    assert contract.count() == 2


def test_recheck_reports_changed(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm)
    contract.pin(LODASH, VERSION, GOOD)

    install(direct_vm, registry_payload(integrity=OTHER))
    contract.recheck("1")

    check = json.loads(contract.get_record("2"))["recheck"]
    assert check["outcome"] == "CHANGED"
    assert check["pinned_integrity"] == GOOD
    assert check["current_integrity"] == OTHER


def test_recheck_reports_gone(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm)
    contract.pin(LODASH, VERSION, GOOD)

    install(direct_vm, {"error": "version not found"}, status=404)
    contract.recheck("1")

    check = json.loads(contract.get_record("2"))["recheck"]
    assert check["outcome"] == "GONE"
    assert check["current_integrity"] == ""
    assert check["pinned_integrity"] == GOOD


def test_recheck_twice_is_allowed(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm)
    contract.pin(LODASH, VERSION, GOOD)
    contract.recheck("1")

    install(direct_vm, registry_payload(integrity=OTHER))
    contract.recheck("1")

    first = json.loads(contract.get_record("2"))["recheck"]
    second = json.loads(contract.get_record("3"))["recheck"]
    assert first["outcome"] == "UNCHANGED"
    assert second["outcome"] == "CHANGED"
    assert contract.count() == 3


def test_recheck_rejects_bad_targets(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm)
    contract.pin(LODASH, VERSION, GOOD)
    contract.recheck("1")

    with direct_vm.expect_revert("record id must be a number"):
        contract.recheck("abc")
    with direct_vm.expect_revert("unknown record"):
        contract.recheck("9")
    with direct_vm.expect_revert("not a pin"):
        contract.recheck("2")


def test_index_and_count(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm)
    contract.pin(LODASH, VERSION, GOOD)

    assert contract.count() == 1
    assert contract.get_key(0).startswith("pin|lodash|4.17.21|sha512-")
    assert contract.get_key(5) == ""
    assert contract.get_record("9") == "{}"
    assert contract.get_record("x") == "{}"


def test_validator_accepts_a_genuine_pin(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm)
    contract.pin(LODASH, VERSION, GOOD)
    assert direct_vm.run_validator() is True


def test_validator_rejects_a_tampered_digest(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm)
    contract.pin(LODASH, VERSION, OTHER)
    genuine = json.loads(contract.get_record("1"))["pin"]

    forged = dict(genuine)
    forged["integrity"] = OTHER
    forged["verdict"] = "MATCH"
    assert direct_vm.run_validator(leader_result=json.dumps(forged, sort_keys=True)) is False


def test_validator_rejects_a_flipped_verdict(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm)
    contract.pin(LODASH, VERSION, OTHER)
    genuine = json.loads(contract.get_record("1"))["pin"]

    forged = dict(genuine)
    forged["verdict"] = "MATCH"
    assert direct_vm.run_validator(leader_result=json.dumps(forged, sort_keys=True)) is False


def test_validator_rejects_a_changed_source(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm)
    contract.pin(LODASH, VERSION, GOOD)
    genuine = json.loads(contract.get_record("1"))["pin"]

    forged = dict(genuine)
    forged["source"] = "another-registry.example"
    assert direct_vm.run_validator(leader_result=json.dumps(forged, sort_keys=True)) is False


def test_validator_accepts_a_genuine_recheck(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm)
    contract.pin(LODASH, VERSION, GOOD)

    install(direct_vm, registry_payload(integrity=OTHER))
    contract.recheck("1")
    assert direct_vm.run_validator() is True


def test_validator_rejects_a_flipped_recheck(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm)
    contract.pin(LODASH, VERSION, GOOD)

    install(direct_vm, registry_payload(integrity=OTHER))
    contract.recheck("1")
    genuine = json.loads(contract.get_record("2"))["recheck"]

    forged = dict(genuine)
    forged["outcome"] = "UNCHANGED"
    forged["current_integrity"] = GOOD
    assert direct_vm.run_validator(leader_result=json.dumps(forged, sort_keys=True)) is False


def test_validator_rejects_leader_error(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm)
    contract.pin(LODASH, VERSION, GOOD)
    assert direct_vm.run_validator(leader_error=RuntimeError("registry unavailable")) is False
