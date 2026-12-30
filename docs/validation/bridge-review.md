# Reading historical bridge drawings with Groundwork

This is the earlier study. See the [latest results on new drawings](bridge-sheets.md)
for the revised reader and a separate comparison by input format.

**Use the reader to find a detail, then check it on the original.**
On 74 previously unused UK drawings, the revised reader found **96 of
262** selected dimensions, up from **2**. All 96 matches came from PDF
text positions. On familiar scans OCR recovered
25 of 26 drawing number and revision pairs in the A1 retest, but missed
the stamps on all three new River Coquet sheets.

**Run one page at a time when possible.** Across 5,693 inputs including
degraded copies, the batch stopped on 250 before and one after. The
revised reader flagged 749 time limits. Retesting the 251 affected inputs
individually left two stops before and none after. A completed read can
still omit evidence.

[Illustrated report (PDF)](groundwork-bridge-reliability-2026-12-27.pdf) ·
[Try a public drawing](#try-a-public-drawing) ·
[National Highways](#national-highways) ·
[Processing failures](#processing-failures) ·
[Archive check](#archive-check) ·
[Sources and reproduction](bridge-protocol.md)

![Selected dimensions on the new UK sheets and on the 46-sheet retest](../images/bridge-dimensions.png)

## What changed

* **Dimensions.** Groundwork looks for printed spans, widths, headroom,
  thicknesses and other metric values. It checks text orientation,
  nearby labels, linework and unit notes. A number can remain unassigned.
  No measurement comes from the drawing scale.
* **Historical OCR.** The reader separates the microfilm border from the
  sheet and examines smaller areas for the title, suffix, revision, stamp
  and dimension chains. An amendment entry gets a review pointer. The
  reviewer must establish which issue it refers to.
* **Difficult files.** The worker checks page complexity before rendering.
  It can use positioned text on dense CAD pages, reduce certain images and
  keep completed evidence when time runs short. Look for warnings about
  missed regions. A file above the upload limit or a page the worker
  cannot safely handle still needs another route.
* **Checking the evidence.** Choose one page from a report, locate the
  readings on the original and download a CSV with the source page,
  unit evidence and fingerprints. The bridge cross-check and
  [archive check](#archive-check) offer separate leads. They cannot
  overwrite standard readings, clear a discrepancy or accept work.

## New drawings

[Before](https://github.com/cona8888/uk-data-mcp-servers/tree/67caa3066135dd037d33b037360dd5df97cb6a30)
and [revised](https://github.com/cona8888/uk-data-mcp-servers/tree/4ce27e6f24c7f517313db627ae854c059b5b951e)
received the same working sheets over the local civil MCP. We fixed the
[106-page sample](bridge-film-2026-12-28.json) before running either
reader on it. The first two columns show the first results. The last
two repeat each version one request at a time. Keep missed fields and
stopped calls in the denominator. A title pair needs both fields correct
on one sheet.

| Measure | Before | Revised | Before, one at a time | Revised, one at a time |
|---|---:|---:|---:|---:|
| Correct drawing number | 58/74 (78.4%) | 58/74 (78.4%) | 59/74 (79.7%) | 59/74 (79.7%) |
| Correct revision | 52/71 (73.2%) | 51/71 (71.8%) | 54/71 (76.1%) | 53/71 (74.6%) |
| Both fields correct | 40/71 (56.3%) | 39/71 (54.9%) | 41/71 (57.7%) | 40/71 (56.3%) |
| Wrong number or revision on a paired sheet | 11/71 (15.5%) | 11/71 (15.5%) | 11/71 (15.5%) | 11/71 (15.5%) |
| Visible as-built wording | 0/3 (0.0%) | 0/3 (0.0%) | 0/3 (0.0%) | 0/3 (0.0%) |
| Located stamp | 0/3 (0.0%) | 0/3 (0.0%) | 0/3 (0.0%) | 0/3 (0.0%) |
| Exact dimension | 2/262 (0.8%) | 96/262 (36.6%) | 2/262 (0.8%) | 96/262 (36.6%) |
| Exact dimension with named feature | 2/258 (0.8%) | 96/258 (37.2%) | 2/258 (0.8%) | 96/258 (37.2%) |
| Nearby but failed the strict test | 37/262 (14.1%) | 47/262 (17.9%) | 37/262 (14.1%) | 47/262 (17.9%) |
| Unresolved dimension | 223/262 (85.1%) | 119/262 (45.4%) | 223/262 (85.1%) | 119/262 (45.4%) |

**What improved.** The first run retained both earlier dimension matches
and added 94. At least one dimension matched on 48 of 74 sheets, up from
two. The revised matches comprised 70 clearances, 15 widths, five spans,
four lengths and two thicknesses. No selected height or diameter matched.

**What a correct number means.** We checked all 175 revised readings
against the sheets. The print supported all 175 at their reported locations
with their reported units and level of description. For 47 selected
points the value was right but the required feature was missing. Another
119 had no reading. Some genuine readings lie outside the selected points.
Only an exact feature, value and location match earns credit. A number can
be legible and still be unsuitable for an asset register.

**What regressed.** The revised reader left the revision open on Lower
Thames Crossing PDF page 22, where rendering reached a limit. The first
run gained no title pairs and lost one. Both readers used an application
reference as a drawing number on 11 of 12 M5 junction 10 sheets. Check
the footer and current register. The browser and command-line example
now warn about common application references. The raw standard MCP
readings retain the observed errors.

**Repeating the 106 sheets.** Three earlier requests stopped in the first
batch. The revised reader returned all 106 with seven time warnings,
three on UK drawings and four on US controls.
Both versions completed all 106 with no time warnings when run one at a
time. The individual reads changed three earlier responses and eight
revised ones. Each reader gained one correct title pair and kept exactly
the same dimension matches. Page 22 still lacked its revision. The
[paired repeats](bridge-serial-2026-12-28.json) retain both attempts.

### How far the result travels

| UK subset | Sheets | Correct title pairs | Dimensions before | Dimensions revised | Revised, one at a time |
|---|---:|---:|---:|---:|---:|
| All UK | 74 | 39/71 | 2/262 | 96/262 | 96/262 |
| Bridges only | 64 | 39/61 | 0/203 | 84/203 | 84/203 |
| No known project overlap | 4 | 2/4 | 0/17 | 2/17 | 2/17 |
| Of these, bridge sheets | 2 | 2/2 | 0/12 | 2/12 | 2/12 |
| River Coquet | 3 | — | 0/4 | 0/4 | 0/4 |
| Lower Thames Crossing | 43 | 25/43 | 0/80 | 64/80 | 64/80 |
| M3 junction 9 | 8 | 8/8 | 0/48 | 10/48 | 10/48 |
| M5 junction 10 | 12 | 0/12 | 2/92 | 20/92 | 20/92 |
| M54 to M6 | 4 | 4/4 | 0/21 | 0/21 | 0/21 |
| A47 Blofield | 2 | 2/2 | 0/12 | 2/12 | 2/12 |
| Buttsbury | 2 | 0/2 | 0/5 | 0/5 | 0/5 |

Title pairs here use the revised first run. The subsets overlap. Of 96 matches, 64 came from one recurring Lower
Thames detail. Only four UK pages came from projects without known
overlap. Two matches out of 17 on those pages give little evidence about
other owners. Repeated details on one design are dependent observations.
Treat these as descriptive results on the selected sheets.

The other 32 pages are US imperial controls. Neither version returned
a metric dimension or positive as-built call on them. There were no
positive metric targets on these sheets. This checks for false readings
only. See the [ten public source files and selection rules](bridge-protocol.md#new-sample-for-the-microfilm-reader).

## National Highways

The [original owner benchmark](scan-review.md#national-highways) checks
a fictional handback against public documents. The 43 inputs comprise
28 files, 12 selected pages and three PDF wrappers of TIFFs. Sixteen
drawings have reference readings. The owner test and the separate sheet
extraction test below overlap.

| Owner check | Before | Revised |
|---|---:|---:|
| Correct drawing number | 16/16 | 16/16 |
| Correct revision where printed | 13/13 | 13/13 |
| Missing revision left blank | 3/3 | 3/3 |
| Identified as-built records | 6/7 | 6/7 |
| Overall deck width usable for comparison | 0/1 | 0/1 |
| Deliberate substitutions challenged | 64/64 | 64/64 |

An A34 drawing has an `/AB` suffix with insufficient status evidence.
A reviewer needs the issue history. The separate sheet test scores six
visible indications on these same pages. Three complete documents
exceeded 3 MiB. The 40 other inputs returned partial results. Inspecting
one page at a time from each of the three larger reports gave a partial
result on all 11 selected pages. Three of those reached the OCR time
limit in the batch and none did on the individual repeat.

On the 43 owner inputs the revised run produced 16 OCR time warnings.
The list of questions changed on 13 inputs, though all 64 substitutions
still raised a query. The ten width control decisions were unchanged.
On the individual repeat, the query lists agreed with the baseline
and no owner input reached the OCR time limit.

### Separate sheet extraction

| Measure | Before | Revised | Before, one at a time | Revised, one at a time |
|---|---:|---:|---:|---:|
| Drawing number | 16/16 | 15/16 | 16/16 | 16/16 |
| Revision | 13/13 | 13/13 | 13/13 | 13/13 |
| As-built wording | 6/6 | 5/6 | 6/6 | 6/6 |
| Separate stamp | 3/3 | 2/3 | 3/3 | 3/3 |
| North Dene figures | 11/11 | 0/11 | 11/11 | 11/11 |

Five first attempts reached the revised OCR time limit. On A34 sheet 616
the reader missed both the number and the mark. On the [North Dene
footbridge](<https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010031-000917-Appendix%202.0%20I%20-%20North%20Dene%20Footbridge%20%28WQ%202.0.4%20%26%20WQ%202.0.5%29%20%5B0.1%5D.pdf#page=36>)
it missed the 11 reference figures on pages 36 and 37. Even when recovered,
those numbers have no assigned feature. On the individual repeat the revised
reader located the third stamp, recovered the missing identifier and
matched all 11 figures. No sheet hit the time limit. These examples
show why a discrepancy query alone cannot verify a measurement.

## Historical scans

| Measure | Before | Revised | Before, one at a time | Revised, one at a time |
|---|---:|---:|---:|---:|
| A1 drawing number | 1/32 | 26/32 | 1/32 | 26/32 |
| A1 revision | 4/26 | 25/26 | 4/26 | 25/26 |
| A1 number and revision | 1/26 | 25/26 | 1/26 | 25/26 |
| A1 dimensions | 0/15 | 9/15 | 0/15 | 13/15 |
| A1 named features | 0/13 | 7/13 | 0/13 | 11/13 |
| Coquet number | 0/15 | 14/15 | 0/15 | 14/15 |
| Coquet stamp | 0/15 | 15/15 | 1/15 | 15/15 |
| Coquet dimensions | 0/11 | 6/11 | 0/11 | 6/11 |
| Full 46-sheet retest | 0/138 | 94/138 | 0/138 | 94/138 |

All 25 correct A1 pairs on the revised first run came from OCR. It
returned no wrong pair and pointed to all 20 amendment entries. Those
entries received no current as-built status. Time limits affected 24 of
the 32 pages. The nine matched dimensions occurred on two sheets.
On the individual repeat none reached the time limit. All four
selected widths on PDF page 58 of the first A1 report were recovered,
bringing the dimension total to 13 of 15. The two misses on Eighton
Lodge page 42 remained. Title pair accuracy was unchanged.

**Degraded A1 copies.** On the same 32 sheets, title matches rose
from 1 to 16 of 26 on monochrome copies and from 1 to 16 on faint copies.
On faint, blurred and tilted copies the change was 0 to 9 of 26.
Neither version matched any of the 15 dimensions on any of these three
sets. The revised reader reported 18, 17 and 28 time warnings respectively.
All of these checks returned a response. Successful processing and
readable detail are different tests.

## Try a public drawing

Follow the [one-page instructions](../ASSET_ASSURANCE.md#check-a-bridge-report).
Count covers when entering a PDF page. Keep the original alongside the
highlights. The two worked examples were used in development.

### Eighton Lodge

Open [PDF page 53](<https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010031-000942-Appendix%202.0%20J%20%20Eighton%20Lodge%20North%2C%20Slip%20Road%20and%20South%20Underbridges%20%28WQ%202.0.4%29.pdf#page=53>).
Check drawing `602/B/300`, revision `AC` and the millimetres note.
The first pass found all five selected points. It linked 5,700 mm to
headroom, 160 mm to thickness and 7,300 and 11,000 mm to carriageway
widths. It kept 27,930 mm unassigned. Follow the endpoints before using
that figure. On page 42 the reader missed two of six selected points,
including 6,250 mm headroom. The first run also missed
four selected widths on a different drawing. All four appeared on the
individual repeat.

### River Coquet

Open [PDF page 227](<https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010059-000672-Environmental%20Statement%20Appendix%2011.2%20-%20Ground%20Investigation%20Report%20Part%20A.pdf#page=227>).
Compare `534/C/71ZA` with the suffix in the title cell. Look for the
AS CONSTRUCTED mark and check the three thicknesses of 50, 40 and
60 mm. A 175 mm kerb height was legible but fell outside the location
tolerance. The suffix on page 229 stayed unresolved.

On 15 familiar Coquet scans the revised first pass found 14 complete
numbers, all 15 separate stamps and six of 11 selected dimensions. On
**three new scans** of the same bridge it found one number, no stamp
and none of the four selected dimensions. There was no current revision
cell to grade. The separate archive retest below followed this failure.

## Processing failures

Across **5,693 paired inputs**, an extraction or assurance call stopped
on **250 before and one after**. These counts include repeated sheets,
transformed copies and four copier controls. The before run had 225
extraction stops and 237 assurance stops. Those counts overlap. We counted
an input once if extraction stopped or if the assurance test did not
produce any questions about the deliberate mismatch.

A reader can return a question even after OCR misses most of a page.
**749 revised inputs** carried an OCR or document time warning. The
earlier reader reported no such warnings and could fail outright.
Separate image and linework limits can also apply. The table below
isolates the earlier benchmark, excluding the four copier controls.

| Input | Count | Before, extract / assure | Revised, extract / assure | Either before | Either revised | First-run time limits before → revised |
|---|---:|---:|---:|---:|---:|---:|
| Originals | 1,240 | 2 / 2 | 1 / 1 | 2/1,240 (0.2%) | 1/1,240 (0.1%) | 0 → 93 |
| Monochrome | 899 | 28 / 30 | 0 / 0 | 31/899 (3.4%) | 0/899 (0.0%) | 0 → 125 |
| Faint | 899 | 39 / 44 | 0 / 0 | 46/899 (5.1%) | 0/899 (0.0%) | 0 → 48 |
| Blurred, tilted and faint | 899 | 68 / 68 | 0 / 0 | 73/899 (8.1%) | 0/899 (0.0%) | 0 → 102 |
| Three copies together | 2,697 | 135 / 142 | 0 / 0 | 150/2,697 (5.6%) | 0/2,697 (0.0%) | 0 → 275 |
| All earlier inputs | 3,937 | 137 / 144 | 1 / 1 | 152/3,937 (3.9%) | 1/3,937 (0.025%) | 0 → 368 |

On these earlier inputs the revised reader returned results on all
152 previously interrupted inputs. On 41 of those it reported a time
limit. One previously returned sheet stopped on the revised run,
`more-27-3@30` in the stamp set. The worker stopped without a result.
The sheet contains a large compressed image. The recorded error does
not establish the cause. Both original documents that had stopped
under the earlier reader returned results.

### One request at a time

For [every input where either version stopped](bridge-additional-stops-2026-12-28.json),
we compared the same two versions on the same bytes again. Each input
appears once below. The 251 comprise 42 from a preselected diagnostic,
eight from complete drawing sets and 201 further cases.

| Checks on the same 251 inputs | Earlier reader | Revised reader |
|---|---:|---:|
| Stopped in the batch | 250 | 1 |
| Time warning in the batch | 0 | 86 |
| Stopped when read individually | 2 | 0 |
| Time warning when read individually | 0 | 0 |

The earlier reader still stopped on `release/rs-z2-3@32` and
`stamps/aux-202@100`. The revised reader completed both using PDF
text with rendering limits. It read the second title correctly. On the
first, it included `P01` at the end of the number as well as in the
revision field. This counts as a wrong pair. The interface now flags
such suffixes without altering either field. The stamp sheet that had
stopped in the revised batch returned a possible mark on repeat.
Its status remained unverified. The large batch difference
cannot be attributed to the software alone. Concurrency, image limits
and timing affect the result. This repeat targets difficult cases and
does not estimate failure rates for a new project.

[Read several pages in sequence](../ASSET_ASSURANCE.md#check-several-pages-in-sequence)
to retain a record per sheet. A separate check of the new command
recovered four readings and a dispute on Eighton Lodge page 42, five
readings on page 53, and seven and five unassigned readings on North Dene
pages 36 and 37. These are output counts. The benchmark grades 11
selected North Dene positions.

A later client update interrupted a development repeat after 42 of
88 inputs had printed grades. We repeated the full group. All
[42 partial grades](bridge-diagnostic-interruption-2026-12-29.json)
agreed with the completed group.

**Computer restart.** During concurrent testing the host restarted.
We reran all 15 unfinished groups in full. The new 106-page comparison
was already complete. The [surviving log](bridge-host-interruption-2026-12-28.json)
has title or status grades for 671 of 1,211 planned inputs. At least one
grade changed for 84 of the 671. On the 570 logged with the revised
reader, 71 changed. Correct pairs went from 59 to 72 of 388 eligible
sheets and wrong pairs from four to five. Spurious as-built indications
rose from one to two. The log lacks processing outcomes, dimensions and
warnings. Only the completed groups enter the tables. The figures are
sensitive to load and the surviving log cannot establish how many calls
stopped before the restart.

A time warning can accompany correct readings or missing evidence.
Keep the original response and warnings. Retry a single page on an idle
machine, then compare each result to the source. If the page cannot be
rendered, ask for the native issue or a better scan. Never infer that a
missing label proves the absence of a hazard or confirms a handback.

## Archive check

[Try two examples](../ASSET_ASSURANCE.md#archive-marks) ·
[Separate protocol](bridge-protocol.md#additional-archive-checks) ·
[Scored records](bridge-small-drawings-2026-12-28.json)

After reviewing the errors, we added an optional search. On 250 **retested**
sheets it found the individual footer numbers on all 12 M5 plans, all three
National Highways reference stamps, all 15 earlier Coquet stamps and two
of the three later ones. The large raster on Coquet page 222 prevented
that check. These suggestions cannot replace the observed first results.

In the 42-sheet stamp set it also found printed wording at 21 of 24
reference locations and elsewhere on three sheets, including a watermark.
A phrase does not identify a stamp frame. All 250 requests returned a
partial response. Frame checks were skipped on 158 and reached dense
linework on 37 more. Rendering limits applied on 23 pages. Warnings
can overlap.

### Further drawings

| Additional selection | Before | Revised standard | Separate archive check |
|---|---:|---:|---:|
| Eight pages from six UK reports | 0/9 | 0/9 | 1/9 on retest |
| Seven viaduct diagrams and 12 historical plans | 0/44 | 0/44 | 21/44 on retest |
| Further 22 viaduct diagrams | 0/292 | 0/292 | 19/292 first, 65/292 on retest |

All 49 standard checks returned mismatch queries for both versions.
The first eight pages included a 3.0 m path width at Ely that the archive
check located. The two Highways Agency inspection sheets produced
rotation guides only. On the seven sideways viaduct diagrams the archive
check first returned no figures. After development it found the unit note
on all seven and matched 21 of 44 selected positions. The 12 historical
plans reached the linework limit.

On the **22 further pages** from the same Cairngorm report the archive
check located the note on ten pages. It returned 22 figures on nine
pages. We verified each against the original. Three fell outside the
selected set, leaving 273 selected points unresolved. Use the note and
tick marks to check which feature each number describes.

The optional archive check now reads crowded labels again with a
closer crop. In one example, a sloping tick made a printed 115 look
like 415. A second view kept that error out. On the **same 22 pages**
the retest found 65 of 292 selected figures on 19 sheets. It gained 47
matches and lost one 200 mm reading on page 269. We inspected all 70
readings against the sheets and general notes. Five were genuine values
outside the selected points. The other 227 selected positions still
need manual review. This measures reading digits with a unit note.
It gives no evidence that the software can assign features to these figures.

### More archive controls

On [36 additional pages](bridge-records-2026-12-28.json), both standard
versions returned queries on every page. Both missed the two handwritten
UK thicknesses and two UK title pairs. Neither returned a metric value
on seven imperial New Zealand sheets. Both missed the five selected
points on two metric sheets and the seven on a separate plan. That
plan and eleven annotated versions are one design. The two readers
located all twelve stamps on those versions and read eight title pairs.
Counting the copies as independent drawings would overstate reliability.

On the three distinct imperial pages with frames, each standard version
located one. The optional search initially located none. After review,
the optional search located two of three and also found the mark on a
second copy of one sheet. The [327-page archive replay](bridge-archive-repeat-2026-12-28.json)
had no stops. Results on the original 250 pages and the next 19 pages
were identical. Keep optional results out of the main totals.

### Historical plans and bridge options

On [28 further pages](bridge-addendum-2026-12-28.json) the two standard
readers each returned questions on all 28. Both matched three of 11
graded title pairs, all on A83 options. Both missed all 48 selected
dimensions and the unframed record heading on a New Zealand detail.
The ten historical railway plans had no graded title pairs. Four hit
the archive linework limit. There is no evidence here that the reader
can recover railway dimensions from these plans.

Eight Forth Road Bridge sheets exceeded the ordinary image limit.
The optional archive tool stopped on those eight. Restricting it
to two title areas recovered six pairs on the [first replay](bridge-plot-recovery-2026-12-28.json).
The other 347 responses were unchanged. A further reading at another
resolution brought this to eight of eight on the final replay.
These are retests of the same pages.

### A second set of Forth plots

We then used [all 27 Appendix B drawings](bridge-plots-2026-12-28.json)
from the same programme. The sheets were new. Their layout was familiar.
The selected dimensions are the main spans of proposed designs.

| Check on 27 drawings | Stopped | Correct number and revision | Main spans located |
|---|---:|---:|---:|
| Earlier standard | 0 | 9/27 | 0/10 |
| Revised standard | 0 | 9/27 | 0/10 |
| Separate archive check on first exposure | 18 | 0/27 | 0/10 |
| Archive retest after development | 0 | 23/27 as labelled | 9/10 |

The [first comparison](bridge-plot-check-2026-12-28.json) includes two
versions of the optional check. Both stopped on the same 18 compressed
plots. Both standard versions flagged those pages as limited. After
review we added a check for compressed image strips, two readings of
the printed title or note and a check on the corresponding number cells.
On the [retest](bridge-plot-retest-2026-12-28.json) we verified all four
returned span titles and five tower notes against the original plots.
The 660 m title on sheet 011 was missed. Eighteen pages allowed only
small crops and skipped stamp checks. Two other plots reached the stamp
search limit. These option labels cannot establish a constructed span.

**Scoring correction.** Both number cells on sheet 481 show S/481.
The locked label says D/481. Reviewing all 27 lower title blocks gave
**24/27** correct pairs after that correction. The other three were
unresolved. The correction changes neither standard score. The
[protocol](bridge-protocol.md#additional-archive-checks) describes
the error and retains the original mark.

## Earlier tests and limits

These are development retests against the same earlier reader. They
do not expand the 74-sheet UK test. [Selection and exclusions](bridge-protocol.md#which-material-was-unseen)
explain why a trial can include more pages than the table shows.

| Retested selection | Sheets | Both fields correct | Exact dimensions | Named features | Revised readings supported |
|---|---:|---:|---:|---:|---:|
| Earlier UK drawings | 122 | 56 → 60 of 97 | 8 → 101 of 101 | 8 → 93 of 93 | 158/158 |
| Line drawings | 24 | 10 → 11 of 12 | 8 → 35 of 71 | 0 → 31 of 51 | 72/72 |
| Further field test | 27 | 13 → 13 of 18 | 5 → 63 of 110 | 2 → 55 of 97 | 117/117 |
| 30-sheet trial | 20 | 7 → 8 of 13 | 1 → 50 of 66 | 1 → 37 of 42 | 94/94 |
| 44-sheet trial | 40 | 11 → 24 of 35 | 0 → 88 of 117 | 0 → 53 of 79 | 223/223 |
| Archive test | 61 | 29 → 35 of 52 | 0 → 108 of 268 | 0 → 106 of 250 | 213/214 |
| 67-sheet trial | 67 | 30 → 41 of 57 | 4 → 91 of 131 | 0 → 87 of 124 | 306/306 |
| Coquet and three other groups | 46 | 21 → 23 of 31 | 0 → 94 of 138 | 0 → 94 of 135 | 115/115 |

The table gives the UK selection where a trial also contained
international controls. The final column counts supported *returned*
readings, including readings beyond the reference points. It does not
measure how many details were missed. On the A428 engineering sections,
PDF page 5, we could not confirm the reported 28,700 mm width at the
reported location. We kept it as an exception. The line drawing retest
gained 31 matches and lost four. Repeating it individually still lost the
same number of matches.

Two earlier comparisons also illustrate why we kept the reference
history. The first 73 UK drawings had 41 → 56 correct title pairs out
of 57 and 2 → 103 dimension matches out of 106. The 104 UK confirmation
drawings had 52 → 80 of 102 pairs and 7 → 81 of 134 dimensions.
The [transcription review](bridge-label-review-2026-12-27.json)
identified a disputed revision and an extra zero in the reference
for 11 Blackthorn plans. Correcting the latter gives 91 of 102 revised
pairs. The primary scores retain the original labels.

The earlier `audit` and `final` tests also lost title matches, from
22 to 19 of 31 and 16 to 15 of 31 respectively. Three transformed sets
of the release drawings each produced one extra false as-built call.
A returned question or a better dimension count cannot establish
which issue is current.

[Rebuild the local results viewer](bridge-protocol.md#check-the-results-without-the-drawings)
to inspect the before and after readings, warnings and source links.
These checks used public copies, selected reference points, fictional
discrepancies and one visual review process. They lack independent
adjudication. They do not establish current condition, contract compliance
or safe clearance. Obtain the controlled drawing, survey or inspection
evidence and the owner's decision before changing an asset record.
