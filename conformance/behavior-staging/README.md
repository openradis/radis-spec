# Staged behavioral scenarios

Scenarios in this directory are **written, schema-valid, and deliberately
not part of any conformance claim.**

`conformance/behavior/` is the canonical behavioral suite: every file in it
whose `required` field is `true` is part of the behavioral half that must
pass before a consumer may be described as "RADIS Consumer Profile 0.1"
(spec §8.4); the static parsing suite is the other half. This directory is
the waiting room. Nothing here is run by the reference runner — `tools/radis-check`'s
`build.rs` embeds `conformance/behavior/*.json` and nothing else — nothing
here changes any verdict, and nothing here may be cited as conformance
evidence.

The reason to keep them here rather than in a branch or an issue is that a
scenario is the most precise possible statement of what a rule means. A
gap that has an executable scenario attached is a gap somebody can close;
a gap described in prose gets re-litigated.

## What is here

Nothing today. Each future file's `rationale` must carry its own staging
note, so a reader who opens it without this README still learns it is not
canonical.

`bhv-15-valid-but-wrongly-typed-targeted-field`,
`bhv-16-compliance-floor-through-real-headers`,
`bhv-17-group-invalidation-does-not-cross-authorities` and
`bhv-18-repeated-cache-groups-lines-are-combined` were staged here and have
since been promoted to `../behavior/` (`required: true`) after passing
against the reference edge and failing against a null cache — see
`../behavior/README.md`'s scenario table. `bhv-17` became promotable when
spec §2 and §7.2 named RFC 9110 URI origin (scheme, host, normalized port)
as the exact namespace and the scenario's distinct-fill step proved the
runner preserved the two client-supplied authorities.

## DSL gaps found while writing these

These are limitations of the step language in
[`../behavior/README.md`](../behavior/README.md), not of any particular
runner.

### 1. Repeated response header field lines — CLOSED

`origin-program`'s `headers` used to be a JSON object mapping one field name
to exactly one value, so a response with **two** `Cache-Groups` lines could
not be programmed at all, and the behavioral half of spec §3.3.1 parsing
rule 8 (combine repeated lines per RFC 9110 §5.3, then parse once) had no
scenario.

That was a real hazard, not a formality: a consumer that reads only the
first line of a repeated `Cache-Group-Invalidation` acknowledges an
invalidation it did not perform. An earlier `radis-sync` implementation
used `HeaderMap::get`, returned one of two field lines, and answered `204`
without applying the complete event.
That defect was found by a hand-written raw-socket test, because this suite
could not express it.

Closed the way this note's "Preferred" option described: `origin-program`'s
`headers` values may now be *either* a string or an array of strings, each
array element emitted as its own field line, in order — see
[`../behavior/README.md`](../behavior/README.md)'s `origin-program` section
for the DSL reference, `crate::scenario::HeaderLines` in
`tools/radis-check` for the reader, and a raw-socket unit test in
`tools/radis-check/src/origin.rs` (`a_programmed_multi_valued_header_produces_one_field_line_per_element`)
proving the two lines actually land separately on the wire, append
semantics and all. Backward compatible, as planned: every scenario written
before this existed still uses a plain string per header and still
validates and parses unchanged.

`bhv-18-repeated-cache-groups-lines-are-combined` is the scenario this
unblocked, and it is canonical (`../behavior/`, `required: true`) — it
passed against the reference edge and failed against a null cache. The
static suites still cover what they always could: `pg-21` through `pg-23`
in `../parsing-groups.json` pin how the *combined* value must parse,
including the trailing-comma and leading-comma shapes that an empty field
line produces. `bhv-18` is what now covers the combining step itself,
which is where the bug actually lived.

### 2. Selecting the out-of-band invalidation scope — CLOSED

The earlier DSL could choose the authority for response-carried
invalidation (`bhv-17`), but could not express §5's explicit origin scope.
The current `invalidate` step supplies `origin`, `origin_header` or
`origin_lines` for `RADIS-Invalidation-Origin`, alongside the group field
and credential selection. These dedicated fields exercise valid, malformed
and repeated origin metadata; the step does not expose an arbitrary request
header map. See the [current schema](../behavior/schema.json).

Canonical `bhv-19` tests endpoint origin isolation; `bhv-20` through
`bhv-24` cover the remaining published §5 field and origin-normalization
cases. This closes the scope-selection blocker recorded here. Selecting
the endpoint's `Host` would not substitute for naming the content origin.

### 3. No way to assert on the request the consumer made upstream

Already recorded under "Planned, not present" in
[`../behavior/README.md`](../behavior/README.md) for conditional
validation; it turned up again here. Current `bhv-16` independently invalidates **all 32 members**, including every
interior position, and verifies a refetch plus a warm hit after each one. The
older description here of a first/last-only blind spot no longer applies.

The remaining gap is different: the DSL cannot assert the validators and
other request fields actually sent upstream. A conditional-validation scenario
needs request observation or an origin that varies its answer according to
those fields; merely counting requests cannot prove a correct `304` exchange.

## Adding to this directory

Same rules as `../behavior/`, plus two:

1. Set `"required": false`. A staged scenario must not be able to fail
   anybody's run if it is ever picked up by a runner pointed at this
   directory.
2. Begin the `rationale` with `STAGING` and say what promotion needs. A
   file that leaves this directory without that sentence being deleted has
   not been promoted; it has been moved.

Validate the same way the canonical suite is validated — the schema is the
canonical one, deliberately, so a staged scenario is promotable by `git mv`
and nothing else:

```sh
python3 - <<'PY'
import json, glob
from jsonschema import Draft202012Validator
v = Draft202012Validator(json.load(open("conformance/behavior/schema.json")))
for path in sorted(glob.glob("conformance/behavior-staging/bhv-*.json")):
    errs = list(v.iter_errors(json.load(open(path))))
    print("FAIL" if errs else "ok  ", path, errs[0].message if errs else "")
PY
```

**Ids are provisional while a file remains here.** Before promotion, make
an id unique across both directories and equal to its file name. Existing
canonical ids are stable; do not renumber them to make room for a staged
case.
