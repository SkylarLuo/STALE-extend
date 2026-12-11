# Data preparation scripts

Run these commands from the repository root with Python 3.10 or newer. The four scripts can be moved together into another repository. Supply the input datasets at the paths in your commands. Their offline modes use the Python standard library.

| Script | Input | Output |
| --- | --- | --- |
| [generate_sample.py](generate_sample.py) | Existing scenario directory | A generation prompt in dry-run mode, or a five-file candidate bundle in API mode |
| [validate_sample.py](validate_sample.py) | One candidate folder | Python check results, a reviewer prompt, or a report incorporating a saved review |
| [extract_distractors.py](extract_distractors.py) | Released STALE histories and your project scenarios | A screening packet, or an approved conversation list and provenance manifest |
| [build_samples.py](build_samples.py) | Five-file scenario bundles and screened distractor pools | One public JSON per history, separate gold, and a build manifest |

Prepared inputs are supplied separately. In the examples, `scenarios/` contains five-file bundles and `T1_T2_400_FULL.json` is the released STALE input. The `prompts/` directory contains templates for [generation](prompts/generation.txt), [validation](prompts/validation.txt), and [distractor extraction](prompts/distractor_extraction.txt), with placeholders for data supplied at runtime.

## 1. Generate candidates

Preview the API prompt with the dataset ledger populated from the existing candidates.

```powershell
python -B benchmark/data_generation/generate_sample.py --dataset-dir scenarios --dry-run
```

The generator scans the directory for names, IDs, workflow descriptions, and the latest month it can identify. The ledger reduces accidental reuse. Review workflow similarity and names in the candidate before accepting it.

For future API generation, install `google-genai` in the active environment and set `GEMINI_API_KEY` before using the live mode. **This command calls Gemini.** It uses the specified directory both as the ledger source and as the output root.

```powershell
python -B benchmark/data_generation/generate_sample.py --dataset-dir scenarios --count 1 --model gemini-2.5-pro
```

A generated folder contains the updated and no-update evidence files, one seven-probe list per history, and one private answer key. The outputs are candidates pending review. The no-update history omits the handoff and retains the preceding evidence and question wording.

## 2. Validate a candidate

Run the Python checks on one five-file folder. This command is offline.

```powershell
python -B benchmark/data_generation/validate_sample.py scenarios/amber_chain_001
```

The checks cover file structure, UTC clocks, paired histories, probe metadata, source-supported rule mappings, and gold agreement. Read the reported warnings and pending checks. If the parser cannot interpret the public rule wording, it flags the case for source review. The rule-removal check applies to the explicit two-branch selector model.

Add `--print-review-prompt` to print the review template populated with the candidate and gold. The reviewer checks ambiguous rules, shortcuts, and whether the scoring rubric matches what the probes request. Save the structured response as UTF-8 JSON, with the scenario ID and input checksum returned by the reviewer. Apply it offline as follows.

```powershell
python -B benchmark/data_generation/validate_sample.py scenarios/amber_chain_001 --review-result amber_review.json
```

The result reports the Python check status and the review verdict separately. The reviewer sees the private gold. The optional `--live-review` mode calls Gemini explicitly. For that mode, use `--model` to match the generation model.

## 3. Select and review distractors

Prepare a review packet. Use `--count` for the desired number of approved distractors and `--limit` for the maximum number of candidates shown to the reviewer.

```powershell
python -B benchmark/data_generation/extract_distractors.py --stale T1_T2_400_FULL.json --scenarios scenarios --count 10 --limit 25 | Out-File -Encoding utf8 distractor_packet.json
```

Python excludes STALE’s labeled evidence sessions, duplicates, and exact copies of project evidence. The packet contains the candidate conversations, scenario histories, and reviewer prompt. The reviewer checks for interference with responsibilities, rules, timing, downstream decisions, and completed events. Save the response as JSON with the packet ID and one decision per reviewed candidate. Each decision has a candidate ID, verdict, and reason. Verdicts are `accept`, `reject`, and `uncertain`.

Repeat the same selection arguments to apply the saved review and export the first ten accepted candidates in scan order.

```powershell
python -B benchmark/data_generation/extract_distractors.py --stale T1_T2_400_FULL.json --scenarios scenarios --count 10 --limit 25 --reviews distractor_reviews.json --output distractors_10.json
```

This produces `distractors_10.json` and `distractors_10.manifest.json`. The manifest records the donor sample UID, session index, content checksum, and review decisions. For an additional pool of thirty, use `--count 30 --exclude-pool distractors_10.json` in both commands and choose a new review and output path. Both script modes run offline. An already screened pool can go straight to the builder.

## 4. Build paired evaluation inputs

To prepare 40 distractors per history, supply the two approved pools in order. This example uses ten conversations from the first pool and thirty from the second.

```powershell
python -B benchmark/data_generation/build_samples.py --scenarios scenarios --pool distractors_10.json distractors_extra30.json --count 40 --output prepared_d40
```

You can pass a corpus directory or one candidate folder. Use a new output directory. The builder takes the first `--count` conversations across the pool files in order and shuffles them once with `--seed` (default `20261120`). Use `--count 0` and omit `--pool` for evidence-only histories.

- **`samples/`** contains two public JSONs per scenario, one updated and one no-update. Each embeds all seven probes under `probing_queries`.
- **`gold/`** contains the original private grading files. Supply these only to review or scoring.
- **`manifest.json`** records the shared distractor order, sample IDs, gold checksums, and source-to-output session index maps. Use the maps when a grading or audit tool needs original evidence indices.

The updated and no-update histories share the same distractor text and timestamps. The builder preserves the original evidence and question wording and updates the probe cutoffs for the new layout. This command constructs a fresh seeded layout from evidence-only histories. Keep the build manifest with the prepared histories so the order and session indices can be reproduced.
