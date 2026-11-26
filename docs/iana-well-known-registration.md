# IANA registrations (provisional; file before the path ships)

RFC 8615 requires an application minting a well-known URI to register it,
and provisional registrations are explicitly supported and appropriate at
this project's maturity. As of 2026-08-24 the registry has no `radis`
entry. Registration is expert review, no RFC required for provisional
status, via the process at
https://www.iana.org/assignments/well-known-uris/.

**This is a pre-ship step, not a post-launch nicety.** Using a well-known
URI without following RFC 8615 would be at odds with this profile's own
posture of standards where standards exist. A provisional registration
says exactly what is true: experimental running code, registered to avoid
collision and squatting, and retired if generic standards work supersedes
it.

## Status: not yet filed

Both registrations below are prepared and unfiled. They are provisional by
intent, and neither is a claim of standardization; no material published by
this project may describe them as one.

## Registration 1 — Well-Known URI suffix

- **URI suffix:** `radis`
- **Change controller:** OpenRADIS project (github.com/openradis)
- **Specification document:** The RADIS Delivery Profile, §5
  (Out-of-band invalidation) —
  `https://github.com/openradis/radis-spec/blob/main/spec/delivery-profile.md`
  *(replace with the tagged/versioned URL at submission time)*
- **Status:** provisional
- **Related information:** The `radis` well-known prefix is used by RADIS
  delivery-profile consumers (caches/edges). Defined sub-resources:
  `/.well-known/radis/invalidate` (authenticated out-of-band cache-group
  invalidation, reusing RFC 9875 `Cache-Group-Invalidation` field syntax)
  and `/.well-known/radis/status` (implementation-defined status/counters;
  non-normative).

## Registration 2 — HTTP field name

Added 2026-08-24, and easy to overlook: the amendment that made an
out-of-band invalidation name its own origin introduced a **new HTTP
field**, `RADIS-Invalidation-Origin` (§5.2.1). RFC 9110 §18.4 establishes
the HTTP Field Name Registry, which likewise accepts provisional entries.
Minting a field name without registering it is the same omission as
minting a well-known URI without registering it, so both filings happen
together or neither does.

- **Field name:** `RADIS-Invalidation-Origin`
- **Status:** provisional
- **Structured type:** Item (String) — RFC 9651
- **Reference:** The RADIS Delivery Profile, §5.2.1
- **Comments:** Request field, valid only on the profile's out-of-band
  invalidation endpoint. Carries the serialized URI origin whose groups an
  invalidation applies to, so the event's scope survives a relay hop
  rather than being inferred from the request's own authority. Provisional
  in the same sense as the `radis` well-known suffix: expected to be
  retired if a standardized out-of-band invalidation mechanism supersedes
  this binding.

## Notes

- Both entries are **provisional on purpose**. Neither is a claim of
  standardization, and no public material may describe them as one.
- When submitted, record each registry entry's URL and date here.
- If the profile's §5 binding is later retired in favour of a standard
  mechanism (see `ARCHITECTURE.md`, "the standing commitment to
  converge"), both registrations should be withdrawn or marked obsolete
  rather than left to rot in the registry.
