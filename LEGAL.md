# Legal notes and disclaimer

## What ats-parser claims, and what it does not

ats-parser reports **verified field-level compatibility**. That means: for the parser
backends bundled with this tool, it shows which resume fields (name, email, phone,
location, job titles, employers, dates, education, skills section) were extracted
correctly. Results are given as field counts, for example "11/12 fields parsed".

- It does **not** produce an "ATS score", and it does not guarantee that a resume will
  pass, rank in, or be read correctly by any applicant tracking system.
- Export profiles named after Workday, Taleo, Greenhouse, iCIMS, LinkedIn and Bayt are
  this project's conservative formatting conventions. They are not published by, endorsed
  by or affiliated with those companies. All product names are trademarks of their owners.
- Benchmark numbers come from a synthetic corpus described in `README.md`. They measure
  agreement on that corpus only.

## Content integrity

ats-parser never fabricates resume content. The exporter only re-lays out text that the
user supplied or that was parsed from the user's own file; `tests/test_export.py` checks
that every word in an export comes from the source resume or a standard heading. There is
no AI resume writing in this release.

## Acceptable use

Do not use ats-parser to scrape ATS or job sites, to mass-apply to jobs, or to automate
LinkedIn or any other platform in breach of its terms. The tool has no such features.

## Personal data

- Results are stored only when explicitly requested (`store=true`), encrypted at rest with
  Fernet (AES-128-CBC + HMAC-SHA256) using `ATS_ENCRYPTION_KEY`.
- Stored records can be deleted at any time (`DELETE /resumes/{id}`); deletion is permanent.
- Uploaded files are processed in a temporary directory that is removed after each request.
- PII is not written to logs by default (`ATS_LOG_PII=false`).
- User data is never used to train models. Any future training would require explicit,
  separate consent.
- Commercial parser adapters (Textkernel, Daxtra, RChilli) are disabled unless an API key
  is configured; enabling one sends resume content to that vendor under your agreement
  with them.

## Bundled corpus

All ground-truth resumes in `data/ground_truth/` are fictional. Emails use `example.com`;
US/Canadian and UK phone numbers use reserved fictional ranges; other numbers are randomly
generated. Any resemblance to real people is coincidental.

## License

MIT, see `LICENSE`. Third-party components keep their own licenses: pyresparser (GPL-3.0)
and Apache Tika (Apache-2.0) are optional and run as separate processes; LibreOffice
(MPL-2.0) is invoked as an external program.

This document is not legal advice.
