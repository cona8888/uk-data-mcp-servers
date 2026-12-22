# Groundwork 1.1 study format and 16-site rerun

**22 December 2026** · [Quick start](QUICKSTART.md) · [Study settings](GROUNDWORK.md) · [Earlier comparison](SOBI_BENCHMARK.md) · [Replay files](validation/sobi-p1-2026-12-22/)

Groundwork retrieved the nearest mapped Single Onshore Borehole Index (SOBI) record at **16 of 16 Great Britain points**. The first three wide pages included it at one point. Spending the same page allowance entirely on wide pages included it at three points. The more focused search returned fewer distant records than that equal-budget alternative.

**Use this as a search aid.** These are repeated public examples used during development. The result cannot establish nationwide performance, nearest-record guarantees, access to original logs or site suitability. At Edinburgh the nearest record was retrieved, but only 9 of 1,535 nominally in-radius records were returned.

## What changed in Groundwork

1. **Historic investigations.** Keep the wide pages. If the search stops at its page cap with a safe continuation, use up to three extra pages per index. Start at 100 m, follow crowded pages or widen an exhausted box without an in-circle hit. Deduplicate within each index and retain all query links. Sort using unrounded WGS84 geodesic distances. Check the reported precision, radius flags, box percentage and outstanding continuations.
2. **Groundwater.** Keep distant stations visible for context. Follow verified, in-radius EA series in England. Link each observation to its station, series and unit. Compare the latest data with a bounded year of samples, keeping Good and Unchecked readings separate. Check missing months, station status, age at retrieval, aquifer and screen information. Keep the design groundwater level unknown.
3. **Saved studies.** Rebuild the register from the retained evidence on import and export. Preserve reviews and require a note when closing a GI task. The local checks detect disagreements between source and displayed fields. A version 1.1 checksum helps detect changed inputs. It cannot authenticate a file. Older 1.0 workspaces keep their original distance rules.

Try **Explore Birmingham demo**. Its [small study](../src/uk_data_mcp/demo_groundwork_1_1.json) has three records on the wide page and six added nearby. Select **Historic investigations** and open SP08SW270. Its nominal distance is 168.7 m. The 100 m filter is empty. The groundwater station is 200.7 m away. The latest result, 129.24 mAOD on 16 November 2026, is Unchecked. All ten samples in the year are Unchecked. Their observed range of 129.14–129.38 mAOD cannot establish the site's water level. This separate demonstration includes two flood-service timeouts and uses smaller page limits than the benchmark.

## Same-day comparison

The benchmark used a 1 km study radius and ten records per small page. Each site contributes once to the nearest-hit metric. Radius counts pool the records from all 16 sites. The median is across sites. The nominally nearest ID was present at all eight earlier exploratory points and all eight repeat points under the new default.

| Search | Nearest retained | Within 100 m | Within 1 km | Median nearest |
|---|---:|---:|---:|---:|
| Complete same-box SOBI reference | 16/16 | 53 | 8,731 | 80.9 m |
| Three wide pages, previous default | 1/16 | 6 | 386 | 302.7 m |
| Three wide pages plus one 100 m page | 11/16 | 48 | 439 | 80.9 m |
| Wide pages only, matching the new budget | 3/16 | 6 | 573 | 237.6 m |
| **New default, actual study register** | **16/16** | **53** | **485** | **80.9 m** |

The new default used **48 wide and 25 nearby SOBI pages**. The matching wide-only plan used 72 pages because Kendal ran out of records before the last page. Compared with the old three-page list, 99 unique records were added, all nominally inside 1 km. The new list had 570 records across the enclosing boxes. It retrieved **5.6% of the 8,731** nominally in-radius records. The app reports shares of the **box** because an ordinary bounded search does not know the true circle count.

<details>
<summary>Nearest retrieved distances by site, in metres</summary>

| Location | Extra pages | Three wide | Matched wide | New default | New / reference within 1 km |
|---|---:|---:|---:|---:|---:|
| Birmingham | 3 | 396.2 | 186.1 | 168.7 | 40 / 372 |
| Leeds | 2 | 193.8 | 193.8 | 65.3 | 36 / 1,635 |
| Cardiff | 1 | 62.0 | 62.0 | 2.3 | 35 / 685 |
| Glasgow | 1 | 327.5 | 315.5 | 5.6 | 38 / 1,537 |
| Norwich | 1 | 409.7 | 334.3 | 92.8 | 29 / 419 |
| Brecon | 0 | 618.4 | 618.4 | 618.4 | 18 / 18 |
| Penrith | 1 | 36.4 | 36.4 | 9.4 | 29 / 97 |
| Pitlochry | 3 | 815.5 | 275.4 | 271.0 | 35 / 114 |
| Manchester | 2 | 732.6 | 342.0 | 47.1 | 32 / 875 |
| Liverpool | 1 | 653.8 | 653.8 | 32.7 | 30 / 772 |
| Swansea | 2 | 210.2 | 210.2 | 194.6 | 33 / 316 |
| Edinburgh | 1 | 984.7 | 984.7 | 69.0 | 9 / 1,535 |
| Hexham | 1 | 218.5 | 218.5 | 43.3 | 27 / 144 |
| Kendal | 3 | 277.9 | 248.6 | 248.6 | 31 / 42 |
| Newtown | 2 | 213.5 | 188.8 | 188.8 | 34 / 67 |
| Aviemore | 1 | 226.6 | 226.6 | 97.3 | 29 / 103 |

