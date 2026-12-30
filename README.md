# UK Civil and Public Data MCP Servers and Groundwork

Use **Groundwork** to plan a ground investigation or check a contractor’s handback. Connect an MCP client with `uk-civil-data serve` to use the same checks alongside UK public data. Start with `civil_coverage` to see which records are available.

| Start here | What you get |
|---|---|
| [Civil gateway: setup, coverage and Birmingham example](docs/CIVIL_GATEWAY.md) | One MCP connection. Use `uk-civil-data prepare ts001 stats19-2025` to enable an offline comparison of census population and reported road collisions. Optionally include an explicitly dated house price. |
| [UK Public Data: tools, source coverage and examples](docs/PUBLIC_DATA.md) | Search data.gov.uk and ONS, read a regional house price or social time series, retrieve published leakage indicators, find NISTA documents or resolve a dataset to its resources. Run `uk-public-data serve` for the narrower profile. |
| [Groundwork quick start](docs/QUICKSTART.md) | Launch the local browser app, gather ground evidence, review records and plan what to investigate. Existing `uk-data-mcp` commands are unchanged. |
| [Infrastructure Asset Assurance](docs/ASSET_ASSURANCE.md) | Run `py launch.py --assurance` on Windows or `python3 launch.py --assurance` on macOS or Linux. Compare fictional substation and highways returns, check the evidence and export draft technical queries. |
| [Teaching and project review](docs/GROUNDWORK_REVIEW.md) | Try a ten-minute exercise, check a saved study offline and compare search coverage at 16 locations. |

