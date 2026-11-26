# The RADIS Delivery Profile

Version: 0.1
Status: Draft

This document is the language-neutral contract for RADIS. It defines a
small profile over existing HTTP standards that lets an application declare
cache policy, response grouping, and group invalidation, and lets any
cache that implements this profile — self-hosted, or a commercial CDN that
chooses to — honor that declaration. No cache outside this project
implements it today; naming a product here would describe an intention,
not a fact. The Rust crates in `crates/` are one implementation of this
profile, not its definition. Any implementation, in any language, that
satisfies this document's normative rules — evidenced by passing the
conformance artifacts in `conformance/` (§8) — is a RADIS implementation.

**Authority.** The prose in this document defines the profile's observable
semantics. The conformance vectors, the behavioral scenarios, the JSON
Schemas, and every runner that executes them — including the reference
Rust runner — *test* conformance to that prose; none of them defines it.
Where a vector, a schema, or a runner disagrees with this document's
normative text, **the artifact is wrong**, and the fix belongs in the
artifact. §8.3 states this again in the place implementers will look for
it, because an earlier revision of this document said the opposite there.

The key words "MUST", "MUST NOT", "REQUIRED", "SHALL", "SHALL NOT", "SHOULD",
"SHOULD NOT", "RECOMMENDED", "MAY", and "OPTIONAL" in this document are to be
interpreted as described in RFC 2119 and RFC 8174, when, and only when, they
appear in all capitals, as shown here.

## 1. Goals & non-goals

### 1.1 Goals

- Give an application a single, typed place to declare delivery policy —
  freshness, edge-specific freshness, group membership, and invalidation —
  and have that declaration reach any HTTP cache as standard headers.
- Depend on existing IETF standards for everything they already define, and
  invent the minimum necessary where they deliberately stop (out-of-band
  invalidation; vendor compatibility spellings).
- Be portable across languages and runtimes. The profile is defined in terms
  of header field values, not any particular type system, and is verified by
  language-neutral conformance vectors (JSON fixtures).
- Interoperate with commercial CDNs that do not yet support RFC 9875, via
  optional, clearly-scoped vendor compatibility emission.

### 1.2 Non-goals

- This is not a new caching algorithm. RFC 9111 specifies HTTP caching
  semantics, and this profile neither replaces nor reinterprets them.
  What it adds on top of RFC 9111 is nonetheless more than producer
  constraints, and this document should not pretend otherwise: it places
  real obligations on a **consumer** — fail-closed handling of an
  unparseable `Cache-Groups` (§3.3.1), strict invalidation and in-flight
  fencing (§3.3.6), `Cache-Status` as a MUST (§3.4), origin scoping
  (§7.2), single-flight collapsing of equivalent requests (§7.1), and the
  out-of-band endpoint (§5). An earlier revision of this list described
  the profile as *only* constraining producer directives, which was true
  of the profile's first sketch and has not been true for some time.
- This is not a replacement for a CDN control plane in general — routing,
  WAF rules, TLS termination, and DNS are out of scope (see §9).
- This is not a multi-cache consistency protocol. The profile describes how
  one origin communicates cache policy and invalidation intent; it makes no
  guarantee about when every cache that might hold a copy has converged on
  it (see §9).
- This is not a vendor API client. The profile defines header *emission*
  compatible with common CDN header conventions; it does not define, and
  RADIS implementations MUST NOT bundle, calls to any vendor's purge or
  configuration API.

## 2. Terminology

- **Producer**: an application, or a library acting on an application's
  behalf, that emits the headers defined by this profile on outbound HTTP
  responses.
- **Consumer**: a cache — an edge proxy, CDN, or library acting on a cache's
  behalf — that parses and acts on the headers defined by this profile.
  A single piece of software MAY be both a producer and a consumer.
- **Origin**: the URI origin of a request, as defined by RFC 9110 §4.3.1:
  the tuple of scheme, host, and port after normalizing the scheme's default
  port. It is the exact namespace discriminator for group membership and
  both invalidation bindings in this profile (§7.2). An application server
  may answer for several URI origins; that does not merge their group
  namespaces.
- **Group**: an opaque, application-defined string naming a set of cached
  responses that share an invalidation lifecycle (e.g. "everything derived
  from article 42"). Groups are a wire-level naming convention, not a
  protocol-level object caches must store schema for.
- **Membership**: the relationship between one response and the group(s) it
  declares via `Cache-Groups`. A response's membership is fixed by the
  producer at response time; it is not something a consumer infers.
- **Invalidation event**: an instruction, carried by `Cache-Group-Invalidation`
  (piggybacked or out-of-band), that a consumer MUST treat all currently
  stored responses in the named group(s) as no longer usable to satisfy a
  request without revalidation.
- **Compliance floor**: the minimum size and count limits an implementation
  MUST support before it may claim conformance (§3.3.4).
- **Well-known path**: an HTTP path under `/.well-known/`, per RFC 8615,
  used for the out-of-band invalidation endpoint defined in §5.

## 3. The profile

The profile consists of four response-header mechanisms, each delegated to
an existing RFC, plus one request-side mechanism defined by this document
for the out-of-band case (§5). A producer MAY implement any subset of §3.1
through §3.4; a producer that implements none of them trivially conforms
but declares nothing. A consumer claiming conformance to a given header
mechanism MUST implement that mechanism's parsing rules in full, including
its compliance floor.

### 3.1 `Cache-Control` (RFC 9111)

`Cache-Control` is the general-purpose HTTP caching directive header defined
by RFC 9111. This profile does not redefine its syntax; it constrains which
directives a producer emits and in what combination, so that consumers can
depend on a predictable, minimal directive set.

A producer's cache policy has, conceptually, these inputs: an audience
(`public` or `private`), an optional `no_store` flag, an optional
browser-facing freshness lifetime ("browser TTL"), an optional edge-facing
freshness lifetime ("shared TTL", see §3.2), an optional
`stale-while-revalidate` window, an optional `stale-if-error` window, and
two boolean flags, `must-revalidate` and `immutable`.

**Emission rules (normative):**

1. If `no_store` is set, the producer MUST emit exactly
   `Cache-Control: no-store` and MUST emit no other directive in that
   header. A response marked `no_store` MUST NOT carry `CDN-Cache-Control`
   (§3.2) or `Cache-Groups` (§3.3.1) — a response that must not be stored
   has no group membership to declare. It MAY still carry
   `Cache-Group-Invalidation` (§3.3.2); invalidation is a statement about
   *other* cached responses, not about this response's own storability.
2. Otherwise, the producer MUST emit the audience token (`public` or
   `private`) as the first directive.
3. If a browser TTL is set, the producer MUST append `max-age=N`, where `N`
   is the browser TTL in whole seconds (sub-second durations are
   truncated, since HTTP delta-seconds carry no sub-second precision).
4. If `must-revalidate` is set, the producer MUST append `must-revalidate`.
5. If `immutable` is set, the producer MUST append `immutable` (RFC 8246).
6. If a `stale-while-revalidate` window is set, the producer MUST append
   `stale-while-revalidate=N` (RFC 5861, incorporated by reference into the
   RFC 9111 caching model as a well-established extension).
7. If a `stale-if-error` window is set, the producer MUST append
   `stale-if-error=N` (RFC 5861).
8. Directives MUST appear in the order given in rules 2–7, comma-separated
   with a single space after each comma, matching the canonical
   serialization used throughout this document and the conformance vectors.
   This fixed order exists solely to make emitted output byte-for-byte
   testable; consumers MUST NOT rely on directive order when parsing, per
   RFC 9111's own list-based grammar.
9. **Representable delta-seconds.** Every delta-seconds value a producer
   emits under this profile — `max-age`, `stale-while-revalidate`,
   `stale-if-error`, in `Cache-Control` (§3.1) or `CDN-Cache-Control`
   (§3.2) — MUST be a non-negative integer no greater than
   **999,999,999,999,999** (10^15 − 1), the largest Structured Fields
   Integer in both RFC 8941 §3.3.1 and RFC 9651 §3.3.1. A producer whose
   policy carries a longer duration MUST clamp to that value rather than
   emit the larger number.
   The reason is asymmetric damage, not tidiness: `CDN-Cache-Control` is a
   Dictionary (§3.2.1 rule 4), so a single out-of-range integer does not
   merely lose one directive — it makes the entire field fail to parse, and
   §3.2.1 rule 3 then requires a consumer to treat the whole targeted field
   as absent. A policy meaning "cache this essentially forever" would
   silently become "this response declares no edge caching policy at all".
   The clamp is chosen so that nothing observable changes: 10^15 − 1
   seconds is roughly 31.7 million years, a lifetime no cache, freshness
   calculation, or storage medium can distinguish from the larger number
   the producer asked for. Clamping a value nothing can observe is strictly
   better than emitting a field nothing can parse.
   *(Numbered 9, after the ordering rule, so that no existing rule number
   in this section moves. It applies to the values rules 3, 6 and 7 emit,
   and to §3.2 rule 4's, wherever they appear in the canonical order rule 8
   fixes.)*

Producers SHOULD NOT combine `must-revalidate` with `stale-while-revalidate`
or `stale-if-error` on the same response: `must-revalidate` instructs caches
never to serve a stale copy, which defeats the purpose of the `stale-*`
extensions. This profile does not forbid the combination — it is
syntactically valid, and a producer may have a reason — but implementers
should treat it as a footgun, not a pattern.

A response with an audience of `private` and a browser TTL is a normal,
narrowly-cacheable response for a single user agent. It carries no special
meaning for shared caches beyond what RFC 9111 already assigns to `private`.

### 3.2 `CDN-Cache-Control` (RFC 9213)

RFC 9213 defines `CDN-Cache-Control` as a response header that a CDN honors
in place of `Cache-Control` for its own storage decision, while leaving
`Cache-Control` intact for downstream caches and browsers. This is the
mechanism this profile uses for "shared TTL": a freshness lifetime that
applies at the edge and may differ from — including exceed — the freshness
lifetime given to browsers and generic intermediate caches.

**Emission rules (normative):**

1. If `no_store` is set, `CDN-Cache-Control` MUST NOT be emitted (§3.1
   rule 1).
2. If no shared TTL is set, `CDN-Cache-Control` MUST NOT be emitted.
3. If the audience is `public` and an explicit shared TTL equals the
   browser TTL, `CDN-Cache-Control` MUST NOT be emitted. The ordinary
   `Cache-Control: public, max-age=N` already permits shared storage with
   that lifetime. This suppression does not apply to a `private` audience:
   an explicit shared TTL changes the targeted cache's storage permission
   even when the two freshness lifetimes are equal. The reference API's
   `fresh_for` sets the browser TTL and clears the explicit shared TTL;
   its lack of a targeted field follows rule 2, including for `private`.
4. Otherwise, if a shared TTL is set — including a private policy with
   equal TTLs or a policy with no browser TTL — the producer MUST emit
   `CDN-Cache-Control`, beginning with `max-age=N` (`N` the shared TTL in
   whole seconds), followed by `must-revalidate` if that flag is set,
   `stale-while-revalidate=N` if a
   stale-while-revalidate window is set, and `stale-if-error=N` if a
   stale-if-error window is set — in that order, the same relative order
   those directives appear in within `Cache-Control` (§3.1 rules 4, 6–7).
   Whenever `CDN-Cache-Control` is emitted, it MUST be self-contained: a
   shared cache that reads only `CDN-Cache-Control` has everything it
   needs — freshness lifetime, the revalidation restriction and both
   stale-serving windows — without
   consulting `Cache-Control` at all. See §3.2.1.

This split is the mechanism by which a response may be `private` for
generic shared caches (so a well-behaved intermediate proxy will not store
it) while still being cacheable by the operator's own CDN, which RFC 9213
treats as a trusted extension of the origin rather than a generic shared
cache. See the conformance case "private with shared split" in
`conformance/emission-cache-control.json` for the exact wire form.

This profile's canonical targeted emission uses `max-age`,
`must-revalidate`, `stale-while-revalidate`, and `stale-if-error`.
RFC 9213 itself
mandates only `max-age`, `must-revalidate`, `no-store`, `no-cache`, and
`private` for a cache using a targeted field, and defines neither
`stale-while-revalidate` nor `stale-if-error` at all — this profile adds
those two as an extension directive pair, for the reasons given in §3.2.1,
which RFC 9213 explicitly anticipates caches SHOULD be prepared to support
even though it does not itself require them. RFC 9213 additionally permits
a richer directive set beyond what this profile uses (including
cache-name-scoped `<name>-CDN-Cache-Control` variants); producers and
consumers MAY support those as a further extension beyond this profile, but
doing so is not required for conformance and is not covered by the
conformance vectors.

#### 3.2.1 Self-contained targeted fields

RFC 9213 does not define `CDN-Cache-Control` as one signal among several
that a cache combines with `Cache-Control` — it defines precedence.
Verbatim, from RFC 9213 §2: when a cache has a targeted field such as
`CDN-Cache-Control` on its target list, and a response carries that field
with a valid, non-empty value, "the cache MUST select the first (in
target-list order) field with a valid, non-empty value and use its value to
determine the caching policy for the response, and it MUST ignore the
Cache-Control and Expires header fields in that response." This is
replacement, not merging: a cache honoring `CDN-Cache-Control` does not
consult `Cache-Control` for any part of its caching decision — not
freshness, not storability, nothing — once it has determined the targeted
field is present and valid.

A previous revision of this profile defined the opposite here: a
RADIS-specific compositional rule under which a consumer reading
`CDN-Cache-Control` would fall back to `Cache-Control` per directive for
`stale-while-revalidate` and `stale-if-error` whenever `CDN-Cache-Control`
did not carry them itself. **That rule is withdrawn** (see the Changes
section, 2026-08-11 entry). It was a defensible reading of RFC 9213's
silence on the stale directives, but it is not what the RFC's own
precedence rule says, and a conformant RFC 9213 cache — one that has never
read this profile and has no reason to implement RADIS-specific
composition — will not perform it. A profile-defined fallback layered on
top of a standard whose own text says "ignore the other header entirely"
made this profile's producer-observable behavior depend on an
implementation detail no standard obliges a consumer to have. This profile
now follows the RFC's letter instead: self-containment at emission time,
not composition at read time.

**Normative rules:**

1. **Producers.** Whenever a producer emits `CDN-Cache-Control` at all
   (§3.2 rule 4), it MUST emit it as a self-contained caching policy for a
   shared cache: `max-age`, `must-revalidate` whenever that flag is set,
   plus `stale-while-revalidate` and
   `stale-if-error` whenever the policy sets those windows, all within
   `CDN-Cache-Control` itself. This profile no longer permits sourcing any
   part of a targeted field's caching policy from `Cache-Control`.
2. **Consumers.** A consumer honoring `CDN-Cache-Control` per RFC 9213's
   precedence rule MUST derive its *entire* caching policy for the
   response — storability, freshness lifetime, revalidation restrictions,
   and both stale-serving
   windows — from `CDN-Cache-Control` alone, and MUST ignore
   `Cache-Control` (and `Expires`) for that response entirely, exactly as
   RFC 9213 requires. This includes honoring RFC 9213's own worked example:
   a response carrying `Cache-Control: no-store` together with
   `CDN-Cache-Control: max-age=600` means the cache(s) targeted by that
   field MAY store the response for up to 600 seconds, while every other
   cache — one that does not have `CDN-Cache-Control` on its target list,
   or is falling back to `Cache-Control` because the targeted field was
   absent, empty, or unparseable (rule 3) — MUST NOT store it at all. A
   consumer MUST NOT treat this combination as contradictory or reject it;
   RFC 9213 defines it as the expected shape of "cache this at the edge
   only."
3. A consumer MUST treat a `CDN-Cache-Control` field that is absent, empty,
   or fails to parse as not present, and determine its caching policy from
   `Cache-Control` (and `Expires`, if applicable) exactly as though
   `CDN-Cache-Control` had never been sent — RFC 9213's own rule for that
   case.
4. **Grammar.** `CDN-Cache-Control` is parsed as an RFC 8941 Structured
   Fields Dictionary, not with a `Cache-Control`-style directive-list
   parser. RFC 9213 §2.1 normatively defines that shape using RFC 8941.
   Two consequences of that shape are worth stating explicitly, because
   implementations reach for a `Cache-Control` parser's habits instead:
   repeated `CDN-Cache-Control` field lines are combined into one value per
   RFC 9110 §5.3 *before* that single Dictionary parse — never parsed
   line-by-line and merged, and never reduced to the first or the last line
   — and a key appearing more than once in the combined value keeps its
   **last** value, per RFC 8941 §4.2's Dictionary parsing algorithm. This
   is the same discipline §3.3.1 parsing rule 8 states for the group
   fields; it is restated here because the consequence is different: a
   duplicate key is a syntax error in neither grammar, so getting it
   backwards silently yields the opposite caching policy rather than a
   parse failure. Exercised behaviorally by the repeated-lines leg of
   `conformance/behavior/bhv-15-valid-but-wrongly-typed-targeted-field.json`.
   RFC 9651 obsoletes RFC 8941, but its §2.4 requires fields defined against
   RFC 8941 to remain limited to RFC 8941's types; therefore a Date (`@...`)
   or Display String (`%"..."`) makes this field invalid even when it occurs
   only on an unknown member or ignored parameter. An implementation may
   use an RFC 9651-capable parser internally only if it applies that RFC
   8941 compatibility mode. RFC 9213 itself warns that reusing a
   `Cache-Control` parser can introduce interoperability issues. A field
   value that fails Dictionary parsing —
   malformed structure, an unterminated string, a stray delimiter — MUST be
   treated as absent in full under rule 3 above: this profile defines no
   partial recovery from a syntactically invalid value, matching the
   "reject malformed input in full" discipline this profile already applies
   to `Cache-Groups` (§3.3.1 rule 1). This is a distinct case from a
   syntactically well-formed Dictionary whose member values are simply
   unusable for this profile's purposes — for example, a `max-age` key
   present with a non-Integer value (a String, a Boolean, or
   `max-age=abc`). Such a field IS present and valid in RFC 9213 §2.1's own
   terms, so rule 3's "absent, empty, or fails to parse" does NOT apply to
   it: it still governs the response's caching policy exactly as rule 2
   requires, and `Cache-Control` MUST still be ignored entirely — the field
   simply conveys no usable freshness lifetime for the directive that
   carried the bad value, which typically means the response has no
   freshness lifetime under `CDN-Cache-Control` and is consequently not
   storable by a cache honoring it, not that the cache should fall back to
   reading `Cache-Control` instead.

**Non-normative note: a mistyped restriction is not a permission.** Rule 4
settles which field governs; it does not give a mistyped member a meaning.
RFC 9213 §2.1 infers a Boolean for `no-store`, `must-revalidate` and
`proxy-revalidate`, and a Boolean or a String field list for `no-cache` and
`private`, and advises consumers not to consume values that violate those
inferred types. `no-store=1`, `must-revalidate="yes"` or `private=1` is
therefore not that restriction — and treating it as simply absent would
turn a restriction the origin tried to express into permission. A consumer
can instead decline to store or reuse a response under such a policy, as a
defensive measure of its own; the reference edge does, and reports which
directive it could not read. That is implementation policy, not a
requirement of this profile, and it is not a fallback: the targeted field
still governs and `Cache-Control` stays unread, as rule 2 requires. A
correctly typed Boolean false such as `no-store=?0` is not a type error —
the repeated-lines leg of `bhv-15` depends on reading it as an explicit
"no" — nor are the String forms of `no-cache` and `private`, nor unknown
extension members.

Producer conformance to rule 1 is exercised by conformance vectors in
`emission-cache-control.json` (the cases with a shared/browser split and at
least one stale directive set). Consumer conformance to rules 2–4 is a
behavior over the lifetime of a stored response, not a single header
computation, and — like the other consumer-side rules in this document
(§3.3.1 rule 5, §3.3.6) — has no vector in the static emission/parsing
suites; rules 3 and 4 are exercised behaviorally instead, by
`conformance/behavior/bhv-05-unparseable-targeted-field-falls-back.json`.
See `conformance/README.md` and `conformance/behavior/README.md` for what
each vector suite does and does not cover.

