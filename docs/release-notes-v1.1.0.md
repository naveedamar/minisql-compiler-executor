# MiniSQL v1.1.0 release notes

The production workbench is available at [tryminisql.vercel.app](https://tryminisql.vercel.app/).

## Dataset preview

- Preview the first 5 rows by default, or select 10, 15, 20, or 25 rows.
  If the dataset is smaller, the preview shows the available rows.
- The workbench keeps the selected size when you upload a new CSV, edit the
  source, or reload the sample. Changing the size reuses rows already loaded.
- The preview is capped at 25 rows. Type inference and SQL execution still
  use the full dataset. [Dataset preview API](api.md#preview-a-dataset)

## Workbench fixes

- The examples dropdown shows the selected example while the editor matches
  its SQL. Edited SQL shows **Custom query**, and clearing the editor
  resets the dropdown to **Examples**.
- Output from an earlier run remains labeled **Previous run** after an input
  changes. **Run Query** refreshes the results, and **Explain** opens the
  execution plan for the submitted query.
- The mobile header wraps its controls when needed to fit a 320 px viewport.

## Appearance and metadata

- The dark theme uses graphite surfaces and violet accents while retaining
  semantic colors for syntax and compiler states.
- The README, API documentation, canonical URL, and social metadata point to
  the new production domain.

[Changelog](../CHANGELOG.md) · [v1.0.0 release notes](release-notes-v1.0.0.md)