</details>

### Method and limitations

- The [original site list](validation/sobi-2026-12-22/method.json) is unchanged. The actual `desk_study` ran through the civil server over MCP stdio. The studies were generated between 16:53 and 16:59 UTC. The two groups were already known when the new search was developed. Neither group is an independent test set. Belfast is a separate omission control. Its GB investigation indexes were correctly omitted.
- A separate request to the [BGS SOBI collection](https://ogcapi.bgs.ac.uk/collections/onshoreboreholeindex?f=html) fetched 10,293 records across the same 16 bounding boxes in pages of up to 1,000. Checks required stable counts, unique IDs per site, point coordinates in the box, matching small-page IDs and positions, and agreement with the displayed register. The reference uses the same provider. It cannot measure archive omissions or real-world location errors. AGS was queried separately in the studies and excluded from the SOBI score.
- Distances use the WGS84 ellipsoid. Score any tied minimum inside the radius as a hit, including the tie at Swansea. Compare before rounding. All 16 reference circles were nonempty. The new application had zero disagreements with the reference on radius membership for the retrieved records. Only 39 of 53 nominally within 100 m remained inside when their stated precision was added to the distance. This simple sensitivity check is not a confidence interval.
- The comparison reuses the actual wide pages and requests the extra wide pages needed for the same allowance. Additional fifth and sixth pages were collected after the first run, up to 17:00 UTC. Small pages were checked against the same-day reference. The reusable collector requests these pages during each site's run. For Brecon the full index fit within three pages, so the 100 m comparator used a separate request. Extra research requests are excluded from the study query counts.

## Groundwater and service availability

Six EA station records were returned in England. Three beyond 1 km stayed in the station register and consumed no follow-up quota. The [EA Hydrology API](https://environment.data.gov.uk/hydrology/doc/reference) history window ran from 23 December 2025 to 22 December 2026 inclusive. Dipped readings used their actual times. Logged data used the 09:00 sample. That sampling can miss peaks.

| Study | Station distance | Latest at retrieval | Returned history | Use in summaries |
|---|---:|---|---:|---|
| Birmingham | 200.7 m | Unchecked, 36 days old | 10 | 10 Unchecked, no Good observations |
| Manchester | 666.9 m | Good, 1,839 days old | 0 | No range, latest observation remains visible |
| Liverpool | 553.1 m | Unchecked, 3 days old | 361 | 179 Good, 143 Unchecked and 39 Missing excluded from ranges |

None of the three series established aquifer or screen details. Good indicates the provider's quality flag. It does not establish relevance at the study site. No groundwater contour, depth below ground or design level was inferred.

All 17 studies were partial and retained seven unknown design fields. The 16 scored studies made 185 tool queries. Belfast added two. **Eight EA flood-monitoring queries timed out**. The surface station requests failed for Birmingham, Leeds, Norwich, Liverpool, Hexham and Kendal. Norwich and Kendal also lost current flood warnings. This run supplies no estimate of service uptime. A failed query leaves a gap.

## Repeat or inspect the checks

Replay the reduced files with Python 3.11+ and the standard library. Use the project environment for the checker and live collector.

```sh
python scripts/replay_sobi.py --folder docs/validation/sobi-p1-2026-12-22
python scripts/replay_sobi.py
python scripts/check_groundwork.py src/uk_data_mcp/demo_groundwork_1_1.json
```

The [receipt](validation/sobi-p1-2026-12-22/receipt.json) records provider response hashes and retrieval times, page counts, failures and aggregate groundwater results. In the [offset table](validation/sobi-p1-2026-12-22/offsets.csv) one row represents one provider ID per site. The `p1` column marks actual inclusion. The replay checks the LF-normalised hash, counts and page membership. Raw IDs, logs and site workspaces are unnecessary for replay. Matching a hash does not prove provider authenticity.

To rerun live, install the project first and choose a new output folder. This sends the fixed public points to providers, makes additional reference requests and saves local inputs. Results can change. Keep raw captures private.

```sh
python -X utf8 scripts/collect_sobi.py --live --out reports/sobi-p1-fresh
python -X utf8 scripts/replay_sobi.py --folder reports/sobi-p1-fresh
python -X utf8 scripts/collect_sobi.py --from-dir reports/sobi-p1-fresh/inputs --out reports/sobi-p1-recheck
```

The [directory rerun](validation/directory-p1-2026-12-22.json) repeated twenty English phrases through `civil_coverage`. Groundwater terms suggest the station filter, GI terms suggest `desk_study`, and an ambiguous water level asks for clarification. Five phrases still fall back to catalogue search. This checks routing, without measuring user success.

Contains British Geological Survey materials © UKRI 2026. [SOBI terms](https://www.bgs.ac.uk/datasets/boreholes-index/). Contains Environment Agency information licensed under the [Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/). The example's [local planning authority](https://www.planning.data.gov.uk/dataset/local-planning-authority) credit is Source: Office for National Statistics licensed under the Open Government Licence v.3.0 Contains OS data © Crown copyright and database right 2026. Separate permissions may apply to linked scans and reports.
