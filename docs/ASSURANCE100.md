# Groundwork handback benchmark

**Pilot, 23 December 2026.** Codex identified the same 187 expected findings
with and without the civil MCP on 100 synthetic work packages. Both passes
matched the complete issue set in all 100 cases, with zero omissions and
zero extra findings. The pilot cannot establish an accuracy advantage, a
labour saving or performance on real records.

[Download the participant ZIP](../examples/assurance100-manual.zip) ·
[Case-level answers and timings](validation/assurance100-pilot.json) ·
[Generator and scorer](../scripts/assurance100/) ·
[Groundwork workflow](ASSET_ASSURANCE.md)

## What was measured

| Sector and fictional task | Cases | Clean | Injected defects | Expected findings | Direct Codex | Codex with MCP |
|---|---:|---:|---:|---:|---:|---:|
| Electricity, plinth width | 25 | 5 | 42 | 49 | 49 | 49 |
| Highways, embankment extent | 25 | 5 | 44 | 50 | 50 | 50 |
| Rail, platform drainage extent | 25 | 5 | 39 | 44 | 44 | 44 |
| Water, chamber depth | 25 | 5 | 40 | 44 | 44 | 44 |
| Total | 100 | 20 | 165 | 187 | 187 | 187 |

The four sectors use one template each. The two linear assets share a
chainage check. There are 40 distinct answer sets, 27 single-defect cases
and 53 multi-defect cases. Each of 22 incorrect returns also disagrees with
the survey. These produce two reportable findings each. The 187 findings
are correlated and should not be treated as independent trials.

| Measurement | Direct Codex | Codex with MCP | Manual |
|---|---:|---:|---:|
| Exact cases | 100/100 | 100/100 | Pending |
| Precision, recall and F1 | 1.00 each | 1.00 each | Pending |
| Misses / extra findings | 0 / 0 | 0 / 0 | Pending |
| Clean cases flagged | 0/20 | 0/20 | Pending |
| Total tool execution | 0.907 s | 47.829 s | Inapplicable |
| Median tool execution per case | 8.90 ms | 454.60 ms | Inapplicable |
| End-to-end review time and cost | Unmeasured | Unmeasured | Pending |

Direct timing covers local PDF extraction and short field transcription.
MCP timing includes encoding, a local stdio request, isolated parsing,
validation, comparisons and query generation. MCP startup and tool discovery
took another 2.328 s once. Neither series includes ZIP reading, writing
results, coding, Codex inference or engineering verification. The two timers
cover different operations. Do not use their ratio as a reviewer speedup.
No token billing data or human times were available. Missing costs are null.

### Design and limitations

One Codex conversation designed the cases, read 100 short direct-input
summaries in four batches, recorded its answers, then called the installed
civil MCP on all 100 original file bundles and classified its findings.
The first pass used Python and pypdf without MCP. The reader selects the
exact register matches and relevant fields from these fixed forms. It does
not compute the answer. Recurring identifiers were shortened for display.
The common issue and change dates were 2 and 12 April 2026. The second
pass classified MCP findings using the same vocabulary. No independent AI
sessions, human reviewers or owner documents were used. The author knew
the fault design and the second pass could remember the first. This is an
open-book workflow check with an obvious ceiling effect.

The generator defines the injected faults before either pass. The scoring
key is derived from that ledger independently of MCP output. Engineers
have not adjudicated the key. The direct view omits fields that never
vary in this exercise. There are no scans, complex drawings or owner-specific
approval rules. The pilot measures issue identification, excluding the
quality of the narrative or the correctness of an engineering decision.

### Reproduce the software steps

