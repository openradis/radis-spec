# Contributing to `radis-spec`

## Where to contribute

The five public repos — `radis-spec`, `radis`, `radis-edge`, `radis-check`,
`radis-sync` — are the contribution surface. File issues and open pull
requests there, against the repo whose question matches your change (see
each repo's README for which repo owns what — the "RADIS ecosystem" table
near the top of every one of them). If your change belongs in a different
repo than this one, that table is where to find it. You never need access
to the private integration monorepo to contribute; it doesn't exist from a
contributor's point of view.

## How a contribution lands

**The public repository you open a PR against is canonical.** Once CI and
review pass, the PR merges there and is done. Access to the private
integration monorepo is never part of the contribution path.

The maintainer periodically imports the public repositories into a private
integration tree to exercise the whole stack together. That tree is a test
laboratory and history archive, not an authority that can delay, rewrite, or
supersede a merged public change. Work originating in the integration tree
returns to the public repositories through ordinary reviewed commits before
it becomes part of a public release.

Before the repositories first become public, they are necessarily prepared
from that integration tree. This is a launch transition, not the
community-maintenance model.

## Before opening a PR

This repository contains prose, schemas and JSON artifacts; no Rust build is
required. With Python 3 and a virtual environment:

```console
python3 -m venv .venv
.venv/bin/python -m pip install jsonschema
.venv/bin/python conformance/validate.py
```

The validator checks suite/scenario schemas, identifiers and artifact
identity. It does not execute a running cache. See the
[CI workflow](.github/workflows/ci.yml) and
[conformance guide](conformance/README.md) for the checks and report formats.

## Changing the spec

`radis-spec`'s delivery profile is normative prose; it doesn't change by
drive-by PR. Open an issue or start a Discussion on `radis-spec` first.
See `docs/GOVERNANCE.md` for the full policy — in short, a spec change
needs a public issue/Discussion, a dated Changes entry, and updated or
added conformance artifacts in the same change; a normative change also
needs an executable test.
