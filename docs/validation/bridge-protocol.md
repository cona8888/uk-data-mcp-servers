# Reproducing the bridge drawing checks

For the later National Highways trials and the current reader, use the
[new drawing study protocol](bridge-sheet-protocol.md).

[Findings](bridge-review.md) · [Try Eighton Lodge](../ASSET_ASSURANCE.md#check-a-bridge-report) · [Scoring rules](scan-protocol.md#what-counts)

## Check the results without the drawings

From a checkout of this repository with Python 3.11 or newer, run

```sh
python -m pip install .
python scripts/compare_bridge_microfilm.py
python scripts/compare_bridge_serial.py
python scripts/compare_bridge_interruptions.py --summary
python scripts/compare_bridge_interruptions.py
python scripts/compare_bridge_interruptions.py --host
python scripts/compare_archive_marks.py --plot-retest
python scripts/bridge_results.py --out output/bridge-results.html
```

After installation these commands work offline without Tesseract.
Use `--summary` on the interruptions script for a short table of
the 5,693 paired inputs and the 251 selected repeats. It checks every
saved panel, counting cases by set and sheet. A stop can affect both
calls on a sheet. The totals count it once. The full JSON also includes
`all_inputs` with separate extraction, assurance and warning counts.
The [comparator](../../scripts/compare_bridge_microfilm.py) prints counts. For
example, `1>25/26` means one match before and 25 after, on the same 26
eligible pages. Add `--json` for individual fields, methods, gains,
losses, warnings, unassigned figures and breakdowns.

Open `output/bridge-results.html` in a browser. **Final** shows the latest
paired results. **Previous** shows the first pass on the 46 UK sheets,
**Earlier** the first pass on the 67 UK sheets and **Archive** the first
pass on the 66-sheet test. Final and Archive have image stress tests. Each choice
uses the same pre-study version as its baseline. Select a drawing set and
a source subset. **Show in list** changes only the list, so
the counts keep the same denominators. Expand a row for both readings,
target locations, returned dimensions and the publisher link. Only
publisher and guide links need the internet. The [viewer](../../scripts/bridge_results.py)
shows only input types actually tested. Serial runs have their own entry.
Report controls remain in processing totals. Add `--intermediate` when
building the viewer to inspect the intermediate reader and first trial.

The [microfilm results](bridge-microfilm-2026-12-28.json) bind the latest
reader, the 106 further sheets and their baseline to the [46-sheet
study](bridge-historical-2026-12-28.json). Use `compare_bridge_historical.py`
to check that stage. It includes the [earlier replay](bridge-fallback-2026-12-28.json).
Use `compare_bridge_fallback.py` to check the latter separately. Run
`compare_bridge_current.py` to verify the prior comparison through the archive
reader. Its [results](bridge-current-2026-12-28.json) bind the
archive reader to the reviewed figure lists, grouped records and control
runs. `compare_bridge_release.py` verifies the [first full replay](bridge-release-2026-12-27.json).
Use `compare_bridge_scans.py` to check the intermediate comparison,
`compare_bridge_lines.py` for the optional cross-check and title
corrections, `compare_bridge_extension.py` for the extension and `compare_bridge_update.py`
for the previous automatic version.

The [intermediate summary](bridge-summary-2026-12-27.json) pins the counts, reader
fingerprints and label files. A change record stores changed fields and
the digest of the complete rows before and after applying those changes.
For older sets the first base is the preceding release's `twelfth` receipt.
Apply its `before` changes for the fresh baseline, then `after` to reconstruct
the intermediate results. For newly selected pages the baseline rows are
stored in full. The trial and intermediate changes both start from that
baseline. Apply the separate `automatic` changes to the intermediate
result. Apply the release changes to that first automatic result, or to
the intermediate result where no automatic comparison was run. Apply the
current changes to that full replay. Apply the fallback changes and
then the historical changes to the original inputs only. Apply the
microfilm changes to the latest available result for each input. Copies
use the archive replay as their predecessor. Each new sample starts with its own
fresh baseline. A `serial` change always
starts from the same version’s first pass. Empty
changes mean identical recorded outputs. Each application verifies
both digests and the exact set of input hashes.

Reconstruction checks page identity, case membership, eligibility,
references, mark locations, selected dimensions, mismatch queries and
totals. It cannot verify a visual interpretation. To audit a number, obtain
the source and inspect the relevant cell. These records omit the original
drawings, previews and unrestricted OCR text.

## Which material was unseen

The study uses the release of [26 December](scan-review.md) as its historical
reference. Dates identify a series. A long replay can finish later.
Each reader was fixed before its corresponding trial.

| Stage | Selection and role |
|---|---|
| [Previous reader](https://github.com/cona8888/uk-data-mcp-servers/tree/67caa3066135dd037d33b037360dd5df97cb6a30) | Fresh baseline on the same inputs, including the earlier National Highways tests. |
| [First reader](https://github.com/cona8888/uk-data-mcp-servers/tree/af41a95df09f26be5bd7d0d07a465e4ead1f9cfc) | [First labels](https://github.com/cona8888/uk-data-mcp-servers/commit/5e7fbb9d16b1355980e8b9096866bca8aebcd82b) for 102 pages. The errors informed development. Only the first trial was unseen here. |
| [Intermediate reader](https://github.com/cona8888/uk-data-mcp-servers/tree/21d4b232972a3af03094c731dc225c0622009503) | [Confirmation labels](https://github.com/cona8888/uk-data-mcp-servers/commit/d5466bfecf0ef33ae8708a82294e82142f62e955) for 145 pages. First exposure for this version. Subsequent runs on this set are retests. |
| [Additional archive controls](https://github.com/cona8888/uk-data-mcp-servers/commit/3b254002b67fb2db86f0ee1835b836472f0e9272) | 37 pages from eight files. All involve familiar projects. They are separate from both the main confirmation and the repeat scores. |
| [Additional 24 sheets](https://github.com/cona8888/uk-data-mcp-servers/commit/086d6207f9c8071bd25d633a652257c5945203b4) | Locked before the first field run of the optional cross-check. These informed later line and section rules. |
| [Further 37 sheets](https://github.com/cona8888/uk-data-mcp-servers/commit/ef0baf03e023a6924f49a737799c2f1d4d91d0ac) | Locked before the next cross-check field run. Three date errors informed the standard reader. |
| [First automatic reader](https://github.com/cona8888/uk-data-mcp-servers/tree/4412818bf4859f391fbe0066cbd00ab9c4ec4db0) | [Reserve labels](https://github.com/cona8888/uk-data-mcp-servers/commit/9115e576e28c4701cb57fe47d285a80c67978925) for 30 different sheets, fixed before any reading. |
| [First full replay](https://github.com/cona8888/uk-data-mcp-servers/tree/0fc12985891d2e7094955e575056b43c7696ecdc) | [Holdout labels](https://github.com/cona8888/uk-data-mcp-servers/commit/ffe8a79c6e11546deb076c20e611f7a26c715eb0) for 44 different sheets, fixed before running either reader on them. |
| [Archive reader](https://github.com/cona8888/uk-data-mcp-servers/tree/ad161d8fb6ce3ce57cd9a5cd4de6ba0754f0eb1a) | [66 new sheets](https://github.com/cona8888/uk-data-mcp-servers/commit/82df5a361ca8068959a3ebb19cd70a62761f43ce) and [21 illustration pages](https://github.com/cona8888/uk-data-mcp-servers/commit/439dbb5c1565358b92afc6b58a28b65a7b8cb142). Both selections were locked before their respective tests. |
| [Earlier reader](https://github.com/cona8888/uk-data-mcp-servers/tree/1814e4fab3080ae238d24170e57c4abc7ef9728d) | [67 UK sheets](https://github.com/cona8888/uk-data-mcp-servers/commit/05d0b86959bec698256aff07db010938b6ad02a0) from 12 more files. Labels fixed before processing. |
| [Historic drawings reader](https://github.com/cona8888/uk-data-mcp-servers/tree/32508150fb63035a4252fbdbe073e4c7c48bc1b7) | [46 UK bridge sheets](https://github.com/cona8888/uk-data-mcp-servers/commit/f08aee4d27a25e2d053f929118465806c89a3e42) from five different files. Labels fixed before running either version. |
| [Microfilm reader](https://github.com/cona8888/uk-data-mcp-servers/tree/4ce27e6f24c7f517313db627ae854c059b5b951e) | [74 UK sheets and 32 imperial controls](https://github.com/cona8888/uk-data-mcp-servers/commit/9fa1600c7a7be6f9994ac49513262166b0aee489). Both versions first ran after this selection was fixed. |

The reader fingerprint covers the Python files in `uk_data_mcp.assurance`,
in filename order, with CRLF normalised to LF. It includes the filename,
a zero byte and the SHA-256 digest of each file. The web inspector and CLI
can select a page before extraction. That separate route has its own test.
It did not replace the standard one-page input in either matched run.
The released version also pins the shared `uk_data_mcp.bridge_check`
package with the same method. Both the standard reader and the optional
cross-check use some of this code. The two results are correlated.

### New sample for the microfilm reader

The [locked reference](bridge-film-2026-12-28.json) contains **74 UK
drawings and 32 US controls** from ten public files. All 106 were isolated
as single-page PDFs. None needed a TIFF conversion. All 106 greyscale
renders at 600 pixels on the long edge differ from each other and from
1,963 earlier fingerprints. The 74 UK drawing identifiers differ from the
previous test labels. File and sheet hashes, page numbers, reference
hashes and point locations are in the reference.

| Sample | Sheets | Title pairs | Metric points | What to check |
|---|---:|---:|---:|---|
| [River Coquet](<https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010059-000672-Environmental%20Statement%20Appendix%2011.2%20-%20Ground%20Investigation%20Report%20Part%20A.pdf#page=222>) | 3 | 0 | 4 | Complete identifier including suffix, separate stamp and no current revision |
| [Lower Thames Crossing](<https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010032-001380-2.13%20Structures%20Plans%20Volume%20B%20%28sheets%2012%20to%2079%29.pdf#page=21>) | 43 | 43 | 80 | Minimum headroom in vertical text |
| [M3 junction 9](<https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010055-000258-M3J9_2-7_Structures_Plan.pdf#page=5>) | 8 | 8 | 48 | Heights, section widths, spans and lengths |
| [M5 junction 10](<https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010063-000448-TR010063_2.10_engineering_drawings_and_sections2.pdf#page=9>) | 12 | 12 | 92 | Individual sheet number printed below frame, shared application number and C01 issue |
| [M54 to M6](<https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010054-000759-AS-071%202.10%20P02%20Engineering%20Section%20Drawings%20Small%20Size%202%20of%202.pdf#page=1>) | 4 | 4 | 21 | Split identifier, spans, widths and headroom |
| [A47 Blofield](<https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010040-000594-2-5_Engineering_Drawings.pdf#page=16>) | 2 | 2 | 12 | Envelope, minimum headroom, surfacing and parapet |
| [Buttsbury Bridge](https://www.essexhighways.org/uploads/march%2016%20reports%20cobined.pdf#page=33) | 2 | 2 | 5 | Traffic layout and clearance works. Ignore widths on traffic signs |
| [Charenton](https://dotd.la.gov/media/nqddzlwc/la-37_009130.pdf#page=43), [New Iberia](https://dotd.la.gov/media/ijqephum/la-29_005800.pdf#page=41) and [Abbeville](https://dotd.la.gov/media/ydxfcbvq/vermilion-river-bridge-abbeville-160927a_009460.pdf#page=45) | 32 | 0 | 0 | Withhold metric readings on imperial plans. No eligible stamp. Identifiers outside scope |

* The UK bridge subset comprises 64 sheets, 61 title pairs and 203
  dimension targets, 199 named. The other ten sheets cover five culverts,
  one underpass, two gantries and two traffic layouts. The 74 UK sheets
  together have 262 targets, 258 named. A diagram or a ground level can
  contain a number without being an eligible structural dimension.
* Only four UK sheets have no known project overlap. Of these, two are
  bridge designs from one A47 scheme. Three other files, Coquet, Lower
  Thames and M3, are continuations. The M5 and M54 projects featured in
  different documents in earlier checks. Compare new sheets with new
  projects separately. The 80 headroom labels are clustered in one scheme.
* The three Coquet sheets come from the same archive used for development.
  Page 222 shows the south pier boreholes. Page 232 shows an access cover.
  Page 234 shows river training works and has four selected metric
  callouts. Its suffix is raised. The first two scans include unreliable
  OCR text. Exclude the repeat of page 222 on page 216 and a lower
  resolution copy of a previously used drawing in another appendix.
  The access cover has no explicit general units on this sheet. Only
  page 234 contributes dimensions. Three stamps on one bridge cannot
  show how well the method works for another owner or archive.
* The US controls test false positives on different original plan styles.
  Separate the absence of a positive record mark from the question of
  what was built. A date in an amendment row, a contract reference or a
  handwritten archive index does not answer that question.

### Earlier 46 UK sheets

The [46-sheet sample](bridge-trial-2026-12-28.json) has **46 UK drawings**
with 31 eligible title pairs, 15 positive stamp locations and 138 metric
points, 135 with a named feature. Each is a standard single-page PDF.
The pages have distinct greyscale fingerprints at 600 pixels on the long
edge, including checks against 1,917 earlier fingerprints. The printed
identifiers are also distinct from the earlier test identifiers.
“Unseen” concerns this evaluation. No claim is made about the training
data of OCR models or the uniqueness of the engineering details.

* [River Coquet Bridge](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010059-000672-Environmental%20Statement%20Appendix%2011.2%20-%20Ground%20Investigation%20Report%20Part%20A.pdf#page=217) contributes 15
  scans of one bridge on the A1. The drawings date from 1978–81 and
  include later handwritten changes. Each has an AS CONSTRUCTED stamp
  and an amendment record. The stamp box is the target. An amendment row
  alone earns no stamp credit. Read the complete reference from the
  drawing number cell, including its Z or ZA suffix. There is no separate
  current issue box. Eleven explicit metric details are selected. The
  undimensioned unit convention for the main span chain is left open.
* [A19 Downhill Lane](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010024-000400-TR010024_APP_2-6%282%29_-_En.pdf#page=15) supplies two
  sheets with 26 points. Preserve the parenthesised sheet letters. The
  12 [Lower Thames Crossing sheets](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010032-001380-2.13%20Structures%20Plans%20Volume%20B%20%28sheets%2012%20to%2079%29.pdf#page=23) have 22
  minimum headrooms. All 29 pages in the three English files involve
  previously sampled schemes. The sources, sheets and references are new.
* The other **17 sheets** have no known scheme overlap. Eight
  [River Nairn alternatives](https://www.transport.gov.scot/media/7040/b1557601-str-0101-to-0302-structures-river-nairn-bridge.pdf#page=1)
  repeat an assumed 2.5 m clearance. Do not assign millimetres to
  unlabelled spans. The nine [Birnam to Tay drawings](https://www.transport.gov.scot/media/it2jhun2/view-a9-dualling-pass-of-birnam-to-tay-crossing-dmrb-stage-3-scheme-assessment-report-volume-2-drawings-chapter-4.pdf#page=22)
  supply 71 points. Distinguish approximate square and skew dimensions,
  headroom, and the existing and proposed carriageways.

There was one review of the drawings. The comparisons are descriptive.
The drawings were selected for legibility challenges and coverage of
relevant detail. Multiple outputs share a drawing and many drawings share
a title layout. These counts cannot support a national error rate.

### Earlier 67 sheets

The [preceding UK selection](bridge-late-2026-12-28.json) was fixed
before testing reader 1814e4f. Its 67 greyscale page fingerprints are distinct
from each other and from 1,850 earlier fingerprints. Different sheets
can reuse the same design. The labels and visual checks come from one
reviewer. There was no independent second annotation.

* **50 bridge sheets** have 40 eligible title pairs and 97 selected
  dimension points, 90 with a named feature. Of these sheets, 39 come
  from projects with no known overlap, with 29 pairs and 40 points.
  Keep that group separate from new sheets on familiar schemes.
* **12 image-only sheets** include 10 [Station Way drawings](https://www.essexhighways.org/uploads/downloads/Station%20Way%20Bridge%20Assessment%20report%20May%202025%20-%20Redacted.pdf#page=201).
  The eight 1936 drawings use imperial units. They test identifiers and
  false readings, with no selected metric dimensions. The two repairs
  show as-built entries in revision history. Only one dimension is
  sufficiently clear to score. The two [A607 options](https://www.lincolnshire.gov.uk/downloads/file/9298/options-for-a607-overbridge---dual-carriageway-option#page=11)
  supply the other 20 points. These are text outlines on CAD drawings.
  For compatibility the locked input still flags them as image-only.
  The summary separates them from the ten paper scans. Keep skew and square spans distinct
  and retain the minimum qualification on headroom.
* **Ten Pyle sheets** have defective PDF text encoding. Pages 20 and
  24 of the [bridge statement](https://www.bridgend.gov.uk/media/515cafz4/sd182-position-statement-pedestrian-and-cycle-bridge.pdf#page=20)
  exceeded the 3 MiB limit when isolated. Both readers received the same
  pinned monochrome TIFFs for those pages. Count these separately from
  the 65 direct PDFs. On the [Elland drawing](https://www.calderdale.gov.uk/docs/elland-cpo/access-package/bridge-making-plan.pdf)
  only the explicitly unit-labelled clearances are selected. Do not
  convert uncertain span figures by inference.
* **17 drainage sheets** come from a familiar [A83 scheme](https://www.transport.gov.scot/media/ylxm2dtc/a83aab-awj-gen-mts_gen-rp-zz-000005_c01.pdf#page=50).
  The selected diameter and length on each sheet add 34 points.
  Keep them outside the bridge scores.

### Archive reader’s unseen sheets

The [new selection](bridge-proof-2026-12-28.json) contains 66 pages
from 21 PDFs. Their 600-pixel greyscale fingerprints differ from each
other and the 1,763 earlier fingerprints. Two candidate sheets from
North Dene and the second Hazlegrove sheet were repeats and were left
out. The Otley sheets use short local numbers that recur on unrelated
contracts. These do not establish that two drawings are the same.

* **57 UK bridge sheets** include 28 from projects with no known overlap.
  The 48 eligible drawing number and issue pairs include 27 in that subset.
  Score the four TfL and five Illinois status controls separately.
* **268 selected points** include 250 named features and 18 unassigned
  positions. The 28 sheets from other projects have 86 points, including
  80 named features. Thirteen A428 sheets supply 136 of the 268 points.
  A single Winterstoke sheet depends on units in a companion drawing.
  Neither version received that companion in the same request.
* **Six bridge scans** include five with other text in the document.
  Only four selected points belong to this group. The three sheets
  without any text layer include two outlined CAD drawings. The viewer’s
  scan filter distinguishes these from identified scans. Filters overlap.
* The isolated Cherwell page exceeded 3 MiB. Both readers received a
  pinned monochrome TIFF as their sole input for this sheet. The second
  monochrome test uses the remaining 65 pages. Preserve the first pass
  and the separate quality test.

### Additional technical figures

The [dimension-only comparison](bridge-figures-2026-12-28.json) has
21 more distinct pages. Their fingerprints differ from the 1,829 above.
Keep all three groups outside drawing and title scores.

* Fourteen scanned pages from technical publications have 45 selected
  points. Examples include the [Adur and Marlow–Bisham sections](https://www.trl.co.uk/uploads/trl/documents/LR783.pdf#page=14),
  [arch reinforcement](https://www.trl.co.uk/uploads/trl/documents/TRL204.pdf#page=36),
  Portrack and Float viaducts and a mixed-unit Kingston section.
  Seven of the 14 pages have no selected metric point. Inspect any
  output on these controls. A bare number alone cannot establish a unit.
* Five image-only Forth SW3 inspection pages have 24 points. Similar
  component sketches were used during development. Show this correlated
  series separately.
* Two digital River Tame pages have nine points. They are comparison
  material for technical figures.

### Earlier 44-page selection

The [holdout](bridge-holdout-2026-12-27.json) includes 36 UK bridge
sheets from 20 PDFs, four TfL control drawings from another report and
four Illinois controls from a single contract. The 44 greyscale page
fingerprints at a 600-pixel long edge were distinct from one another
and the earlier 1,719. We compared the UK numbers with previous references.
Two pages have no reference number. Twenty-two source files include
one previously sampled TfL report, with different pages this time.

* **17 bridge sheets** have no known project overlap. They include
  Morpeth bypass, the River Witham, Hazlegrove, Sheriffhall, the A83,
  Steppingstone and Colne. Eight A428 and 11 Forth sheets concern
  familiar projects. The Forth sketches include correlated details.
* **13 bridge sheets** have no text layer. Three more have embedded
  scanned material on a page with other text, giving a wider 16-sheet
  scan group. These groups overlap. Neither is a sample of every scan type.
* **117 callouts** were selected before testing. Of these, 79 have named
  features and 38 were left unassigned. No lengths were taken from a
  scale bar. The Morpeth carriageway label on page 9 reads 7800m and is
  excluded. No assumed conversion is scored.
* **Eight status controls** use two repeated conventions. The four UK
  examples contain title status wording, and the four US examples have
  an information-only as-built notice. No positive is expected on any
  of the 36 bridge sheets. Report these three groups separately.
* Both versions receive each isolated PDF page, then the same pinned
  monochrome conversion. There are 44 distinct pages and 88 inputs per
  reader. Counts from each format remain separate.

### Earlier automatic selection

The [reserve set](bridge-reserve-2026-12-27.json) includes 20 UK sheets
and ten US controls. All 20 UK numbers differ from the earlier references.
Four North Dene sheets, four Warrington options and four Foveran sheets
come from familiar projects. Foveran uses a previously sampled report.
Four further bridge sheets and four Kishorn marine abutment drawings
cover five different projects. Report these eight separately. The four
UK positive status labels are printed on one culvert series.

There are 66 preselected UK dimension points. Twenty-four have no assigned
feature. Short US sheet numbers can recur in other contracts. Do not pool
these controls with UK titles. Eleven stamp locations appear across nine
US sheets. One further sheet has wording in a revision row only.

All 30 thumbnails differed from the 1,689 earlier available greyscale
fingerprints at a 600-pixel long edge. This screens for exact duplicates
only. One Guardbridge sheet exceeded the 3 MiB limit after isolation.
Both readers received the same pinned 4,200-pixel monochrome TIFF.
The reserve records both the oversized PDF page hash and the TIFF hash.
The second test repeats the other 29 sheets in monochrome. It excludes
Guardbridge to avoid counting the conversion twice.

The same reviewer selected and checked the printed targets. Repeated
callouts and similar drawings are clustered. Results describe these
choices, with no independent adjudication and no random sampling from an
owner's assets.

### Intermediate confirmation

The [selection](bridge-confirmation-2026-12-27.json) gives publisher links,
PDF page numbers including covers, file and sheet hashes, reference hashes,
points and exclusions. The sample deliberately includes bridge details,
sections and scanned plans. The reference review used the original sheets.
There was no independent adjudication.

* **104 UK drawings** from 12 source PDFs have no known number overlap.
  There are 102 eligible title pairs and 134 selected dimensions on 46
  sheets from nine files. A reference can be missing on a cropped original.
* **Four UK sheets** carry earlier identifiers in other files. Keep A12 pages
  20–21 and A57 pages 9–10 in `known_uk_numbers`. They contribute six more
  selected figures, outside the 134. Individual scheme totals include them.
* **34 US sheets** are a separate historical test. Twenty-five boxed marks
  repeat in one Louisiana contract. The reference uses the last upper-right
  sheet number after any strike-through. Short sheet numbers can recur
  across contracts. Eight further sheets test withholding on faint imperial
  details. None contributes UK status or metric credit.
* **Three report pages** include reproduced details and context. Retain
  them in processing totals and exclude them from drawing scores.

The 66 new UK pages from highway schemes are from familiar projects.
The other 38 include 31 rail plans from one corridor. For a second view
of concentration, take only the first eligible page in each file for the
title pair and, separately, all points on its first dimension-bearing page.
The page is selected by PDF order, independent of reader performance.
Fifty of the 104 UK pages have no PDF text. A text layer elsewhere on a
page does not prove that its title block is searchable. `correct_methods`
and `figure_methods` count the evidence actually used.

### Other pages

The [first trial](bridge-challenge-2026-12-27.json) includes 73 UK sheets
from 13 previously unused files, 11 additional Smithy Lane sheets from an
earlier file, 16 US sheets and two maps. The 106 selected UK dimensions
come from 41 pages in five files. Keep the original trial separate from
the later development retest. The locked revision for `tr059@33` conflicts
with the visible cell. The main result retains it. `without_disputed_page`
drops the entire sheet as a sensitivity check.

The [archive check](bridge-archive-2026-12-27.json) adds 14 Forth Road
Bridge drawings from three files and three report extracts. Four drawings
warn that original records are **not as built**. It also adds 13 A1
sheets from two earlier files, including 12 imperial sheets, and seven
Scottish records from two familiar sources. The motorway kerb detail on
`s5-a2@6` repeats an identifier previously tested as a scan. The
`next_scotland_new_ids` subset excludes it. Neither the warning nor
the surrounding report is a positive status label.

We checked source hashes, URLs and earlier page selections and compared
available identifiers against earlier reference sets. We also screened
the new pages against available 600-pixel greyscale renders. These
checks can miss altered, cropped and reissued drawings. The [earlier
selection notes](scan-protocol.md#how-the-sheets-were-selected) still
apply to the repeated drawings.

## Scoring and limits

The [existing field and location rules](scan-protocol.md#what-counts)
still apply. Missing and stopped readings stay in their denominators.
A correct pair requires both fields on one sheet. If one field is wrong
and the other missing, the pair is scored wrong but is excluded from the
count of complete pairs. A positive needs visible wording in context.
The earlier owner test also counts one external record with an AB suffix.
Keep its 6/7 separate from the 6/6 test of visible wording on the same
16 drawings. A status hint earns no status credit.

For a dimension, one nearby reading must match the exact millimetre value
and the selected kind. The reference point must be inside the reported box
with three thousandths of the sheet allowed on each side. A single hit is
consumed once. The image transformations rotate targets with the ink.

* `labelled_correct` counts matches with a named feature. A reference
  explicitly marked `unassigned` can score in the total but never here.
* `unique_nearby` counts values with no other reading near the point and no
  shared box across points. It separates a missing feature label, a different
  label, a wrong number, an ambiguous match and an absent reading.
  `no_margin` repeats the unique-box check without position tolerance.
* `history_located` needs a review hint covering the amendment. The check
  requires the warning and a valid box. `history_as_status` is separate.
* The [visual review](bridge-figure-review-2026-12-27.json) covers readings
  from both versions on the drawing sets in the viewer, including outputs
  outside the selected points. One earlier title-only case omits dimensions.
  Matching source and ordered reading hashes allow reuse of an earlier
  review only for the same input and output. A change in value, location,
  kind or unit basis needs another check. Each recorded exception names a
  zero-based reading index. Visual support for a bare number does not
  identify the asset feature or verify the distance on site.

The three image stresses use the [same procedure](scan-protocol.md#image-controls).
Render the full sheet at a 4,200-pixel long edge. Make a monochrome copy,
a faint copy (245 on 255), and a copy blurred at 0.65 pixels, tilted 1.5°
clockwise with expanded bounds and quantised to six grey levels from
230 to 255. TIFFs have no PDF text. These are repeated measures.

The MCP reads one sheet and separately receives it in place of an issued
drawing in a fictional work package. A successful challenge requires a
mismatch query, no proposed register change and no technical acceptance.
A stopped worker can affect one or both calls. Count affected inputs once.
Treat partial returns, time limits, rejected PDFs and unreadable fields
separately. The 43 owner inputs also test other attachment roles.

An OCR deadline can interrupt a scan after a review-only amendment box
has been stored. In that case the specific revision warning can be
missing. Retain the hint location only if it covers the locked revision
point, the status is unresolved, there is no positive mark and both
the general stamp warning and the time limit are present on a partial
result. The comparator reports these as `history_generic_warning` and
the viewer flags them. No such pointer earns as-built status credit.

The [88-input diagnostic](bridge-stops-2026-12-27.json) uses every case
with either call stopped on the earlier published first pass. Run this
alone for each reader. It does not repair the first pass or replace an
outcome in the wider 3,937-input comparison. The [previous serial
diagnostic](scan-retry-twelfth-2026-12-26.json) is historical context only.

## Run the tools again

Use the current checkout for the scripts and labels, with a separate
environment per installed reader. The study used Windows, Python 3.12.14,
MCP 2.3.0, pypdf 7.4.2, pypdfium2 5.16.0, Pillow 12.3.0, tesserocr 2.13.0,
Tesseract 5.5.4 and tessdata-fast-eng 1.0.0. The [runner](../../scripts/run_bridge_benchmark.py)
checks the English model and reader fingerprint. Native engines, PDF
serialization, resource limits and background load can change results.

Start with just the 43 owner inputs, width controls and 11 selected pages.
Use an isolated environment with these commands from the project root.

```sh
python -m pip install --only-binary=tesserocr ".[ocr]"
python scripts/run_bridge_benchmark.py --out output/check-owner --list
python scripts/run_bridge_benchmark.py --out output/check-owner --fetch
```

The owner sources total about 42 MiB. The main confirmation needs about
220 MiB. The 67-sheet test needs about 178 MiB and the 46 need about
132 MiB. The 106 need about 163 MiB before reuse. Allow several GiB for a
full replay, including repeated files in different study directories. Publisher rights
still apply. `--fetch` downloads missing public documents into ignored
`data/raw` directories. Omit it for cache-only operation. Each file has
a byte count and digest. Investigate a change before testing a new
edition. No user drawings are needed.

Use `--suites film28` for the new 106 sheets, `--suites trial27` for
the earlier 46 and `--suites late` for the earlier 67. For the full
microfilm comparison, including owner tests and artificial copies, use
`--suites final` and repeat the low-load tests separately with
`--suites serial`. These two suites need different output directories.
Use `--suites proof` for the archive reader’s 66 first
inputs and 65 copies. For technical figures use `--suites figures`.
The earlier `--suites holdout` runs 44 originals and 44 copies. The earlier `--suites reserve` runs 30 first
inputs and 29 copies. Use `--suites structures` for the 32 A1 originals
and three image stresses, `--suites confirmation` for the 145 confirmation
pages or `--suites archive` for the extra archive check. `lines` and
`extension` select the additional 24 and 37 sheets. `copies` adds their
monochrome variants and the trial, confirmation and archive image tests.
`--resume` skips existing files. Use a new directory per experiment.

The baseline, first full replay, archive reader and microfilm reader
include all 3,937 historical inputs. The two intervening readers
repeated 750 first inputs plus 67, then 817 plus 46. The microfilm
reader repeats those 863 and adds 106. The separate diagnostic
rechecks the same 88 historical failures on every reader.
These 3,937 inputs cover 1,240 originals and 899 pages in each of three stresses. The
four copier checks, 202 earlier title checks, 43 owner inputs, new
selections and lower-load diagnostics have separate denominators.
Counts from overlapping panels must never be summed as independent
drawings. The first automatic version covered only selected sets.

### Full paired replay

Allow several days on one computer. The recorded first passes used
concurrent batches, each with its own stdio server and one request at
a time. For a lower-load reproduction the runner works sequentially.
Do not run other benchmark jobs during the serial diagnostics.

The test host restarted while 15 groups were still being processed.
The [surviving log](bridge-host-interruption-2026-12-28.json) gives
671 printed grades from 1,211 planned inputs. Thirteen groups belonged
to the revised reader and two to development versions. These logs
have no extraction status, dimension records or complete warnings.
The first completed runs include all 15 groups restarted in full,
using up to seven concurrent jobs. The finished groups were retained.
The 106-sheet test had already completed on both readers. Run the
interruption comparison with `--host` to check saved grades against the
corresponding completed groups. This diagnostic depends on the saved
log and original receipts. It is separate from the paired stop checks.

A subsequent client update interrupted one **development** diagnostic
after 42 of 88 inputs had printed grades. The other completed jobs were
retained. All 42 [partial grades](bridge-diagnostic-interruption-2026-12-29.json)
matched the [completed 88-input repeat](bridge-release-2026-12-27.json).
The earlier and final reader runs were separate. The two interruptions
are excluded from worker failure counts.

Use the current environment from the short example and make eight more
environments. These examples use POSIX executable paths. On Windows
use `..\gw-before\Scripts\python.exe` and `..\gw-trial\Scripts\python.exe`.

```sh
python -m venv ../gw-before
python -m venv ../gw-trial
python -m venv ../gw-mid
python -m venv ../gw-auto
python -m venv ../gw-full
python -m venv ../gw-archive
python -m venv ../gw-earlier
python -m venv ../gw-historical
../gw-before/bin/python -m pip install --only-binary=tesserocr "uk-data-mcp-servers[ocr] @ git+https://github.com/cona8888/uk-data-mcp-servers.git@67caa3066135dd037d33b037360dd5df97cb6a30"
../gw-trial/bin/python -m pip install --only-binary=tesserocr "uk-data-mcp-servers[ocr] @ git+https://github.com/cona8888/uk-data-mcp-servers.git@af41a95df09f26be5bd7d0d07a465e4ead1f9cfc"
../gw-mid/bin/python -m pip install --only-binary=tesserocr "uk-data-mcp-servers[ocr] @ git+https://github.com/cona8888/uk-data-mcp-servers.git@21d4b232972a3af03094c731dc225c0622009503"
../gw-auto/bin/python -m pip install --only-binary=tesserocr "uk-data-mcp-servers[ocr] @ git+https://github.com/cona8888/uk-data-mcp-servers.git@4412818bf4859f391fbe0066cbd00ab9c4ec4db0"
../gw-full/bin/python -m pip install --only-binary=tesserocr "uk-data-mcp-servers[ocr] @ git+https://github.com/cona8888/uk-data-mcp-servers.git@0fc12985891d2e7094955e575056b43c7696ecdc"
../gw-archive/bin/python -m pip install --only-binary=tesserocr "uk-data-mcp-servers[ocr] @ git+https://github.com/cona8888/uk-data-mcp-servers.git@ad161d8fb6ce3ce57cd9a5cd4de6ba0754f0eb1a"
../gw-earlier/bin/python -m pip install --only-binary=tesserocr "uk-data-mcp-servers[ocr] @ git+https://github.com/cona8888/uk-data-mcp-servers.git@1814e4fab3080ae238d24170e57c4abc7ef9728d"
../gw-historical/bin/python -m pip install --only-binary=tesserocr "uk-data-mcp-servers[ocr] @ git+https://github.com/cona8888/uk-data-mcp-servers.git@32508150fb63035a4252fbdbe073e4c7c48bc1b7"
../gw-before/bin/python scripts/run_bridge_benchmark.py --suites all --fetch --out output/run
../gw-trial/bin/python scripts/run_bridge_benchmark.py --suites all --fetch --out output/run
../gw-mid/bin/python scripts/run_bridge_benchmark.py --suites all --fetch --out output/run
../gw-auto/bin/python scripts/run_bridge_benchmark.py --suites all --fetch --out output/automatic
../gw-full/bin/python scripts/run_bridge_benchmark.py --suites all --fetch --out output/release
../gw-archive/bin/python scripts/run_bridge_benchmark.py --suites all --fetch --out output/current
../gw-earlier/bin/python scripts/run_bridge_benchmark.py --suites final --fetch --out output/earlier
../gw-earlier/bin/python scripts/run_bridge_benchmark.py --suites serial --out output/serial-earlier
../gw-historical/bin/python scripts/run_bridge_benchmark.py --suites final --fetch --out output/historical
../gw-historical/bin/python scripts/run_bridge_benchmark.py --suites serial --out output/serial-historical
python scripts/run_bridge_benchmark.py --suites final --fetch --out output/final
python scripts/run_bridge_benchmark.py --suites serial --out output/serial-final
python scripts/compare_bridge_scans.py --runs output/run --save output/check
python scripts/bridge_results.py --intermediate --source output/check --out output/recheck.html
```

The first reader runs only the first trial and its copies. A fresh
comparison does not silently reuse the
published visual review. To verify a separate review of the new run,
supply `--audit path/to/review.json` with `--runs` and a new `--save`
directory. The comparator rejects changed readings and missing reviews.

### Additional checks and visual review

All commands below use the scripts from the latest checkout. Keep source
PDFs in the same ignored cache. Run the ordinary 24-sheet comparison again
without other recognition jobs in each of the before and intermediate
environments with `--suites lines --out output/serial-lines`. Use this
separate directory for each reader's lower-load checks. The two sets of
label checks may run separately.

```sh
../gw-auto/bin/python scripts/run_bridge_benchmark.py --suites owner --out output/serial
../gw-auto/bin/python scripts/check_bridge_update.py structures highways lines --out output/serial
../gw-auto/bin/python scripts/review_bridge_labels.py --out output/automatic/labels.json
../gw-auto/bin/python scripts/review_bridge_labels.py --copies --out output/automatic/labels_copies.json
../gw-full/bin/python scripts/run_bridge_benchmark.py --suites owner --out output/serial-release
../gw-full/bin/python scripts/check_bridge_update.py --release structures highways lines --out output/serial-release
../gw-full/bin/python scripts/review_bridge_labels.py --out output/release/labels.json
../gw-full/bin/python scripts/review_bridge_labels.py --copies --out output/release/labels_copies.json
../gw-archive/bin/python scripts/run_bridge_benchmark.py --suites owner --out output/serial-current
../gw-archive/bin/python scripts/check_bridge_update.py --current structures highways lines --out output/serial-current
../gw-archive/bin/python scripts/review_bridge_labels.py --out output/current/labels.json
../gw-archive/bin/python scripts/review_bridge_labels.py --copies --out output/current/labels_copies.json
```

The [transcription review](bridge-label-review-2026-12-27.json) corrects
one issue cell and an extra zero in the project prefix on eleven pages.
Keep the original reference scores. To measure sensitivity, extract the
affected title fields again, recording only their digests. Re-score only
if the original verdict is reproduced. Use the two label commands above
in the other three environments, with outputs
`output/run/labels-SIDE.json` and `output/run/labels_copies-SIDE.json`.
Replace SIDE with `before`, `trial` or `after` for the intermediate reader.

Use a separate environment for each earlier optional pass. Install as
above, substituting the commit listed here. The command is
`python scripts/check_bridge_lines.py CASE --out DIRECTORY/CASE-extra.json`.
The two later versions also check the disputed Kingsway digit on a
monochrome copy. This targeted case is outside all headline scores.

| Code and directory | CASE values |
|---|---|
| [Initial](https://github.com/cona8888/uk-data-mcp-servers/tree/1f712149297de1504a73bd41f423763fe9f5fd7c) in `output/first` | `structures`, `highways`, `images`, `archive` |
| [First field run](https://github.com/cona8888/uk-data-mcp-servers/tree/a4139ff39e7d40cd633ad736545c4da6fe71ef9e) in `output/cross` | The previous four, `lines`, `lines_mono`, `extension`, `extension_mono`, `digit` |
| [Extra pass](https://github.com/cona8888/uk-data-mcp-servers/tree/de7538764b1a6bff3b943cc73c7e213e91f57ab9) in `output/further` | All nine |

Copy the four ordinary `extension*-before.json` and
`extension*-after.json` results from `output/run` to `output/further`.
Each optional reading is a lead only. Compare one-to-one overlapping
locations on the same sheet. Count equal values at the same point
separately from automatic matches with the required feature. Manual
suggestions earn no automatic credit. An extra pass can miss a figure
that the ordinary reader returned.

For a full local publication, visually review every returned reading
against the corresponding image and unit evidence. Use the structures
in the published [main review](bridge-figure-review-2026-12-27.json),
`review` in [lines](bridge-lines-2026-12-27.json),
[further results](bridge-further-results-2026-12-27.json) and
[automatic](bridge-automatic-2026-12-27.json), the
[full replay review](bridge-final-review-2026-12-27.json) and the
[archive review](bridge-current-review-2026-12-28.json), followed by the
[earlier review](bridge-fallback-review-2026-12-28.json) and
[historical review](bridge-historical-review-2026-12-28.json). The latest
[review](bridge-microfilm-review-2026-12-28.json) uses the same format.
Each review binds the
map of sheet keys to input hashes, then the ordered readings on each page
to a count, a digest and an exception map. A code of `number`, `unit`,
`kind`, `location` or `unclear` marks an exception. Omit a page only
when it returned no readings. Empty exception maps mean all readings
were checked. Do not generate empty reviews from the return data.
Use a fresh save directory, starting with the intermediate results
including their own visual review.

```sh
python scripts/compare_bridge_scans.py --runs output/run --audit output/main-review.json --save output/evidence
python scripts/compare_bridge_lines.py --source output/evidence --runs output/run --initial output/first --cross output/cross --solo output/serial-lines --audit output/lines-review.json --save output/evidence
python scripts/compare_bridge_extension.py --source output/evidence --earlier output/cross --current output/further --audit output/further-review.json --save output/evidence
python scripts/compare_bridge_update.py --source output/evidence --runs output/automatic --old output/run/before --middle output/run/after --solo output/serial --audit output/automatic-review.json --save output/evidence
python scripts/compare_bridge_release.py --source output/evidence --runs output/release --old output/run/before --solo output/serial-release --audit output/release-review.json --save output/evidence
python scripts/compare_bridge_current.py --source output/evidence --runs output/current --old output/run/before --solo output/serial-current --audit output/current-review.json --save output/evidence
python scripts/compare_bridge_fallback.py --source output/evidence --runs output/earlier --old output/run/before --solo output/serial-earlier --audit output/earlier-review.json --save output/evidence
python scripts/compare_bridge_historical.py --source output/evidence --runs output/historical --old output/run/before --solo output/serial-historical --audit output/historical-review.json --save output/evidence
python scripts/compare_bridge_microfilm.py --source output/evidence --runs output/final --old output/run/before --solo output/serial-final --audit output/final-review.json --save output/evidence
```

### Separate checks with one request at a time

Stop the concurrent test jobs first. Keep the original time limits. The
[serial comparison](bridge-serial-2026-12-28.json) reuses the previously
recorded one-at-a-time results for the 24 line drawings, and for the
latest reader on the 32 A1 sheets and 16 National Highways sheets. Run
the missing pairs plus the two latest trials as follows. Use
`--standard` on the first two commands to disable the optional second pass.

```sh
../gw-before/bin/python scripts/check_bridge_lines.py structures --standard --out output/quiet/before/structures.json
../gw-before/bin/python scripts/check_bridge_lines.py highways --standard --out output/quiet/before/highways.json
../gw-before/bin/python scripts/check_bridge_reserve.py trial27 --out output/quiet/before
../gw-historical/bin/python scripts/check_bridge_reserve.py trial27 --out output/quiet/historical
python scripts/check_bridge_reserve.py trial27 --out output/quiet/microfilm
../gw-before/bin/python scripts/check_bridge_reserve.py film28 --out output/quiet/before
python scripts/check_bridge_reserve.py film28 --out output/quiet/microfilm
```

Review the returned readings on each sheet as above. Key the extra
reviews by case and reader, e.g. `structures-before` and
`film28-microfilm`. Reuse a decision only when both the input bytes and
the complete reading, including its location, match. The saved
`records` in the serial comparison contain the seven reviews.

The [additional interruption check](bridge-additional-stops-2026-12-28.json)
selects any remaining inputs where extraction stopped or the assurance
call failed to return queries on **either** first run. It excludes the
88 previously selected cases and the complete serial panels. Run the
same selection in both environments. This is a diagnostic of processing
failures. Do not use it as an estimate of recognition on new material.

The output also includes `interrupted`. It pairs every first-run stop
with the two one-at-a-time repeats, counting an input once even if both
calls failed. Use the earlier 88-input repeat first where it overlaps a
complete drawing panel, then the full panels and then the additional
selection. Six A1 inputs belong to both repeat sets. `published` covers
the earlier 3,937 inputs. `extension` covers the additional trials.
The four separately counted copier controls are outside both groups.

```sh
python scripts/compare_bridge_serial.py --source output/evidence --runs output/quiet --audit output/serial-review.json --save output/evidence
../gw-before/bin/python scripts/compare_bridge_interruptions.py --source output/evidence --out output/additional/before.json
python scripts/compare_bridge_interruptions.py --source output/evidence --out output/additional/microfilm.json
python scripts/compare_bridge_interruptions.py --source output/evidence --runs output/additional --save output/evidence
python scripts/bridge_results.py --source output/evidence --out output/current.html
```

The published viewer reports the first runs and separates lower-load
diagnostics. Production files should be reviewed under the owner's own
arrangements with the original drawings and a second reviewer.

## Additional archive checks

[Worked examples](../ASSET_ASSURANCE.md#archive-marks) ·
[Saved comparisons](bridge-small-drawings-2026-12-28.json) ·
[Offline verification](../../scripts/compare_archive_marks.py)

The archive check is an **optional, separate search** for places to look.
It cannot fill a field in the main reader, change a query or supply a
measurement for export. Keep the two sets of results separate.

Six additional selections use different working sheets from the main
study. Two share a viaduct report. Each selection was fixed before
testing either version of the standard reader on those pages.

| Selection | Origin and limits |
|---|---|
| [Eight pages](bridge-insets-2026-12-28.json) | Six UK reports. Two sideways Highways Agency inspection drawings, two Warwickshire illustrations, Lydbrook, an Ely to Littleport concept and two Connel sheets. All nine selected dimensions come from Ely. Figures without adequate unit evidence at Lydbrook were left ungraded. |
| [Railway and survey pages](bridge-rail-2026-12-28.json) | Seven Cairngorm viaduct diagrams with 44 selected figures, plus 12 historical plans from four National Highways records. These sheets informed development of the sideways search. |
| [Further survey drawings](bridge-rail-figures-2026-12-28.json) | The other 22 pages of the 30-figure sequence after excluding the seven above and development page 244. The 292 points cover selected three-digit figures, horizontal after rotation. Page selection [followed](https://github.com/cona8888/uk-data-mcp-servers/commit/af25d5a26e94c79e709a23abf17393ac5ea2925b) the [first sideways reader](https://github.com/cona8888/uk-data-mcp-servers/tree/0f2d227288a070631e8da9aff9abd13fc31fe142). These were new pages with familiar typography and details. |
| [Record checks](bridge-records-2026-12-28.json) | [Selected](https://github.com/cona8888/uk-data-mcp-servers/commit/e2ba46bd241f21cb6138cfce5002805daf26805f) after the first sideways reader. Fourteen UK illustrations from Aberdeenshire, Grimsby and York. New Zealand controls include seven imperial sheets, one second copy, two metric sheets and 12 versions of one annotated plan. See the [first results](bridge-record-check-2026-12-28.json). |
| [Further drawings](bridge-addendum-2026-12-28.json) | [Selected](https://github.com/cona8888/uk-data-mcp-servers/commit/8e55fb991a670dfcc6787c4cda551b686c338d1f) after the [closer reading change](https://github.com/cona8888/uk-data-mcp-servers/tree/8834eab4f735c6a7a40e54b57f0053edae0e1640). Eight Forth Road Bridge sheets, three A83 options, ten historical plans, a Cardiff bascule bridge detail, a Cairngorm engineering illustration and five New Zealand pages. Six plans come from three previously used PDFs. See the [paired results](bridge-addendum-check-2026-12-28.json). |
| [Forth options](bridge-plots-2026-12-28.json) | [All 27 drawings](https://www.transport.gov.scot/publication/forth-replacement-crossing-main-crossing-bridge-scheme-assessment-report-development-of-options/j10568c-15/) in Transport Scotland’s Appendix B. [Selection](https://github.com/cona8888/uk-data-mcp-servers/commit/79f40c02aa920950e6b516767bbe17fb1d3e24be) followed the [first plot change](https://github.com/cona8888/uk-data-mcp-servers/tree/d4efdca19307212d553764d2054f88ec741f304d). See the [first results](bridge-plot-check-2026-12-28.json). |

The last two selections had distinct render hashes from earlier
working pages. This check detects identical renderings. Similar
designs or labels may still recur. The Cardiff caption describes reproduced as-built
extracts. It does not establish a current issue. In the New Zealand
sample the Pohue Stream detail has an as-built heading without a frame.
Score that separately from stamp locations. Do not infer metric units
from the scale, date or location of an old drawing.

For a path width, require an explicit unit, the width label, the
correct value in millimetres and a matching location. For a sideways
figure, require the correct digits at the selected point and a
millimetres note in the same orientation. The feature remains unassigned.
Each target can score at most once. Other readings need visual review
even if they are genuine dimensions. Neither selection is a complete
inventory of the sheets.

The 250-page archive replay covers the eight pages above, the 106- and
46-page trials, 16 National Highways sheets, 42 stamp checks and the 32
A1 sheets. Those are development and repeat checks. Count a frame only
if it encloses a reference stamp centre on a positive sheet. A printed
phrase at that location has a different result code. Neither observation
establishes the current drawing status. The recorded interruption in an
early archive run contains only the available partial scores. Exclude it
from completed totals. The viewer covers the standard reader and earlier
cross-checks. Use the separate archive comparator for the following tests.

The [327-page retest](bridge-archive-repeat-2026-12-28.json) ran the
closer reading change on all four earlier selections and the other 242
working sheets. It includes the original 250, the two further railway and
survey sets (19 and 22) and the record checks (36). Do not add these
observations to a first trial. The `--repeat` comparison pairs by sheet
and reference point, preserving both new matches and previously correct
figures lost. For the prior version of the archive check use the
[first sideways reader](https://github.com/cona8888/uk-data-mcp-servers/tree/0f2d227288a070631e8da9aff9abd13fc31fe142)
with the current runner scripts.

The [355-page replay](bridge-plot-recovery-2026-12-28.json) added the
28 further pages and used a restricted check on path drawings with
uncompressed colour strips. Then two archive versions and both standard
readers ran on the 27 Forth option plots. One setup attempt lacked the
English language data and was corrected before a sheet was submitted.
The two archive versions produced identical scores on the 27 plots.
These are different sheets from the same crossing programme.

The [382-page replay](bridge-plot-retest-2026-12-28.json) used the
[extended reader](https://github.com/cona8888/uk-data-mcp-servers/tree/c07542a39cf740ba5a95ec366b2ccc20e4de8cda)
after seeing the first results. It accepts a narrow set of one-row
RGB strips with validated size, colour space, predictor and pixel count.
A number needs two agreeing readings at **each** of two printed
headings. A revision needs two matching readings in the lower cell.
For main spans, require two matching lines, an explicit metre suffix
and a match at the chosen label in the general arrangement title
or tower note. These are preliminary options. Do not infer a dimension
from scaled geometry or add the results to the standard totals.

**Reference correction.** Sheet [481](https://www.transport.gov.scot/media/24930/j10568c-b481.pdf)
shows S/481 in both title cells. The original manifest has D/481.
We rechecked all 27 lower title blocks and both cells on this sheet.
The comparator keeps the locked marks and shows the effect of the
correction separately. Both standard readers left that pair open.
Review against the originals remains a single review process.

To replay from the checkout, use the same environments and OCR installation
as above. Supply `--fetch` on the first call for each missing set, subject
to the publisher's terms. Use new output paths on every run.

```sh
../gw-before/bin/python scripts/check_bridge_insets.py --out output/before-insets.json
python scripts/check_bridge_insets.py --out output/after-insets.json
../gw-before/bin/python scripts/check_bridge_insets.py --rail --out output/before-rail.json
python scripts/check_bridge_insets.py --rail --out output/after-rail.json
../gw-before/bin/python scripts/check_bridge_insets.py --diagrams --out output/before-diagrams.json
python scripts/check_bridge_insets.py --diagrams --out output/after-diagrams.json
python scripts/check_archive_marks.py --out output/archive-retest.json
python scripts/check_archive_marks.py --rail --out output/archive-rail.json
python scripts/check_archive_marks.py --diagrams --out output/archive-diagrams.json
../gw-before/bin/python scripts/check_bridge_insets.py --records --out output/before-records.json
python scripts/check_bridge_insets.py --records --out output/after-records.json
python scripts/check_archive_marks.py --records --out output/archive-records.json
../gw-before/bin/python scripts/check_bridge_insets.py --addendum --out output/before-addendum.json
python scripts/check_bridge_insets.py --addendum --out output/after-addendum.json
python scripts/check_archive_marks.py --addendum --out output/archive-addendum.json
../gw-before/bin/python scripts/check_bridge_insets.py --plots --out output/before-plots.json
python scripts/check_bridge_insets.py --plots --out output/after-plots.json
python scripts/check_archive_marks.py --plots --out output/archive-plots.json
python scripts/compare_archive_marks.py --json
python scripts/compare_archive_marks.py --records --json
python scripts/compare_archive_marks.py --repeat --json
python scripts/compare_archive_marks.py --addendum --json
python scripts/compare_archive_marks.py --recovery --json
python scripts/compare_archive_marks.py --plots --json
python scripts/compare_archive_marks.py --plot-retest --json
```

The last seven commands check the published records offline. Compare the new
summaries and sheet hashes to those records. To check a candidate, open
the original PDF page from the selection, find the reported box in
thousandths of the displayed sheet, then check its orientation, units,
leader and endpoints. A missing location, skipped search or unreadable
note leaves the question open.
