---
name: Bug report
about: A contradiction, incorrect fixture, broken schema or documentation problem
title: ""
labels: bug
---

**Specification revision and affected section / artifact**
Include the commit and file or case ID. Implementation-specific defects
belong in the relevant component repository; cite them here if they expose
a disagreement with the specification.

**What happened**

**What you expected**

**How to reproduce**
Steps, request/response bytes, or a minimal JSON fixture —
whatever gets someone else to the same behavior fastest.

**If this is a consumer-behavior bug** (something about how a cache
handles staleness, invalidation, `Vary`, admission, etc.), please either:

- cite the closest scenario in `conformance/behavior/` (a `bhv-NN` id) and
  say how your case differs, or
- attach an identified consumer's `radis-check` report, using the
  [documented checker setup](https://openradis.org/operate.html#challenge).

This is the fastest way to turn a report into a fix: a scenario the
maintainer can run beats a description of what you saw.

**Environment**
Validator version, implementation/runtime version and OS, if relevant.
