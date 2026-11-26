# radis-spec

**Delivery Profile 0.1 · Draft.** The normative prose defines the contract;
the test artifacts check selected cases. Provisional RADIS bindings may change.
For a guided reading path and local demonstrations, start at
[openradis.org](https://openradis.org/spec.html).

**Contract correction (25 September 2026):** §5.3.1 now explicitly defines
a cache-reuse fence. An already-running origin response may finish its original
request after `204`; it cannot restore the invalidated entry's freshness.
Later requests need successful validation or a new origin fetch. The
specification's dated Changes entry explains the decision, the updated
`bhv-12` and the amendment's prepublication governance status.

**Producer-policy amendment (1 October 2026):** an emitted targeted policy
preserves `must-revalidate`; equal-TTL suppression of `CDN-Cache-Control`
applies to a public audience only; a hit claim is the boolean `hit`
parameter. See the dated Changes entry.

**Consumer amendment (2 October 2026):** §7.1 lets a consumer forward
`Range`, `If-Range` and `Authorization`-bearing requests separately when it
cannot establish their eligibility for shared reuse, requires every waiter
to be re-evaluated against the resulting response before it is answered,
and separates collapsing from bounded failure recovery; §3.4 rule 1 lets a
stale-while-revalidate answer served without waiting for an origin
exchange report a hit. `bhv-08` now also requires a valid control route to be stored and
reused, so a consumer that stores nothing no longer passes it. The artifact
identity for that October 2 amendment was
`sha256:f0445250906411bc50dff89d065c4b650a3742fe02300dd7e7ba2353b52e0d8c`;
`bhv-11` now gives the refreshed copy 300 seconds of freshness before
checking that no further origin request occurs. The earlier identities were
superseded before any release. See the
dated Changes entry.

## Current conformance artifacts

<!-- current-artifact -->
`sha256:6a9aff92cd744a90571ab5d0fe99d4d575c2af8d154e68962c88a32e5844c017`

83 static cases, 24 behavioral scenarios, 364 steps and 107 unique identifiers.
22 required scenarios and 2 optional capability scenarios.
<!-- end-current-artifact -->

[Profile §8.5](spec/delivery-profile.md#85-artifact-set-identifiers-and-composite-evidence)
defines which file bytes the digest covers. Run
`python3 conformance/validate.py --spec-readme` to verify this inventory.
The specification’s [dated changes](spec/delivery-profile.md#changes)
retain the earlier artifact identities.

**October conformance corrections.** Optional positive hit
and stale diagnostics are no longer required by canonical scenarios; bounded
recovery has no one-attempt scenario cap; cg-05 uses exactly 32 octets. See the
dated Changes entries for R01–R09. R04 now permits alternative in-flight response
sequences while forbidding stale refills; R05 explicitly requires validation
without excluding heuristic freshness. R06 separates 22 required checks from two
optional stale capabilities; R07–R08 add diagnostic and origin-scope controls.

The informative [provider interoperability register](https://openradis.org/providers.html)
records integration paths, local checks and operator observations. The
[IONOS entry](https://openradis.org/providers.html#ionos-cloud-cdn) records
the Customer Care response on selective purge for Cloud CDN distributions.

**What is RADIS?**

RADIS is the open, language-neutral **HTTP delivery-intent profile**: a
small profile over existing HTTP standards that lets an **application**
declare its own cache policy, response grouping, and group invalidation,
and lets any **cache** that implements the profile honor that declaration.
The project documents its reference edge; no separately authored consumer
implementation is evidenced here. Vendor-compatible tag emission (§3.3.5)
can carry declared dependencies into some existing products, but does not
verify purge integration or establish their RADIS conformance. It exists so that delivery semantics
(freshness, dependency relationships, invalidation) can live in the
application that understands them, expressed once, portable across
infrastructure, instead of being re-encoded per vendor inside a
proprietary CDN control plane.

RADIS uses published IETF HTTP fields: `Cache-Control`, `CDN-Cache-Control`,
`Cache-Groups`, `Cache-Group-Invalidation` and `Cache-Status`. The 0.1 profile
also defines a provisional out-of-band binding (§5), including its endpoint
path and the `RADIS-Invalidation-Origin` request field. Those additions are
project-owned working names, not IETF standards or completed registrations.
The project's standing commitment,
recorded in [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md), is to converge
on a standard mechanism rather than compete with one if the IETF work in
this space advances. RADIS also selects and strengthens requirements of the HTTP mechanisms it
uses. It is not an IETF standard.

What there is *not*, anywhere, is a proprietary sidecar protocol, an
agent, a control-plane API call in the request path, or a hosted service.
That is what makes the profile implementable from any language, and why
this repository is the only one you need to do so.

This repository is that contract: [`spec/delivery-profile.md`](spec/delivery-profile.md),
the normative document, plus [`conformance/`](conformance/), the
language-neutral vectors and scenarios that let any implementation — in
any language — test the required cases. Passing them is necessary evidence,
not an exhaustive proof of the contract or all HTTP semantics.

For the design rationale behind the contract — why it is shaped the way
it is, what it deliberately does not cover, and why — see
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md). Read it after this README,
before the code.

## The contract, not an implementation

The profile is defined in terms of HTTP header field values, not any
particular type system. It depends on existing IETF standards for
everything they already define, and invents the minimum necessary where
they deliberately stop (out-of-band invalidation; vendor compatibility
spellings):

| Concept | Standard |
| --- | --- |
| Freshness | `Cache-Control` (RFC 9111) |
| Edge-targeted TTLs | `CDN-Cache-Control` (RFC 9213) |
| Response grouping | `Cache-Groups` (RFC 9875) |
| Group invalidation | `Cache-Group-Invalidation` (RFC 9875) |
| Cache observability | `Cache-Status` (RFC 9211) |
| Wire grammar for the above | Structured Field Values: RFC 8941 for `CDN-Cache-Control`, RFC 9651 for the group fields (spec §3.3.0); `Cache-Control` uses RFC 9111's own syntax |

Standards where standards exist; minimal extensions only where they
deliberately stop. See [`spec/delivery-profile.md` §9](spec/delivery-profile.md#9-out-of-scope)
for what this profile explicitly declines to define — multi-cache
consistency, vendor purge APIs, and general CDN control-plane concerns
among them.

## Requirements, reference tests and conformance evidence

The normative prose defines the requirements. Test artifacts and runners
check specific cases against them. Distinguish those requirements from tests
of the reference stack and from evidence for a conformance claim.

### Protocol laws

Normative MUSTs of the profile, binding on **any** conformant
implementation — what the spec itself requires, independent of which
reference stack happens to enforce it today.

- **Hot-key collapse (spec §7.1).** Within one consumer, concurrent
  equivalent, cache-eligible retrieval requests for one uncached key share
  at most one origin request. Read §7.1 for representation selection and
  the exclusions for client preconditions, `no-store` and `no-cache`.
  This is not a promise for arbitrary requests or separate cache nodes.
  Checked behaviorally by
  [`bhv-13-collapse-invariant`](conformance/behavior/bhv-13-collapse-invariant.json).
- **Coherence after invalidation (spec §3.3.6).** Once a group is
  invalidated, every currently stored response in it MUST NOT be served —
  fresh, stale-while-revalidate, or stale-if-error — until it has been
  successfully revalidated. "Old" and "known wrong" are different states,
  and a conformant consumer may never blur them. Checked by
  [`bhv-09`](conformance/behavior/bhv-09-invalidated-entry-is-never-served.json)
  and [`bhv-12`](conformance/behavior/bhv-12-invalidation-fences-an-in-flight-fill.json)
  (the latter closing the race where the fetch began before the
  invalidation landed).

### Reference-stack receipts

Measured properties of *this* reference implementation, not requirements
the profile imposes on every implementation. Each receipt is produced by
the repository that actually does the work — citing the wrong one is a
bug, not a style choice.

- **Durable outbox.** An invalidation intent must never be separable from
  the mutation that requires it — losing one without the other is a
  correctness bug, not an edge case. This isn't itself a wire-level MUST
  of this profile; it's demonstrated end-to-end by the reference stack's
  `examples/fullstack-postgres` pattern (one transaction commits the edit
  and the invalidation intent together), CI-checked with a real Postgres,
  in the [`radis`](https://github.com/openradis/radis) repository.
- **Origin capacity.** Arbitrary cold-key demand, spread across many
  distinct keys, must not exceed an origin's configured concurrency
  budget. Unlike the two protocol laws above, this is explicitly
  **non-normative** for Consumer Profile 0.1 (spec §6, §9) — no
  standardized syntax exists yet — but the reference edge implements it
  as an opt-in capability and CI-gates it end to end: the
  `admission-invariant` job runs
  [`demo/stampede/ci-admission.sh`](https://github.com/openradis/radis-edge/blob/main/demo/stampede/ci-admission.sh)
  in the [`radis-edge`](https://github.com/openradis/radis-edge) repository
  — not `radis`, which owns the producer-side crates and ships no edge to
  admit anything at. This is exactly the kind of implementation
  experiment §6 anticipates eventually feeding back into the normative
  profile.
- **304 body reuse.** A stored representation that needs proof of
  freshness can be made servable again by proving it unchanged, without
  retransmitting its body — RFC 9111 §4.3.4's merge, exercised by the
  reference edge's own validation test suite, also in
  [`radis-edge`](https://github.com/openradis/radis-edge).

### Conformance evidence

What a `radis-check` PASS, or a producer's vector run, actually checks —
required evidence with a defined scope, not exhaustive HTTP validation.

- **83 exact codec vectors**, checked byte-for-byte (emission: the exact
  header set, nothing extra) or list-for-list (parsing: the exact group
  list, or a required parse failure) — no partial credit, and no
  exception for the error cases (spec §8). Counted across
  [`emission-cache-control.json`](conformance/emission-cache-control.json)
  (16), [`emission-cache-groups.json`](conformance/emission-cache-groups.json)
  (11), [`emission-vendor.json`](conformance/emission-vendor.json) (10), and
  [`parsing-groups.json`](conformance/parsing-groups.json) (46).
- **The 24-scenario behavioral suite**, run via
  [`radis-check`](https://github.com/openradis/radis-check) — the
  executable scenarios under [`conformance/behavior/`](conformance/behavior/)
  that pin the profile's sharpest consumer-side rules (§3.2.1, §3.3.1 rule
  5, §3.3.6, §5): statements about a stored response *over time* that
  cannot be expressed as a single-shot emission/parsing vector. The baseline
  reports **RADIS Consumer Behavioral Suite 0.1: PASS (22/22)** when all
  required scenarios pass. The two optional stale-serving scenarios report
  capabilities separately. The full **RADIS Consumer
  Profile 0.1** claim additionally requires the complete parsing suite
  through the implementation's own parser, tied to the same build and effective
  configuration, and all applicable normative obligations (§8.4, §8.5).
  Consumers that emit profile fields also have the applicable emission
  obligations (§8.2). See
  ["Claiming Consumer Profile 0.1"](conformance/README.md#claiming-consumer-profile-01)
  for the composite evidence convention.

## What conformance means

There is no single "RADIS conformant" badge. Conformance is claimed per
role, and for producers, per header mechanism (spec §8):

- **Producers** (an application, or a library emitting on its behalf)
  claim conformance to a header mechanism by passing every case in its
  vector file: [`emission-cache-control.json`](conformance/emission-cache-control.json),
  [`emission-cache-groups.json`](conformance/emission-cache-groups.json),
  and, for whichever vendor compatibility profiles it supports,
  [`emission-vendor.json`](conformance/emission-vendor.json). A producer
  may claim a subset — an implementation that never emits vendor headers
  simply skips that file — but must not claim conformance to a file with
  any failing case.
- **Consumers** (a cache — edge proxy, CDN, or library acting on one's
  behalf) claim parsing conformance by passing every case, including
  every `expect_error` case, in [`parsing-groups.json`](conformance/parsing-groups.json),
  and claim the full **RADIS Consumer Profile 0.1** by additionally
  passing every required scenario in [`conformance/behavior/`](conformance/behavior/)
  — the required cases that pin the profile's sharpest
  consumer-side rules (§3.2.1, §3.3.1 rule 5, §3.3.6, §5), which are
  statements about a stored response *over time* and cannot be expressed
  as a single-shot emission/parsing vector — against the same build as the
  static suite and effective configuration, with composite evidence and
  all applicable normative obligations satisfied (spec §8.4, §8.5).

The two suites answer different questions: a vector run checks the listed
emission or parsing cases; a behavioral run checks the published scenarios
against a running consumer. Neither is exhaustive HTTP or security
verification. See [`conformance/README.md`](conformance/README.md)
and [`conformance/behavior/README.md`](conformance/behavior/README.md) for
the full vector/scenario format, what "passing" means precisely, and how
to write a new scenario.

**[`radis-check`](https://github.com/openradis/radis-check) is a
project-authored black-box checker.** Point it at a configured consumer to
evaluate the behavioral suite defined here. A filtered run can pass the
cases it executes without passing the complete suite; unsupported
authentication yields incomplete evidence. A behavioral PASS alone does
not evaluate the complete named Consumer Profile. The runner does not
import the RADIS codec, but can still share the authors' interpretation
errors. The Rust crates in [`radis`](https://github.com/openradis/radis)
(`radis-core`, `radis-http`, `radis-tower`) and the reference edge in
[`radis-edge`](https://github.com/openradis/radis-edge) are one reference
implementation of this contract — the harshest consumer of the public
libraries, not a second, informal definition of it.

## Implementing RADIS in another language

Read, in order: `spec/delivery-profile.md` in full; then
[`conformance/README.md`](conformance/README.md) for what the vectors are
for; then the schemas in [`conformance/schema/`](conformance/schema/) and
[`conformance/behavior/schema.json`](conformance/behavior/schema.json);
then the vector and scenario files themselves as the actual test data. No
step requires reading a line of Rust.

### About the name

RADIS began as an acronym — *Rust Application Delivery Intent Stack* — and
the expansion describes where the project started rather than what it
requires. Rust shapes the **reference producer API**: the ergonomics of
the [`radis`](https://github.com/openradis/radis) crates and the fact that
the reference edge is a Rust binary. Rust shapes nothing about the
contract. An implementation written in Go, Python, Java, or anything else,
against this repository alone, is a peer of the reference one rather than
a port of it.

## Governance

`spec/delivery-profile.md` is normative prose, and changing it isn't a
drive-by PR. See [`docs/GOVERNANCE.md`](docs/GOVERNANCE.md) for the
spec-change policy: what a change requires (a public issue/Discussion
first, a dated Changes entry, updated conformance artifacts, and — for
normative changes — an executable test), and how editorship works for
v0.x. See [`CONTRIBUTING.md`](CONTRIBUTING.md) for everything else about
contributing to this repo.

## The RADIS ecosystem

| Repo | Answers | What it is |
| --- | --- | --- |
| **`radis-spec`** (this repo) | What is RADIS? | The contract: normative prose plus language-neutral conformance artifacts. |
| [`radis-check`](https://github.com/openradis/radis-check) | Does this consumer pass the behavioral suite? | A project-authored black-box checker; a behavioral PASS is only part of full-profile evidence. |
| [`radis`](https://github.com/openradis/radis) | How does a Rust application produce RADIS intent? | The Rust **producer SDK** — a library, not infrastructure. |
| [`radis-edge`](https://github.com/openradis/radis-edge) | How do I operate a RADIS consumer? | The reference cache, with tests and a documented deployment envelope. |
| [`radis-sync`](https://github.com/openradis/radis-sync) | How do I propagate intent across many sovereign edges? | A stateless invalidation fan-out across edges you already run. |

**`radis` is not RADIS.** RADIS is this repository: the contract. `radis`
is one convenient way to emit it from one language. You do not deploy
`radis` as infrastructure — nothing in it listens on a port or stores
anything; an application uses it to describe its responses. Conflating the
two is the fastest way to misread the constellation above.

## License

MIT OR Apache-2.0, at your option. See [`LICENSE-MIT`](LICENSE-MIT) and
[`LICENSE-APACHE`](LICENSE-APACHE).

---

Contribute through this repository's issues and pull requests. Community
changes merge here and are imported into the maintainer's private integration
tree. See [`CONTRIBUTING.md`](CONTRIBUTING.md); access to private code is not
required to contribute or implement the profile.
