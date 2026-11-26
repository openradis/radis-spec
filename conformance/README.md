# Conformance vectors

This directory is the interoperability mechanism for the RADIS delivery
profile (`spec/delivery-profile.md`). It contains language-neutral JSON
fixtures that pin the exact wire output the profile's normative emission
rules produce, and the exact parsing behavior — including required
failures — its consumer-side rules require. An implementation in any
language, not just Rust, can load these files and assert against them
without depending on this project's types.

## Files

| File | Suite | Covers |
| --- | --- | --- |
| `emission-cache-control.json` | `emission-cache-control` | `Cache-Control` and `CDN-Cache-Control` emission (spec §3.1, §3.2) |
| `emission-cache-groups.json` | `emission-cache-groups` | `Cache-Groups` and `Cache-Group-Invalidation` emission (spec §3.3.1, §3.3.2) |
| `emission-vendor.json` | `emission-vendor` | Vendor compatibility header emission — Cloudflare `Cache-Tag`, Fastly `Surrogate-Key`, Varnish `xkey` (spec §3.3.5) |
| `parsing-groups.json` | `parsing-groups` | `Cache-Groups` / `Cache-Group-Invalidation` parsing, including required error cases (spec §3.3.1) |

[`behavior/`](behavior/) holds a second, differently-shaped suite: one file
per *scenario*, driving a running cache through a sequence of requests,
invalidations and origin failures. See
[Behavioral conformance](#behavioral-conformance) below.

The static suites pin, besides the ordinary happy paths: the §3.3.4
compliance floor at exactly its 32-by-32 boundary (`cg-10`, `cg-12`,
`pg-19`); the empty string as a non-group (`pg-17`,
`pg-18`); parameters on a member being ignored when well-formed and fatal
when not (`pg-13`–`pg-16`); the combined form of repeated field lines
(`pg-21`–`pg-23`); and the byte-level boundaries of `sf-string` — invalid
escapes, control characters, DEL, non-ASCII, and every other Structured
Fields type appearing where a String is required (`pg-24`–`pg-36`); plus
RFC 9651's complete parameter bare-item grammar and malformed Byte Sequence,
Display String, and Date values (`pg-14`, `pg-37`–`pg-45`).

Targeted-policy cases also require `must-revalidate` to survive a browser/CDN
split (`cc-12`, `cc-16`) and preserve an explicit private-to-CDN storage
override when the two TTLs are equal (`cc-15`). The public equal-TTL control
(`cc-04`) still omits the redundant targeted field. These exercise §3.2's
October 1 amendment; earlier producer-vector results do not cover that change.

Each file is a JSON object with `suite` (name), `spec` (a citation string),
and `cases` (an array). Emission cases have `id`, `name`, `policy`,
optionally `compat` (vendor suite only), and `expect`. Parsing cases have
`id`, `name`, `header`, and either `expect_groups` or `expect_error: true`.
The complete shape, field by field, is defined normatively in
[the spec's Appendix A](../spec/delivery-profile.md#appendix-a-the-json-policy-shape-used-by-conformance-vectors)
— this file describes what the vectors are for, not their schema in detail.

Every case's `id` is a stable, kebab-case, suite-prefixed key (e.g.
`cc-01-public-no-ttls`, `pg-09-unquoted-token-where-sf-string-is-required`)
that is unique across every suite in this directory. Use `id` as the key
when reporting a failing case in tooling or CI output; `name` remains a
human-readable label and is not guaranteed to stay byte-for-byte stable
across revisions the way `id` is.

## Schema

[`schema/`](schema/) contains three JSON Schema (draft 2020-12) files. Two
formalize the vector/case shapes described above and in the spec's
Appendix A:

- [`schema/emission-suite.schema.json`](schema/emission-suite.schema.json)
  — `emission-cache-control.json`, `emission-cache-groups.json`, and
  `emission-vendor.json` all validate against this one schema (they share
  an identical case shape; only the `suite` value and which cases use
  `compat` differ).
- [`schema/parsing-suite.schema.json`](schema/parsing-suite.schema.json)
  — `parsing-groups.json` validates against this one.

[`validate.py`](validate.py) is the integrity check over all of it —
stdlib plus `jsonschema`, run by CI and by anyone editing these files:

```console
python3 -m pip install jsonschema
python3 conformance/validate.py
```

It validates every suite and every scenario against its schema, and then
checks what a schema cannot see across files: that case and scenario ids are
unique across the whole directory, that each carries its suite's prefix
(`cc-`, `cg-`, `vendor-`, `pg-`, `bhv-`), that every behavioral scenario's
file name equals its id, that `compat` appears only in the vendor emission
suite, and that every artifact-set digest published in this README or in
`spec/delivery-profile.md` still matches the artifacts on disk (spec §8.5).

A third schema,
[`schema/composite-report.schema.json`](schema/composite-report.schema.json),
shapes a different kind of document: not a vector file, but the
self-attested evidence document that composes the static and behavioral
suites into a "RADIS Consumer Profile 0.1" claim. See
["Claiming Consumer Profile 0.1"](#claiming-consumer-profile-01) below.

The three vector/case schemas are self-contained (no `$ref` across files) so a non-Rust
implementation can load one schema file and one vector file and validate
with whatever JSON Schema library its language has, without needing to
resolve anything else from this repository. They are a machine-checkable
restatement of Appendix A, not a separate source of truth — if a schema and
Appendix A's prose ever disagree, that is a bug in the schema.

Each of the three schemas' `$id` is the URL it is published at
(`raw.githubusercontent.com/openradis/radis-spec/main/conformance/schema/…`),
so a validator that resolves `$id` finds the same file it was handed.
Nothing in any of them *requires* resolution — they are self-contained by
design — and the URLs resolve once the spec repository is public.

## What "passing" means

**Producer implementations** (anything that emits these headers) pass an
emission suite when, for every case, constructing the given `policy` (and,
for the vendor suite, requesting the given `compat` profiles) and running
it through the implementation's emitter produces headers whose names and
values are byte-for-byte identical to `expect` — and produces no extra
header from the set this profile defines. A header absent from `expect`
MUST be absent from the emitted output; this is how cases like "no_store
suppresses Cache-Groups" are expressed without a separate negative-assertion
field.

**Consumer implementations** (anything that parses these headers, notably
caches) pass the parsing suite when, for every case, parsing `header`
yields exactly `expect_groups` in order, or — for cases marked
`expect_error: true` — fails to parse. A parser that returns *some* group
list for an `expect_error` case has not passed that case, even if the list
looks reasonable; the error cases exist specifically to pin down the
boundary between valid and invalid input, which matters as much as the
happy path for an interoperability contract.

A producer need not pass every emission file to claim partial conformance
(e.g. an implementation that never emits vendor headers can skip
`emission-vendor.json`), but MUST NOT claim conformance to a file with any
failing case. See spec §8 (Conformance) for the full statement of producer
vs. consumer roles.

The named claim **"RADIS Consumer Profile 0.1"** is stricter than either
suite alone: spec §8.4 defines the complete artifact set it requires
(`parsing-groups.json` in full, *and* every `required` scenario in
[`behavior/`](behavior/), against the same build/configuration and with
unmodified artifacts) and
states that a filtered, custom, or partially-skipped run may not be
labelled with that name.

These suites are required evidence, not an exhaustive demonstration of HTTP
correctness. The claim also requires every applicable normative obligation.
A consumer that emits profile fields must satisfy the applicable emission
requirements (§8.2); the producer suites do not replace its parsing evidence.

## Reference runner, and what is authoritative

`radis-http` includes a test that loads every file in this directory and
asserts against it. That test is *a* reference conformance runner — the
first implementation of these checks, not the definition of them.

**The spec's prose is the contract.** `spec/delivery-profile.md` defines
the profile's observable semantics; these vectors, the schemas, and every
runner that executes them exist to test conformance to that prose. The
order of authority, stated once so nobody has to guess (spec §8.3.1):

1. `spec/delivery-profile.md` — normative prose, §3 through §7.
2. Appendix A of that document — the vector file shape.
3. These vector files, and the schemas that describe them.
4. Any runner, including `radis-http`'s.

So: if a vector contradicts the spec's normative rules, **the vector is
wrong** — fix the vector. If the reference runner contradicts them, **the
runner is wrong** — fix the runner. An implementation is not
non-conformant for doing what the spec requires while a defective artifact
says otherwise.

If a non-Rust implementation's reading of a vector disagrees with the
reference runner's, that is evidence the vector or this documentation is
ambiguous: resolve it against the spec and then make the artifact say what
the spec says. Please file an issue — these vectors are meant to have
exactly one correct reading.

A previous revision of this section said to "treat the runner as
authoritative." That is withdrawn; see spec §8.3.1.

## Behavioral conformance

The vector files in this directory are single-shot computations: a policy in,
header bytes out; a header in, a group list out. They say nothing about what
a cache does with a stored response *over time* — and the profile's sharpest
consumer rules are all of that kind (§3.2.1 rule 2, §3.3.1 rule 5, §3.3.6,
§5). [`behavior/`](behavior/) covers those, in a different shape and with a
different runner.

| | Vector suites (this directory) | Behavioral suite (`behavior/`) |
| --- | --- | --- |
| Unit | a case, inside one file per suite | a scenario, one file each |
| Shape | `policy` → `expect` headers, or `header` → `expect_groups` | an ordered list of steps with per-step expectations |
| Answers | "does this implementation compute the right bytes?" | "does this running cache behave the way the profile requires?" |
| Needs | the implementation's own types | a running cache, reachable over HTTP |
| Runner | `radis-http`'s `tests/conformance.rs` | `tools/radis-check` (`radis-check consumer <URL>`) |
| Roles | producer (emission) and consumer (parsing) | consumer only |

The behavioral runner starts **its own origin**, has the operator point their
cache at it, and then drives requests through the cache while controlling
every upstream response. "Was this served from the store?" is therefore
answered by an origin request counter the runner owns, not by a header the
cache wrote about itself. It imports no part of any RADIS implementation, so
a cache in Go, C++, Lua or a Varnish VCL is checked exactly as `radis-edge`
is:

```sh
cargo run -p radis-check -- consumer http://127.0.0.1:8080 \
    --invalidate-token <your-token>
…
RADIS Consumer Behavioral Suite 0.1: PASS (<passed>/<required>)
RADIS Consumer Profile 0.1: NOT EVALUATED
```

The scenario capability is authentication-scheme-neutral. The bundled
runner currently declares one concrete adapter — a static HTTP Bearer token
provided by `--invalidate-token` or `RADIS_CHECK_INVALIDATE_TOKEN`. A
consumer using another scheme permitted by §5.4 needs a corresponding runner
adapter; inability to authenticate is `INCOMPLETE`, not a behavioral
failure. The runner records its adapter in both the startup banner and JSON
capability metadata.

That distinction is intentional. `radis-check` is a black-box HTTP runner:
it can prove the live behavioral phase, but it cannot portably invoke an
arbitrary implementation's internal group parser. The named profile in §8.4
requires this behavioral pass **and** every case in `parsing-groups.json`;
an implementation-specific parser adapter must supply the static phase.

The step language, the scenario list, what a PASS means, and how to write a
new scenario are in [`behavior/README.md`](behavior/README.md); the shape is
pinned by [`behavior/schema.json`](behavior/schema.json). The reference edge
runs the whole suite in CI (`conformance-behavioral`), and the suite carries
its own anti-vacuity regressions. Pointed at a bare origin that does not cache
at all, every scenario must fail. Pointed at an honest pass-through that emits
a truthful `Cache-Status` but stores nothing, every scenario fails too,
`bhv-08` included: refusing to store a malformed response looks the same as
never storing, so `bhv-08` also requires a valid control route with the same
caching policy to be stored and reused (the 2026-10-02 amendment, which moved
the artifact-set identifier).

## Claiming Consumer Profile 0.1

The two suites above answer different questions — "are these bytes right?"
and "does this running cache behave right?" — and spec §8.4 makes the named
claim **"RADIS Consumer Profile 0.1"** require passing **both**, against the
same implementation build:

1. **Static.** All 46 cases in [`parsing-groups.json`](parsing-groups.json),
   through the implementation's own parser.
2. **Behavioral.** All 22 required scenarios in
   [`behavior/`](behavior/), against the live cache.

`radis-check` can only drive the second one over HTTP — it has no portable
way to call an arbitrary implementation's internal parser — so a real
`radis-check` PASS is truthfully labelled `RADIS Consumer Behavioral Suite
0.1: PASS` and prints `RADIS Consumer Profile 0.1: NOT EVALUATED` next to
it. Making the full
claim is the implementer's job, via a small **parser adapter**:

```text
for each case in parsing-groups.json:
    result = your_parser.parse(case.header)          # your own parser, not radis-http's
    if case has "expect_groups":
        assert result == case.expect_groups exactly, in order
    else:  # case has "expect_error": true
        assert result is an error
    record (case.id, pass/fail)
```

That is the entire shape: no framework, no RADIS dependency — just your
parser, the 46 fixtures, and a per-case comparison, reported by `id` rather
than as one aggregate boolean so a partial failure is legible.

Spec §8.5 defines the rest of what a full claim states:

- **The artifact-set identifier** — the `radis-spec` release tag once one
  exists, and/or the SHA-256 digest computed over
  `parsing-groups.json` plus every `behavior/bhv-*.json` scenario file
  (exact recipe: spec §8.5). A bare "0.1" is not precise enough on its own,
  because this artifact set has changed additively more than once under
  that name — see the spec's Changes section.
- **A composite evidence document** shaped by
  [`schema/composite-report.schema.json`](schema/composite-report.schema.json):
  which implementation and build, the artifact-set identifier, the
  behavioral verdict (from `radis-check` or an equivalent independent
  runner), the per-case static parsing result, and an attestation that both
  halves ran against that one build and configuration. A minimal example:

  ```json
  {
    "implementation": { "name": "radis-edge", "version": "0.1.0" },
    "artifact_set": {
      "identifier": "sha256:6a9aff92cd744a90571ab5d0fe99d4d575c2af8d154e68962c88a32e5844c017"
    },
    "behavioral": {
      "runner": "radis-check 0.1.0",
      "verdict": "PASS",
      "passed": 22,
      "required": 22
    },
    "static_parsing": {
      "adapter_description": "fed each case header to the implementation's own parser and compared the result to expect_groups/expect_error",
      "cases_run": 46,
      "cases_passed": 46,
      "failures": []
    },
    "same_build_attestation": {
      "asserted": true,
      "how": "both runs executed in the same CI job against one built artifact"
    },
    "timestamp": "2026-08-14T12:00:00Z"
  }
  ```

**The honest boundary.** This is self-attested evidence in a defined,
machine-checkable format — not a new automated verifier. No tool in this
project can currently confirm from outside an implementation that (a) its
parser adapter really calls its own parser or (b) the static and behavioral
halves really ran against the same build; a composite report makes those
claims legible to a human reviewer or CI job rather than synthesizing proof
of them. `radis-check`'s `RADIS Consumer Profile 0.1: NOT EVALUATED` line is
correct and stands on its own until a composite report in this shape
accompanies it.

## Implementing RADIS in another language

Read, in this order:

1. **`spec/delivery-profile.md`**, start to finish. It is the language-
   neutral contract; the header-by-header rules in its §3, the out-of-band
   invalidation endpoint in §5, and the security considerations in §7 are
   all normative regardless of implementation language. Appendix A is the
   authoritative description of the JSON shape the files in this directory
   use.
2. **This README**, for what the vectors are for and what a passing run
   means ("What 'passing' means" and "Reference runner" above).
3. **`schema/`**, to validate that your own fixtures — or a vector file
   you've modified while testing — still match the shape the reference
   runner expects, before debugging a case-by-case mismatch.
4. **The vector files themselves** (`emission-*.json`, `parsing-groups.json`)
   as the actual test data: build each case's `policy` (or, for parsing,
   feed `header` to your parser) using your own implementation's types, and
   assert against `expect` / `expect_groups` / `expect_error` exactly as
   described above — byte-for-byte header equality (including the absence
   of any header not listed in `expect`) for emission, and exact group-list
   equality or a parse failure for parsing. No partial credit, no "close
   enough."

A producer implementation may claim conformance to a subset of the emission
files (spec §8.1); a consumer implementation claiming `Cache-Groups`/
`Cache-Group-Invalidation` parsing conformance must pass all of
`parsing-groups.json`, including every `expect_error` case (spec §8.2).

### What the vectors do not cover

The vector suite in this directory is entirely about wire-level emission
and parsing — constructing headers from a policy, and parsing headers back
into a group list. It says nothing about what a consumer (cache) does with
a stored response over time. The following normative profile behaviors are
consumer-side runtime behavior and have no static emission/parsing vectors;
they are exercised instead by selected scenarios in the behavioral
suite in [`behavior/`](behavior/), described above:

- **Deriving policy from `CDN-Cache-Control` alone** (spec §3.2.1): once a
  consumer has determined a `CDN-Cache-Control` field is present and valid,
  deriving its *entire* caching policy — storability, freshness, and both
  stale-serving windows — from that field alone, per RFC 9213's precedence
  rule, and never consulting `Cache-Control` in combination with it. (The
  producer-side half of §3.2.1 — emitting `CDN-Cache-Control`
  self-contained, stale directives included — *is* covered, by the
  shared-split-plus-stale-directive cases in `emission-cache-control.json`.)
- **Fail closed on unparseable group metadata** (spec §3.3.1 rule 5): not
  storing a response whose own `Cache-Groups` value fails to parse.
- **Invalidation marks stale, not deleted, and requires revalidation before
  reuse** (spec §3.3.6): that an invalidated entry MUST NOT be served —
  fresh, under `stale-while-revalidate`, or under `stale-if-error` — until
  it has been successfully revalidated, and that a cache may retain its
  bytes only to enable that revalidation.

All three now have an automated check available to an implementation in any
language: [`behavior/`](behavior/) drives a running cache through sequences
of requests, invalidations and origin failures and asserts on the resulting
responses (`bhv-03`/`bhv-05` for the first, `bhv-08` for the second,
`bhv-09` and `bhv-12` for the third, with `bhv-10` as the deliberate
contrast). What remains uncovered anywhere in `conformance/` is narrower and
listed under "Planned, not present" in
[`behavior/README.md`](behavior/README.md): conditional validation (`304`),
`Vary`, Authorization-related shared reuse, and §7.1 rate limiting. The
Authorization gap concerns response reuse, not the separate invalidation-origin
authorization controls. Repeated `Cache-Groups` and
`Cache-Group-Invalidation` response field lines are covered live by
`bhv-18` and `bhv-06`, respectively.

Scenarios written but not yet part of the required set belong in
[`behavior-staging/`](behavior-staging/). As checked on 2026-09-28, it
contains no scenario files. Origin isolation is exercised by canonical
`bhv-17` on response-carried invalidation and `bhv-19` on the §5 endpoint.
Staged scenarios, when present, are **not** part of any conformance claim;
the staging README records closed and remaining DSL gaps.

The two suites are not interchangeable. A vector run checks the listed
emission or parsing cases; a behavioral run checks the published scenarios
against a running consumer. Neither is exhaustive proof of HTTP correctness.
The named Consumer Profile requires the complete parsing suite through that
implementation's own parser, the complete required behavioral suite for the
same build and effective configuration, their composite evidence and all
applicable normative obligations (§8.4–§8.5).

The artifact also includes two optional stale-serving capability checks, `bhv-10` and `bhv-11`. Their results are separate from the baseline claim.
