# RADIS Architecture

This document explains how RADIS fits together and why it is shaped the
way it is. It does not restate normative behaviour — that lives in
[`spec/delivery-profile.md`](https://github.com/openradis/radis-spec/blob/main/spec/delivery-profile.md).
Read this after the README, before the code.

## 1. The thesis

**RADIS is a specification with a reference implementation, not a Rust
library with a specification attached.** The distinction is load-bearing
throughout everything below, and it is role-specific: a producer in any
language earns conformance mechanism by mechanism, by passing the
corresponding emission vectors in [`conformance/`](https://github.com/openradis/radis-spec/tree/main/conformance) (spec §8.1). A
cache — a consumer — written in Python earns the name **"RADIS Consumer
Profile 0.1"** only by passing every case in [`parsing-groups.json`](https://github.com/openradis/radis-spec/blob/main/conformance/parsing-groups.json) and the
complete canonical behavioral suite against the same build and
configuration, with composite evidence and all applicable normative
obligations satisfied (spec §8.4–§8.5).
[`radis-check`](https://github.com/openradis/radis-check) is a project-authored
black-box checker for the behavioral phase; a Python parser adapter must
exercise that implementation's own parser for the static phase. Neither
phase alone earns the name, and passing suites is not exhaustive HTTP or
security verification. Either way, a conformant
implementation is a complete, first-class RADIS implementation — not a
lesser one, not a "port" waiting to catch up to the Rust crates.

```
 spec/delivery-profile.md          the language-neutral contract
         │                         (RFC 9111, 9213, 9875, 9211 — constrained)
         ▼
 conformance/*.json                the portability mechanism
         │                         (JSON vectors any language can load)
         ▼
 ┌───────────────────────────────────────────────────────────────┐
 │                    reference implementation                    │
 │                                                                 │
 │  radis-core   →   radis-http   →   radis-tower                 │
 │  (vocabulary)     (codec)          (Tower/Axum ergonomics)     │
 │                        │                                       │
 │                        │  the same codec, reused               │
 │                        ▼                                       │
 │                   radis-edge                                   │
 │                   (reference consumer / cache)                 │
 └───────────────────────────────────────────────────────────────┘
         │
         ▼
 observable behaviour on the wire
 (Cache-Control, Cache-Groups, Cache-Status — what a client or
  operator actually sees, independent of any Rust type)
```

Why the spec sits above the code: header values are the only thing two
independently-developed pieces of software can agree on without sharing a
dependency. `radis-core::Group` is a convenience for building a string
correctly in Rust; on the wire it is indistinguishable from a `Group`
built by hand, by a Python dict, or by a Go `string`. The crates exist to
make the *reference* edge and the *reference* producer example correct
and pleasant to use — they are proof that the spec is implementable
cleanly, not the definition of what "implementable" means. See
§8 for what a from-scratch implementation in another language actually
needs to read.

## 2. Layer by layer

Each layer has one job and a firm boundary on what it refuses to know
about. The boundary is the design, not an implementation detail: a
strength in the "why" for the crate split is that a change confined to
one layer (a new vendor compatibility header, an eviction policy
tweak) never needs to touch the layer above or below it.

### `spec/delivery-profile.md` — the contract

Defines which HTTP standards apply and how they are constrained
(§3.1–§3.4 of the spec), the out-of-band invalidation binding the
standards don't cover (§5), and what "conformant" means (§8). Knows
nothing about Rust, Tower, or Pingora. This is intentional: a document
that referenced `HeaderMap` or `tower::Service` would stop being
language-neutral.

### `conformance/` — the portability mechanism

JSON fixtures ([`emission-cache-control.json`](https://github.com/openradis/radis-spec/blob/main/conformance/emission-cache-control.json), [`emission-cache-groups.json`](https://github.com/openradis/radis-spec/blob/main/conformance/emission-cache-groups.json),
[`emission-vendor.json`](https://github.com/openradis/radis-spec/blob/main/conformance/emission-vendor.json), [`parsing-groups.json`](https://github.com/openradis/radis-spec/blob/main/conformance/parsing-groups.json)) that pin exact wire output
and exact parse failures. Knows nothing about which language reads it.
`radis-http`'s [`tests/conformance.rs`](https://github.com/openradis/radis/blob/main/crates/radis-http/tests/conformance.rs) is *a* runner against these
vectors — one of possibly many. The spec's prose defines the observable
semantics (spec §8.3.1); vectors and runners test conformance and never
define it. A divergence between prose and a vector or runner is a bug in
the vector or runner.

### `radis-core` — the vocabulary

`CachePolicy`, `Group`, `DeliveryPolicy`, `Invalidation`. Zero non-`std`
dependencies, `#![forbid(unsafe_code)]`, no I/O, no async
([`crates/radis-core/src/lib.rs`](https://github.com/openradis/radis/blob/main/crates/radis-core/src/lib.rs)). It deliberately does not know that HTTP
exists: there is no `HeaderMap` in this crate, no notion of a request or a
response, nothing that could not be reused unchanged if RADIS ever grew a
non-HTTP transport. Depends on nothing else in this repository.

### `radis-http` — the codec

Pure functions: `DeliveryPolicy` in, `HeaderMap` mutations out
(`emit`), and the reverse (`parse_cache_groups`,
`parse_cache_group_invalidation`) for the consumer side
([`crates/radis-http/src/lib.rs`](https://github.com/openradis/radis/blob/main/crates/radis-http/src/lib.rs)). It deliberately does no I/O: nothing
here opens a socket, holds a connection, or knows what a cache eviction
policy is. It hand-rolls the RFC 9651 `sf-list`-of-`sf-string` grammar
`Cache-Groups` needs rather than pulling
in a general Structured Fields crate, to keep this layer's dependency
surface — and therefore its correctness surface — small enough that the
conformance suite can plausibly cover all of it. Depends on `radis-core`
and the `http` crate.

### `radis-tower` — ergonomics

A `tower::Layer`/`Service` (`RadisLayer`/`RadisService`) plus a
`Delivery<T>` response wrapper ([`crates/radis-tower/src/lib.rs`](https://github.com/openradis/radis/blob/main/crates/radis-tower/src/lib.rs)). This
layer is **mechanism-thin by design**: a handler puts a `DeliveryPolicy`
into `Response::extensions_mut()`; `RadisLayer` takes it back out after
the handler runs and calls `radis_http::emit`. That is the entire
mechanism — extensions in, headers out, via `radis_http`, not via any
logic of its own. `radis-tower` does not decide what a policy *means*;
it decides *when* `radis-http::emit` gets called (exactly once, after the
handler, before the client). Depends on `radis-core`, `radis-http`,
`http`, `tower`, optionally `axum`.

### `radis-edge` — the reference consumer

A Pingora-based reverse proxy: cache, single-flight collapsing, stale
serving, group invalidation, `Cache-Status` reporting
([`src/lib.rs`](https://github.com/openradis/radis-edge/blob/main/src/lib.rs)). It owns storage, eviction, freshness
arithmetic, and the group index — but it owns **no semantics of its
own** about what those headers mean. It does not invent a second reading
of `Cache-Control` or `Cache-Groups`; it applies the one the spec and the
codec define. Depends on `radis-core` and `radis-http` — notably *not*
`radis-tower`, since the edge is a consumer, not a producer of the
profile.

### Dependency direction

```
radis-core  ◀── radis-http  ◀── radis-tower   (producer side)
    ▲               ▲
    └───────────────┴──────────  radis-edge   (consumer side)
```

Nothing points from `radis-tower` or `radis-edge` back into each other.
The only thing a producer and a consumer share is `radis-core`'s
vocabulary and `radis-http`'s codec — which is the whole point: the wire
format, not a Rust trait object, is the interface between them.

### The hard rule

**The reference edge is the harshest consumer of the public libraries.**
`radis-edge` parses `Cache-Groups` and `Cache-Group-Invalidation` through
`radis_http::parse_cache_groups` / `parse_cache_group_invalidation` — the
exact functions the conformance suite exercises — not a second, editorially
convenient parser living in the edge crate
([`README.md`](https://github.com/openradis/radis-edge/blob/main/README.md), [`src/lib.rs`](https://github.com/openradis/radis-edge/blob/main/src/lib.rs) module docs
say this explicitly: *"an edge that disagreed with it would be a bug in
the project, not a feature of the edge"*). This is stated as project law
because the failure mode it prevents is subtle and specific: the moment
the edge grows a "slightly different, more convenient" interpretation of
a header — even one that seems harmless, even one that only fires on
malformed input — the project has silently forked into two RADIS
implementations that happen to share a repository: a specification-theory
one (the spec, the vectors) and a production-reality one (whatever the
edge actually does). Every future non-Rust implementation would then have
to choose which one to believe, and the spec would have lied about being
the contract.

## 3. Anatomy of a request through the edge

### The phase walk

`radis-edge`'s Pingora `ProxyHttp` implementation
([`src/proxy.rs`](https://github.com/openradis/radis-edge/blob/main/src/proxy.rs)) maps the profile onto Pingora's phase
model:

```
client
  │
  ▼
request_filter ───────────────────────────────────────────────────
  │  · answer /.well-known/radis/* directly (never proxied)
  │  · compute the cache key (method, normalized URI origin, path+query)
  │  · lookup_or_collapse:
  │      Fresh?                  → serve, done
  │      StaleWhileRevalidate?   → serve stale, spawn ONE background
  │                                 refresh, done
  │      StaleIfErrorOnly?       → remember as a fallback, keep going
  │      no usable entry?        → join the single-flight registry:
  │                                  lead  → OriginGate, then forward
  │                                  wait  → park on the leader's outcome,
  │                                          then loop (at most 3 rounds
  │                                          and one --collapse-wait-ms
  │                                          deadline per request); rounds
  │                                          spent: stale-if-error, else a
  │                                          local 503; deadline passed on
  │                                          a live flight: a local 504,
  │                                          never a duplicate origin
  │                                          request (decision ladder,
  │                                          step 3)
  │  · OriginGate (opt-in, experimental — edge/radis-edge/README.md,
  │    "Origin admission"): every request that reaches this line acquires
  │    a permit against --origin-max-inflight before it may forward.
  │    Absent that flag the gate is never consulted. Past capacity, a
  │    request queues (bounded by --origin-max-queued) or is shed with a
  │    local 503 (detail="origin-admission-full"/"-timeout") — never a
  │    fabricated fwd= value, since the origin was never contacted
  │    (decision ladder, step 4).
  ▼
upstream_peer  ─── the one configured --origin
  ▼
upstream_request_filter ─── count the origin request
  ▼
upstream_response_filter ──────────────────────────────────────────
  │  · unsafe method, any status → apply piggybacked
  │                                Cache-Group-Invalidation
  │  · status >= 500 + stale fallback available → arm the swap-in
  │  · else: evaluate_storage → Decision::Store(plan) | Bypass(reason)
  │       storable  → parse Cache-Groups into the entry's group index
  │       unstorable → release waiters now (headers only, no body wait)
  ▼
response_filter / response_body_filter ─────────────────────────────
  │  · accumulate body (bounded by --max-body-bytes)
  │  · on end_of_stream: commit to the store, release waiters
  │  · append a truthful Cache-Status
  ▼
downstream client
```

`fail_to_proxy` and `logging` are the backstops: an unreachable origin
still gets a chance to serve `stale-if-error`
([`src/proxy.rs`](https://github.com/openradis/radis-edge/blob/main/src/proxy.rs) `fail_to_proxy`), and `logging`
unconditionally releases any single-flight guard still held, so a panic
or a dropped connection can never strand a waiter.

### The decision ladder: may this request reach the origin?

Collapsed into one question, the phases above answer it in this order:

1. **Fresh hit.** A stored entry exists and its freshness window has not
   elapsed → served from the store, origin never touched.
2. **Stale-while-revalidate hit.** The entry is stale but within its SWR
   window → served immediately from the store; exactly one background
   refresh is spawned (taking the same single-flight lock a foreground
   miss would, so a burst of stale hits still produces one refresh).
3. **Collapse-wait.** No usable entry, but another request for the same
   key is already in flight → park on that leader's `Semaphore` and wait
   for its outcome ([`src/collapse.rs`](https://github.com/openradis/radis-edge/blob/main/src/collapse.rs)); on `Stored`, serve
   from the store; on `Uncacheable`, go alone; on `Failed`, race to become
   the next leader. Every round re-runs the whole lookup, so a waiter is
   never answered from the leader's decision. Past its total
   `--collapse-wait-ms`, a waiter is answered a local `504`
   (`detail="collapse-timeout"`) rather than forwarding — the flight it
   joined is still running, and forwarding here would be a second
   concurrent origin request for the same key, which spec §7.1 forbids.
   After three rounds of failed attempts it is answered `stale-if-error`
   if allowed, else a local `503` (`detail="collapse-recovery-exhausted"`);
   both local errors are `no-store` and claim no `collapsed`. A request
   with `Range` or `Authorization` never leads a flight (it may wait on
   one, or else goes alone).
4. **Origin admission — `OriginGate` (opt-in, experimental).** No usable
   entry, and this request has won the race to lead a fetch (step 3's
   "next leader", or a fresh miss with nothing in flight) → it must still
   acquire a permit against `--origin-max-inflight` before it may forward.
   **Absent that flag the gate is never consulted** and step 5 follows
   immediately, exactly as it did before this stage existed. When enabled,
   a request past capacity either queues (bounded by
   `--origin-max-queued`) or is shed with a local `503`
   (`detail="origin-admission-full"`/`"origin-admission-timeout"`) —
   never a fabricated `fwd=` value, since the origin was never contacted.
   This stage is a `radis-edge` capability, not a Consumer Profile 0.1
   requirement (spec §6); see [`README.md`](https://github.com/openradis/radis-edge/blob/main/README.md), "Origin
   admission (experimental)", for the full permit-lifetime and
   decision-ladder discussion this summarizes.
5. **Forward.** The gate (if enabled) admitted this request, or admission
   is disabled entirely → the origin is actually asked.
6. **Stale-if-error.** The origin fails (5xx, or unreachable) and an
   *ordinarily*-expired, still-held entry exists within its
   `stale-if-error` window → that entry is served instead of the failure.
   An **invalidated** entry never qualifies here, however wide its
   `stale-if-error` window: spec §3.3.6 requires successful revalidation
   before an invalidated entry may be served in any form, so invalidated
   plus origin failure is an error to the client (§4), not a fallback.
   Admission shedding (step 4) is a distinct, local outcome from this one:
   it never arms `stale-if-error`, because the origin was never asked in
   the first place — see "Origin admission" in [`README.md`](https://github.com/openradis/radis-edge/blob/main/README.md).

Only step 5 is an actual network call to the origin. Everything else is
the collapsing, admission, and staleness machinery earning its keep — which
is the literal mechanism behind the README's headline number: ten thousand
concurrent cold requests for one key resolve to one origin fetch. In the
measured run, 1 request lands in step 5 (the origin leader), 3,190 land
in step 3 (collapse, parked on that in-flight fetch), and the remaining
6,809 land in step 1 as ordinary hits once the entry is stored
([`demo/stampede/README.md`](https://github.com/openradis/radis-edge/blob/main/demo/stampede/README.md)). The fourth invariant — arbitrary cold-key
demand across *many distinct* keys cannot exceed the origin's configured
concurrency budget — is enforced by step 4 and is CI-gated the same way
step 3's collapse invariant is ([`demo/stampede/ci-admission.sh`](https://github.com/openradis/radis-edge/blob/main/demo/stampede/ci-admission.sh), the
`admission-invariant` job in [`.github/workflows/ci.yml`](https://github.com/openradis/radis-edge/blob/main/.github/workflows/ci.yml)), alongside
[`ci-collapse.sh`](https://github.com/openradis/radis-edge/blob/main/demo/stampede/ci-collapse.sh)'s `collapse-invariant` job for step 3.

## 4. The invalidation lifecycle

This is the philosophical center of the project, and the place where the
spec was tightened most substantially after the reference edge exposed a
gap in the original reading (spec §3.3.6, amended 2026-08-11 — an earlier
revision of both that document and this one held a different, since-revoked
position; see the note at the end of this section).

**An invalidation event marks a group's responses stale. It does not
delete them — but marking is not the same as leaving them servable.** RFC
9875 asks for "no longer usable to satisfy a request without
revalidation," and RFC 9111 §4.4 sharpens what that means: a stored
response subject to invalidation MUST be successfully validated before it
may again satisfy a request. `radis-edge` implements both halves
literally. The invalidated flag lives in the cache *slot*, not in the
shared, immutable `StoredResponse` ([`src/cache.rs`](https://github.com/openradis/radis-edge/blob/main/src/cache.rs) module
docs), so the bytes are retained — but retained for exactly one purpose:
to make a `304` revalidation cheap once the origin answers again. An
invalidated entry can never again be served fresh, never under
`stale-while-revalidate`, and — unlike an entry that is merely stale
because its freshness lifetime ran out — never under `stale-if-error`
either. Invalidated plus an unreachable or failing origin is an error
response to the client (a `5xx`, or the origin's own error forwarded
verbatim), never a resurrection of the held bytes.

**This is a deliberate contrast with ordinary expiry, and it is the
philosophical point.** A response that goes stale because its freshness
lifetime simply elapsed keeps the *entire* graceful-degradation ladder:
served stale immediately under `stale-while-revalidate`, and falls back to
the held copy under `stale-if-error` if the origin is down. That ladder is
the application's advance, general-purpose statement that "old but
available" is an acceptable tradeoff. Invalidation forgoes that ladder on
purpose: it is the application's specific, in-the-moment statement that
this content is not merely old but *wrong* — a corrected price, a revoked
permission, content taken down — and a cache cannot tell that apart from
"merely old" by inspecting the stored bytes alone. Continuing to serve an
invalidated entry under a resilience mechanism built for staleness would
silently reintroduce the exact defect the invalidation was sent to fix. So
the two lifecycles diverge only at the failure branch:

```
Invalidation:
                 fresh
                   │
         invalidation event
                   ▼
     invalidated (bytes retained; unservable in any form)
              /                  \
   origin healthy              origin down
        │                           │
        ▼                           ▼
     refresh                  error to the client
  (successful revalidation:   (5xx, or the origin's own error —
   304 or 200, fresh again)    never the invalidated bytes;
                                stale-if-error does NOT apply)

Ordinary expiry, for contrast (unaffected by invalidation's rule):
                 fresh
                   │
      freshness lifetime elapses
                   ▼
        stale (eligible for stale-while-revalidate
                and stale-if-error)
              /                  \
   origin healthy              origin down
        │                           │
        ▼                           ▼
   background refresh        served from the held copy,
   (serve stale now,          under stale-if-error,
    refresh once)             within its window
```

**What mark-stale-not-delete still buys, now that it is not a fallback
path:** a cheap `304` once the origin is healthy again, instead of a full
body transfer; a single place — the cache slot, not the shared stored
response — that carries invalidation state; and an honest separation
between "this content changed" and "the origin is unreachable" as two
independent facts, rather than collapsing them into one. What it no longer
buys is availability during an outage for content the origin has
disavowed — that tradeoff belongs to ordinary expiry's `stale-if-error`
window, which an application opts into in advance, not to invalidation,
which an application sends specifically to say a stale answer would now be
*wrong*.

An earlier revision of this document, and of the spec it follows, argued
the opposite: that an invalidated entry survives as a `stale-if-error`
fallback, giving RADIS a resilience guarantee "a purge-based CDN control
plane structurally cannot make." That claim is withdrawn. It read
`stale-if-error` as an explicit origin opt-in the edge was entitled to
honor even for invalidated content, and reasoned that the edge had, after
all, genuinely attempted revalidation. RFC 9111 §4.4's validate-before-reuse
rule is why that reading does not hold: invalidation is a stronger
instruction than staleness, not a relabeling of "fresh" to "stale" that
leaves the rest of the staleness machinery running unchanged. The edge's
own judgment-call log documents the correction rather than burying it
([`README.md`](https://github.com/openradis/radis-edge/blob/main/README.md) §"Judgment calls", item 3).

### Both invalidation paths

RFC 9875's baseline mechanism only fires when the unsafe request that
invalidates a group **itself passed through the cache**: the
response the cache is already looking at names the groups to invalidate.
`radis-edge` applies this in `upstream_response_filter` for responses to
`POST`/`PUT`/`PATCH`/`DELETE`, regardless of response status
([`src/proxy.rs`](https://github.com/openradis/radis-edge/blob/main/src/proxy.rs) `apply_piggyback`).

That mechanism is structurally incomplete: plenty of real mutations never
traverse the edge at all — a cron job that expires content on a schedule,
an admin tool talking straight to the origin, a webhook from an upstream
system. RFC 9875 does not define anything for this case because it is out
of that RFC's scope. The delivery profile fills the gap with an
authenticated, out-of-band endpoint:

Illustrative fields below; the operator also supplies the authenticated
transport, destination authority and request framing described in §5.

```
POST /.well-known/radis/invalidate
Cache-Group-Invalidation: "article:2", "articles:index"
RADIS-Invalidation-Origin: "https://docs.example"
Authorization: Bearer <operator-issued-credential>
```

reusing the identical header grammar as the piggyback path — same
parser, same `Groups::{None,Declared,Malformed}` handling
([`src/wellknown.rs`](https://github.com/openradis/radis-edge/blob/main/src/wellknown.rs)) — so there is exactly one group-list
parsing code path in the edge regardless of which route the invalidation
took. Authentication here is a spec MUST, not a SHOULD (spec §5.4, §7.4):
an unauthenticated invalidation endpoint is a denial-of-service primitive,
since one cheap request can force revalidation of an unbounded number of
cached responses. `radis-edge` enforces this by refusing to expose the
route at all — a plain `404`, not a `401` — when `--auth-token` is unset
([`README.md`](https://github.com/openradis/radis-edge/blob/main/README.md), "no default-open mode").

### The provisional binding, and the standing commitment to converge

§5 contains this profile's only new **wire binding**: one well-known path
and one request field. Elsewhere the profile still makes RADIS-specific
choices — including fail-closed group parsing and strict invalidation —
within the latitude published HTTP standards leave. It is worth being exact
about how provisional the new wire binding is.

The gap it fills is not one nobody else has noticed. RFC 9875's author
tried to close it three times as an individual IETF draft — *HTTP Cache
Channels* (-01, 2007-10-15, expired 2008-04-17), *Linked Cache
Invalidation* (-00 2011-05-27 through -04 2012-12-20, expired
2013-06-23), and *An HTTP Cache Invalidation API* (-00 2023-06-24, -01
2023-08-21, expired 2024-02-21). None was adopted by httpbis. The half
that did reach consensus — grouping, and piggybacked invalidation within
a single cache — became RFC 9875 in October 2025. The out-of-band half is
precisely the half that did not.

That design space is **not** dormant. The 2026-08-24 check recorded an
editor's draft dated 18 August 2026, expiring 2027-02-19; that is a
historical observation. Checked again on 2026-09-28, the author's
[editor's draft](https://projects.mnot.net/I-D/draft-nottingham-http-invalidation.html)
is dated **30 August 2026**, with intended status Standards Track and an
expiry of **3 March 2027**. The [datatracker record](https://datatracker.ietf.org/doc/draft-nottingham-http-invalidation/)
still lists the expired individual -01 submission. An editor's update is
not a new submission, working-group adoption or a standard. Its design
differs from §5:

| | RADIS §5 (0.1 Draft) | The revived draft |
| --- | --- | --- |
| Intent carried in | the `Cache-Group-Invalidation` request header; the body is explicitly undefined and MUST be ignored | a JSON body: a selector type, a selector list, an optional flag |
| Selectors | groups only | URI, URI prefix, origin, group |
| Success | `204` **only**, and only once the invalidation is already applied (§5.3.1); a cache that cannot meet that answers `503` | `200` when the work completes within a reasonable time; `202` when it cannot |
| Deletion | out of scope — invalidation makes a response unservable without revalidation, never promises erasure | a distinct `purge` operation that removes stored responses |

These are different acknowledgment contracts. RADIS's synchronous `204`
requires the cache-reuse fence in §5.3.1; already-running origin responses
may still finish. An asynchronous acceptance needs a separate completion
mechanism before it can establish comparable application at its targets.
Implementation experience can test the costs and usefulness of each
contract; a status code alone cannot establish distributed completion.

**The commitment.** RADIS's §5 exists to accumulate implementation
experience in a gap the standards process left open, not to compete for
it. If the IETF work in this space advances, RADIS intends to **converge
rather than compete**: to adopt the standard mechanism and retire its own
binding, rather than defend a profile-specific spelling for its own sake.
The path segment is already marked in the normative text as this
project's working name, subject to change (spec §5.1). The active
[registration plan](iana-well-known-registration.md) treats provisional
filing as a pre-ship step, applied through the project's release playbook.
This architecture note does not defer that sequence or authorize external
actions. Preparation, submission and acceptance are distinct; registration
would not make RADIS an IETF standard.

This paragraph is constitutional, not diplomatic. A profile whose first
principle is that HTTP is the interoperability boundary does not get to
treat its own extension as load-bearing when somebody else is
standardizing the same boundary.

## 5. The second principle: bounded work

RADIS began with one idea — *the application owns delivery semantics* —
and the implementation surfaced a second one, now held with equal weight:

> **Every admitted unit of work has an explicit bound.**

Each mechanism in the edge is one branch of a single decision:

```text
                     request
                        │
                        ▼
              Is useful work needed?
                        │
                ┌───────┴────────┐
                no               yes
                │                 │
             avoid it       Is work allowed?
                                  │
                          ┌───────┴───────┐
                          yes             no
                          │                │
                       execute      degrade / shed
```

- A cache hit **avoids** the work entirely.
- A `304` revalidation **avoids** the body transfer.
- Same-representation collapse **avoids** duplicate work.
- Stale-while-revalidate **avoids** blocking work.
- Origin admission **bounds** expensive work.
- The bounded queue **bounds** deferred work.
- Local shedding **refuses** excess work — truthfully labeled, never
  disguised as origin behavior.

The recorded workload checks are the point: in local runs, 10,000
same-key cold clients produced exactly one origin computation (CI enforces
the invariant at 500), and with an admission budget of 4, two hundred
distinct-key clients held peak origin concurrency at exactly four. The edge is not merely a cache; it is an **origin-work governor**,
and avoiding work must never weaken delivery correctness — every
avoidance path above runs through the same invalidation and identity
fences as a full fetch. The admission vocabulary remains deliberately
unstandardized (§6): the principle is doctrine, the wire syntax waits
for operational experience.

Distilled to one sentence: **do the minimum authoritative work necessary
to prove a representation is safe to serve.** Collapse eliminates
duplicate authoritative computation; a hit avoids it entirely; a `304`
validates it without retransmitting the bytes it already proved safe;
strict invalidation refuses to serve known-wrong bytes no matter how
cheap that would be; admission bounds how much of that work may run at
once; and `Vary` makes sure it is the *right* representation being
proven safe in the first place.

## 6. Design tenets

**Standards where standards exist; invention only where they deliberately
stop.** Every header in the profile is delegated to an existing RFC
(9111, 9213, 9875, 9211); the only original contribution is the
out-of-band invalidation endpoint (spec §5), because no existing standard
covers "invalidate a group from a request that never traverses the
cache." Inventing more than that minimum would turn RADIS from a profile
over HTTP into a competing caching protocol, which is explicitly a
non-goal (spec §1.2).

**Fail closed on unparseable group metadata.** A response whose
`Cache-Groups` fails to parse is not stored at all — not stored with an
empty group list, not stored and retried later
([`src/proxy.rs`](https://github.com/openradis/radis-edge/blob/main/src/proxy.rs) `evaluate_storage`, spec §3.3.1 rule 1). A
cache that cannot read a response's invalidation lifecycle has no way to
ever correctly invalidate it; storing it anyway would create an entry
that looks cached but is permanently unreachable by the mechanism meant
to expire it. Declining is the honest failure mode.

**`Cache-Status` describes the edge's decision at header-write time.** The
`stored` member is only emitted once storage is already certain at
header-write time (a declared `Content-Length` within the body cap, or a
`HEAD`) — never as a guess about a chunked body that might still overflow
the cap later. A request that waited on someone else's fetch and then had
to forward anyway reports plain `fwd=miss`, not `collapsed`, because it
did make its own request. These are small distinctions, but each one
exists specifically to prevent `Cache-Status` from becoming marketing
copy about the cache's own behaviour ([`README.md`](https://github.com/openradis/radis-edge/blob/main/README.md)
§`Cache-Status` vocabulary).

**Typed construction is not typed caching.** `radis-core::Group`
validates a string at construction time and centralizes where a naming
convention lives; it has no wire representation and confers no additional
semantics once serialized. Two `Group`s built from the same text are
indistinguishable to any cache, Rust or otherwise. The crate's own module
docs are explicit about this ([`crates/radis-core/src/lib.rs`](https://github.com/openradis/radis/blob/main/crates/radis-core/src/lib.rs): "Typed
construction, not typed caching") precisely because it is the easiest
claim in this project to accidentally oversell.

**No vendor API clients in core; compatibility is emission-only.**
`radis-http` can additionally emit `Cache-Tag` (Cloudflare),
`Surrogate-Key` (Fastly), or `xkey` (Varnish) — mechanically derived from
the same group list `Cache-Groups` uses. Nothing in the RADIS reference
implementation calls a vendor's purge or configuration API, and the spec
forbids implementations from bundling one (spec §3.3.5, §9). Vendor purge
adapters consume `radis_core::Invalidation` from outside the conformant
stack: the project's experimental, unreleased `radis-vendor` is separate
source that claims no conformance, and anyone may build their own. None is
part of the profile's conformance surface.

**No heuristic freshness.** A response with no explicit freshness
lifetime is not stored — `radis-edge` reports
`detail="no-freshness"` and moves on, rather than falling back to an
RFC 9111 §4.2.2 heuristic ([`README.md`](https://github.com/openradis/radis-edge/blob/main/README.md), judgment call 5).
A reference implementation of a profile whose entire premise is *explicit*
declaration should not quietly reintroduce the guesswork the profile
exists to replace.

## 7. Deliberately not built

Scope discipline is a design decision, not a backlog. Three different
statements get made below, and they are not interchangeable: some things
are permanently outside this profile's charter and no amount of demand
changes that; some are real work this project has deliberately not
started, each waiting on a specific, named trigger; and some were tried
against measured evidence and rejected because the evidence did not
support them. Collapsing these into one undifferentiated list would make
"we haven't gotten to it yet" indistinguishable from "we will never do
this," which is precisely the imprecision this section exists to rule
out.

One item that used to live in this list has moved: local queuing against a
concurrency budget and local load shedding are **now built**, as an
experimental, opt-in `radis-edge` capability (`--origin-max-inflight` and
friends — §3's decision ladder, step 4; [`README.md`](https://github.com/openradis/radis-edge/blob/main/README.md),
"Origin admission (experimental)"). This is not a loosening of what
Consumer Profile 0.1 requires: spec §6 still designates queuing and load
shedding non-normative, with no conformance vectors and no
interoperability claim, and `radis-check`'s canonical run uses a reference
edge started *without* `--origin-max-inflight`. What changed is narrower —
`radis-edge` itself now offers the capability on its own CLI surface,
outside `radis-core`/`radis-http`'s public API and outside the
conformance vectors, the same way this section has always drawn the
profile-requirement/edge-capability line for everything else in it. The
reasoning that keeps it distinct from request collapsing (spec §7.1, a
MUST): collapsing bounds *repetition* on one already-identified hot key,
and was already implied by §7.1's amplification argument; admission
bounds *breadth* across arbitrarily many distinct cold keys — a genuinely
different problem, with no standardized wire contract to build to. The
fourth CI-gated invariant ([`demo/stampede/ci-admission.sh`](https://github.com/openradis/radis-edge/blob/main/demo/stampede/ci-admission.sh),
`admission-invariant` in [`.github/workflows/ci.yml`](https://github.com/openradis/radis-edge/blob/main/.github/workflows/ci.yml), alongside
`collapse-invariant` for step 3) exercises exactly this: 200 concurrent
requests spread across 200 distinct cache keys never exceed a configured
origin concurrency budget. That history is itself the model for how
everything below graduates out of this section: not on a schedule, on a
trigger.

### 7.1 Boundaries — permanently outside scope

Nothing here is waiting for anything. Each item is excluded by the
profile's own charter (spec §9) or by a design tenet this document already
states elsewhere (§6), and no volume of demand moves it into §7.2 — asking
for it means asking for a different, larger project than the one RADIS is.

- **Rendering and templating.** Nothing in this profile concerns how a
  response body is produced (spec §9). RADIS governs delivery, not
  generation.
- **Transport security and TLS termination.** Out of scope for the profile
  (spec §9, "Transport security... handled below this profile in the
  stack"). `radis-edge` speaks plain HTTP on both sides by design and
  terminates no TLS — this is the edge's documented front-layer contract,
  not a gap: operators put any conformant proxy in front of it for
  connection, TLS, and rate bounds, the same way nothing runs directly on
  Linux without anything in front of it either
  ([`DEPLOYMENT.md`](https://github.com/openradis/radis-edge/blob/main/DEPLOYMENT.md), "The front layer is deliberate").
- **Multi-cache consistency guarantees, and multi-edge coordination beyond
  `radis-sync`'s stateless fan-out.** One `radis-edge` process never
  discovers or coordinates with another, and this profile makes no
  convergence-time or ordering guarantee across independently operated
  caches (spec §9, inheriting RFC 9875's own scoping rather than widening
  it). `radis-sync` synchronously delivers one invalidation to a static,
  configured fleet, and is not a membership protocol, a durable queue,
  replica consensus, or a consistency guarantee of any kind — its own
  README states this as a five-rule constitution, not a v1 limitation: no
  retries, no queue, no durable state, no quorum acknowledgment, every
  configured edge required. Retries, queuing, quorum acknowledgment,
  membership discovery, and topology state are refused on principle, not
  deferred pending demand: durability belongs in the producer's own
  transactional outbox, and adding any of those to `radis-sync` would turn
  a stateless fan-out into exactly the coordinator this same boundary
  already puts out of scope. Someone operating caches across providers or
  administrative boundaries may legitimately want that coordinator —
  building it is real work this project does not do; see the project
  website's ["Open ground"](https://openradis.org/future.html) page, entry
  10, for what building it would mean for whoever chooses to design it.
  `radis-sync`'s own `204` is the only foundation such a builder gets from
  this project: the invalidation is already observable on the next request
  the consumer serves, nothing about fleet-wide state.
- **Rate-limiting the invalidation endpoint.** Spec §7.4 makes
  authenticating the out-of-band endpoint a MUST; the profile separately
  makes rate-limiting invalidation traffic a SHOULD for consumers (spec
  §7.1). `radis-edge` meets that SHOULD by delegation, not omission:
  authentication combined with the same front-layer request-rate bound
  ordinary traffic already gets
  ([`DEPLOYMENT.md`](https://github.com/openradis/radis-edge/blob/main/DEPLOYMENT.md),
  "The front layer is deliberate") — the identical delegation this
  document already draws for TLS termination above, not a second,
  edge-internal throttle duplicating a bound the front layer already
  enforces.
- **DNS and request routing.** Which cache or origin instance a request
  reaches is outside this profile (spec §9); it only concerns what happens
  once a request and response meet a cache that implements it.
- **Placement and capacity planning.** How many cache nodes an operator
  runs, where, and how they are provisioned is out of scope (spec §9).
  `radis-edge` is a single self-hostable binary and stays agnostic about
  what schedules it — there is no RADIS Kubernetes operator, and none is
  planned.
- **Heuristic freshness.** A response with no explicit freshness lifetime
  is never stored on a guess (§6, "No heuristic freshness"). A profile
  whose entire premise is explicit declaration does not get an escape
  hatch back into RFC 9111 §4.2.2 guesswork.
- **`Range` / `206` partial content.** A `Range` request that hits the
  store is answered with the full representation and `200` — permitted,
  since `Range` is advisory (RFC 9110 §14.2) — and a `206` from the origin
  is never stored or synthesized from a stored body.
- **Vendor purge or configuration API clients.** The spec forbids a
  conformant implementation from bundling one (spec §3.3.5, §9); RADIS
  defines header emission compatible with vendor conventions and stops
  there. A vendor purge adapter is necessarily separate from the five RADIS
  release repositories, consuming `radis_core::Invalidation` from outside
  the conformant stack, as the experimental `radis-vendor` source does.
- **Dashboards.** `radis-edge` exposes a fixed-shape counters endpoint
  (`GET /.well-known/radis/status`) and nothing that renders it. A UI over
  that JSON is a separate, optional consumer, not a dependency the edge
  carries — the edge's job is to be truthfully instrumented, not to be
  operable-looking.

### 7.2 Ready when the signal arrives

Each of these is real, scoped work with a place already reserved for it in
the layering in §2 — nothing here needs a redesign to land. None of it has
started, because each waits on a specific external signal rather than an
internal schedule; guessing ahead of that signal would mean designing
against a population of demand that does not exist yet.

- **A second producer example in another language.** `examples/` currently
  proves the profile is implementable from one language's idioms.
  **Trigger:** the first external interest — which language matters
  because it chooses the ecosystem RADIS should speak to next, and that is
  not a decision this project should make by guessing ahead of a real
  user.
- **A public registry of conformance claims.** The composite-evidence
  format (spec §8.5) defines what a claim must say; nothing today
  aggregates claims once they exist. **Trigger:** the first external
  claim — there is nowhere to put a registry entry until one exists to
  register.
- **Signed or transparency-logged composite reports.** Today's mechanism
  (spec §8.5) is a plain, self-attested composite report in a published
  schema — call it Tier 0. Tier 1 adds a signature over that report; Tier
  2 adds inclusion in a transparency log. **Trigger:** a claimant with a
  commercial incentive to overclaim, or a first disputed claim — a
  signature on a document nobody has contested is ceremony, not security.
  This is a different thing from a hosted conformance-badge *service*,
  which this project rejects outright rather than defers: a badge issued
  by a third party implies a verification that party never performed,
  where a Tier 1 signature is an implementer signing their own
  self-attested report — provenance of authorship, not a borrowed claim of
  correctness.
- **Non-Bearer authentication in `radis-check`, including mTLS.** Spec
  §5.4 permits mutual TLS and other HTTP authentication mechanisms on the
  out-of-band endpoint beyond the static Bearer token `radis-check`
  currently drives; a consumer requiring one of those is reported
  `INCOMPLETE`, truthfully, rather than `FAIL`. Investigated 2026-08-18:
  `radis-check` has no TLS client at all today (a plain `HttpConnector`),
  so supporting mTLS means adding a TLS subsystem from nothing — trust
  store, PEM parsing, handshake-vs-HTTP failure classification, a
  client-cert-demanding test fixture — not a flag. **Trigger:** the first
  implementer actually blocked from testing their deployment by this gap,
  at which point it gets built against that implementer's real
  certificate chain rather than a synthetic one guessed at in advance.
- **Standardizing origin-admission wire semantics.** `radis-edge`'s
  admission budget (§3's decision ladder, step 4) is deliberately
  process-local with no wire syntax, because none is IETF-standardized and
  the profile keeps admission experimental and non-normative on purpose
  (spec §6, §9). **Trigger:** the operational experience spec §6 itself
  says this extension point exists to accumulate — a wire contract
  designed before that experience exists would be a guess wearing a
  standard's clothes.
- **Disk or tiered storage.** `radis-edge` is in-memory only; a restart is
  a cold cache ([`README.md`](https://github.com/openradis/radis-edge/blob/main/README.md), "v0 limitations"). Nothing in the
  cache module's shape ([`src/cache.rs`](https://github.com/openradis/radis-edge/blob/main/src/cache.rs)) forecloses a persistent
  backend later — it would be a different `Store` implementation behind
  the same lookup/store interface. **Trigger:** a deployment that actually
  needs cache state to survive a restart, rather than this project
  pre-building a persistence layer nobody has asked to pay the complexity
  cost of yet.

- **A CloudFront vendor-compatibility profile in §3.3.5.** The profile
  defines vendor-compatible emission for `Cache-Tag` (Cloudflare),
  `Surrogate-Key` (Fastly) and `xkey` (Varnish). It has none for
  CloudFront, and as of 2026-08-25 CloudFront supports cache-tag
  invalidation for real: an origin marks objects with a tag header, the
  distribution opts in through a `CacheTagConfig`, and `CreateInvalidation`
  accepts `#tag` entries alongside paths. Its constraints are close to
  Cloudflare's — comma-separated, no spaces, case-insensitive — with its
  own limits (256 characters per tag, 50 tags per object). **Trigger:**
  the decision to support it. Note it does not drop into the existing
  shape unchanged: CloudFront's tag header name is *operator-configured*
  rather than a constant, so `Compatibility`'s fixed-header-name
  assumption would have to widen, and that is a normative change needing
  new emission vectors and a new §8.5 digest rather than a quiet
  addition. Found while surveying provider behavior for external bridge
  work; recorded here so it is not lost.

- **Independent build verification.** The [0.1.0 installation guide](https://openradis.org/install.html)
  covers the three Rust libraries and `radis-check` on crates.io, the signed
  Debian archive, standalone packages and the native Linux x86-64 checker
  on npm and PyPI. The [release files](https://github.com/openradis/radis-check/releases/tag/v0.1.0)
  include project-signed checksums and a signed statement identifying the
  source revisions, toolchain and binaries. PyPI records a publication
  attestation for the wheel. An independent rebuild of the Rust binaries
  and a machine-readable software bill of materials remain future work.

### 7.3 Investigated and rejected on evidence

These were not skipped — they were tried against measurement and did not
earn their complexity or risk. That is a distinct, positive finding, not
an apology: "we measured and it was not the bottleneck" closes a question
rather than leaving it open.

- **Cache sharding, `RwLock`, `DashMap`, or lock-free maps in place of the
  single cache-state mutex.** Worker-scaling measurements — throughput
  across increasing worker counts on a warm-hit workload — came back
  close to linear, which is the signature of a mutex that is *not* the
  ceiling on throughput. The mutex protects entries, exact LRU ordering,
  the group index, byte accounting, generations, and `Vary` schema epochs
  as one invariant; splitting it would trade that invariant for partial
  ordering as a correctness regression, in exchange for a win the
  measurements don't show.
- **Approximate or random LRU.** No measured cost in the exact
  implementation justified trading eviction precision for speed.
- **Changing allocators.** No measured allocator bottleneck turned up
  while chasing down the project's resource envelope; swapping the system
  allocator had no problem left to solve.
- **Unsafe body or header reuse.** No measured win was large enough to
  justify giving up the safety guarantees the rest of the stack holds
  (`radis-core` is `#![forbid(unsafe_code)]`); a performance argument for
  `unsafe` needs a bottleneck to point at, and there wasn't one.
- **A custom unboxed Tower future.** The saving on the table was a few
  hundred nanoseconds per request — not worth a hand-rolled `Future` state
  machine's implementation and maintenance cost.
- **Aligning `examples/fullstack-postgres`'s SQLx and Reqwest dependencies
  on one shared TLS crypto provider, to shrink the demo binary.** The
  saving was about 647 KiB stripped (5–6% of the binary); a further
  Askama feature-trimming pass saved only 576 bytes. Rejected: the saving
  did not justify leaving the HTTPS and database TLS paths without full
  re-verification afterward, and a demo example is the wrong place to
  carry that risk.

---

This section states what *this project* has built and deliberately not
built, and why. It answers a narrower question than the project website's
["Open ground"](https://openradis.org/future.html) page, which catalogs
what *anyone else* — not this project — could build on top of the
contract, without needing anyone's permission (spec §8.6). The two lists
overlap without being the same list: a vendor purge adapter is a permanent
boundary here (§7.1) precisely because §3.3.5 and §9 forbid this project
from bundling one, and that exact gap is where "Open ground" now lists the
project's two experimental tools, outside the conformance surface on
purpose. Multi-edge coordination beyond `radis-sync`'s stateless fan-out is the same kind of boundary
(§7.1): `radis-sync`'s own README refuses retries, queuing, durable state,
and quorum acknowledgment as a constitution, not a gap awaiting a trigger.
"Open ground" entry 9 describes what building that coordination today
would mean for whoever chooses to design it — legitimate work outside this
project, not work this project is waiting to get to. Read this section for
why RADIS itself stops where it does; read that page for what the
contract leaves open for someone else to build on top of it.

## 8. Implementing RADIS in another language

The success condition for this project is not "more Rust code." It is:
**someone reimplements the five-page spec for Django, unaided.**

The reading order that makes that possible:

1. **[`spec/delivery-profile.md`](https://github.com/openradis/radis-spec/blob/main/spec/delivery-profile.md)** — start to finish. It is intentionally
   short (§1 goals/non-goals through §9 out-of-scope) and is the only
   document that is normative. Everything else, including this one, is
   commentary.
2. **[`conformance/README.md`](https://github.com/openradis/radis-spec/blob/main/conformance/README.md)**, then the vector files themselves
   (the [`conformance/`](https://github.com/openradis/radis-spec/tree/main/conformance) directory's `*.json` files) — these pin exact
   byte-for-byte wire output and exact parse failures, in a JSON shape
   defined in the spec's Appendix A that assumes nothing about the
   reader's language.
3. **The vectors, run against your own code.** Nothing in any RADIS
   repository needs to be imported, read, or ported to do this — the
   vectors are the portability mechanism specifically so that step 3
   does not require step 4.
4. *(Optional, for calibration only)* the Rust crates — one reference
   implementation to inspect and challenge, not required to write your own.

**Producer conformance** means implementing some subset of §3's emission
rules and passing the corresponding vector file(s) — [`emission-cache-control.json`](https://github.com/openradis/radis-spec/blob/main/conformance/emission-cache-control.json),
[`emission-cache-groups.json`](https://github.com/openradis/radis-spec/blob/main/conformance/emission-cache-groups.json), and/or [`emission-vendor.json`](https://github.com/openradis/radis-spec/blob/main/conformance/emission-vendor.json). A minimal
producer that never emits vendor headers can skip the vendor file
entirely and still validly claim conformance to the rest (spec §8.1).
There is no single "RADIS conformant" badge; conformance is claimed per
header mechanism.

**Consumer group-parsing conformance** means implementing the parsing rules in §3.3.1
and passing every case in [`parsing-groups.json`](https://github.com/openradis/radis-spec/blob/main/conformance/parsing-groups.json) — including its
`expect_error` cases. This is worth over-stating: a parser that returns a
plausible-looking group list for input that should have been rejected has
not passed that case, even though nothing about its *output* looks wrong
in isolation. The error cases exist because an interoperability contract
is only as strong as its worst-case behaviour, not its best case (spec
§8.2).

A from-scratch Django producer/parser can implement those same mechanisms
and satisfy their applicable requirements without using `radis-http`.
A cache claiming the named Consumer Profile additionally needs the complete
behavioral suite, same-build/configuration composite evidence and all
applicable normative obligations (§8.4–§8.5). Language and code reuse do not
change those requirements.
