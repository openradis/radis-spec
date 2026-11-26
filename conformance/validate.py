#!/usr/bin/env python3
"""Static-artifact integrity check for conformance/.

Everything in this directory is data that other people's tooling reads, in
languages this repository does not build. Nothing but this script checks
that the data is internally consistent: JSON Schema validation catches a
malformed case, but not a duplicated id across two suites, a scenario whose
file name and id have drifted apart, a vendor-only field appearing in a
core suite, or a published artifact-set digest that no longer matches the
artifacts.

Checks, in order:

1. Every schema in schema/ and behavior/schema.json is itself a valid
   JSON Schema (draft 2020-12).
2. Every suite file validates against its schema, and every behavioral
   scenario validates against behavior/schema.json.
3. Case and scenario ids are unique across every file in this directory.
4. Each id carries its suite's prefix (cc-, cg-, vendor-, pg-, bhv-).
5. Each behavioral scenario's file name equals its id plus ".json".
6. "compat" and "compat_check" appear only in the vendor emission suite (also enforced by
   schema/emission-suite.schema.json; kept here so the rule survives a
   schema edit, and so the failure names the case).
7. Every current literal "sha256:<64 hex>" artifact-set digest published in
   conformance/README.md, spec/delivery-profile.md before its historical
   Changes section, or radis-check's machine-readable report constant matches
   the digest recomputed from the artifacts now on disk, per spec §8.5.
8. The behavioral README index lists every scenario exactly once with its
   actual required/optional classification.

Requires: Python 3 and jsonschema. Exits 0 when everything holds, 1 with a
list of findings otherwise.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

try:
    import jsonschema
except ImportError:  # pragma: no cover - environment problem, not a finding
    sys.exit("conformance/validate.py needs jsonschema: python3 -m pip install jsonschema")

CONFORMANCE = Path(__file__).resolve().parent
REPO = CONFORMANCE.parent

# suite file -> schema file, both relative to conformance/.
SUITE_SCHEMAS = {
    "emission-cache-control.json": "schema/emission-suite.schema.json",
    "emission-cache-groups.json": "schema/emission-suite.schema.json",
    "emission-vendor.json": "schema/emission-suite.schema.json",
    "parsing-groups.json": "schema/parsing-suite.schema.json",
}

# The "suite" value each file must declare -> the id prefix its cases use.
ID_PREFIXES = {
    "emission-cache-control": "cc-",
    "emission-cache-groups": "cg-",
    "emission-vendor": "vendor-",
    "parsing-groups": "pg-",
}

VENDOR_SUITE = "emission-vendor"
BEHAVIOR_PREFIX = "bhv-"

# Current published facts. An intentional suite change updates these in the
# same reviewed change as the public prose; accidental drift fails CI.
EXPECTED_STATIC_CASES = 83
EXPECTED_BEHAVIORAL_SCENARIOS = 24
EXPECTED_UNIQUE_IDS = 107

# Documents that may publish an artifact-set digest (spec §8.5).
DIGEST_DOCUMENTS = [
    CONFORMANCE / "README.md",
    REPO / "spec" / "delivery-profile.md",
]
# The checker publishes the identity it compares its embedded bytes with. Its
# source is part of the integration tree, not of the standalone specification
# repository, so it is required wherever it exists.
CHECKER_SOURCE = REPO / "tools" / "radis-check" / "src"
if CHECKER_SOURCE.is_dir():
    DIGEST_DOCUMENTS.append(CHECKER_SOURCE / "lib.rs")
DIGEST_LITERAL = re.compile(r"sha256:[0-9a-f]{64}")


def load_json(path: Path, findings: list[str]):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        findings.append(f"{rel(path)}: unreadable or invalid JSON: {error}")
        return None


def rel(path: Path) -> str:
    try:
        return str(path.relative_to(REPO))
    except ValueError:
        return str(path)


def artifact_set_digest() -> str:
    """The spec §8.5 digest of the canonical artifact set, recomputed.

    parsing-groups.json plus every behavior/bhv-*.json, sorted byte-wise by
    conformance/-relative path; for each, hash the path's UTF-8 bytes, one
    0x0A, the file's raw bytes, and one more 0x0A.
    """
    artifacts = ["parsing-groups.json"] + [
        f"behavior/{path.name}" for path in (CONFORMANCE / "behavior").glob("bhv-*.json")
    ]
    digest = hashlib.sha256()
    for name in sorted(artifacts, key=lambda value: value.encode("utf-8")):
        digest.update(name.encode("utf-8"))
        digest.update(b"\n")
        digest.update((CONFORMANCE / name).read_bytes())
        digest.update(b"\n")
    return f"sha256:{digest.hexdigest()}"


def check_schemas(findings: list[str]) -> dict[str, dict]:
    """Every schema file is itself a valid draft 2020-12 schema."""
    schemas: dict[str, dict] = {}
    paths = sorted((CONFORMANCE / "schema").glob("*.json")) + [
        CONFORMANCE / "behavior" / "schema.json"
    ]
    for path in paths:
        schema = load_json(path, findings)
        if schema is None:
            continue
        try:
            jsonschema.Draft202012Validator.check_schema(schema)
        except jsonschema.SchemaError as error:
            findings.append(f"{rel(path)}: not a valid JSON Schema: {error.message}")
            continue
        schemas[str(path.relative_to(CONFORMANCE))] = schema
    return schemas


def check_suites(schemas: dict[str, dict], ids: dict[str, str], findings: list[str]) -> int:
    cases_seen = 0
    for file_name, schema_name in sorted(SUITE_SCHEMAS.items()):
        path = CONFORMANCE / file_name
        document = load_json(path, findings)
        schema = schemas.get(schema_name)
        if document is None or schema is None:
            findings.append(f"{rel(path)}: cannot validate (missing document or schema)")
            continue

        for error in jsonschema.Draft202012Validator(schema).iter_errors(document):
            location = "/".join(str(part) for part in error.absolute_path) or "<root>"
            findings.append(f"{rel(path)}: schema violation at {location}: {error.message}")

        suite = document.get("suite")
        prefix = ID_PREFIXES.get(suite)
        if prefix is None:
            findings.append(f"{rel(path)}: unknown suite name {suite!r}")
            continue

        for case in document.get("cases", []):
            case_id = case.get("id")
            if not isinstance(case_id, str):
                continue
            cases_seen += 1
            if not case_id.startswith(prefix):
                findings.append(
                    f"{rel(path)}: case id {case_id!r} does not carry its suite prefix {prefix!r}"
                )
            record_id(case_id, rel(path), ids, findings)
            vendor_keys = {"compat", "compat_check"}.intersection(case)
            if vendor_keys and suite != VENDOR_SUITE:
                findings.append(
                    f"{rel(path)}: case {case_id!r} carries {sorted(vendor_keys)!r}, which belongs only to "
                    f"the {VENDOR_SUITE} suite"
                )
    return cases_seen


def check_behavior(schemas: dict[str, dict], ids: dict[str, str], findings: list[str]) -> tuple[int, int, int]:
    schema = schemas.get("behavior/schema.json")
    directory = CONFORMANCE / "behavior"
    scenarios = sorted(directory.glob("*.json"))
    counted = required = steps = 0
    index_path = directory / "README.md"
    try:
        rows = re.findall(r"^\| `(bhv-[^`]+)` \| (yes|no) \|", index_path.read_text(), re.M)
    except OSError as error:
        findings.append(f"{rel(index_path)}: cannot read scenario index: {error}")
        rows = []
    index = dict(rows)
    if len(rows) != len(index):
        findings.append(f"{rel(index_path)}: duplicate scenario in index")
    for path in scenarios:
        if path.name == "schema.json":
            continue
        if not path.name.startswith(BEHAVIOR_PREFIX):
            findings.append(
                f"{rel(path)}: a scenario file must be named {BEHAVIOR_PREFIX}<id>.json"
            )
            continue
        document = load_json(path, findings)
        if document is None or schema is None:
            findings.append(f"{rel(path)}: cannot validate (missing document or schema)")
            continue
        counted += 1
        required += int(document.get("required") is True)
        if isinstance(document.get("steps"), list):
            steps += len(document["steps"])
        for error in jsonschema.Draft202012Validator(schema).iter_errors(document):
            location = "/".join(str(part) for part in error.absolute_path) or "<root>"
            findings.append(f"{rel(path)}: schema violation at {location}: {error.message}")

        scenario_id = document.get("id")
        if not isinstance(scenario_id, str):
            continue
        if scenario_id != path.stem:
            findings.append(
                f"{rel(path)}: id {scenario_id!r} does not match the file name {path.stem!r}"
            )
        record_id(scenario_id, rel(path), ids, findings)
        expected = "yes" if document.get("required") else "no"
        actual = index.pop(scenario_id, None)
        if actual != expected:
            findings.append(
                f"{rel(index_path)}: {scenario_id} required column is {actual!r}; expected {expected!r}"
            )
    if index:
        findings.append(f"{rel(index_path)}: unknown scenario ids: {sorted(index)}")
    return counted, required, steps


def record_id(identifier: str, where: str, ids: dict[str, str], findings: list[str]) -> None:
    if identifier in ids:
        findings.append(
            f"{where}: id {identifier!r} is already used by {ids[identifier]} — "
            "ids must be unique across every file in conformance/"
        )
        return
    ids[identifier] = where


def check_digests(findings: list[str]) -> str:
    current = artifact_set_digest()
    # Each listed document must keep publishing the identity: a deleted file
    # or a digest moved elsewhere must not turn this check into a no-op.
    # Every radis-check source file is scanned too, so relocating the
    # shipped constant out of lib.rs cannot hide a stale value.
    scanned = DIGEST_DOCUMENTS + sorted(
        path
        for path in (REPO / "tools" / "radis-check" / "src").rglob("*.rs")
        if path not in DIGEST_DOCUMENTS
    )
    for path in scanned:
        if not path.exists():
            findings.append(f"{rel(path)}: expected to publish the artifact-set digest, but is missing")
            continue
        source = path.read_text(encoding="utf-8")
        if path == REPO / "spec" / "delivery-profile.md":
            # The Changes section records prior immutable artifact identifiers.
            # Rewriting those to today's digest would falsify release history.
            source = source.split("\n## Changes\n", 1)[0]
        literals = DIGEST_LITERAL.findall(source)
        if path in DIGEST_DOCUMENTS and not literals:
            findings.append(
                f"{rel(path)}: publishes no artifact-set digest; expected {current} (spec §8.5)"
            )
        for published in literals:
            if published != current:
                findings.append(
                    f"{rel(path)}: published artifact-set digest {published} is stale; "
                    f"the artifacts on disk hash to {current} (spec §8.5)"
                )
    return current


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate the canonical conformance artifacts.")
    parser.add_argument("--spec-readme", action="store_true", help="check the standalone specification README against these bytes")
    args = parser.parse_args()
    findings: list[str] = []
    ids: dict[str, str] = {}

    schemas = check_schemas(findings)
    cases = check_suites(schemas, ids, findings)
    scenarios, required, steps = check_behavior(schemas, ids, findings)
    digest = check_digests(findings)

    if args.spec_readme:
        path = REPO / "README.md"
        text = path.read_text(encoding="utf-8")
        start, end = "<!-- current-artifact -->", "<!-- end-current-artifact -->"
        expected = (
            f"`{digest}` {cases} static cases, {scenarios} behavioral scenarios, {steps} steps "
            f"and {len(ids)} unique identifiers. {required} required scenarios and "
            f"{scenarios - required} optional capability scenarios."
        )
        published = text.partition(start)[2].partition(end)[0]
        if text.count(start) != 1 or text.count(end) != 1 or " ".join(published.split()) != expected:
            findings.append(f"README.md: current artifact summary must match the files on disk: {expected}")

    if cases != EXPECTED_STATIC_CASES:
        findings.append(
            f"static case count drifted: expected {EXPECTED_STATIC_CASES}, found {cases}"
        )
    if scenarios != EXPECTED_BEHAVIORAL_SCENARIOS:
        findings.append(
            "behavioral scenario count drifted: "
            f"expected {EXPECTED_BEHAVIORAL_SCENARIOS}, found {scenarios}"
        )
    if len(ids) != EXPECTED_UNIQUE_IDS:
        findings.append(
            f"unique id count drifted: expected {EXPECTED_UNIQUE_IDS}, found {len(ids)}"
        )

    if findings:
        print(f"conformance/validate.py: {len(findings)} finding(s)", file=sys.stderr)
        for finding in findings:
            print(f"  - {finding}", file=sys.stderr)
        return 1

    print(
        f"conformance/validate.py: OK — {cases} static cases, {scenarios} behavioral "
        f"scenarios, {steps} steps, {len(ids)} unique ids, artifact set {digest}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
