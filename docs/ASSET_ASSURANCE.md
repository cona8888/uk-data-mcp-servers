# Infrastructure Asset Assurance

Use Groundwork to compare a contractor’s handback with the owner’s work order,
asset register and issued drawing. It records discrepancies, checks the
specified attachments and drafts questions for the next reviewer.

**The two training examples use fictional records.** No asset owner participated
in these reviews. In a separate [public highways test](validation/public-highways.md),
the extractor missed all seven as-built drawing numbers. Check each field
against the original sheet, including when **Inspect one PDF** reports `ok`.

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
   reproduce the review. Leave missing attachments blank. **Inspect one PDF**
   shows only the extracted fields and their sources.

If Groundwork is already running, follow **Infrastructure Asset Assurance**
from its sidebar. Restart after updating the installation.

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

The [validation record](validation/asset-assurance-2026-12-22.json) lists
the measurements, query codes and input fingerprints for all four runs.

## Use the MCP or command line

Install the checkout with `python -m pip install .` in an activated virtual
environment. Start the [civil gateway](CIVIL_GATEWAY.md) with
`uk-civil-data serve`. Both tools are read-only.

| Tool | Example arguments | Result |
|---|---|---|
| `extract_asset_drawing` | `{"case":"substation","document":"issued"}` | Text candidates, ambiguities, page and extracted line numbers, PDF fingerprint |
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
role names to standard base64 PDF strings without a data URL prefix.
No tool accepts URLs or local paths. The tools cannot retrieve protected owner records.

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

### PDF labels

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

- Use authorised, trusted, text-based PDFs. A separate local parser has a
  timeout and size limits. It is not a security sandbox. This version uses
  [pypdf text extraction](https://pypdf.readthedocs.io/en/stable/user/extract-text.html).
  It cannot read pixels, infer drawing scale, interpret CAD geometry or
  authenticate signatures. PDF text order and an existing OCR layer can
  be wrong. Inspect every original page and revision history.
- One asset and one PDF per role. Up to 3 MiB and 12 pages per PDF, 9 MiB
  across PDFs, 32 KiB for the order file and 300,000 bytes or 2,000 data
  rows for the register. Local JSON requests are limited to 13 MiB.
  Ambiguous, missing or unsupported evidence is left for review. Unassigned
  callouts and view references are displayed separately.
- The printable report includes the source register. The CSV contains open
  draft questions, reviewer roles and references. The JSON preserves extracted
  candidates, original PDF fingerprints and comparison details. Treat all
  three as sensitive when reviewing live material. Retain the original files.
- `partial` means queries remain. `ok` means the specified text checks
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
python scripts/check_asset_assurance.py --check docs/validation/asset-assurance-2026-12-22.json --pack output/assurance-examples.zip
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
