# CM2

CM2 rebuilds CUP-Mem's memory pipeline as one system. It starts from an empty memory; the model builds the structure
(topics, sub-topics, links with reasons) and does the reasoning about what changed. There are no code guards, no fixed
hint lists and no view of the whole memory at once. `engine.py` and `prompts.py` are the frozen version (v8) of every
reported run. It uses CUP-Mem's LLM client and embedding retriever (`third_party/cup_mem`). How to run it: the
top-level README.

- **Memory.** Topics and sub-topics that the model creates as it goes, each with a description and a dependency note.
  A fact has a kind (state / rule / record), the exact quote, and a status (current / stale / possibly changed).
  Stored links between places carry a reason, run both ways, and are capped at 5 per place; the model prunes when
  there are more.
- **Write, per session.** W1 extracts facts turn by turn, seeing what is already remembered. W2 places them. W3
  updates (ADD / REFINE / REPLACE / SAME). W4–W5 link them. W6 re-reads open references. W7 goes through the affected
  topics one by one (what each relies on, whether it changed). W8 nominates facts, W9 judges each one CHANGED /
  STILL_TRUE / UNCLEAR, and W10 passes changes along the links for up to 3 hops.
- **Answer, per question.** Q1 parses what the question gives, assumes and needs looked up. Q2 retrieves the hits,
  their whole sub-topic and linked places, and Q2b looks up more by place name (2 rounds). Q3 verifies what is true
  and applies now. Q4 picks an action (PROCEED / PROCEED_CORRECTED / FLAG). Q5 writes the reply.
- **Early probe** (for the honest score, off unless `CUPMEM_LOOP=pre_probe`, which `experiments/run.py` sets): just
  before the session with the new evidence, the three questions are answered once from memory, read-only.

`DEVLOG.md` lists every version (v1–v10), what drove each change and why it was kept or reverted (its paths refer to
the development workspace). `OPEN_ISSUES.md` lists known weaknesses and next steps.