### 3.3 `Cache-Groups` and `Cache-Group-Invalidation` (RFC 9875)

RFC 9875 defines two response header fields for grouping cached responses
and invalidating them by group:

- `Cache-Groups`: declares which group(s) the current response is a member
  of.
- `Cache-Group-Invalidation`: instructs a cache that all currently stored
  responses in the named group(s) MUST be treated as stale and revalidated
  (or evicted) before being used to satisfy a subsequent request.

Both fields are Structured Fields (RFC 9651) of type List, whose members are
of type String (an `sf-string`: a double-quote-delimited sequence of
characters drawn from the printable US-ASCII range 0x20–0x7E, in which the
two characters `"` and `\` MUST be escaped by a preceding `\` when they
appear in the string's content).

#### 3.3.0 Which Structured Fields document applies

**RFC 9651 is the Structured Fields specification RFC 9875 requires for
`Cache-Groups` and `Cache-Group-Invalidation`.** RFC 9875 normatively
references RFC 9651, which obsoletes RFC 8941. Earlier revisions of this
document incorrectly cited RFC 8941 for those two fields; their live
citations have been updated (see the Changes section, 2026-08-11 entry).

RFC 9651 leaves the List and String syntax used by these fields' members
unchanged, but it does **not** define the same complete grammar as RFC 8941:
it adds Date and Display String bare-item types. That difference matters
even though group names themselves are Strings, because parameters carry
bare items and parsing rule 7 requires every well-formed unrecognized
parameter to be ignored. An RFC 8941-only parser that rejects a Date or
Display String parameter on either RFC 9875 field is therefore not
conformant to this profile until it implements those RFC 9651 additions.

`CDN-Cache-Control` is deliberately different. RFC 9213 normatively
references RFC 8941, and RFC 9651 §2.4 says that a field defined against
RFC 8941 cannot acquire Date or Display String through an extension: older
recipients would reject the field, destroying interoperability. Therefore
**RFC 9651 governs the RFC 9875 group fields, while RFC 8941 governs
`CDN-Cache-Control`** (§3.2.1 rule 4). Treating every Structured Field as
though it automatically upgraded to the newest grammar is non-conformant.

#### 3.3.1 `Cache-Groups`

**Emission rules (normative):**

1. If `no_store` is set (§3.1 rule 1), `Cache-Groups` MUST NOT be emitted,
   regardless of what group memberships the policy declares.
2. If the policy declares zero groups, `Cache-Groups` MUST NOT be emitted.
   An empty list is not a meaningful assertion; omit the header entirely to
   say "no group membership."
3. Otherwise, the producer MUST emit `Cache-Groups` as an RFC 9651 List
   whose members are `sf-string`s, one per declared group, serialized in
   the order the groups were declared (implementations MUST NOT reorder or
   deduplicate; if an application declares the same group twice, both
   occurrences MUST appear in the output — this is intentionally the
   simplest rule to specify and to test against).
4. List members MUST be separated by `,` followed by exactly one space
   (`", "`) in canonical (emitted) form.
5. A producer MUST NOT emit a member whose string content is empty (`""`),
   and MUST NOT attach a parameter to any member. Group names in this
   profile are non-empty (§3.3.3), and this profile defines no parameter on
   either field; a producer that emitted one would be making an assertion
   no consumer is required to understand and every consumer is required to
   ignore (parsing rule 7).

**Parsing rules (normative):**

1. A consumer MUST parse `Cache-Groups` as an RFC 9651 List of `sf-string`.
   Any member that is not a well-formed `sf-string` (for example, a bare
   token, an unterminated string, or a value of another Structured Field
   type such as an Integer or Boolean) MUST be treated as a parse error for
   the whole field. This profile does not define partial recovery: a
   malformed `Cache-Groups` value MUST be rejected in full, not
   silently trimmed to its valid prefix.
2. **Whitespace is settled by two layers, and they do not say the same
   thing.** An earlier revision of this rule attributed all of it to "the
   RFC 9651 generic parsing algorithm", which is not accurate: RFC 9651
   §4.2 strips only `SP` at the outer edges of the value it is handed,
   while `OWS` (`SP` *and* `HTAB`, RFC 9110 §5.6.3) is what RFC 9110 §5.5
   removes from a field value during field extraction, before any
   Structured Fields parsing happens. The precise boundary:

   a. **Around separators — RFC 9651's letter.** RFC 9651 §4.2.1's List
      algorithm discards `OWS` on both sides of each `,`. A consumer MUST
      therefore accept any amount of `SP` and `HTAB` before and after every
      `,` separator, at any position in the list. This is not a tolerance;
      it is the grammar. Exercised by `pg-06` (spaces) and `pg-46` (tabs).
   b. **Around the whole value — the HTTP layer's job, and a stated
      profile tolerance.** RFC 9110 §5.5 has already removed leading and
      trailing `OWS` by the time a conformant field extraction hands a
      value down, so RFC 9651 §4.2's `SP`-only outer strip is all its own
      algorithm ever needs. A value that still carries an outer `HTAB` when
      it reaches the Structured Fields parser is evidence that field
      extraction did not run, not evidence about the sender. This profile
      requires a consumer to accept it anyway, and records that as a
      profile tolerance rather than as something RFC 9651 §4.2 grants:
      accepting cannot change which members are parsed or in what order,
      whereas rejecting would convert a purely lexical artifact of the
      layer below into parsing rule 5's fail-closed refusal to store — a
      real availability cost for no correctness gain, on a value whose
      meaning is not in doubt. Exercised by `pg-07` (outer spaces) and
      `pg-47` (outer tabs).
   c. **Emission is unaffected.** Only `", "` (comma, single space) is
      canonical (emission rule 4), and a producer MUST NOT emit leading or
      trailing whitespace around the field value. Tolerance on parse is not
      licence on emit.
3. A field value that is empty (zero characters after `OWS` is stripped)
   MUST be treated as a parse error, not as an empty list. This is a
   profile-level tightening of the generic RFC 9651 List grammar: because
   rule 2 of the emission rules above forbids emitting `Cache-Groups` for
   zero groups, a consumer that observes the header present but empty has
   observed something no conformant producer would send, and MUST treat it
   as malformed rather than silently accept it as "no groups."
4. A trailing comma with no following member (e.g. `"a",`) MUST be treated
   as a parse error.
5. **Fail closed on storage.** A cache MUST NOT store a response whose
   declared cache-group metadata it cannot parse according to the active
   RADIS profile. This extends rule 1 above from a statement about the
   field's own validity to a statement about the storage decision for the
   response carrying it: a response opting into dependency-aware
   invalidation while supplying an unreadable dependency description must
   not silently become impossible to invalidate correctly. Like rule 1,
   this is a consumer-side runtime rule rather than an emission or parsing
   output the vector suite's JSON-fixture format is built to express; it
   has no dedicated conformance vector in `conformance/`.
6. **The empty string is not a group name.** A member that is a
   well-formed `sf-string` whose content is empty (`""`) MUST be treated as
   a parse error for the whole field, under rule 1's no-partial-recovery
   discipline. Generic Structured Fields permit an empty String; this
   profile does not (§3.3.3), so this is a profile-level tightening exactly
   like rule 3's treatment of an empty field value, and for the same
   reason: no conformant producer emits it (emission rule 5), so a consumer
   that observes one has observed something it cannot attribute meaning to.
   Exercised by the `pg-17` / `pg-18` cases in
   `conformance/parsing-groups.json`.
7. **Unrecognized parameters are ignored; malformed ones are not.** RFC
   9651 permits a parameter on any List member, and RFC 9875 states for
   both of these fields that "Unrecognised Parameters are to be ignored."
   This profile defines no parameter on either field, so *every* parameter
   a conformant consumer can meet is unrecognized. Therefore: a consumer
   MUST accept a member carrying one or more well-formed parameters, MUST
   use that member's string content as the group name exactly as if no
   parameter had been present, and MUST NOT reject the field on account of
   the parameter. This is what makes a future parameter-bearing extension
   deployable at all — a consumer that rejected the field would be the
   thing that broke.
   A parameter that is **not** well-formed per RFC 9651 §4.2.3.2 is an
   ordinary syntax error and MUST be treated as one: the field fails to
   parse in full, per rule 1. Ignoring a parameter is not the same as not
   parsing it — bytes that are not Structured Fields do not get to imply
   where a member ends. Exercised by `pg-13` through `pg-16`.
8. **Repeated field lines are combined before parsing.** A response, or a
   §5 request, MAY carry more than one `Cache-Groups` or
   `Cache-Group-Invalidation` field line. Per RFC 9110 §5.3, a consumer
   MUST combine every line for the field, in the order received, separated
   by `", "`, and MUST parse the combined value once as a single List. A
   consumer MUST NOT read only the first line, only the last line, or parse
   each line independently and merge the results: the first two silently
   discard invalidation intent, and the third accepts input the combined
   grammar rejects (a line ending in a comma, for example). The parsing
   rules above then apply to the combined value with no exception — an
   empty field line combines to a stray `", "` and is therefore malformed,
   which is the correct outcome under rule 1. Exercised by `pg-21` through
   `pg-23`, whose `header` values are the *combined* form the consumer must
   produce before parsing; the combination step itself happens above this
   profile, in the HTTP field-handling layer.

#### 3.3.2 `Cache-Group-Invalidation`

`Cache-Group-Invalidation` uses the identical wire syntax as `Cache-Groups`
(RFC 9651 List of `sf-string`) and the identical parsing rules given in
§3.3.1. The distinction between the two fields is purely semantic: one
declares membership, the other declares extinguishment.

**Emission rules (normative):**

1. If the policy declares zero groups to invalidate, `Cache-Group-Invalidation`
   MUST NOT be emitted.
2. Otherwise, the producer MUST emit it using the same List/`sf-string`
   serialization as `Cache-Groups`.
3. Unlike `Cache-Groups`, emission of `Cache-Group-Invalidation` is
   independent of the `no_store` flag (§3.1 rule 1): a response that must
   not itself be cached — the confirmation page for an edit, for example —
   is exactly the kind of response that piggybacks an invalidation of the
   content it just changed.

RFC 9875's baseline mechanism is piggybacked: a cache that observes
`Cache-Group-Invalidation` on the response to an unsafe request (one that
reached the cache and was forwarded to the origin) applies the
invalidation as part of handling that exchange. §5 of this document defines
an out-of-band binding for the case where the mutating request never
traverses the cache at all.

**Consumer rules (normative):**

1. **Safe methods do not piggyback.** A consumer MUST ignore a
   `Cache-Group-Invalidation` response header field on the response to a
   request whose method is safe (RFC 9110 §9.2.1 — `GET`, `HEAD`,
   `OPTIONS`, `TRACE`). This is RFC 9875's own requirement, restated here
   because it is the one piggyback rule a consumer can get wrong while
   passing every other check: "The Cache-Group-Invalidation header field
   MUST be ignored on responses to requests that have a safe method (e.g.,
   GET)." The preceding unsafe-request condition already implied it; this
   rule says it in a form an implementer can test
   against. A response to a safe request is not a statement that anything
   changed, and honoring one would let any cacheable `GET` — including one
   whose response was itself served from an upstream cache — extinguish
   arbitrary groups.
   This constrains the piggyback binding only. §5's out-of-band binding is
   a `POST` and is unaffected.
2. **Response status does not suppress an unsafe-method invalidation.** A
   consumer that receives a valid `Cache-Group-Invalidation` field on a
   response to an unsafe request MUST apply it, regardless of the response
   status code. In particular, a `4xx` or `5xx` response can report that a
   mutation failed only after producing a side effect; filtering on status
   would retain representations the origin explicitly invalidated. RFC 9875
   §3 distinguishes safe from unsafe request methods and places no status
   condition on this signal. This profile strengthens the RFC's `MAY`
   invalidate on an unsafe exchange to a `MUST`, consistently with the
   invalidation-event definition in §2 and the strict semantics in §3.3.6.
3. Repeated field lines are combined before parsing, exactly as §3.3.1
   parsing rule 8 requires. A consumer that reads one line and drops the
   rest acknowledges an invalidation it did not perform.

These are consumer-side runtime rules about an exchange rather than a single
header computation, so they have no vector in the static suites. See
`conformance/behavior/README.md` for their behavioral coverage.

#### 3.3.3 Group naming is opaque

Both fields carry plain strings. Nothing in RFC 9875, nor in this profile,
gives a group name internal structure that a cache is expected to parse.
Any hierarchy implied by a naming convention (§4) is a producer-side and
consumer-side convention only — caches match group names for equality, full
stop. An implementation's typed group-construction API (such as the `Group`
newtype and `IntoGroup` trait in the Rust reference crate) is a
producer-side convenience that centralizes validation and prevents typos;
it has no wire representation of its own and confers no additional
semantics once serialized. **Groups are opaque strings on the wire.**
Implementations MUST NOT claim otherwise in documentation.

**Group names are non-empty.** A group name in this profile MUST be at
least one octet long. Generic Structured Fields permit the empty String,
so this is a profile restriction and is stated here rather than left to be
inferred: `Cache-Groups: ""` is not "a member naming the empty group", it
is malformed input (§3.3.1 parsing rule 6), and a producer MUST NOT emit it
(§3.3.1 emission rule 5). The restriction exists because a group is a name
for a set of responses; the empty name distinguishes nothing, cannot be
typed into an invalidation call unambiguously, and is far more likely to be
an uninitialized variable at the producer than an intended assertion.
Consumers therefore fail closed on it rather than indexing a group nobody
meant to create.

Because `sf-string` can only represent the printable US-ASCII range
(0x20–0x7E), a group name containing bytes outside that range (control
characters, or non-ASCII UTF-8) cannot be losslessly represented on the
wire by this profile. Producers MUST NOT emit a group name containing any
byte outside 0x20–0x7E; a producer-side validation step SHOULD reject such
names at construction time rather than at emission time, so the failure is
attributable to application code, not to the codec.

#### 3.3.4 Compliance floor

An implementation MUST NOT impose a limit smaller than:

- **32 group memberships** in a single `Cache-Groups` or
  `Cache-Group-Invalidation` value, on both emission and parsing.
- **32 octets** per individual group name, on both emission and parsing.

This restates RFC 9875's own requirement for both fields —
"Implementations MUST support at least 32 groups in a field value, with up
to at least 32 characters in each member" — as a single profile-level
floor, so that an implementer meets it once rather than per field.

These are floors, not targets: implementations MAY support more. A producer
or consumer that truncates, rejects, or silently drops group memberships
within these floors is not conformant, even if it never encounters such
input in practice — the floor exists so that independently developed
producers and consumers can be composed without renegotiating limits.

The floor is exercised at exactly its boundary on both sides of the codec:

| Where | Case | What it pins |
| --- | --- | --- |
| `conformance/emission-cache-groups.json` | `cg-10` | 32 groups of exactly 32 octets each — the floor itself, emitted |
| `conformance/emission-cache-groups.json` | `cg-12` | the same floor on `Cache-Group-Invalidation`, which the floor covers equally |
| `conformance/parsing-groups.json` | `pg-19` | the same 32-by-32 shape, parsed back |

The older `cg-04` (32 short names) and `cg-05` (one 50-octet name) remain,
but neither is the floor: `cg-04`'s names are far below 32 octets and
`cg-05` is a single member, so an implementation limited to, say, 32 groups
of 40 octets passed both while violating nothing it was actually asked
about. `cg-10`, `cg-12`, and `pg-19` are the anti-vacuous cases.
Implementations are encouraged to test above the floor as an
implementation-capacity check, but such tests are not profile conformance
cases: RFC 9875 permits an implementation to cap either dimension at
exactly 32.

#### 3.3.5 Vendor compatibility emission

Several commercial CDNs predate RFC 9875 and use their own header for
group-like tagging. This profile defines optional, additive emission of
those headers, derived mechanically from the same group list used for
`Cache-Groups`. Vendor compatibility is emission-only: this profile does
not define, and implementations MUST NOT bundle, any vendor purge or
configuration API client.

| Compatibility profile | Header           | Separator |
| ---------------------- | ---------------- | --------- |
| Cloudflare              | `Cache-Tag`      | `,` (comma, no surrounding space) |
| Fastly                  | `Surrogate-Key`  | ` ` (single space) |
| Varnish                 | `xkey`           | ` ` (single space) |

**Emission rules (normative):**

1. Vendor headers are emitted only when the corresponding compatibility
   profile is explicitly requested by the caller (e.g. via the `compat`
   parameter to `radis-http`'s `emit` function); they are never emitted
   implicitly.
2. Vendor header emission is governed by the same suppression rules as
   `Cache-Groups`: if `no_store` is set, or if the group list is empty, no
   vendor header is emitted, for any requested profile.
3. Because none of these vendor headers has a quoting mechanism, a group
   name that a vendor's syntax cannot carry unambiguously MUST be skipped
   when building that specific vendor header, while still being included,
   correctly quoted, in `Cache-Groups`, and still being included in any
   other requested vendor header that *can* carry it. This is a
   per-header, per-name decision, not an all-or-nothing rejection of the
   response's group list.

   A name is unrepresentable for a vendor header if it contains that
   header's separator character — and, where the vendor documents further
   constraints, if it violates those. Concretely, as documented by
   [Cloudflare](https://developers.cloudflare.com/cache/how-to/purge-cache/purge-by-tags/),
   [Fastly](https://www.fastly.com/documentation/reference/http/http-headers/Surrogate-Key/),
   and the official Varnish
   [xkey interface](https://github.com/varnish/varnish-modules/blob/master/src/vmod_xkey.vcc),
   and verified 2026-08-25:

   | Vendor header | Unrepresentable when the name contains |
   | --- | --- |
   | `Cache-Tag` (Cloudflare) | a comma (the separator), **or a space** — Cloudflare documents that spaces are not allowed in cache tags, independently of the separator |
   | `Surrogate-Key` (Fastly) | a space (the separator) |
   | `xkey` (Varnish) | a space **or comma** — the official xkey module accepts both as separators, even though this profile emits the canonical space-joined form |

   The Cloudflare space rule and Varnish's alternate comma separator are why
   this is not simply "contains the separator this emitter chose." A name
   like `a b` carries no Cloudflare comma, while an xkey name like `a,b`
   carries no emitted space; both are nevertheless ambiguous or forbidden
   under the receiving vendor's syntax. What reaches the vendor would then
   not be the group the application declared. A profile whose purpose is
   portable dependency declaration must skip a name it cannot carry
   faithfully rather than emit something that merely looks like it.

3a. **Vendor compatibility does not promise namespace fidelity, and
   producers MUST NOT assume it does.** Skipping unrepresentable names
   (rule 3) makes the emitted header *syntactically* valid; it does not
   make the vendor's tag namespace equivalent to RADIS's group namespace.
   Two documented differences matter, and an implementation SHOULD provide
   a way for an application to detect both before deploying rather than
   discovering them from a purge that did not work:

   - **Case.** RADIS group names are case-sensitive: `Product:42` and
     `product:42` are two groups. Cloudflare documents that cache tags are
     not case-sensitive, so those two names are one tag there, and
     invalidating either invalidates both. Critically, the two spellings can
     occur on different responses, so checking for collisions inside one
     response's group list is insufficient. An application presenting the
     Cloudflare compatibility profile as semantically portable **MUST
     constrain its complete Cloudflare-facing group namespace to canonical
     lowercase**. This restriction belongs only to that compatibility
     profile; RADIS group names remain case-sensitive globally.
   - **Size.** Vendors bound these headers, and at least one drops data
     silently on overflow: Fastly documents a 1024-byte limit per key and
     16,384 bytes for the whole `Surrogate-Key` header, and that on
     reaching either limit "the key currently being parsed and all keys
     following it within the same header will be ignored." Cloudflare
     documents a 16 KB aggregate limit for `Cache-Tag`. A producer whose
     group list exceeds these limits will have dependencies dropped without
     any error reaching it.

   Uppercase is detectable one name at a time under the lowercase namespace
   invariant; size remains a property of a list. Neither changes rule-3
   emission: emission stays best-effort and does not rewrite application
   identifiers. A producer that offers vendor compatibility as a portability
   story SHOULD offer the corresponding strict check, so that the
   application can fail its own build rather than lose or merge dependencies
   in production.
4. If, after applying rule 3, a vendor header would have zero members, that
   vendor header MUST NOT be emitted (an empty header is not emitted, per
   the same reasoning as `Cache-Groups`).
5. Member order within a vendor header MUST match declaration order, same
   as `Cache-Groups`.

`conformance/emission-vendor.json` includes cases for each vendor profile
individually, a case requesting all three at once, and cases demonstrating
rule 3: a comma-bearing name skipped for `Cache-Tag` and `xkey` but retained
for `Surrogate-Key`; a space-bearing
name skipped for *every* profile — for `Surrogate-Key` and `xkey` because a
space is their separator, and for `Cache-Tag` because Cloudflare forbids
spaces in a tag independently of the comma; and an uppercase/lowercase pair,
which `emit` carries verbatim because rule 3 is a per-name syntax decision
while the lowercase portable-namespace restriction is checked separately
(rule 3a).

#### 3.3.6 Invalidation marks stale; it does not destroy

`Cache-Group-Invalidation` (§3.3.2) instructs a consumer that stored
responses in the named group(s) are no longer usable to satisfy a request
without revalidation (§2, "Invalidation event"). This section states what a
consumer MUST and MUST NOT do with a stored response once that instruction
has been applied to it.

**This section revokes an earlier ruling.** A previous revision of this
profile held that an invalidated response remained eligible to be served
under `stale-if-error` while the cache attempted revalidation. That ruling
is **REVOKED** (see the Changes section, 2026-08-11 entry), per RFC 9111
§4.4 ("Invalidation"), which requires that a stored response subject to
invalidation not be used to satisfy a later request until it has been
successfully validated. Invalidation is a stronger instruction than
ordinary expiry, and this profile's consumer semantics now reflect that
distinction throughout this section.

**Consumer semantics (normative):**

1. A cache honoring a group invalidation event — piggybacked (§3.3.2) or
   out-of-band (§5) — MUST treat every currently stored response in the
   named group(s) as invalidated: not fresh, and not usable to satisfy any
   request until it has been successfully revalidated against the origin.
   Invalidation is not deletion: this profile does not require that a
   stored response's bytes be physically evicted at the moment an
   invalidation event is applied to it (see rule 4).
2. An invalidated stored response MUST NOT be served to satisfy a request —
   not as fresh, not under `stale-while-revalidate` (§3.1 rule 6), and not
   under `stale-if-error` (§3.1 rule 7, RFC 5861) — until the cache has
   successfully revalidated it. This holds even within what would otherwise
   be an unexpired `stale-if-error` window, and even when revalidation
   fails because the origin is unreachable or returns an error: a cache
   MUST surface that failure (or a suitable error response) to the client
   rather than falling back to the invalidated copy.
3. A cache MAY retain an invalidated response's stored bytes and validators
   after invalidation for the sole purpose of attempting conditional
   revalidation against the origin (an `If-None-Match` / `If-Modified-Since`
   request that may receive `304 Not Modified` and thereby reuse the stored
   body). This is the only use retained bytes may be put to while the
   response remains invalidated; rule 2 governs every other use.
4. Successful revalidation — a `304` reusing the stored representation, or
   a new `200` replacing it — restores the response to full servability
   under its (possibly refreshed) metadata, including ordinary freshness,
   `stale-while-revalidate`, and `stale-if-error`, exactly as if it had
   never been invalidated. A cache MAY instead discard an invalidated
   response's stored bytes immediately, as an internal storage decision (to
   reclaim space, for example), rather than retaining it for a possible
   `304`; rules 1–3 govern observable behavior at the cache's external
   interface, not internal storage strategy, and an implementation that
   evicts immediately has simply produced an ordinary cache miss on the
   next request — equally conformant, just unable to short-circuit via
   `304`.
5. **This is a deliberate contrast with ordinary expiry.** A response that
   becomes stale because its freshness lifetime simply elapsed — no
   invalidation event involved — retains full `stale-while-revalidate` and
   `stale-if-error` eligibility exactly as §3.1 rules 6–7 and RFC 5861
   define them; nothing in this section changes that case. The distinction
   is intentional: ordinary expiry is the application's advance,
   general-purpose statement that a stale copy is an acceptable latency or
   availability tradeoff (§3.1), while invalidation is the application's
   specific, in-the-moment statement that this stored content is no longer
   merely old but is now *wrong* — and rule 2 exists precisely so that a
   resilience feature can never become a mechanism for re-serving content
   the origin has just disavowed.
6. **In-flight work is not exempt.** Rule 1's "every currently stored
   response" targets what is already stored at the moment an invalidation
   is accepted; it does not by itself resolve a fetch that was already
   under way when that moment arrived. A response is not yet stored while
   it is still in flight, so a cache that later installed such a response
   as fresh would remain textually conformant with rule 1 alone while
   silently reintroducing pre-invalidation content moments after accepting
   the instruction to discard it. This rule closes that gap: once a cache
   has accepted an invalidation event for a group, a response produced by
   work — an origin fetch, or a conditional revalidation — that **began
   before** that invalidation was accepted MUST NOT subsequently be
   stored, or continue to be held, as fresh for any group the invalidation
   named. It MAY be stored only in an already-invalidated state (rule 1),
   or discarded (rule 4). This applies equally to a `304 Not Modified`
   that would otherwise certify a stored representation: if the validating
   request that produced the `304` began before the invalidation was
   accepted, that `304` MUST NOT restore the entry to servability. The
   invariant this rule exists to state, in one sentence: **work that began
   before an accepted invalidation can never later become fresh.**
   *(Non-normative implementation note: generation-fencing — stamping each
   fetch with a monotonically increasing invalidation-generation token at
   the moment it begins, and comparing that token against the group's/
   key's generation at the moment the fetch would be stored — is one known
   technique for enforcing this rule; it is not the only one, and this
   profile does not mandate it.)* Exercised behaviorally by
   `conformance/behavior/bhv-12-invalidation-fences-an-in-flight-fill.json`.
7. **Error semantics when revalidation cannot succeed.** Rule 2's
   instruction to "surface that failure (or a suitable error response)" is
   pinned down here: a cache MUST NOT return a `2xx` response containing
   the invalidated representation under any circumstance rule 2 covers.
   When the cache cannot obtain a successfully revalidated response, it
   MUST return a `5xx` response, or forward the origin's own error
   response, to the client. It MUST NOT serve the invalidated bytes in any
   form — not as the response body, not as a partial or degraded fallback
   representation. Exercised by
   `conformance/behavior/bhv-09-invalidated-entry-is-never-served.json`.

**Rationale (non-normative).** A cache cannot distinguish "old" from "known
wrong" by inspecting a stored response alone — a corrected price or a
revoked permission is byte-for-byte identical, as stored bytes, to a
merely-expired one — so once the origin has signaled "this is wrong" via
invalidation, continuing to serve it stale under a general resilience
mechanism would silently reintroduce the exact defect the invalidation was
sent to fix.

**Forward note (non-normative).** A future, explicit "soft invalidation"
extension is under consideration: a producer declaring, as its own
deliberate statement, that content changed but the prior representation
remains an acceptable answer during an outage. Should it materialize, it
would be an explicit producer-side declaration on the invalidation event
itself, never something a consumer infers from an ordinary invalidation
plus a `stale-if-error` window — rule 2 above is not softened by
inference. It would ship as its own directive with its own conformance
vectors, not folded silently into today's semantics.

**Degradation illustration (non-normative).**

Invalidation, origin healthy:

```
fresh --invalidate--> invalidated (not fresh, not servable without
                       successful revalidation)
      --next request, origin healthy--> revalidated (304 or 200), fresh
                                          and fully servable again
```

Invalidation, origin unavailable:

```
fresh --invalidate--> invalidated (not fresh, not servable without
                       successful revalidation)
      --next request, origin unavailable--> revalidation fails: an error
                                              to the client. stale-if-error
                                              does NOT apply — the response
                                              was invalidated, not merely
                                              expired.
```

Ordinary expiry, for contrast (unaffected by this section):

```
fresh --freshness lifetime elapses--> stale (eligible for
                                        stale-while-revalidate /
                                        stale-if-error)
      --next request, origin unavailable--> served under stale-if-error,
                                              if within its window
```

The first two paths begin the same way this section always described them
— invalidation marks stale, not deleted — but now diverge from ordinary
expiry at the failure branch: an ordinarily-expired response may still
answer from `stale-if-error`, because the application already declared
that acceptable in advance; an invalidated response may not, because the
application has since said this specific content is wrong, and "wrong but
available" is not a tradeoff this profile allows a cache to make silently
on the origin's behalf.

This section's rules 2, 6, and 7 are consumer-side runtime rules, not
emission or parsing rules; they have no vector in the static
emission/parsing suites under `conformance/`, and are exercised
behaviorally instead by
`conformance/behavior/bhv-09-invalidated-entry-is-never-served.json` and
`conformance/behavior/bhv-12-invalidation-fences-an-in-flight-fill.json`
(see `conformance/behavior/README.md` for what that suite does and does
not cover).

### 3.4 `Cache-Status` (RFC 9211) — read side for producers, MUST for consumers

RFC 9211 defines `Cache-Status`, a response header a cache MAY add to
report how it handled a request: whether it was a hit, why it forwarded the
request upstream, the remaining freshness lifetime, and similar
diagnostics. This profile does not require a producer (an application) to
emit `Cache-Status` — that is the cache's responsibility, not the origin's
— and does not require a producer to depend on its presence for any
correctness decision. For a **consumer**, it is a MUST: see rule 1 below.
The section title says "read side" about the *producer* role only.

This profile's normative statements about `Cache-Status` are:

1. A consumer (cache) that claims conformance to this profile MUST emit
   `Cache-Status` (RFC 9211) on every response it serves from, or through,
   its cache — that is, on every response subject to this profile's
   caching rules, not only on responses that were a hit. The header MUST
   be truthful. In particular, a consumer MUST NOT report `hit=?1` when
   satisfying the client request required a foreground origin exchange,
   including validation. A response served directly from an eligible
   stored representation under stale-while-revalidate MAY report `hit=?1`
   when it does not wait for an origin exchange: scheduling or joining an
   independent background refresh does not by itself make that client
   request a forwarded request. This does not permit stale-while-revalidate
   service after an explicit invalidation (§3.3.6) or when the governing
   policy forbids stale reuse. The diagnostics SHOULD distinguish stale
   service from fresh service. `hit` and `fwd` MUST NOT both describe the
   same cache's handling of that request. For RFC 9211
   diagnostics a hit claim is the boolean `hit` parameter with value true,
   not a matching word in a cache name or quoted detail. Beyond
   presence and truthfulness, a consumer SHOULD use the full cache-name
   and parameter grammar RFC 9211 defines — rather than an ad hoc
   alternative — to report the richer diagnostics (remaining freshness,
   forwarding reason, and so on) RFC 9211 provides for; that additional
   richness remains a SHOULD, not a MUST.
2. A producer (application) MAY parse an inbound `Cache-Status` header
   (for example, one it receives when acting as a client to another
   service) for diagnostics and observability, but MUST NOT treat its
   absence as an error and MUST NOT treat its parameters as part of this
   profile's own conformance surface — `Cache-Status` conformance is RFC
   9211's, not this document's, to define.

**Non-normative note: stale-serving evidence.** RFC 9211 offers more than
one truthful way to signal that a response was served stale — a
`fwd=stale` forwarding reason, a negative `ttl`, or a `detail` parameter
naming `stale-if-error` or `stale-while-revalidate`, among others — and
this profile does not designate one spelling as canonical. Conformance
tooling that checks for stale-serving evidence accordingly matches
permissively across the spellings RFC 9211 makes available, rather than
requiring one exact parameter combination.

Rule 1's truthfulness requirement is a consumer-side runtime rule about a
response's actual handling, not a single header computation, and — like
§3.3.1 rule 5 and §3.3.6 — has no vector in the static emission/parsing
suites under `conformance/`; it is exercised behaviorally instead, by
`conformance/behavior/bhv-14-cache-status-truthfulness.json`. What rule 1
asks about is how *this* client request was satisfied, not whether some
origin activity happened nearby: an origin request counter that moves
because a stale-while-revalidate response scheduled a background refresh
does not make that response's `hit` untrue. That is why
`conformance/behavior/bhv-11-stale-while-revalidate-refreshes-once.json`
asserts a present `Cache-Status` on its stale response but neither
requires nor forbids `hit` there.

**On the absence of a static vector.** `Cache-Status` has no case in the
emission or parsing suites, and cannot: those suites are producer-side
computations (policy in, bytes out) and this field is written by the
consumer, about a request it has just handled, from state no policy object
carries. That is a statement about the *shape* of the static suites, not
about how strongly this profile requires the field. An earlier revision of
this section ended by saying `Cache-Status` was "read-side and optional",
which contradicted rule 1's MUST four paragraphs above it — a leftover from
before the 2026-08-11 behavioral-conformance amendment promoted the rule
from SHOULD to MUST. **Rule 1's MUST governs**; the "optional" wording is
withdrawn (see the Changes section). For a consumer claiming conformance,
emitting a truthful `Cache-Status` is required, and it is checked — by
`bhv-14`, against an origin request counter rather than against the
header's own claim.

## 4. Group naming conventions

Group names are opaque strings (§3.3.3); this section is entirely
RECOMMENDED, not REQUIRED, and no conformance vector depends on it.

It is RECOMMENDED that group names follow the shape:

```
<app-prefix>:<entity>:<id>
```

for example `blog:article:9281` or `shop:cart:c_8f21a0`. This gives
independently developed applications sharing one cache namespace (or one
CDN account) a low-collision convention without requiring a registry, and
gives operators a predictable prefix to reason about or filter on in logs.
Index-like or collection-level groups (a listing page depending on "all
articles") are RECOMMENDED to use a similarly shaped name without a
trailing id, e.g. `blog:articles:index`.

This convention has no wire effect. A cache MUST match group names as
opaque byte strings and MUST NOT parse, split, or otherwise interpret the
`:`-delimited structure.

## 5. Out-of-band invalidation

RFC 9875's piggyback mechanism only fires when the state-changing request
that invalidates a group actually traverses the cache and reaches the
origin as a forwarded request — the origin's response to that exact
exchange is where `Cache-Group-Invalidation` is attached. Many real
invalidations do not have this shape: a background job expires content on
a schedule, an editor uses an admin interface that talks to the origin
directly and never passes through the CDN, or a webhook from an upstream
system triggers invalidation. RFC 9875 does not define a mechanism for
these cases. This profile does.

### 5.1 The endpoint

A conformant consumer that wishes to support out-of-band invalidation MUST
expose an HTTP endpoint at the well-known path:

```
POST /.well-known/radis/invalidate
```

(per RFC 8615's `.well-known` registry convention; the path segment
`radis` is this project's working name and MAY change with the project,
in which case a version of this document tracking the rename will update
this section accordingly).

### 5.2 Request

The request MUST be a `POST` to the path above, and MUST carry two
header fields: `Cache-Group-Invalidation`, naming the groups, and
`RADIS-Invalidation-Origin`, naming the URI origin those groups belong to
(§5.2.1).

`Cache-Group-Invalidation` uses the identical field syntax defined in
§3.3.2 (RFC 9651 List of `sf-string`) to name the group(s) to be
invalidated. This reuses `Cache-Group-Invalidation`'s existing grammar and
semantics rather than inventing a second vocabulary for the same concept;
the only thing this profile adds is a new place the header may legitimately
appear — as a request header on a dedicated endpoint, decoupled from any
particular state-changing exchange — which RFC 9875 itself does not define
and does not need to, since it is out of that document's scope.

The request body, if any, is not defined by this profile; a conformant
endpoint MUST ignore an unrecognized body, and MUST NOT require one. All
invalidation intent MUST be carried by the `Cache-Group-Invalidation`
header, not by body content, so that the same parsing code path handles
both the piggybacked and out-of-band bindings.

#### 5.2.1 `RADIS-Invalidation-Origin`: the event names its own scope

The request MUST carry a `RADIS-Invalidation-Origin` header field whose
value is an RFC 9651 String (`sf-string`) containing the serialized URI
origin — scheme, host and normalized port, per RFC 9110 §4.3.1 — whose
groups the invalidation applies to:

```
POST /.well-known/radis/invalidate
Cache-Group-Invalidation: "product:42", "price-list:eu"
RADIS-Invalidation-Origin: "https://shop.example"
```

The value MUST be serialized with a lowercase scheme and host, and with a
default port for the scheme omitted (`https://shop.example`, never
`https://Shop.Example:443`). A consumer MUST compare it against its stored
origins after applying that same normalization, so that two spellings of
one origin cannot become two namespaces.

