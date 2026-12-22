# MiniSQL v1.0.0 release notes

MiniSQL v1.0.0 packages the SQL-over-CSV compiler and interactive workbench for
Vercel Hobby. It includes the editor, CSV previews, phase-by-phase artifacts,
interactive syntax trees, optimization explanations, execution plans, and
result export.

## Deployment changes

- The native Vercel Python runtime loads the existing Flask application in
  `app.py`. The favicon, styles, and scripts live in `public/`.
- `GET /health` reports whether the Flask instance is responding. No keys,
  session secret, database, or upload storage are required.
- Install from `requirements.txt` and run `python app.py` for local use.
  [Vercel deployment steps](../README.md#deploy-to-vercel-hobby)

## Resource limits

- The dataset panel and help dialog show the 1 MiB UTF-8 file cap, 10,000-row
  cap, and 128-column cap. The help dialog also lists the CSV text cap of
  1,048,576 characters and the default 2 MiB JSON request cap.
- API responses are limited to 4 MiB after JSON escaping, including compiler
  artifacts and results. A report that cannot fit returns a structured 422
  diagnostic. The existing projection limits still apply.
  [API limits](api.md#request-and-resource-limits)

MiniSQL supports one in-memory CSV per query and a read-only SQL subset.
See the [SQL grammar](sql-grammar.md) for syntax, data types, and CSV rules.
