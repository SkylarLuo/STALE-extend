# Current memory methods: portable teammate handoff

Prepared November 29, 2026 for an OpenAI-compatible **local model**. Run from this
directory after cloning the repository. Windows, macOS and Linux use the same
Python commands. No saved experiment results, personal credentials, old method
implementation files or model weights are included.

## What is included

- Current Append-only and label-independent direct Latest-fact replacement.
- Current `evidence_triggered_review_v1` and its matched review-disabled control.
- The existing generic ingestion/preparation/independent-probe runner.
- Current native CUPMem source, unchanged by this handoff, with an optional
  independent-probe launcher.
- **50 public zero-distractor samples with seven bundled probes**, plus the
  **10 existing ten-distractor samples**. The other 40 ten-distractor versions
  have not been prepared; this handoff does not invent them.
- Current private gold under `evaluation/gold/`, for offline assessment only.
  No gold is read by either launcher or passed to ingestion/answering.
- Embedding file hashes, requirements, an offline verifier and a file manifest.

`datasets/index.json` lists the available inputs and their provenance. Fifty
designs do not mean fifty already evaluated cases. Updated histories contain a
responsibility handoff; review-disabled is an annotation ablation on that same
history, not the separate no-update counterfactual.

The scoped `.gitattributes` preserves exact release bytes across Windows/macOS/
Linux because source and input hashes are part of the protocol. It overrides
automatic LF/CRLF conversion only in this folder; keep this file in Git.

## Install and configure

Use Python 3.10+ (tested here with Python 3.10.21). Create an environment using your
usual Conda or venv workflow, then:

```text
python -m pip install -r requirements.txt
python scripts/verify_release.py
python scripts/verify_release.py --smoke
```

Copy `.env.example` to `.env` and set:

```text
TARGET_MODEL=the-model-name-served-by-your-local-server
OPENAI_BASE_URL=http://127.0.0.1:8000/v1
OPENAI_API_KEY=local-unused
```

Use the URL and model ID of the actual server, which must implement the
OpenAI-compatible `/chat/completions` interface. The dummy key is suitable only
when your local server does not require authentication. No specific serving
application or model is assumed. Environment variables take precedence over
`.env`; an inherited Gemini configuration must not override these values.
The CLI `--model` must agree with `TARGET_MODEL`.

Keep the retriever fixed while changing the answer/ingestion model. Six exact
MiniLM files are expected at `cup_mem/models/all-MiniLM-L6-v2/`. They are excluded
from Git. Obtain them from the project owner, or explicitly download and verify:

```text
python scripts/embedding_assets.py
python scripts/embedding_assets.py --download
```

The first command is offline. The second explicitly downloads Hugging Face
files (not an embedding or target-model API call) and checks their hashes.
An optional `--revision COMMIT` can pin a known matching revision. If hashes do
not match, stop and obtain the matching files; do not silently change retrievers.
The experimental retriever itself uses local files and CPU inference only.

Set the local server's context window large enough for the complete prepared
input plus its output. Do not silently truncate inputs to make a run fit. Native
Dependency-aware support expansion can make ten-distractor inputs substantially
longer. Record any deliberate context-limit experiment as a separate setting.

## Main comparison: plan first, then execute

List samples and available conditions:

```text
python scripts/run_comparison.py --list
```

Preview one Purchase zero-distractor comparison without contacting any endpoint:

```text
python scripts/run_comparison.py --scenario purchase --condition d00 --model YOUR_SERVED_MODEL
```

Run it only when ready to use your local model:

```text
python scripts/run_comparison.py --scenario purchase --condition d00 --model YOUR_SERVED_MODEL --execute --run-id local_trial_001 --request-budget 100 --rpm 30
```

Repeat with `--condition d10` for an available ten-distractor input, or choose
another name shown by `--list`. A unique run ID is required for each trial. The
request ceiling is shared across all stages of this invocation, including failed
attempts and JSON repairs. RPM is configurable for the local server; it is not a
claim about server capacity. No daily account counter or judge is involved.

The launcher deliberately uses THREE stages:

1. Ingest with the selected local model once for Append, Latest and review.
2. Query Append/Latest with `source_attachment_cap_v1`: k8 observation records,
   `legacy_temporal_priority_v1`, eight attachment occurrences, 24,000 input bytes.
3. Query review-on/off with `native_expansion_v1`: k8 candidate beliefs plus
   support/update evidence and the current expansion mechanism.

This matches the completed project's different baseline/native readout settings.
**Do not use the generic runner's default policy for all four arms:** it would
cap Dependency-aware too and change the comparison. This launcher avoids that.
The common ingestion supplies both review arms. Every question restores the same
ingestion snapshot; query-created beliefs do not enter later questions. No old
Gemini ingestion or answer is included/reused for the different-model experiment.

Results are written locally under `memory_eval/runs/teammate_v1/`. `run_index.json`
links ingestion, baseline and review stages and records request usage. A failure
stops later stages and preserves partial output. There is no automatic rerun or
partial-stage resume: inspect preserved results before deciding a recovery. Do
not replace a valid but incorrect answer with a preferred retry.

## Optional native CUPMem

CUPMem is separate and can make many requests per probe. It uses its unchanged
native schema, prompts, store, retrieval and query pipeline, with independent
restoration before each question. It is not part of the default three-stage run.

```text
python scripts/run_native_cupmem.py --scenario purchase --condition d00 --model YOUR_SERVED_MODEL
python scripts/run_native_cupmem.py --scenario purchase --condition d00 --model YOUR_SERVED_MODEL --execute --run-id cupmem_local_001 --request-budget 250 --rpm 30
```

These commands do not modify CUPMem or call the STALE judge. Its evidence budget
and multi-call costs differ from the other methods and must be reported. This
launcher has no partial-ingestion resume. Start with one case.

The smoke verifier uses scripted responses with sockets blocked: it checks the
current generic runner and launcher's stop/budget behavior without using a model.
The optional native CUPMem launcher is plan/import checked; a real local-model
CUPMem run remains your teammate's separate experiment.

## Scoring and interpretation

The generic runner writes unscored assessment templates. This release does not
package the owner's manually scored reports or claim to implement an automatic
judge. Use the included gold offline, keeping SR, corrected PR draft, corrected
IPA draft and historical identity separate. Also record premise rejection,
current target/artifact selection, stale actions and abstention. Correct facts
inside a stale draft do not make it a corrected draft. Gold layouts differ
across scenarios; do not assume one JSON key path fits all fifty.

All cases remain within the responsibility-handoff family. Report the actual
model/server settings, input costs, source coverage and evidence expansion. The
native method comparison is not an identical-final-budget comparison. Review
on/off changes statuses/trigger annotations while keeping evidence matched.

## Source and helper notes

`release_manifest.json` identifies copied source hashes and the few packaging
helpers. Core method prompts/algorithms are copied unchanged. `run.py` contains
only the existing environment reader, and `selective_refresh.py` only the exact
shared evidence-retrieval helper needed by the current method; old method CLIs
and the older selective-refresh algorithms are not exported. Some unchanged
shared modules contain compatibility code, but the supported entry points above
select only the current methods. `run_full_context.py` and `export_stale.py` are
retained because current provenance records hash those shared files.

The original upstream license is included. The complete upstream STALE benchmark
and original evaluation/generation tools remain in the parent GitHub repository;
the current-method handoff is self-contained in this directory.