**This field is an Item, not a List, and MUST NOT be combined across
repeated field lines.** RFC 9110 §5.3's combining rule applies to fields
whose grammar defines them as a list; this one names exactly one origin.
A request carrying two or more `RADIS-Invalidation-Origin` field lines is
ambiguous rather than additive, and a consumer MUST reject it with `400`
rather than combine the lines, take the first, or take the last. This is
the same discipline `Authorization` gets and for the same reason: a front
proxy that forwarded a different line than the one the consumer acted on
would otherwise turn an ambiguity into a scope-confusion boundary. Note
the deliberate asymmetry with `Cache-Group-Invalidation` on the very same
request, which *is* list-valued and therefore MUST be combined (§3.3.1
rule 8).

A consumer MAY bound the length of this field and reject an over-long
value with `400`. No specific bound is required: a serialized origin is
short by construction, and the general request-size bounds a deployment
places in front of the endpoint (§9) already apply.

As an RFC 9651 Item, the String can carry parameters. This profile defines
none: producers MUST NOT emit them, while consumers MUST ignore every
well-formed unrecognized parameter and MUST reject a malformed parameter as
part of a malformed field. This project's reference implementations use an
explicit 1024-byte operational limit for the complete serialized field
value (including quotes, parameters and optional whitespace), which is well
above a maximal practical DNS-style origin while bounding parser work.

**Why the event carries this rather than inheriting it from the request.**
Earlier drafts of this profile scoped an out-of-band invalidation to the
URI origin of the well-known endpoint request itself. That is correct only
when the producer speaks directly to the cache that stores the content,
and it silently fails the moment anything sits between them. A fan-out
relay, or any other management-plane hop, is addressed at *its own*
authority; an event routed through one would arrive scoped to the relay's
origin, or to the receiving cache's, and never to the application's. The
receiving cache would then find no stored group under that origin, apply
an empty fence, and — correctly, by §5.3.1, having done everything asked
of it — answer `204`. The producer would hold an acknowledgment that
promised nothing. Making the event state its own scope is what allows a
relay to be a relay: it forwards two fields unchanged and its `204` means
exactly what the edge's did.

Note also that this field is this profile's own, not RFC 9875's. It is
provisional in the same sense and for the same reasons as the well-known
path it appears on (§5.1), and would be among the first things retired by
convergence on a standardized out-of-band mechanism.

#### 5.2.2 Authorization is per named origin

Because the caller now names the origin rather than demonstrating it by
where it connected, a consumer MUST NOT treat authentication as
sufficient on its own. A consumer MUST reject, with `403 Forbidden`, an
otherwise well-formed request whose `RADIS-Invalidation-Origin` names an
origin the authenticated principal is not authorized to invalidate for,
and MUST NOT apply any part of that request.

This requirement is not optional bookkeeping, and it is the price of
§5.2.1. Under the previous scoping rule the transport did this work
implicitly: a caller could only ever affect the origin it had managed to
address. Naming the origin removes that accident, so the check has to
become explicit — otherwise a principal authenticated for one tenant
could name another tenant's origin and invalidate its content, which is
precisely the cross-tenant denial-of-service primitive §7.2 exists to
forbid. A consumer that cannot determine what a principal is authorized
for MUST reject the request rather than assume.

