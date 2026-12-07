# Trial Table Curator

A small web app for turning clinical-trial results into copyable tables. Paste a registry ID, review the extracted values against the linked source record, then copy individual tables or all tables as Markdown or tab-separated values (TSV).

The app footer credits Pratiksha Balaji (GitHub: `Tri0xa`) and provides `pratiksha.balaji@molecularconnections.com` for issue reports.

## Run locally

Requirements: Python 3.10 or later. No third-party Python packages are needed.

```powershell
python tableformulation.py
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000) and enter a trial ID such as `NCT04092582`.

Stop the local server with `Ctrl+C`.

## Deploy on Render

The included `render.yaml` configures a free Render web service. To deploy:

1. Sign in to [Render](https://dashboard.render.com/) and connect the GitHub account that can access this repository.
2. In Render, choose **New > Blueprint**, select `Tri0xa/clinical-trial-table-curator`, and deploy the Blueprint from the `main` branch.
3. Wait for the build and deploy to finish, then open the `onrender.com` URL shown for the service.

The service is public: anyone with its URL can use it. The free instance may spin down after inactivity, so its first request after a pause can take about a minute. It has no persistent storage and the app does not save lookup results. Trial identifiers are sent to the relevant official registry for lookup; do not enter participant-level or other personal information. Review Render's current [free instance limits](https://render.com/docs/free).

## Registry access

- **ClinicalTrials.gov:** NCT IDs and exact linked identifiers are retrieved using the official [ClinicalTrials.gov API v2](https://clinicaltrials.gov/data-api/about-api). Posted results from an exact matching ClinicalTrials.gov record take priority. If the record has no posted results, the app still uses its verified protocol fields for the requested curation fields (including outcomes, design, eligibility, identifiers, dates, status, sponsors, and interventions); it does not treat protocol information as trial results or replace it with a sparser WHO record.
- **WHO ICTRP fallback:** When no exact ClinicalTrials.gov record is available, the app searches the official [ICTRP Search Portal](https://trialsearch.who.int/) and verifies the input against the record's Main ID or Secondary ID(s). It returns separate copyable bullet fields using the requested titles. Inclusion and exclusion criteria recognize numbered and parenthesized uppercase source markers as separate top-level bullets, with sequential lowercase subcriteria shown as indented circle bullets. All-uppercase criteria prose is converted to sentence case for readability, retaining recognized medical acronyms and source proper names. Explicit age minimum/maximum and sex eligibility encoded in the criteria text are mapped to Other Inclusion Criteria; disease terms and drug names may also be mapped from an unambiguous source title or administration statement when a dedicated field is blank. These mappings use source-stated information only. Primary/secondary endpoints are individual bullets, while secondary objectives and timepoints are not included. Experimental Design always has exactly four bullets (Allocation, Intervention Model, Masking, Primary Purpose). Further Comments has a bold Official Title bullet followed by a Brief Summary bullet with an indented circle summary. Missing values are shown as not reported, never guessed. The source record and results links/status are retained in the header/notice, not rendered as extra result tables or unrelated registry fields. If the record identifies ClinicalTrials.gov as its primary registry, the app checks that exact NCT ID with API v2, using its results if posted or its protocol fields if results are not posted. Results from other primary registries remain linked, not represented as extracted results tables.
- WHO ICTRP primary and secondary outcome values are accepted both with endpoint subfield labels and as semicolon-separated registry values.
- **WHO data terms:** ICTRP data are publicly available, but WHO prohibits using them for marketing, promotional, or commercial purposes. The app includes source attribution and the record's last-refreshed date. Use the ICTRP adapter only for non-commercial research/curation, keep data current, and review the [WHO terms](https://www.who.int/tools/clinical-trials-registry-platform/network/who-data-set/downloading-records-from-the-ictrp-database).

The source name and URL are included with extracted data. If no exact record is found, the app reports that limitation rather than silently substituting another trial. Protocol fields are labeled separately and are never presented as posted results.

## Tables and curation rules

The result view creates:

1. **Patient demographics:** Baseline Characteristics in an arm-as-columns table.
2. **Further Comments:** Participant Flow in its own arm-as-columns table, with arm titles and descriptions shown once at the top.
3. **All-cause mortality:** reported death counts formatted as affected / at-risk (percentage), with the corresponding column label and the registry's explanation when supplied.
4. **Selected adverse events:** includes only events explicitly tagged as selected in source data. ClinicalTrials.gov API v2 does not currently return such a tag, so this table may be empty; the app does not guess which events should be selected.
5. **Adverse events (serious and other):** includes only source-reported Serious Adverse Events and Other Adverse Events categories, omitting a category when its totals are absent. Each table labels the arm columns `Affected / at Risk (%)`; each category has a `Total` row with affected participants / participants at risk and the calculated percentage when the source provides both counts. Individual event rows, reporting thresholds, and explanations are omitted from this table.
6. **Efficacy / General Explanation:** all reported outcome measures, including pharmacokinetic and pharmacodynamic outcomes, are combined in one arm-as-columns table. Outcomes are labeled by title and type; descriptions and statistical-analysis details are omitted, except source-reported P-values.

Tables follow a registry-style layout: arm/group columns across the top, then arm titles once and arm descriptions where applicable, followed by labeled result rows. Outcome tables omit arm descriptions. Table gridlines are solid. Shared analyzed-participant counts appear once when they are the same across outcomes; when counts differ, the relevant values are retained with their outcome.

Source text and values are kept as reported; only structural labels/formatting are added. Separate `Time Frame` fields are omitted per the curation rule. The app does not interpret clinical meaning or fill in missing values.

Use **Copy formatted table** to copy solid-bordered results tables or bullet lists for rich-text editors, **Copy Markdown** for plain Markdown, or **Copy TSV** for spreadsheets. **Copy all formatted tables** copies the entire set.

## Project files

- `tableformulation.py` — local HTTP server, registry lookup, and result normalization.
- `static/index.html`, `static/app.js`, `static/style.css` — browser interface and copy/export behavior.
- `tests/test_tableformulation.py` — offline tests for extraction and table rules.
- `.github/copilot-instructions.md` — project-wide contribution guidance.
- `.github/agents/registry-data.agent.md` — focused registry-source integration agent.
- `.github/agents/table-curation.agent.md` — focused table mapping and fidelity agent.

## Test

```powershell
python -m unittest discover -s tests -v
```

Tests use local fixtures and do not call a live registry.

## Data handling

The server binds to `127.0.0.1` by default for local use. On Render, it binds to the host and port provided by the platform. Trial identifiers are sent to the ClinicalTrials.gov API or WHO ICTRP for lookup. The app does not persist requests or results. Do not enter participant-level information or other personal data.

## Known limitations

- This is a curator aid, not a clinical interpretation or a validated data-entry system. Always verify copied output against the linked registry record.
- Registry pages and APIs can change, omit results, or be temporarily unavailable.
- ClinicalTrials.gov provides the detailed results-table mapping. WHO ICTRP registration data are mapped only when an explicit source item or labeled subfield matches the requested curation field; its Results table currently provides results-status/source information, not detailed result rows. Missing or unsupported values are not inferred.
- WHO ICTRP records can be stale relative to their primary registry. Check its displayed last-refreshed date and verify the original record before curation.
