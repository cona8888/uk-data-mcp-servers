# A paired pilot for lecturers and engineering teams

**Proposed protocol, version 1.** No participant results have been collected. This is a feasibility study of evidence review. It cannot qualify a product for engineering design.

## The question

Can a second reviewer reconstruct a preliminary ground investigation (GI) decision faster with Groundwork while retaining the sources, material uncertainties and need for further work?

The [SOBI comparison](SOBI_BENCHMARK.md) measures which mapped records appear. A separate human study must establish whether engineers and students select useful evidence, understand limitations and make defensible decisions.

## Before starting

- Invite one university group and one independent practitioner team. Aim for four students or researchers and four practitioners for a first usability pilot. Eight is a practical starting point, without a statistical power claim. Seek appropriate institutional ethics advice, consent, data permissions and partner agreements before recruitment or recording. Participation should be voluntary and separate from academic assessment.
- Use two previously unseen, permission-cleared case packets of similar complexity. Use the public Leeds and Birmingham examples only for training. Prepare a distinct failure case covering a missing source or unsupported nation. Avoid live client projects, private locations and identifiable comments.
- For each case, prepare a **single fixed evidence set**. Save the source IDs, edition, terms, retrieval times, relevant records, positions, units and known omissions. Give the manual arm the same data as a plain folder, spreadsheet and GIS layer. Give the assisted arm a saved Groundwork study plus access to those same original records. Hold time limits, instructions and access to original logs constant. Run without a language model to isolate the workflow. A separate live retrieval trial can compare data discovery against BGS GeoIndex and provider portals.
- Ask two independent geotechnical reviewers to prepare answer keys before the sessions. They should label each must-find item, permissible alternatives, critical omissions and supporting page or query. Record their initial agreement, reconcile disagreements and retain the rationale. Record what makes an index record relevant, such as a compatible geological setting, useful depth, reliable location and available original log.
- Fix the version, scripts, training time and decision rules. Record protocol changes before examining the next batch. Keep participant codes separate from consent forms and avoid storing participant data in this repository.

## Run each session

Give everyone the same short practice exercise. Rotate the following four sequences within each group to balance case and order effects. Each person sees each assessed case once.

| Sequence | First task | Second task |
|---|---|---|
| 1 | Manual A | Assisted B |
| 2 | Assisted A | Manual B |
| 3 | Manual B | Assisted A |
| 4 | Assisted B | Manual A |

**Task brief for each case.** Identify the two most useful records or explain why fewer qualify. Trace one observation to a source, date, quality and unit. Explain whether the result list covers the site. Name the three most important outstanding questions, state the next action and give a test for closing each. Hand the evidence and your reasoning to a second reviewer. Leave unsupported design values unknown.

Use a common 25-minute cap per task, recording actual time and incomplete work. Start timing on opening the packet and stop at handover. Record interventions without silently correcting answers. Use the same short failure exercise after both tasks. Ask what an empty response, a timeout and an omitted jurisdiction mean. Score it separately.

## Measure the result

Use the [blank CSV](../examples/review_pilot_template.csv) locally under `reports/`. Each line represents one participant, case and method after reconciliation. Record separate initial scorer files before adjudicating. Use integer counts and seconds, `yes` or `no` for completion, and a blank when a field is inapplicable. Never turn a missing result into zero.

| Measure | Operational definition |
|---|---|
| Primary outcome | Count of required evidence items correctly traced divided by the fixed number required per case. Correct means matching source, location and the applicable date, units, datum and quality. |
| Critical mistakes | Count and describe any unsupported design value, false absence, missed critical uncertainty, wrong jurisdiction, wrong datum or fabricated evidence. A plausible-looking output cannot compensate for one. |
| Relevant evidence | Number of selected IDs adjudicated relevant divided by selected IDs. Report the selected count too. Where no ID qualifies, score a justified abstention separately. |
| GI action quality | Count of the three required priority questions with a defensible evidence link, next action and closure test. Record disagreements before consensus. |
| Time and help | Seconds to handover, intervention count and unfinished tasks. Report completions separately. Do not compare only the fastest successful participants. |
| Handover | Can a second reviewer recover the cited observation and explain the limits using only the delivered files? Record their success and time. |

Present each person's paired assisted-minus-manual difference, medians and ranges, then show separate results by role, case and order. For a small pilot, use descriptive findings and individual failure examples. Do not treat individual index records as independent users. Record missing outcomes and cap hits. Agreement between the two scorers should be measured before reconciliation and reported alongside areas of dispute.

**Decision rule for this pilot**. Pause progression to a larger study if any critical error is unresolved or assisted review loses required evidence. Diagnose each error and retest on fresh cases. Only claim a time benefit if quality is preserved and the paired observations support it. Use pilot variance and partner-defined tolerances to size an independent follow-up.

## Partner outputs

- **University**. A versioned teaching pack, answer key and reproducible analysis using de-identified data where permitted.
- **Industry**. A sample evidence register, reasons for exclusions, owners and dates for GI actions, and a documented review of the highest-risk mistakes.
- **Maintainers**. Turn each reproducible failure into a permission-cleared regression test. Keep decisions, release notes and limitations public where possible. Publish only agreed aggregate results.