A consumer MUST NOT apply an invalidation to any origin other than the one
named, and MUST NOT widen the named origin — a request naming
`https://shop.example` never touches `http://shop.example`,
`https://other.example`, or `https://shop.example:8443`.

### 5.3 Response

- On success, the endpoint MUST respond `204 No Content`.
- On a malformed `Cache-Group-Invalidation` header (per the parsing rules
  in §3.3.1), the endpoint MUST respond `400 Bad Request`.
- On a missing or malformed `RADIS-Invalidation-Origin` header — absent,
  not a valid RFC 9651 String, or not a serializable URI origin — the
  endpoint MUST respond `400 Bad Request`. A consumer MUST NOT fall back
  to the request's own URI origin, or to any other default: an event whose
  scope cannot be determined has no correct interpretation, and guessing
  one is how the failure §5.2.1 describes becomes silent again.
- On an authentication or authorization failure, the endpoint MUST respond
  `401 Unauthorized` or `403 Forbidden`, as appropriate, per RFC 9110's
  existing status code semantics. **Either status is conformant** for a
  rejected credential (missing, malformed, or wrong) — this profile does
  not mandate which of the two a consumer chooses. It MUST NOT respond
  `204` or otherwise indicate success. A `401` response SHOULD carry a
  `WWW-Authenticate` challenge (RFC 9110 §11.6.1) naming the scheme the
  endpoint expects.
- **Authentication precedes parsing.** A consumer MUST check the request's
  authentication before parsing the value of the `Cache-Group-Invalidation`
  header. Concretely: a request that fails authentication MUST receive
  `401`/`403` regardless of whether its `Cache-Group-Invalidation` value is
  well-formed or malformed — an unauthenticated caller MUST learn nothing
  about the field's validity from the response it receives. This ordering
  exists so a `400 Bad Request` response can never become an oracle for
  probing valid group syntax without a credential.
- This profile does not require the response to enumerate which caches, if
  any, actually held and evicted entries for the named groups. `204` does
  not report *how much* was invalidated; §5.3.1 defines exactly what it
  does promise.

#### 5.3.1 What `204` promises: the observable fence

`204 No Content` on this endpoint is not an acknowledgment of receipt. It
is a statement about work already done, and this section pins the fence
precisely, because "accepted, and will be propagated" is a promise two
competent implementations can satisfy in mutually incompatible ways — one
applying the invalidation before answering, the other queueing it and
answering immediately.

**Normative rule.** Before a consumer sends `204` to an out-of-band
invalidation request, it MUST have **applied** the invalidation to its own
stored responses, such that the effect is observable on the next request
that consumer serves. Concretely, for every response stored by that
consumer at the moment the `204` is written, and belonging to any group the
request named: that response MUST NOT be served to satisfy any subsequent
request without successful revalidation (§3.3.6 rules 1–2). A consumer that
returns `204` and then applies the invalidation asynchronously — even
microseconds later, even reliably — is **not conformant**: a producer that
has just received `204` and immediately issues a `GET` must not receive an
invalidated stored response without successful revalidation. Successful
revalidation can confirm unchanged bytes; this fence does not promise that
every origin or backend replica already reflects the application's mutation.

This is a **cache-reuse fence**, not a barrier that drains or cancels
outstanding responses. An origin response already in flight when the
invalidation is accepted MAY finish serving its original request, including
after `204`. That permission does not extend to reusing it for a request
received after the acknowledgment. Work begun before invalidation MUST NOT
restore a matching entry's servability (§3.3.6 rule 6); a later request needs
successful validation or a new origin fetch begun after invalidation.
The rule constrains **this consumer**, not the world:

- It says nothing about other caches, peers, or downstream tiers. §9's
  "multi-cache consistency is out of scope" is unchanged; a consumer cannot
  promise what a cache it does not control has done.
- It says nothing about *how* the invalidation is implemented. Marking an
  entry unusable, bumping a generation counter, and evicting outright all
  satisfy it equally (§3.3.6 rules 1, 4). Merely queuing that work before
  answering `204` does not satisfy the fence.
- It does not recall bytes already sent to a client or require cancellation
  of the original in-flight response. In-flight work remains subject to the
  storage and reuse restrictions above.
- It does not require the work to be durable across a restart. This is a
  cache; a restart that loses the stored responses has also satisfied the
  invalidation.

A consumer that cannot meet this fence MUST NOT answer `204`. It should
answer `503` (with `Retry-After` where it can estimate one) and let the
caller retry — a producer's transactional outbox can retry an invalidation
safely, because invalidation is idempotent, but it cannot recover from an
acknowledgment that was not true.

**Composition with a fan-out relay.** A component that accepts an
invalidation and forwards it to several edges — `radis-sync` in this
project — is a consumer of this endpoint and a producer of it at once. It
MUST forward the `RADIS-Invalidation-Origin` field it received, unchanged,
to every edge, and MUST NOT substitute its own origin or an edge's: the
relay is a transport for somebody else's event, and rewriting the scope
would make each hop's `204` a promise about a different namespace than the
one the producer asked about. Its own `204` therefore carries this same
fence, which for a stateless relay means: it MUST NOT answer `204` unless
every edge it is required to reach answered `204` first. That is the only way its acknowledgment can mean what
this section says, since the relay stores nothing itself and its `204` is
entirely a claim about the edges behind it. Any other outcome — an edge
that timed out, was unreachable, or answered anything other than `204` —
MUST produce a non-`204` response from the relay, so that the caller's
outbox retains the intent and retries. Note the exactness: a relay that
accepted any `2xx` from an edge as success would be acknowledging a fence
that the profile only attaches to `204`, and `200` from a misrouted
endpoint or an intervening proxy is exactly the failure that mistake
cannot distinguish.

Together with §3.3.6 rule 6, the acknowledgment fences subsequent cache
reuse and prevents earlier work from undoing the invalidation. It does not
guarantee that every response completing after `204` carries new bytes.

Exercised by `conformance/behavior/bhv-07-out-of-band-invalidation.json`,
whose authorized call is followed immediately by a `GET` that must reach
the origin, and `bhv-12-invalidation-fences-an-in-flight-fill.json`, which
holds an earlier origin response across acknowledgment and checks that
later requests reuse only a response fetched after invalidation. `bhv-12`
allows the original request to finish with its in-flight response or a
newly fetched one; it does not require a consumer to return the old bytes.

### 5.4 Authentication

Authentication of this endpoint is a MUST, not a SHOULD: an unauthenticated
invalidation endpoint is a denial-of-service primitive against every cache
downstream of it (see §7). This profile does not mandate a specific
authentication scheme — operators MAY use a bearer token, mutual TLS, a
signed request, or any HTTP-native authentication mechanism defined by RFC
9110 or its companions — but a consumer's endpoint MUST reject any request
that does not authenticate as a principal the origin has explicitly
authorized to invalidate its groups. There is no default-open mode; an
endpoint that cannot yet enforce authentication MUST NOT be exposed at all.

## 6. Experimental extensions (non-normative)

This section is explicitly **non-normative**, with one named exception
below. Absent that exception, nothing here is part of v0.1 conformance, has
conformance vectors, or should be relied on for interoperability. It
exists to document direction, not to define a contract.

RADIS's longer-term scope includes **origin admission**: a set of
behaviors an edge can perform on the origin's behalf under load or failure
— serving stale content beyond the `stale-*` windows already defined in
§3.1 as a deliberate overload response, collapsing concurrent requests for
the same uncached resource into one origin fetch, queuing requests against
a concurrency budget, or rejecting requests outright with a response the
origin has pre-approved. These are not caching directives in the RFC 9111
sense — they are about origin protection, not response freshness — and
they do not have IETF-standardized header syntax at this time.

Because they are not standardized, they are deliberately excluded from the
public API surface of the reference `radis-core` crate today, and
excluded from this profile's conformance vectors.
Should a stable syntax emerge (through experimentation in this project or
through a future standards effort), it will be promoted into the normative
profile in a subsequent version, with its own conformance vectors, not
folded in silently.

**Reference-implementation note (non-normative, 2026-08-11).** The
reference edge (`edge/radis-edge`) now implements local queuing against a
concurrency budget and local load shedding as an opt-in, experimental
capability (`--origin-max-inflight` and related flags; see
`edge/radis-edge/README.md`, "Origin admission (experimental)"). This is
an implementation experiment within the scope this section already
anticipated, not a promotion like the one below: it remains non-normative,
carries no conformance vectors, and is outside Consumer Profile 0.1 —
`radis-check`'s conformance run uses a reference edge started without
these flags. It exists to give this section's "should a stable syntax
emerge" clause somewhere real to emerge from.

**Exception: single-flight request collapsing (promoted, 2026-08-11).** One
narrow slice of this section is no longer non-normative. §7.1 depends on a
cache being able to keep a hot, invalidated group to one origin request
*per key* rather than one per client — a guarantee no cache can offer if it
forwards every concurrent miss for the same key independently. §7.1 now
states that dependency explicitly, as a consumer-profile MUST, with its own
conformance coverage in `conformance/behavior/`. Everything else in this
section — serving stale content as a deliberate overload response beyond
the `stale-*` windows, queuing against a concurrency budget, and load
shedding — remains non-normative, has no conformance vectors, and is
unaffected by this carve-out.

## 7. Security considerations

### 7.1 Invalidation amplification

A single invalidation event can be extremely cheap to send and extremely
expensive to service: naming one group can evict or force revalidation of
an unbounded number of stored responses across every cache that observed
that group's membership. This asymmetry makes invalidation itself a
potential denial-of-service vector, independent of whether the invalidation
is "legitimate": an attacker (or a bug) that can trigger repeated
invalidation of a hot group can force a cache stampede against the origin
as every previously-cached response is revalidated at once.

**Single-flight collapsing on cold same-key concurrency is a MUST for
consumer-profile conformance.** When a cache receives N concurrent requests
for the same not-yet-cached key — whether because nothing has ever been
stored for it, or because a group invalidation has just made the stored
entry unusable (§3.3.6) — it MUST NOT forward more than one of those N
requests to the origin as a distinct origin request; the remaining N−1
MUST be satisfied by, or made to wait on, the outcome of that single
request. The observable contract: **N concurrent *equivalent* requests for
the same uncached key result in at most one origin request** when that
request obtains a reusable response; when it fails, the recovery paragraph
below governs, and states the bound that applies instead. This is the
specific
behavior §6's non-normative "origin admission" discussion excludes from
conformance generally, carved out here because the rest of this section
assumes it: a hot invalidated group's revalidation cost is bounded by the
number of *keys* in the group, not the number of concurrent *clients*,
only if collapsing holds. Exercised by
`conformance/behavior/bhv-13-collapse-invariant.json`.

**"Equivalent" is load-bearing, and this paragraph defines it.** Single-
flight applies to concurrent *cache-eligible retrieval requests whose
origin-facing question is the same*. Two requests that select the same
representation but ask the origin different questions are not
interchangeable, and a cache that answered one from the other's in-flight
result would be violating a different rule to satisfy this one. Three
classes of request are therefore **not** equivalent to an ordinary `GET`,
and a consumer MAY forward each on its own behalf without violating this
section:

1. **A request carrying its own preconditions** (`If-None-Match`,
   `If-Modified-Since`). Two concurrent requests may name different
   validators — `If-None-Match: "v1"` and `If-None-Match: "v2"` — and the
   `304`-or-`200` answer belongs to the client that asked. A cache does not
   get to substitute a representation it happens to be fetching for the
   conditional answer a client was owed.
2. **A request with `Cache-Control: no-store`.** It has forbidden this
   cache from storing anything about it; satisfying it from a shared
   in-flight fetch destined for the store is not a smaller version of that
   promise.
3. **A request with `Cache-Control: no-cache`.** RFC 9111 forbids
   satisfying it from a stored response without successful validation *on
   the origin*, and consuming an in-flight answer that some other request
   triggered is exactly that reuse wearing a different hat.

This is a clarification of what the requirement has always meant, not a
weakening of it. A consumer that collapsed any of the three into a shared
fetch would be conformant with this sentence and non-conformant with the
rule the exception exists to protect. What a consumer MUST NOT do is treat
ordinary, equivalent concurrent `GET`s as distinguishable in order to
escape the requirement — the burst in `bhv-13` is one hundred requests
that ask the origin the identical question, and one origin request is the
only conformant answer to it.

**Request eligibility.** A consumer MAY conservatively forward `Range`,
`If-Range`, or credential-bearing requests separately when it cannot
establish eligibility for shared reuse and equivalence with another
request. Such requests are outside the mandatory cold-fill collapsing
requirement in that circumstance. A request is *credential-bearing*, for
this section, when it carries an `Authorization` header field (RFC 9110
§11.6.2): the request field RFC 9111 §3.5 makes a condition on storing
and reusing a response in a shared cache, and the reason identical URLs
are not sufficient for sharing. `Cookie` is not credential-bearing in this
sense. RFC 9111 places no request-side restriction on shared reuse for it,
so whether two requests that carry cookies ask the same question is
decided as for any other request; an origin that personalizes a response
by cookie says so on the response — `private` or `no-store`, which forbid
shared storage, or a `Vary` naming `Cookie`, which makes each selected
representation a distinct origin computation under the secondary-key
paragraph below — and the re-evaluation in the next paragraph applies
those rules before any reuse. This permission describes what a consumer
may do; it does not prohibit range-aware or authorization-aware collapsing
by a consumer that can establish eligibility.

Waiting for an existing fetch does not establish permission to reuse its
result. Before answering a waiter, the consumer MUST re-evaluate the
request against the resulting representation, including selection,
authorization-related reuse restrictions, request conditions, freshness
and invalidation state. A partial or personalized response therefore never
satisfies a request that it could not have satisfied from storage.

**Failure recovery.** While a response-acquisition attempt for an
equivalence class remains active, eligible waiters MUST NOT start a
duplicate acquisition for that class. A successfully obtained reusable
response MUST satisfy eligible waiters without unnecessary additional
origin requests. If an attempt fails, or its result cannot legally satisfy
a waiter, further necessary attempts MAY occur under a bounded recovery
policy. A waiter timing out while the original attempt remains active MUST
NOT create a concurrent duplicate merely because its wait expired. This
profile does not fix the number of recovery attempts, the deadline, or the
status a consumer gives a request its recovery policy ends: those belong
to the implementation, which reports them truthfully under §3.4 rule 1 —
in particular, an answer the consumer synthesizes itself is not a response
reused from a collapsed request, and RFC 9211 §2.6 reserves `collapsed` for
one that was. "At most one origin request" in the contract above is a
statement about a burst whose acquisition succeeds, not a bound on how
many attempts an origin outage may see over time.

Implementers should also read this as the profile declining to make a
topology claim. The requirement binds *a cache* — one consumer, deciding
what to forward. It says nothing about whether two independently operated
caches, or two points of presence that do not share state, may each
forward once for the same resource; §9's exclusion of multi-cache
consistency governs there, and a distributed consumer that collapses
within each instance satisfies this section.

"Key" above is the cache key **including secondary selection** (RFC 9111
§4.1): where a resource has several representations, selected by the request
header fields its responses nominate with `Vary`, the requirement applies
**per selected representation**. N concurrent requests that select the same
representation still result in at most one origin request; N concurrent
requests that select *different* representations are N distinct origin
computations, and a cache may forward one per selected representation
without violating this section. This clarifies the unit the requirement is
counted in; it does not weaken same-representation collapsing, and a cache
MUST NOT satisfy a request from a stored response its selecting fields do
not match. While a resource's `Vary` schema is not yet known to the cache —
nothing at all is stored for the primary key, so no request can be
attributed to a representation yet — every one of those N requests is "for
the same uncached key" in the only sense the cache can determine, and the
requirement therefore applies to the burst as a whole: one origin request,
whose response reveals the schema.

Consumers (caches) SHOULD rate-limit how frequently a single group, and how
frequently invalidation traffic in aggregate, can force revalidation
against a given origin, and SHOULD prefer graceful revalidation (mark
stale, refetch on next access — which the MUST above already guarantees is
collapsed) over synchronous mass eviction where the deployment supports it.
Producers SHOULD avoid designs that map a single, frequently-changing,
user-facing input directly onto a widely-shared group (see §7.3).

### 7.2 Origin scoping is a MUST

Group names are opaque strings scoped to the URI origin that declared them
(§2, §3.3.3). A consumer MUST key every stored group membership and every
invalidation fence by at least `(URI origin, group name)`, where URI origin
is the RFC 9110 §4.3.1 scheme, host and normalized port tuple. A response's
`Cache-Groups` memberships belong to the effective request URI's origin.
A piggybacked `Cache-Group-Invalidation` belongs to the unsafe request's URI
origin; an out-of-band invalidation belongs to the URI origin its
`RADIS-Invalidation-Origin` field names (§5.2.1), which the consumer MUST
have authorized that caller for (§5.2.2) — never to the origin of the
endpoint request that carried it, which in any deployment with a relay in
front is not the application's origin at all. Neither binding may affect another URI origin, even
when one application server or one cache process answers for both, and even
when both chose the same group string.

An implementation MAY use an authorization boundary stricter than URI
origin, but it MUST NOT use one broader than URI origin. This is the single
most important security property in this profile — without it, the
invalidation mechanism becomes a cross-tenant denial-of-service primitive
by construction, and the naming convention in §4 (which encourages an
app-prefix specifically to reduce accidental collision) is not a substitute
for it. Authentication remains independently mandatory (§7.4): origin
scoping limits what an accepted event can touch; it does not prove that the
caller was authorized to send that event for the named origin.

### 7.3 User-input-derived group names

It is tempting, and often correct, to derive a group name from a database
identifier (`article:9281`). It is dangerous to derive one directly from
unsanitized user input without going through an identifier: a group name
built from free-form text (a search query, a display name, a URL path
segment supplied by the client) gives whoever controls that input partial
control over cache topology. At minimum this can cause accidental
collisions between unrelated pieces of content sharing a group; at worst,
combined with a naming or authorization gap elsewhere, it can let one
user's actions invalidate or (if the input also reaches a vendor
compatibility header, §3.3.5) desynchronize another user's cached content.
Producers SHOULD derive group names from stable, application-controlled
identifiers, and SHOULD treat any user-input-derived group name as
requiring the same validation rigor as user input that reaches a query
string or a file path.

### 7.3.1 Group names are metadata, not secrets

§7.3 is about what an attacker can put *into* a group name. This section is
about what anyone can read *out* of one, which is a separate risk and
easier to get wrong because nothing fails when you do.

A group name is observable. It travels in a `Cache-Groups` response field
to every client that receives the response and every intermediary on the
path; it appears in proxy and CDN access logs, in traces, and in whatever
observability pipeline an operator runs; and where §3.3.5 vendor
compatibility is enabled it is copied into a vendor's tag field and thereby
into that vendor's control and data planes. None of those places is a
confidential store, and this profile provides no mechanism that would make
one of them confidential.

Producers therefore **MUST NOT** place secrets, credentials, or personal
data in group names, and **SHOULD** treat every group name as though it
will be read by someone outside the application:

```
good:                        bad:
  product:9281                 user:alice@example.com
  catalog:summer-2026          session:eyJhbGciOiJIUzI1NiJ9...
  tenant:4417                  password-reset:8f21a0c3
  cart:c_8f21a0                order:visa-4111111111111111
```

Note the shape of the good column: a stable, opaque identifier the
application already uses internally, carrying no meaning to a reader who
does not already have access to the record it names. `cart:c_8f21a0` is
fine because `c_8f21a0` is an opaque handle; `cart:alice@example.com` is
not, and the difference has nothing to do with how the group is used.

Hashing does not fix a low-entropy input. A group name derived by hashing
an email address, a phone number, a postcode, or a customer number is
recoverable by anyone who can guess candidates and hash them, which for
these value spaces is cheap. If the underlying value must not be
observable, do not derive the group name from it at all — derive it from an
internal identifier that has no meaning outside the system.

