# How Groundwork handled public highway records

> **December 2026.** Read the [latest benchmark](scan-review.md) for
> the 43-input rerun, additional National Highways pages and blind testing.

**23 December 2026 · [Infrastructure Asset Assurance](../ASSET_ASSURANCE.md)**

> **Update, 24 December.** See the [title-block and OCR comparison](title-blocks.md)
> for the 24 December reader and a separate unseen test. The three historical
> TIFF-to-PDF copies kept their pixels but rendered blank because their
> placement used fractional text where PDF requires decimals. The original
> TIFFs were unaffected. The corrected copies are now checked for visible
> placement. Replaying the old reader on the corrected copies left its scores
> unchanged. The findings below describe the original run.

Check the original title block before relying on any suggested field.
Groundwork recovered **0 of 7 as-built drawing numbers** in this sample.
It raised queries in **64 of 64 deliberately mismatched reviews**. These
measure different things. A reviewer can rely on neither an extraction
status of `ok` nor agreement between records as proof of site conditions.

## What we tested

We used the unchanged [civil MCP at edb045f](https://github.com/cona8888/uk-data-mcp-servers/tree/edb045f4ada93045dd243559387d5a116847ab53)
over stdio. We retrieved 25 PDFs and three TIFFs from eight public releases.
We first supplied the original bytes to `extract_asset_drawing`. We then
tested 12 single pages copied from larger PDFs, and three PDF copies of
the TIFFs with every pixel preserved. No OCR, rescaling or relabelling
was used for these 43 inputs. The [manifest](public-highways-2026-12-23.json)
records the sources, byte counts, SHA-256 hashes, page numbers and reference
fields. A fresh download and second run produced the same
[diagnostic receipt](public-highways-results-2026-12-23.json).

| Original files | Result |
| --- | --- |
| 6 `ok` | All six proposed the heading `SCALE` as a drawing number. |
| 19 `partial` | Seven had no text, three were TIFFs, three failed strict PDF reading, one exceeded 12 pages, three had no recognised labels and two had invalid fields. |
| 3 `error` | The North Dene appendix, A2 case file and Swinford inspection part exceeded 3 MiB each. |

All 15 derived files returned `partial`. A PDF wrapper adds no searchable
text to a scan. The seven as-built sheets below are counted **once each**,
using the original single-page PDFs, the two copied A1 pages and the three
wrapped TIFFs. One manual reading of the owner releases and visible sheets
provided the reference values. We scored exact, unique candidates. Blank
revision cells, missing candidates and ambiguous values earn no credit.

| Source and record | Reference checked | Result |
| --- | --- | --- |
| [A303 drainage, EIR2026/00290](https://nationalhighways.disclosurelog.co.uk/disclosures/1c0123e8-d095-480f-a129-8cfb1634cd0b) · [sheet](https://nationalhighways.disclosurelog.co.uk/documents/c9cbdfd8-5bf7-48f2-9271-d475b5a484de) | 268/R/3102, revision AB | Image only. No extracted ID, revision or type. |
| [A34 Newbury bypass, EIR2024/00734](https://nationalhighways.disclosurelog.co.uk/disclosures/2fad5c53-dab2-4dd3-b3e1-68addd6569f0) | Three owner-identified as-builts, numbers ending 616/AB, 665/AB and 679/AB | All three revision boxes are blank. The suffix is part of the drawing number. Use the visible four-digit prefix in the title block. |
| [A1 North Dene, PDF pp. 36–37](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010031-000917-Appendix%202.0%20I%20-%20North%20Dene%20Footbridge%20%28WQ%202.0.4%20%26%20WQ%202.0.5%29%20%5B0.1%5D.pdf#page=36) | Sheets 001 and 002, revision AB dated 9 March 2017 | Neither sheet yielded text. The 2,286 mm overall deck dimension on p. 36 was unresolved. |
| [M40 Handy Cross release](https://www.gov.uk/government/publications/handy-cross-m40a404a410-wycombe-road-junction) · [layout](https://assets.publishing.service.gov.uk/media/5b5ae0ae40f0b633b1dae3eb/AsBuilt_Handy_Cross_Rbt_-_General_Layout_Redacted.pdf) | 3/15004/DR/1200/010, revision G | Invalid ID and date. `STATUS` became a revision candidate. |

Across these sheets the tool identified **0/7** as-built document types and
**0/4** populated revisions. The remaining three revisions were excluded.
The original North Dene footbridge was [removed in September 2022](https://nationalhighways.co.uk/roads-and-travel/road-projects/yorkshire-and-north-east/a1-birtley-to-coal-house/).
A genuine historical record may describe an asset that no longer exists.

### How supporting evidence changes the interpretation

- **A303.** In [its response](https://nationalhighways.disclosurelog.co.uk/disclosures/1c0123e8-d095-480f-a129-8cfb1634cd0b), National Highways describes a possible
  outfall in its database that the drainage drawing does not corroborate.
  The drawing indicates a soakaway trench. The tool cannot compare
  drainage destination or network connectivity. Refer the discrepancy to
  the records owner for investigation. We had no live database export.
- **M40.** The [modelling note, PDF p. 12](https://assets.publishing.service.gov.uk/media/5b5ae07fed915d0b81e00469/2016-04-05_-_Handy_Cross_modelling_note_v2_Redacted.pdf#page=12)
  uses dimensions derived from as-built CAD. It supplies no independent
  field measurement of this drawing. The [SCOOT report](https://assets.publishing.service.gov.uk/media/5b5ae11840f0b633a4313df3/SCOOT_Handy_X_Technical_Report___Redacted.pdf)
  concerns traffic-control operation. Neither establishes physical acceptance.
- **M1.** [Swinford Road, EIR2026/00399](https://nationalhighways.disclosurelog.co.uk/disclosures/a9bdd9a5-5e4c-4466-81a6-237f0346892c) includes a 2025
  principal inspection and a refurbishment sheet explicitly marked
  superseded. We tested the first inspection part and its first two PDF
  pages. Groundwork failed to read the stamp. Check asset identity against
  the owner record because the request and inspection references differ.
- **M5.** [Stoke Orchard, EIR2026/00521](https://nationalhighways.disclosurelog.co.uk/disclosures/0732c29f-d2a6-412b-a901-f6499908e603) distinguishes three
  original drawings from a later parapet replacement. All four lacked a
  usable text layer. The disclosure supplies the history.
- **A47.** [Cantley Lane, EIR2026/00413](https://nationalhighways.disclosurelog.co.uk/disclosures/09cbb992-06a6-4e52-9c64-a052b8dadf10) supplied nine
  comparison sheets, five marked A5 and four S3. Six produced the wrong ID
  above, three failed parsing, and none yielded the correct revision.
  Similar sheet numbers in different drawing series do not identify a revision pair.
- **A2.** [DfT case 5353, PDF p. 9](https://assets.dft.gov.uk/trafficauths/case-5353.pdf#page=9) mentions as-built
  work in a revision note but states S3 for review and comment. The page
  failed text extraction. We excluded it from the as-built set.

## Where the reading failed

We also tried two exploratory methods outside Groundwork. We chose the
regions by hand after seeing the sheets. These development results do
not estimate performance on new projects.

- On ten digital sheets from Handy Cross and Cantley Lane, reading two
  known title-block layouts by position with pdfplumber 0.11.9 recovered
  9/10 IDs and 10/10 revisions exactly. An adjacent digit contaminated one ID.
  The shipped extractor achieved 0/10 on both fields for those same sheets.
- On all 16 labelled sheets, local Windows OCR (en-US) found 3/16 complete
  IDs and 5/13 populated revisions as exact standalone lines, without
  associating them with a field. The three IDs were the A34 scans.
  Similar-looking characters changed other IDs. Show the original region
  for confirmation before using recognised text.

## What the review decision means

We replaced one file at a time in the **fictional revised highways**
example. We tried 27 drawings in each of the issued and returned roles,
four inputs as inspections and six as test certificates. Every run raised
queries, proposed no edit, left technical acceptance unset and reported
no register write. The unchanged example reached owner review. Supplying
the A303 drawing alone returned an input error for the missing work order.
These controls measure rejection of obvious mismatches. They cannot establish
whether the tool recognised supersession or would catch a subtle defect.

In a [separate illustrative test](../../scripts/check_public_width.py)
we manually transcribed two widths on North Dene p. 36.
Supplying the inner 1,829 mm as a return against a labelled
2,286 mm overall width generated a −457 mm difference. Repeating 1,829 mm
throughout the synthetic records yielded no query. Changing the measurement
basis instead blocked the comparison. These are deliberately constructed
checks with fictional work, register and survey inputs. No site error is alleged.

This convenience sample contains correlated sheets and **no complete
genuine handback** with a work order, dated pre-work register, issued
drawing, contractor return and independent outcome. No asset owner
participated. We cannot estimate acceptance accuracy, sensitivity to
real defects, or performance on National Grid records. Priorities are to
reject title-block headings as values, show the source region for human
confirmation and check revision status against the owner’s issue history.
For a deployment study, retain separate projects for blind testing,
independently adjudicate correct and defective packages and count missed
defects, false alerts, abstentions and review time.

## Reproduce the public-file run

For the updated reader, start in a clean environment. Read the public release
terms and inspect the manifest before downloading. The first command installs
Groundwork and its local English OCR engine. The second downloads about 44 MB
into ignored `data/raw/` storage. The remaining checks use that cache offline.

```sh
python -m pip install --only-binary=tesserocr ".[ocr]"
python scripts/check_public_highways.py --fetch --out output/highways-first.json
python scripts/check_public_highways.py --check output/highways-first.json
python scripts/check_public_width.py --out output/width-controls.json
```

The [script](../../scripts/check_public_highways.py) checks each original against
its pinned hash and stops on a changed source. Receipts include derived PDF
hashes, field states and query codes. This run used Windows, Python 3.12.14,
MCP 2.3.0 and pypdf 7.4.2. Compare repeated runs in the same environment.
The public run is opt-in. The normal test suite needs no public downloads.
These commands now use the installed reader and corrected wrappers. For the
original scores use the [historical checkout](https://github.com/cona8888/uk-data-mcp-servers/tree/78d06ddf499f1cc6b2d3678f4897eac9e4bf1001)
or follow the [paired replay instructions](title-blocks.md) with `--legacy-wrappers`.

Public access does not transfer copyright. The source organisations and
third parties retain their rights. The repository contains references,
measurements and test code only. The MIT software licence does not cover
the linked material. Respect redactions and check current records with the owner.
