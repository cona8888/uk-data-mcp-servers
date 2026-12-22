# Groundwork desk study and GI planner

Groundwork combines preliminary desk-study evidence gathering with a historic
investigation review and ground-investigation gap register. It uses this
repository's MCP tools to retain the link between each record, the provider
request, source terms and the questions that still need investigation.

The local browser application, `desk_study` MCP tool and `desk-study` CLI share
one workflow. The application calls the MCP tool through the official SDK's
in-memory protocol transport. No AI model, provider API key, hosted account or
external JavaScript service is required.

## Start the application

For the one-command launcher and first-time setup, use the
[quick-start guide](QUICKSTART.md).

Install the repository following the README, then run:

```text
uk-data-mcp app
```

Open `http://127.0.0.1:8765`. Use `--port 8766` if another application occupies
the default port. The app binds to the loopback interface. It is a local
workspace; public hosting and multi-user authentication are outside this release.

On Windows PowerShell with the repository virtual environment:

```powershell
.\.venv\Scripts\python.exe -m uk_data_mcp app
```

Load the **public Birmingham example** to explore the interface without live
provider requests. The [22 December 2026 demo](../src/uk_data_mcp/demo_groundwork_1_1.json)
has three wide candidates and six additional nearby records, one groundwater
series and two recorded flood-service timeouts. It uses smaller limits than
the [16-site benchmark](GROUNDWORK_P1.md). The
[archived October demo](../src/uk_data_mcp/demo_desk_study.json) remains available.
The examples use public points without defined construction boundaries.

A [draft desk-study report](desk-studies/birmingham-draft-geotechnical-desk-study.pdf)
and its [editable Markdown source](desk-studies/birmingham-draft-geotechnical-desk-study.md)
review the fresh 28 October Birmingham run. Revision **D03** adds Edgbaston BH3
and TP1-TP6 to the D02 review: thirteen physical exploratory holes represented
by thirteen BGS PDFs and forty archive pages. Repeated log sheets and drawings
are counted once as evidence. The findings include TP4's former bathing-pool
base, loose ash/debris fill, pungent water and excavation collapse, with targeted
follow-up in the revised GI plan. The [factual log-review audit record](../examples/birmingham_original_log_review_2026-10-28.json)
retains source URLs, hashes, page references, conversions and uncertainties;
original scans are not redistributed. A [separate index follow-up](../examples/birmingham_edgbaston_index_followup_2026-10-28.json)
extends discovery to twenty-six distinct candidates from 423 provider-reported
box matches; coverage remains partial. The demonstration's site boundary and
works, current groundwater conditions and design parameters remain unresolved.
The frozen app export is unchanged; D03 is a subsequent review.

The separate [Birmingham groundwater map](maps/README.md) plots 12 EA monitoring
locations within 15 km of the city centre, retrieved through the MCP on
29 October 2026. Download its HTML and open it to inspect dates, mAOD values and
quality flags offline. These differently dated observations do not establish a
current groundwater surface or groundwater depth at the demonstration site.

For a smaller project to check, download the [Leeds small-house workspace](../examples/leeds_small_house_example_2026-10-29.json)
and choose **Open saved study** in Groundwork. This hypothetical example is one
two-storey house of about 100 m2 footprint, without a basement, at a Leeds
demonstration point. It reuses evidence retrieved through the MCP on 29 October
2026 and adds the housing-specific investigation questions without another
provider run. It contains 20 index candidates, 12 open GI tasks and seven unknown
design parameters. It does not identify a real development parcel.

The [validation record](../examples/leeds_small_house_validation_2026-10-29.json)
retains the tested code commit, request trace, hashes, coverage and limitations.
The revised app resolves the two presentation issues recorded in October.
When the BGS lithology field is blank it labels the fallback from `rock_d`.
The CLI also preserves CSV line endings on Windows. The archived source
evidence remains intact. No original logs or AGS files were
downloaded, and the groundwater search returned no stations. This example
therefore checks empty groundwater discovery rather than a populated reading
selection. Load the workspace using **Open saved study**.

For a fresh study, enter the project name, location, nation, search radius,
development type and proposed works. Review the advanced request limits before
running it. The point and nation are supplied by the user; they are not a
surveyed boundary or an independently geocoded nation.

## Evidence and record review

The workflow queries regional bedrock and superficial geology, SOBI and AGS
investigation indexes, and recorded landslides where configured. In England it
also queries EA monitoring stations, current flood warnings, groundwater
stations and the local planning authority, then follows a bounded selection of
groundwater measures. Original logs, PDFs and AGS files are linked for review;
the server does not download or interpret them.

Each evidence entry keeps its query arguments, result status, raw provider data,
source attribution and licence scope, request URL, retrieval time, response hash,
pagination, warnings and available observation metadata. The Sources view and
the exported report expose this register. An empty result and a failed request
remain different outcomes.