Note also that this is a confidentiality concern and not only a privacy
one: group names describe an application's dependency structure. A reader
who collects them learns which responses change together, which is
information some deployments would rather not publish. That is usually an
acceptable trade for the mechanism's benefits, but it should be a decision
rather than a surprise.

### 7.4 Authentication on the out-of-band endpoint

Restated from §5.4 because it belongs here as well: the out-of-band
invalidation endpoint MUST be authenticated. Combined with §7.1, an
unauthenticated (or weakly authenticated) invalidation endpoint is not just
an information-disclosure or integrity concern — it is a direct,
low-effort amplification attack against every cache that trusts the
producer's invalidation events. Operators MUST treat the credential or
mechanism that authorizes calls to this endpoint with at least the same
care as a credential that could mutate application data, since its effect
— forced mass revalidation against the origin — can be comparably
disruptive.

## 8. Conformance

An implementation "implements this profile" for a given role by passing
the relevant conformance vectors in `conformance/`. There is no single
"RADIS conformant" badge; conformance is claimed per role and, for the
producer role, per header mechanism.

### 8.1 Producer conformance

A producer implementation (typically a library embedded in an application,
or an application itself) claims conformance to a header mechanism in §3 by
correctly implementing that mechanism's emission rules and passing every
case in the corresponding vector file:

- `Cache-Control` and `CDN-Cache-Control` emission: `emission-cache-control.json`.
- `Cache-Groups` and `Cache-Group-Invalidation` emission:
  `emission-cache-groups.json`.
- Vendor compatibility emission (§3.3.5), for whichever compatibility
  profile(s) it supports: `emission-vendor.json`.

A producer MAY claim conformance to a subset of these files (for example, a
minimal implementation that never emits vendor headers need not pass
`emission-vendor.json`), but MUST NOT claim conformance to a file for which
any case fails.

### 8.2 Consumer conformance

A consumer implementation (typically a cache or edge) claims conformance to
the parsing side of §3.3 by passing every case in `parsing-groups.json`,
including its `expect_error` cases — a consumer that fails to reject
malformed input is not conformant even if every valid case parses
correctly, because §3.3.1's parsing rules are only meaningful if the error
cases are also enforced.

A consumer MAY additionally implement the emission side (for example, to
re-emit `Cache-Groups` while proxying), in which case it MUST also satisfy
§8.1 for whatever it emits.

Parsing the static suite is necessary but not sufficient for the named
claim "RADIS Consumer Profile 0.1": that name additionally requires the
behavioral scenarios in `conformance/behavior/`, in full. §8.4 defines the
complete required artifact set and the conditions under which the name may
be used.

### 8.3 What a vector run means

