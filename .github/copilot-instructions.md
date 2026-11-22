# Project instructions

This project extracts public clinical-trial registry results and formats them for human curation. Read `README.md` for current behavior and run `python -m unittest discover -s tests -v` after changing extraction or formatting logic.

## Data integrity

- Preserve source sentences and values verbatim. Do not paraphrase, normalize, infer, or fill missing clinical results.
- Keep provenance explicit: distinguish a direct source response from a record found through a linked identifier.
- Never silently substitute a registry record when an exact identifier match was not verified.
- Omit the separate `Time Frame` field from every output table.
- Keep Participant Flow and Baseline Characteristics in one patient-demographics table; keep Outcome Measures in one combined table.
- Format result tables with arms as columns, a first label column, shared arm title/description rows at the top, and labeled result sections. Use merged cells for section and explanation rows and solid borders for rendered/HTML-copied tables.
- Do not repeat identical arm/group titles, descriptions, analyzed-participant counts, or analysis-population descriptions on every result row. Present shared values once at the top of the relevant table; retain outcome-specific differences next to the outcome.
- For adverse events, include all-cause mortality separately; put only source-tagged selected events in the selected table; keep all remaining serious and other events together.
- Do not interpret adverse-event taxonomies or clinical significance.

## Implementation

- Keep the initial app dependency-free and local-only unless the user approves an architectural change.
- Treat registry data as untrusted input in both Python and browser code. Use `textContent` for displayed registry strings; do not inject registry text as HTML.
- Bound network timeouts, validate identifiers, and report registry/API errors explicitly.
- Add fixture-based tests for source shapes and every mapping rule. Do not require a live API in unit tests.
- When adding registry support, verify its official endpoint and access terms, document provenance and limitations, and add tests before claiming support.
- WHO ICTRP data are subject to WHO's non-commercial-use terms. Attribute ICTRP, preserve the displayed last-refreshed date, and do not treat a results-available flag or link as an extracted results table.
- For non-ClinicalTrials.gov registration fields, use the requested curation titles as separate copyable bullet lists. Map only explicit source fields or explicitly labeled subfields; preserve source wording, leave missing values unreported, and never infer fields such as Pivotal Trial, Line of therapy, or Primary End Date.
