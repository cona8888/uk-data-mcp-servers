# Reproducing the bridge drawing checks

[Findings](bridge-review.md) · [Try Eighton Lodge](../ASSET_ASSURANCE.md#check-a-bridge-report) · [Scoring rules](scan-protocol.md#what-counts)

## Check the results without the drawings

From a checkout of this repository with Python 3.11 or newer, run

```sh
python -m pip install .
python scripts/compare_bridge_scans.py
python scripts/bridge_results.py --out output/bridge-results.html
```

After installation these commands work offline without Tesseract. The
[comparator](../../scripts/compare_bridge_scans.py) prints counts. For
example, `1>25/26` means one match before and 25 after, on the same 26
eligible pages. Add `--json` for individual fields, methods, gains,
losses, warnings, unassigned figures and breakdowns.

Open `output/bridge-results.html` in a browser. Choose a set, a copy
quality and a source subset. **Show in list** changes only the list, so
the counts keep the same denominators. Expand a row for both readings,
target locations, returned dimensions and the publisher link. Only
publisher and guide links need the internet. The [viewer](../../scripts/bridge_results.py)
covers drawing groups tested at four input qualities, excluding report
controls. The comparator includes the other tests.

The [summary](bridge-summary-2026-12-27.json) pins the counts, reader
fingerprints and label files. A change record stores changed fields and
the digest of the complete rows before and after applying those changes.
For older sets the first base is the preceding release's `twelfth` receipt.
Apply its `before` changes for the fresh baseline, then `after` to reconstruct
the new results. For newly selected pages the baseline rows are stored in
full. The trial and final changes both start from that baseline. Empty
changes mean identical recorded outputs.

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
| [First reader](https://github.com/cona8888/uk-data-mcp-servers/tree/af41a95df09f26be5bd7d0d07a465e4ead1f9cfc) | [First labels](https://github.com/cona8888/uk-data-mcp-servers/commit/5e7fbb9d16b1355980e8b9096866bca8aebcd82b) for 102 pages. The errors informed the final reader. Only the first trial was unseen here. |
| [Final reader](https://github.com/cona8888/uk-data-mcp-servers/tree/21d4b232972a3af03094c731dc225c0622009503) | [Confirmation labels](https://github.com/cona8888/uk-data-mcp-servers/commit/d5466bfecf0ef33ae8708a82294e82142f62e955) for 145 pages. This is the primary test of new UK sheets. |
| [Additional archive controls](https://github.com/cona8888/uk-data-mcp-servers/commit/3b254002b67fb2db86f0ee1835b836472f0e9272) | 37 pages from eight files. All involve familiar projects. They are separate from both the main confirmation and the repeat scores. |

The reader fingerprint covers the Python files in `uk_data_mcp.assurance`,
in filename order, with CRLF normalised to LF. It includes the filename,
a zero byte and the SHA-256 digest of each file. The web inspector and CLI
can select a page before extraction. That separate route has its own test.
It did not replace the standard one-page input in either matched run.

### Main confirmation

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
220 MiB. A complete cached collection took about 5.5 GiB, including
some repeated files in different study directories. Publisher rights
still apply. `--fetch` downloads missing public documents into ignored
`data/raw` directories. Omit it for cache-only operation. Each file has
a byte count and digest. Investigate a change before testing a new
edition. No user drawings are needed.

For a chosen group, use `--suites structures` for the A1 test and
its three stresses, `--suites confirmation` for the new original pages or
`--suites archive` for the additional originals. `copies` adds all three
image stresses for the new selections. `repeat` and `repeat-copies` cover
the other earlier sets. `--resume` skips existing files. Keep one result
directory per comparison. The comparator checks the complete set.

### Full paired replay

Allow several days on one computer. The recorded first passes used
concurrent batches, each with its own stdio server and one request at
a time. For a lower-load reproduction the runner works sequentially.
Do not run other benchmark jobs during the serial diagnostics.
Use the current environment from the short example and make two more
environments. These examples use POSIX executable paths. On Windows
use `..\gw-before\Scripts\python.exe` and `..\gw-trial\Scripts\python.exe`.

```sh
python -m venv ../gw-before
python -m venv ../gw-trial
../gw-before/bin/python -m pip install --only-binary=tesserocr "uk-data-mcp-servers[ocr] @ git+https://github.com/cona8888/uk-data-mcp-servers.git@67caa3066135dd037d33b037360dd5df97cb6a30"
../gw-trial/bin/python -m pip install --only-binary=tesserocr "uk-data-mcp-servers[ocr] @ git+https://github.com/cona8888/uk-data-mcp-servers.git@af41a95df09f26be5bd7d0d07a465e4ead1f9cfc"
../gw-before/bin/python scripts/run_bridge_benchmark.py --suites all --fetch --out output/run
../gw-trial/bin/python scripts/run_bridge_benchmark.py --suites all --fetch --out output/run
python scripts/run_bridge_benchmark.py --suites all --fetch --out output/run
python scripts/compare_bridge_scans.py --runs output/run --save output/check
python scripts/bridge_results.py --source output/check --out output/recheck.html
```

The first reader runs only the first trial and its copies. The two main
readers run every suite. A fresh comparison does not silently reuse the
published visual review. To verify a separate review of the new run,
supply `--audit path/to/review.json` with `--runs` and a new `--save`
directory. The comparator rejects changed readings and missing reviews.