Each conformance file is a self-contained suite: a `suite` name, a `spec`
citation, and a list of `cases`. For emission suites, a passing run means:
constructing the given `policy` object (Appendix A) and running it through the
implementation's emission logic produces headers whose names and values
are byte-for-byte identical to every entry in `expect`, and produces no
additional header from the set this profile defines (`Cache-Control`,
`CDN-Cache-Control`, `Cache-Groups`, `Cache-Group-Invalidation`, and any
vendor header named in the case's `compat` list) beyond what `expect`
lists. A header absent from `expect` MUST be absent from the output.

For the parsing suite, a passing run means: parsing the given `header`
string produces exactly the `expect_groups` list (in order) for cases that
declare it, or produces an error for cases that declare `expect_error:
true` — an implementation that returns a plausible-but-wrong group list
for an `expect_error` case has not passed that case.

#### 8.3.1 Which artifact is authoritative

`radis-http` (the reference codec crate) includes a test that loads every
file in `conformance/` and asserts the above; `tools/radis-check` does the
same for the behavioral scenarios. Both are **reference runners**: they are
the first implementations of this document's checks, not the definition of
them.

**This document's normative prose defines the observable semantics of the
profile.** Vectors, scenarios, schemas and runners exist to *test* an
implementation against that prose. They never define it. Concretely:

1. If a conformance vector's expectation contradicts a normative rule in
   §3 through §7, **the vector is wrong**. Fix the vector.
2. If a reference runner's behavior contradicts a normative rule in §3
   through §7, **the runner is wrong**. Fix the runner.
3. If a vector does not conform to Appendix A's required shape, **the vector
   is wrong**. If a JSON Schema in `conformance/schema/` (or
   `conformance/behavior/schema.json`) contradicts Appendix A, **the schema
   is wrong**. Fix the defective artifact; neither can override the
   appendix.
4. If a *second*, independent runner and a reference runner disagree about
   what an artifact means, that is evidence the artifact or its
   documentation is ambiguous. Resolve it against this document's prose and
   then make the artifact say what the prose says.

An implementer who finds such a disagreement should report it as a defect
in the artifact rather than implementing the artifact's reading, and no
implementation is non-conformant for behaving as this document requires
while a defective artifact says otherwise.

A previous revision of this section said the opposite — that the reference
Rust runner's logic, not this prose, was authoritative "pending a
documentation fix." That inverted the profile's own premise: a
language-neutral contract whose meaning is defined by one language's test
code is not language-neutral, and an independent implementer had no way to
know which artifact wins. The inversion is **withdrawn** (see the Changes
section, 2026-08-11 entry).

### 8.4 Claiming "RADIS Consumer Profile 0.1"

§8.1 and §8.2 define conformance per role and, for producers, per header
mechanism — deliberately, so a producer that emits no vendor headers can
still make a precise, honest claim. "RADIS Consumer Profile 0.1" is
different: it is a **single named claim about a running cache**, and it is
therefore all-or-nothing. This section defines exactly what has to be true
before that name may be used, so that a partial run can never be presented
as the profile.

**What the claim asserts, and what the artifacts are.** A "RADIS Consumer
Profile 0.1" claim asserts satisfaction of **every applicable normative
MUST and MUST NOT in this document**. The conformance artifacts listed
below are *mandatory evidence* for that assertion — they are not an
exhaustive proof of it, and passing them is not the definition of it. This
matters in two directions. An implementation that special-cased the suite
while violating the prose would be non-conformant and its claim false, no
matter what the runner printed (§8.3.1, and the Authority note at the head
of this document). And when a normative rule turns out to have no
discriminating test — which has happened in this profile's own history, and
was found by audit rather than by the suite — the missing test is a gap in
the evidence, not a licence to violate the rule.

**What the claim does not assert.** Consumer Profile conformance is not a
certification of exhaustive RFC 9111 compliance. This profile delegates
baseline HTTP caching behavior to RFC 9111 and constrains only what §3
through §7 name; RFC 9111 remains authoritative for everything beyond the
behavior exercised here, and a great deal of it is deliberately not
exercised — the full `only-if-cached`, `min-fresh`, `max-stale` and
request `max-age` family, for instance, is baseline RFC 9111 behavior this
profile neither restates nor tests. A cache can hold this profile's claim
honestly and still have RFC 9111 bugs outside it. Anyone reading a PASS as
"this cache implements HTTP caching correctly" is reading more into it than
it says.

An implementation MAY claim "RADIS Consumer Profile 0.1" if and only if all
of the following hold:

1. **Parsing suite, complete.** Every case in `conformance/parsing-groups.json`
   passes, including every `expect_error` case (§8.2).
2. **Behavioral suite, complete.** Every scenario in
   `conformance/behavior/` whose `required` field is `true` passes. The
   required set is the *whole* required set as published in that directory
   for the version being claimed — not a filtered subset, not a
   locally-edited copy, and not a run in which a required scenario was
   skipped for want of a credential or capability.
3. **One implementation build and configuration.** Every artifact above
   passes against the same implementation build and the same effective
   configuration. The behavioral suite runs against the live cache; the
   static suite runs through that implementation's parser adapter, because
   a language-neutral black-box HTTP runner has no portable way to call an
   arbitrary cache's internal parser. Results assembled from differently
   built or differently configured implementations are not a profile claim.
4. **Unmodified artifacts.** The artifacts are the published ones for the
   claimed version. An implementation that runs modified scenarios or
   vectors MUST NOT describe the result as this profile; it MAY of course
   report it as something else, clearly labeled.
5. **Reported completeness.** The claim states the artifact-set identifier
   (§8.5) it was produced against and the count of required scenarios that
   ran and passed, so that a reader can tell a complete run from a partial
   one without rerunning it.

A run that does not satisfy all five is not a "RADIS Consumer Profile 0.1"
pass, whatever a tool prints. In particular: a filtered run
(one scenario, one family), a run against custom scenario files, and a run
in which a required scenario was skipped are each, individually,
disqualifying — and conformance tooling MUST NOT label any of them with
this profile name. Tooling SHOULD label them explicitly as partial or
custom runs instead.

`radis-check` is the reference runner for the behavioral phase only. A
complete run may label itself **"RADIS Consumer Behavioral Suite 0.1:
PASS"**, but it MUST NOT label that result as the named Consumer Profile
unless a composite, implementation-specific report has also executed and
passed `parsing-groups.json` under the conditions above. A standalone
behavioral report SHOULD state that the full profile is not evaluated, so a
human reader does not have to infer the missing phase from documentation.

The current set contains 22 required scenarios and two optional capability
checks: `bhv-10` (stale-if-error) and `bhv-11` (stale-while-revalidate).
RFC 5861 permits these behaviors; its permission does not require a consumer
to implement either. A baseline pass alone supplies no evidence of stale-serving
support. Report each claimed capability's scenario result separately; the
reference edge's validation requires both optional checks to pass. The prohibition
on serving invalidated responses remains required even when stale serving is used.

Optional (`required: false`) scenarios do not affect the claim. They are
reported, and their failures are reported, but a consumer that fails only
optional scenarios has still passed the profile — which is what "optional"
has to mean if the word is to carry any weight.

This section governs the *name*. Nothing here weakens §8.1/§8.2: a
consumer may still truthfully report partial conformance to individual
mechanisms, and should, whenever that is what it has.

### 8.5 Artifact-set identifiers and composite evidence

§8.4 condition 5 requires a claim to name the artifact-set version it ran
against, so a reader can tell a complete run from a partial one. "0.1" alone
is not precise enough for that: this document's own conformance artifacts
have changed several times, additively, since v0.1 was first named (see
Changes), so two claims can both cite "0.1" while covering different case
counts. This section defines what a claim must actually name, and how the
two required halves in §8.4 are reported together.

**Artifact-set identifier.** A claim's artifact-set identifier is:

- the `radis-spec` release tag its artifacts were checked out at (e.g.
  `v0.1.0`), once this specification is published from a tagged repository;
  or, until a tag exists, or in addition to one,
- the artifact-set digest: a SHA-256 digest computed over the canonical
  conformance artifacts, so the identifier is exact even when no tag exists
  yet or a tag's own scope is ambiguous. The digest recipe:

  1. The canonical artifact set is `conformance/parsing-groups.json` plus
     every file directly inside `conformance/behavior/` matching
     `bhv-*.json` — every scenario file; `schema.json` and `README.md` are
     excluded, matching what `tools/radis-check` already treats as
     canonical (its build embeds exactly this glob).
  2. Take each artifact's path relative to `conformance/`, with `/` as the
     separator, and sort the set byte-wise ascending by that relative path.
  3. Feed a SHA-256 hash, in that sorted order, for each artifact: the
     UTF-8 bytes of its relative path, one `\n` (0x0A) byte, the artifact's
     raw file bytes exactly as stored (no re-encoding or whitespace
     normalization), and a trailing `\n` (0x0A) byte.
  4. The digest is the resulting output, hex-encoded lowercase and written
     as `sha256:` followed by the 64 hex characters.

  Worked example: the artifact set this revision of the document ships with
  — 46 cases in `parsing-groups.json` and the 24 `bhv-*.json` scenarios —
  digests to
  `sha256:6a9aff92cd744a90571ab5d0fe99d4d575c2af8d154e68962c88a32e5844c017`.
  A reader who recomputes a different value is looking at a different
  artifact set, which is exactly what this identifier exists to make
  visible. `conformance/validate.py` recomputes this digest and fails if any
  digest published in the specification or in `conformance/README.md` has
  gone stale.

A claim MUST name at least one form. If it names a tag, it SHOULD also name
the digest, because a tag alone does not tell a reader which additive
artifact set it pointed to at claim time without re-fetching history.
`conformance/schema/composite-report.schema.json`'s `artifact_set.identifier`
and `artifact_set.digest` fields exist for exactly this.

**Composite evidence convention.** §8.4 requires an implementation to run
the parsing suite and the behavioral suite against one build. Nothing
before this section says how to *report* that composite fact, and no tool
in this project can currently verify it from outside the implementation
under test: `radis-check` observes only the live behavioral half (§8.4,
last paragraph). A full "RADIS Consumer Profile 0.1" claim is therefore a
**composite evidence document**, shaped by
`conformance/schema/composite-report.schema.json`, stating:

a. **Behavioral result.** A PASS of every required canonical scenario in
   `conformance/behavior/` for the identified artifact set, from a runner
   separate from the implementation under test: the project-authored
   `radis-check`, or a reimplementation executing the same published
   scenario files. Code separation does not establish independent authorship
   or rule out a shared interpretation error.
b. **Static parsing result.** All 46 cases in `parsing-groups.json`
   executed through the implementation's *own* parser via an
   implementation-specific adapter (§8.4 condition 3) — feeding each
   case's `header` value to that parser and comparing its outcome against
   `expect_groups` / `expect_error` exactly as §8.3 defines a pass —
   reported per case `id`, not as one aggregate boolean.
c. **Same-build attestation.** A statement that (a) and (b) ran against the
   same implementation build and effective configuration, naming that
   build (version, commit, or equivalent).
d. **Artifact-set identifier**, as defined above.

This is self-attested evidence in a defined, machine-checkable format — not
a third form of automated verification. That is exactly what makes it
independently checkable: a human reviewer or a CI job can read one JSON
document, see which build, which case IDs, and which runner produced each
half, and re-run either half to check the claim, rather than trusting an
opaque PASS. `radis-check`'s `RADIS Consumer Profile 0.1: NOT EVALUATED` line is
correct and stands on its own — including after this section — unless and
until a composite report conforming to it accompanies a given claim; this
section does not give the checker, or anything else, a way to verify (b) or
(c) from outside the implementation.

### 8.6 Implementing this profile independently

This profile exists to be implemented by people who have never spoken to
its maintainers. Nothing here requires permission, registration, or
coordination.

An implementation in any language, by anyone, is a first-class
implementation of this profile. The Rust crates that accompany this
document are a reference — evidence that the profile is implementable
cleanly — not its definition (§8.3.1). Two independent implementations
that satisfy this document interoperate because they satisfy this
document, not because they share code.

**What is most useful to implement.** This is an observation, not a rule.
The profile reaches applications through producer libraries written in the
languages those applications are written in; it reaches infrastructure
when caches and proxies people already operate learn to honor it; and its
conformance artifacts are most convincingly validated by a checker written
by someone who did not write them. Each of those extends the profile's
reach further than another reference edge would — though another edge is
welcome too.

**Extending.** Add whatever capabilities you like. One constraint is what
lets independent implementations interoperate at all: an extension MUST
NOT change the observable meaning of a field this profile defines. Use
field names of your own for semantics of your own. This profile already
requires unknown parameters on its own fields to be ignored (§3.3.1), so
there is room to experiment without breaking a peer.

**Naming.** Call your project whatever you like; descriptive use of the
name is welcome and needs no permission. What carries a specific meaning
is a *claim of conformance* (§8.1, §8.2, §8.4) — and it is specific for
the benefit of implementers rather than of maintainers: if any
implementation could claim conformance without passing, then passing
would tell a reader nothing, and an implementer who did the work would
get no credit for having done it.

**When this document is unclear.** If two careful readers can read a
requirement two ways, that is a defect in this document, not in either
reading. Report it — questions and ambiguities as a discussion, defects
as an issue, on the specification repository
(`github.com/openradis/radis-spec`). Clarifications, and the vectors that
pin them down, are how this profile has improved so far (see Changes) and
how it will continue to.

## 9. Out of scope

- **Multi-cache consistency.** This profile describes how an origin
  communicates policy and invalidation intent to caches that observe it; it
  makes no guarantee about convergence time or ordering across multiple,
  independently operated caches, and defines no synchronization protocol
  between caches. RFC 9875 itself scopes its invalidation mechanism this
  way — see RFC 9875 generally — and this profile inherits that scoping
  rather than widening it.
- **Rendering and templating.** Nothing in this profile concerns how a
  response body is produced.
- **Transport security.** TLS configuration, certificate management, and
  connection-level security are unrelated concerns handled below this
  profile in the stack.
- **DNS and request routing.** Which cache or origin instance a request
  reaches is outside this profile; it only concerns what happens once a
  request and response meet a cache that implements it.
- **Placement and capacity planning.** How many cache nodes an operator
  runs, where, and how they are provisioned is an operational decision this
  profile has no opinion on.
- **Origin admission behaviors** (serve-stale-under-load, queuing, load
  shedding). These are covered non-normatively in §6 and explicitly
  excluded from v0.1 conformance ("RADIS Consumer Profile 0.1", §8.4).
  Single-flight request collapsing on cold
  same-key concurrency is the one exception: §7.1 makes it a MUST for
  consumer-profile conformance, with the exact scope of that carve-out
  stated in §6; the broader origin-admission behaviors above remain
  non-normative.
- **Vendor purge/configuration APIs.** This profile defines header
  emission compatible with vendor conventions (§3.3.5); it does not define,
  and no compliant implementation bundles, a client for any vendor's
  control-plane API.

## Appendix A: the JSON policy shape used by conformance vectors

Conformance vector files (`conformance/*.json`) represent a delivery policy
as plain JSON so that implementations in any language can consume the same
fixtures without depending on this project's Rust types. This appendix is
authoritative for the files' JSON shape, subordinate to §3 through §7's
normative semantics. If a vector does not match this shape, the vector is
malformed and MUST be fixed. If its `policy` or `expect` contradicts a
normative rule, the vector is semantically wrong and MUST be fixed. A
vector's internal consistency never overrides either this appendix or the
profile rules, as §8.3.1 states.

```jsonc
{
  // One emission case. Stable, unique across every suite in
  // conformance/, kebab-case, prefixed by suite (e.g.
  // "cc-01-public-no-ttls" for a case in the emission-cache-control
  // suite). Intended as a machine-stable key for tooling and for
  // reporting failures in a non-Rust runner; "name" remains the
  // human-readable label and both fields are REQUIRED.
  "id": "cc-01-public-no-ttls",
  "name": "human-readable case name",

  "policy": {
    "cache": {
      // "public" | "private". REQUIRED unless no_store is true.
      "audience": "public",

      // OPTIONAL, default false. When true, every other "cache" field
      // is ignored by the emitter (see §3.1 rule 1).
      "no_store": false,

      // All TTL/window fields below are OPTIONAL, in whole seconds,
      // and omitted (not present, not null) when unset.
      "browser_ttl_secs": 30,
      "shared_ttl_secs": 600,
      "stale_while_revalidate_secs": 300,
      "stale_if_error_secs": 86400,

      // OPTIONAL booleans, default false.
      "must_revalidate": false,
      "immutable": false
    },

    // OPTIONAL, default []. Raw group name strings — NOT pre-escaped as
    // sf-strings; the emitter is responsible for sf-string quoting.
    "groups": ["article:42"],

    // OPTIONAL, default []. Same shape as "groups"; feeds
    // Cache-Group-Invalidation instead of Cache-Groups.
    "invalidates": []
  },

  // Vendor-compatibility suite only (emission-vendor.json): which
  // compatibility profiles to request for this case. Values match the
  // reference Compatibility enum: "CloudflareCacheTag",
  // "FastlySurrogateKey", "VarnishXkey".
  "compat": ["CloudflareCacheTag"],

  "expect": {
    // Exactly the set of headers (from the set this profile defines)
    // that MUST be present, with these exact values. A header this
    // profile defines that is not listed here MUST be absent from the
    // emitted output. See §8.3.
    "Cache-Control": "public, max-age=30",
    "Cache-Groups": "\"article:42\""
  }
}
```

Parsing cases (`parsing-groups.json`) use a different, smaller shape:

```jsonc
{
  // Stable, unique across every suite in conformance/, kebab-case,
  // prefixed by suite (e.g. "pg-01-single-valid-group" for a case in
  // the parsing-groups suite). See the note on "id" in the emission
  // case shape above; both fields are REQUIRED here too.
  "id": "pg-01-single-valid-group",
  "name": "human-readable case name",
  "header": "\"article:42\", \"articles:index\"",  // raw field value to parse

  // Present on success cases: the exact ordered list the parser must
  // produce.
  "expect_groups": ["article:42", "articles:index"]

  // XOR present on failure cases (mutually exclusive with expect_groups):
  // "expect_error": true
}
```

## Changes

### Conformance amendment (2026-10-09)

The maintainer authorized R01/R02/R03/R09: canonical reuse assertions no longer
require optional positive hit diagnostics; stale service has no required
diagnostic spelling; invalidation-error recovery has no scenario-selected
one-attempt cap; and the producer name-floor vector uses exactly 32 octets.
Body, origin-counter, no-invalidated-byte and false-hit controls remain.
This corrects artifact constraints against the existing prose, without changing
its normative requirements. The previous artifact identity was
`sha256:146c77191592d780ec40cc071943089160012fbce56dcb2c04d0df4ece22d69e`; the current identity is stated in §8.5.

This section is a changelog, not a versioned-contract surface; it exists so
that a reader who last read this document before a given date can find what
moved without diffing the whole file. Entries include additions, corrections,
and explicitly recorded withdrawals. Existing rule numbers in §3 through §9
are preserved; historical entries are not the current normative text.

### Editorial clarification (2026-09-28)

§8.5 now refers to every required canonical behavioral scenario in the
identified artifact set instead of retaining an obsolete count. It also
distinguishes runner/implementation code separation from independent
authorship. The applicable requirements, fixture contents, artifact digest
and composite-evidence boundary are unchanged. The current inventory is
computed by `conformance/validate.py`.

### v0.1 amendments (2026-08-11)

Three normative rules, ratified after they arose as judgment calls while
building the reference edge implementation (`edge/radis-edge`), have been
folded into this profile as first-class rules rather than left as
implementation notes:

- **§3.2.1 (new): stale-window fallback.** When `CDN-Cache-Control`
  governs a shared cache's freshness, `stale-while-revalidate` and
  `stale-if-error` fall back to `Cache-Control` when `CDN-Cache-Control`
  does not itself specify them. Framed explicitly as a RADIS compositional
  choice on top of RFC 9213, not as an interpretation of RFC 9213 itself,
  which defines no relationship between `CDN-Cache-Control` and the stale
  directives at all.
- **§3.3.1 rule 5 (new): fail closed on unparseable group metadata.** A
  cache MUST NOT store a response whose declared cache-group metadata it
  cannot parse according to the active RADIS profile. Extends the existing
  "reject malformed `Cache-Groups` in full" parsing rule (rule 1) to the
  storage decision for the response carrying it.
- **§3.3.6 (new): invalidation marks stale; it does not destroy.** A cache
  honoring group invalidation MUST treat it as "no longer fresh," not as
  deletion: an invalidated response remains eligible for `stale-if-error`
  serving within its window, and MUST NOT be served fresh or under
  `stale-while-revalidate`. States the profile's resilience philosophy —
  infrastructure degrades according to application intent — as a normative
  rule, with a degradation illustration.

Additionally, Appendix A now documents a stable `id` field on every
conformance case (alongside the existing `name`), to give non-Rust
conformance runners a stable, prefixed, kebab-case key to report failures
against without depending on human-readable names remaining unchanged.
This is a vector-format clarification, not a new profile rule: no existing
`name` field was removed or repurposed.

### v0.1 amendments (2026-08-11) — maintainer review corrections

A maintainer review of the amendments above found that two of the three
new rules did not hold up against the letter of the standards they were
built on, once checked closely rather than reasoned about from first
principles. Both are **withdrawn/reversed** the same day they were added,
in favor of the reading below. The third rule from the entry above
(§3.3.1 rule 5, fail-closed on unparseable group metadata) is unaffected
and stands as written.

- **§3.2.1, retitled "Self-contained targeted fields" (reversal).** The
  "stale-window fallback" rule — a consumer reading `stale-while-revalidate`
  / `stale-if-error` from `Cache-Control` when `CDN-Cache-Control` didn't
  carry them — is **withdrawn**. RFC 9213 does not define `CDN-Cache-Control`
  as a header that merges with `Cache-Control`; its own text requires a
  cache using a valid targeted field to select that field's value for its
  entire caching policy and **ignore `Cache-Control` and `Expires`
  entirely**. A profile-defined fallback that depends on reading the other
  header contradicts that. §3.2.1 now requires the opposite discipline:
  producers MUST emit `CDN-Cache-Control` self-contained — `max-age` plus
  `stale-while-revalidate` / `stale-if-error` when set — whenever they emit
  it at all (§3.2 rule 4, revised), and consumers MUST derive their entire
  policy from a valid `CDN-Cache-Control` alone, never from `Cache-Control`
  in combination with it. This also makes the producer side of §3.2.1
  conformance-vector-backed for the first time (`emission-cache-control.json`
  gained cases for shared-split-plus-`stale-while-revalidate` and
  shared-split-plus-both-stale-directives); the consumer-derivation half
  remains a runtime rule with no vector, as before.
- **§3.3.6 (reversal).** The ruling that an invalidated stored response
  remained eligible for `stale-if-error` serving is **REVOKED**, per RFC
  9111 §4.4 ("Invalidation"), which requires a stored response subject to
  invalidation to be successfully validated before it may again satisfy a
  request — invalidation is a stronger instruction than ordinary expiry,
  not a relabeling of "fresh" to "stale" that leaves the rest of §3.1's
  stale-serving machinery running unchanged. §3.3.6 now requires that an
  invalidated response MUST NOT be served — fresh, under
  `stale-while-revalidate`, or under `stale-if-error` — until it has been
  successfully revalidated; a cache MAY retain the invalidated bytes solely
  to enable a conditional (`304`) revalidation, and successful validation
  restores full servability. Ordinary expiry is explicitly unaffected and
  retains full `stale-while-revalidate`/`stale-if-error` behavior — the
  contrast between "old" (expiry) and "known wrong" (invalidation) is the
  point. A non-normative forward note now flags a possible future explicit
  "soft invalidation" producer declaration as a direction under
  consideration, not something inferable from today's rules.
- **§5 terminology fix.** §5.1 and §5.4 said a **producer** exposes the
  out-of-band invalidation endpoint and enforces its authentication. Per
  this document's own role definitions (§2), the endpoint is implemented
  by the cache — the **consumer** — since it is the party that acts on the
  invalidation instruction; the producer is the endpoint's *caller* in the
  out-of-band case, not its host. Both sections now say "consumer."

Emission behavior changed accordingly: `radis-http`'s `cdn_cache_control_value`
now folds a set `stale-while-revalidate` / `stale-if-error` into
`CDN-Cache-Control` whenever it emits that header at all, instead of
leaving those directives on `Cache-Control` alone. Existing emission
vectors with a shared/browser split and a stale directive were updated to
expect the directive in both headers; two new cases were added
specifically to exercise the shared-split-plus-stale-directive
combination.

### v0.1 amendments (2026-08-11) — behavioral-conformance alignment

The behavioral conformance runner (`conformance/behavior/`, driven by
`tools/radis-check`) exercises several consumer rules that earlier
revisions of this profile left implicit, or scoped as non-normative
"strengthenings" beyond the spec. This entry closes those gaps: it makes
explicit what §3.3.6, §3.4, §5.3, and §3.2.1 already implied, and promotes
one previously non-normative behavior (single-flight collapsing on cold
same-key concurrency) to a MUST, because §7.1's amplification-mitigation
argument already assumed it. No existing rule number is renumbered or
removed; every change below is additive.

- **§3.3.6 (new rule 6): in-flight work is not exempt from invalidation.**
  Rule 1's "every currently stored response" targets what is already
  stored at the moment an invalidation is accepted; a fetch already under
  way at that moment is not yet stored, so a cache that later installed
  its result as fresh would remain textually conformant with rule 1 alone
  while silently reintroducing pre-invalidation content. New rule 6 closes
  this: a response produced by work — an origin fetch or a conditional
  revalidation — that began before an invalidation was accepted MUST NOT
  subsequently be stored, or held, as fresh for any group the invalidation
  named; it may be stored only already-invalidated, or discarded. A `304`
  whose validating request began before the invalidation MUST NOT restore
  servability either. The invariant: work that began before an accepted
  invalidation can never later become fresh. A non-normative
  implementation note points at generation-fencing (as implemented in
  `edge/radis-edge`) as one known technique, not a requirement. Exercised
  by `conformance/behavior/bhv-12-invalidation-fences-an-in-flight-fill.json`.
- **§3.3.6 (new rule 7): error semantics for an unservable invalidated
  entry.** Rule 2's "surface that failure (or a suitable error response)"
  is pinned down: a cache MUST NOT return a `2xx` response containing the
  invalidated representation, and when it cannot obtain a successfully
  revalidated response it MUST return a `5xx`, or forward the origin's own
  error response, to the client — never the invalidated bytes, in any
  form. Exercised by
  `conformance/behavior/bhv-09-invalidated-entry-is-never-served.json`.
- **§3.4 rule 1 (strengthened): `Cache-Status` is a MUST, and must be
  truthful.** A consumer claiming conformance now MUST (not SHOULD) emit
  `Cache-Status` on responses it serves from or through its cache, and the
  header MUST be truthful — `hit` MUST NOT appear on a response that
  caused an origin fetch. The fuller cache-name/parameter grammar RFC 9211
  offers, beyond presence and truthfulness, remains a SHOULD. Exercised by
  `conformance/behavior/bhv-14-cache-status-truthfulness.json`.
- **§3.4 (new non-normative note): stale-serving evidence.** RFC 9211
  admits more than one truthful spelling for "this was served stale"
  (`fwd=stale`, a negative `ttl`, a `detail` naming `stale-if-error` or
  `stale-while-revalidate`). This profile does not pick one as canonical,
  and conformance tooling checking for stale evidence matches permissively
  across them, exactly as `bhv-10` already did in practice before this
  entry gave it textual grounding.
- **§7.1 (new MUST) / §6 / §9 (reconciled): single-flight collapsing on
  cold same-key concurrency is required.** §7.1 already assumed a cache
  could keep a hot invalidated group to one origin request per key, which
  is impossible without request collapsing; §6 and §9 nonetheless listed
  "request collapsing" as a wholly non-normative, conformance-excluded
  origin-admission behavior. That contradiction is resolved in favor of
  §7.1: a cache MUST NOT forward more than one of N concurrent requests
  for the same not-yet-cached key to the origin as a distinct origin
  request. §6 and §9 now carve this one behavior out of the otherwise
  still-non-normative "origin admission" grouping explicitly. Exercised by
  `conformance/behavior/bhv-13-collapse-invariant.json`.
- **§5.3 (clarified): auth response codes and field-parsing order.** Either
  `401` or `403` is explicitly conformant for a rejected credential; a
  `401` SHOULD carry a `WWW-Authenticate` challenge; and a consumer MUST
  check authentication before parsing `Cache-Group-Invalidation`, so an
  unauthenticated caller learns nothing about the field's validity from the
  response it gets. Exercised by
  `conformance/behavior/bhv-07-out-of-band-invalidation.json`.
- **§3.2.1 (new rule 4): `CDN-Cache-Control` grammar made explicit.** The
  field is parsed as an RFC 8941 Dictionary (RFC 9213 §2.1); a value that
  fails Dictionary parsing MUST be treated as absent in full, with no
  partial recovery. A syntactically well-formed Dictionary with an
  unusable member value (a non-Integer `max-age`, for instance) is a
  different case: it is present and valid, so it still governs the
  response's caching policy — it simply conveys no usable freshness
  lifetime. Exercised by
  `conformance/behavior/bhv-05-unparseable-targeted-field-falls-back.json`.

None of the seven items above changes wire format or any existing
conformance vector in `emission-*.json` / `parsing-groups.json`; they
tighten consumer-side runtime behavior already implied, or newly required,
by the standards this profile delegates to, and give the behavioral
conformance suite in `conformance/behavior/` explicit textual grounding in
this document.

### v0.1 amendments (2026-08-11) — reference-implementation note

§6 gained a short reference-implementation note recording that
`edge/radis-edge` now implements local origin-admission queuing and
shedding as an opt-in, experimental capability. Like the Appendix A `id`
field entry above, this is a documentation note about the reference
implementation, not a new profile rule: no rule number in §3 through §9 is
added, renumbered, or removed by it, §6's non-normative status for queuing
and load shedding is unchanged, and no new conformance vector exists or is
implied. It is recorded here only because the note itself says "should a
stable syntax emerge... it will be promoted... not folded in silently" —
an experiment worth naming as exactly that, not silence that could later
be mistaken for promotion.

### v0.1 amendments (2026-08-11) — §7.1 secondary-key clarification

§7.1's single-flight MUST was written against "the same not-yet-cached
key" without saying whether "key" meant the primary cache key alone or the
cache key including secondary selection (RFC 9111 §4.1, `Vary`). Read the
first way, a resource with two representations would be unsatisfiable: 100
concurrent requests for one URI, 50 selecting one representation and 50 the
other, cannot be answered from a single origin request without serving half
of them a representation their request did not select — which RFC 9110
§12.5.5 forbids and no amount of collapsing can make correct.

§7.1 now says which it is. The unit the requirement is counted in is the
**selected representation**: N concurrent requests selecting the same
representation still result in at most one origin request; N concurrent
requests selecting different representations may cost one origin request
each. The clarification is deliberately confined to the counting unit —
same-representation collapsing is not weakened, an explicit restatement
forbids satisfying a request from a stored response its selecting fields do
not match, and the fully-cold case (nothing stored, so the schema is not
known and no request can be attributed to a representation yet) is
explicitly still one origin request for the whole burst.

No rule number in §3 through §9 is added, renumbered, or removed; no wire
format changes; no existing conformance vector changes, and
`bhv-13-collapse-invariant` continues to exercise the requirement exactly as
before, because nothing in it varies. A `Vary` scenario is **not** added:
the behavioral DSL's `origin-program` cannot condition a response on a
request header today, so a programmed origin would answer every selector
identically and a cache that stored one representation and served it to
everybody would pass — a vacuous vector, which is worse than a missing one.
`conformance/behavior/README.md` records that reasoning under "Planned, not
present" so the gap is a documented decision rather than an oversight.

### v0.1 amendments (2026-08-12) — normative-authority and conformance-scope repairs

A pre-launch hardening audit found that an independent implementer could
not derive one unambiguous conformance verdict from this document plus the
artifacts in `conformance/`: the document contradicted itself about which
artifact was authoritative, contradicted itself about `Cache-Status`, left
the `204` acknowledgment's meaning open to two incompatible readings, cited
a superseded Structured Fields RFC, and left several rules it states
untested by any vector. This entry closes those. No wire format changes; no
existing rule number in §3 through §9 is renumbered or removed.

- **Authority inversion withdrawn (§8.3.1, new; introduction).** §8.3
  previously ended by saying the reference Rust runner's logic — "not this
  prose" — was authoritative where they disagreed. That is **withdrawn**. A
  language-neutral contract whose meaning is defined by one language's test
  code is not language-neutral, and an implementer had no way to know which
  artifact won. New §8.3.1 states the order explicitly: this document's
  normative prose defines the observable semantics; vectors, scenarios,
  schemas and runners *test* conformance to it and never define it; a
  divergence between prose and artifact is a defect **in the artifact**. The
  introduction now says the same thing up front. `conformance/README.md` and
  `conformance/behavior/README.md` carried the same inversion and have been
  corrected the same way.
- **§8.4 (new): claiming "RADIS Consumer Profile 0.1".** §8.1/§8.2 define
  conformance per role and per mechanism, which is right for partial
  producer claims but left the *named* consumer profile undefined — so a
  filtered or custom run could be, and was, printed as a full profile pass.
  §8.4 defines the complete required artifact set (all of
  `parsing-groups.json`, every `required` scenario in
  `conformance/behavior/`), and the four further conditions: the same
  implementation build and configuration, unmodified published artifacts,
  no skipped required scenario, and a reported completeness count. Filtered
  runs, custom scenario files and skipped scenarios are each individually
  disqualifying, and tooling MUST NOT print the profile name for them.
- **§3.4 contradiction resolved in favor of the MUST.** The section's
  closing sentence still described `Cache-Status` as "read-side and
  optional" — a leftover from before the 2026-08-11 amendment promoted rule
  1 from SHOULD to MUST, four paragraphs above it. The stale wording is
  **withdrawn**: rule 1's MUST governs for consumers, the section title now
  says the field is read-side *for producers*, and the closing paragraph
  now explains the real reason there is no static vector (the field is
  written by the consumer about a request it just handled, which no
  producer-side policy fixture can express) rather than implying the rule
  is weak.
- **§5.3.1 (new): what `204` promises.** "Accepted and will be, or has
  been, propagated" permitted an implementation to acknowledge first and
  apply later, while `bhv-07` requires the very next `GET` to observe the
  invalidation. §5.3.1 pins the observable fence: before writing `204`, a
  consumer MUST have applied the invalidation such that no response it
  stored at that moment, in any named group, can satisfy a later request
  without successful revalidation. A consumer that cannot meet the fence
  MUST NOT answer `204` — `503` and let the caller's outbox retry. The rule
  is deliberately local: it constrains this consumer, not other caches
  (§9's multi-cache scoping is unchanged), does not dictate an
  implementation, and does not require durability across a restart. It
  composes with §3.3.6 rule 6 to give a producer a genuinely sequential
  guarantee. **Correction, 2026-09-25:** that guarantee concerns cache reuse;
  the stronger original claim about all outstanding responses is withdrawn
  by the dated amendment below. For a fan-out relay, the same fence means
  its `204` requires every required edge to have answered `204` first — exactly `204`, not any
  `2xx`, since the fence is attached to that status alone.
- **§3.3.0 (new): RFC 9651 governs the RFC 9875 fields.** RFC 9875
  normatively references RFC 9651, which obsoletes RFC 8941; this document
  had cited RFC 8941 for `Cache-Groups` and `Cache-Group-Invalidation`.
  Their live citations are updated to RFC 9651 (§3.3, §3.3.1, §3.3.2,
  §5.2). The List and String member syntax is unchanged, but RFC 9651 adds
  Date and Display String bare items, which must be accepted in
  unrecognized parameters under §3.3.1 rule 7. `CDN-Cache-Control` is not
  upgraded: RFC 9213 normatively references RFC 8941, whose grammar
  continues to govern that field under RFC 9651 §2.4. The subsection is
  numbered 3.3.0 precisely so that §3.3.1 through §3.3.6 keep their
  numbers. Citations inside older entries of this changelog are left as
  they were written.
- **§3.3.1 emission rule 5 (new); parsing rules 6, 7, 8 (new).** Rule 5:
  producers MUST NOT emit an empty-string member or attach a parameter to
  one. Parsing rule 6: an empty-string member is a parse error for the whole
  field — a profile tightening of generic Structured Fields, stated because
  it was previously only implied by `Group` validation in one
  implementation. Parsing rule 7: a **well-formed** parameter on a member
  MUST be ignored and the member still counted (RFC 9875: "Unrecognised
  Parameters are to be ignored"), while a **malformed** one is an ordinary
  syntax error that fails the field — ignoring a parameter is not the same
  as not parsing it. Parsing rule 8: repeated field lines MUST be combined
  in order, separated by `", "`, and parsed once (RFC 9110 §5.3); reading
  only the first or last line silently discards invalidation intent.
- **§3.3.2 consumer rules (new).** Rule 1 restates RFC 9875's requirement
  that `Cache-Group-Invalidation` MUST be ignored on a response to a
  **safe-method** request — already implied by this section's
  unsafe-request condition, now stated in a form an implementer can
  test against. The repeated-lines rule points at §3.3.1 parsing rule 8
  (originally rule 2 here; now rule 3 after the 2026-08-13 unsafe-response
  clarification).
- **§3.3.3: group names are non-empty.** Stated explicitly as a profile
  restriction rather than left to be inferred from an implementation's
  validation, and cross-referenced from the new emission/parsing rules.
- **§3.1 rule 9 (new): representable delta-seconds.** A producer MUST NOT
  emit a delta-seconds value above 999,999,999,999,999 (the largest
  Structured Fields Integer) and MUST clamp a longer duration to it.
  Motivation is asymmetric damage: one out-of-range integer makes an entire
  `CDN-Cache-Control` Dictionary unparseable, and §3.2.1 rule 3 then
  discards the whole targeted field — "cache forever" silently becoming "no
  edge policy at all". The clamp is ~31.7 million years and therefore
  observationally inert. Numbered 9, after the ordering rule, so no
  existing rule number moves.
- **§3.3.4: the floor is now exercised at its boundary.** The section
  restates RFC 9875's own wording and names the vectors that pin it. The
  suites previously contained a 32-group case whose names were far below 32
  octets and a 32-octet-name case with a single member — so an
  implementation capped at, say, 32 groups of 40 octets passed both while
  never being asked the floor question. `cg-10` (32×32 exactly), `cg-12`
  (the same floor on `Cache-Group-Invalidation`) and `pg-19` are the
  anti-vacuous cases. The initially-added beyond-floor cases were later
  withdrawn; see the 2026-08-13 correction below.

Vector changes accompanying this entry were additive at the time — no
existing case id, policy or expectation was changed. The current
`parsing-groups.json` includes
`pg-13`–`pg-36` (parameters ignored and malformed-parameter rejection; the
empty-string member; the 32×32 floor; the combined
form of repeated field lines including the empty-line shapes; invalid
escapes, control characters, DEL, non-ASCII, and every other Structured
Fields type where a String is required; and a no-partial-recovery case).
`emission-cache-groups.json` includes `cg-10` and `cg-12`. The `spec` citation of
each suite that named RFC 8941 (`parsing-groups.json`,
`emission-cache-groups.json`) now names RFC 9651; the other two never cited
it. The two schemas in `conformance/schema/` now
carry resolvable `$id` URLs
(`raw.githubusercontent.com/openradis/radis-spec/main/conformance/schema/…`,
resolvable once the spec repository is published) in place of the
unregistered `radis.dev` ones.

Codec changes in the reference implementation, made because the new vectors
exposed real gaps rather than to satisfy the vectors: `radis-http`'s parser
now parses and discards RFC 9651 parameters instead of rejecting any member
that carries one (it previously failed parsing rule 7 outright); its
emitters clamp delta-seconds per §3.1 rule 9; and `emit` now appends
fallibly, so its documented "never panics" contract holds even for a
caller-supplied header map that has reached `http`'s 32,768-entry maximum,
where a header is skipped rather than the process aborted.

### v0.1 amendments (2026-08-13) — Structured Fields version correction

The §3.3.0 compatibility note incorrectly said that RFC 9651 and RFC 8941
have the same grammar for a List of Strings with parameters. The member
syntax is unchanged, but parameter values use the full bare-item grammar,
and RFC 9651 adds Date and Display String. The note now states that exact
boundary. This does not add a RADIS feature or define a new parameter: it
repairs parsing rule 7's existing requirement to ignore **every**
well-formed unrecognized parameter.

`pg-14` now exercises all eight RFC 9651 bare-item types, including an
unpadded but decodable Byte Sequence. `pg-37`–`pg-45` reject Byte Sequences
that cannot be RFC 4648 base64-decoded, malformed Display Strings, and
malformed Dates. The reference codec now recognizes Date and Display String
parameter values and validates Byte Sequence padding and quantum length;
it remains dependency-free and does not retain parameter values.

The correction does **not** upgrade `CDN-Cache-Control`. RFC 9213
normatively references RFC 8941, and RFC 9651 §2.4 requires a field defined
against RFC 8941 to reject types that revision did not define. `bhv-15`
therefore proves both sides: RFC 8941-compatible unknown members and
parameters leave a targeted policy valid, while Date and Display String
make it unparseable and trigger RFC 9213 fallback. `bhv-05` separately
proves that a Byte Sequence which cannot be base64-decoded triggers the
same fallback. The group parser uses RFC 9651's eight bare-item types; the
targeted-policy parser uses RFC 8941's six.

### v0.1 amendments (2026-08-13) — authority, floor and piggyback corrections

Appendix A still said a vector's "internal consistency" governed when the
vector and appendix disagreed, directly contradicting §8.3.1's order of
authority. That sentence is withdrawn. Sections 3 through 7 govern
semantics; Appendix A governs vector shape; vectors and schemas must conform
to both, and neither can overrule them.

`cg-11` and `pg-20` required successful emission and parsing of 33 groups
of 33 octets. That contradicted §3.3.4 and RFC 9875: both define minimum
support of 32 groups and 32 characters, so an implementation with an exact
32-by-32 limit is conformant. The two beyond-floor cases are withdrawn from
the mandatory suites; `cg-10`, `cg-12`, and `pg-19` retain anti-vacuous
coverage at the exact boundary. Implementations remain free to test larger
capacity outside a profile verdict.

§3.3.2 now also states the other half of RFC 9875 §3's method-based rule:
a valid invalidation on a response to an unsafe request applies regardless
of response status. The former reference-edge documentation and behavior
that applied it only below status 400 was not grounded in RFC 9875 and
could retain known-stale representations after a mutation produced a side
effect and then returned an error.

§2 and §7.2 now make the origin-scoping discriminator executable instead
of leaving “the producer that defined” a group open to interpretation. A
group namespace is the RFC 9110 §4.3.1 URI origin tuple: normalized scheme,
host, and port. Response membership uses the effective request URI's
origin; piggybacked invalidation uses the unsafe request URI's origin; and
out-of-band invalidation uses the well-known endpoint request URI's origin.
One server answering for two authorities does not merge them. The promoted
`bhv-17` scenario proves that identical group strings under two authorities
remain isolated while invalidation still takes effect within its own
authority.

### v0.1 amendments (2026-08-13) — artifact-set identifier and composite evidence convention

A pre-launch hardening audit's `PROFILE-COMPOSITE` finding noted that
§8.4 correctly requires the static parsing suite and the behavioral suite
to pass against one implementation build, but defined no convention for
*reporting* that composite fact, and that condition 5's "artifact-set
version" has no immutable meaning — "0.1" has already covered several
additive artifact sets since it was first named (see the 2026-08-11 through
2026-08-13 entries above). This entry closes both gaps without redefining
what either suite tests. No existing rule number in §3 through §9 is
renumbered or removed.

- **§8.5 (new): artifact-set identifiers and composite evidence.** Defines
  the artifact-set identifier as the `radis-spec` release tag once one
  exists, and/or a SHA-256 digest computed over the canonical conformance
  artifacts (`parsing-groups.json` plus every `conformance/behavior/bhv-*.json`
  scenario file) by an exact, restated recipe: sort artifacts by their
  `conformance/`-relative path, byte-wise, and hash each artifact's path,
  a newline, its raw bytes, and a trailing newline, in that order. Also
  defines the composite evidence convention: a full profile claim is a
  self-attested document — shaped by the new
  `conformance/schema/composite-report.schema.json` — naming (a) an
  independent behavioral PASS, (b) per-case static parsing results from an
  implementation-specific adapter, (c) an attestation that both ran against
  the same build, and (d) the artifact-set identifier. States plainly that
  this is self-attestation in a checkable format, not a new form of
  automated verification, and that `radis-check`'s `NOT EVALUATED` line for
  the full profile is unaffected by this section on its own.
- **§8.4 condition 5** now points at §8.5's identifier definition instead of
  the previously undefined "artifact-set version" phrase.

`conformance/README.md` gains a "Claiming Consumer Profile 0.1" section
describing the same convention for a reader who starts there instead of the
spec, including a five-line sketch of what a parser adapter does.

### v0.1 amendments (2026-08-14) — whitespace boundary, targeted-Dictionary combining, citation and naming repairs

A third read-only audit pass closed a set of residual accuracy defects. No
rule number in §3 through §9 is renumbered or removed, and no rule changes
what a conformant implementation must do — §3.3.1 parsing rule 2 is
re-derived rather than re-decided, and §3.2.1 rule 4's addition restates
requirements RFC 9110 and RFC 8941 already impose on this field.

- **§3.3.1 parsing rule 2 (rewritten): the whitespace boundary is two
  layers, not one.** The rule previously attributed leading/trailing tab
  tolerance to "the RFC 9651 generic parsing algorithm". That is not
  accurate: RFC 9651 §4.2 discards only `SP` at the outer edges of the
  value it is handed, while `OWS` (`SP` and `HTAB`) is what RFC 9110 §5.5
  field extraction removes before Structured Fields parsing begins. The
  rewritten rule separates the two: `OWS` around every `,` separator is RFC
  9651 §4.2.1's own List grammar and remains a MUST-accept on that
  authority (2a); outer whitespace around the whole value is the HTTP
  layer's responsibility, and a value still carrying an outer `HTAB` when
  it reaches the parser is accepted as an explicitly labelled *profile
  tolerance* rather than as something RFC 9651 grants (2b) — accepting
  cannot change which members are parsed, while rejecting would turn a
  lexical artifact of the layer below into parsing rule 5's fail-closed
  refusal to store. Emission is unchanged: `", "` only, and no outer
  whitespace (2c). The reference parser already behaved this way; it was
  the citation that was wrong, so no implementation changes.
- **Two parsing vectors (new).** `pg-46` (HTAB around a list separator,
  accepted under 2a) and `pg-47` (outer HTAB around the whole value,
  accepted under 2b). `parsing-groups.json` now carries 46 cases.
- **§3.2.1 rule 4 (extended, no behavior change): combining and last-wins
  for the targeted field.** Repeated `CDN-Cache-Control` field lines are
  combined per RFC 9110 §5.3 before the single Dictionary parse, and a
  duplicate key keeps its last value per RFC 8941 §4.2. Both were already
  binding through RFC 9213's normative reference to RFC 8941; neither had
  been stated where an implementer reading this profile would meet it, and
  getting either backwards produces the opposite caching policy silently
  rather than a parse error. Exercised by a new leg in `bhv-15`.
- **`bhv-12`'s spec citation** now names §3.3.6 rules 1 **and 6**. The
  scenario tests the in-flight fence, which is rule 6; rule 1 alone covers
  only what is already stored.

The artifact set changed (two parsing vectors, `bhv-12`'s citation, `bhv-15`'s
new leg), so every §8.5 artifact-set digest published for the previous set
is superseded.

### v0.1 amendments (2026-08-18) — implementing this profile independently

Adds §8.6, on implementing this profile without involving its maintainers:
an implementation in any language is a first-class implementation, the
Rust crates are reference evidence rather than the definition (§8.3.1),
and what carries specific meaning is a *claim* of conformance (§8.1, §8.2,
§8.4), not any particular codebase. Purely additive and, in substance,
almost entirely descriptive: the section contains exactly one normative
statement, and it was already implied by §3.3.1's unknown-parameter rule
rather than newly invented — an extension MUST NOT change the observable
meaning of a field this profile defines, stated explicitly so an
implementer deciding how to extend the profile does not have to infer it.
No rule number in §3 through §9 is renumbered, removed, or altered, and no
existing conformance artifact changes, so no §8.5 digest is affected.


### v0.1 amendments (2026-08-24) — out-of-band invalidation names its own origin

Closes a composition defect found by an external adversarial audit, and
the most serious one this profile has had: an out-of-band invalidation
could not survive a management-plane hop with its meaning intact.

**The defect.** §7.2 previously scoped an out-of-band invalidation to the
URI origin of the well-known endpoint request. That is right only when
the producer addresses the storing cache directly. With a fan-out relay in
between, the producer addresses the relay, the relay addresses each edge,
and the application's own origin appears nowhere in the chain. Each edge
would scope the event to its own authority, find nothing stored under it,
apply an empty fence, and answer `204` — every component behaving exactly
as specified, and the producer left holding an acknowledgment that
promised nothing about the content it meant to invalidate. Neither the
static suite nor the behavioral suite could catch this, because both
exercise a single cache addressed directly; the failure lives strictly
between components.

**The change.** §5.2 now requires a second field on the §5 endpoint,
`RADIS-Invalidation-Origin` (§5.2.1): an `sf-string` carrying the
serialized URI origin the named groups belong to. The event states its own
scope instead of inheriting it from how it happened to be routed, so a
relay can forward two fields unchanged and every hop's `204` means the
same thing. §5.3 makes a missing or malformed value a `400` with no
fallback to the request's own origin. §5.3.1 requires a relay to forward
the field unmodified. §7.2 is restated in terms of the named origin. §5.2.1 also states
explicitly that the field is an Item and MUST NOT be combined across
repeated lines — the deliberate asymmetry with `Cache-Group-Invalidation`
on the same request, which is list-valued and MUST be combined — and that
bounding its length is permitted but not required.

**The new obligation this creates.** Naming an origin removes the
accident that previously did the work — a caller could only affect the
origin it had managed to address. §5.2.2 therefore adds an explicit
authorization requirement: a consumer MUST reject with `403` a request
naming an origin the authenticated principal is not authorized for, and
MUST reject rather than assume when it cannot tell. Without that clause
this amendment would convert §7.2's protection into the cross-tenant
denial-of-service primitive §7.2 exists to forbid, which is the one
outcome that would make this change worse than the defect it fixes.

**Scope.** This is a wire change to the §5 binding and a normative change
to §7.2's out-of-band clause. It does not touch §3's declaration
vocabulary, the piggybacked invalidation path, or any producer emission
rule, so no emission or parsing vector changes. It does require new
behavioral coverage for the §5 request surface, and it therefore produces
a new §8.5 artifact-set digest; the prior digest describes the profile as
audited, not as shipped.

Realized: the artifact set grew from 18 behavioral scenarios (265 steps,
96 ids) to 24 (326 steps, 102 ids), and the §8.5 digest moved from
`sha256:021f26c5…14` to
`sha256:e0242e006597d14d35af26fa5cd6823429295d613a46c8aa8e7c7b1142c98f60`.
The static suite is unchanged at 78 cases. Six scenarios are new:
two-origin discrimination (the defect itself), missing origin, malformed
origin, repeated origin field lines, repeated `Cache-Group-Invalidation`
field lines on a §5 *request* — which the scenario language previously
could not express at all, leaving §3.3.1 rule 8 unprovable on that
surface — and origin normalization.

`RADIS-Invalidation-Origin` is this profile's own field, not RFC 9875's,
and is provisional in exactly the sense §5.1's path is — first in line to
be retired by convergence on a standardized out-of-band mechanism.

Process note: this profile's governance (`docs/GOVERNANCE.md`) requires a
public issue or discussion before normative prose changes. The
repositories are not yet public, so no public issue exists to cite; this
entry is the record of the finding and its resolution, and the discussion
will be opened when the repository is. That is a deviation worth naming
rather than glossing.


### v0.1 amendments (2026-08-24) — §7.1 defines request equivalence

Resolves a contradiction between §7.1's normative text and what a correct
consumer — including this profile's own reference edge — actually does,
found by the same external audit as the §5 origin defect.

§7.1 said, without qualification, that N concurrent requests for the same
uncached key result in at most one origin request. It already carved out
*representation* equivalence for `Vary`, but said nothing about request
*semantics*. Three classes of request cannot be collapsed without
violating some other rule, and the reference edge deliberately excepts all
three: a request carrying its own preconditions (the `304` belongs to the
client that asked, and a cache may not substitute a representation it
happens to be fetching), a request with `Cache-Control: no-store`, and a
request with `Cache-Control: no-cache` (RFC 9111 forbids satisfying it
from a stored response without successful validation on the origin, and
consuming an in-flight answer another request triggered is exactly that
reuse). The literal MUST therefore condemned correct behavior, and
`bhv-13` did not expose it because its burst is one hundred ordinary,
identical `GET`s.

§7.1 now defines "equivalent" — concurrent cache-eligible retrieval
requests whose origin-facing question is the same — and names the three
exceptions with the reason each exists. This is a clarification of what
the requirement always meant rather than a weakening: a consumer that
collapsed any of the three would be conformant with the sentence and
non-conformant with the rule the exception protects, and treating ordinary
equivalent `GET`s as distinguishable in order to escape the requirement
remains forbidden.

The section also now states explicitly that the requirement binds *a
cache* and makes no topology claim: whether two independently operated
caches, or two points of presence that share no state, may each forward
once is governed by §9's exclusion of multi-cache consistency. A
distributed consumer that collapses within each instance satisfies §7.1.
That was always the reading, but leaving it implicit invited a vendor to
conclude the profile was unimplementable for reasons of geography rather
than semantics.

No wire change, no new field, and no existing scenario changes meaning, so
the artifact set and its §8.5 digest are unaffected by this amendment.


### v0.1 amendments (2026-08-24) — normative scope, and group names as metadata

Three corrections to what this document says about itself, plus one new
security section. Found by the same external audit as the §5 and §7.1
findings, and notable because the first two had survived several claim
sweeps: the sweeps were reading the summaries this document is upstream of,
not this document.

**The opening overclaimed.** It said the profile "lets any compliant cache
— self-hosted, Varnish, or a commercial CDN — honor that declaration."
Nothing outside this project implements the profile today. Naming products
described an intention as a fact, in the authority, while the project's own
public pages had already been corrected to say the opposite.

**§1.2 understated the profile.** It said RFC 9111 "already fully specifies
HTTP caching semantics; this profile only constrains which of its
directives an application emits and how." That was true of the first
sketch. It has not been true since this document acquired fail-closed
`Cache-Groups` handling (§3.3.1), strict invalidation and in-flight fencing
(§3.3.6), `Cache-Status` as a MUST (§3.4), origin scoping (§7.2),
single-flight collapsing (§7.1), and the §5 endpoint — every one of which
binds a *consumer*. The non-goal now says what the profile actually is.

**§8.4 now says what the named claim asserts, and what it does not.** The
claim asserts satisfaction of every applicable normative MUST and MUST NOT;
the artifacts are mandatory *evidence* for that assertion, not an
exhaustive proof of it and not its definition. That closes a real logical
gap in both directions: an implementation that special-cased the suite
while violating the prose would be non-conformant whatever the runner
printed, and a normative rule found to have no discriminating test — which
has happened here, and was found by audit rather than by the suite — is a
gap in the evidence rather than a licence to violate the rule. §8.4 also
now states that Consumer Profile conformance is **not** certification of
exhaustive RFC 9111 compliance: the `only-if-cached` / `min-fresh` /
`max-stale` / request `max-age` family, among others, is baseline RFC 9111
behavior this profile neither restates nor tests, and a cache can hold this
claim honestly and still have RFC 9111 bugs outside it.

**New §7.3.1: group names are metadata, not secrets.** §7.3 covered what an
attacker can put *into* a group name; nothing covered what anyone can read
*out* of one. Group names travel in a response field to every client and
intermediary, land in access logs and traces, and under §3.3.5 are copied
into a vendor's tag namespace. Producers MUST NOT put secrets, credentials
or personal data in them, and hashing a low-entropy value — an email
address, a phone number, a customer number — does not make it confidential,
because the candidate space is cheap to enumerate. The section also names
the subtler point: group names describe an application's dependency
structure, so publishing them publishes which responses change together.
That is usually an acceptable trade, and it should be a decision rather
than a surprise.

No wire change and no artifact changes, so the §8.5 digest is unaffected.


### v0.1 amendments (2026-08-24) — vendor representability is per vendor, not per separator

Corrects §3.3.5 rule 3, and adds rule 3a. Found by external audit; the
vendor constraints below were verified against Cloudflare's and Fastly's
own documentation on 2026-08-24 rather than taken on report.

**Rule 3 was too narrow.** It said a name is unrepresentable when it
contains "the vendor's separator character", which for `Cache-Tag` is a
comma. But Cloudflare documents that spaces are not allowed in cache tags
at all, independently of the separator — so a group named `a b` carried no
comma, was judged representable, and was emitted verbatim into a header
the vendor forbids it in. `conformance/emission-vendor.json` asserted that
output as *correct*. What reached Cloudflare was therefore not the group
the application declared, and an invalidation the application believed was
covered silently was not — on the adoption path this project's own
materials recommend as the easiest one. Rule 3 now states the constraint
per vendor, with a table.

**New rule 3a: vendor compatibility does not promise namespace fidelity.**
Skipping unrepresentable names makes a vendor header syntactically valid;
it does not make the vendor's namespace equivalent to RADIS's. Two
documented differences are properties of a *list* rather than of any single
name, so neither can be expressed as a rule-3 skip:

- **Case.** RADIS group names are case-sensitive; Cloudflare documents that
  cache tags are not. `Product:42` and `product:42` are two groups here and
  one tag there, so invalidating either invalidates both.
- **Size.** Fastly documents 1024 bytes per key, 16,384 bytes per
  `Surrogate-Key` header, and that on reaching either limit "the key
  currently being parsed and all keys following it within the same header
  will be ignored" — silent loss. Cloudflare documents a 16 KB aggregate
  limit for `Cache-Tag`.

Emission stays best-effort and infallible; rule 3a does not change that.
What it adds is a SHOULD: a producer offering vendor compatibility *as a
portability story* should offer a way to check the story holds, so an
application can fail its own build rather than lose dependencies in
production. A dependency-declaration system should prefer refusing to
claim portability over silently dropping dependencies.

The static suite grows from 78 to 80 cases (46 parsing, 14 cache-control
emission, 11 group emission, **9** vendor emission): one existing case
corrected, two added. The §8.5 artifact-set digest is **unchanged** at
`sha256:e0242e006597d14d35af26fa5cd6823429295d613a46c8aa8e7c7b1142c98f60`,
because the §8.5 recipe hashes `parsing-groups.json` and the behavioral
scenarios only — `emission-vendor.json` is not part of the digested set.
That asymmetry is worth noticing: a producer-side artifact can change
without moving the identifier a consumer claim is made against, which is
correct, since the digest identifies the consumer artifact set.


### v0.1 amendments (2026-08-25) — origin relay and vendor namespace corrections

The final private pre-launch audit found three interoperability boundaries
where syntactically valid output could silently name the wrong thing.

**Effective public origin.** A cache behind a TLS terminator cannot infer
the public URI origin from its plain-HTTP upstream connection, and a default
reverse-proxy `Host` can name the upstream rather than the client's
authority. The reference deployment now requires preservation of the
effective authority and an explicit, validated public `http` or `https`
scheme per edge process; arbitrary forwarding headers are not trusted.
`RADIS-Invalidation-Origin` now has an explicit Item-parameter policy:
producers emit none, consumers ignore well-formed unknown parameters, and
malformed parameters reject the field. The reference relay implementations
share one parser/serializer and impose a documented 1,024-byte operational
limit on the complete field value. The normative wire meaning is unchanged.

**Cloudflare namespace.** Cloudflare documents cache tags as
case-insensitive while RADIS group names are case-sensitive. Compatibility
output now requires canonical lowercase names for Cloudflare; a case fold
that would collide is reported by the compatibility checker rather than
being presented as faithful coverage. Core RADIS fields remain
case-sensitive and unchanged.

**Varnish xkey separators.** Varnish's xkey VMOD accepts both spaces and
commas as separators. A RADIS group containing either byte is therefore not
representable as one xkey and is skipped from that vendor field. Fastly's
`Surrogate-Key` behavior is unchanged: comma is an ordinary key byte there,
while space is its separator.

The static suite grows from 80 to **81** cases. The behavioral suite stays
at 24 scenarios but grows from 326 to **328** steps because `bhv-18` now
tests repeated `Cache-Groups` field lines using RFC 9875 piggyback
invalidation instead of depending on the profile's §5 endpoint. Together
with new machine-readable scenario capability metadata this moves the
unique identifier count from 104 to **105**, and the §8.5 artifact-set
identifier from
`sha256:e0242e006597d14d35af26fa5cd6823429295d613a46c8aa8e7c7b1142c98f60`
to
`sha256:455472027e7f978484b639262555ec36f927b2080aee4e67e272d386d42262c7`.

No public issue exists because the repositories are still private. This
entry is the private change record required before the Phase 0 publication
sync; public review remains a release gate, not something this audit can
manufacture without publishing or contacting outsiders.

### v0.1 amendment (2026-09-25) — acknowledgment fences cache reuse

The maintainer selected the cache-reuse boundary after a controlled replay
demonstrated a contradiction between §5.3.1 and `bhv-12`. The old scenario
required the already-running request to receive `resource-1` after `204`,
then required later reads to fetch and reuse `resource-2`. The section's
final sentence instead claimed that no response completing after `204`
could carry the invalidated representation. That stronger conclusion did
not follow from §3.3.6 rule 6's storage fence and is withdrawn.

§5.3.1 now explicitly permits an origin response already in flight to
finish its original request. A request received after acknowledgment may
not reuse that invalidated response without successful validation, and
earlier work may not restore the entry's servability. Validation can
confirm unchanged bytes; the acknowledgment neither recalls responses
already sent nor establishes global backend consistency.

`bhv-12` now accepts either the original response or an early replacement
on the first request. Its subsequent reads still require the replacement
and prove reuse without another origin fetch. Checker regression tests
exercise both permitted first responses, a forbidden later old response,
and unconditional forwarding. No runtime cache behavior is changed by
this amendment. The scenario still does not order a second request inside
the held first fetch; that remains a distinct concurrency check.

The suite remains 81 static cases (46 parsing) and 24 behavioral scenarios,
328 steps, 105 unique identifiers. The changed scenario bytes move the
§8.5 artifact identifier from
`sha256:455472027e7f978484b639262555ec36f927b2080aee4e67e272d386d42262c7`
to
`sha256:fb57604b25e8d01f078225663d7706b6d0f95f6159a077b8fa8494d73596ad7e`.
Prior reports retain their original identity; their passes are not
automatically results for this set.

The maintainer selected the cache-reuse boundary described above. As with
the August 25 amendment, this decision was made while the repositories were
private: no public issue or outside review is claimed. This dated record
prepares the amendment
under the maintainer's explicit decision; the public discussion required
by `docs/GOVERNANCE.md` remains to be opened at authorized exposure.

### v0.1 amendment (2026-10-01) — preserve producer policy across cache tiers

The maintainer authorized the targeted review's corrections after local
reproductions showed two contradictions between the producer API and §3.2.
An explicit shared policy dropped `must-revalidate`, so a targeted cache
could serve stale content during origin failure even though the application
had set that restriction. Equal browser/shared TTLs also suppressed the
targeted field for a private audience, removing the shared-storage permission
that the application explicitly requested. Both behaviors followed the old
emission rules; this amendment changes those rules rather than changing a
consumer to combine fields contrary to RFC 9213.

§3.2 and §3.2.1 now preserve `must-revalidate` in an emitted targeted policy.
Equal-TTL suppression is limited to a public audience; an explicit shared
override on a private policy is emitted even at equality. Private policies
without a shared override remain private. The reference `fresh_for` API
clears that override and does not opt private responses into shared storage.

`cc-12` now includes the targeted revalidation directive; `cc-15` exercises
private equal TTLs and `cc-16` exercises targeted revalidation without stale
windows. Codec and Tower regressions check the wire declarations, and the
reference edge's producer-policy regressions exercise origin failure and
shared/private storage using those actual declarations and passing controls.

§3.4 also clarifies that a cache-hit claim is the true boolean parameter,
not a matching word in a cache name or quoted diagnostic. Behavioral artifacts
now request a semantic hit assertion instead of a text pattern. Uninterpretable
diagnostics cannot establish a behavioral-suite pass; this does not promote
the full RFC 9211 grammar recommendation into a profile requirement. The
current artifact identifier appears in §8.5; reports for earlier artifacts
retain their earlier identity and are not results for this revision.

The specification repository was private when this amendment was prepared
on October 1. This records the maintainer-authorized amendment
before exposure; it does not claim a public issue, outside review, publication
or a completed public-governance step.

### v0.1 amendment (2026-10-02) — request eligibility, failure recovery, stale-while-revalidate diagnostics, and a stored control in `bhv-08`

The maintainer decided the questions the 2 October 2026 release validation
had left open, against the then-current `main`, the relevant implementation
and scenarios, and the HTTP RFCs. This entry records the resulting normative
changes together, with the one artifact change they required. None of them
changes the wire format.

**§7.1, request eligibility.** The section defined equivalence and named
three requests that are not equivalent to an ordinary `GET`, but did not
settle byte-range or credentialed requests. A consumer MAY now forward
`Range`, `If-Range` or credential-bearing requests separately when it cannot
establish eligibility for shared reuse and equivalence; such requests are
outside the mandatory cold-fill collapsing requirement in that
circumstance. *Credential-bearing* means carrying `Authorization`, the field
RFC 9111 §3.5 makes a condition on shared storage and reuse; `Cookie` is
explained rather than included, because RFC 9111 leaves personalization by
cookie to the response's own signals. Waiting for a fetch no longer reads as
permission to reuse it: before answering a waiter, a consumer MUST
re-evaluate the request against the resulting representation, including
selection, authorization-related reuse restrictions, request conditions,
freshness and invalidation state. Range-aware or authorization-aware
collapsing by a consumer that can establish eligibility is not prohibited.

**§7.1, failure recovery.** "At most one origin request" was stated as if it
bounded every burst, while a consumer — the reference edge included — may
follow a failed attempt with another. The two are now separate statements:
no duplicate acquisition while an attempt for an equivalence class is
active; a reusable response satisfies eligible waiters without unnecessary
additional origin requests; after a failure, further necessary attempts MAY
occur under a bounded recovery policy; and a waiter's timeout MUST NOT
create a concurrent duplicate while the original attempt is active. The
number of attempts, the deadline and the status of a request a recovery
policy ends belong to the implementation, reported truthfully under §3.4.

**§3.4 rule 1.** The rule forbade a hit claim on a response "whose handling
caused a request to reach the origin", which also caught a
stale-while-revalidate response whose independent background refresh
reached the origin. It now asks how the client request was satisfied: a
consumer MUST NOT report `hit=?1` when satisfying it required a foreground
origin exchange, including validation; a response served directly from an
eligible stored representation under stale-while-revalidate, without
waiting for an origin exchange, MAY report `hit=?1`; stale service SHOULD
be distinguishable from fresh; and `hit` and `fwd` MUST NOT both describe
one cache's handling of one request. Validated and forwarded responses are
no more a hit than before, and stale-while-revalidate after an explicit
invalidation, or under a policy that forbids stale reuse, is not permitted
by this change.

**§3.2.1, a non-normative note.** A targeted field's restrictive directive
written with a type RFC 9213 §2.1 does not infer for it is not that
restriction, and a consumer may decline to store or reuse under such a
policy as a defensive measure of its own; the reference edge does. This is
explicitly not a requirement of the profile and not a fallback to
`Cache-Control`; `no-store=?0`, the String forms of `no-cache` and
`private`, and unknown extension members are unaffected.

**`bhv-08` gains a stored control.** A consumer that stored nothing at all
passed `bhv-08`, because refusing to store the malformed response looks the
same as never storing. The scenario now also programs a route with the same
ordinary caching policy and valid group metadata, which must be stored and
reused — the same body, a truthful hit, no further origin request — and it
keeps every malformed-route assertion. What it now establishes is that the
consumer caches the valid counterpart while refusing storage for the
malformed declaration. The suite remains 83 static cases (46 parsing) and
24 behavioral scenarios, 107 unique identifiers; the behavioral steps grow
from 328 to 332. The changed scenario bytes move the §8.5 artifact
identifier from
`sha256:c821707f4d9d8b1186b5e0d3d3bf0433ccdf18e8e8b354b9654b873423383488`
to
`sha256:b4d3f7e860c67e88c00cfa2c211a02632ca5e89c1b45540698a108c7c793c929`.
The earlier identifier was never tagged, released or published: it is
superseded before release rather than overwritten, reports produced
against it retain their identity, and they are not results for this set.

As with the amendments of 25 September and 1 October, the repositories are
private: this records the maintainer's decision before exposure. It claims
no public issue, outside review, publication or completed public-governance
step; the public discussion required by `docs/GOVERNANCE.md` remains to be
opened at authorized exposure.

### 2026-10-02 — stabilize the refreshed lifetime in bhv-11

The owner authorized reconciliation and landing of the reviewed launch work,
including the proposed `bhv-11` correction. After its initial stale wait,
`bhv-11` now programs the refreshed response with `max-age=300` before the
refresh begins. The original one-second lifetime could already have elapsed
at the first refreshed read because apparent age and response delay count
toward freshness. A further origin request was then legitimate behavior.

The scenario still checks immediate stale service, exactly one held refresh,
replacement of the stored entry, and no subsequent origin request. This adds
one programming step: 24 scenarios now contain 333 steps. No runtime or
normative requirement changes in this amendment. The earlier `bhv-08`
amendment and its historical identity above remain recorded as issued.
The §8.5 artifact identity is now `sha256:f0445250906411bc50dff89d065c4b650a3742fe02300dd7e7ba2353b52e0d8c`.


### 2026-10-07 — give bhv-02 a bounded freshness observation window

Reconstruction of the interrupted cloud audit confirmed that a response with
max-age=1 can already be stale on receipt: Date has whole-second precision and
response delay contributes to corrected age. The immediate reuse assertion
could therefore reject correct cache behavior. bhv-02 now uses max-age=4 and
waits 4400 ms for expiry, under an explicit sub-second request-latency
precondition. It still checks initial storage, reuse before expiry and refetch
after expiry. Counts remain 83 static cases, 24 scenarios, 333 steps and 107 IDs.
No normative protocol requirement changes.

The former artifact identity is `sha256:f0445250906411bc50dff89d065c4b650a3742fe02300dd7e7ba2353b52e0d8c`; the reconstructed candidate is
`sha256:146c77191592d780ec40cc071943089160012fbce56dcb2c04d0df4ece22d69e`. Earlier validation receipts retain their original
identity and are not evidence for this candidate. The owner's instruction to
finish the identified corrections authorizes this private candidate change.
No public release, issue or external review is claimed; the public amendment
discussion required by governance remains owed at authorized exposure.

### 2026-10-09 — executable per-origin authorization negative control

`bhv-07` now warms a separately named, forbidden origin, submits a well-formed
invalidation with valid credentials, requires 403, and verifies no cache effect
on either origin. Provisioning excludes that origin from the credential's
allowlist. The existing successful authorized invalidation remains the positive
control. This exercises existing §5.2.2 requirements; no normative requirement
changes. Six steps are added: 83 static cases, 24 scenarios, 339 steps, 107 IDs.
The §8.5 artifact identity is now `sha256:d036d40f7a39fa5174e480bfba49451b6867f3d5edf62ce22e5d1a178a673fea`.

### v0.1 amendments (2026-10-09) — portable conformance boundaries

R04–R08 are resolved by revising the in-flight fence scenario to accept an
original-request abort or replacement without fixing the origin retry count;
adding explicit no-cache to the wrongly typed targeted freshness fixture;
reporting RFC 5861 stale service as two optional capability checks; and adding
same-host forbidden port/scheme and suffix authorization controls. The SIE
check now requires evidence of origin contact after the error is programmed.
The runner independently rejects a single Cache-Status member with both true
hit and fwd. The reference edge must still pass all optional checks.

Current counts: 83 static cases, 24 behavioral scenarios (358 steps),
107 identifiers. The baseline has 22 required checks and two optional checks.
Artifact identity changed from `sha256:d036d40f7a39fa5174e480bfba49451b6867f3d5edf62ce22e5d1a178a673fea` to `sha256:8aecb130495ca98061ab339aebe0288ab48bc6d036f1cd89d2064b0f7e17da0d`.
This is a private prepublication amendment; the public amendment discussion
remains owed when publication is authorized.

### 2026-10-09 — required stale-permission negative controls

bhv-02 now offers stale-if-error while the origin remains healthy: expired
content must be fetched, not served stale while checking. bhv-09 now offers
stale-while-revalidate as well as stale-if-error on the invalidated response.
Neither permission authorizes serving invalidated bytes. Consumers without
either stale extension still pass. No new scenario steps or runtime contract
requirements are added. Inventory remains 83 static cases, 24 scenarios,
358 steps, 107 identifiers, 22 required and two optional capability scenarios.
Identity changed from
`sha256:8aecb130495ca98061ab339aebe0288ab48bc6d036f1cd89d2064b0f7e17da0d`
to `sha256:72e2031d0d429668302e46409be268b500fe567f1c6f3b74111190d56286451f`.

### 2026-10-09 — reconcile launch-preparation authorization controls

bhv-19 now rejects a valid-credential invalidation of the forbidden B origin
and proves both warmed representations survive before its allowed-A control.
bhv-10 programs the failing origin before waiting for expiry, preserving its
optional capability status and retry-tolerant origin-contact lower bound.
The later bhv-02/bhv-09 stale-permission controls and R04–R08 resolutions remain.
This merges independent evidence without introducing normative requirements.
Inventory: 83 static cases, 24 scenarios, 361 steps, 107 identifiers;
22 required and two optional capability scenarios.
Identity changed from `sha256:72e2031d0d429668302e46409be268b500fe567f1c6f3b74111190d56286451f` to `sha256:0fa054e00019c59282c182ead44fcc57ab7fed995ac01ef9a0ebb70599c0db83`.

### 2026-10-09 — successful safe-response invalidation control

bhv-06 now offers an invalidation header on a safe GET/200 response, then
requires a warmed grouped response to remain unchanged and a cache hit.
The earlier GET/500 and POST/500 controls remain; response status must not
turn a safe request into an invalidation or suppress an unsafe one.
No normative requirement changed. Inventory: 83 static cases, 24 scenarios,
364 steps, 107 identifiers; 22 required and two optional capability scenarios.
Identity changed from `sha256:0fa054e00019c59282c182ead44fcc57ab7fed995ac01ef9a0ebb70599c0db83` to `sha256:08cf7603683c534b247891eeaa95a15674f19bd22cba91e454b548de715917d9`.

### 2026-10-09 — retain optional Cache-Status diagnostics in the safe-response control

A follow-up check found a regression of R01 in the new bhv-06
assertion: a correct consumer with a minimal Cache-Status identifier could fail
solely for omitting the optional hit parameter. Remove that positive parameter
requirement while retaining field presence, exact cached bytes and zero origin
requests. Independent minimal-diagnostic positive and faulty-invalidation
negative controls guard both acceptance and defect detection. No normative
requirement or scenario inventory changed: 83 static cases, 24 scenarios,
364 steps, 107 identifiers; 22 required and two optional capability scenarios.
Identity changes from `sha256:08cf7603683c534b247891eeaa95a15674f19bd22cba91e454b548de715917d9` to `sha256:c1137fb7bd7f4aa4658d91fec59ac9cef8f8d2e5647f97b5b01d64467fe78e03`.

### 2026-10-09 — safe-response control also exercises response storage

The bhv-06 safe GET/200 response now carries an explicit cacheable policy.
This detects consumers that incorrectly apply invalidation while storing a
safe response, while preserving the successful-status mutant control. The
checker does not require storing or reusing that safe response itself; it
requires the previously warmed representation to retain its exact body with
zero origin requests. Cache-Status presence is checked, not an optional hit
parameter. Independent consumers with both minimal and rich diagnostics
exercise correct behavior and both faulty predicates. Inventory remains
83 static cases, 24 scenarios, 364 steps, 107 identifiers, 22 required and
two optional. No normative requirement changed. Identity changes from
`sha256:c1137fb7bd7f4aa4658d91fec59ac9cef8f8d2e5647f97b5b01d64467fe78e03` to `sha256:6a9aff92cd744a90571ab5d0fe99d4d575c2af8d154e68962c88a32e5844c017`.
