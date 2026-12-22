# Changelog

## v1.1.0

- Added a dataset preview selector with a 5-row default and choices up to
  25 rows. The workbench reuses loaded preview rows and preserves the
  selected size when the dataset changes.
- Fixed the example dropdown so it follows the SQL editor. It keeps the
  example name, shows **Custom query** for edited SQL, and returns to
  **Examples** when cleared.
- Labeled results and diagnostics from an earlier run as **Previous run**
  after inputs change.
- Fixed horizontal overflow in the mobile header at 320 px.
- Refined the dark theme with graphite surfaces and violet accents.
- Updated the production URL and page metadata. [v1.1.0 release notes](docs/release-notes-v1.1.0.md)

## v1.0.0

- Prepared the Flask application for Vercel Hobby’s native Python runtime
  and moved public assets into the documented CDN directory.
- Added a lightweight health endpoint, a complete API response cap, and
  visible CSV upload and dataset limits in the workbench.
- Added release regression coverage for request and response sizing, Unicode,
  file boundaries, and operation without browser storage.

## Phase 5

- Added compiler and API regression coverage and browser tests for both
  themes, responsive layouts, visualizations, uploads, and exports.
- Added structured diagnostics for request, CSV, SQL, and result limits.
  Malformed Unicode is rejected before compilation and oversized integer
  computations produce positioned runtime diagnostics.
- Added a content security policy and complementary response headers.
  Workbench rendering avoids rebuilding hidden AST views and repeatedly
  repainting outputs from a previous run.
- Added a favicon and page metadata, refreshed the README with screenshots,
  and documented the compiler, grammar, API, and contribution workflow.
- Added GitHub Actions checks and separate development and WSGI dependency sets.

## Previous phases

- **Phase 4.** Added guided compiler steps, interactive AST diagrams, rewrite
  links, and measured operator row counts.
- **Phase 3.** Added the workbench, CSV preview and uploads, themes, result
  pagination, and copy and export controls.
- **Phase 2.** Improved compiler correctness, type rules, and optimization.
- **Phase 1.** Fixed compiler, API, and frontend reliability issues.
