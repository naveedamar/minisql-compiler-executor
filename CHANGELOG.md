# Changelog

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
