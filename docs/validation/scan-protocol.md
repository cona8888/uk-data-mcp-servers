# How to check the drawing results

[Results and limitations](scan-review.md) · [Try the inspector](../ASSET_ASSURANCE.md#inspect-a-drawing)

## Recalculate the counts offline

From the project root in a Python 3.11 or newer virtual environment, run

```sh
python -m pip install .
python scripts/compare_scan_review.py
python scripts/compare_scan_review.py --json
python scripts/scan_results.py --out output/scan-results.html
```

After installation the comparison needs neither a network connection nor
an OCR engine. Use `--all` for the intermediate readers. The default
table compares the previous release with the final reader. An entry
such as `2>5/10` means the earlier reader got two right and the new
one got five right on the same ten eligible sheets.

The [comparison code](../../scripts/compare_scan_review.py) checks the
reference digests, case membership, exclusions, page fingerprints, title
eligibility, paired changes, location scoring, query codes and saved totals.
Stored outcomes allow a recount. To independently verify a transcription
or find a missing target you need the original sheet. The records omit
arbitrary OCR text, full drawing numbers, previews and source documents
from the new drawing sets. They retain the measurement data needed for
the location checks.

Open `output/scan-results.html` in a browser for a sheet-by-sheet
comparison. Choose the drawing set, input quality and source subset.
The list filter below the totals narrows the examples without changing
the denominator. Expand a row to compare both readings, inspect dimension
positions or open the publisher's original at the relevant PDF page.
The page works offline. Only links to external sources need a connection.
Use a fresh output path for each export.

### Visual check of returned figures

The [additional review](scan-figure-review-2026-12-26.json) is separate
from the preselected points. It covers every recorded dimension from the
new reader on the four new sets, the 16 National Highways drawings
and their image copies, including readings outside the preselected
points. One title-only page in the stamp follow-up omits measurements.
A visual check used the original page at the returned location, reversing
the tilt for degraded copies. It considered the printed figure, unit
basis and surrounding label. A bare value can remain unassigned.
There was no independent adjudication, check of physical geometry or
search for every unrecorded dimension.

Each entry lists the number of readings and the SHA-256 of their
ordered compact JSON array with sorted keys. Exceptions identify a
zero-based reading index and the concern. `visual_audit` in the JSON
comparison recounts these observations and rejects missing pages, changes
of order or edits to a reading. This checks the link to the reviewed
evidence. Verifying the judgement still requires a person and the source.

## What counts

* **Number and revision.** Compare the complete candidate with the
  reference, including case, delimiters and leading zeros. Some references
  store only the SHA-256 of the UTF-8 string. For a split identifier
  use the documented order of the components, joined by hyphens. Prefer
  a printed drawing number to the filename or a job reference. Use a
  complete labelled sheet number where there is no drawing number.
  Read an explicit revision cell or the latest labelled revision in a
  schedule. A date alone gives no revision. Missing or illegible
  references are outside that field's positive denominator. A value
  returned in those cases is counted separately as spurious.
* **Both.** Score only drawings with both reference fields. Both must
  be correct on the same page. A wrong field takes precedence over a
  missing field. The JSON also counts how often two values were actually
  supplied and how many such pairs were wrong. Gains and losses are
  paired by source page, so equal totals can still hide regressions.
  `correct_methods` lists the recorded methods for each correct pair
  and status. For example, a mixed pair from both PDF layout and OCR
  gets one count under `layout+ocr`. This is different from classifying
  an entire page according to whether it contains any PDF text.
* **As-built wording.** A positive reference describes visible record
  wording in context. It may appear in the status cell, title, amendment
  table, watermark or stamp. A draft can carry the words. A negative
  means the sheet lacks qualifying wording under this rule. Neither
  label establishes what was built. An unticked option, an instruction
  to supply records later, a reference to another file or a report about
  an unmarked drawing gives no credit. A reader can return a hint without
  assigning a status. The comparison reports hints separately.
* **Stamp.** Count pages on which the box of a positive candidate
  contains the manually selected point in a separate stamp or watermark.
  Reading a title elsewhere earns no stamp credit. If several marks are
  present this is still one page. An oval shape alone earns no credit.
* **Dimensions.** Preselect printed figures on the source page. A match
  needs the same kind, exact millimetre value and one reading at the
  point. Coordinates are thousandths of visible page width and height
  from the top left. Extend each side of the reported box by three units
  for point selection and rendering. A unique reading is consumed once
  in reference order. Multiple candidates including an exact one are
  ambiguous. Nearby candidates without an exact match are wrong. The
  secondary `centre_check` uses no padding and rejects boxes shared
  across targets. A separate `value_only` count checks kind and number
  without position, including older text fields and bare callouts.
  Neither score evaluates linework, site dimensions or asset identity.
* **Gaps.** The targets sample a sheet. A returned figure outside a
  selected location is unscored, so the location hit rate is not a
  precision estimate. A missing result stays in the denominator. A
  worker stop earns no extraction credit. A separate assurance stop
  earns no credit for raising a query. A transport error aborts the run.
  Missing local OCR invalidates the scan run.
* **Mismatch.** For each page, the second call replaces the issued
  drawing in the fictional revised highways package. A successful check
  must flag the document mismatch, withhold register proposals and
  leave technical acceptance open. This is a separate control from
  checking the content of a genuine contractor submission. The original
  43-input benchmark also substitutes returned drawings, inspection
  records and test evidence.

## How the sheets were selected

The previous release was [`ea73a96`](https://github.com/cona8888/uk-data-mcp-servers/tree/ea73a96b454e4fff5af2c36037d17c45a2b0b008).
The final reader was frozen at [`aa021b4`](https://github.com/cona8888/uk-data-mcp-servers/tree/aa021b4e579e035f3b9b9ed58f0a930382797875).
The [reference commit](https://github.com/cona8888/uk-data-mcp-servers/commit/d6db2fc5ce973dfcaca39aefeab03a5aa59fbd06)
records both new groups before either reader ran on their pages. The
runner checks the original PDF and compares identical page bytes across
versions. The dated filenames identify benchmark series. A replay can
finish after its series date.

### First exposure for the final reader

| Selection | [UK supplement](scan-supplement-2026-12-26.json) | [North American comparison](scan-transfer-2026-12-26.json) |
|---|---:|---:|
| Sheets from previously unused files | 122 | 32 |
| Source PDFs | 44 | 12 |
| Sheets with no selectable text | 23 | 16 |
| Readable numbers / revisions | 119 / 98 | 32 / 18 |
| Both reference fields | 97 | 18 |
| As-built or as-constructed wording in context | 22 | 27 |
| Separate stamp or overprint | 3 | 20 |
| Negative controls | 100 | 5 |
| Selected dimensions / sheets / source PDFs | 101 / 17 / 10 | None |

Selection was deliberate. Public transport, planning, drainage,
decommissioning and council documents supplied a mix of issues, scans,
details and status controls. A single visual review identified the
reference readings and checked locations against the printed pages.
No asset owner or second reviewer adjudicated the labels. This exercise
estimates performance on these sheets only.

The UK group includes 36 [National Highways and Highways England plans](scan-review.md#national-highways)
from five files. Two show A46 watercourse details, two cover the A585,
22 cover the A47 and ten cover the M54 to M6 link. The A46 originator
is partly obscured by draft wording. The two sheets and the
[drainage plans](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010065-000121-TR010065_A46%20Newark%20Bypass_2.6%20Engineering%20Plans%20and%20Sections%20Part%205%20-%20Drainage%20Engineering%20Plans.pdf#page=8)
support the transcription. The `related_scheme` subset includes those
two sheets. None of the 36 has an as-built reference. Elsewhere the
UK test contains 25 unticked options, references to other drawings and
instructions to produce records later. Its three separate stamps come
from three files on one drainage scheme. Each carries a qualification.

The North American group uses 24 Canadian and eight US sheets. It tests
transfer to different lettering, office conventions and marks. It
includes archival scans, detached boxed labels, scoped storm sewer
stamps, status notes and revision entries. Keep these scores separate
from UK performance. No imperial-unit conversion is scored.

Checks against earlier manifests compared URLs and file digests. A
separate screen compared the selected pages at a 600 pixel long edge
with 1,061 previously indexed renders and with one another. Visual review
also excluded three [M62 drawings](https://nationalhighways.disclosurelog.co.uk/disclosures/f2af9efa-3198-4b43-85d2-00dd94fbf39b)
reproduced in an audit with the same numbers and issues but different
PDF encodings. A duplicate offshore page was also excluded. Inaccessible
files, non-drawing pages, oversized extracts and records with unnecessary
personal information in the link were omitted before scoring. A different
crop or revision may evade these checks. Eight UK pages share numbers
with earlier drawings, including short identifiers. A further ten are
marked as related schemes. The comparison reports the other 104 separately.

The 101 UK figures comprise 34 thicknesses, 24 widths, 17 diameters,
eight unassigned figures, six clearances, five depths, five spans
and two lengths. Forty-five locations are on the highway plans.
Several values repeat on different details. The score counts locations,
not distinct values. It includes printed headroom and specified layer
thicknesses. All target sheets contain some PDF text, which may be
outside the scanned detail. For the image-only challenge use the
paired TIFF copies.

### Focused UK stamp check

After selecting the two main groups, we looked for more kinds of UK
marking. This [follow-up](scan-stamps-2026-12-26.json) uses the same
frozen reader. The [reference commit](https://github.com/cona8888/uk-data-mcp-servers/commit/e6fbd45b291e68f094d60122c61b457a85fc353d)
predates both runs on those pages. The set deliberately favours
as-built wording. Two previously
seen number and revision pairs were excluded. A comparison against
1,279 indexed 600-pixel renders found no exact image repeats among the
retained pages. That index includes candidate pages as well as test cases.

| Origin | PDFs | Drawings | Wording present | Separate mark |
|---|---:|---:|---:|---:|
| Previously unused files | 10 | 13 | 9 | 1 |
| Unused pages in earlier files | 14 | 29 | 28 | 27 |
| Total | 24 | 42 | 37 | 28 |

The 28 marks come from 13 files. Ten rounded boxes are from two
similar sets of precast details. The other pages with marks comprise
14 with boxes and four with overprints. Separately, two
[Alloa drainage layouts](https://docs.planning.org.uk/20240715/183/SFXPC4EYJIP00/yv4977irle8w1fib.pdf#page=30)
have pale titles on a dark film background. The words are in their
titles, outside the stamp denominator. A further five sheets have no
qualifying status. There are 42 readable numbers, 34 readable revisions
and no dimension targets. One file is scored on title and mark only.
The [raster dimensions](scan-stamps-raster-sizes-2026-12-26.json) allow
the same checks on copies. These results stand alone.

### New A1 structural scans

The first 36 highway sheets had no as-built labels. To include an
image-only test with positive record evidence, we selected
[32 scans](scan-structures-2026-12-26.json) from five previously unused
reports in the [Highways England A1 archive](https://national-infrastructure-consenting.planninginspectorate.gov.uk/projects/TR010031/documents?searchTerm=Structure+Options+Report).
We checked source hashes, URLs and drawing numbers against earlier sets.
None matched. All come from the same scheme as North Dene. The
[reference commit](https://github.com/cona8888/uk-data-mcp-servers/commit/f59c5adb9e27ea5b3496ee91e2926168f2d10d71)
predates both runs. No recognition code changed.

| Source | Pages in the PDF | What is marked |
|---|---|---|
| Allerdene Viaduct | 58–61 | Information drawings with a split number and a revision |
| Allerdene Culvert | 37–39 | Tender drawings without a revision |
| Northside Bridge | 26–28 | Imperial sheets without a revision |
| Longbank Underpass | 34–35 | Tender and preliminary issues with a revision |
| Eighton Lodge | 42–51 and 53–62 | Twenty as-constructed amendments from December 1987 |

The final row contains all 20 positives. Their status is in a revision
table. No separate stamp is scored. All 32 sheets have a readable
number and 26 have a readable revision. Spaces around slashes are
removed. The culvert reference on page 38 keeps the space between
the last two groups. It has one fewer printed hyphen than the others.
The viaduct number follows the ordering used in its detail callouts.

Fifteen dimensions were chosen in advance. They include four lane
widths on page 58 of the viaduct report and 11 figures on pages 42
and 53 of the Eighton Lodge report. These include vertical headroom,
carriageway widths, concrete deck thickness, a surfacing note and two
unassigned figures. The five source reports total about 65 MB.
Keep these results separate from both the 36 plans and the original
National Highways comparison.

### Eleventh reader

The previous candidate was frozen at [`8f47fd8`](https://github.com/cona8888/uk-data-mcp-servers/tree/8f47fd88fcb4def631ffa78815ea288132540ab6).
The [reference commit](https://github.com/cona8888/uk-data-mcp-servers/commit/4c0869d31e20805be5fcaeb6c241f3ad8538a285)
records the [test pages and visual labels](scan-independent-2026-12-25.json)
before its first evaluation. That test motivated further changes to
the scan and stamp reader. The final version's replay of these sheets
is a development result.

Of 85 candidates, six exceeded the extract limit. Both readers received
79 pages. Exclude two maps, two repeated sheets in the same PDF and one
copy of a drawing from the earlier panel. A screen against 985 previous
page renders at a 600 pixel long edge found the cross-file repeat. This
check can miss a cropped, scaled or revised sheet. The 74 eligible
drawings come from 22 previously unused PDFs. Of these drawings, 42
have no selectable text. Eleven are National Highways disclosure sheets.
One is a new revision of an earlier number. A further five sheets lack
a readable reference number. The comparison reports both the 73 without
a known number overlap and the 68 with a confirmed new number.

This group includes 69 readable numbers, 59 complete pairs,
23 positive examples of record wording and 51 negatives. Thirteen of
the 14 separate stamps come from the same issue box series. The 32
printed targets on eight sheets from six PDFs cover 20 diameters,
eight thicknesses, two clearances, one depth and one width. Targets
exclude conditional alternatives and maximum values. A single visual
review supplied the labels. There was no owner adjudication, random
sampling or independent second reviewer.

### Tenth reader

The tenth reader was frozen at [`be0b9d5`](https://github.com/cona8888/uk-data-mcp-servers/tree/be0b9d5ae44f78b3a355306a52feffdfb0bed198).
The [reference commit](https://github.com/cona8888/uk-data-mcp-servers/commit/ee6dad02da89a979319190ac7ff93ecf54a301b7)
locked the [holdback files and labels](scan-holdback-2026-12-25.json) before
running that version. Of 131 candidate pages, three repeated source
material and 28 were context pages such as maps, indexes or reports.
Both readers received the remaining 100 pages. Two further pages
reproduced drawings already in the selection. The scores count the
other 98, drawn from 47 PDFs absent from the preceding sets.

There are 96 readable drawing numbers, 70 complete number and revision
references and 28 positives for record wording. The 70 negatives
include nine sheets marked only as records and three with unselected
options. There are 18 separate stamps in three files. Fourteen come
from one series of viewing copies. The other four have their own
subtotal. Nine pages contain no selectable text. The 55 dimension
targets span 19 sheets from 18 files. They cover 17 widths, 16
thicknesses, 11 diameters, five heights, four lengths and two depths.
All targets were chosen by visual inspection before scoring. This is
a targeted challenge set, with one reviewer and no owner adjudication.

### Earlier samples

The ninth reader was fixed at [`4c7d061`](https://github.com/cona8888/uk-data-mcp-servers/tree/4c7d0615c9e6d5a6f16a931e326a487e17936f43)
before scoring the [mixed public files](scan-field-2026-12-25.json)
and [scan collection](scan-originals-2026-12-25.json).
The [mixed references](https://github.com/cona8888/uk-data-mcp-servers/commit/a43d44804e3fc391ac4b5576bcc1d5871c2b7bfb)
and [scan references](https://github.com/cona8888/uk-data-mcp-servers/commit/065987b0f1e134cf608ea292d9c90e01aee02b84)
were saved before both readers ran. Both used the same checks and document
bytes. Files were selected from public engineering drawings, disclosures,
planning submissions and traffic authorisations. Searches included
as-built issues, sections and historical drawings. This deliberately
increased the frequency of record marks. One visual review supplied the
references. No asset owner adjudicated the readings.

| Selection stage | Mixed public files | Scan collection |
|---|---:|---:|
| Candidate pages | 114 | 41 |
| Over the 3 MiB limit before scoring | 9 | 1 |
| Inputs retained for both readers | 105 | 40 |
| Supporting pages, such as maps or indexes | 14 | 3 |
| Repeated drawings | 2 | 1 |
| Eligible drawings | 89 | 36 |
| New pages from previously used PDFs | 0 | 6 |
| Drawings from previously unused files | 89 | 30 |
| Distinct source files for the last row | 77 | 8 |

Independence is checked by source URL and file digest across all preceding
manifests. Pages with repeated identifiers, standard plates or related
schemes can still resemble earlier drawings. `per-file` takes the first
eligible page in each source in manifest order. `new-number` requires
a known number absent from preceding references. `no-known-overlap`
omits flagged prior files, numbers, standard plates and related schemes.
None guarantees a new designer or independent project. A page is
image-only if PDFium counts zero characters. Selectable text elsewhere
on a sheet need not make the title block readable.

### Corrections after reviewing the source pages

The counts above retain the original labels. Reinspection of the mixed
files uncovered two understated positives. The title area on
[page 25](https://docs.planning.org.uk/20250808/54/T0B5KCKB0C900/spn3b63a38s3fxt7.pdf#page=25)
has an as-built status at (903, 726). A separate box on
[page 72](https://docs.planning.org.uk/20210308/105/QOX77EQHIE200/wdpxqv15803zdlru.pdf#page=72)
has an as-built mark at (912, 650). The later reader found the first
and both missed the second. On the 89 original drawings, the locked
labels give 12 to 13 of 25 positives and zero to one false call.
The separate `field-reviewed` calculation gives 12 to 14 of 27 and
no false calls. Both locate five of six stamps under that reading.
The recheck was prompted by results. It cannot replace a blind test.

The amendment table on the [A417 drawing, page 30](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010056-000505-6.4%20Environmental%20Statement%20Appendix%2013.10%20Drainage%20Report.pdf#page=30)
also shows a record issue and revision Z. The original `blind` reference
omitted them. The [later reference](scan-detail-2026-12-25.json)
records the correction and excludes the repeated drawing from new-page
scores. Both readers missed the wording and revision on that page.

### Development results

The groups below were first scored at different stages. Once
examined they became development material. Treat the later replays as
regression checks. Keep the later UK and North American groups, the stamp
follow-up and the A1 scans separate from these earlier groups. Report
transformed copies separately throughout.

| First reader | Reference group | Eligible drawings |
|---|---|---:|
| [1](https://github.com/cona8888/uk-data-mcp-servers/commit/065b7be6d33b6b9b2e7cb33259e8cb1c89603d12) | [new](scan-holdout-2026-12-24.json) | 54 |
| [2](https://github.com/cona8888/uk-data-mcp-servers/commit/c99dd77d0be2d89dbb29f3cb8700b51d357230be) | [unseen](scan-panel-2026-12-24.json) | 57 |
| [3](https://github.com/cona8888/uk-data-mcp-servers/commit/516113365b258fc1b9d6ff223cfca59b8d80bcf4) | [blind](scan-blind-2026-12-25.json) | 64 |
| [4](https://github.com/cona8888/uk-data-mcp-servers/commit/7d7611c405ba9e7db53e477204bdedabda9112cd) | [confirm](scan-confirm-2026-12-25.json) | 55 |
| [5](https://github.com/cona8888/uk-data-mcp-servers/commit/7839ca4bb56e55b13f041620a0b30f85d65c5cf8) | [fresh](scan-fresh-2026-12-25.json) | 60 |
| [6](https://github.com/cona8888/uk-data-mcp-servers/commit/dd3e58a0e367acb425c2ff8eda86792793cf69a6) | [check](scan-check-2026-12-25.json) | 60 |
| [7](https://github.com/cona8888/uk-data-mcp-servers/commit/c333096155a28ddb21ec138507f05882a03c99f4) | [verify](scan-verify-2026-12-25.json) and [A38 continuation](scan-a38-2026-12-25.json) | 82 and 5 |
| [8](https://github.com/cona8888/uk-data-mcp-servers/commit/a9057742541dcef6e7acc4a5a71c4e3d8d5a88bd) | [release](scan-release-2026-12-25.json) and [detail](scan-detail-2026-12-25.json) | 90 and 26 |
| [9](https://github.com/cona8888/uk-data-mcp-servers/commit/4c7d0615c9e6d5a6f16a931e326a487e17936f43) | [field](scan-field-2026-12-25.json) and [originals](scan-originals-2026-12-25.json) | 89 and 36 |
| [10](https://github.com/cona8888/uk-data-mcp-servers/commit/be0b9d5ae44f78b3a355306a52feffdfb0bed198) | [holdback](scan-holdback-2026-12-25.json) | 98 |
| [11](https://github.com/cona8888/uk-data-mcp-servers/commit/8f47fd88fcb4def631ffa78815ea288132540ab6) | [independent](scan-independent-2026-12-25.json) | 74 |
| [12](https://github.com/cona8888/uk-data-mcp-servers/commit/aa021b4e579e035f3b9b9ed58f0a930382797875) | [supplement](scan-supplement-2026-12-26.json) and [transfer](scan-transfer-2026-12-26.json) | 122 and 32 |

For the release group, four pages were unavailable, three source PDFs
exceeded the 48 MiB retrieval limit and eight page extracts exceeded
3 MiB. For the A38 and detail groups only, the manifests specify which
three oversized extracts used a full-page monochrome copy.

## Image controls

For the four new groups and most earlier series the [runner](../../scripts/check_scan_review.py)
also renders each eligible sheet at a 4,200 pixel long edge. `mono`
uses two levels, `faded` maps ink to 245 on white at 255, and
`degraded` applies 0.65 pixel blur, a 1.5 degree clockwise rotation
and six levels from 230 to 255. Location points move with the page.
[Raster sizes for the new groups](scan-raster-sizes-2026-12-26.json)
and [earlier groups](scan-raster-sizes-2026-12-25.json) allow offline checks
of the transformed references. The old and new readers receive identical
TIFFs without a text layer. Each is a repeat of the same sheet.

The [fictional title example](../../src/uk_data_mcp/assurance/samples/title-layout.pdf)
provides ten image variants, twelve negative or ambiguous status controls
and four simulated photocopies. The copier controls combine tilt, low
contrast and blur with a dark rim, uneven shade, streaks or seeded dust.
These test recovery under known conditions on one layout. The mark is
in a status cell. It is outside the separate stamp test.

### Matched National Highways copies

For a direct test of degradation on the 16 previously used drawings,
we [pinned the visible points](https://github.com/cona8888/uk-data-mcp-servers/commit/0450adb37951c87e594b8127749c599424c6c231)
on the [original sources](public-highways-2026-12-23.json) before
generating the new scores. The native set uses the three TIFFs directly.
The renderer places their original pixels into PDF pages to generate
the same three TIFF treatments as for the other PDFs. The other 13
inputs are the same PDF extracts used for title recognition.

The historical test counts seven known as-built records. For the
[visible-mark check](scan-highways-2026-12-26.json), six sheets carry
explicit wording and ten do not. The A34 drawing ending in `665/AB`
has a suffix and no visible mark. A missing positive on the historical
test becomes a correct abstention on the visual one. Three of the
six explicit marks are separate stamps. The other three use status
fields. The two North Dene sheets use the same 11 annotated figures
as before. The other drawings have no dimension targets.

Two additional subgroups in the JSON show how strongly results depend
on the design of the mark. `highways-contractor` selects 18 stamped
pages from the same disclosure in the earlier blind group.
`highways-swinford` uses the four stamped pages from the same Swinford
release, spread across the earlier fresh and check groups. Neither
subgroup is a fresh test.

## Reviewer-selected areas

The optional [crop reader](https://github.com/cona8888/uk-data-mcp-servers/tree/a7be4cdbe145084cfec570695660159329f43540)
was added after seeing automatic failures. The [boxes and scoring rules](https://github.com/cona8888/uk-data-mcp-servers/tree/324303f541088569116cacac08cc444f7c966a3f)
were fixed before this separate trial. A reviewer saw the originals and
supplied the locations, sizes and orientation. This tests transcription
after a human has already found the right part of the drawing. It cannot
measure automatic discovery, precision on unmarked areas or status validity.

Each of the 127 selected figures, 34 separate marks and 20 historical
amendments is read once on the original and each of the three matched
copies. The script moves points with the tilt. Each MCP request receives
one page, a rectangle and rotation only. It checks the input fingerprint
against the previous automatic test. It never supplies the expected text.
The [diagnostic](../../scripts/check_selected_ocr.py) captures counts for
every crop, including empty results, disagreements and stops. It stores
no recognised text or pixels.

* **Any pass** means at least one alternative contained the target.
  This is an upper bound for a reviewer able to pick the right answer.
  **All three** means all three produced the target. Labels can still differ.
  A **unanimous miss** has three identical nonempty transcriptions that
  all missed the target. Passes use the same OCR engine and source.
* A wording match requires the full words as built or as constructed,
  ignoring case, spacing and hyphenation. A match can omit a qualification.
* A figure requires one recognised number with the target value. Printed
  metres convert to millimetres. The scorer treats an isolated bare number
  as millimetres for this comparison only. It does not require an asset,
  kind, label, unit source or measurement basis. Automatic extraction
  has separate tests that do require the correct kind and location.

```sh
python scripts/check_selected_ocr.py --verify docs/validation/scan-selected-ocr-2026-12-27.json
python scripts/check_selected_ocr.py --out output/selected-trial.json
```

The first command checks coverage, boxes, counts and page fingerprints
offline. The second runs the civil MCP over stdio and requires the local
OCR extra and the public source cache. See the download guidance below
before adding `--fetch`.

## Check stopped calls

The comparison retains the first complete pass, including stops. The
long runs used concurrent local MCP sessions. For a separate diagnostic
we took every page on which extraction or the separate handback check
stopped, including excluded context sheets in the scan series. We
repeated both calls once in a single session per version with the other
benchmark jobs finished. This measures repeatability on that subset
only. A stop alone does not identify its cause.

```sh
python scripts/retry_scan_stops.py --reader before --verify docs/validation/scan-retry-before-2026-12-26.json
python scripts/retry_scan_stops.py --verify docs/validation/scan-retry-twelfth-2026-12-26.json
```

To repeat this diagnostic with the publisher PDFs in the local cache,
use `--out output/new-check.json` instead of `--verify` and its path.
Use the matching reader environment below and run the two versions
sequentially. For each stage, `repeated_stops` counts calls that stopped
twice and `new_stops` counts a stop in the other stage on the second pass.
The diagnostic validates the input fingerprints again.

## Run a fresh extraction

Use an isolated environment. The recorded runs used Windows, Python
3.12.14, MCP 2.3.0, pypdf 7.4.2, pypdfium2 5.16.0, Pillow 12.3.0,
tesserocr 2.13.0, Tesseract 5.5.4 and tessdata-fast-eng 1.0.0.
Native engines, system load and PDF serialization can affect results.

```sh
python -m pip install --only-binary=tesserocr ".[dev,ocr]"
python -m pytest -q tests/test_scan_review.py tests/test_title_block.py tests/test_dimensions.py
python scripts/check_scan_review.py --sets copier --check docs/validation/scan-copier-twelfth-2026-12-25.json
```

Before downloading, check each publisher's access and reuse terms. The
repository does not redistribute the source drawings. `--fetch` retrieves
missing files into ignored `data/raw/` folders. The scripts check byte counts
and hashes and stop on changes. Allow about 44 MB for the National Highways
benchmark, 194 MB for the UK supplement and 226 MB for the North American
comparison. The stamp follow-up uses 257 MB, including sources seen
earlier. Allow 232 MB for the independent group and 199 MB for the holdback. The
earlier mixed files use 407 MB and the scan collection uses 143 MB.
Transformations reuse the same sources. Large replays can take hours.
Omit `--fetch` when repeating with the same cache.

```sh
python scripts/check_public_highways.py --fetch --check docs/validation/public-highways-scan-twelfth-2026-12-25.json
python scripts/check_public_width.py --out output/width-replay.json
python scripts/check_scan_review.py --sets highways --check docs/validation/scan-highways-twelfth-2026-12-26.json
python scripts/check_scan_review.py --sets highways_mono highways_faded highways_degraded --check docs/validation/scan-highways-copies-twelfth-2026-12-26.json
python scripts/check_scan_review.py --fetch --sets supplement --check docs/validation/scan-supplement-twelfth-2026-12-26.json
python scripts/check_scan_review.py --sets supplement_mono supplement_faded supplement_degraded --check docs/validation/scan-supplement-copies-twelfth-2026-12-26.json
python scripts/check_scan_review.py --fetch --sets transfer --check docs/validation/scan-transfer-twelfth-2026-12-26.json
python scripts/check_scan_review.py --sets transfer_mono transfer_faded transfer_degraded --check docs/validation/scan-transfer-copies-twelfth-2026-12-26.json
python scripts/check_scan_review.py --fetch --sets stamps --check docs/validation/scan-stamps-twelfth-2026-12-26.json
python scripts/check_scan_review.py --fetch --sets structures --check docs/validation/scan-structures-twelfth-2026-12-26.json
python scripts/check_scan_review.py --sets structures_mono structures_faded structures_degraded --check docs/validation/scan-structures-copies-twelfth-2026-12-26.json
python scripts/check_scan_review.py --sets stamps_mono stamps_faded stamps_degraded --check docs/validation/scan-stamps-copies-twelfth-2026-12-26.json
python scripts/check_scan_review.py --fetch --sets independent --check docs/validation/scan-independent-twelfth-2026-12-25.json
python scripts/check_scan_review.py --fetch --sets holdback --check docs/validation/scan-holdback-twelfth-2026-12-25.json
python scripts/check_scan_review.py --sets holdback_mono holdback_faded holdback_degraded --check docs/validation/scan-holdback-copies-twelfth-2026-12-25.json
python scripts/check_scan_review.py --fetch --sets field --check docs/validation/scan-field-twelfth-2026-12-25.json
python scripts/check_scan_review.py --fetch --sets originals --check docs/validation/scan-originals-twelfth-2026-12-25.json
python scripts/check_scan_review.py --sets field_mono field_faded field_degraded --check docs/validation/scan-field-copies-twelfth-2026-12-25.json
```

Use `--out` with a new path to investigate any difference. For the
earlier title cases, run `python scripts/check_drawing_recognition.py --fetch`
with `--check docs/validation/drawing-scan-twelfth-2026-12-25.json`.
For other named groups use `python scripts/check_scan_review.py --help`.
The `dene` group uses the National Highways cache.

To run the same scripts against the earlier installation, create a second
environment and install the previous release there. Use the current
checkout for the scripts, examples and reference sets. On Windows
substitute `..\gw-prior\Scripts\python.exe` for `../gw-prior/bin/python`.

```sh
python -m venv ../gw-prior
../gw-prior/bin/python -m pip install --only-binary=tesserocr "uk-data-mcp-servers[ocr] @ git+https://github.com/cona8888/uk-data-mcp-servers.git@ea73a96b454e4fff5af2c36037d17c45a2b0b008"
../gw-prior/bin/python scripts/check_scan_review.py --sets highways --check docs/validation/scan-highways-before-2026-12-26.json
../gw-prior/bin/python scripts/check_scan_review.py --sets highways_mono highways_faded highways_degraded --check docs/validation/scan-highways-copies-before-2026-12-26.json
../gw-prior/bin/python scripts/check_scan_review.py --sets supplement --check docs/validation/scan-supplement-before-2026-12-26.json
../gw-prior/bin/python scripts/check_scan_review.py --sets supplement_mono supplement_faded supplement_degraded --check docs/validation/scan-supplement-copies-before-2026-12-26.json
../gw-prior/bin/python scripts/check_scan_review.py --sets transfer --check docs/validation/scan-transfer-before-2026-12-26.json
../gw-prior/bin/python scripts/check_scan_review.py --sets transfer_mono transfer_faded transfer_degraded --check docs/validation/scan-transfer-copies-before-2026-12-26.json
../gw-prior/bin/python scripts/check_scan_review.py --sets stamps --check docs/validation/scan-stamps-before-2026-12-26.json
../gw-prior/bin/python scripts/check_scan_review.py --sets structures --check docs/validation/scan-structures-before-2026-12-26.json
../gw-prior/bin/python scripts/check_scan_review.py --sets structures_mono structures_faded structures_degraded --check docs/validation/scan-structures-copies-before-2026-12-26.json
../gw-prior/bin/python scripts/check_scan_review.py --sets stamps_mono stamps_faded stamps_degraded --check docs/validation/scan-stamps-copies-before-2026-12-26.json
../gw-prior/bin/python scripts/check_scan_review.py --sets independent --check docs/validation/scan-independent-before-2026-12-25.json
../gw-prior/bin/python scripts/check_scan_review.py --sets holdback --check docs/validation/scan-holdback-before-2026-12-25.json
../gw-prior/bin/python scripts/check_scan_review.py --sets holdback_mono holdback_faded holdback_degraded --check docs/validation/scan-holdback-copies-before-2026-12-25.json
../gw-prior/bin/python scripts/check_scan_review.py --sets field --check docs/validation/scan-field-before-2026-12-25.json
../gw-prior/bin/python scripts/check_scan_review.py --sets originals --check docs/validation/scan-originals-before-2026-12-25.json
```
