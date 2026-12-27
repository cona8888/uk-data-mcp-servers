# How well does Groundwork read engineering drawings?

> **Earlier reader.** For the current results, see the [scan, stamp and
> dimension evaluation](scan-review.md), including the replay of these pages.

**24 December 2026 · [Try the inspector](../ASSET_ASSURANCE.md#inspect-a-drawing) · [Public sources and reference readings](drawing-audit-2026-12-24.json)**

Use Groundwork to locate a drawing number or revision for someone to check.
On **40 previously unscored public files**, the updated civil MCP returned
both fields correctly on **15 of 31** pages that carried both. It left 16
pairs incomplete. It missed two of three as-built markings. For a handback,
check the full sheet, the latest issue history and independent evidence of
the work before making a decision.

## Results on new files

The reader was [frozen at 71860e4](https://github.com/cona8888/uk-data-mcp-servers/commit/71860e4ce90d2650d2344a00719314c5966a8363).
The [40 references and source hashes](https://github.com/cona8888/uk-data-mcp-servers/commit/51ecb4ca3f431927aff2e0376b9dffced45dc975)
were recorded before scoring. The same page bytes went through the
[previous release](https://github.com/cona8888/uk-data-mcp-servers/tree/78d06ddf499f1cc6b2d3678f4897eac9e4bf1001),
the updated reader with OCR unavailable and the updated reader with local
English OCR. The final run repeated with an identical JSON result.

| What was checked | [Before](drawing-audit-before-2026-12-24.json) | [Layout, OCR off](drawing-audit-layout-2026-12-24.json) | [Layout and OCR](drawing-audit-results-2026-12-24.json) |
|---|---:|---:|---:|
| Exact drawing number | 0/33 | 12/33 | **22/33 (67%)** |
| Exact revision | 0/32 | 12/32 | **19/32 (59%)** |
| Both correct on the same sheet | 0/31 | 11/31 | **15/31 (48%)** |
| As-built indication found | 0/3 | 1/3 | **1/3** |
| Wrong number / wrong revision | 4 / 1 | 0 / 0 | **0 / 0** |
| Spurious number / revision in an empty field | 0/7 · 0/8 | 0/7 · 0/8 | 0/7 · 0/8 |
| False as-built indication | 0/37 | 0/37 | 0/37 |

**Coverage matters.** The updated reader supplied 22 numbers and 19 revisions.
Every returned number and revision matched the single manual reading in this
sample. Eleven numbers and 13 revisions went unresolved. Zero observed errors
in a small, clustered set cannot establish an error rate of zero. Two pages
with incorrect numbers previously received `ok`. All 40 now returned `partial`.
The as-built result describes a visible indication on a sheet. It says
nothing about approval, supersession or the current physical asset.

| Subset of those 40 files | Pages | Number | Revision | Both |
|---|---:|---:|---:|---:|
| Some PDF text present | 22 | 14/18 | 14/19 | **13/18** |
| Image only | 18 | 8/15 | 5/13 | **2/13** |
| DfT cases with National Highways or predecessor as applicant | 25 | 11/20 | 8/19 | **5/18** |
| Planning Inspectorate road project files | 8 | 6/6 | 6/6 | **6/6** |

The lower two rows group files by source and overlap the rows above.
A PDF text layer may be partial or unusable. OCR contributed four complete
pairs, including two on pages with some PDF text. File-level novelty does
not guarantee a new project, drawing style or contractor. The as-built
examples came from two projects, both with related layouts seen before.

### What a reviewer should check

- **Check the current issue even when the number looks right.** On
  [DfT 4555, page 7](https://assets.dft.gov.uk/trafficauths/case-4555.pdf#page=7)
  the printed number differs from the file path on the border. Groundwork
  recovered the printed number and revision A7. On
  [DfT 4344, page 3](https://assets.dft.gov.uk/trafficauths/case-4344.pdf#page=3)
  it found the sideways number and flagged orientation, but missed P01.
- **Examine the full status panel.** The [Rockingham drainage detail](https://planningexplorer.barnsley.gov.uk/Home/FileDownload/01GEE4NBZNBLCI4TNSNZCI63HICRT54GHN?ApplicationNumber=2021%2F0610)
  has a separate stamp above the client panel. Groundwork recovered the
  number and revision B, but missed the stamp. Of the [two Welsh A487 sheets](https://www.gov.wales/atisn19195),
  it read both numbers and revisions. It missed the plural status on
  [document 2](https://www.gov.wales/sites/default/files/publications/2023-11/atisn19195doc2.pdf)
  and recognised the singular form on
  [document 3](https://www.gov.wales/sites/default/files/publications/2023-11/atisn19195doc3.pdf).
  A code such as AB01 alone is insufficient.
- **Check the mark inside the box.** On [Clipston](https://clipstonparishcouncil.gov.uk/wp-content/uploads/2025/02/WNC.24.00043.WASVOC-Engineering-Layout-Sheet-1.pdf)
  and [Chilgrove](https://planningregister.cherwell.gov.uk/Document/Download?fileName=HEYF-5-1659+D.pdf&imageId=187879&isPlan=True&module=PLA&planId=177879&recordNumber=167973)
  an as-built option was unselected. Both raised a status-options warning.
  The reader does not interpret the checkboxes.
- **Request better evidence for a gap.** Only two image-only pages yielded
  both fields. A blank result, an engine score or the absence of a warning
  cannot confirm the latest issue. Ask for the native PDF, the current
  transmittal or a higher-quality scan and check by eye.

## National Highways benchmark

These are familiar sheets used during development. We reran the
[original 28 documents, 12 extracted pages and three TIFF conversions](public-highways.md).
Of 43 inputs, three originals still exceeded the 3 MiB limit. The other
40 returned `partial`. Six original PDFs previously returned `ok` with a
heading in place of a number. The table counts each labelled sheet once.

| Labelled fields | [Before](public-highways-before-2026-12-24.json) | [Updated](public-highways-results-2026-12-24.json) |
|---|---:|---:|
| Drawing number on the seven as-built sheets | 0/7 | **7/7** |
| Populated revision on those sheets | 0/4 | **4/4** |
| As-built type against the release or sheet | 0/7 | **6/7** |
| Number on the nine A47 comparison sheets | 0/9 | **9/9** |
| Revision on those nine sheets | 0/9 | **9/9** |
| North Dene overall width extracted | 0/1 | **0/1** |
| Deliberately mismatched packages held for queries | 64/64 | **64/64** |

**Three scan conversions needed repair.** The original test wrote fractional
DPI values as invalid PDF placement operands. It kept the TIFF pixels but
rendered blank pages. The [historical inputs](public-highways-results-2026-12-23.json)
and [same-bytes replay](public-highways-legacy-2026-12-24.json) give 0/7 → 4/7
numbers. We reran both versions with the three corrected, visible wrappers.
The old result stayed at zero. The updated result reached 7/7. A separate
[direct TIFF test](drawing-results-2026-12-24.json) confirms 16/16 numbers,
13/13 filled revisions and 6/7 as-built indications without any wrapper.
The three [A34 drawings](https://nationalhighways.disclosurelog.co.uk/disclosures/2fad5c53-dab2-4dd3-b3e1-68addd6569f0)
have blank revisions. All three stayed blank. The sheet ending 665/AB
remained unclassified. Its suffix forms part of the number.

The [Swinford release](https://nationalhighways.disclosurelog.co.uk/disclosures/a9bdd9a5-5e4c-4466-81a6-237f0346892c)
illustrates a further limitation. The letter raised a supersession warning.
Both large drawing rasters exceeded the pixel limit. The outcome cannot
establish whether any handwritten cancellation was recognised.

### What the safety checks establish

For the 64 negative controls we substituted **one** public document at a
time into a fictional work package, as issued (27), returned (27), inspection
(4) or test evidence (6). The control package itself reached owner review.
Every substitution produced queries with no proposed edit, technical
acceptance or register update. We also substituted every new audit page
as the issued drawing. All 40 raised queries. These checks test obvious
mismatches. They do not estimate the probability of detecting a genuine defect.

On [North Dene, pages 36–37](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010031-000917-Appendix%202.0%20I%20-%20North%20Dene%20Footbridge%20%28WQ%202.0.4%20%26%20WQ%202.0.5%29%20%5B0.1%5D.pdf#page=36)
the title metadata was recoverable. The 2,286 mm overall width still needed
manual interpretation. In the [artificial width controls](../../scripts/check_public_width.py),
a 1 mm difference raised a query, while records that all repeated the same
incorrect width reached owner review. Require an independent survey or
inspection to check whether the asset agrees with the records.

## How the test was run

### Selection and scoring

The [audit manifest](drawing-audit-2026-12-24.json) pins one page per new
source file. The reader receives bytes only. It has no access to the source
name, URL, labels, benchmark set or expected values. The comparison script
calls `extract_asset_drawing` and `asset_assurance` over MCP stdio.
Receipts contain hashes, methods, diagnostic codes, queries and outcomes.
They omit the uploaded pages, previews and free-form OCR output.

- The [DfT traffic authorisations index](https://www.dft.gov.uk/traffic-auths/)
  [CSV](https://www.dft.gov.uk/traffic-auths/inc/traffic-auths-master.csv)
  contained 2,932 rows. The SHA-256 of the downloaded CSV was
  `281008e08aca85d204c91328bcabc6492f77c4bfef4feb841e564a0a60c10419`.
  The combined National Highways, Highways England and Highways Agency
  category contained 142 records. Of 37 labelled exactly `Direction sign`,
  12 had already been considered (4493, 4502, 4544, 4979, 5019, 5094, 5144,
  5185, 5251, 5301, 5353, 5371). We took the last page of all 25 remaining
  cases. This kept artwork without title blocks in the test.
- The other 15 pages came from eight Planning Inspectorate road project files,
  the [M27 schematic](https://assets.publishing.service.gov.uk/media/6017b841d3bf7f70c3a495a5/M27_J3-12_Schematic_Layout.pdf#page=3),
  two Welsh Government drawings and four local planning files. These were
  selected from public searches, including two schedules as negative controls.
  Four attempted additions were excluded before scoring. One Fife request
  returned HTTP 403, the A38 flood report exceeded 48 MiB and an A12 plan
  and Welsh document 5 exceeded 3 MiB per submitted page.
- All 40 source files were different. Cases 4965 and 4967 yielded identical
  unnumbered artwork. Keeping one copy gives 39 distinct pages and 36
  as-built negatives. All three populated-field denominators are unchanged.
  There is no page-hash overlap between the 40 and the earlier tests.
- A single analyst transcribed the visible reference values without seeing
  reader output on those pages. A separate reviewer did not adjudicate the
  readings. Join divided title codes with hyphens. Preserve leading zeros,
  letter case and meaningful punctuation. Use the drawing cell, or a complete
  labelled sheet number. Exclude project and issue-only references. Use the
  explicit revision cell or the latest entry in a revision schedule, including
  explicitly labelled REV 0. Exclude blank or N/A entries. A visible record
  stamp, title or applicable status counts. An unused approval option,
  instruction, empty sign-off row or mention in another document does not.
- Count one exact, unique candidate per field. Missing, invalid or ambiguous
  fields are unresolved. A wrong returned value counts as wrong even if the
  other field is unresolved. A pair is eligible only when both reference
  values exist. Any candidate on an empty field is spurious. A negative
  as-built score means no positive indication was returned. It does not prove
  the reader identified the actual alternative status.
- **Sensitivity.** Excluding DfT 5183 (a long run of zeros alongside a
  separate project number) and 4785 (descriptive number) changes exact
  numbers to 22/31 and complete pairs to 15/30. Treating the unused
  as-built sign-off on DfT 4330 as indeterminate removes one negative.
  None of these options changes the practical advice.

### Earlier development and stress tests

The older manifest names `holdout`, `test` and `final` record when the pages
first entered development. **Only the 40-file audit was held out from the
current reader.** Do not pool earlier replays with it to claim accuracy.

| Earlier sample | First use, number · revision · pair | [Current replay](drawing-results-2026-12-24.json) |
|---|---|---|
| [25 pages in 14 files](drawing-holdout-2026-12-24.json) | [5/25 · 8/24 · 3/24](drawing-first-2026-12-24.json) | 21/25 · 18/24 · 18/24 |
| [25 pages in 15 other files](drawing-test-2026-12-24.json) | [9/23 · 19/22 · 9/20](drawing-second-2026-12-24.json) | 21/23 · 20/22 · 20/20 |
| [11 image-only pages](drawing-scans-2026-12-24.json) | [2/10 · 0/6 · 0/6](drawing-second-2026-12-24.json) | 6/10 · 0/6 · 0/6 |
| [41 more files](drawing-final-2026-12-24.json) | [16/36 · 20/32 · 11/31](drawing-unseen-third-2026-12-24.json) | 19/36 · 20/32 · 14/31 |

The first reader also filled a blank revision incorrectly. The second
reader confused a letter O with a zero on a derived scan. The third
reader dropped the prefixes of two A47 numbers, read only the middle
of the Hull number and offered two heading fragments as revisions.
One of these was `History` with a result of `ok`. The update preserved
the complete numbers and withheld both revisions. The earlier
[baseline](drawing-unseen-before-2026-12-24.json) and
[OCR-off results](drawing-unseen-third-layout-2026-12-24.json)
remain available. Omitting the ambiguous `nh-4427`, `nh-4425` and
`dft-5275` cases leaves 19/33 numbers, 20/31 revisions and 14/30 pairs
on the 41-file replay.

**Reference correction.** The [initial 41-file results](https://github.com/cona8888/uk-data-mcp-servers/commit/abf33bda9c1b42a37e977027947e6d999aadcf17)
recorded 5/5 marks. A second visual check of the [Barnsley general arrangement](https://planningexplorer.barnsley.gov.uk/Home/FileDownload/01GEE4NB7GHKC4ECMT6ZGKERXS3CI6PQYF?ApplicationNumber=2021%2F0610)
found a stamp above the client panel and a matching revision entry.
The corrected result is 5/6. The current and original readers were rerun
against the corrected label. Number and revision counts were unaffected.

**Resolution matters.** Converting the same 22 text-bearing pages of the
second sample to 1-bit scans at 3,000 pixels on the longest edge produced
0/20 numbers, 4/22 revisions and 0/20 pairs. At 6,000 pixels these became
8/20, 12/22 and 2/20. These 44 derivatives are stress tests. They add
no independent observations. The original [baseline](drawing-before-2026-12-24.json),
[second reader without OCR](drawing-layout-2026-12-24.json),
[third reader](drawing-third-2026-12-24.json) and
[current layout-only replay](drawing-results-layout-2026-12-24.json)
are available alongside the scored rows.

## Reproduce the comparison

Tests used Windows, Python 3.12.14, MCP 2.3.0, pypdf 7.4.2, pypdfium2
5.16.0, Pillow 12.3.0, tesserocr 2.13.0, Tesseract 5.5.4 and the fast
English model from tessdata-fast-eng 1.0.0. Compare exact receipts on
the same platform. Engines, PDF writers and timeouts can vary. In a clean
environment, from the repository root, the offline test checks scores,
row counts, matching hashes and controls without contacting providers.

```sh
python -m pip install --only-binary=tesserocr ".[dev,ocr]"
python -m pytest -q tests/test_title_block.py tests/test_drawing_recognition.py
```

Read the linked release terms first. Public access does not transfer rights.
Some official FOI releases carry additional markings. The repository bundles
no provider drawings. Some references use exact UTF-8 digests instead of
republishing values. The optional commands below download the National
Highways files (44 MB) and the 40-file audit (327 MB) to ignored
`data/raw/` folders. Omit `--fetch` on a repeat. A missing file, changed
hash or inaccessible release stops a replay. Use a new output path each time.

```sh
python scripts/check_public_highways.py --fetch --check docs/validation/public-highways-results-2026-12-24.json
python scripts/check_public_highways.py --legacy-wrappers --check docs/validation/public-highways-legacy-2026-12-24.json
python scripts/check_public_width.py --out output/width-replay.json
python scripts/check_drawing_recognition.py --fetch --sets audit --check docs/validation/drawing-audit-results-2026-12-24.json
```

For all earlier sets, allow another 558 MB. To replay just the 16 direct
highways sheets use `--sets national` and a fresh `--out` filename instead
of a multi-set reference.

```sh
python scripts/check_drawing_recognition.py --fetch --sets national scans holdout test final raster raster_6k --check docs/validation/drawing-results-2026-12-24.json
```

For a paired comparison, use the **same current scripts** with separate
installed environments. These examples use POSIX paths. On Windows use
`Scripts\python.exe` instead of `bin/python`. The following commands use
the cached files from both steps above.

```sh
git worktree add --detach ../groundwork-original 78d06ddf499f1cc6b2d3678f4897eac9e4bf1001
python -m venv ../gw-before
../gw-before/bin/python -m pip install ../groundwork-original Pillow==12.3.0 pypdfium2==5.16.0
../gw-before/bin/python scripts/check_public_highways.py --check docs/validation/public-highways-before-2026-12-24.json
../gw-before/bin/python scripts/check_drawing_recognition.py --sets audit final --check docs/validation/drawing-audit-before-2026-12-24.json
../gw-before/bin/python scripts/check_drawing_recognition.py --sets national scans holdout test raster raster_6k --check docs/validation/drawing-before-2026-12-24.json
python -m venv ../gw-layout
../gw-layout/bin/python -m pip install .
../gw-layout/bin/python scripts/check_drawing_recognition.py --sets audit --check docs/validation/drawing-audit-layout-2026-12-24.json
../gw-layout/bin/python scripts/check_drawing_recognition.py --sets national scans holdout test final --check docs/validation/drawing-results-layout-2026-12-24.json
```

For a deployment decision, secure permission for real work orders, current
registers, issued drawings, contractor returns and independent inspection
outcomes. Hold out whole projects, use two independent reviewers and track
false alerts, missed defects, abstentions and time spent checking evidence.
This public exercise cannot establish performance on National Grid records
or the accuracy of technical handback decisions.
