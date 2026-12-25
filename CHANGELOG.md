# Changelog

All notable changes to this project are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Versions are derived from git tags via `setuptools_scm`; see the
[releases](https://github.com/Oisix/dbt-column-lineage/releases)
and [git tags](https://github.com/Oisix/dbt-column-lineage/tags)
for the full history prior to this file.

## [Unreleased]

## [0.6.12] - 2026-12-26

Shared links now survive sign-in.

This only affects deployments with `USE_OAUTH=true`; without OAuth nothing
changes. No configuration change is needed.

### Fixed
- With `USE_OAUTH=true`, opening a link (e.g. a shared `/cl?...` URL) without a valid session now returns
  to that link after sign-in instead of always landing on the top page. URLs over 2,000 characters (large
  `?design=` share links) still land on the top page, because the return URL is kept in the session cookie
  during sign-in, and browsers cap cookies at about 4 KB (#135).

## [0.6.11] - 2026-12-18

Runtime branding, plus a dependency refresh.

Each deployment can now show its own name, logo, accent colour and font without
rebuilding the frontend (#115, contributed by
[@CodeWithPravinMaske](https://github.com/CodeWithPravinMaske)). With nothing
configured the app looks as before. The release also refreshes the frontend
lockfile to clear the open Dependabot alerts (#130); none of them affected the
published wheel or image.

### Added
- Runtime branding. Put a `brand.json` next to the app (or point `BRAND_CONFIG` at one), and/or set
  `BRAND_NAME`, `BRAND_LOGO_URL`, `BRAND_FAVICON_URL`, `BRAND_PRIMARY_COLOR`,
  `BRAND_FONT_URL` and `BRAND_FONT_FAMILY` (env vars override the file per key) to show your company's logo, name, accent colour and font in
  the header, login page, favicon and tab title. They are served by a new unauthenticated
  `GET /api/v1/branding` and applied by the frontend at load, so no rebuild is needed (unlike
  `NEXT_PUBLIC_*`). Malformed values (non-https URLs, non-hex colours, unsafe font families) are dropped.
  All unset keeps the previous look (#115).
- A theme colour picker in the header: eight presets or a custom colour, remembered per browser and taking
  priority over the server's brand colour, with a reset (#115).

### Changed
- Refreshed the UI: a header with the logo (or the name when no logo is set) and a pill view switcher, rounded table cards with a brand-coloured
  selection ring, and a softer canvas. The accent colour and the node-type header colours (table/view/incremental/snapshot/seed, as tints of it) now come from the brand colour; defaults are unchanged (#115).
- CI uses `actions/setup-python` v7.1.0 and `actions/setup-node` v7.2.0 (#128).

### Fixed
- `text-primary` in the search selects never applied: it expanded to an invalid
  `color: 0,123,245` (#115).

### Security
- Refreshed `frontend/package-lock.json` to clear the 10 open Dependabot alerts (#130)
  (next 16.4.2 → 16.5.3, cross-spawn 7.0.6 → 7.1.2, the nested minimatch under
  `@typescript-eslint/typescript-estree` 10.2.6 → 11.0.18, plus in-range
  minor/patch updates). Lockfile only — no `package.json` range changed. The
  Next.js advisories are in `use cache` / Cache Components, the Edge runtime,
  image optimization and self-hosted response forwarding, none of which a static
  export (`output: 'export'`) served by FastAPI runs; cross-spawn and minimatch
  are lint/build-time only. The published wheel and image were not exposed.
- Node.js 26 JSON.parse RCE (CVE-2026-143945, fixed in 26.15.1): no repo change
  needed. Node runs only at build time (the Docker `node-builder` stage, CI, local
  dev), never in the runtime image, and both the `node:26` tag and setup-node's
  `"26"` already resolve to 26.15.1. Rebuild with a fresh pull of the base image
  and upgrade any local Node 26 below 26.15.1.

## [0.6.10] - 2026-11-05

Bug-fix release, centred on lineage that came back incomplete without saying so.

**If you use forward column lineage, this release changes results.** A hop that
needed more than one upstream column silently returned only the first of them
(#118, reported in [#117](https://github.com/Oisix/dbt-column-lineage/issues/117)
by [@avera-ajensen11](https://github.com/avera-ajensen11)); graphs that looked
complete were missing nodes and edges. Expect previously-absent nodes to appear.
It is independent of the warehouse dialect.

The same release makes that class of failure visible rather than silent (#120).
When sqlglot cannot parse a model or trace a column, those nodes are still
missing and the request still succeeds with 200 — but the response now carries a
`warnings` array naming what could not be resolved, and the `/cl` page shows a
banner. Until now the only trace was a single `ERROR` line in the server log, so
a partial answer was indistinguishable from a complete one. The same change also
makes the reverse path own up to a model it had to skip, which its cached index
had been swallowing on every request after the first.

Also in this release: the lineage walk is now a single shared implementation
(#119), and the frontend builds on Node 26 (#112).

### Added
- Lineage responses now carry a `warnings` array (#120) saying which parts of the graph
  could not be computed — `{kind, source, message, column?}`, with `kind` either `model_parse`
  (sqlglot could not parse that model's compiled SQL) or `column_lineage` (that column's
  `lineage()` raised). Until now these were swallowed with a single `ERROR` line in the
  server log and the endpoint returned a silently incomplete graph with 200, so a partial
  answer was indistinguishable from a complete one — which is why [#117](https://github.com/Oisix/dbt-column-lineage/issues/117)
  stayed hidden for as long as it did. The `/cl` page shows them in an expandable amber
  banner next to the truncation one; `truncated` keeps its narrow meaning (the
  `MAX_LINEAGE_SECONDS` cut only) and is unaffected.

### Changed
- The frontend is now built on Node 26 instead of Node 24 (#112), in both the `Dockerfile`
  builder stage and CI. Node 26 is the current even-numbered line (released
  2026-05-05) and enters Active LTS at the end of October 2026, which drops Node 24
  to Maintenance. Node is build-time only here — the wheel and the runtime image ship
  the static export and no Node at all — so nothing changes at runtime; this only
  lines the build up with the `@types/node: ^26` the frontend already depends on.
- `__get_sqlglot_lineage` now walks sqlglot's lineage nodes through the shared
  `__extract_lineage_node` helper (#119) instead of its own inline copy. The two had drifted
  apart only in one log string; the stated reason for keeping the copy (an argument
  overwrite believed to be "load-bearing") turned out to be the bug fixed in #118, so
  nothing stands in the way of a single implementation any more. No behavior change:
  the demo project's 66 forward/reverse cases and all `/cte` (`need_meta`) results are
  byte-identical before and after, and the helper now takes the column name so the
  CTE-parse error log keeps naming it. Because the demo project reaches none of the
  helper's interesting branches, the forward path's output on star-select-over-CTE,
  the CTE-only-label guard, UNPIVOT fan-out, joins, unions and aggregates is now
  pinned by characterization tests that pass against both the old and the new code.

### Fixed
- Reverse lineage now reports the child models it had to skip, instead of dropping them
  without a trace (#120). `__build_reverse_index` memoizes its per-source index for the
  life of the process, and a child model whose compiled SQL failed to parse was skipped
  without marking that index incomplete, so the index was stored as complete. Such a
  model is still absent from the graph — sqlglot cannot parse it — but the warning is
  now kept with the index and re-emitted on every cache hit; previously only the very
  first request could have surfaced it, and every later request for the same source
  returned the same incomplete result with nothing to show for it.
- Forward column lineage no longer drops every column but the first at a hop (#118;
  reported in [#117](https://github.com/Oisix/dbt-column-lineage/issues/117)). While collecting
  replaced column names, the per-column loop in `__get_sqlglot_lineage` reassigned its
  own `parsed_sql` argument, so from the second column on sqlglot was handed the
  previous column's projection expression instead of the model's `SELECT`. It raised,
  the handler logged `lineage error` and skipped the column, and the node/edges for it
  were silently missing. It fires whenever a hop needs more than one upstream column
  (a column derived from two others is enough — no CTE required); models that chain
  several CTEs just hit it often enough to be noticed. The loop now keeps the parsed
  result of a CTE in its own local, and a code comment that had recorded the overwrite as
  intentional ("load-bearing") is corrected. Reverse/batch lineage and the `/cte` page
  were unaffected: they pass a `scope` or a single column.
- Column lineage no longer stops dead (#103) at a Trino `table(exclude_columns(input => table(x), columns => DESCRIPTOR(...)))`
  polymorphic table function. sqlglot can't resolve its output columns, so a `SELECT *` over it never
  expanded and every column terminated on a Placeholder (no upstream node/edge). It is now rewritten to
  `(SELECT * EXCEPT (...) FROM x)` before lineage runs, keeping `x`'s qualifiers and the excluded-column set.

## [0.6.9] - 2026-10-22

Maintenance release. Lineage is traced the same way as before, but on
lowercase-normalizing dialects the upstream column names in the response are now
upper-cased (see Fixed), so a client that compares them case-sensitively will see
different strings than in 0.6.8.

Clears every open Dependabot alert by refreshing the frontend lockfile, and
fixes a backend suite that had been failing on `main` for every Python version
after sqlglot made `lineage()`'s `schema` argument required (#108). Fixes
duplicated upstream column rows on lowercase-normalizing dialects such as trino
(#104, thanks to @CodeWithPravinMaske). Raises the `sqlglot` floor to 30.11 and
documents why the CTE-label guard has to stay (#109). Adds Python 3.15 to the
supported set (#110).

### Added
- Python 3.15 (released 2026-10-09) is now tested in CI and declared in the
  `pyproject` classifiers. Every runtime dependency already ships a cp315 or
  pure-Python wheel, so nothing had to be pinned or built from source.
  `requires-python` stays `>=3.11`.

### Changed
- CI now builds the frontend on Node 24 instead of Node 20 (end-of-life since
  April 2026), matching the `node:24` stage in the `Dockerfile`, and bumps the
  `actions/setup-node` pin to v7.1.0.
- `pyproject` now requires `sqlglot>=30.11,<31` (was `>=30`). 30.11.0 is where
  sqlglot#7727 (UNPIVOT lineage) was fixed, so the regression guard in
  `test_sqlglot_unpivot_regression.py` no longer needs its `skipif` and always runs.
- The phantom-CTE filter is renamed `__is_cte_only_label` and documented as what it
  actually is: a guard against drawing a node for a lineage leaf that resolves to a
  CTE rather than a real relation. `CLAUDE.md` previously said the filter could be
  dropped once the floor passed 30.11; that was wrong. It also covers a second path
  unrelated to #7727 — `__resolve_star_select_label` walks a star-select's `FROM` and
  returns its name, and a CTE reference is an `exp.Table` in sqlglot's AST, so a
  `FROM` over a CTE yields the CTE name. Removing the guard would surface those CTE
  names as table nodes. `test_cte_label_guard.py` (renamed from `test_phantom_cte.py`)
  now pins that path explicitly.

### Fixed
- `test/unit/test_star_select_dedup.py` called `sqlglot.lineage()` without `schema`,
  which became a required argument in sqlglot 30.2x. `pyproject` pins only a floor
  (`sqlglot>=30,<31` at the time), so CI resolved the newest release and had been
  failing on `main` for both tests on every Python version. Both production call
  sites in `lineage.py` already pass `schema=`, so only the test needed updating.
- On lowercase-normalizing dialects (trino, duckdb, ...) expanding an upstream column with (+)
  no longer shows the same column twice (`insurancecardlist` and `INSURANCECARDLIST`). Upstream
  column names are now upper-cased like the rest of the request path, so node rows and edge
  handles always use one casing.

### Security
- Refreshed `frontend/package-lock.json` to clear the open Dependabot alerts
  (next 16.3.0 → 16.4.2, sharp → 0.35.5, js-yaml, browserslist, brace-expansion,
  baseline-browser-mapping, nanoid, source-map-js; react/react-dom → 19.3.1).
  Lockfile only — no `package.json` range changed. The critical Next.js advisories
  are in the Image Optimization API, `next/og` and the dev server, none of which a
  static export (`output: 'export'`) served by FastAPI ever runs, so the published
  wheel and image were not exposed; this is build-toolchain hygiene and closing the
  alerts on a public repo.
- Not fixable for now: five `braces` / `micromatch` / `fast-glob` advisories reached
  through `eslint-config-next`. There is no patched `braces`, the only `npm audit fix`
  path is a downgrade to `eslint-config-next` 14, and the chain is lint-time only —
  it never ships in `frontend_out`.

## [0.6.8] - 2026-09-25

Design snapshots generated by scripts (e.g. lineage links in automated dbt PRs)
can now say what the PR does to each model and no longer overlap (#101).

### Added
- Design snapshots: `editableTableNode.data.change` (`new` | `modified` | `existing`)
  marks what a PR does to each model — a NEW / MODIFIED badge and border color per
  status, plus a legend row when any node has one. It can be set from the node header
  in edit mode. Nodes without it render as before.
- Design snapshots: nodes with `manual: false` are auto-laid out (dagre, using rendered
  sizes) on restore instead of keeping their `position`. Generated designs that could
  not know node sizes no longer overlap. Existing links (all `manual: true`) are
  restored exactly as before.
- Edit toolbar: **Auto layout** button that releases manual positions and re-arranges
  the canvas, to fix designs that were shared with overlapping tables.

### Changed
- Toggling edit mode re-runs the auto-layout for non-manual nodes, since designed
  nodes change width between edit and view mode. This includes analyzed lineage
  fetched from the API: its nodes are re-arranged on the toggle unless you dragged them.

## [0.6.7] - 2026-09-10

Bug-fix release for column lineage on non-Snowflake dialects, prompted by
#90 (reported against trino). Thanks to @pravinm-spry / @CodeWithPravinMaske
for the report and the first fix (#92).

### Fixed
- Table references in `compiled_code` now resolve against the sqlglot schema
  for non-Snowflake dialects. The schema built from `manifest`/`catalog` was
  registered upper-cased with `normalize=False`, which only matched
  Snowflake-style unquoted identifiers; on dialects whose unquoted identifiers
  fold to lowercase (trino, duckdb, postgres, ...) every lookup missed, so even
  `select id, jan from db.schema.model` produced no upstream edge, `select *`
  never expanded, and a `select *` over a join left an empty extra node. The
  schema now uses `normalize=True` with the manifest's original case, so both
  sides follow the same dialect rules (root cause behind #90).
- A column whose lineage passes through a `SELECT *, ROW_NUMBER() OVER (...) FROM x`
  dedup subquery ("latest row per key") no longer dead-ends with an empty
  `labels` set. sqlglot's lineage walk can terminate on the dedup subquery's
  own `Select` (wildcard projection) instead of an `exp.Table`; that leaf is
  now unwrapped back to its underlying table so lineage keeps resolving.
- Table labels now use `Table.name` instead of a raw f-string of `.this`, so a
  quoted identifier (e.g. `"raw_doctors"`) no longer produces a phantom node
  whose name still carries the quotes and fails to match the real dbt model.

## [0.6.6] - 2026-08-07

This is the first release since the project became company OSS: the
repository moved to the `Oisix` organization and is now public. Most of the
changes below come from the architecture and security reviews that gated
that publication.

### Security
- `/dashboards` no longer returns exception text to the client. The Looker
  handler put `str(e)` in the response `message`, which became the HTTP 500
  detail and could expose internal paths and library state; the details now
  go to the log only (CodeQL `py/stack-trace-exposure`).
- The CI workflow now declares `permissions: contents: read`, so its
  `GITHUB_TOKEN` is no longer granted the default write scopes
  (CodeQL `actions/missing-workflow-permissions`).
- CORS no longer allows every origin. `allow_origins` was `['*']` alongside
  `allow_credentials=True`, which makes Starlette reflect the caller's origin
  and would let any site read authenticated responses. The allowlist now
  defaults to `http://localhost:3000` (the frontend dev server) and is
  configurable via `CORS_ALLOW_ORIGINS`. Same-origin deployments — including
  the packaged app, which serves the built frontend itself — are unaffected.
- OAuth tokens are no longer written to the debug log: the Google token
  endpoint response (`access_token`, `refresh_token`, `id_token`) was logged
  verbatim, and the session's access token was logged on every page request.
  The former now logs only the status code and response key names.
- Forced `sharp` (an optional dependency of `next`, unused at runtime since
  the frontend is a static export) from 0.34.5 to 0.35.3 via an npm
  `overrides` entry, clearing the Dependabot alert for the libvips CVEs
  (CVE-2026-33327/33328/35590/35591). `next` still declares `^0.34.5`, so
  drop the override once it catches up.
- Bumped the transitive `brace-expansion` copies in the frontend lockfile
  again (1.1.16 → 1.1.18 and 5.0.8 → 5.0.9) for CVE-2026-14257 — the 1.x
  backport of the fix shipped after the advisory was published.
- CI now pins GitHub Actions to full commit SHAs (with the tag noted in a
  comment) instead of mutable major-version tags; Dependabot keeps the pins
  up to date via the existing `github-actions` ecosystem entry.
- Bumped the transitive `brace-expansion` copies in the frontend lockfile
  (1.1.15 → 1.1.16 and 5.0.6 → 5.0.8) to clear two high-severity Dependabot
  alerts that Dependabot could not raise PRs for (nested transitive pins).

### Added
- `.github/CODEOWNERS`: default owners for the whole repository
  (maintainer plus two co-maintainers).
- `CONTRIBUTING.md`: adopted the Developer Certificate of Origin —
  commits must be signed off (`git commit -s`).

### Changed
- `CODE_OF_CONDUCT.md`: conduct reports now go to the maintainers listed in
  `.github/CODEOWNERS` (same pattern as `SECURITY.md`) instead of a personal
  email address.
- `.gitignore`: ignore `uv.lock`. Dependencies are declared in
  `pyproject.toml`; the lockfile is a local artifact of whichever installer
  a contributor happens to use.
- The repository moved to the `Oisix` organization. Every GitHub URL in
  `pyproject.toml` (`[project.urls]`), `README.md`, `CHANGELOG.md`,
  `SECURITY.md`, and `.github/ISSUE_TEMPLATE/config.yml` now points at
  `Oisix/dbt-column-lineage`. GitHub permanently redirects the old paths,
  so existing links and clones keep working; the PyPI package name and
  install instructions are unchanged.
- `SECURITY.md`: vulnerability reports are triaged by the maintainers
  listed in `CODEOWNERS`; noted that GitHub private vulnerability reporting
  is unavailable while the repository is private — contact the `CODEOWNERS`
  maintainers directly in that case.

### Removed
- `test/.gitkeep`: obsolete — the tracked `test/unit/` suite already keeps
  the directory in existence.

## [0.6.5] - 2026-07-02

### Changed
- `SECURITY.md` now points to GitHub private vulnerability reporting only;
  the contact email address was removed there and from the package metadata
  (`authors` in `pyproject.toml`).
- README: removed the CI badge and the demo GIF embed, which do not render
  outside the repository.

## [0.6.4] - 2026-07-02

### Changed
- Maintainer contact email in `pyproject.toml`, `SECURITY.md`, and
  `CODE_OF_CONDUCT.md` switched to a personal address. PyPI package
  metadata reflects the new address from this release onward.

## [0.6.3] - 2026-06-22

### Added
- **`?export=png` deep link**: opening `/cl?...&export=png` (typically with
  `?design=`) fits the view, captures the canvas, and downloads it as a PNG
  automatically — no clipboard and no interaction needed, so a headless browser
  or CI can produce a static preview image in one step. The capture path no
  longer relies on the clipboard, so the bottom-right **Copy** button now falls
  back to a download when `ClipboardItem`/`navigator.clipboard.write` is
  unavailable (HTTP origins, some browsers) instead of just failing.

## [0.6.2] - 2026-06-12

### Added
- **UI guide** (`docs/ui-guide.md`, linked from the README): every operation on
  the lineage canvas and the CTE page, edit / design mode, deep links — plus the
  **design snapshot JSON spec** with `?design=` URL one-liners (lz-string /
  Python `lzstring`), so designs can be generated programmatically (e.g. by CI
  or an LLM agent attaching a design link to an automated dbt PR).
- CI now tests Python 3.13 and 3.14 (classifiers updated accordingly).

### Fixed
- **Edit mode: Import was a no-op on a loaded graph.** The dagre relayout
  effect read stale React Flow state and overwrote the imported snapshot with
  the previous graph. Imports (and large `?design=` restores) now keep all
  nodes, names, and columns.

### Changed
- Python dependencies are now single-sourced in `pyproject.toml`
  (`requirements.txt` removed); the Docker image installs from
  `[project.dependencies]` and no longer bundles `looker-sdk` (runtime never
  imports it — it stays in the `[looker]` extra for the offline analyzer).
- sqlglot 30.11.0 fixed UNPIVOT lineage (sqlglot#7727); the regression canary
  now asserts the fixed behavior. The phantom-CTE filter remains for
  sqlglot 30.x < 30.11 installs.

## [0.6.1] - 2026-06-11

### Changed
- Home landing page: clearer hero copy ("Column-level lineage for dbt") with a
  one-line value prop and an "Open the graph" CTA.

### Fixed
- Browser tab title typo: "dbt column linage" → "dbt column lineage".

## [0.6.0] - 2026-06-11

First release published with its runtime dependencies declared — earlier
versions (0.5.x) install without them and are effectively broken; use 0.6.0+.

### Fixed
- **Packaging: declare runtime dependencies.** `sqlglot`, `fastapi`, `uvicorn`,
  `requests`, `pytz`, `itsdangerous`, and `typer` are now listed in
  `[project.dependencies]`. Previously they lived only in `requirements.txt`, so
  `pip install dbt-column-lineage` installed the package without its
  dependencies. **Upgrade strongly recommended.**

### Added
- **Edit mode: edit existing models.** Each analysis model now has an
  **"Edit (design)"** item in its node menu (edit mode only) that converts it
  into an editable design node — name, columns, materialization, and PKs become
  editable. Column edges are preserved (handle IDs are unchanged).
- **Editable materialization type** (`table` / `view` / `incremental` /
  `snapshot` / `seed`) on design nodes, via a selector in the node header. The
  header color follows the type (matching the legend); the dashed border keeps
  signalling "editable". New nodes default to `table`. Round-trips through the
  `?design=` snapshot / Export.
- Replaced the default Next.js favicon with a lineage-themed `icon.svg`.
- `LICENSE` file (MIT) — the license was declared in metadata but the text was
  missing.
- `looker` optional extra for `looker-sdk` (only needed to run the offline
  `tools/looker_analyzer.py`; the runtime never calls the SDK).
- Project metadata: richer `description`, `keywords`, and `Homepage`/`Issues`/
  `Changelog` URLs.
- GitHub Actions CI: backend tests (Python 3.11/3.12) + frontend lint/build.
- Community docs: `CONTRIBUTING.md`, `SECURITY.md`, `CODE_OF_CONDUCT.md`, issue
  and pull-request templates.
- README demo GIF and a synthetic, warehouse-free demo project under `demo/`.
