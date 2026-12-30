# Can Groundwork read the right drawing and dimension?

**Use the reader to point to a detail. Check the original before using it.**
On 92 new National Highways sheets, the revised reader got both the
drawing number and revision right on **84 sheets**, up from **80**.
It found **eight of 13** selected dimensions, up from **none**. The eight
were all A66 clearances. The reader missed every selected width and height
in this test.

[Check the evidence](bridge-sheet-protocol.md) ·
[Use Groundwork](../ASSET_ASSURANCE.md#inspect-a-drawing) ·
[Another 28 drawings](#another-28-drawings) ·
[35 new sheets](#35-new-sheets) ·
[27 more sheets](#27-more-sheets) ·
[M54 and Thickthorn](#m54-and-thickthorn) ·
[A27 and Lower Thames Crossing](#a27-and-lower-thames-crossing) ·
[32 unseen plans](#32-unseen-plans) ·
[Original PDF dimensions](#checking-dimensions-on-the-original-pdf) ·
[Coquet copies](#coquet-copies) ·
[First tests by round](#first-tests-by-round) ·
[Previous study](bridge-review.md)

## New National Highways drawings

The first comparison used the [previous reader](https://github.com/cona8888/uk-data-mcp-servers/tree/4ce27e6f24c7f517313db627ae854c059b5b951e)
and the [revised reader](https://github.com/cona8888/uk-data-mcp-servers/tree/86bfd5a7b4de7fcbeb855c4db3a18213689c5da9)
on the same bytes. The 20 files cover A19 Downhill Lane, the A66 and
Lower Thames Crossing. All 92 drawing numbers were new to these trials.
The schemes were familiar. The [locked comparison](bridge-sheets/prospective.json)
also contains two separate tests on the A303 and A83.

| Check | Earlier | Revised | What to check next |
|---|---:|---:|---|
| Correct drawing number | 88/92 | 91/92 | One A66 number still missing |
| Correct revision | 81/92 | 85/92 | Read the entire printed cell |
| Both fields correct | 80/92 | 84/92 | Four gains, no correct pair lost |
| Wrong pairs among complete answers | 3/83 | 6/90 | More complete answers also produced more wrong answers |
| Exact dimensions | 0/13 | 8/13 | Only ten sheets had selected dimensions |
| False as-built calls | 0/92 | 0/92 | No positive example in these 92 |
| Pages with a time limit | 0/92 | 4/92 | A returned page can still be incomplete |
| Stopped extraction or mismatch check | 0/92 | 0/92 | Both versions raised all 92 mismatch queries |

### Where the mistakes occurred

* **Titles.** On the 85 PDF inputs, the revised reader got all 85 revisions
  and 84 complete pairs right. Seven oversized pages were supplied to
  both readers as single monochrome TIFFs. The revised reader got all seven
  drawing numbers, six wrong revisions and one blank revision. Across all
  92 sheets the wrong revision count rose from five to six. A missing
  number or issue can conceal an incorrect companion field.
* **Clearances.** Eight of nine matched on six sheets. The five
  missed targets in the 13-point test were one 5.7 m clearance, two separation
  widths and a [3,500 mm clear width and 1,800 mm parapet height on A19 page 16](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010024-000102-TR010024_APP_2.6%20-%20Engineering%20Drawings%20and%20Sections.pdf#page=16).
  Two separate expressions containing *S* are outside the totals. A base
  term cannot establish a total clearance.
* **Units and source.** The revised reader returned eight numbers in this
  panel. All eight agreed with print, location, feature and units. All
  came from PDF layout. This test provides no evidence of an OCR gain
  on dimensions.

Open the [A2/M2 key plan on PDF page 17](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010032-005845-National%20Highways%20-%20Other-%202.9%20Engineering%20Drawings%20and%20Sections%20Volume%20C%20%28A2%20M2%20and%20A2%20mainline%20plan%20and%20profiles%29_v2.0_clean.pdf#page=17).
The issue box reads **P02**. A separate OCR check of the converted page
returned **02**. On [another key plan](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010032-005759-National%20Highways%20-%20Other-%202.9%20Engineering%20Drawings%20and%20Sections%20Volume%20A%20%28A122%20LTC%20plan%20and%20profiles%29_v6.0_clean.pdf#page=17)
it returned **05** for **P05**. Groundwork now flags digits-only OCR
revisions for a prefix check. Choose **Locate on sheet** to check the
left and right edges of the revision cell. The warning leaves the
candidate and benchmark scores intact. Confirm the current issue against
the owner’s register.

### Can the original PDF recover a lost letter?

**Yes, on all seven oversized Lower Thames Crossing sheets in this test.**
Try [Check PDF title](../ASSET_ASSURANCE.md#check-the-title-on-the-original-pdf)
on the A2/M2 example above. The source check reads **P02** directly from
the embedded text beside the paper size. It retains the separate drawing
number and highlights any disagreement with a standard reading of that PDF.

This is a [follow-up on known pages](bridge-sheets/source-titles.json).
It uses the original PDF even when a single page is too large for the
standard reader. The first-use comparison above still counts the six wrong
TIFF revisions and one omission. This test measures access to a different
source of evidence. It cannot show improved OCR.

| Original PDFs | Correct suggestions from the separate text check |
|---|---|
| Lower Thames Crossing | 17 of 71 pairs, including all seven oversized sheets |
| A303 | All 38 revisions, including the two oversized sheets. No false drawing numbers. |
| A19 and A66 | Seven of 21 revisions and no individual numbers |
| Other 52 sheets | No suggestions |

All 17 suggested numbers and 62 revisions matched the reference.
**122 of 139 eligible pairs remained incomplete.** The other 43 sheets
had no individual number or no revision to score. Map labels away from
the title caused three early abstentions. Thirteen files stopped on
conflicting PDF opening settings. The [first run](bridge-sheets/source-titles-first.json)
is retained. The second run recovered three revisions and flagged all
13 files for a layer check, leaving their fields unresolved. There were
no processing stops on the second run.

## Another 28 drawings

The same two automatic readers then saw [28 further drawings](bridge-sheets/further.json)
from eight files. These pages were [reserved before testing](https://github.com/cona8888/uk-data-mcp-servers/commit/d3efb01c9ad5797ca69244d51402bee18ac739c9).
On the 23 National Highways sheets, exact dimensions rose from **24 to
39 of 66**. Only nine pages carried targets. The remaining five drawings
are from Gloucestershire County Council. Each group tests a different
question and stays separate from the 92-sheet results.

| Automatic check | Sheets | Exact dimensions, earlier → revised | Correct title pairs, earlier → revised |
|---|---:|---:|---:|
| [M25 junction 28](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010029-000694-TR010029_M25_%20j28_2.8%281%29_Engineering_drawings_and_sections%20.pdf#page=35) | 8 | 22 → 33 of 60 | 8 → 8 of 8, shared number |
| Lower Thames Crossing land plans | 10 | No targets | 10 → 10 of 10 |
| [A428 section](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010044-000214-TR010044_A428_Black_Cat_to_Caxton_Gibbet_Improvements_5-2_Consultation_Report_Appendix_M_Part_1_4.pdf#page=21), A12 and Walsgrave | 5 | 2 → 6 of 6 | 3 → 5 of 5 |
| [M5 junction 10](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010063-001118-TR010063_10.33_engineering_drawings_and_sections.pdf#page=16) | 5 | 6 → 18 of 55 | 0 → 0 of 4 against original reference |

* **M25.** The revised reader found 31 of 40 widths and two of nine spans.
  It missed all ten clearances and the height. On pages 37 and 39 it
  located five more numbers but could not say they were spans. These are
  five incorrect results under the strict test. The other 22 positions
  lacked a reading. All eight title boxes repeat the same number and
  issue. Check the name of the structure and sheet number as well.
* **A428.** The new matches were four 1 m hard strips. Both versions
  located both 7.3 m carriageways. All six positions are on a single
  sheet. OCR recovered both title pairs on the [two oversized Walsgrave drawings](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010066-000224-2.6%20General%20Arrangement.pdf#page=8)
  supplied as monochrome copies.
* **M5.** The revised reader found 17 of 38 widths, one of eight
  clearances and none of the nine spans. Both extraction and mismatch
  checks stopped on page 20 with both readers. All 15 positions on
  that sheet remain in the denominator. The revised reader left the blank
  River Chelt number empty. The baseline supplied a number there.
  Two reference errors affect the M5 title comparison. See the
  [separate footer review](#after-inspecting-the-missed-layouts).
  The automatic receipts store grades rather than the raw title values,
  so these first attempts cannot be rescored from the grades alone.

The printed value, units and position supported all 58 earlier and 76
revised suggestions, including 14 outside the selected positions in each
run. All were read from PDF text. Five revised suggestions lacked the
required span label, and no off-target suggestion earns credit. Neither
reader made a false record call on these 28 negative controls.

## 35 new sheets

I [recorded the answers](https://github.com/cona8888/uk-data-mcp-servers/commit/5b9a657fc934bae85493ff56a20b16092102dabc)
for 35 more drawings from 15 files before running either reader.
On the 21 National Highways sheets, the [paired test](bridge-sheets/source-trial.json)
found **16 correct title pairs, up from eight**. Both readers got 16
drawing numbers. Correct revisions rose from 12 to 20. All eight gains
were on [one A66 section series](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010062-001542-NH-EX-7-30-ISH3-Post-Hearing-Submission-Appendix-B-Engineering-Cross-Sections-15167-2.pdf#page=7).
The revised reader still left five pairs incomplete. One was a monochrome
copy. The [four A1 options](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010059-000998-7.8.3%20Appendix%20GEN.3%20Junction%20Drawings%20WQ%20GEN.1.33.pdf#page=3)
have a space within each number. Neither version returned those numbers.

| Group | Sheets | Correct pairs, earlier → revised | Exact measures, earlier → revised | Separate PDF check, exact measures |
|---|---:|---:|---:|---:|
| National Highways | 21 | 8 → 16 | 0 → 5 of 5 | 5 of 5 |
| Gloucestershire, M5 | 2 | 0 → 0 | 0 → 0 of 3 | 0 of 3 |
| Portishead rail | 6 | 0 → 0 | 4 → 0 of 7 | 0 of 7 |
| Transport Scotland, A9 | 2 | 2 → 2 | 0 → 0 of 15 | 0 of 15 |
| Council sections without local units | 4 | 2 → 4 | No targets | No targets |

* **Only two underpasses supplied the five National Highways dimensions.**
  Three A66 profiles repeat [4.3 m at Spitals and 4.65 m at Priest Lane](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010062-002564-HE615324-BBA-HAC-004_AL_SCHEM-DR-CH-301001_P02.pdf#page=1)
  in different combinations. These are printed minima. The [Marton Bridge](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010062-002578-HE615324-BBA-HAC-004_AL_SCHEM-DR-CH-301023_P01.pdf#page=1)
  expression includes an extra term. Neither reader reduced it to 5.7 m.
* **The revised reader lost evidence on the rail sheets.** The PDF
  search layer on all six is invisible. The earlier reader used those
  positions to report four [platform widths](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR040011-001592-_DOC_169557549%281%29_2.8.1%20to%202.8.10%20Engineering%20Sections%20Version%202.PDF#page=3).
  The revised reader withheld the hidden text. It also lost both
  [Trinity footbridge numbers](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR040011-001593-_DOC_169557551%281%29_2.15%20to%202.17%20-%20Trinity%20Footbridge%20plans%20Version%202%20%281%29.PDF#page=3)
  on pages with rendering limits. Correct drawing numbers fell from six
  to four. Both readers missed all six revisions. Two revised reads
  reached an OCR time limit. A note about another structure's records
  triggered no false as-built call.
* **Visible figures still need inspection.** The two M5 sheets exceeded
  the single-page limit and both readers used monochrome copies. One
  [clearance](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010063-001322-Gloucestershire%20County%20Council%20-%20Any%20further%20information%20requested%20by%20the%20ExA%20under%20Rule%2017%20of%20The%20Infrastructure%20Planning%20%28Examination%20Procedure%29%20Rules%202010%209.pdf#page=14)
  runs between existing ground and finished road level. The [A9 sections](https://www.transport.gov.scot/media/40305/43-b2103501-hw-4100-dr-002.pdf#page=1)
  have searchable titles but their width chains are outside the text layer.

The [separate PDF check](bridge-sheets/source-dimensions-fresh.json)
found the same five A66 positions as the revised reader. **It added no
matches here.** The [PDF title check](bridge-sheets/source-titles-fresh.json)
got six complete pairs and ten individual revisions correct, with no
wrong values. The other 29 pairs stayed incomplete. Both checks left
all three oversized sheets unresolved. This first test offers much less
evidence for the extra checks than the 210 development sheets below.

Each standard version returned 35 extractions and raised all 35
deliberate mismatch queries. No version made a false status call. None
of the 35 had a positive stamp. No figure landed at any of 19 selected
positions without a local unit or the three compound or conditional
positions. I compared all 14 earlier and 12 revised readings with print,
including 17 outside the selected points across the two readers. All
matched print, including seven unassigned numbers per reader. A number
without a feature cannot establish a width.

## 27 more sheets

The next [paired trial](bridge-sheets/width-trial.json) used
[27 sheets reserved before the runs](https://github.com/cona8888/uk-data-mcp-servers/commit/b46071fbf945cf495f7489d19f94431cf919cfbd).
The best result was the **A46 title block**. The most important gap
was the **A96 cross section**. No reader recovered a selected width
in this first test. All 27 pages were negative for as-built status and
neither standard reader made a false call.

| Group | Sheets | Exact number and issue, earlier → revised | Exact widths |
|---|---:|---:|---:|
| [A46 Newark](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010065-001175-2.5%20General%20Arrangement%20Plans_CLEAN.pdf#page=6) | 8 | 1 → 8 of 8 | No targets |
| [M54 key plan](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010054-001007-TR010054_M54_2-5_General.pdf#page=4) | 1 | 0 → 0 of 1 | No targets |
| [Lower Thames Crossing](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010032-003230-National%20Highways%20-%20Other-%209.58%20Engineering%20Cross%20Sections.pdf#page=8) | 7 | 3 → 7 of 7 | No targets |
| [Portishead station](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR040011-001595-_DOC_169557550%281%29_2.11%20to%202.14%20Portishead%20Station%20Plans%20Version%202.PDF#page=3) | 5 | 0 → 1 of 5 | No targets |
| Two A9 profiles and two council details | 4 | 2 → 2 of 3 | 0 → 0 of 1 |
| [A96 presentation](https://www.transport.gov.scot/media/45299/view-appendix-e-part-5.pdf#page=7) and [report figure](https://www.transport.gov.scot/media/45338/view-appendix-k.pdf#page=16) | 2 | No eligible pairs | 0 → 0 of 40 |

**National Highways.** Correct numbers rose from 11 to 15 of 16,
revisions from 5 to 16 and complete pairs from 4 to 15. Neither version
returned a wrong complete pair. Thirteen pages were supplied as identical
monochrome copies to both readers because the individual PDFs exceeded
3 MiB. Two earlier reads and one revised read reached an OCR time limit.
This includes the M54 sheet on both runs. All 16 mismatch tests raised
a query. No extraction or assurance check stopped. On Lower Thames,
three numbers are also printed on other sheets in the same file. Check
the section letter before matching them to a record.

**Other owners.** On the rail drawings, the revised reader gained one
complete pair but lost the number on page 4. It also withheld two
supported 130 m platform lengths shown in different views. Neither
reader split a two-axis clearance into independent figures. The revised
reader reached an OCR time limit on the [Bracknell detail](https://www.bracknell-forest.gov.uk/sites/default/files/2021-08/footways-and-paved-areas-concrete-flags-and-stone-paving.pdf).
The missed footway width is a minimum, with units in the notes.

**Separate checks.** On the original PDFs, the
[title check](bridge-sheets/source-titles-width-trial.json) got two
Lower Thames pairs and both A9 pairs. It withheld the other 20 eligible
pairs. The [dimension check](bridge-sheets/source-dimensions-width-trial.json)
returned no figures. The first [visible width check](bridge-sheets/printed-widths-fresh.json)
returned no title pairs or widths. It reached render limits on three rail
sheets, both A9 profiles and one A96 illustration. All six remain in
the scores. On [261 development sheets](bridge-sheets/printed-widths.json),
the same tool had matched 19 of 288 selected widths and 11 of 214 title
pairs. Those 19 widths were confined to the earlier A9 and Portishead
examples. They give no estimate of success on new layouts.

### Rereading the two A96 figures

The [second visible width check](bridge-sheets/open-sections.json) matched
**40 of 41** after development on these same 27 sheets. Every gain came
from two Transport Scotland illustrations. This is evidence of a fix on
two layouts. It does not estimate performance on unseen National Highways
drawings. The Bracknell minimum was missed, five pages still reached
render limits and no title pairs were returned.

* [Cross sections, page 7](https://www.transport.gov.scot/media/45299/view-appendix-e-part-5.pdf#page=7).
  The upper 12 components sum to the printed **26.1 m** minimum.
  The lower **20.95 m** refers only to the three widths between fences.
  Adding the other three components to that subtotal would change its
  meaning. Both captions and all 18 component positions matched.
* [Junction, page 16](https://www.transport.gov.scot/media/45338/view-appendix-k.pdf#page=16).
  The 19 printed components sum to **44.3 m**. The overall arrow reads
  **47 m**. Groundwork reports all 20 labels and warns that the components
  cover less than the full extent. Check the witness lines and structures
  against the drawing. No feature has been assigned the difference.

### Two issues of the same drawing

The [separate issue check](bridge-sheets/additional-issues.json) compares
[revision 1](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010016-000402-A63%202.7%20Drainage%20Engineering%20Drawings%20%28Clean%29%20.pdf#page=16)
and [revision 2](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010016-000722-Highways%20England%20-%202.7%20Drainage%20Eng%20Drawings%20%28Clean%29.pdf#page=16)
of the same A63 drainage drawing. Both readers returned the correct
number and revision twice. Both sheets contain two notes about missing
as-built records. Neither reader reported a stamp. One issue was
already a wording control, so these results stay outside new-sheet totals.
On a [separate M6 section](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010062-001543-NH-EX-7-30-ISH3-Post-Hearing-Submission-Appendix-G-M6-Junction-40-Typical-Sections-15167-3.pdf#page=3),
the revised reader recovered P02. Both left the labelled carriageway
and verge widths unknown. There are no numerical widths on those lines.

## M54 and Thickthorn

The next two tests used **new drawing numbers from familiar schemes**.
We locked [30 sheets](https://github.com/cona8888/uk-data-mcp-servers/commit/eefe8ab227302fdcd4ccdee1fa4af6170de3f88a)
and [seven further sheets](https://github.com/cona8888/uk-data-mcp-servers/commit/a1a80bce28d7cc80d2622872941b06f5e52c6c55)
before running each set. Neither standard reader gave a wrong complete
pair, called a false as-built mark or stopped a check. The samples had no
positive as-built marks.

| Standard MCP, both versions | Correct pairs | Correct labelled dimensions |
|---|---:|---:|
| [M54 classification plans and appendix](bridge-sheets/grid-trial.json) | 11/21 | None selected |
| A5, A7, A96 and six Sheriffhall structures | 7/7 | 0/27 |
| [A47/A11 Thickthorn](bridge-sheets/structure-trial.json) | 7/7 | 0/83 |

The two A5 and A96 pages had no complete reference pair. On the
[Sheriffhall rail bridge](https://www.transport.gov.scot/media/47098/figure-430-rail-bridge-general-arrangement-sheet-1-of-2.pdf)
both standard readers located **32,895** and **26,010 mm**. Neither
assigned them to the rail extensions. Both failed the length test.
All 25 other positions on this group were widths. The two excluded
blurred A96 positions and the compound A7 note drew no suggestions.

**Did the new PDF check transfer?** On the 30 sheets it rose from
[7 of 28](bridge-sheets/grid-numbers-first.json) to
[19 of 28](bridge-sheets/grid-numbers.json) pairs with no wrong pair.
All 12 gains were on the M54. The check read all 11 classification
plans and appendix page 9 from the original PDFs. These include two
oversized pages supplied to the standard readers as TIFFs. The separate
PDF check missed page 35 which the standard reader read correctly.
Eight M54 pages reached a standard OCR time limit before and seven
after. The PDF text result measures a different way to read the sheet.

**What still failed?** On the seven [Thickthorn designs](https://nationalhighways.citizenspace.com/he/a47-a11-thickthorn-junction-improvement/results/schemeassessmentreportappendix2018part2.pdf#page=29),
both versions of the PDF title check found six numbers and only
[one complete pair](bridge-sheets/structure-numbers.json). The separate
PDF dimension check suggested nothing on either the
[30 sheets](bridge-sheets/grid-dimensions.json) or the
[seven designs](bridge-sheets/structure-dimensions.json). None of the
eight missing digits on the latter sheets caused a false suggestion.
Both versions of the visual width check missed all
[25 widths](bridge-sheets/grid-widths.json) and all
[58 further widths](bridge-sheets/structure-widths.json). Two render
limits affected the first group, including the A5 section. Common
formats and repeated labels make the counts sensitive to one layout.

## Other new sheets

These controls use different drawing conventions. None adds positive
stamp evidence to the 92-sheet comparison.

| Separate test | Sheets | Correct pairs, earlier → revised | Exact dimensions, earlier → revised |
|---|---:|---:|---:|
| A303 application figures | 38 | No individual drawing number | 0 → 4 of 12 |
| Transport Scotland A83 | 23 | 12 → 12 of 23 | 0 → 14 of 89 |
| Four other UK projects | 24 | 1 → 1 of 20 | 33 → 37 of 146 |

**A303.** Both versions left all 38 drawing numbers blank, as expected
for these shared application references. Both missed all 38 printed P02
revisions. Both also returned an unassigned 115.9 m map level on
[page 16](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010025-000211-6-2_ES-Figure_2.2_PlanAndProfile.pdf#page=16).
That figure is outside the targets and unsuitable as a structural dimension.
The four exact matches were clearances on four pages.

**A83.** All 14 exact matches were widths on just three pages. Both readers
also located 26 correct values without the required feature label, including
23 spans. Those 26 earn no credit. Forty-nine targets had no nearby
reading. These [design options](https://www.transport.gov.scot/media/53674/5-of-5-volume-2-engineering-drawings-dmrb-stage-2-a83-access-to-argyll-and-bute.pdf)
include repeated details.

**Four other projects.** In this [separate test](bridge-sheets/regional.json)
there was no known project overlap. Only one drawing number matched
on 24 sheets. Eighteen of 20 eligible revisions matched with both readers.
The revised reader returned 46 readings, including nine outside the
chosen points. The print supported all 46. Four pages reached a raster
limit. The following rows account for all 146 targets.

| Project | Sheets | Earlier | Revised | Review point |
|---|---:|---:|---:|---|
| [A38, South Gloucestershire](https://consultations.southglos.gov.uk/gf2.ti/f/1480802/158654981.1/PDF/-/Engineering%20drawings.pdf#page=12) | 18 | 32/117 | 36/117 | All four gains were here. Check the conflicting 4.15 mm label on page 12. |
| [Wellsway, Bath](https://www.bathnes.gov.uk/sites/default/files/Wellsway%20Bus%20Lane%202%20-%20bus%20improvements%2C%20WWC%20improvements%2C%20Wellsway.pdf) | 1 | 1/4 | 1/4 | Keep the kerb upstand separate from lane width. |
| [Shifnal, Shropshire](https://www.shropshire.gov.uk/media/19960/a0621-harrow-estates-plc-appendices-5-to-7.pdf#page=123) | 1 | — | — | Five bare numbers conflict with a general units note. |
| [Narrow Water Bridge](https://www.daera-ni.gov.uk/sites/default/files/consultations/daera/9.%20Environmental%20Statement%20Volume%203%20Part%201.PDF#page=11) | 4 | 0/25 | 0/25 | Check widths, lengths and clearance on pages 11–14 manually. |

Neither reader returned a figure at any of the six positions with
contradictory units. These six exclusions were specified before the runs.
All 177 new sheets returned a partial extraction on the revised reader.
Every unrelated handback was challenged. A mismatch query does not tell
the owner which individual fields are accurate.

## Can the reader tell when a drawing says as built?

Five [further drawings](bridge-sheets/wording.json) test that question.
Both readers produced the same scores. Only one page has a separate
boxed mark. This small test cannot establish a general detection rate.

| Original | Meaning of the wording | Both versions |
|---|---|---|
| [New Stone](https://planningregister.cherwell.gov.uk/Document/Download?fileName=8447520.pdf&imageId=1&isPlan=False&module=PLA&planId=792321&recordNumber=51366#page=1) | Separate box above the change table | Located it. Missed revision J. |
| [Hill Farm](https://planningregister.cherwell.gov.uk/Document/Download?fileName=Hill+Farm+-+Site+Layout+A0B0C02%281%29.pdf&imageId=24090&isPlan=True&module=PLA&planId=14090&recordNumber=140917#page=1) | Dated title strip above the project name | Missed it and the drawing number. |
| [Oakleigh Meadows](https://planning.welhat.gov.uk/Document/Download?fileName=19367-OAKL-5-900+-+Surface+Water+Construction+Details_D.pdf&imageId=571010&isPlan=True&module=PLA&planId=561010&recordNumber=107353#page=1) | Preliminary selected, as-built option empty | No false status. |
| [Skelton](https://planning.redcar-cleveland.gov.uk/Document/Download?fileName=QD2359-00-03-A+ENGINEERING+STRATEGY+SHEET+2.pdf&imageId=56190&isPlan=True&module=PLA&planId=46190&recordNumber=86155#page=1) | Request for records on completion | No false status. Missed the number. |
| [A63 Castle Street, page 16](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010016-000402-A63%202.7%20Drainage%20Engineering%20Drawings%20%28Clean%29%20.pdf#page=16) | Two notes say that records were unavailable | No false status. |

Both solar layouts show changes after an earlier record entry. Verify
which changes the mark covers. The A63 sheet is an additional negative
control and stays outside the 92-sheet test. Both readers got three
numbers and two of four eligible pairs right. The 17 unselected figures
on the Skelton plan were a depth and 16 pipe diameters, all supported by
the print. Two labels overlap other linework. No dimension score is
claimed for these five drawings.

## First tests by round

Each row compares the same baseline with the version frozen for that
round. It shows how performance varied before those sheets informed any
later changes. **Read across each row.** Different rows have different
readers and case mixes. The totals cannot be pooled into a release
accuracy rate. A dash means there were no eligible targets.

| Sheets | Revised reader for that round | Exact dimensions, earlier → revised | Correct title pairs, earlier → revised |
|---|---|---:|---:|
| [Initial UK 77](bridge-sheets/first.json) | `cfecfea` | 94 → 103 of 592 | 40 → 40 of 74 |
| [Next UK 100](bridge-sheets/first.json) | `a02cd70` | 62 → 67 of 365 | 71 → 69 of 93 |
| [National Highways 132](bridge-sheets/follow.json) | `1edb3c6` | 27 → 73 of 201 | 108 → 112 of 132 |
| [Other UK civil 9](bridge-sheets/follow.json) | `1edb3c6` | 9 → 4 of 48 | 4 → 4 of 8 |
| [National Highways 65](bridge-sheets/transfer.json) | `7847725` | 0 → 1 of 24 | 35 → 50 of 65 |
| [Other UK details 13](bridge-sheets/transfer.json) | `7847725` | 16 → 16 of 112 | 3 → 3 of 12 |
| [A1 width sheets 63](bridge-sheets/extra.json) | `7847725` | 0 → 0 of 390 | 0 → 27 of 63 |
| [A12 and A66, 102 sheets](bridge-sheets/unseen.json) | `5b9791c` | 86 → 128 of 176 | 25 → 38 of 102 |
| [Four schemes, 116 sheets](bridge-sheets/heldout.json) | `96fece8` | 134 → 193 of 247 | 31 → 101 of 116 |
| [Further A66 profiles, 12 sheets](bridge-sheets/heldout.json) | `96fece8` | 0 → 6 of 7 | 0 → 9 of 12 |
| [A19, A66 and A122, 92 sheets](bridge-sheets/prospective.json) | `86bfd5a` | 0 → 8 of 13 | 80 → 84 of 92 |

The 100-sheet round gained 12 dimension matches and lost seven.
The 102-sheet round gained 42 but lost three correct drawing numbers.
The next 116 sheets gained 59 dimensions and lost six correct drawing
numbers and two correct title pairs. All 247 dimensions in that round
occurred on 14 Lower Thames Crossing sheets, including 45 on one sheet.
The earlier A1 width test found no dimensions at all on its first pass.

## Checking dimensions on the original PDF

Use [Check bridge dimensions](../ASSET_ASSURANCE.md#check-bridge-dimensions)
alongside **Read drawing**. On these 210 development pages, 75 carried
selected dimensions. The [original PDF check](bridge-sheets/source-dimensions.json)
located **268 of 381**. It found 172 positions the revised standard
reader missed or labelled differently, on 49 pages. It missed 24 that
the standard reader got right. Neither found the remaining 89.

| Development pages | Selected | Previous standard | Revised standard | Original PDF check | Both revised checks correct |
|---|---:|---:|---:|---:|---:|
| A19, A66 and Lower Thames, 92 | 13 | 0 | 8 | 9 | 7 |
| A303, 38 | 12 | 0 | 4 | 12 | 4 |
| A83, 23 | 89 | 0 | 14 | 34 | 0 |
| A38 and three other civil projects, 24 | 146 | 33 | 37 | 115 | 37 |
| M25 junction 28, 8 | 60 | 22 | 33 | 52 | 31 |
| M5 junction 10, 5 | 55 | 6 | 18 | 46 | 17 |
| Other roads and land plans, 15 | 6 | 2 | 6 | 0 | 0 |
| Status controls, 5 | 0 | — | — | — | — |
| **All 210** | **381** | **63** | **120** | **268** | **96** |

**Where the second reading helped.** On [Grove Bridge, PDF page 37](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010029-000694-TR010029_M25_%20j28_2.8%281%29_Engineering_drawings_and_sections%20.pdf#page=37)
the standard reader found both span numbers but left the feature
unassigned. The PDF check linked the two spans to the supports, retained
the two freeboards as available and located the five selected widths.
On [M5 page 20](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010063-001118-TR010063_10.33_engineering_drawings_and_sections.pdf#page=20),
it returned the three 20,000 mm spans and the width chain despite the
earlier processing stop. It left three vertical minima for manual review.

**Where it fell short.** The PDF check read only one of eight selected
M5 clearances. It needs embedded text. It found none of the selected
heights or lengths. Of the 172 additional matches, 147 were blanks in
the standard check and 25 were at positions scored wrong. Two readers
can share the same text or disagree about its meaning. A reviewer would
need to decide which result to use. Groundwork does not automatically
combine them or approve a drawing.

I checked each of the 268 suggestions against the print. All matched
one selected position, type and value. This is an internal check on
examples used in development. Fifty-one suggestions involved translucent
labels and nine came from pages containing hidden text elsewhere. No
suggestion hit the six preselected exclusions. [How the checks were run](bridge-sheet-protocol.md#separate-original-pdf-dimension-check).

## Retesting familiar drawings

These [standard reader](https://github.com/cona8888/uk-data-mcp-servers/tree/86bfd5a7b4de7fcbeb855c4db3a18213689c5da9)
results show what changed on **820 previously tested inputs**. Some are
copies of the same sheet. The earlier version is `4ce27e6`. Revisions to
the software followed inspection of these layouts, so use the first tests
above when judging performance on a new contract.

| Input group | Inputs | Exact dimensions, earlier → revised | Time-limited inputs, earlier → revised |
|---|---:|---:|---:|
| [First two rounds, controls and Coquet copies](bridge-sheets/retests-overprints.json) | 294 | 165 → 1,221 of 1,317 | 5 → 18 |
| [Three road schemes and other civil work](bridge-sheets/follow-overprints.json) | 141 | 36 → 249 of 249 | 0 → 4 |
| [Structures, titles and details](bridge-sheets/transfer-overprints.json) | 78 | 16 → 104 of 136 | 12 → 1 |
| [A1 widths and nine status checks](bridge-sheets/extra-overprints.json) | 72 | 0 → 385 of 390 | 4 → 2 |
| [A12, A66 and five status checks](bridge-sheets/unseen-overprints.json) | 107 | 86 → 174 of 176 | 0 → 0 |
| [Four schemes and 12 further A66 sheets](bridge-sheets/heldout-overprints.json) | 128 | 134 → 254 of 254 | 0 → 0 |

Neither reader stopped on these 820 inputs. Time limits still affected
21 earlier and 25 revised inputs. A returned result can be incomplete.
The revised reader lost three exact dimensions on the second 100 sheets
and two correct title pairs in the 116-sheet group.

The print supported all 2,723 revised suggestions, including 332
outside the selected positions. Support means the figure could be traced
to the page. Four [Lower Thames Crossing figures](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010032-005651-National%20Highways%20-%20Other-%202.13%20Structures%20Plans%20Volume%20B%20%28sheets%2012%20to%2079%29_v3.0_tracked%20changes.pdf#page=15)
were returned without a feature type on pages 15, 18 and 20. They failed
the depth or height check. The boxes for 60 and 30 mm on a separate
construction detail left two thickness positions ambiguous.

## Coquet copies

The [18 River Coquet sheets](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010059-000672-Environmental%20Statement%20Appendix%2011.2%20-%20Ground%20Investigation%20Report%20Part%20A.pdf#page=217)
are PDF pages 217–234. The [copy test](bridge-coquet-2026-12-29.json)
uses three TIFFs per sheet. These 54 inputs are already in the first row
above. On **each** set of 18, the revised reader located 18 stamps, up
from one, and read all 18 drawing numbers, up from zero. No revision
was scored. It matched just **2 of 15** selected dimensions in the
monochrome set, **2 of 15** in the faded set and **1 of 15** in the
degraded set. The earlier reader matched none.

The stamp helps a reviewer find a record. It cannot establish the
current issue, the built geometry or a safe working clearance. Inspect
the higher quality original and verify the issue with the asset owner.

The [original kerb detail on page 227](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010059-000672-Environmental%20Statement%20Appendix%2011.2%20-%20Ground%20Investigation%20Report%20Part%20A.pdf#page=227)
illustrates a scoring limit. The reader returned a height of 175 mm,
which agrees with the ink. The reference point at (405, 226) is four
thousandths of a page width left of the returned box. The agreed margin
is three. The location score still counts this as a miss.

## A further check of the PDF title tool

On [28 further drawings](bridge-sheets/source-titles-further.json) the
separate **Check PDF title** tool suggested **no fields**. It found no
clear cells on 27 pages and declined the text layer on one. The reference
includes 27 numbers and 28 revisions. One M5 sheet has no individual
number in its footer. These were the first attempts with the version in
`55cc971`, using original PDFs even for the two oversized Walsgrave
sheets. The automatic drawing reader has its own test on these pages.

### After inspecting the missed layouts

The [same-page retest](bridge-sheets/source-titles-updated-further.json)
recovered all **28 revisions**. These are development results. They do
not measure how often the changes will work on a different project.

| Group | Pages | Correct number and revision | What to verify |
|---|---:|---:|---|
| Lower Thames Crossing land plans | 10 | 10/10 | The number follows the label, with the issue higher up beside the paper size. |
| Walsgrave, A12 and A428 | 5 | 5/5 | Two Walsgrave originals exceeded the working-page limit. A428 uses seven component cells. |
| M25 junction 28 | 8 | 0/8 | The tool withheld the shared application number on all eight. The reference scores its transcription even though it cannot distinguish the sheets. |
| M5 junction 10 | 5 | 2/4 locked, 4/4 after reference review | The tool left the blank River Chelt footer empty. |

**Why two M5 results?** The reference numbers for PDF pages 19 and 20
were assigned in sequence. The [printed footers](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010063-001118-TR010063_10.33_engineering_drawings_and_sections.pdf#page=19)
skip a number. The reader returned the printed endings **001805** and
**001806**. The locked result is **17 correct pairs, two wrong and eight
incomplete**. The [separate correction](bridge-sheets/m5-footer-check.json)
gives **19 correct pairs and eight incomplete** out of 27. Neither count
includes the blank footer. Always check the sheet title and the register.

The [repeat on the earlier 182 pages](bridge-sheets/source-titles-updated.json)
returned exactly the same field digests, positions and omissions as the
previous version. Neither retest had a processing stop.

### What changed on a second look at the title grids?

On a [replay of 272 original pages](bridge-sheets/grid-titles.json)
the separate PDF check recovered **nine more complete pairs**. Eight
were on A46 plans and one was on the M54. Previously the check had
returned neither field on these pages. It now reads both rows of
labelled cells and checks the adjacent revision before joining them.
All 263 other pages gave identical results, including their locations.

| Original PDF check | Earlier | With labelled grids |
|---|---:|---:|
| Exact number out of 231 | 44 | 53 |
| Exact revision out of 264 | 104 | 113 |
| Exact pair out of 225 | 44 | 53 |
| Pairs differing from the locked reference | 2 | 2 |
| Incomplete pairs | 179 | 170 |

Applying the two M5 footer corrections separately gives 46 and 55
exact pairs with no wrong pairs. On the 16 National Highways sheets
in the 27-sheet test alone the PDF check went from 2 to 11 complete
pairs. These are retests. The standard MCP scores above stay fixed.

The [width replay on 261 earlier sheets](bridge-sheets/open-sections-known.json)
still returned 19 of 288 widths and 11 of 214 title pairs. The
only change was the reason given for declining M5 page 20. The tool
now reports a render limit. All 14 limited sheets remain in the sample.

## A27 and Lower Thames Crossing

**Check the layout before relying on a batch of measurements.** On seven
new A27 drawings the reader located and labelled 44 of 77 measurements.
On six Thames illustrations it found 22 of 97. All 22 came from the same
page. Neither document tests recognition of a positive as-built stamp.

The [opening reader](https://github.com/cona8888/uk-data-mcp-servers/tree/8a230fe203430fa9aebbffe294fa1ee593027fe6)
was frozen before the [new references](https://github.com/cona8888/uk-data-mcp-servers/commit/4305adb382a399378c10dc43504a9a2dc5ed5786)
were scored. The projects were familiar. Source, page and rendering
checks excluded duplicates, including two other map books that shared
pages with earlier reports. Each selected A27 number was new. The
Thames pages have no drawing numbers. Similar geometry and the same
5.03 m clearances appear in earlier material, so treat this series as a
test of how well the reader handles a different presentation.

| First test | Earlier | Intermediate | Opening reader |
|---|---:|---:|---:|
| A27 drawing number and revision | 7/7 | 7/7 | 7/7 |
| A27 widths | 30/63 | 34/63 | 34/63 |
| A27 spans | 4/8 | 5/8 | 5/8 |
| A27 clearances | 4/5 | 5/5 | 5/5 |
| A27 internal height | 0/1 | 0/1 | 0/1 |
| Thames widths | 22/95 | 22/95 | 22/95 |
| Thames tunnel clearances | 0/2 | 0/2 | 0/2 |
| False as-built calls | 0/13 | 0/13 | 0/13 |

On [Arundel pages 3–9](https://nationalhighways.citizenspace.com/he/a27-arundel-bypass/supporting_documents/Technical%20Appraisal%20Report_Appendices_HO.pdf#page=3),
the opening reader matched 11, 11, 0, 2, 2, 10 and 8 points respectively.
Four of the six gains were correct numbers that acquired a feature
label. Three widths on pages 5–7 still had the correct digits without
a feature label. These count as wrong. The other 30 points had no match.
The [first-run evidence](bridge-sheets/opening-trial.json) also checks
all 87 returned A27 figures against the print, including 40 outside
the target list. All were supported as transcribed. That does not give
a meaning to an unassigned dimension.

On [Thames pages 26–31](https://nationalhighways.citizenspace.com/ltc/community-impacts-consultation-2021/supporting_documents/Map%20book%203%20%20Engineering%20plans.pdf#page=26),
all three readers left the drawing number and revision blank. The map
on page 28 triggered the render limit. All 13 pages remain in the score.
The drawings are for information or consultation. Check the current
record, actual clearance and site conditions separately.

### Recovery on familiar layouts

On the [Thickthorn retest](bridge-sheets/structure-trial-openings.json)
the opening reader matched 83 of 83 selected figures, up from zero.
These comprise 58 widths, 12 thicknesses, ten clearances, two heights
and a span. The reader returned nothing at eight positions with missing
glyphs. It now checks the complete units statement, the local section
labels and the dimension lines. The seven drawings informed those
rules, so this is a regression test.

The [separate PDF title check](bridge-sheets/paired-titles.json) changed
ten of 322 results. It recovered four A1 drawing numbers that contain
a space and six Thickthorn number and revision pairs. The grid check
matched 73 of 267 eligible pairs and the paired check matched 83.
Both disagreed with the locked M5 key twice. Applying the
[footer review](bridge-sheets/m5-footer-check.json) separately gives
75 and 85 correct pairs. The PDF title check alone missed every A27
pair. Use the standard drawing reader first.

The same reader was also replayed on these earlier drawings. The middle
column is the result on the first use of each group. These follow-up
checks measure recovery on known examples. Keep each group separate.

| Group and check | First use | Opening reader |
|---|---:|---:|
| [M25 selected dimensions](bridge-sheets/further-openings.json) | 33/60 | 54/60 |
| [M5 selected dimensions](bridge-sheets/further-openings.json) | 18/55 | 35/55 |
| [Regional dimensions](bridge-sheets/regional-openings.json) | 37/146 | 115/146 |
| [Status wording](bridge-sheets/wording-openings.json) | 1/2 | 1/2 |
| [National Highways title pairs in the 35-sheet test](bridge-sheets/source-trial-openings.json) | 16/21 | 20/21 |
| [Widths on two road illustrations](bridge-sheets/width-trial-openings.json) | 0/40 | 0/40 |
| [Selected dimensions in the 30-sheet test](bridge-sheets/grid-trial-openings.json) | 0/27 | 3/27 |

Five wrongly assigned M25 figures no longer scored as errors. Twenty
selected M5 dimensions still had no match, and the standard reader did
not return a correct M5 title pair. The four net title gains in the
35-sheet test were on the A1. The dropped rail readings and the M54
processing limits remain in these results.

On the [earlier 92 National Highways sheets](bridge-sheets/prospective-openings.json)
the opening reader recovered 91 correct drawing number and revision
pairs, with one withheld and none wrong. The first trial returned 84
correct and six wrong. All 71 profile titles matched on replay, including
the seven TIFFs. Seven sheets still reported a time limit. No as-built
stamp was reported on these 92 negative examples. The opening reader
located 10 of 13 selected dimensions, up from eight on the first trial
and zero before development. The three misses were an A66 minimum
headroom and two measurements beside an A19 parapet.

## What changed after the A27 and Thames test

The [caption reader](https://github.com/cona8888/uk-data-mcp-servers/commit/74664ab3bb77b6d1b89555202c7c52dbffaa0090)
checks adjacent lane numbers and individual section labels, including
stacked captions. For bridge openings it looks for the printed figure,
the adjoining features and the dimension line. It never converts a line
length into a dimension. On sheets with hidden text, render checks can
recover a visible number and its unit. A search layer alone is insufficient.

On [the same 13 sheets](bridge-sheets/opening-trial-captions.json) the
new reader located all 77 selected A27 dimensions and 96 of 97 Thames
dimensions. The first run located 44 and 22 respectively. One Thames
hard strip still needs review. The change was developed on these pages.

### Did the new reader recover missing drawing numbers?

These are repeat runs on the National Highways sheets in four earlier
tests. A pair needs both the full drawing number and the printed revision.
The first run is the first revised version used on each group. The last
two columns use the [same frozen reader](https://github.com/cona8888/uk-data-mcp-servers/tree/74664ab3bb77b6d1b89555202c7c52dbffaa0090).

| Repeat group | Earlier pairs | First run pairs | Latest pairs | Exact dimensions on repeat |
|---|---:|---:|---:|---:|
| [Junctions and Spitals](bridge-sheets/source-trial-captions.json) | 8/21 | 16/21 | 20/21 | 5/5 |
| [A46, M54 and Lower Thames](bridge-sheets/width-trial-captions.json) | 4/16 | 15/16 | 16/16 | None selected |
| [M54 plans and appendix](bridge-sheets/grid-trial-captions.json) | 11/21 | 11/21 | 20/21 | None selected |
| [Thickthorn](bridge-sheets/structure-trial-captions.json) | 7/7 | 7/7 | 7/7 | 83/83 |

The M54 grid check recovered one more classification plan and eight
appendix sheets. It reads the components of a ruled number box and
checks the revision separately. On [appendix page 43](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010054-000314-TR010054%20M54%206.3%20Environmental%20Statement%20Appendix%2013.2.pdf#page=43),
both the text and rendering limits prevented a reading. The reader
left both fields blank. Across these four groups it returned no wrong
number, revision or false as-built mark. Each supplied mismatch raised
a query. Seven of the 21 M54 pages reached the first revised reader's
time limit. None did on this repeat. The page that could not be
rendered still counts as a miss.

The other owners' drawings remain in the linked results. Only three
of 27 selected dimensions on the A5, A7, A96 and Sheriffhall sheets
matched. All 41 selected widths in the earlier width trial still went
unread by the standard reader. The separate A96 visible width results
above do not count towards these totals.

On [another 28 repeat sheets](bridge-sheets/further-captions.json)
the reader matched 54 of 60 selected M25 positions, all six on the other
five National Highways sections and 35 of 55 on the M5. The page 19
number still disagrees with the original M5 reference. See the
[footer review](bridge-sheets/m5-footer-check.json) before interpreting
that grade. On [24 regional sheets](bridge-sheets/regional-captions.json)
it matched 115 of 146 selected dimensions but only one of 20 complete
title pairs. In the [wording check](bridge-sheets/wording-captions.json)
it recognised one of the two record marks. Neither version called a false
positive there.

## 32 unseen plans

The next test used five earlier National Highways consultation documents.
We fixed the [reference sheets and scoring points](https://github.com/cona8888/uk-data-mcp-servers/commit/80f020bb513cc95f87c704ec6be194c3d4a2cfff)
after freezing the reader and before running the four versions.
None of the 32 drawing
numbers, isolated sheets or rendered page fingerprints is in the previous
sets. The same typical section appears on multiple plans. Treat it as a
test of repeated layouts with small variations.

| Source | Pages | What is scored |
|---|---|---|
| [A30 Chiverton to Carland Cross](https://nationalhighways.citizenspace.com/he/a30-chiverton-to-carland-cross-improvement-scheme/results/scheme-assesstment-report.pdf#page=63) | 63–65 and 82–85 | Seven title pairs and two sets of eight widths |
| [M25 junction 28](https://nationalhighways.citizenspace.com/he/m25-junction-28-statutory-consultation/supporting_documents/Preliminary%20Environmental%20Information%20Report%20%20Volume%203%20%20Figures%20Chapters%2012.pdf#page=6) | 6–8 | Three title pairs, with the revision beside the sheet index |
| [A66 scheme 7](https://nationalhighways.citizenspace.com/he/a66-northern-trans-pennine-design-consultation/supporting_documents/A66NTP%20Preliminary%20Design%20Consultation%20Sept%202021DraftConstructionMethodandManagementStatementVolume2S07.pdf#page=2) and [scheme 8](https://nationalhighways.citizenspace.com/he/a66-northern-trans-pennine-design-consultation/supporting_documents/A66NTP%20Preliminary%20Design%20Consultation%20Sept%202021DraftConstructionMethodandManagementStatementVolume2S08.pdf#page=2) | 2, 3, 5, 6 and 2–6 respectively | Nine title pairs, first occurrence per number. Preserve the full issue including the decimal suffix on scheme 8. |
| [A27 Arundel scheme assessment](https://nationalhighways.citizenspace.com/he/a27-arundel-bypass-preferred-route-announcement/supporting_documents/Scheme%20Assessment%20Report%20Appendix%20DG.pdf#page=2) | 2–14 | Thirteen title pairs and 100 widths. Count each printed width once, including on the page with duplicate text. |

[The first three rows](bridge-lockalternatives-2026-12-30.json) include
ten monochrome copies of isolated pages over 3 MiB, including both A30
sections. [The A27 options](bridge-lockoptions-2026-12-30.json) use
native PDFs. Both sets select lanes and hard strips in metres. Exclude
minimum verge and reserve dimensions, slopes, chainages and levels. All
32 sheets are negative controls for as-built detection.

**First test of the automatic reader.** All four [standard MCP runs](bridge-sheets/caption-trial.json)
returned **25 correct pairs, seven missing pairs and no dimensions**.
None of the 116 selected widths was recovered. The repeated losses on
the A27 show how the result on the earlier 13 familiar drawings can
overstate performance on another drawing format.

| Group | Complete pairs correct | Widths matched | Input for the standard reader |
|---|---:|---:|---|
| A30 | 2/7 | 0/16 | Two PDFs and five monochrome pages |
| M25 | 3/3 | No targets | Three monochrome pages |
| A66 | 7/9 | No targets | Seven PDFs and two monochrome pages |
| A27 | 13/13 | 0/100 | Thirteen PDFs |

Each run raised all 32 deliberate mismatch queries with no stopped
checks or false as-built calls. The earlier and latest readers each
reached seven OCR time limits. Four pages lacked a rendered view in
each of those two runs. One M25 pair was correct despite a timeout,
and one A66 pair was missing without one. Titles, dimensions and
processing limits need separate counts.

### Checking the same 32 plans on the original PDFs

The [separate source check](bridge-sheets/section-sources.json) was
developed on these plans after the first test. It uses embedded text,
including on the ten oversized pages supplied as images to the standard
reader. No OCR or scale measurement is involved.

| Check | Previous source reader | Revised source reader | Revised via MCP on individual PDFs |
|---|---:|---:|---:|
| Exact number and revision | 0/32 | 32/32 | 32/32 |
| Exact A30 widths | 0/16 | 16/16 | 16/16 |
| Exact A27 widths | 0/100 | 100/100 | 100/100 |
| Extra suggestions | 0 | 0 | 0 |
| Stopped checks | 0 | 0 | 0 |

**Why did the score change?** Three number layouts spread the
identifier over two rows. The check now tests the project, originator,
volume, location, type, role and serial against the appropriate headings.
If a location has separate codes, the complete number below the frame
must confirm the separators. It keeps the issue separate from the design
stage, suitability code and sheet count.

On the road sections, the reader now accepts a general dimensions note
in metres with or without the word “in”. It requires opposing carriageways,
numbered lanes, a central reserve, the complete caption and an unambiguous
row of values. A print ruler in millimetres can appear at the sheet edge.
It cannot supply the units for a road width. Eight A27 values on one page
have identical overprinted text. The check compares the glyphs, fonts,
positions and colour and flags those readings for inspection.

**Limits.** The 116 positions contain just two values, 1 m and 3.65 m,
on 15 related drawings. These are repeat results on known layouts.
The five original files exceed the 9 MiB MCP limit. Groundwork checked
them locally. A second run sent the 32 individual PDF pages through
`check_bridge_dimensions` with `include_title` enabled. The page
fingerprints, drawing fields, figure locations, labels and values were
checked against their own inputs. The two routes gave the same
suggestions. They use the same reader, so agreement is a transport check.
Neither route checks for an as-built stamp.

### Did the source changes affect earlier drawings?

The [paired check of 322 earlier pages](bridge-sheets/section-repeats.json)
found one changed title. The M54 appendix on page 35 gained the number
and revision. Correct pairs rose from 83 to 84 of 267. There were 181
incomplete pairs. The two disagreements with the locked references
were again the M5 footers on pages 19 and 20. The
[separate visual review](bridge-sheets/m5-footer-check.json) supports
the extracted numbers on both pages. The original scores are retained.

The 273 width, span and clearance matches on 736 selected points were
unchanged. No new suggestions appeared. There were no stopped checks.
The dimension check used MCP for 83 pages and the local reader for 239.
The title check used the original PDFs locally throughout.

## Scope

Each sample was selected for a purpose, with repeated drawing families
and one reference review. A larger and independently labelled sample of
previously unseen contracts would be needed to estimate typical performance.
