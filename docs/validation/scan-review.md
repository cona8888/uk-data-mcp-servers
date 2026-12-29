# Reading as-built drawings with Groundwork

This is the 26 December comparison. For the later historical bridge checks,
new drawings and processing results, see the [bridge reader review](bridge-review.md).

**Use Groundwork to find evidence for a reviewer. Keep the original open.**
On 122 new UK sheets the reader recovered five extra number and revision
pairs. It still returned three incorrect pairs, missed 15 of 22 sheets
with record wording and missed 93 of 101 selected dimensions. All the
extra pairs came from PDF layout. OCR supplied none of the 56
correct pairs and one of the seven correct statuses.

[Illustrated report (PDF)](groundwork-scan-and-dimension-reliability-2026-12-26.pdf) ·
[Try the faded scan](../ASSET_ASSURANCE.md#inspect-a-drawing) ·
[National Highways](#national-highways) ·
[Stamps](#as-built-stamps) ·
[Dimensions](#printed-dimensions) ·
[Manual area checks](#reread-one-selected-area) ·
[Stopped calls](#what-happened-when-a-check-stopped) ·
[Reproduce the comparison](scan-protocol.md)

## New UK drawings

The reader adjusts contrast on faint reproductions, corrects small
tilts, rechecks title and stamp areas, and maps highlights back to
the original sheet. It keeps doubtful marks as review hints. It reads
printed metric figures with their unit evidence and exports them to
CSV. It never scales geometry or fills a register from these readings.

The [earlier release](https://github.com/cona8888/uk-data-mcp-servers/tree/ea73a96b454e4fff5af2c36037d17c45a2b0b008)
and [new reader](https://github.com/cona8888/uk-data-mcp-servers/tree/aa021b4e579e035f3b9b9ed58f0a930382797875)
received the same pages through the local civil MCP. We fixed the reader
and [reference labels](scan-supplement-2026-12-26.json) before scoring
these 44 previously unused files. Each row has its own denominator.

| Check on original pages | [Previous](scan-supplement-before-2026-12-26.json) | [Current](scan-supplement-twelfth-2026-12-26.json) |
|---|---:|---:|
| Correct drawing number | 62/119 | 72/119 |
| Correct revision | 63/98 | 66/98 |
| Both correct | 51/97 (53%) | 56/97 (58%) |
| Both supplied, at least one wrong | 3/54 | 3/59 |
| As-built wording found in context | 5/22 | 7/22 |
| False as-built calls | 0/100 | 0/100 |
| Separate stamp located | 2/3 | 3/3 |
| Printed dimension, kind and location | 0/101 | 8/101 |
| Unrelated issued drawing challenged | 122/122 | 121/122 |

Of 97 sheets with both reference fields, the new reader returned 59
complete pairs and left 38 incomplete. It retained all 51 previously
correct pairs. Three gains came from the Welwyn drainage scheme and
two from different pages of one other file. Restricting
the test to 104 sheets without known identifier or project overlap gives
51 → 53 correct pairs out of 86. Taking only the first eligible drawing
per file gives 11 → 15 out of 36. These are different views of the
same sheets.

| Source | Pages | Number, previous → current | Revision | Both correct | As-built wording |
|---|---:|---:|---:|---:|---:|
| Some PDF text | 99 | 61 → 71 of 98 | 61 → 64 of 85 | 51 → 56 of 85 | 4 → 6 of 16 |
| No PDF text | 23 | 1 → 1 of 21 | 2 → 2 of 13 | 0 → 0 of 12 | 1 → 1 of 6 |

The image-only originals show where automatic checks fall short. Some scanned sheets
still need a fresh export or manual transcription. Of the 12 image-only pages with both fields,
three hit the PDF raster limit and one extraction stopped. The other
eight also yielded no correct pair. A PDF text layer elsewhere on the
page does not guarantee a readable title block.

### What went wrong

* Both versions misread the number and revision on a
  [Southport Drive plan](https://docs.planning.org.uk/20220526/30/RCCF8RNWIHH00/pry2p5q3wb2615w6.pdf).
  The current reader chose a different code in the PDF text. It does
  not match the visible title block. Both misread the numbers on the two
  [Sheffield sign plans](https://tro.tpt.gov.uk/Core%20Documents/Sheffield/Sheffield-CAZ-gateway-sign-plan.pdf)
  while getting their revisions right. The current reader returned the
  same prefix twice, losing the suffixes that distinguish sheet A from
  sheet B. Check the complete identifier on the visible sheet.
* Four new as-built detections were offset by two losses. The earlier
  reader picked up the status on the Beaver Road plans in Kent
  ([first sheet](https://tro.tpt.gov.uk/Core%20Documents/Kent/Beaver-Rd-1200A-As-Built-Plan1-of-2.pdf)
  and [second sheet](https://tro.tpt.gov.uk/Core%20Documents/Kent/Beaver-Rd-1200B-As-Built-Plan-2-of-2.pdf)).
  The new reader missed both. Neither called an unselected option positive
  on any of the 25 controls of that kind.
* The extraction worker stopped twice under concurrent load. The separate
  assurance call also stopped on one of those sheets, so it could not
  raise the expected query. All three misses remain in the original counts.

Selection favoured difficult records and specific negative controls.
Repeated layouts and shared files limit independence. One visual review
supplied the labels. There was no owner validation or independent second
reading. These figures describe this sample only.

## National Highways

**The original comparison was unchanged.** Both versions flagged all
64 deliberate substitutions in a fictional maintenance package. The
[43 inputs](public-highways-scan-twelfth-2026-12-25.json) comprised
28 source files, 12 single pages and three PDF wrappers of the TIFFs.
Three source documents exceeded the 3 MiB limit. The other 40 inputs
returned `partial`, which requires review. Only 16 drawings had
reference readings. A wrapper adds no independent drawing.

| Original check | Previous | Current |
|---|---:|---:|
| Number on an as-built drawing | 7/7 | 7/7 |
| Number on another drawing | 9/9 | 9/9 |
| Revision where printed | 13/13 | 13/13 |
| Blank revision left blank | 3/3 | 3/3 |
| As-built wording identified | 6/7 | 6/7 |
| Overall deck width ready for comparison | 0/1 | 0/1 |
| Unrelated evidence challenged | 64/64 | 64/64 |

One [A34 sheet](https://nationalhighways.disclosurelog.co.uk/disclosures/2fad5c53-dab2-4dd3-b3e1-68addd6569f0)
has a number ending in `665/AB`. The suffix alone is insufficient to
establish the issue status. Both readers left it open. On five
[additional A38 sheets](https://nationalhighways.disclosurelog.co.uk/disclosures/5a7b7774-e9d2-4f97-9967-15e99e345db2)
from an earlier development sample, [correct number and revision pairs](scan-a38-twelfth-2026-12-25.json)
rose from zero to five. Both versions located all five stamps.

The 64 substitutions used the wrong drawing as issued (27), returned
(27), inspection (4) or test evidence (6). They test gross mismatches.
A contractor could return a drawing with the right number, an outdated
stamp and a wrong dimension. The substitution test cannot estimate how
often that error would pass unnoticed.

### North Dene footbridge

The [historical bridge section on page 36](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010031-000917-Appendix%202.0%20I%20-%20North%20Dene%20Footbridge%20%28WQ%202.0.4%20%26%20WQ%202.0.5%29%20%5B0.1%5D.pdf#page=36)
illustrates why Groundwork separates finding a figure from assigning
it to an asset. The printed 2,286 mm and 1,829 mm refer to different
endpoints. The inspector found [all 11 selected figures](scan-twelfth-2026-12-25.json)
on the two sheets in this earlier sample, up from zero with a position.
The visual check confirmed all 12 OCR readings, including one additional
vertical 528 mm label on page 37. Groundwork leaves these figures
unassigned. Follow the extension lines before choosing the relevant width.

In the [ten controlled width checks](width-scan-twelfth-2026-12-25.json)
a manually labelled return of 1,829 mm against 2,286 mm produced a
−457 mm query. A −1 mm difference also triggered a query. When the same
wrong value appeared everywhere, the result was `owner_review`. Agreement
across documents cannot establish the physical width. These were
constructed comparisons using a historical drawing. The [source review](public-highways.md)
explains the evidence limits.

### Further highway drawings

The new UK group includes 36 sheets from the
[A46](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010065-001160-7.67%20Cross%20sections%20requested%20by%20the%20EA%20%28tracked%29.pdf#page=14),
[A585](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010035-000530-2.5%20%281%29%20General%20Arrangement%20Plans_Clean.pdf#page=12),
[A47 plans](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010039-000227-2.6%20General%20Arrangement%20Plans.pdf#page=7),
[A47 sections](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010039-000238-2.5%20Engineering%20Drawings%20and%20Sections.pdf#page=18)
and [M54 to M6 link](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010054-000113-TR010054%20M54%202.5%20General%20Arrangement%20Scheme%20Layout%20Plans.pdf#page=5).
All 36 are negative controls for record wording. They test IDs,
dimensions and false alerts. They cannot establish as-built recall.

Both readers found 34 of 36 numbers and 32 of 36 revisions. Both got
32 complete pairs right. Neither raised a false as-built status. The new
reader matched six of 45 selected dimensions, up from zero. Those six
are widths on pages 11–13 of the A47 sections. It missed all the selected
spans and clearances. For example, [page 18](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010039-000238-2.5%20Engineering%20Drawings%20and%20Sections.pdf#page=18)
shows a 5,000 mm clear span and 2,700 mm headroom. [Page 19](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010039-000238-2.5%20Engineering%20Drawings%20and%20Sections.pdf#page=19)
shows a 9,000 mm clear span and 5,300 mm headroom. All four were missed.

### What survives a poor scan?

We ran the [same 16 sheets](scan-highways-2026-12-26.json)
as originals and as [three image treatments](scan-protocol.md#matched-national-highways-copies).
Numbers read **previous → current / eligible**. Both fields means
the drawing number and revision are correct on the same sheet.
The as-built column requires visible wording, so the suffix-only A34
sheet is one of ten negatives in this test. The stamp column only counts
separate marks. The eleven figures are all on the two North Dene sheets.

| Input | Number | Both fields | As-built | Stamp | Figures | False status |
|---|---:|---:|---:|---:|---:|---:|
| Original | 16 → 16 / 16 | 13 → 13 / 13 | 6 → 6 / 6 | 3 → 3 / 3 | 0 → 11 / 11 | 0 → 0 |
| Black and white | 12 → 12 / 16 | 3 → 4 / 13 | 4 → 4 / 6 | 2 → 2 / 3 | 0 → 5 / 11 | 0 → 0 |
| Faded | 12 → 12 / 16 | 3 → 4 / 13 | 4 → 4 / 6 | 2 → 2 / 3 | 0 → 5 / 11 | 0 → 0 |
| Blurred and tilted | 2 → 3 / 16 | 0 → 0 / 13 | 4 → 3 / 6 | 1 → 1 / 3 | 0 → 5 / 11 | 0 → 0 |

The [previous](scan-highways-copies-before-2026-12-26.json) and
[current](scan-highways-copies-twelfth-2026-12-26.json) readers received
identical images. The two simpler treatments each recovered one extra
pair. On the blurred, tilted sheets neither reader got a complete pair
right. The earlier reader supplied two complete wrong pairs. The new
reader left all 13 incomplete. It gained the status on A34 sheet 679 and
lost those on A34 sheet 616 and Handy Cross. It raised review hints on
the three missed records. All 64 input checks completed in each version.

All 15 figures returned on the copies matched the original print.
These are repeated readings. All three treatments kept 2,286 mm and
missed 1,829 mm. The tilted copy recovered 1,245 mm and 1,675 mm in
place of 15,585 mm and 15,525 mm. A single plausible width on a poor
scan could therefore hide a second width with different endpoints.

### Historical A1 bridge scans

We added [32 image-only sheets](scan-structures-2026-12-26.json)
from five further files on the [A1 Birtley to Coal House scheme](https://national-infrastructure-consenting.planninginspectorate.gov.uk/projects/TR010031/documents?searchTerm=Structure+Options+Report).
These were new drawings from a familiar project. Twenty carry the same
December 1987 amendment, so they provide little layout diversity.

On the originals, the [previous](scan-structures-before-2026-12-26.json)
and [current](scan-structures-twelfth-2026-12-26.json) readers got
just one complete pair out of 26, on a
[preliminary Longbank drawing](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010031-000918-Appendix%202.0%20K%20-%20Longbank%20Underpass%20%28WQ%202.0.4%29%20%5B0.1%5D.pdf#page=35).
Wrong numbers fell from seven to one. Correct revisions fell from four
to one. The three lost revisions were on pages where extraction stopped.
Six extraction calls and five separate assurance calls stopped in the
first run. Those failures remain in the results.

Neither reader found any of the 20 **as constructed** amendments or
any of the 15 selected figures on the originals. The amendments appear
in the history table, outside the usual status panel. At Eighton Lodge,
[page 42](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010031-000942-Appendix%202.0%20J%20%20Eighton%20Lodge%20North%2C%20Slip%20Road%20and%20South%20Underbridges%20%28WQ%202.0.4%29.pdf#page=42)
shows 6,250 mm headroom and [page 53](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010031-000942-Appendix%202.0%20J%20%20Eighton%20Lodge%20North%2C%20Slip%20Road%20and%20South%20Underbridges%20%28WQ%202.0.4%29.pdf#page=53)
shows 5,700 mm. The two sheets also show 7,300 mm and 11,000 mm
carriageways. [Allerdene page 58](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010031-000913-Appendix%202.0%20E%20-%20Allerdene%20Viaduct%20%28WQ%202.0.4%29%20%5B0.1%5D.pdf#page=58)
shows four vertically printed lane widths. These figures describe
the drawings. Obtain current owner records and measurements before
using any historical value.

| Input | Number | Both fields | As-built | Figures | False status |
|---|---:|---:|---:|---:|---:|
| Original | 1 → 1 / 32 | 1 → 1 / 26 | 0 → 0 / 20 | 0 → 0 / 15 | 0 → 0 |
| Black and white | 0 → 1 / 32 | 0 → 1 / 26 | 0 → 0 / 20 | 0 → 0 / 15 | 0 → 0 |
| Faded | 0 → 1 / 32 | 0 → 1 / 26 | 0 → 0 / 20 | 0 → 0 / 15 | 0 → 0 |
| Blurred and tilted | 0 → 0 / 32 | 0 → 0 / 26 | 0 → 0 / 20 | 0 → 0 / 15 | 0 → 0 |

The [first reader](scan-structures-copies-before-2026-12-26.json) and
[updated reader](scan-structures-copies-twelfth-2026-12-26.json) finished
all three sets of copies. The black and white and faded sets each gained
one pair. The reader also supplied a wrong pair on each, and two wrong
pairs on the tilted copies. None of the copies yielded a historical
amendment or a selected dimension. The 20 amendments are revision entries.
No separate stamp was selected for this group.

### Which marks worked?

These are earlier development drawings. On the 18 stamped sheets in
[one National Highways disclosure](https://nationalhighways.disclosurelog.co.uk/disclosures/e288a274-27d1-40d1-8c26-23adf46e23f5)
the [previous](scan-blind-before-2026-12-25.json) and
[current](scan-blind-twelfth-2026-12-25.json) versions located 1 and
18 stamps respectively. The new reader also flagged the contractor
information on all 18. Correct number and revision pairs rose from one
to 17. The earlier correct pair was lost. A common layout accounts for
most of these gains.

The four [Swinford Road sheets](https://nationalhighways.disclosurelog.co.uk/disclosures/a9bdd9a5-5e4c-4466-81a6-237f0346892c)
show the other extreme. In the [first three](scan-fresh-twelfth-2026-12-25.json)
and [fourth](scan-check-twelfth-2026-12-25.json), the new reader pointed
to the faint oval amendment stamp each time. It left all four statuses
open, as did the earlier reader. An oval can enclose a date or a different
instruction. Inspect the lettering and any superseding amendment.

On each set of [black and white, faded and tilted copies](scan-blind-copies-twelfth-2026-12-25.json)
of the 18 contractor sheets, stamp locations improved from one to 18.
The current reader flagged all 18 qualifications each time. Neither
version recovered a single number and revision pair on the copies.
On the [three](scan-fresh-copies-twelfth-2026-12-25.json)
and [one](scan-check-copies-twelfth-2026-12-25.json) Swinford drawings,
neither reader assigned a status on any copy. The new reader located
three of four ovals as hints on each treatment. One black and white
extraction stopped.

## As-built stamps

A positive status, a box around a stamp and a statement about its basis
answer different questions. On the 122 new UK sheets, six of the seven
correct statuses overlapped a selected reference mark. The seventh came
from other as-built wording. Three further sheets produced only a hint.
Two have record wording and one does not. None of the hints earns a hit.

All three marked examples on the new UK set are similar drawings from
the [same Welwyn application](https://planning.welhat.gov.uk/planning/display/6/2026/0555/COND).
The new reader located all three stamps and flagged the qualification
on all three. The [printed declaration](https://planning.welhat.gov.uk/Document/Download?module=PLA&recordNumber=110859&planId=587687&imageId=597687&isPlan=True&fileName=P22-772%20-%2012-CR1-DRAINAGE%20LAYOUT%20SHEET%203%20OF%205.pdf)
relies on information supplied by the contractor and records the absence
of a topographical survey. Check how the asset owner verified the location
and whether the declaration covers the feature in question.

### Further UK stamps and qualifications

On a [42-sheet follow-up](scan-stamps-2026-12-26.json), the
[previous](scan-stamps-before-2026-12-26.json) and
[current](scan-stamps-twelfth-2026-12-26.json) readers produced the
following results. We deliberately looked for a variety of marks.
Only 13 sheets came from new files and just five were negatives.

| Original drawings | Pages | Record wording, previous → current | Separate mark located |
|---|---:|---:|---:|
| All | 42 | 7 → 31 / 37 | 2 → 23 / 28 |
| New source files | 13 | 3 → 6 / 9 | 0 → 1 / 1 |
| New pages in previously seen files | 29 | 4 → 25 / 28 | 2 → 22 / 27 |
| Rounded boxes | 10 | 0 → 10 / 10 | 0 → 10 / 10 |
| Other boxes | 14 | 2 → 12 / 14 | 2 → 12 / 14 |
| Overprints | 4 | 2 → 4 / 4 | 0 → 1 / 4 |

The last three rows divide the 28 separately marked sheets. All ten
rounded boxes came from just two PDFs. Groundwork found record wording
on all four sheets with overprints, but only located one of the actual
overprints. It found the other statuses elsewhere on those sheets.
Neither version called any of the five negatives positive. The current
reader missed six positives. One extraction and its matching assurance
call stopped. Both remain in the first-run results.

On the 34 eligible sheets the number and revision were both correct
on five before and eight after. Both versions found three pairs out
of eleven in new files. All three extra pairs came from earlier files.
The new reader flagged three of four qualifications. At
[pages 99 and 101](https://docs.planning.org.uk/20251124/12/T5YRNONIJ1600/31opx4gdi7whinb8.pdf#page=99) the
declaration defines the term by construction intent. It also says
independent verification is needed. A separate
[contractor qualification](https://docs.planning.org.uk/20240322/110/SAPHK9BB05Q00/5l5111ymmlz01rl9.pdf#page=21)
was missed. Read the paragraph under the stamp every time.

A later check found printed support for all 18 returned figures on six
sheets. Seven are repeats of a 10 mm mortar bed. On [page 99](https://docs.planning.org.uk/20251124/12/T5YRNONIJ1600/31opx4gdi7whinb8.pdf#page=99)
the 15 mm figure is for each of two boards. A reader using 15 mm for
the combined build-up would misapply a correct transcription. This
group had no preselected dimension targets.

### How much survives on a copy?

| Input | Number | Both fields | As-built | Stamp | False status |
|---|---:|---:|---:|---:|---:|
| Original | 11 → 15 / 42 | 5 → 8 / 34 | 7 → 31 / 37 | 2 → 23 / 28 | 0 → 0 |
| Black and white | 6 → 6 / 42 | 2 → 4 / 34 | 5 → 11 / 37 | 0 → 5 / 28 | 0 → 0 |
| Faded | 6 → 6 / 42 | 2 → 4 / 34 | 6 → 10 / 37 | 0 → 5 / 28 | 0 → 0 |
| Blurred and tilted | 8 → 4 / 42 | 2 → 1 / 34 | 4 → 13 / 37 | 0 → 6 / 28 | 0 → 0 |

On the [blurred and tilted copies](scan-stamps-copies-twelfth-2026-12-26.json),
record wording improved from four detections to 13, but the reader
missed four numbers and one complete pair found by the [earlier
version](scan-stamps-copies-before-2026-12-26.json). It supplied
one correct pair and one wrong pair. None of the three treatments
recovered a qualification. A bright, legible stamp can survive copying
even where its accompanying small print is lost. All checks on these
copies completed. No dimensions were returned.

### Different drawing conventions

A separate [32-sheet test](scan-transfer-2026-12-26.json) covers Canada
and the US. The [previous](scan-transfer-before-2026-12-26.json)
and [current](scan-transfer-twelfth-2026-12-26.json) readers both found one number out
of 32 and no complete pairs out of 18. Correct status calls rose from
zero to six of 27. Neither version called any of five negatives positive.
The six stamp hits out of 20 came from three source files. One of eight
stamps on image-only sheets was found. Only one of 11 scope-limited
records was detected. The reader also suggested a possible stamp on
a table of levels. That sheet remained negative.

On [three pages of an Ottawa report](https://webcast.ottawa.ca/plan/All_Image%20Referencing_Site%20Plan%20Application_Image%20Reference_2023-03-22%20-%20Stormwater%20Management%20Report%20Revised%20-%201248-1252%20Wellington%20St%20West%20-%20D07-12-22-0081.PDF#page=98),
all nine diameter suggestions matched visible metric labels. Some describe
existing services. There were no preselected dimensions for this group.
They cannot be added to the UK score. One extraction and one assurance
call stopped.

The [image copies](scan-transfer-copies-twelfth-2026-12-26.json)
show why the six original detections are a poor guide to OCR alone.
Neither version produced a complete pair or any located dimensions on
the copies. The newer reader found one fewer stamp on each of the
black and white and faded sets. The two hits on faded sheets were
different from the three earlier hits. Blurring and tilting preserved
the total of one hit but changed which stamp it found. A visual check
confirmed all five positions on the original ink across the three
treatments.

| Input | Number | Both fields | As-built | Stamp | False status |
|---|---:|---:|---:|---:|---:|
| Original | 1 → 1 / 32 | 0 → 0 / 18 | 0 → 6 / 27 | 0 → 6 / 20 | 0 → 0 |
| Black and white | 0 → 0 / 32 | 0 → 0 / 18 | 3 → 2 / 27 | 3 → 2 / 20 | 0 → 0 |
| Faded | 0 → 0 / 32 | 0 → 0 / 18 | 3 → 2 / 27 | 3 → 2 / 20 | 0 → 0 |
| Blurred and tilted | 1 → 0 / 32 | 0 → 0 / 18 | 1 → 1 / 27 | 1 → 1 / 20 | 0 → 0 |

## UK scan copies

We tested each of the 122 UK drawings under three [controlled image
treatments](scan-protocol.md#image-controls). The table compares
[previous](scan-supplement-copies-before-2026-12-26.json) →
[current](scan-supplement-copies-twelfth-2026-12-26.json) / eligible.
The copies use the same source content and are repeated measures.

| Input | Number | Both fields | As-built | Stamp | Figures | False status |
|---|---:|---:|---:|---:|---:|---:|
| Original | 62 → 72 / 119 | 51 → 56 / 97 | 5 → 7 / 22 | 2 → 3 / 3 | 0 → 8 / 101 | 0 → 0 |
| Black and white | 44 → 51 / 119 | 28 → 29 / 97 | 6 → 6 / 22 | 0 → 3 / 3 | 0 → 0 / 101 | 0 → 0 |
| Faded | 44 → 51 / 119 | 28 → 29 / 97 | 6 → 6 / 22 | 0 → 3 / 3 | 0 → 0 / 101 | 0 → 0 |
| Blurred and tilted | 25 → 36 / 119 | 3 → 7 / 97 | 7 → 8 / 22 | 0 → 2 / 3 | 0 → 0 / 101 | 0 → 0 |

Correct pairs on the blurred and tilted pages rose from three to seven.
Five pairs were gained and one was lost. Wrong complete pairs fell
from four to zero. The other 90 eligible pairs remained incomplete.
The black and white and faded treatments each gained one correct pair.
The earlier reader supplied three wrong pairs in black and white and five
on faded pages. The current reader supplied none on either treatment.
The absence of false statuses does not mean the hints were reliable.
On two copies of an A47 elevation, a detail outline prompted a stamp
check even though no record mark was present.

**No copy matched any of the 101 selected figures with the right kind,
value and location.** On black and white and faded pages the reader
found 5,300 at the headroom location, but left its meaning unassigned.
It found 54,000 at another position on the length drawing. The tilted
set returned no dimensions. Three extraction calls and five separate
assurance calls stopped across the 366 copies.

## Printed dimensions

A reviewer marked **101 positions on 17 sheets from 10 UK files** before
running either version. The earlier release offered no located dimension
list. Groundwork now returns the printed value, unit source, metric
conversion, method, page and position. The test requires a single reading
at the right place with the right kind and value. A repeated number
elsewhere cannot satisfy that check.

| Selected figure | Correct and located | Missed |
|---|---:|---:|
| Width | 6/24 | 18 |
| Diameter | 2/17 | 15 |
| Thickness | 0/34 | 34 |
| Clearance | 0/6 | 6 |
| Span | 0/5 | 5 |
| Depth | 0/5 | 5 |
| Length | 0/2 | 2 |
| Unassigned | 0/8 | 8 |
| **Total** | **8/101** | **93** |

The eight matches were on five sheets from two files. Ignoring location
would have given nine. The six widths came from the A47 sections. The
two 225 mm diameter matches are on
[page 12](https://docs.planning.org.uk/20220614/28/RCBQEGTYKGW00/9ehqt485f2xp2kw0.pdf#page=12)
and [page 14](https://docs.planning.org.uk/20220614/28/RCBQEGTYKGW00/9ehqt485f2xp2kw0.pdf#page=14)
of the same file, which repeats a detail.

**What about additional figures?** A [later visual check](scan-figure-review-2026-12-26.json)
of all 31 suggestions on the UK originals found printed support for the
value, unit and local label in every case. All 31 used PDF layout.
Twenty-three were outside the selected points. Those included 14 further
widths, four diameters, [three sub-base thicknesses](https://docs.planning.org.uk/20250903/97/T1YYCDQSMQT00/264ie5ndp9fz2hhu.pdf#page=35)
and two unassigned figures. Four A47 pages account for 21 of the 31
readings. This check describes transcription quality on seven sheets.
It cannot tell us how many other details the reader missed or whether
an engineer would assign the figure to the correct feature.

For an actual return, check the detail reference, endpoints, units and
revision. Keep clearances, spans and overall widths separate. Never
transfer a figure to an asset record merely because the number appears
on the page.

## Reread one selected area

When a reviewer can find a value but cannot read it easily, try
[Check small print](../ASSET_ASSURANCE.md#check-small-print) in
Groundwork. It rereads a single area and keeps conflicting options visible.
These results never feed the automatic comparison or CSV.

**A human chose the boxes and rotations after seeing the drawings.** The
[selection rules](scan-protocol.md#reviewer-selected-areas) were fixed
before the crop trial. The reader received no expected text. A successful
reading here requires the target number or wording only. This is an easier
task than finding the right dimension, unit evidence and label without help.

Each cell gives **any pass / all three passes / targets**. The first
count assumes someone can pick the right option. The second requires
each treatment to recover the target. All use the same OCR engine.

| Reviewer-selected targets | Original | Black and white | Faded | Blurred and tilted |
|---|---:|---:|---:|---:|
| UK figures | 92 / 58 / 101 | 51 / 36 / 101 | 52 / 35 / 101 | 50 / 21 / 101 |
| North Dene figures | 11 / 7 / 11 | 11 / 9 / 11 | 11 / 9 / 11 | 11 / 5 / 11 |
| A1 structural figures | 5 / 2 / 15 | 7 / 4 / 15 | 8 / 4 / 15 | 7 / 2 / 15 |
| A1 amendment wording | 5 / 0 / 20 | 4 / 2 / 20 | 6 / 1 / 20 | 4 / 0 / 20 |
| UK stamp follow-up | 22 / 17 / 28 | 23 / 16 / 28 | 23 / 16 / 28 | 24 / 15 / 28 |
| UK drainage stamps | 2 / 0 / 3 | 3 / 0 / 3 | 3 / 0 / 3 | 3 / 0 / 3 |
| National Highways stamps | 2 / 1 / 3 | 1 / 1 / 3 | 1 / 1 / 3 | 2 / 1 / 3 |

* On the UK originals, one or more passes recovered 92 of 101 numbers.
  That includes 41 of 45 positions on the new National Highways designs.
  On the tilted set the corresponding counts were 50 and 37. These are
  literal numbers. Many came without a reliable label.
* In the A1 archive, a reviewer selected the amendment at
  [page 42](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010031-000942-Appendix%202.0%20J%20%20Eighton%20Lodge%20North%2C%20Slip%20Road%20and%20South%20Underbridges%20%28WQ%202.0.4%29.pdf#page=42).
  In the single-page test, two passes recovered the wording inside
  `[271, 943, 315, 953]`. Across the group only five of 20 original
  amendment boxes produced that wording, and neither of the two selected
  headroom figures was recovered on the originals.
* Across [724 crop checks](scan-selected-ocr-2026-12-27.json),
  467 produced different alternatives. Nineteen produced the same
  nonempty text on all three passes and still missed the target.
  Two requests failed on originals with raster-limit warnings and
  remain in the counts. A tight crop can omit the unit, a qualification
  or the very feature that gives the number its meaning. Check the
  original every time.

## Earlier tests

These drawings informed development. The last two rows are image
copies of the same 22 drawings. Reading a number and a revision
requires both to be correct on one page.

| Check | Drawings | Correct pairs, previous → current | As-built wording, previous → current |
|---|---:|---:|---:|
| [Earlier title audit](title-blocks.md) | 40 | 15 → 22 of 31 | 1 → 3 of 3 |
| [Original scan test](drawing-scans-2026-12-24.json) | 11 | 0 → 0 of 6 | No positives |
| [Confirmation sample](scan-confirm-2026-12-25.json) | 55 | 12 → 22 of 43 | 4 → 12 of 13 |
| [Verification sample](scan-verify-2026-12-25.json) | 82 | 9 → 12 of 62 | 10 → 19 of 24 |
| [Mixed files](scan-field-2026-12-25.json) | 89 | 18 → 22 of 58 | 12 → 13 of 25 |
| [Historical scan collection](scan-originals-2026-12-25.json) | 36 | 3 → 2 of 18 | 0 → 8 of 15 |
| [Release test](scan-release-2026-12-25.json) | 90 | 20 → 30 of 62 | 5 → 18 of 22 |
| [Earlier 98-sheet test](scan-holdback-2026-12-25.json) | 98 | 19 → 32 of 70 | 3 → 23 of 28 |
| [Earlier stamp and detail test](scan-independent-2026-12-25.json) | 74 | 8 → 20 of 59 | 0 → 13 of 23 |
| Image-only subset of those 74 | 42 | 3 → 13 of 30 | 0 → 12 of 13 |
| [Image copies](drawing-test-2026-12-24.json) at 3,000 px | 22 | 0 → 3 of 20 | 0 → 7 of 8 |
| Same pages at 6,000 px | 22 | 2 → 5 of 20 | 5 → 8 of 8 |

The two historical scan tests show regressions. Correct drawing numbers
fell from 6 to 5 of 10 and from 6 to 4 of 33 respectively. On the
36-sheet set, the new reader located 8 of 14 stamps but none of eight
selected dimensions. One eligible extraction stopped. The
[reference corrections](scan-protocol.md#corrections-after-reviewing-the-source-pages)
explain why a recheck of the mixed files changes the positive count.

On four [simulated photocopies](scan-copier-twelfth-2026-12-25.json)
of the training sheet, the number, revision and record status went
from zero to four correct for each field. The new reader located all
eight printed measurements. This is a functional check of one layout.

On the [98-sheet replay](scan-holdback-twelfth-2026-12-25.json), Groundwork
matched 43 of 55 selected dimensions. Fourteen of its 16 stamp hits
were viewing copies in the same file. Two of the other four stamps
were found. Taking the first sheet from each file gives 14 → 15 of 31
correct pairs and 3 → 7 of 12 statuses. This same set reveals a
regression when blurred and tilted. Complete correct pairs fell from
13 to nine. The original stamp and dimension gains disappeared on
all three [image-only copies](scan-holdback-copies-twelfth-2026-12-25.json).

| Input | Number | Both fields | As-built | Stamp | Figures | False status |
|---|---:|---:|---:|---:|---:|---:|
| Original | 39 → 55 / 96 | 19 → 32 / 70 | 3 → 23 / 28 | 0 → 16 / 18 | 0 → 43 / 55 | 1 → 0 |
| Black and white | 36 → 36 / 96 | 15 → 17 / 70 | 2 → 3 / 28 | 0 → 0 / 18 | 0 → 0 / 55 | 0 → 0 |
| Faded | 33 → 36 / 96 | 15 → 18 / 70 | 3 → 3 / 28 | 0 → 0 / 18 | 0 → 0 / 55 | 0 → 0 |
| Blurred and tilted | 34 → 25 / 96 | 13 → 9 / 70 | 1 → 2 / 28 | 0 → 0 / 18 | 0 → 0 / 55 | 0 → 0 |

Of the 74 pages in the earlier stamp and detail test, Groundwork
matched all 32 selected dimensions and 12 of 14 stamps. Twelve stamp
hits came from one issue-box series. The earlier versions of this test informed the
reader. The much lower hit rate on new UK files is a better indication
of what happens when the document layout changes.

On ten variations of the same [training sheet](scan-twelfth-2026-12-25.json),
correct pairs rose from three to six and status detections from two to
ten. The new version located all 20 selected dimensions. On 12 deliberately
misleading controls the earlier reader reported two false as-built
statuses. The current reader returned none and raised three hints.

### Reading the wrong line

Three earlier test points scored as wrong can be explained by
adjacent rows. The [Redcar road detail](https://planning.redcar-cleveland.gov.uk/Document/Download?fileName=5143-QBD-XX-DR-C-2170_06_01-A+ROAD+CONSTRUCTION+DETAILS.pdf&imageId=55034&isPlan=True&module=PLA&planId=45034&recordNumber=85749)
shows a 90 mm base course immediately above the 280 mm sub-base.
The new reader correctly transcribed 90 mm. It missed 280 mm.
The reference search area for 280 mm just caught the 90 mm box.
On two vehicle tables, the 2.540 m and 2.890 m widths likewise sat
directly above the missed 3.408 m and 3.751 m heights.
The published scores keep all three failures. Review the row heading
alongside each highlight.

## What happened when a check stopped?

The automatic [scan comparison](scan-protocol.md#check-stopped-calls)
logged 3,937 inputs per version across the main test sets and development
replays, including controls, repeated scans and context pages. These are
workload counts. They do not represent 3,937 independent drawings.
Each input had one extraction and one separate handback check.

| Calls that stopped | Previous, first run | Current, first run | Still stopped on one serial retry |
|---|---:|---:|---:|
| Extraction | 0 / 3,937 | 75 / 3,937 | 3 / 75 |
| Handback | 0 / 3,937 | 74 / 3,937 | 2 / 74 |

The [previous reader](scan-retry-before-2026-12-26.json) required no
retries. At least one call stopped for 88 inputs on the new version.
We [repeated both calls](scan-retry-twelfth-2026-12-26.json) on all 88
inputs one at a time after the other runs had finished. Both completed
on 85. No previously successful call stopped on the repeat. Load and
the 25-second worker limit can affect completion. A stop alone does
not establish its cause. **No retry replaces a first-run result.**

* Both UK originals completed on repeat. This recovered the missing
  mismatch query and a separate unassigned 11,500 mm reading. The number
  and revision pairs, statuses and selected dimension scores did not change.
* All six A1 sheets completed on repeat. Three revisions were recovered.
  The reader still missed the complete title pairs, historical amendments
  and selected figures on those pages.
* Both checks stopped again on
  [one stamp sheet, page 100](https://docs.planning.org.uk/20250729/97/SZYF0CQSLOL00/y5c7s5mlvyyvmgng.pdf#page=100)
  and [an earlier test sheet, page 84](https://docs.planning.org.uk/20260218/138/TAEJOBQNJ4A00/6wf8kwqzuoadv4er.pdf#page=84).
  Extraction also stopped again on
  [page 22 of another file](https://docs.planning.org.uk/20250808/54/T0B5KCKB0C900/zvmchy2f2zh84sdw.pdf#page=22).
  Keep checks open on these records and use the original issue.

We also tried the optional area tool on those three pages. On the
single-sheet copy of page 100, all three passes recovered the stamp
wording at `[824, 908, 872, 922]`. The result reproduces the existing
crop trial. On two additional manual checks, one pass recovered the
wording at `[881, 707, 970, 730]` on page 22. No pass recovered it at
`[785, 891, 824, 906]` on page 84. The two exploratory checks are outside
the 724-crop count. None of these transcriptions resolves a failed
handback check.

In practice, inspect one drawing at a time. If a file fails, retain
the original, request a clearer single-sheet export and compare any
manual transcription with an independent record. A failed check cannot
support acceptance.

## Check a handback

1. Select **Inspect a drawing** and use **Read faded scan**. Confirm
   `BX-7216`, `C03`, the record mark and two footway dimensions. The
   cropped image is a prompt to check the original. Toggle **Boost
   preview contrast** to see the faint ink. To reread the label, choose
   **Select an area** → **Select footway width** → **Read selected area**.
2. Compare the complete drawing number, issue, approval and any
   scope restrictions with the owner's current register and transmittal.
   Resolve differences before relying on the sheet.
3. Use **Download dimensions CSV** to keep the page, position, method,
   unit source and file fingerprint with each observation. A second
   reviewer should confirm the feature, units and endpoints, especially
   for changes that would affect clearance or a maintenance decision.
4. Request the native issue or a better scan for missing information.
   Obtain independent survey or site records where the physical condition
   matters. A record stamp or matching transcription cannot replace them.

For a sheet-by-sheet comparison, run
`python scripts/scan_results.py --out output/scan-results.html` from
the installed repository and open the resulting file. Use the
[protocol](scan-protocol.md) to check the references and reproduce the
counts. No owner or contractor participated in this evaluation.
