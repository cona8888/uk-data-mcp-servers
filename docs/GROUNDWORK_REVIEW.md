# Can a reviewer trust the first page?

**A practical exercise for teaching and project teams** · 22 December 2026

Reviewed [application revision 2f5b762](https://github.com/cona8888/uk-data-mcp-servers/tree/2f5b762039588571c6d7157f996da8e7f6f6f72d) on Windows. The table below describes the earlier revision. See the [new search, groundwater checks and saved-report validation](GROUNDWORK_P1.md) for the revised implementation and rerun.

Groundwork is useful for collecting public evidence and deciding what to check next. A short result list can miss nearby records. **Check the original source, the search limits and the distance before using any result.** Keep uncertainty visible when a study changes hands.

## Try this in ten minutes

Start with the [quick start](QUICKSTART.md). Both exercises work offline after installation. Opening a provider link or starting a live search uses the network.

1. Choose **Explore Birmingham demo**. Under **Sources & provenance**, find the groundwater reading, its observation date, its quality and the date it was retrieved. Explain what it tells you about excavation depth.
2. Choose **Open saved study** and select [the Leeds house example](../examples/leeds_small_house_example_2026-10-29.json). In **Historic investigations**, decide how many retrieved records fall within the selected kilometre and whether the search is complete.
3. Under **GI gaps**, pick one unresolved question. Write down the source to obtain, who will review it and what evidence would close the question. Choose **Save study JSON**, reopen your copy and check the note. Keep the original unchanged.

<details>
<summary>Compare your answers with the dated evidence</summary>

- **Birmingham**. The 22 December demo contains nine SOBI candidates. Six came from the extra search. Query 014 records 129.24 mAOD on 16 November at Birmingham University, 200.7 m from the point. All ten samples in query 015 are *Unchecked*. A site depth or design level cannot be established. The aquifer, screen and site monitoring remain unresolved. The [October version](../src/uk_data_mcp/demo_desk_study.json) retains its three candidates and older reading.
- **Leeds**. Ten Single Onshore Borehole Index (SOBI) records are inside the radius. All ten AGS index records shown are outside. The enclosing rectangle had reported totals of 1,981 and 26 respectively, with only two five-record pages examined per index. Four pages were partial. After following the first page of each, two continuations remained outstanding. A record in each index could describe the same physical hole.
- **A defensible next action**. Ask the project geotechnical engineer to retrieve a permitted original log, check its position, datum, date, methods and relevance to the proposed footprint, and record the source page and limitations. Keep gaps open where evidence is unavailable or insufficient. An empty groundwater result cannot exclude groundwater.

The bundled Birmingham demo, the [separate saved CLI example](../examples/birmingham_desk_study.json) and the December live run have different dates and search limits. Do not combine their counts.

</details>

## Check a saved study locally

From the repository root, with the project installed in your active Python environment, run the following commands. After `launch.py` you can replace `python` with `.\.venv\Scripts\python.exe` on Windows or `.venv/bin/python` on macOS and Linux.

```sh
python scripts/check_groundwork.py examples/leeds_small_house_example_2026-10-29.json
python scripts/replay_sobi.py --folder docs/validation/sobi-p1-2026-12-22
```

The first command compares the retained evidence with the candidate list, groundwater observations and GI tasks regenerated using the installed rules. It also checks the site against the saved search box, selected source metadata and whether closed tasks have notes. A note alone cannot justify closure. The script reports study coverage separately and never writes to the input. The second command replays the [16-location comparison](GROUNDWORK_P1.md) and only needs Python 3.11+.

| Checker exit | Meaning | What to do |
|---|---|---|
| 0 | No discrepancy detected by these checks | Read the retrieval status, omissions, distances and original evidence before reuse. |
| 1 | A difference or review issue was found | Compare with the original study and the software version that created it. Preserve both copies. |
| 2 | The checker could not read or validate the file | Check the file type, 10 MB limit, Groundwork schema and software revision. |

The checker, importer and exporters share the same reconciliation rules. Older versions can disagree. Changes made consistently to both the evidence and the derived fields may go undetected. It cannot authenticate a file, resolve missing pages, verify the declared nation, judge a note or assess engineering safety.

## What changed the reviewer's decision on the earlier revision

| Observation at the reviewed revision | Practical response now | Recommended product change |
|---|---|---|
| The default three-page SOBI search included the nearest mapped record at 1 of 16 test points. | Check a smaller area as well as the wider search. Retain both requests and remove repeated provider IDs. | Offer a separate nearby search, a wider search and explicit continuation. Show counts inside, outside and unknown, by index. |
| Three of six groundwater series followed by default were beyond 1 km. General warnings were present. | Check station coordinates, quality, date, datum, aquifer and screen interval. Keep distant evidence as regional context. | Put the distance and coverage beside each value. Explain skipped series and prioritise in-radius follow-up. |
| The saved-file importer corrected a changed summary and rejected a missing reference. Changed depths and water readings still rendered when their source values stayed unchanged. | Use the checker and compare with a separately retained original. | Reconcile derived fields on import and export. Keep review edits separate and require evidence for closure. |
| The [20-phrase directory check](validation/directory-2026-12-22.json) returned nine fallbacks. “Ground water level” and “water table” both suggested company leakage. | For England, use `hydrology_stations` with `observed_property="groundwaterLevel"`. For GI use `desk_study`. Confirm coordinates and coverage before running any suggested example. | Route common phrases by intent and nation. Ask what “water level” refers to. Never substitute leakage for groundwater. |
| Leeds displayed a blank lithology beside alluvium. The BGS field `rcs_d` was whitespace and `rock_d` held “CLAY, SILT AND SAND”. | Check the original properties in query 002. Regional mapping cannot establish a layer beneath a building. | Trim blank labels and show a source-labelled fallback in the browser and reports. |
| With piped Windows output on a legacy encoding and a non-ASCII path, both CLI exports wrote five files then returned an encoding error. CSV readers also found blank lines. | Use `python -X utf8 -m uk_data_mcp report` with the usual arguments. Check non-empty rows against JSON. UTF-8 alone leaves the blank lines. | Test a Unicode path under a legacy console and write CSV with newline translation disabled. |

The phrase list was chosen by the reviewer. Results describe the directory, without a language model or participants. The browser walkthrough was one technical review. User success, time savings and professional agreement have yet to be measured.

## A handover a second person can repeat

- **Research team**. Retain the exact source revision, environment, original JSON and retrieval time. Keep a dated copy of permissible inputs or their identifiers and terms. Record changes to limits, missing fields and exclusions. Repeat the same saved file before comparing newer live data.
- **Project team**. Record the site boundary, coordinate system, levels and proposed works. Name a reviewer and a due date for each important gap. Cite the original log page or observation and state why it matters. Keep a versioned review record outside the app until controlled sign-off is available.
- **Both**. Local execution still sends coordinates or search bounds to providers for live requests. Check the MCP host and any model's data handling. Use public examples unless sharing is authorised. Keep client work and restricted records out of public issues and commits. See [deployment](DEPLOYMENT.md) and [provider rights](../NOTICE.md).

For a route, the Groundwork development type is a point study. Use [corridor_screen](CORRIDOR.md) for a line. In Scotland, Wales and Northern Ireland, review the omissions and use the relevant [SEPA](https://timeseriesdoc.sepa.org.uk/), [NRW](https://api-portal.naturalresources.wales/) or [GSNI](https://gsni.bgs.ac.uk/data-and-maps.html) sources. Check access and terms for each product.

See the [paired pilot and scoring sheet](REVIEW_PILOT.md) for a way to test the workflow against manual review. Contains British Geological Survey materials © UKRI 2026. Contains Environment Agency information licensed under the [Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/).
