# Which nearby records does a bounded search return?

> **Earlier search method.** See the [Groundwork 1.1 rerun](GROUNDWORK_P1.md) for the current default, an equal-budget comparison and new replay files. The original receipt and results below are unchanged.

**Groundwork · 22 December 2026** · [Reviewed application](https://github.com/cona8888/uk-data-mcp-servers/tree/2f5b762039588571c6d7157f996da8e7f6f6f72d) · [Practical exercise](GROUNDWORK_REVIEW.md) · [Data and methods](validation/sobi-2026-12-22/)

The first three pages included the nearest mapped Single Onshore Borehole Index (SOBI) record at **one of 16** Great Britain points. Replacing one of those pages with a smaller search found it at **11 of 16**, while returning fewer records overall inside 1 km. A fourth, additional local page preserved the original list and improved nearby coverage. It still missed the nearest record at five points.

**Decision for users**. If proximity matters, inspect a smaller area and keep the wide search. Request further pages where justified. Do not describe the first results as a nearest-neighbour list. The closest index record may be irrelevant, duplicated in another index, inaccessible, imprecise or too shallow. Suitability needs original evidence and professional review.

## Reproduce the counts offline

From the repository root with Python 3.11 or newer, run the following. No installation, model, API key or network access is needed for replay.

```sh
python scripts/replay_sobi.py
python scripts/replay_sobi.py --json
```

| Search plan | Nearest record included | Records within 100 m | Records within 1 km | Median nearest distance |
|---|---:|---:|---:|---:|
| Full same-box index reference | 16/16 | 53 | 8,731 | 80.9 m |
| `outer3` · default, three wide pages | 1/16 | 6 | 386 | 302.7 m |
| `focus3` · two wide pages + one close page | 11/16 | 48 | 321 | 80.9 m |
| `outer4` · four wide pages | 3/16 | 6 | 504 | 237.6 m |
| `focus4` · three wide pages + one close page | 11/16 | 48 | 439 | 80.9 m |

Wide and close refer to enclosing boxes for 1 km and 100 m respectively. A small page requests at most ten records. Counts use nominal positions on the WGS84 ellipsoid after deduplication by provider ID per site. Each of these 16 references contains at least one record inside 1 km. All plans found at least one such record at every site. The medians are across sites. Matching medians can hide differences between individual sites.

### Results by point

Distances are metres to the nearest mapped record within 1 km. The last column gives the number of records within 100 m returned by the default, the three-page trial and the reference, in that order.

| Phase | Place | Reference | Default | Three-page trial | Within 100 m |
|---|---|---:|---:|---:|---:|
| First | Birmingham | 168.7 | 396.2 | 396.2 | 0 / 0 / 0 |
| First | Leeds | 65.3 | 193.8 | 65.3 | 0 / 6 / 6 |
| First | Cardiff | 2.3 | 62.0 | 2.3 | 1 / 5 / 5 |
| First | Glasgow | 5.6 | 327.5 | 5.6 | 0 / 9 / 9 |
| First | Norwich | 92.8 | 409.7 | 92.8 | 0 / 2 / 2 |
| First | Brecon | 618.4 | 618.4 | 618.4 | 0 / 0 / 0 |
| First | Penrith | 9.4 | 36.4 | 9.4 | 5 / 7 / 7 |
| First | Pitlochry | 271.0 | 815.5 | 815.5 | 0 / 0 / 0 |
| Repeat | Manchester | 47.1 | 732.6 | 47.1 | 0 / 9 / 14 |
| Repeat | Liverpool | 32.7 | 653.8 | 32.7 | 0 / 3 / 3 |
| Repeat | Swansea | 194.6 | 210.2 | 210.2 | 0 / 0 / 0 |
| Repeat | Edinburgh | 69.0 | 984.7 | 69.0 | 0 / 4 / 4 |
| Repeat | Hexham | 43.3 | 218.5 | 43.3 | 0 / 2 / 2 |
| Repeat | Kendal | 248.6 | 277.9 | 277.9 | 0 / 0 / 0 |
| Repeat | Newtown | 188.8 | 213.5 | 248.7 | 0 / 0 / 0 |
| Repeat | Aviemore | 97.3 | 226.6 | 97.3 | 0 / 1 / 1 |

The first eight points gave 1 versus 6 nearest hits. The second eight gave 0 versus 5. At Newtown the three-page trial lost the closest record the default had found. Birmingham's 100 m box was empty. Manchester's had 17 index records, of which ten were retrieved and nine were within 100 m. Neither strategy guarantees the nearest record.

## How we measured coverage

1. **Sampling**. The first eight points are a convenience sample of cities and smaller towns. The [locations and three-page rule](validation/sobi-2026-12-22/method.json) were written locally after examining the first eight and before running the second eight. The [four-page comparison](validation/sobi-2026-12-22/supplement.json) is an exploratory follow-up using the same points. These dated notes are not a preregistration or an external replication. Belfast is a separate scope control.
2. **Actual workflow**. The civil gateway ran via MCP stdio using `desk_study` with the default limits, one kilometre, three ten-record pages per index and up to three groundwater series. The alternative uses the real `bgs_features` tool for one 100 m box and reuses the first two or three outer pages. The fourth outer page was also queried when available. Each policy has a maximum page budget, without backfilling short or empty pages. Shared pages reduce provider load. No elapsed-time comparison was made.
3. **Reference**. Separately request the [BGS SOBI collection](https://ogcapi.bgs.ac.uk/collections/onshoreboreholeindex?f=html) over the same 1 km box in pages of up to 1,000. Require stable counts, unique IDs, valid points and agreement of returned IDs and coordinates with the small pages. A missing or inconsistent page stops scoring. All 16 passed. A separate distance calculation using `pyproj.Geod(ellps="WGS84")` tests each point against circular thresholds. Requests share the BGS source, box construction and transport. This tests retrieval against the published index. Surveys, archive completeness, AGS records, log availability and relevance were outside this comparison.
4. **Scoring**. A hit retains any ID at the minimum unrounded distance inside 1 km. Swansea had a tie. Exclude empty reference circles from the hit denominator and report them separately. The reference has 10,293 rows across boxes, 8,731 within 1 km and 53 within 100 m at ten locations. The 100 m counts are pooled records. A dense town contributes more records, whereas each town has one vote for the nearest hit.
5. **Provenance**. Windows, Python 3.12.14, MCP 2.3.0, HTTPX 0.28.1, pyproj 3.7.2. [Receipt](validation/sobi-2026-12-22/receipt.json) records query outcomes, UTC times and response digests for SOBI requests. [Offsets](validation/sobi-2026-12-22/offsets.csv) retain one row per site and provider ID without publishing the IDs, coordinates or logs. The columns give place, unrounded metres, parsed precision if known, wide page number and whether the close page contained the ID. A blank page field means the record was outside that retrieved list. Count every row once even when both fields are filled. The replay checks a line-ending-normalised hash and page counts. This detects accidental changes. It cannot authenticate source data or independently recalculate coordinates from the reduced table.

### Sensitivity to position

The index has **28** points within 10 m of the 100 m cutoff and **269** within 10 m of 1 km. Groundwork's spherical approximation and the ellipsoidal check disagreed on one of 471 default SOBI records. In Liverpool they gave 999.7 and 1,000.879 m for a record with stated precision ±10 m. Treat this as a boundary case.

Among the 53 nominal records inside 100 m, 41 carried ±10 m, ten ±1 m and two ±100 m. As an additional sensitivity check, retain a record only if the mapped distance plus the stated precision is within 100 m. This leaves 39 in the reference, five in the default and 35 in the three-page trial. This arithmetic test does not model survey error or provide a confidence interval. Unknown precision is excluded from this check. Of 10,293 rows, 494 had no recognised numeric precision.

### Whole-study checks

The 17 default studies made 164 recorded queries, distinct from underlying HTTP request counts. All studies were partial. Three queries timed out, covering current flood warnings in Birmingham and surface-water stations at Hexham and Kendal. Fifteen studies had unfinished queries, and some also had national omissions. All seven design fields stayed unknown in all 17 reports. Belfast omitted GB investigation indexes and pointed to GSNI. It is excluded from every SOBI denominator.

Six groundwater series were followed. Three were beyond 1 km, at Manchester (1,227.7 m), Liverpool (1,595.1 m) and Kendal (1,602.9 m). Station location, monitored aquifer, date, quality and datum must be checked independently. This run cannot estimate availability, uptime or national error rates. See [EA Hydrology documentation](https://environment.data.gov.uk/hydrology/doc/reference).

## Optional new live run

Install the project from a checkout. Use new directories under `reports` and retain the source revision with each run. The live collector sends all 17 public example locations to the configured services, makes many sequential calls and stores the raw inputs locally. Review provider terms first. Do not commit that folder. Changing coverage, outages, point order and provider revisions can change the result.

```sh
python -X utf8 scripts/collect_sobi.py --live --out reports/sobi-run-01
python -X utf8 scripts/replay_sobi.py --folder reports/sobi-run-01
python -X utf8 scripts/collect_sobi.py --from-dir reports/sobi-run-01/inputs --out reports/sobi-replay-01
```

The dated run gathered the default, close and additional pages in batches. The reusable collector groups them by site. It caps the reference at 4,000 records per box and preserves local inputs if scoring stops. Log failures alongside any repeats. Avoid substituting new observations into the dated reference.

Contains British Geological Survey materials © UKRI 2026. [SOBI source](https://www.bgs.ac.uk/datasets/boreholes-index/) · [BGS acknowledgement](https://www.bgs.ac.uk/bgs-intellectual-property-rights/open-government-licence/). Contains Environment Agency information licensed under the [Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/). The repository's MIT licence covers the project code. Check linked records and other datasets separately.
