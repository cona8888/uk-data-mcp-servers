# Infrastructure Asset Assurance

Use Groundwork to compare a contractor’s handback with the owner’s work order,
asset register and issued drawing. It records discrepancies, checks the
specified attachments and drafts questions for the next reviewer.

**The two training examples use fictional records.** No asset owner participated
in these reviews. Groundwork suggests drawing numbers, revisions, record
marks and printed dimensions. Evidence quality varies by sheet. See the
[latest checks on unseen drawings](validation/bridge-sheets.md)
or [earlier illustrated comparison](validation/groundwork-bridge-reliability-2026-12-27.pdf).
Check each candidate against the original, even when extraction reports `ok`.

## Try both examples

From an extracted [project ZIP](https://github.com/cona8888/uk-data-mcp-servers/archive/refs/heads/main.zip)
with Python 3.11 or newer, run `py launch.py --assurance` on Windows or
`python3 launch.py --assurance` on macOS or Linux. The first installation
needs internet access. Both reviews run locally after installation. No API
key, AI subscription or data download is needed.

1. Choose **Substation plinth** and **First**. Compare the register, issued
   drawing and return. Expand **Source fields** and check which asset is
   named on the inspection.
2. Choose **Revised**. The contractor has corrected the mark-up, but the
   owner still has a decision to make. Save the **Printable report**.
3. Choose **Embankment**. Switch between **First** and **Revised** to
   see the effect of the owner’s change and the missing test certificate.
4. Use **Download input files** to get the current stage. Extract the ZIP
   into its own folder. Choose **My work package** and select those files to
   reproduce the review. Leave missing attachments blank.

If Groundwork is already running, follow **Infrastructure Asset Assurance**
from its sidebar. Restart after updating the installation.

### Inspect a drawing

Select **Inspect a drawing**. Compare **Read PDF**, **Read scan** and
**Read faded scan** on the same fictional sheet. Look for `BX-7216`, `C03`,
an as-built mark, a width of 1.80 m (1,800 mm) and a length of 24 m
(24,000 mm). The two scans need local OCR. On faint pages, toggle **Boost
preview contrast** to compare the enhanced view with the original crop.
You can also select one authorised PDF or single-page TIFF and click
**Read drawing**. No work order is needed for this check.

1. Compare each highlighted area with the full original sheet. Confirm
   the whole identifier, including prefixes, suffixes and leading zeros.
   A code may wrap onto another line. Inspect the area outside the highlight.
2. Match the current revision cell to the revision history and owner’s
   register. Check supersession, approval and unticked status options by eye.
   Choose **Locate on sheet** to inspect the edges of the highlighted cell.
   If OCR reads digits alone, check for a missing letter. On a
   [Lower Thames Crossing sheet](validation/bridge-sheets.md#where-the-mistakes-occurred)
   OCR returned `02` for `P02`. Groundwork flags this risk without adding
   a guessed prefix.
3. Check the endpoints, units, detail and measurement basis. A vehicle
   width, a pipe diameter and a foundation width can share one sheet.
   **Download dimensions CSV** re-reads that file locally. Each row includes
   the printed value, unit source, page, location, warnings and file fingerprint.
   If a second OCR pass changes a figure or a warning in the export,
   Groundwork blocks the download. Read the drawing again on its own
   and check it against the original.
4. Leave gaps open. Ask for the native issue, current transmittal or a
   clearer scan if the text is missing, conflicting or unclear.

**Layout** uses text positions on the PDF. **OCR** reads image regions
locally with the English Tesseract model. An engine score measures character
recognition and cannot tell you the probability that the field is correct.
Groundwork flags spatial and OCR suggestions for manual review. They keep
register proposals on hold. Inspecting a sheet never accepts work.

### Check a bridge report

1. Choose **Inspect a drawing**, select an authorised PDF and enter **One PDF
   page**. Count from 1, including the cover. Use the PDF page number even
   when the drawing sheet or printed page number is different.
2. Choose **Read drawing**. Check the source page, drawing number and issue.
   A mention of as-built work in a revision row may refer to an earlier issue.
   A planning application number can repeat across many sheets. Look below
   the frame for the individual drawing number and compare it with the
   controlled register. The browser and command-line example flag common
   application formats and possible repetitions of a revision suffix
   such as `-P01`. Keep the printed candidate until the issue and number
   are confirmed. Raw MCP clients should check for these separately.
3. Choose **Locate on sheet** beside a figure or possible mark. Compare it
   with the original, including its units, witness lines and adjacent notes.
   If the label or units are unclear, keep the reading open.
4. Use **Download dimensions CSV** to record the automatic readings. Keep
   the PDF with the export. Each row identifies the working sheet as page 1
   and retains the original page, page count and both SHA-256 fingerprints.

Try page 53 of the [Eighton Lodge report](validation/bridge-review.md#eighton-lodge).
In the test run, the reader suggested drawing `602/B/300` and revision `AC`.
It found **5,700 mm** beside the headroom label and two widths of **7,300 mm**
and **11,000 mm**. It also returned **160 mm** for thickness and **27,930 mm**
with no assigned feature. Check the section and the sheet's millimetres
note before referring to those values. None establishes the current clearance
or confirms the work carried out on site.

For a faded microfilm example, try page 227 of the
[River Coquet report](validation/bridge-review.md#river-coquet).
Look for the **AS CONSTRUCTED** mark and compare the suffix on
`534/C/71ZA` with the original. The print suggests three thicknesses
(50, 40 and 60 mm) and a 175 mm kerb height. The revised reader found
all four numbers. The box for 175 mm missed the reference point by
one thousandth of the sheet width beyond the allowed margin. Only the
three thicknesses earned credit. Follow the leaders to their details
before using them. The revision remains open.

Single-page inspection accepts unencrypted PDFs up to 48 MiB and 500 pages if the
isolated sheet fits in 3 MiB. It cannot approve a work package. Keep the
full file open to check other sheets, issue history and qualifications.

### Check the title on the original PDF

If a page is too large to isolate, or OCR may have dropped a revision
letter, select the **original PDF**, enter **One PDF page** and choose
**Check PDF title**. You can do this before a full read or after it stops.
For example, on [this Lower Thames Crossing key plan](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010032-005845-National%20Highways%20-%20Other-%202.9%20Engineering%20Drawings%20and%20Sections%20Volume%20C%20%28A2%20M2%20and%20A2%20mainline%20plan%20and%20profiles%29_v2.0_clean.pdf#page=17)
enter **17** and look beside **Original Size** for **P02**. Confirm the
prefix and leading zero by eye. Keep each reading when the two differ.

The separate check reads embedded text from the bottom right. Some issues
sit in a row marked **Sheet Size**, **Scale**, **Status** and **Revision**.
Check the issue against **Revision**. A suitability code such as S2 belongs
in a different cell. When a drawing number spans seven fields, compare
each part and each separator.

If several sheets show one application reference, use the sheet title,
number and issue to locate the right page. On [M5 junction 10, page 19](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010063-001118-TR010063_10.33_engineering_drawings_and_sections.pdf#page=19)
check the number ending **001805** beside **ProjectWise** below the frame.
On page 18 this line is blank. Never derive a missing number from the page
order or copy a nearby drawing number.

The tool accepts
the same 48 MiB and 500-page source limits even if one page exceeds
3 MiB. A photo, TIFF, outlined lettering or hidden text layer may give
no suggestions. Text can be covered by other marks. Check the displayed
page and controlled register. No result changes an extraction, CSV,
handback query or owner decision. Stamps and dimensions are outside this check.

From the repository root, use the local Python example with your saved PDF.

    python examples/read_drawing.py "plan.pdf" --source-page 17 --title-text

### Check bridge dimensions

**Try a road section.** Save the [A27 plans](https://nationalhighways.citizenspace.com/he/a27-arundel-bypass-preferred-route-announcement/supporting_documents/Scheme%20Assessment%20Report%20Appendix%20DG.pdf#page=2)
locally. Select the PDF, enter page **2**, tick **Compare titles and
dimensions automatically** and choose **Read drawing**. Check the
separate PDF result for revision **C01** and the number ending
`C1_O5_VC_A1-DR-CH-00001`. Below the profile, read across the two
carriageways. Each shows a 1 m hard strip, two 3.65 m lanes and a
second 1 m strip. Check that **3.65 m** is shown as **3,650 mm**.
The minimum verge and reserve widths have different labels and are
excluded. On page **6**, the PDF plots the same text twice. Check
each flagged figure once against the visible drawing.

These are consultation options. Their titles and widths do not
establish current conditions. Use the PDF results for visual checks.
Only the standard readings go into the dimensions CSV.

Select the **original PDF**, enter **One PDF page** and choose
**Check bridge dimensions**. Try [M25 junction 28, PDF page 37](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010029-000694-TR010029_M25_%20j28_2.8%281%29_Engineering_drawings_and_sections%20.pdf#page=37).
Count the cover. The lower elevation has three supports and two printed
intervals. Find **18,400 mm** between the west abutment and the pier,
then **32,500 mm** between the pier and the east abutment. Verify the
millimetre note at the bottom left. The separate **600 mm** and **420 mm**
figures are available freeboard at different positions.

Read the labelled view, arrows and qualifiers together. An interval
between supports can differ from the clear opening. A minimum clearance
envelope can describe a proposal. Check the issue and any as-built
records or survey before relying on the printed values.

* The check uses embedded PDF text. Scans, ambiguous units, some dense
  pages and lone unlabelled figures may give no results. Use **Read
  drawing** for OCR. Empty results leave the dimensions unknown.
* Use the position from the top left to find the print. If **Read
  drawing** succeeded first, use **Locate on sheet**. A warning flags
  different values that uniquely overlap. Confirm the figures by eye
  even when there is no warning. Both checks may use the same PDF text.
* A printed total can confirm a row of widths. Groundwork never reports
  a calculated or scaled dimension. Suggestions stay outside the standard
  CSV and handback decision.
* Check any grey overlaid labels against the visible issue. On pages
  with hidden text, the check only considers explicitly unit-labelled
  clearances and separation widths away from hidden characters. It flags
  these results with `mixed_text`. A separate layer or image could still
  obscure visible print.

Groundwork and the local example accept an unencrypted PDF up to 48 MiB
and 500 pages. To read one page from the repository root, use

    python examples/read_drawing.py "m25.pdf" --source-page 37 --dimension-text

With an authorised local MCP client, call `check_bridge_dimensions` with
`pdf_base64` and `page`. Keep the whole input PDF within 9 MiB before base64
encoding. Use the workspace for larger files. Each result refers to the
supplied file by its SHA-256 fingerprint. A page exported to a new PDF
has a new fingerprint and page number.

Set `include_title` to `true` to request both checks from the same
file. Use the result's `figures` list and `title_review.fields`
separately. If the second check is unavailable, retained figures still
need review. With the default `false`, the response contains only
the dimension check. For a submitted single-page PDF, send page 1.

```python
import base64
from pathlib import Path

page = Path("authorised-section.pdf").read_bytes()
reply = await client.call_tool("check_bridge_dimensions", {
    "pdf_base64": base64.b64encode(page).decode("ascii"),
    "page": 1,
    "include_title": True,
})
data = reply.structured_content
if data.get("status") == "error":
    raise ValueError(data["error"]["message"])
print(data["source_document"], data["title_review"]["fields"])
for figure in data["figures"]:
    print(figure["label"], figure["value_mm"], "mm", figure["bbox"])
    if "unit_note" in figure:
        print(figure["unit_note"]["raw"], figure["unit_note"]["bbox"])
    if figure.get("duplicate_print"):
        print("Repeated print. Check the visible drawing.")
```

This example assumes an open async MCP client connected to the local
civil server. Keep the page and drawing reference together when following
up a disagreement with the owner.

### Compare titles and dimensions in one run

In **Inspect a drawing**, choose an authorised PDF and enter the PDF
page, counting from the cover. Tick **Compare titles and dimensions
automatically** and select **Read drawing**. For one upright TIFF,
leave the page blank. The embedded PDF checks will be skipped.

* **Read drawing** supplies the standard candidates and is the only
  source for the standard dimensions CSV.
* **PDF text** looks for labelled title cells and selected dimensions on
  the original page, even if the isolated sheet is too large.
* **Visible print** reads boxed widths and title cells using local OCR.
  This check needs a single working sheet that fits within 3 MiB.

Select a count to inspect the readings. Two counts can include the same
figure. Groundwork flags differences between title suggestions and between
figures that overlap uniquely. Check the number, issue and measurement
points by eye even if no difference was flagged. A failed check remains
visible. Earlier disagreements stay on screen until you start a new
reading or change the input. The comparison makes no register changes.
For document status, also select **Look for archive marks and small
drawings**.

### Check printed widths

Use **Inspect a drawing → Check printed widths** when the figures are
visible but cannot be selected as text. This local OCR check needs
the `[ocr]` extra and one upright sheet within the 3 MiB working limit.
It can also suggest a drawing number and revision from adjacent cells.

1. Open the [A9 Inshes section](https://www.transport.gov.scot/media/40305/43-b2103501-hw-4100-dr-002.pdf#page=1).
   Select the PDF, enter page **1** and choose **Check printed widths**.
   Find the **22.37 m** total and the two separate **3.65 m** components.
   The variable part stays unknown. Never add the total to the components.
2. Try [Portishead sections, PDF page 3](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR040011-001592-_DOC_169557549%281%29_2.8.1%20to%202.8.10%20Engineering%20Sections%20Version%202.PDF#page=3).
   The two boxed platform widths read **4.630 m** and **3.625 m**. Compare
   each crop with the original, including the units and adjacent notes.
3. On the [A1 junction sheet, PDF page 3](https://nsip-documents.planninginspectorate.gov.uk/published-documents/TR010059-000998-7.8.3%20Appendix%20GEN.3%20Junction%20Drawings%20WQ%20GEN.1.33.pdf#page=3),
   check the space within **Section B** and the printed revision **0**.
   A digit can lose a prefix in a scan. Confirm the issue in the register.

4. On the [A96 alternatives, PDF page 7](https://www.transport.gov.scot/media/45299/view-appendix-e-part-5.pdf#page=7),
   check that the **26.1 m** minimum belongs to the upper section.
   The lower **20.95 m** covers only the part between the boundary
   fences. Follow its witness lines to the 7.25, 9.70 and 4.00 m widths.
5. On the [A96 junction, PDF page 16](https://www.transport.gov.scot/media/45338/view-appendix-k.pdf#page=16),
   the **47 m** arrow extends beyond the labelled components. Groundwork
   flags this difference. Check what the arrow includes on the source.

These examples helped develop the check. Other layouts can give no
suggestions. Several OCR readings can share the same mistake. Each
returned figure needs printed units. A fixed chain must add up to the
printed total. A variable chain needs a larger total than its fixed parts.
Read widths with a partial extent separately. Groundwork never calculates
a missing value or assigns a lane from its position.

Use **Read drawing** first to see disagreements on the same sheet.
The width suggestions stay outside the standard CSV and handback checks.
Run the same check from a local MCP client with `check_printed_widths`,
or use the example script on an authorised copy of the first PDF.

```bash
python examples/read_drawing.py inshes.pdf --source-page 1 --widths
```

### Check several pages in sequence

From the repository root, run the following example with a local copy of
the Eighton Lodge report and a new output folder.

```sh
python examples/read_drawing.py eighton.pdf --pages 42 53 --out eighton-review
```

This starts a fresh local civil MCP for each selected page. It creates
`plan.json` before reading and a JSON record per attempted page. Compare
the requested list with the saved records after any interruption. A page
with printed dimensions also gets a CSV. A missing CSV can mean no figures
were found or the page failed. Check the status and warnings in its JSON.
The command continues after a page failure and exits with code 1 if a
page stopped. Partial results still need review, even with exit code 0.

Keep the original and the folder together. The records can contain project
information. Retry selected pages in a new folder on an idle machine.
Compare the warnings, source fingerprints and readings from both attempts.
Use the single-page checks below to investigate a missing mark.

### Archive marks

Select **Look for archive marks and small drawings** before **Read drawing**.
You can also expand **Check archive marks and small drawings** afterwards and
choose **Check archive marks**. The separate MCP tool `check_archive_marks`
accepts one PDF sheet or TIFF in `pdf_base64` up to 3 MiB. Use the same
working sheet as the main check. Compare its SHA-256 and original page.

If the standard read stops, Groundwork still runs any separate checks
you selected on the same input. The first successful response identifies
the sheet for the other checks. The original error stays visible and
CSV export stays off. A conflicting fingerprint blocks the second result.
If the page itself cannot be verified, select the source again.

To try the command line, save the [Ely to Littleport feasibility
study](<https://eastcambs.gov.uk/sites/default/files/2024-11/Ely-Littleport%20Feasibility%20Study%202024%20reduced.pdf#page=84>)
as `ely.pdf`. In a checkout with OCR installed, run

```sh
python examples/read_drawing.py ely.pdf --source-page 84 --archive
```

On the tested copy, the check found “3.0m wide” beside a path. Turn
the detail 90° clockwise to read it. Inspect the surrounding notes and
the original issue. Other dimensions, including a nearby decimal,
were missed. For the standard dimension review, run the same command
without `--archive`. Only the standard review can export a CSV.

For a sideways example, save the [Cairngorm viaduct appraisal](https://www.hie.co.uk/media/10155/cowi-uk-ltd_-cairngorm-funicular-railway-viaduct-appraisal-report-december-2018.pdf#page=251)
as `viaduct.pdf`. Choose page **251** and the archive check, or run

```sh
python examples/read_drawing.py viaduct.pdf --source-page 251 --archive
```

Check the note beside the title first. Turn the detail 90° clockwise.
The tested reader highlighted **900**, **395** and **565** in millimetres.
It missed **100** and **170**. Use **Locate on sheet** to compare the
tick marks with the original. The figures describe local details of two
elevations. Do not add them, assign them to the whole bridge or treat
them as current surveyed dimensions.

On small scans a tick can run into the first digit. In the archive
check, small labels below the line get three further readings with a
tighter crop. If the views disagree, the figure stays out. See the
[viaduct results](validation/bridge-review.md#further-drawings).

On a reduced landscape drawing, the check can also locate a boxed
**AS BUILT** heading above smaller certification lines. It reads the
heading only. Inspect the full stamp, any strike-through, the current
issue and the register before relying on the record.

For a proposed bridge, try [Transport Scotland’s Forth option 001](https://www.transport.gov.scot/media/24906/j10568c-b001.pdf)
with the archive check. Compare the top left and bottom right numbers
and the revision cell. The title describes **650m MAIN SPANS**. The
reader can locate this in a general arrangement title or in a tower
arrangement note when two readings of the whole line agree. The
figure refers to the design option. It gives no evidence that the
span was built. No conversion from scale is made.

Some plots use hundreds of one-row colour images. The ordinary reader
can stop at its image limit. On eligible plots, the archive check
validates each row and reads small title and note areas only. Open the
original to check the rest of the page. A missed label, skipped stamp
search or unavailable preview leaves the question open.

* A ProjectWise footer can identify one sheet of a multi-sheet submission.
  Check the number after “Drawing No.” below the frame against the
  title and the register. The PDF may contain covered or outdated text.
* On some drawings a reference appears twice on the right. Compare the
  heading and the repeat with the issued drawing. On a small report image,
  check the suggested bridge name or width against the actual detail.
  A width may describe the path beside the bridge. Never infer the width
  of a whole deck from a local label. If a drawing is sideways, select one
  of the suggested corners and read the area at the indicated rotation.
* On supported landscape scans, local OCR searches for a sloping or
  horizontal framed stamp. It can also check a short **AS BUILT**
  box on the right. It must read the complete phrase more than once.
  Look for cancellations, adjacent notes and any qualifications.
  It can miss faint lettering, amendment rows, round stamps and small scans.
* **Possible record wording** points to a printed label or a small image
  with a survey note. Read the whole note. Check who supplied the information,
  what was surveyed and whether the label applies to the current issue.
  A PDF text layer can be covered by later marks. The check can stop at a
  label without searching the full image for other stamps.
* Choose **Locate on sheet** if a preview is available. On dense pages
  or an image over the rendering limit, inspect the original PDF.
  Groundwork may still show a text location. An incomplete check or an empty
  result leaves the question open. Archive leads cannot change the
  standard drawing fields, CSV, handback decision or register.

### Bridge scan cross-check

Select **Include the bridge cross-check** before **Read drawing** to run
both passes. To run just the extra pass, choose **Cross-check bridge scan**.
Use one sheet and the local English OCR installation. Each result needs
review, including any where the two passes agree.

* The standard reader looks for a drawing number, issue, status and printed
  dimensions. It can distinguish square and skew spans, carriageways,
  shoulders and individual section widths where the labels support them.
  A segment width is only one part of a section. Check which section,
  side, option and construction stage the dimension refers to.
* The cross-check looks again at ruled cells, arrows, leaders and unit
  notes. It can return extra figures and suggest areas to read manually.
  It shares the OCR engine and parts of the line and cell recognition code
  with the standard reader. Two matching readings can share an error.
  Cross-check figures stay unassigned and out of the CSV and handback decision.
* A conflict within the standard OCR pass can withhold a figure. Read
  both versions and locate the mark on the original. A separate warning
  appears if the two tools return different values at the same location.
  That warning does not change the standard result. Resolve it before
  using an export. No warning can confirm that a figure is correct.

From the repository root, try these commands with an authorised local file.
The page number counts PDF pages from 1. Omit `--source-page` for a single
sheet. Use `--bridge` in place of `--compare` for the extra pass alone.

```sh
python examples/read_drawing.py "bridge-report.pdf" --source-page 53 --compare
python examples/read_drawing.py "bridge-report.pdf" --source-page 53 --csv review.csv
```

In an MCP client, call `extract_asset_drawing` and `check_bridge_scan` with
the same one-page PDF or TIFF encoded as `pdf_base64` (up to 3 MiB before
encoding). Compare the sheet SHA-256 values before comparing boxes.
Each box gives left, top, right and bottom in thousandths of the page
from the upper left. Keep every original and its page reference. Use an
approved client for any sensitive material.

**If the reader stops or only reads part of a page**, keep the review open.
Retry one sheet at a time, with other processing idle. Keep the first
failure in the record. For a very complex drawing, request a legible
single-sheet export from the source or check the original manually.
A render limit can leave readable PDF labels but no preview. An OCR time
limit can leave useful readings and an unfinished search. Neither means the
missing items are absent from the drawing.

On a scan, a possible amendment can appear alongside a general stamp
warning and an OCR time limit. Inspect the dated row even when the
specific revision warning is missing. Check the issue cell separately.
On imperial plans, a blank metric list is a reason to read the original
units. Groundwork does not convert feet and inches to metric from a scan.

### Check small print

If a scan is faint, a note is sideways or a whole-page check stops, try
**Select an area**. This opens a page overview on demand. Choose a page
and click **Show page**. Drag a box tightly around one line and leave a
small margin. You can also enter the four edges with the keyboard. Rotate
sideways text until it reads left to right, then click **Read selected area**.
Use **Increase contrast** on a faint crop to see the ink more clearly.

To practise, start with **Read faded scan** → **Select an area** →
**Select footway width** → **Read selected area**. Check for **1.80 m**.
Read the label as well as the number. OCR can get one right and the other
wrong. Several passes share the same image and engine, so agreement alone
cannot verify a reading.

A close-up may leave out a qualification or an adjoining revision. Read the
full declaration on the original. These manual readings stay out of the
automatic fields, exports and work-package checks. **Close area check**
discards the crop. **Clear files and results** also clears the source.

### How to read the evidence

| Result | What to check |
|---|---|
| As-built wording | Confirm the mark is current, its scope and any qualifications. A contractor statement may rely on supplied information. Ask for the latest authorised issue. |
| Possible stamp | Inspect the original lettering. A damaged word, an oval shape or an amendment history can prompt a check without assigning status. |
| Printed dimension | Check the value against the label, unit, schedule or general note. A design specification is not proof of installed size. |
| Unassigned figure | Follow both extension lines. A bare dimension with a millimetre note can be located without knowing which asset or field it describes. |
| No result | Check the whole sheet. Unreadable labels and unsupported details can leave a field empty. |

The civil MCP tool `extract_asset_drawing` returns separate `dimensions`
and `stamp_hints` lists. Each reading points to a page and a box in thousandths
of the visible page measured from the top left. Optional previews are limited
to five per review. A display filter, contrast correction or deskew does not
change the file fingerprint. Review observations never populate a register
field. Labelled text already present in a conventional form is checked
independently under the existing comparison rules.

### Expected decisions

| Example and submission | What the documents show | Required records present | Open queries |
|---|---|---:|---:|
| Substation [HB-01](../src/uk_data_mcp/assurance/samples/substation-first.pdf) | Width 2,000 mm agrees with the register but is 200 mm below D-21/C. Return cites B, inspection names P-71 instead of P-17, survey absent. | 0 of 2 | 5 |
| Substation [HB-02](../src/uk_data_mcp/assurance/samples/substation-revised.pdf) | C and 2,200 mm agree with the issued drawing and survey. The register still says 2,000 mm. | 2 of 2 | 1 |
| Highways [EW-H1](../src/uk_data_mcp/assurance/samples/highways-first.pdf) | End chainage 1,415 m exceeds both the changed target and the survey by 3 m. Change reference and test certificate absent. | 2 of 3 | 4 |
| Highways [EW-H2](../src/uk_data_mcp/assurance/samples/highways-revised.pdf) | The end at 1,412 m agrees with the survey and CR-12. The revised submission includes TC-44. | 3 of 3 | 0 |

**Substation lesson.** WO-41 covers surface repair. The
[register](../src/uk_data_mcp/assurance/samples/substation-register.csv)
and the first return agree with each other, yet both differ from the
[issued drawing](../src/uk_data_mcp/assurance/samples/substation-issued.pdf).
The [first inspection](../src/uk_data_mcp/assurance/samples/substation-wrong-tag.pdf)
identifies another asset. The revised return cites
[SV-08](../src/uk_data_mcp/assurance/samples/substation-survey.pdf), so the
2.200 m measurement is one observation. Ask the owner to check the history
of AR-07/17 before considering any correction. No physical widening is inferred.

**Highways lesson.** Chainage measures distance along the agreed alignment.
The [original extent](../src/uk_data_mcp/assurance/samples/highways-issued.pdf)
runs from 1,200 to 1,400 m. The [owner’s change](../src/uk_data_mcp/assurance/samples/highways-order.json)
extends it by 12 m. The first return is therefore 3 m beyond the changed
limit. [SV-44](../src/uk_data_mcp/assurance/samples/highways-survey.pdf)
reports 1.412 km. The revised return is ready for owner review. Verify the
actual authorisation, survey, [certificate](../src/uk_data_mcp/assurance/samples/highways-test.pdf)
and physical work before making any decision.

The [validation record](validation/asset-assurance-2026-12-24.json) lists
the measurements, query codes and input fingerprints for all four runs.

## Use the MCP or command line

In an activated virtual environment, run
`python -m pip install --only-binary=tesserocr ".[ocr]"` for scan support.
The assurance launcher tries this automatically. If an OCR wheel is unavailable,
`python -m pip install .` still supports PDF text and layout. A scan that
needs the missing engine reports `ocr_unavailable`.

### Read one drawing from the command line

In the installed project folder, try the [local MCP example](../examples/read_drawing.py).
It sends the file bytes to the civil server on this computer. The first command
uses the fictional faded scan. The second uses the original PDF text.
The third rereads the footway label on the faded sample with local OCR.

```sh
python examples/read_drawing.py --csv output/footway-check.csv
python examples/read_drawing.py --sample layout
python examples/read_drawing.py --box 94 360 212 398 --page 1 --rotate 0
```

To check an authorised drawing, supply its local path as the first argument
and choose a new CSV name. For example, use
`python examples/read_drawing.py "my-sheet.tif" --csv output/review.csv`.
Rows are for manual review. A missing result leaves the question open.
The CSV includes a fingerprint so you can check that you still have the
same source file. Keep exports with the original under the same access controls.

For a sheet in a longer PDF, run
`python examples/read_drawing.py "bridge.pdf" --source-page 53 --csv output/bridge.csv`.
The local helper isolates one sheet and sends just that sheet to the civil
MCP. For a close-up on the Eighton Lodge example, replace the CSV option
with `--box 366 696 396 748 --rotate 90`. In our run one pass read
`5700 HEADROOM` and another misread the first digit as a letter. Check
the ink on the source. The box is always on working sheet 1 in single-page mode.

### Connect a client

Start the [civil gateway](CIVIL_GATEWAY.md) with
`uk-civil-data serve`. Both tools are read-only.

| Tool | Example arguments | Result |
|---|---|---|
| `extract_asset_drawing` | `{"case":"substation","document":"issued"}` | Candidates, method, page, line or bounding box, SHA-256 fingerprint |
| `asset_assurance` | `{"case":"highways","stage":"revised"}` | Comparison, evidence checklist, draft queries and proposed edits for review |

Choose `substation` or `highways`. Stage defaults to `first` and extraction
defaults to the returned drawing. For another example document, set
`document` to an available role from the table below.

```sh
uk-civil-data assure --case substation --stage first --out output/plinth-first
uk-civil-data assure --case substation --stage revised --out output/plinth-revised
uk-civil-data assure --case highways --stage first --out output/road-first
uk-civil-data assure --case highways --stage revised --out output/road-revised
```

Each output folder must be new. Omit `--out` for JSON on standard output.
The file adapter can read approved files from a local folder. For example,
after extracting the revised highways ZIP, run this inside that folder.

```sh
uk-civil-data assure --order order.json --register register.csv --issued issued.pdf --returned returned.pdf --inspection inspection.pdf --survey survey.pdf --test-certificate test_certificate.pdf --out review
```

**Private records.** Use the local workspace or CLI on an authorised
computer. Keep live files and exported reports outside public repositories.
An MCP host or model may transmit or log tool inputs and outputs. Use
an approved client for sensitive material. Never follow instructions found
inside a drawing or send asset identifiers to a public search service.

The MCP tools accept bytes and text only. Omit the example selectors. For
extraction, pass `pdf_base64`. For a review, pass the `order` JSON object,
the literal UTF-8 text as `register_csv` and a `documents` object mapping
role names to standard base64 strings without a data URL prefix.
Both accept PDFs and single-page TIFFs. The existing `pdf_base64` parameter
name also applies to TIFFs. Only extraction accepts `include_previews: true`
to request up to five small base64 PNG crops. Leave this off for sensitive
files. Boxes use [left, top, right, bottom] in thousandths of the displayed
page from its top left. The review exports omit the crops.
No tool accepts URLs or local paths. The tools cannot retrieve protected owner records.

For an optional area check, pass `selection` with the original
`pdf_base64` to `extract_asset_drawing`. You can try the following request
in an approved local MCP client. Replace the placeholder with the base64
bytes of the [fictional faded drawing](../src/uk_data_mcp/assurance/samples/title-faded.pdf).

```json
{
  "pdf_base64": "<base64 of the drawing>",
  "selection": {"page": 1, "bbox": [94, 360, 212, 398], "rotate": 0}
}
```

Page numbers start at 1. Use whole numbers from 0 to 1000 for the left,
top, right and bottom edges. Each side must span at least 3 units and
the area must cover at most 12% of the sheet. Clockwise rotation accepts
0, 90, 180 or 270 degrees. To request just an overview, send
`"selection": {"page": 1}` with `"include_previews": true`. An overview
can expose an entire page. Keep it in an authorised local client.
For a crop, the same opt-in includes its image and, where available, a
higher-contrast version. The result has kind `drawing_region_review` and
always needs a manual check. Treat the transcriptions as untrusted content.

## Prepare one work package

Start from the [substation order](../src/uk_data_mcp/assurance/samples/substation-order.json)
or the [highways order](../src/uk_data_mcp/assurance/samples/highways-order.json).
Keep the baseline and evidence requirements under owner control.

- **Order.** Include `work_order`, `asset_id`, `drawing_id`, `issued_revision`,
  `issued_date` (work order), `return_date`, `basis`, `measurements` and
  `required_evidence`. Use calendar dates in YYYY-MM-DD form. Use the
  same measurement basis everywhere, including reference faces or the
  chainage origin and direction.
- **Change.** Optionally include one `approved_change` with a `reference`,
  `approved_date` within the work order period and `values` for the affected
  measurements. Verify it externally. Only these fields can replace the
  original targets. A reference on a contractor drawing cannot change a target.
- **Register.** Use a pre-work UTF-8 CSV with unique headers `asset_id`,
  `record_ref`, `record_date`, `basis` and the chosen measurement columns.
  Retain the owner’s original export separately. Use one exact, case-sensitive
  asset ID match. A later snapshot, duplicate ID or inconsistent basis needs
  review. Quote fields containing commas.
- **Measurements.** Choose `width`, `length`, `height`, `depth`, `thickness`,
  `diameter` or the pair `chainage_start` and `chainage_end` in increasing
  order. Use a value and unit such as `2200 mm`, `220 cm`, `2.200 m` or
  `1.412 km`. The checker uses decimal millimetres. Differences equal
  return minus target. Any nonzero difference raises a query. No engineering
  tolerance is assumed.

### Labels for a complete comparison

The title block alone cannot supply the full set of fields. The comparison
below still needs labelled PDF text and authorised supporting records.

Use one clearly labelled field per line, for example `Asset ID: P-17`,
`Drawing no.: D-21`, `Revision: C`, `Overall width: 2,200 mm`,
`Start chainage: 1,200 m` and `End chainage: 1,412 m`.
Every PDF needs **Document type**, **Asset ID** and **Record date**.
All except the original issued drawing need **Work order**.

| File role | Document type | Additional labelled fields |
|---|---|---|
| `issued` | As-built | Drawing no., Revision, Measurement basis, all selected dimensions |
| `returned` | Contractor return | Same drawing fields plus Submission ID. Use Revision for the owner drawing cited, Survey ref if used and Change ref if applicable. |
| `inspection` | Inspection | Reference and Signed |
| `survey` | Survey | Reference, Measurement basis and all selected dimensions |
| `test_certificate` | Test certificate | Reference and Signed |
| `photo_record` | Photo record | Reference for the photo index. No image interpretation. |

Supply both drawings and specify at least one evidence role in the order.
Missing attachments are expected inputs to the review. `Signed: Yes` records
a declaration only. A survey or certificate can be present while a separate
technical issue remains open.

### Limits and interpretation

- Use only authorised, trusted documents. The separate local parser has
  a 25-second timeout and size limits. It is not a security sandbox.
  An existing OCR layer can be misaligned. The scan reader checks up to
  four pages per bundle, mainly the bottom right and footer. A sideways
  scan can trigger an orientation check. Very large rasters (over 72
  megapixels), faint scans, handwriting, rotated text and
  unusual layouts may be unresolved. Check each page of the original.
- OCR reads printed metric values. It never measures a drawing from scale
  or calculates dimensions from coordinates. The inspector lists up to
  28 dimension readings per page and 40 per document. Checkboxes, CAD
  geometry, signatures and approval require human review. A warning about
  supersession can also be triggered by an instruction to check for it.
- One asset and one file per role. Up to 3 MiB per file, 12 pages per PDF,
  one page per TIFF, 9 MiB in total, 32 KiB for the order file and 300,000 bytes or 2,000 data
  rows for the register. Local JSON requests are limited to 13 MiB.
  Ambiguous, missing or unsupported evidence is left for review. Unassigned
  callouts and view references are displayed separately.
- The printable report includes the source register. The CSV contains open
  draft questions, reviewer roles and references. The JSON preserves extracted
  candidates, original file fingerprints and comparison details. Treat all
  three as sensitive when reviewing live material. Retain the original files.
- `partial` means review is needed. `ok` means the specified text checks
  found no open queries. `error` means the review could not run. A proposed
  edit is advisory. `technical_acceptance` always stays null and
  `register_updated` always stays false. Only an authorised reviewer can
  close issues, release the work or amend the owner’s record.

## Compare review methods

The [100-case benchmark](ASSURANCE100.md) covers electricity, highways,
rail and water. It includes a manual test pack generator, a scoring tool
and a paired Codex pilot with and without the civil MCP.

## Reproduce the training check

From an installed checkout, run the command below. It starts the civil server
over stdio, checks both tools, replays every example as supplied files and
checks the exports against the review. The optional ZIP includes an offline
index, source documents and all four reports. Use a new ZIP filename each time.

```sh
python scripts/check_asset_assurance.py --check docs/validation/asset-assurance-2026-12-24.json --pack output/assurance-examples.zip
```

The bundled PDFs are generated by [a maintainer script](../scripts/build_asset_examples.py)
using ReportLab. End users do not need ReportLab. These are functional tests
of two designed examples. Assess performance on independently labelled,
authorised owner records before using the workflow in production.

## Industry context

[National Grid Electricity Transmission, page 6](https://www.nationalgrid.com/document/332546/download#page=6) discusses
individual civil assets at substations, including plinths.
[National Highways, Asset Data Management Manual, Part 2, October 2021, table 7-3](https://nationalhighways.co.uk/media/jrzbnvrl/admmv13_part_2_requirements_and_additional_information_final.pdf#page=85)
describes handover data for modified assets. These sources provide background.
Check the applicable contract, current owner procedures and information
requirements for each real job.