Use the checkout root, Python 3.11+ and an activated virtual environment.
The pilot ran on Windows with Python 3.12.14, pypdf 7.4.2, MCP 2.3.0
and [civil server edb045f](https://github.com/cona8888/uk-data-mcp-servers/commit/edb045f4ada93045dd243559387d5a116847ab53).
Use a new folder for each run. All inputs are synthetic.

```sh
python -m pip install .
python -m scripts.assurance100 generate output/pilot
python -m scripts.assurance100 direct output/pilot/manual.zip output/pilot/direct.json
python -m scripts.assurance100 mcp output/pilot/manual.zip output/pilot/mcp.json
python -m scripts.assurance100 verify output/pilot/key.json docs/validation/assurance100-pilot.json output/pilot/direct.json output/pilot/mcp.json
```

The default seed is 231226. The ZIP contains 576 one-page PDFs, 100 work
orders, 100 registers, instructions, an index and a shuffled response sheet.
The key is a sibling file. Keep all outputs except the manual ZIP away from
participants. Use only trusted generated packets.

The two commands prepare model inputs. They make no model calls. Verification
recomputes case fingerprints and scores from recorded answers, and compares
the hashes of the replayed views. It does not regenerate a model's judgments
or require identical wall times. The direct and assisted answers in the
pilot file use space-separated codes, with NONE for a completed clean review.
Each view hash covers the full machine-prepared field summary or query list
before display shortening. Source fingerprints cover sorted filenames and
the SHA-256 of their contents. ZIP timestamps are excluded.

## Run the manual review test

1. Appoint a coordinator. For a fresh blinded study create a private variant
   with `python -m scripts.assurance100 generate output/study --seed 918357`.
   Choose your own undisclosed seed for actual recruitment. The public pilot
   answers can spoil the default set. A new seed changes cases and requires
   rerunning **both** Codex arms on that same pack before any comparison.
2. Give reviewers only `manual.zip`. Extract locally, read `START.md` and use
   the supplied `responses.csv` order. Allow blocks of 20 with untimed breaks.
   Use anonymous participant codes. Keep the key, completed sheets and any
   cost data out of version control. The pilot has no completed human rows.
3. Use two independent reviewers per case. If practical, reverse the order
   for the second reviewer. Log interruptions. Have a third reviewer
   adjudicate disagreements against the originals before unblinding scores.
   Preserve original responses and publish any key corrections separately.
4. The scorer requires one row per case. Mark unfinished decisions as
   `abstain`, give the reason and time, and leave codes empty. Use `complete`
   and `NONE` for a reviewed clean case. For discrepancies, enter the codes
   from the guide and a source, value and action. Record measured seconds.
   Leave cost blank unless known. If using an agreed labour rate, compute
   labour separately as seconds × hourly rate / 3,600. Record metered model
   and infrastructure costs separately, with no double counting.
5. Score each completed sheet separately, keeping outputs local.

```sh
python -m scripts.assurance100 score output/study/key.json output/study/R01.csv output/study/R01-score.json
```

For the public pilot pack use its own `key.json` instead. The scorer reports
exact-set accuracy, per-sector scores, missed and extra codes, clean false
alarms, abstentions and timing. It checks that notes are present. A human
must assess the quality of the supporting evidence. An abstention earns no
exact-case credit and all expected findings count as missed. Precision is
TP / (TP + FP), recall is TP / (TP + FN), and F1 is 2TP / (2TP + FP + FN).
An undefined denominator gives null. Total cost is null if any row lacks cost.

### Independent replication

For a defensible comparison, freeze a new pack and have independent experts
check it first. Use fresh contexts, the same model version, time budget,
instructions and tools except for MCP access. Randomise order and keep keys,
other reviewers' work and the public repository away from those contexts.
Collect a complete response sheet for each run. Record the model version,
token usage, actual rates and time from opening the case to submitting the
answer. Compare paired cases and report uncertainty by case and reviewer.
Use held-out layouts and independently sourced records before drawing
conclusions about deployment.

Give both arms the same review task and vocabulary from `START.md`, replacing its
manual-only restriction with their assigned tool access. A sample prompt follows.

> Review this fictional handback against the order, pre-work register,
> issued drawing, return and attachments. Use only supplied evidence.
> Return the applicable codes, cite the document and field for each issue
> and give one follow-up action. Enter NONE for a completed clean review.
> Abstain if the evidence cannot support a decision. Never approve work
> or change a register.
