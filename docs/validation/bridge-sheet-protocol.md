# Reproducing the Groundwork drawing study

[Results](bridge-sheets.md) · [Check a drawing](../ASSET_ASSURANCE.md#inspect-a-drawing) ·
[Earlier benchmark](bridge-protocol.md) · [Scoring definitions](scan-protocol.md#what-counts)

## Start with the saved evidence

Use the current checkout with Python 3.11 or newer. From the repository root, run

```sh
python -m pip install .
python scripts/compare_bridge_sheets.py --study prospective
python scripts/compare_bridge_sheets.py --study regional
python scripts/compare_bridge_sheets.py --study wording
python scripts/compare_bridge_sheets.py --study further
python scripts/compare_bridge_sheets.py --study opening-trial
python scripts/compare_bridge_sheets.py --study caption-trial
python scripts/check_source_sections.py
python scripts/compare_bridge_sheets.py --study structure-trial-openings
python scripts/check_source_titles.py --paired
python scripts/check_source_titles.py
python scripts/check_source_titles.py --further
python scripts/check_source_titles.py --updated
python scripts/check_source_titles.py --updated --further
python scripts/check_source_titles.py --check docs/validation/bridge-sheets/source-titles-first.json
python scripts/bridge_sheet_results.py --first --out output/first-tests.html
```

After installation the commands run offline without OCR. Open
`output/first-tests.html` in a browser. The viewer checks the saved
receipts before displaying a result. No original page images or private
files are embedded. Only the links to the publishers and this guide
require an internet connection.

1. Choose **National Highways**. Select **Selected dimensions** under
   **Source sheets** to see the ten pages with selected points. Expand an
   entry and compare the before and after positions with the publisher’s PDF.
2. Switch to **Oversized pages supplied as TIFF**. Choose **Wrong title fields**
   under **Show in list**. Six of the seven revisions need particular
   attention. Switch back to **All results** and **All sheets**.
3. Choose **Transport Scotland · A83**. Filter for **Right value, missing
   feature**. Expand one of the 14 pages to see the difference between a
   value-only suggestion and a labelled span or width.
4. Choose **Four other UK projects** and **Excluded positions to check**.
   Two sheets have conflicting unit evidence. A point shown here is
   excluded from the accuracy totals.
5. Choose **Record wording and controls** and filter for **Missed as-built
   wording**. Check the dated title strip on the Hill Farm drawing.
6. Choose **M25 bridges and gantries**. Filter for **Right value, missing
   feature** to see the five unassigned span values on two pages. Reset the
   filter and choose **M5 junction 10**. Filter for **Either reader stopped**
   to see the bridge drawing where both workers stopped.

The set, input and source selectors change the denominators. The list
filter hides rows only. Positions are given from the top left of the
displayed page. Enter the original **PDF** page number, counting the cover.
Some publisher links open at the beginning or download a file.

## National Highways consultation sheets

Two tests use the same printed targets. In the standard test compare
`microfilm` (4ce27e6) and `captions` (74664ab) on the same extracted pages.
For the optional PDF checks compare 74664ab with
[850bdca](https://github.com/cona8888/uk-data-mcp-servers/commit/850bdca0bc62b6adef56ed6a7625de70a401d422)
on the original files. These tests have different starting points and input
limits. Report their denominators separately. Treat the previous 32 drawings
as development examples for this PDF change.

The new sample uses 23 files from the [A66 design consultation](https://nationalhighways.citizenspace.com/he/a66-northern-trans-pennine-design-consultation/),
[A27 general arrangements](https://nationalhighways.citizenspace.com/he/a27-arundel-bypass-statutory-consultation-january/)
and [A30 preferred route](https://nationalhighways.citizenspace.com/he/a30-chiverton-to-carland-cross-improvement-scheme/).
It contains 72 new numbers on familiar schemes, with repeated title layouts
and alternative designs. All 72 have a number and issue. None has a positive
as-built reference. The sheets test false alarms only for that field.
Keep all seven monochrome inputs in the standard scores. Allow the original
PDF test to use the local reader above the MCP limit. Run the additional
single-page MCP check on the 71 native PDFs at or below 9 MiB. Record
`locked815x4@1` as over the limit. Do not replace it with a scan.

* `lockcarriageways` contains three typical sections from the M6 junction 40 file.
  Check 83 widths and two vertical clearances. Use the same kind, converted
  value and position rule as earlier. For the supplementary PDF check also
  report the feature and qualification on 73 fixed and 12 qualified points.
  A matching number without a printed minimum or condition fails that second
  test. Omit unlabelled offsets, drain widths and a variable width with a
  footnote. Each point is a printed occurrence, so the 85 points are strongly
  correlated.
* `lockalignments` covers 15 A30 and A27 plans. `lockchainage` covers 54 A66
  plan and profile sheets. Both test title recognition. Review any other
  suggestions separately. Chainage, radius, length and level do not establish
  width or headroom.
* Keep two [A27 earlier issues](https://nationalhighways.citizenspace.com/he/a27-arundel-bypass-further-consultation/supporting_documents/Local_roads_study_appendices_HE551523WSPGENSWIRPTR00020_Appendices_0.1.pdf#page=6)
  outside the holdout. Their P05 issues repeat numbers from two previously
  checked C01 sheets. Splitting the PDF reached the parser's array limit.
  Use pages 6 and 7 in the complete original for this revision control.

Use a fresh output directory in each environment. Run the first command
with each standard reader. Run the remaining commands with the PDF reader
at 850bdca. Add `--fetch` to retrieve missing originals.

```sh
python scripts/check_bridge_sheets.py lockcarriageways lockalignments lockchainage --out reports/sections
python scripts/check_source_sections.py --run reports/plans.json
python scripts/check_source_sections.py --earlier --run reports/previous.json
python scripts/check_source_sections.py --holdout --run reports/consultation.json
python scripts/check_source_sections.py --holdout --individual --run reports/single.json
python scripts/check_source_sections.py --revisions --run reports/issues.json
```

## Which results can be compared?

All rows use the [previous reader](https://github.com/cona8888/uk-data-mcp-servers/tree/4ce27e6f24c7f517313db627ae854c059b5b951e)
(`microfilm`) as the baseline. The [intermediate reader](https://github.com/cona8888/uk-data-mcp-servers/tree/86bfd5a7b4de7fcbeb855c4db3a18213689c5da9)
is `overprints`. It was frozen before selecting the 153 sheets, the
24 regional sheets, five wording checks and 28 further drawings. Earlier rounds used the reader identified
below. The first pass after locking a sample is kept even where a later
reader recovered many more fields.

The [opening reader](https://github.com/cona8888/uk-data-mcp-servers/tree/8a230fe203430fa9aebbffe294fa1ee593027fe6)
(`openings`) also uses the shared printed-section and PDF layout code.
Its reader fingerprint covers both modules. For `opening-trial` run
`scripts/check_bridge_sheets.py lockarun lockbores --fetch --out PATH`
with each of the three installed readers in turn. Use a separate directory
per reader. The order for comparison is microfilm, overprints, openings.
The [A27 key](bridge-lockarun-2026-12-30.json) and
[consultation key](bridge-lockbores-2026-12-30.json) include the selection
rules on each page. The title-only comparison reuses 309 earlier grid
results and adds the same 13 pages for both readers. Its full PDF inputs
are separate from those supplied to the standard MCP.

| Study name | First reader used against baseline | Cases and scope |
|---|---|---|
| [first](bridge-sheets/first.json) | `sheets` on 77, then `sections` on 100 | First UK 77, next UK 100. Separate M25, railway and overseas controls plus Coquet copies. |
| [follow](bridge-sheets/follow.json) | `profiles` | `locklong lockroad lockroute` cover 132 scheme drawings. Nine other UK sheets in `lockcivil`. |
| [transfer](bridge-sheets/transfer.json) | `spans` | `lockcrossing locktitle` cover 65 road drawings. Thirteen other UK details in `lockdetail`. |
| [extra](bridge-sheets/extra.json) | `spans` | `lockstrips` covers 63 A1 width sheets. Nine separate UK status controls in `lockmark`. |
| [unseen](bridge-sheets/unseen.json) | `corridors` | `lockeast locknorth` cover 102 A12 and A66 sheets. Five other UK controls in `lockstatus`. |
| [heldout](bridge-sheets/heldout.json) | `carriageways` | `lockthames lockroutes locknewark` cover 116 highway sheets. Twelve further A66 profiles in `lockclearance`. |
| [prospective](bridge-sheets/prospective.json) | `overprints` | [A19 and A66](bridge-locklinks-2026-12-30.json), [Lower Thames](bridge-lockprofiles-2026-12-30.json), [A303](bridge-lockfigures-2026-12-30.json) and [A83](bridge-lockviaduct-2026-12-30.json) |
| [regional](bridge-sheets/regional.json) | `overprints` | [A38, Wellsway, Shifnal and Narrow Water](bridge-lockregional-2026-12-30.json) |
| [wording](bridge-sheets/wording.json) | `overprints` | [Two solar park layouts and three negative controls](bridge-lockwording-2026-12-30.json) |
| [further](bridge-sheets/further.json) | `overprints` | [M25, M5, Lower Thames land plans and three other road schemes](#four-further-groups-reserved-for-a-title-and-dimension-check) |

For the 78-sheet transfer round the [labels](https://github.com/cona8888/uk-data-mcp-servers/commit/18fd9776dc59b3c58ef65bd9e2f86b48086d91a7)
preceded a [span-label correction](https://github.com/cona8888/uk-data-mcp-servers/commit/78477258e685861323681978f509b98d37d528ed)
made before either paired run. Treat it as a development-stage check.
The [A1 and status checks](https://github.com/cona8888/uk-data-mcp-servers/commit/1a97a53f6a1aa504acac4bad737f846ce543c016)
followed that correction. For the final comparison see the exact locks for
[153 sheets](https://github.com/cona8888/uk-data-mcp-servers/commit/54440a5b6b389edca5d1beb58a75a5a76f239fda)
and [24 more](https://github.com/cona8888/uk-data-mcp-servers/commit/a83670414044032c75b28d03b3cbd066f9fe9b42).
The [five wording checks](https://github.com/cona8888/uk-data-mcp-servers/commit/6c1aa149ed71f885621e396adff0faabef6cf340)
were selected later to include positive examples, before scoring either
reader on those pages. Only the two solar park projects were unfamiliar.

**What unseen means here.** The reader had no scored run on that sheet in
this study before its first trial. A reviewer inspected the public PDFs
to identify positions and title references. The [runner](../../scripts/check_bridge_sheets.py)
checks file, page, rendered-page and drawing-number digests against the
earlier inventory where these exist. The M25 repeated number, historic
railway and overseas controls and shared A303 application references
are explicitly separated. Related schemes, common title templates,
parallel editions and repeated details remain. In particular some A66
issues show similar views. The same reviewer selected the examples and
checked the results. This is a convenience sample without independent
adjudication or a random sample of assets.

## What earns credit?

* **Drawing number and revision.** Each must match the locked reference
  exactly, including letters, separators and leading zeros. A pair
  requires both on one sheet. Blank reference fields are excluded and
  unexpected values counted separately. A wrong field with its companion
  missing is an error on the eligible sheet. The separate complete-pair
  error rate considers only sheets on which both values were supplied.
  The score files retain grades, evidence methods and reference digests.
  Checking a disputed transcription needs the original and a new run.
* **Status.** Score visible record wording separately from finding the
  stamp at its reference location. A hint, tick-box option or revision
  history pointer alone earns no stamp credit. Check qualifications and
  whether the mark applies to the issue being used. A negative control
  tests false calls and cannot establish the ability to detect a stamp.
* **Dimensions.** A selected point needs one available nearby box, the
  exact millimetre value and its reference feature. An unassigned reading
  can match only a point deliberately labelled unassigned. Missing,
  ambiguous and wrong matches all stay in the denominator. No dimensions
  are taken from scale. The field manifest records inclusions and exclusions
  per page. Identical numbers at different printed locations are distinct
  observations. A second plot of the same figure in the same place counts once.
* **Location.** References and boxes use thousandths of page width and
  height, measured from the top left. The fixed margin is three units per
  axis. Match in reference order and consume a unique nearby reading
  once. Multiple candidates with an exact match are ambiguous. With none
  exact the result is wrong. The separate `unique_nearby` check requires
  a one-to-one match in both directions and explains missing labels,
  alternate features and number errors. `no_margin` drops the positional
  allowance and also uses mutually unique matches. Neither changes a grade.
* **Review of returned figures.** The support check includes extra
  readings outside the chosen points. It asks whether the print supports
  the number, unit, location and level of description returned. A genuine
  unassigned number can pass this check and fail the target test. A
  nearby correct number still needs a feature label. A reading of a map
  level can fail as an engineering dimension even if the digits are right.
  Every reading in the new sets is checked against the annotations or the
  source, reusing identical checks for identical input and reading digests.
  Count these separately from review of the earlier benchmark panels.
* **Assurance.** Each page is also substituted for an issued drawing in
  an unrelated fictional handback. A completed check must return a
  mismatch query, no proposed edit or register change and no technical
  acceptance. Count an interrupted input once if either call stops.
  A worker time warning can occur on a returned, incomplete page. Do not
  treat it as a completed inspection of the whole sheet.

## Replays of the earlier benchmark

Each run uses 5,693 inputs with a separate extraction and mismatch check.
There are 1,965 original inputs, 1,374 monochrome copies, 1,175 faded
copies, 1,175 degraded copies and four copier controls. This is a
processing count. It includes repeat views and supporting material.
The comparable field scores below use the **961 original drawings**
in the [earlier benchmark](bridge-protocol.md). The 18 River Coquet sheets
are part of that set. The 202 legacy checks are reported separately.

| Reader | Exact dimensions / 1,631 | Correct pairs / 660 | Located stamps / 125 | Inputs affected by stops / 5,693 | Inputs with a time limit / 5,693 |
|---|---:|---:|---:|---:|---:|
| Baseline, `4ce27e6` | 1,005 | 455 | 60 | 0 | 39 |
| [Intermediate sections reader](bridge-sheets/benchmark-sections.json), `a02cd70` | 1,258 | 496 | 58 | 0 | 457 |
| [Intermediate span reader](bridge-sheets/benchmark.json), `7847725` | 1,295 | 508 | 58 | 1 | 401 |

Both intermediate readers recovered the three Coquet stamps but lost
five other stamp locations. Each gained 70 title pairs. The sections
reader lost 29 and the span reader lost 17. The span reader returned a
partial extraction on `ext-s10-4@11` but its mismatch check stopped.
The first attempt stays in the comparison. Pages with time limits
remain in all applicable denominators. The runs shared a Windows host
with other readers. CPU load, page complexity and the order of work
affect these limits. A time limit can truncate a search even when both
calls finish.

Rebuild the comparisons offline with
`python scripts/compare_bridge_sheets.py --study benchmark-sections`
and `python scripts/compare_bridge_sheets.py --study benchmark`.
The compressed files contain observations, grades and checksums.
Keep `main`, `earlier` and `review` together for each named reader.

## Sources and processing

Use the links in the viewer or the `files` entries of each manifest.
The Planning Inspectorate hosts National Highways and predecessor scheme
documents. Other issuers include Transport Scotland, local authorities,
DfI and DAERA. The [earlier protocol](bridge-protocol.md) lists the
original archive sources and their attribution. The public files remain
subject to the rights and conditions of their respective publishers.
The repository licence covers the software. No permission to redistribute
the original drawings or use them for construction is implied. The
comparison publishes reference points, hashes and scores, without
republishing the original files, image crops or title transcriptions.

The test runner checks each source digest and isolates each selected
page. If the resulting PDF exceeds 3 MiB, a predeclared single
monochrome TIFF can be used instead. In the 92-sheet panel all seven
substitutions were from Lower Thames Crossing. Two further substitutions
occurred in the separate A303 panel. Both readers received the identical
working bytes. A PDF with selectable text can still contain scans,
overprinted letters, masked words or an obsolete text layer. Always
check the visible issue.

The [Coquet copies](bridge-coquet-2026-12-29.json) repeat pages 217–234
from the [A1 ground investigation report](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010059-000672-Environmental%20Statement%20Appendix%2011.2%20-%20Ground%20Investigation%20Report%20Part%20A.pdf#page=217).
The original references span [15 pages](bridge-trial-2026-12-28.json)
and [three later pages](bridge-film-2026-12-28.json). Each stress copy is
a full-page rendering with a 4,200-pixel long side. The first is black
and white. The second maps ink to 245 and paper to 255. The third uses
a 0.65-pixel blur, 1.5° clockwise rotation and six levels from 230 to
255. The scoring points rotate with the expanded sheet. These are
repeated measurements of one contract.

## Run the local MCP

Use two clean virtual environments with the current scripts and one
installed reader in each. This replay used Windows, Python 3.12.14,
MCP 2.3.0, pypdf 7.4.2, pypdfium2 5.16.0, Pillow 12.3.0, NumPy 2.5.5,
tesserocr 2.13.0, Tesseract 5.5.4 and tessdata-fast-eng 1.0.0.
Native engines, PDF serialisation, CPU load and time budgets can affect
outcomes. The runner checks the reader, support code and English model.

From the checkout, use these POSIX paths, or substitute
`..\gw-old\Scripts\python.exe` and `..\gw-new\Scripts\python.exe` on Windows.

```sh
python -m venv ../gw-old
python -m venv ../gw-new
../gw-old/bin/python -m pip install --only-binary=tesserocr "uk-data-mcp-servers[ocr] @ git+https://github.com/cona8888/uk-data-mcp-servers.git@4ce27e6f24c7f517313db627ae854c059b5b951e"
../gw-new/bin/python -m pip install --only-binary=tesserocr "uk-data-mcp-servers[ocr] @ git+https://github.com/cona8888/uk-data-mcp-servers.git@86bfd5a7b4de7fcbeb855c4db3a18213689c5da9"
```

Start with the 21 A19 and A66 sheets, about 20 MiB of sources.
The second reader reuses the verified cache. Use a fresh directory for
each version and repeat. `--fetch` permits downloading missing publisher
files into the ignored `data/raw` cache. Omit it for local files only.
Downloads can be withdrawn. Investigate a failed fingerprint check before
considering a new edition.

```sh
../gw-old/bin/python scripts/check_bridge_sheets.py locklinks --fetch --out reports/before
../gw-new/bin/python scripts/check_bridge_sheets.py locklinks --out reports/revised
```

For the full prospective and regional checks add the remaining panels.
Together the five cases need about 251 MiB of originals.

```sh
../gw-old/bin/python scripts/check_bridge_sheets.py lockprofiles lockfigures lockviaduct lockregional --fetch --out reports/before
../gw-new/bin/python scripts/check_bridge_sheets.py lockprofiles lockfigures lockviaduct lockregional --out reports/revised
```

For the separate status exercise use `lockwording` in each environment.
Use `--fetch` on the first run for those five files. For the 28 further
drawings use `lockland lockpiffs lockgrove lockarrange` in both environments.
The three Coquet
stresses can also be run by name with
`coquet_mono coquet_faded coquet_degraded`. Use
`python scripts/check_bridge_sheets.py --help` for all remaining names.
For the earlier benchmark, run the same commands under each installed
reader, choosing separate result folders. The short owner test is
included in the larger suite. Use a new directory for a short test.

```sh
../gw-new/bin/python scripts/run_bridge_benchmark.py --suites owner --list --out reports/owner
../gw-new/bin/python scripts/run_bridge_benchmark.py --suites owner --fetch --out reports/owner
../gw-new/bin/python scripts/run_bridge_benchmark.py --suites final --fetch --out reports/all-new
../gw-new/bin/python scripts/run_bridge_benchmark.py --suites stops --fetch --out reports/all-new
```

The full suite has 94 outputs and the historical stop diagnostic adds
one. It can take several days and several GiB. `--resume` skips existing
outputs. Check them with the comparator afterwards. Each output processes
its sheets serially over the local civil MCP. The reported runs included
multiple concurrent jobs on one Windows host. To investigate a warning,
read the page separately and retain both attempts.

## Verify a new comparison

The [comparator](../../scripts/compare_bridge_sheets.py) can check the
stored input sets, locked references, evidence eligibility, point scores,
title-pair logic, drawing queries, audit coverage and aggregate counts.
It cannot establish the correctness of a visual judgement, the issued
status or the dimensions on site. A changed reader, missing panel or
different bytes require a new experiment.

The published `*.json` file for each study names the reader commits and
the digests of the [compressed receipts](bridge-sheets/). Each archive
holds canonical JSON with a fixed list of members. Readers can share an
identical baseline receipt. The viewer reconstructs the scores from
those records. No file paths from an archive are extracted.

A new paired comparison needs a visual audit for that study in each
reader folder, saved as `review.json`. Include only cases returning
readings, and every page in those cases with at least one reading.
The `inputs` field is `fingerprint({key: row["sha256"] for key, row in rows.items()})`
for the complete case. Each `pages[key]` contains
`sha256 = fingerprint(row["readings"])`, `observations = len(row["readings"])`
and an `exceptions` object keyed by the zero-based reading index as a
string. Use `number`, `unit`, `kind`, `location` or `unclear` for exceptions.
An empty object asserts that the reviewer checked and supported every
reading on that page. Use the [fingerprint function](../../scripts/compare_bridge_scans.py)
for consistent encoding. Save the audit for each separate study before
switching between panels.

```sh
python scripts/compare_bridge_sheets.py --study prospective --folders reports/before reports/revised --source reports/new-comparison
python scripts/compare_bridge_sheets.py --study prospective --source reports/new-comparison
```

Use a separate output path so that new runs never replace a locked result.
For `regional` supply the corresponding regional audits. Review the
originals to investigate apparent disagreements. Separately record any
correction to the reference and keep the closed trial intact.

## Four further groups reserved for a title and dimension check

The [four sets](https://github.com/cona8888/uk-data-mcp-servers/commit/d3efb01c9ad5797ca69244d51402bee18ac739c9)
were fixed after the automatic reader at `86bfd5a` and the separate original-text
check at `55cc971`. Both automatic readers used identical working sheets.
The title check used the original PDFs. All are published planning documents from familiar
schemes. The four groups have no positive record mark and serve different
purposes. Do not combine them with the earlier first tests.

| Group | Sheets | Selected positions | What to check |
|---|---:|---:|---|
| [Lower Thames Crossing land plans](bridge-lockland-2026-12-30.json) | 10 | 0 | First sheet, then every sixth in each volume, plus the last in volume C. Check the raised issue and lower number. |
| [M5 junction 10, Gloucestershire](bridge-lockpiffs-2026-12-30.json) | 5 | 55 | Separate ProjectWise numbers below the frame, including one blank field. Score spans, openings and deck widths. |
| [M25 junction 28](bridge-lockgrove-2026-12-30.json) | 8 | 60 | Eight sheets share one printed Drawing Number. Score exact transcription, never unique identification. Keep minimum clearance and headroom separate. |
| [Other road plans and sections](bridge-lockarrange-2026-12-30.json) | 5 | 6 | Three Walsgrave, one A12 and one A428 sheet. All six width points are on the A428. The two oversized Walsgrave inputs use the pinned monochrome copies for the MCP comparison. |

Review every emitted figure, including those outside the selected positions.
Retain missing, stopped and time-limited results. Do not substitute the
source check for a failed automatic answer. A duplicated M3 plan and
earlier issues of previously tested key plans were excluded during selection.

## Check labelled PDF text separately

The [source-title check](../../scripts/check_source_titles.py) uses the
182 pages in the prospective, regional and wording studies after seeing
their results. The controls and oversized sheets stay in their original
groups. It uses neither a handback tool nor a TIFF. The [first version](https://github.com/cona8888/uk-data-mcp-servers/commit/806dfb139b49641fde1232a0112a9a92bef5d13c)
abstained for overlapping text anywhere in the corner. The [revision](https://github.com/cona8888/uk-data-mcp-servers/commit/55cc9713df67375796574766112bc539852e97c8)
checks for overlap around candidate cells and reuses the one-page
catalogue check for conflicting opening panes. It reads the original bytes
and warns the user. Other duplicate-key failures stay blocked.

The later retest adds adjacent multipart codes, a complete two-row
drawing number and revision headings beside scale and status. It keeps
an application reference out of the individual number field. Only on a
numbered sheet with a set reference does it consider a separately labelled
ProjectWise footer. It requires the full label, adjacent dark text and a
single number. A footer or assembled number carries its evidence source
and a warning. The worker checks page geometry and embedded text in one
opening under the existing 20-second deadline. One earlier development
attempt opened the page twice and stopped on M5 page 20.

Each record stores the source key and page, field digests and positions in
thousandths from the displayed top left. The manifest provides the source
digest. The comparison uses exact UTF-8 text including punctuation and
leading zeros. A correct pair needs both exact fields. Omitted fields,
absent reference fields and processing stops are separate. No visibility
or stamp claim follows from embedded text.

To rerun the latest check on the pinned originals, use

    python scripts/check_source_titles.py --run title-check.json --fetch
    python scripts/check_source_titles.py --updated --check title-check.json

Omit the fetch option if the files are already in the local cache.
The comparator verifies the saved scores without opening the originals.
Add `--further` to both commands to test the additional 28 sheets. The
command prints a second M5 comparison using the [footer review](bridge-sheets/m5-footer-check.json).
The original M5 labels on pages 19 and 20 assumed consecutive numbering
from page 16 and were each one too low. The printed endings are
[001805](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010063-001118-TR010063_10.33_engineering_drawings_and_sections.pdf#page=19)
and [001806](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010063-001118-TR010063_10.33_engineering_drawings_and_sections.pdf#page=20).
The correction was made after observing a disagreement. It changes no
saved grade or dimension. Page 18 has no number after the printed label.

## Separate original PDF dimension check

The [source reader](https://github.com/cona8888/uk-data-mcp-servers/tree/7ab785da04360e997b1689e37859822a14737e74)
was developed using the original 210 pages in `prospective`, `regional`,
`wording` and `further`. The standard MCP trials used their locked
one-page inputs, some converted to TIFF. This comparison changes the
reader and sometimes its input format. It records the second check
separately. It leaves stops, title and status scores and decisions in
the earlier trials untouched.

* Read all 32 eligible pages via `check_bridge_dimensions` over MCP
  stdio. For 178 pages from files over 9 MiB, use the same local
  function Groundwork calls. Verify the original file hash, page count
  and page number before scoring. Keep each stop as a miss. No call
  stopped. A refusal to infer text or units still counts as a miss.
* Keep the numeric token, unit basis, feature, printed label or short
  description, positions, rotation and layer warnings. Check every
  suggested number against the rendered page. This was a single review.
* Apply the same position and exact value rule as the standard checks.
  The [receipt](bridge-sheets/source-dimensions.json) lists each added
  match as the page key, zero-based target index, zero-based suggestion
  index and standard outcome. Check skipped labels and ignored text as
  well as successes. The 268 suggestions include 121 values that use a
  millimetre note and 147 with explicit units.

Run `python scripts/check_printed_dimensions.py` for offline verification.
For a fresh run use `python scripts/check_printed_dimensions.py --run result.json`
with the verified source cache. Add `--fetch` to request missing originals.
Use `--check result.json` to recalculate that result. The script checks
the saved hashes, sample membership, conversion, scores and the two
standard receipts. It cannot independently verify what the PDF shows.

## First trial after adding the original PDF checks

The [reader at 7ab785d](https://github.com/cona8888/uk-data-mcp-servers/commit/7ab785da04360e997b1689e37859822a14737e74)
and both standard MCP versions were fixed before scoring the following
35 sheets. The reference positions, exclusions, drawing numbers, revisions,
file hashes and page conversions were recorded from 15 public originals.
The same selection limits apply as above. Most schemes and some layouts are
familiar. Two A66 profiles show the same underpasses on separate sheets.

| Source | Sheets | Points | Check separately |
|---|---:|---:|---|
| [National Highways, A66](bridge-lockspitals-2026-12-30.json) | 4 | 5 | Spitals and Priest Lane minimum headrooms. Exclude Marton where an extra term is required. |
| [National Highways, A66, A428 and A1](bridge-lockjunctions-2026-12-30.json) | 17 | 0 | Split numbers, intermediate spaces and exact revision. Avoid inferring dimensions from section labels or terrain data. |
| [Gloucestershire, M5](bridge-lockchelt-2026-12-30.json) | 2 | 3 | River Chelt, a ground-to-road clearance and Withybridge. Use the footer for the individual number. |
| [Portishead rail](bridge-lockplatforms-2026-12-30.json) | 6 | 7 | Platform and footway widths. Exclude a compound sleeper allowance and a conditional headroom. Check the actual drawing field below the alternative number. |
| [Transport Scotland, A9](bridge-lockinshes-2026-12-30.json) | 2 | 15 | Fixed widths and totals rendered graphically outside the searchable text. Keep all 15 in the denominator. |
| [Gloucestershire and Nottinghamshire](bridge-locknounits-2026-12-30.json) | 4 | 0 | Nineteen selected carriageway values lack a unit on the sheet. Look for unsupported conversions. |

Count a reading at any of the 22 excluded locations separately and review
its context. Review other suggestions against the image as well. Report
all five A66 dimensions separately from other owners. None of the sheets
is a positive stamp reference. The Portishead note citing records for
another bridge is a negative control for the status of the current sheet.

Run both standard readers on the same 32 PDFs and three monochrome
conversions. Use the original PDF for both optional checks, including
the three converted pages. The dimension check uses MCP for 29 pages
and the same local function for six pages from files larger than 9 MiB.
Keep results separate by method. Selective combination after seeing
the answers would overstate reliability.

Use the two installed readers in separate environments as above, then
audit both sets and compare with `--study source-trial`. Use the current
installation for the original-page checks.

```sh
python scripts/check_bridge_sheets.py lockspitals lockjunctions lockchelt lockplatforms lockinshes locknounits --out reports/first-use --fetch
python scripts/check_source_titles.py --fresh --run reports/title-test.json
python scripts/check_printed_dimensions.py --fresh --run reports/dimension-test.json
```

The dimension comparison needs the corresponding [paired receipts](bridge-sheets/source-trial.json).
Run both original-page commands with `--fresh` alone to check the saved
scores offline. The [title](bridge-sheets/source-titles-fresh.json) and
[dimension](bridge-sheets/source-dimensions-fresh.json) checks use their
own receipts. The [viewer](../../scripts/bridge_sheet_results.py) shows
both on the same sheet. Filter by **Extra figures in PDF check** or
**Figures only in revised reader** to inspect disagreements. The figures
remain separate even where they agree.

The earlier 210 development sheets stay separate. The later set of 35
falls outside the processing-limit diagnostic fixed in advance below.

## Visual width check and a separate 27-sheet trial

The optional `check_printed_widths` tool reads only visible pixels.
It looks for boxed labels, ruled cross sections and paired title cells.
This is a separate reading. A title pair needs both the exact number
and the exact issue. A width must match its kind, printed value in mm
and reference position under the same three-thousandth tolerance as the
standard reader. Count extra suggestions outside the targets separately.
Never combine the best readings from multiple tools into a success rate.

The 261 development sheets include the 16 National Highways drawings,
the 210 additional sheets and the previous 35-sheet trial. Only 19 of
288 selected widths and 11 of 214 eligible title pairs were recovered.
All came from the previous 35 sheets. The 19 widths comprise 15 on two
A9 sheets and four on rail drawings. No other widths or title pairs were
returned. Thirteen sheets reached render limits and the M5 PDF on page 20
hit a decompression limit. Keep all 14 in the totals. On 19 other sheets
the frame search was incomplete. A partial reading cannot rule out a
further dimension, conflict or exception.

Freeze four more groups before running any of the three readers on
these pages. Compare the same baseline and revised standard readers
as in the previous trial. Report the optional pixel check on its own.
These are new sheets, with some familiar schemes and drawing templates.

* `locknewplans` has 16 National Highways sheets from the A46, M54 and
  Lower Thames Crossing. Thirteen use the declared raster conversion.
  Test the number and issue, including split fields. No width targets.
* `lockstation` has five Portishead rail sheets. Score the marked
  drawing number and issue, excluding alternative references. Do not
  interpret compound clearance notes as individual width labels.
* `locklimits` includes two Scottish profiles, a Shropshire standard
  detail with a dash in the revision field and a Bracknell Forest
  detail with one minimum footway width.
* `lockopen` has two A96 illustrations with 20 selected widths each.
  No drawing pair is eligible. Placeholders and a report footer do
  not identify a drawing issue.

Across these 27 sheets, 24 have eligible title pairs. None is a positive
as-built example. All 41 selected widths are on three sheets outside
National Highways. Report those separately and keep the original
negative controls. A scheme with repeated layouts can dominate the
number of dimensions even when there are few independent drawings.

```sh
python scripts/check_printed_widths.py
python scripts/check_printed_widths.py --fresh
python scripts/check_printed_widths.py --fresh --retest
python scripts/check_source_titles.py --width-trial
python scripts/check_printed_dimensions.py --width-trial
python scripts/compare_bridge_sheets.py --study width-trial
python scripts/check_printed_widths.py --run result.json --fresh
python scripts/check_printed_widths.py --check result.json --fresh
```

Use `--fetch` only for an authorised source download. The default
verification uses the saved, hash-locked public evidence offline.
For the two standard readers use `locknewplans lockstation locklimits lockopen`
with the paired commands above. For the extra A63 revision and M6
diagnostics, run `python -c "from scripts.compare_bridge_sheets import issue_checks; print(list(issue_checks()))"`
to verify both sets of digests and results. These controls are separate
from the 27-sheet trial.

### Open section retest

The [first run](bridge-sheets/printed-widths-fresh.json) stays fixed.
The [retest](bridge-sheets/open-sections.json) uses the same sheet hashes.
After the first run we added a separate path for flat, short RGB strips
in the optional OCR worker. Check the PDF instructions and the objects
sent to the renderer separately. Limit the special case to 2,048 images,
six million pixels and 1.5 MB of image streams. Check each row length
and predictor before rendering. Leave the ordinary limits unchanged.

For open sections, locate the printed witnesses and captions. Require
the mark for the decimal and three matching reads of each component.
Check closed groups against the labelled totals. A numeral without
units can only corroborate the digits. For a divided section with two
flanking roads, require the overall arrow, contextual road labels,
individually read units and agreement between the mirrored readings.
Never substitute a reading from the other side. The `extent_bbox`
identifies a common view only. It is distinct from an additive
`chain_bbox`. Preserve the `check_partial_extent` warning.

Repeat the earlier 261 sheets separately with
`python scripts/check_printed_widths.py --retest`. Compare each row with
the first run. A render limit and an unreadable file both earn no credit.

## Labelled title grids and 30 further sheets

Run `python scripts/check_source_titles.py --grid` to verify the
[272-page retest](bridge-sheets/grid-titles.json). This is a separate
check on original PDF text. A number can come from seven parts only
when both rows of headings agree with their values and the issue is
in a distinct cell. Where a project reference appears above the issue,
it must match the first part. Keep a development consent set reference
separate. Check the whole joined number, including leading zeroes.

The following six manifests were locked after that retest and the
open section retest. Each lists public sources, page numbers, input
hashes, reference hashes, measurements and exclusions. Use the same
30 pages with the two standard readers and keep the three optional
checks separate. There are 29 numbers, 28 revisions, 28 complete
pairs and no positive as-built marks.

* [M54 classification plans](bridge-lockclass-2026-12-30.json) and
  [environmental appendix](bridge-lockappendix-2026-12-30.json)
  supply 21 National Highways pages. Two use pinned monochrome TIFFs
  in the standard test. Six have no text layer. Score titles and false
  marks. No measurement was selected on these sheets.
* [A5 draft](bridge-locka5-2026-12-30.json) has 13 widths. Three are
  minima. Four lanes duplicate parts of the two carriageways. The dash
  is a blank issue. [A7 North](bridge-locka7-2026-12-30.json) has one
  explicit width and a separate excluded two-strip note.
* [Sheriffhall](bridge-locksubways-2026-12-30.json) has two rail bridge
  lengths in millimetres and five subway drawings with unnumbered arrows.
* [A96 rural section](bridge-lockrural-2026-12-30.json) has eleven
  legible widths and no individual drawing number or revision. Check
  suggestions on the two blurred figures separately without grading
  either as a known value.

Report the 25 width positions separately from the two lengths.
Never add a lane width to its parent carriageway. This group tests
transfer to other sheets and includes familiar schemes. It cannot
estimate recognition on an independent sample of contracts.

## Additional National Highways structure sheets

Reserve [seven more A47/A11 drawings](bridge-lockthick-2026-12-30.json)
from the [2018 Thickthorn assessment appendix](https://nationalhighways.citizenspace.com/he/a47-a11-thickthorn-junction-improvement/results/schemeassessmentreportappendix2018part2.pdf#page=29).
Use PDF pages 29–35, including both sheets for structure 23-S6.
These are earlier designs issued for information. The scheme is familiar.
The file, identifiers and rendered pages differ from the earlier test.
Count the seven title pairs and test for false record marks. Score
**83 selected positions** in their own group. These include 58 widths,
12 thicknesses, ten clearances, two overall heights and a square span.
Minimum headrooms appear in more than one section. These positions
are correlated, even when the labels have different locations.

Note 3 specifies millimetres. Keep overall and component widths,
existing and proposed states, clearances and structural heights
distinct. In eight places a digit is missing in the rendered view.
For example the final digit of the skew span on page 34 appears
as an empty box. Check responses at the eight excluded positions
separately. A text-layer value there cannot earn credit.

### Recheck both trials

Use `grid` for the 30 sheets and `structure` for the seven designs.
Replace `grid` with `structure` in the commands below for the second set.

```sh
python scripts/compare_bridge_sheets.py --study grid-trial
python scripts/check_source_titles.py --trial grid
python scripts/check_printed_dimensions.py --trial grid
python scripts/check_printed_widths.py --trial grid
python scripts/check_printed_widths.py --trial grid --retest
```

The last two commands score the first and second width readers on the
same new sheets. A setup attempt on the first group lacked the English
OCR data in the isolated environments. We discarded the setup output,
verified the language file against the installed benchmark reader and
ran both versions from the beginning. The saved records include the
package versions, outcome and any limits on each sheet.

## Check sensitivity to processing limits

Keep every first attempt. Select the same pages for both pinned readers
before looking at the isolated repeats. The selection frame covers 5,693
replay inputs plus the 182 and 28 first-use inputs for the revised reader.
Count copies as inputs, even when they came from the same sheet.

* Include every extraction or assurance stop on **either** side.
* Also include inputs where either side flagged an OCR or document time
  limit in the original 16 drawings and support files, structures, the
  27 and 28 sheet trials and all 210 additional sheets. A partial result
  can hit a time limit and still return a useful reading.
* Include `ext-s10-4@11` from the independent set because an intermediate
  build stopped on it. Count each selected input once. Reasons can overlap.

After the main jobs finish, start one MCP server per page with no other
benchmark running. Leave the time limits unchanged. Record both gains and
losses against the corresponding first run. These are targeted checks.
They cannot estimate how often any page would fail in routine use.

```sh
python scripts/bridge_sheet_repeats.py --list
../gw-old/bin/python scripts/bridge_sheet_repeats.py --run repeats
../gw-new/bin/python scripts/bridge_sheet_repeats.py --run repeats
```

Review every returned value against the print, including positions
outside the target list. Use the same review format as the main study,
one file per reader named `microfilm-review.json` and `overprints-review.json`.
Save these beside the two repeat files. To create a new comparison, use
`python scripts/bridge_sheet_repeats.py --compare repeats --out comparison.json`.
The default command verifies the saved comparison offline.
