# Governance (v0)

This is a one-page policy, deliberately small for a v0.x project with one
maintainer. It covers exactly one thing: how the spec changes.

**The spec is authoritative prose.** `spec/delivery-profile.md` defines
RADIS's observable behavior; vectors, runners, and code exist to test
conformance to it, never to define it (spec §8.3.1).

**A spec change requires, in the same change:**

1. A public issue or Discussion on `radis-spec` describing the problem
   before the prose changes — no silent edits to normative text.
2. A dated entry in the spec's Changes section explaining what changed
   and why.
3. Updated or newly added conformance artifacts (`conformance/*.json`,
   or a behavioral scenario under `conformance/behavior/`) covering the
   change — a spec change that isn't exercised by an artifact isn't
   done.
4. For a **normative** change (anything a conformant implementation's
   behavior depends on): an executable test, not just a vector. A
   clarification that doesn't change what's required can skip this.

**Editorship.** For v0.x, the maintainer is the sole editor: final say on
what merges into the spec, and on whether a given change is normative.
This is a scaling accommodation, not a permanent design — it's expected
to widen (more editors, a formal review process) after 1.0, once the
profile and its conformance surface have stabilized enough that "sole
editor" stops being the fastest safe path.

## Products consume the contract; products do not own it

This section is deliberately product-neutral, and it is written before it
is needed rather than after somebody asks.

Software gets built on RADIS. Some of it will be built by this project's
maintainer, some by other people, and some of it will be commercial. None
of that grants standing here. Concretely:

- **A RADIS implementation, or a product built on RADIS, earns no
  authority over the profile** — not by being first, not by being the
  reference implementation, and not by being maintained by the same
  person who edits the spec.
- **Paying for work on something built on RADIS buys that work, not
  influence over the wire contract.** A change to the profile follows the
  process above regardless of who funded the implementation effort that
  motivated it.
- **A normative change must be justifiable to an implementer who does not
  use, and has never heard of, whatever product prompted it.** If the only
  argument for a MUST is that one product needs it, that is an argument
  for the product to change.
- **The maintainer's own affiliations are disclosed, not exempted.** Where
  the maintainer builds or is paid for something that consumes RADIS, that
  relationship is stated plainly in that project's own README, and it
  confers nothing here.

The reason to write this down now is that the alternative is unfalsifiable
later. A reader should never have to wonder whether a given MUST exists
because the specification needed it or because somebody's product did —
and "trust me" is not an answer a specification gets to give.

Everything else about contributing — where to file things, how code PRs
get reviewed — is in `CONTRIBUTING.md`.