### Finding nearby records

The wide search is retained. When it reaches the page limit with a valid
continuation, the extra search starts with the 100 m enclosing box. It follows
crowded pages first. If a box is exhausted without a point in its circle, the
next box doubles in radius, staying smaller than the wide search. The additional
budget applies separately to SOBI and AGS. Complete, failed and stalled wide
searches do not trigger extra pages. A 100 m wide search needs no duplicate pass.

**Nearest records retrieved** gives each index's unique count, reported wide
box total, additional candidates, positions within 100 m, inside or outside
the search radius, and missing positions. A percentage needs a consistent,
positive total and identifiable records. It describes the sampled index box.
The denominator for the circle is unknown. The **Historic investigations**
filters use the unrounded WGS84 geodesic distance. A boundary flag marks
where reported precision could change membership. Unknown precision stays
unknown. If repeated positions disagree, check the retained sources.

### Reading water observations

In England, the study ranks stations by nominal distance within the specified
radius. It retains out-of-radius and unresolved stations as context. Explicit
groundwater metadata takes precedence over unclassified references. Compact
references may need a description lookup, capped at twice the series budget
and at most ten. Conflicting or missing identities and other parameters are
excluded from observations. Check the source register and omissions.

Each verified series keeps the latest result and an optional history query.
The [EA Hydrology API](https://environment.data.gov.uk/hydrology/doc/reference)
window ends on the UTC date of the measure lookup and is inclusive. Logged
groundwater is sampled at 09:00. Dips retain their recorded times. One page
returns at most 400 rows per series. A failed or empty history leaves the
latest result visible. Direct MCP calls to `hydrology_readings` default to
latest only. Set `history_days` from 1 to 366 and, for a year, `limit` to 400.

Read **Good** and **Unchecked** separately. Only finite mAOD samples with
a valid time in the requested window and a unique timestamp enter those
ranges. Other qualities and missing readings remain in the source data.
Seasonal groups are Dec–Feb, Mar–May, Jun–Aug and Sep–Nov. They can cross
years, omit months and miss peaks. A reading older than 90 days at retrieval
is flagged for review. This threshold is a display aid. Check the aquifer,
screen interval, ground and water datums, station status and monitoring
period before using evidence. No aquifer is inferred from regional geology.
Neither elevation nor nearby depth establishes the site's design water level.

### Human review

Historic investigation records have four human review states:

| State | Meaning |
|---|---|
| Unreviewed | No relevance decision has been recorded |
| Relevant | The reviewer considers the record relevant; record the basis in notes |
| Not relevant | The reviewer has excluded it; retain the reason and source |
| Needs review | More information or specialist review is needed |

Review location precision, investigation purpose, age, depth, sampling,
stratigraphy and test quality in the original files before deciding relevance.
The app does not automatically infer that a nearby record applies to the site.
Coordinates in WGS84 can support an approximate straight-line distance; BNG
coordinates remain in the raw properties without automatic conversion. A missing
distance stays unknown. A record's update date is not its investigation date.

The AGS index uses its location identifier and project name for the candidate
reference and name. Its `loca_fdep` field maps to recorded final depth in metres,
following the [official AGS 4.1.1 dictionary](https://www.ags.org.uk/content/uploads/2022/02/AGS4-v-4.1.1-2022.pdf).
The source properties and BGS identity remain alongside those display fields.

Repeated records with the same stable identity within one collection are
deduplicated, with their evidence references retained. SOBI and AGS records are
kept separate because similar names or locations do not establish that they are
the same physical investigation. Candidate counts are counts of retained index
identities, not necessarily distinct physical boreholes.

## GI gap planning

The register proposes evidence questions for the selected development type. It
covers the site and proposed works, original investigation review, detailed
ground model, groundwater, material properties, site history, relevant mining
and ground hazards, utilities and access, and terrain/walkover evidence. Failed,
omitted and incomplete queries create additional source-coverage tasks.

The proposed priorities support review of evidence acquisition. They are not
hazard probabilities, measured site conditions or a prescribed drilling schedule.
The planner does not set investigation locations, quantities, depths or test
frequencies. Agree those with the geotechnical engineer after reviewing the
proposed works and conceptual ground model.

Gap tasks can be **open**, **in progress** or **closed**. Record a non-blank
review note before closure. Removing it reopens the task in the app. Closing a
task records a workflow decision; it does not certify that the underlying
engineering issue is resolved. Strength, stiffness, permeability, design water
level, allowable bearing pressure and utility clearance remain unknown in the
report even after tasks are closed.

## Save and export

Review edits remain in browser memory. Download the JSON workspace to save the
evidence and decisions, then use **Open saved study** to restore it. Refreshing or
closing the tab before saving loses unsaved edits. The server does not store
project names, notes or completed workspaces.

**Validation is local.** Version 1.1 stores a SHA-256 checksum of the project,
site, limits, timestamps, evidence and omissions. The app, CLI and offline
checker compare retained queries, source details, pagination and station
identities, then rebuild candidates, water observations, warnings and GI tasks.
Only human review fields are editable. Display counts are recalculated.
Version 1.0 files use the original distance and register rules and lack a
checksum. A mismatch blocks opening or export. Preserve the original file
for comparison. A checksum detects accidental changes and cannot authenticate
the provider, the author or the engineering judgement behind a note.

### Available exports

- An editable JSON workspace containing the evidence and review states.
- CSV investigation and GI gap registers, with spreadsheet formula prefixes
  escaped for safer opening in spreadsheet software.
- A standalone printable HTML report with review decisions and source evidence.
  Use the browser's print function to print or save a PDF.

The CLI also exports Markdown. Source and project text is escaped in rendered
reports, and executable URL schemes are not made into links. Imported workspaces
must match the report schema and remain below 10 MB. The current schema preserves
unknown design parameters rather than accepting user-supplied design values.

Use a private location for actual project workspaces. The repository's `reports/`
directory is ignored by Git; downloaded client files are not uploaded to GitHub
by the app. Public examples supplied with this package contain public provider
evidence only.

## CLI and MCP use

Generate a small fresh study and export five artifacts:

```text
uk-data-mcp desk-study --latitude 52.45 --longitude -1.93 --nation England --project-name "Birmingham example" --development-type general --radius-km 1 --limit 3 --max-borehole-pages 2 --max-nearby-pages 3 --max-groundwater-measures 1 --groundwater-history-days 365 --output-dir reports/birmingham
```

The directory receives `desk-study.json`, `desk-study.html`, `desk-study.md`,
`investigations.csv` and `gi-gaps.csv`. Without `--output-dir`, the command prints
the JSON report. A report with all provider requests failed is still retained
and the command exits with an error status. Partial results are preserved.

Re-export a saved workspace after review:

```text
uk-data-mcp report --input reports/birmingham/desk-study.json --output-dir reports/reviewed
```

An MCP client can call `desk_study` with:

```json
{
  "latitude": 52.45,
  "longitude": -1.93,
  "nation": "England",
  "project_name": "Birmingham example",
  "development_type": "general",
  "radius_km": 1,
  "limit_per_source": 3,
  "max_borehole_pages": 2,
  "max_nearby_pages": 3,
  "max_groundwater_measures": 1,
  "groundwater_history_days": 365
}
```

## Search budgets and interpretation

| Input | Allowed values | Default |
|---|---|---|
| Radius | 0.1 to 20 km | 1 km |
| Records per source page | 1 to 20 | 10 |
| Wide pages per investigation index | 1 to 5, including the first page | 3 |
| Additional nearby pages per index | 0 to 5, zero disables the pass | 3 |
| Groundwater history days | 0 to 366, zero requests latest only | 365 |
| Groundwater measures followed | 0 to 5 | 3 |
| Project name | 1 to 120 characters | Untitled project |
| Proposed works description | Up to 2000 characters | Empty |

At the maximum budget, at most 200 records per investigation index are requested
before deduplication. The workflow follows validated advancing offsets and stops
at its page limit; it never crawls arbitrary provider URLs. Other source results
are bounded pages. The register flags unresolved pagination instead of presenting
the bundle as an exhaustive search. Requests are sequential within the workflow;
the HTTP layer also preserves its provider rate spacing and bounded timeouts.
The browser permits one live study at a time and limits the full operation to
ten minutes.

BGS queries select an approximate enclosing rectangle, not an exact circle or
site polygon. A candidate outside the stated radius remains visible and marked
when its coordinates permit that check. Inventory completeness, coordinate
precision and mapping scale still limit what a retrieved record can establish.

The 1:625,000 geology supports regional context. Groundwater queries return the
latest available observations, which may be old or unchecked; mAOD is elevation,
not depth below ground. Current flood warnings do not establish long-term flood
risk. Planning authority discovery does not assess every planning constraint.
See [source scope and terms](DATA_SOURCES.md).

Outside England, the workflow omits its EA and Planning Data operations. For
Northern Ireland it also omits the configured historic investigation and
landslide indexes and directs review toward national sources. These omissions
remain in the report. The combined workflow has the most complete implemented
coverage in England.

## Application structure

`deskstudy.py` composes the existing provider tools through `DataService.call`.
`server.py` exposes the read-only `desk_study` MCP tool. `webapp.py` invokes that
tool through the official MCP client and serves the local buildless interface.
`reporting.py` validates workspaces and renders the exports; both the CLI and
browser use it. The packaged December example is a dated study with public
source records. `scripts/build_demo.py` rebuilds the archived October example
from its original public snapshot offline.

The app has no server-side project database, remote file ingestion, automatic
log interpretation or statistical parameter estimation. These are explicit
extension boundaries rather than hidden steps in the current workflow.