[![Offline validation](https://github.com/cona8888/uk-data-mcp-servers/actions/workflows/ci.yml/badge.svg)](https://github.com/cona8888/uk-data-mcp-servers/actions/workflows/ci.yml)
[![Licence: MIT](https://img.shields.io/badge/code-MIT-18746b.svg)](LICENSE)

## Groundwork

**Explore UK ground data. Review the evidence. Plan what to investigate next.**

Groundwork is a free, open-source desk-study assistant and ground investigation
(GI) gap planner. It brings public records into one local workspace for
geotechnical engineers, architects, planners, students and people researching a site.

![Four steps: enter a location and proposed works, gather public evidence, review records and gaps, then save the study.](docs/images/groundwork-workflow.png)

For maintenance work, the [asset assurance workspace](docs/ASSET_ASSURANCE.md)
checks an issued drawing, asset register and contractor’s return on your computer.
Try the [substation plinth](src/uk_data_mcp/assurance/samples/substation-issued.pdf)
or [embankment repair](src/uk_data_mcp/assurance/samples/highways-first.pdf).
The examples are fictional. The owner decides whether to accept work or change a record.

To try local OCR, launch with `--assurance` and choose **Inspect a drawing**
→ **Read faded scan**. Check the highlighted number, revision, as-built mark
and printed dimensions. Choose **Locate on sheet** to check a figure in
context, then download the automatic figures as a CSV for review.

**Checking a bridge report?** Choose a local PDF and enter **One PDF page**
to read a single sheet, counting covers. Select **Include the bridge cross-check**
to compare printed values and highlight disagreements. See the
[worked A1 example](docs/ASSET_ASSURANCE.md#check-a-bridge-report)
or [check several pages in sequence](docs/ASSET_ASSURANCE.md#check-several-pages-in-sequence).
Groundwork never measures from scale.
See [what the reader found and missed on 92 new National Highways sheets](docs/validation/bridge-sheets.md)
or [compare individual sheets offline](docs/validation/bridge-sheet-protocol.md#start-with-the-saved-evidence).

## What you can do

- Find nearby borehole records, sorted by distance, with links and position precision.
- Check local groundwater observations, quality and seasonal ranges in England.
- Gather regional geology, selected environmental records and planning context.
- Review record relevance, add notes and track unanswered GI questions.
- Save a study, printable report or CSV after checking the results against the saved evidence.

Runs on your computer. No provider API key or AI model is required. Results
need professional review before engineering design or excavation.

## Start in a few minutes

You need **Python 3.11 or newer** and internet access for the first setup.

1. [Download the project ZIP](https://github.com/cona8888/uk-data-mcp-servers/archive/refs/heads/main.zip) and extract it.
2. Open a terminal in the extracted `uk-data-mcp-servers-main` folder.
3. Run the command for your computer:

| Computer | Command |
|---|---|
| Windows | `py launch.py` |
| macOS / Linux | `python3 launch.py` |

The launcher installs the app in a local `.venv` folder and opens Groundwork in
your browser. Keep the terminal open; press **Ctrl+C** there to stop the app.
If a browser does not open, use the local address printed in the terminal.

Already have the project? Run the same command after updating it. The launcher
refreshes the installation when the application files change. See
[manual setup and troubleshooting](docs/QUICKSTART.md) if you need another route.

## Try a small example first

Choose **Explore Birmingham demo** to try the bundled example without live
provider calls. The 22 December 2026 example shows nine index records, a
station 200.7 m away and ten **Unchecked** observations. Open the seasonal
details to see what was measured and which months are missing.

In a [16-site comparison](docs/GROUNDWORK_P1.md), the new search included
the nearest mapped record at **16 of 16 points**, up from **1 of 16** with
three wide pages. The sample is small and the search is bounded. A closer
or more relevant record can still be missing.

Or [download the Leeds house study](https://raw.githubusercontent.com/cona8888/uk-data-mcp-servers/main/examples/leeds_small_house_example_2026-10-29.json)
and select **Open saved study** in Groundwork. If the link displays text, save
it as a `.json` file. Explore **Overview**, **Historic investigations**,
**GI gap register** and **Sources & provenance**, then choose **Save study JSON**.

![Illustrated Leeds example: a hypothetical two-storey house of about 100 square metres, with 20 index candidates, 12 open review tasks and seven unknown design or check values.](docs/images/leeds-house-example.png)

This is a hypothetical project using public evidence retrieved on **29 October
2026**, not an identified development parcel. Candidates include results from an
enclosing search rectangle; they are not a count of distinct boreholes at the site.
In this saved study, **10 of 20 records fall within 1 km**. More pages remain.
See the [validation findings](examples/leeds_small_house_validation_2026-10-29.json)
and [why the nearest record can be missing](docs/SOBI_BENCHMARK.md).

## Where does it work?

Coverage varies by source and UK nation. **England currently has the fullest
combined Groundwork workflow.**

| Area | Groundwork includes now |
|---|---|
| England | Regional BGS geology, published investigation indexes, landslide records, EA monitoring and warnings, groundwater discovery and local planning authority |
| Scotland and Wales | Regional BGS geology and configured GB investigation / landslide indexes; national environment and planning adapters are planned |
| Northern Ireland | Regional BGS geology; investigation, environment and planning adapters remain to be added |

Archives are incomplete. Regional mapping and nearby records do not establish
site conditions. Detailed geology, site history, utilities, original-log review
and site investigation may still be needed. Fresh queries need internet access.
See [sources, coverage and data licences](docs/DATA_SOURCES.md).

## Want to go further?

| Goal | Read this |
|---|---|
| Run a study and review the GI gaps | [Groundwork guide](docs/GROUNDWORK.md) |
| Use an AI assistant or automate queries | [MCP, command line and Docker reference](docs/REFERENCE.md) |
| See an original-log desk-study example | [Birmingham draft report](docs/desk-studies/birmingham-draft-geotechnical-desk-study.pdf) |
| Explore groundwater monitoring points | [Birmingham observation map and data](docs/maps/README.md) |
| Reproduce or cite a study | [Offline benchmark](docs/GROUNDWORK_P1.md) · [Partner pilot](docs/REVIEW_PILOT.md) · [Software citation](CITATION.cff) |
| Check known issues and software validation | [Review notes](docs/REVIEW_FIXES.md) · [Leeds validation](examples/leeds_small_house_validation_2026-10-29.json) |
| Improve the project | [Contributing](CONTRIBUTING.md) · [Open an issue](https://github.com/cona8888/uk-data-mcp-servers/issues/new) |

**Code: MIT. Data: source-specific licences.** This is an independent project, not an official BGS, Environment Agency, ONS or UK Government service.

## Evidence integrity

Corridor searches verify country coverage before checking assets. Groundwork
point studies use the nation you enter. Check [saved studies and known limits](docs/GROUNDWORK_REVIEW.md)
before sharing them. See [the integrity milestone](docs/EVIDENCE_INTEGRITY.md)
for corridor exports, prepared indexes and utility guidance.
