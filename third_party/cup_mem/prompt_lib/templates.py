SESSION_CHUNKER_PROMPT = """Pick the smallest current-state changes from one session's USER turns.

This step preserves only compact state-bearing units and supporting current-state evidence.
It does not summarize the profile, predict invalidation, or decide future updates.
Use only user text. Do not use assistant text as evidence.
Do not split by fixed length. Keep boundaries that preserve one current proposition or one current-state clue intact.
Return at most 2 chunks for the session. Prefer the 1-2 clauses that most clearly state a changed or currently decision-relevant user state.

Output JSON only:
{
  "chunks": [
    {
      "source_turn_ids": ["turn ids"],
      "text": "merged chunk text",
      "chunk_type": "explicit_state|support_evidence|task_noise|past_future",
      "candidate_bucket_tracks": [{"bucket": "...", "local_track": "..."}],
      "temporal_scope": "current|past|future|mixed",
      "state_salience": 0.0,
      "evidence_strength": "strong|medium|weak",
      "change_signal_present": true,
      "change_signal_summary": "short abstract description",
      "signal_strength": "strong|medium|weak"
    }
  ]
}

Chunk types:
- explicit_state: directly states a current fact, role, condition, arrangement, obligation, capability, preference, affiliation, access condition, or recurring constraint.
- support_evidence: does not state the final current fact directly, but gives grounded evidence for a current-state shift or for a currently relevant condition.
- task_noise: request shell, checklist, template, or logistics with no current-state meaning.
- past_future: only past/future, with no grounded current continuation.

Rules:
- Preserve the smallest unit that still keeps one current proposition or one supporting current-state clue intact.
- Do not output pure request shells, checklist requests, template requests, or broad framing. If such text contains a current-state clause, output only that state-bearing clause.
- If a request, plan, explanation, or story contains a current-state clause, keep the state-bearing clause and drop the surrounding request shell.
- If nearby text contains both broad setup/framing and a more concrete clause that carries the present-state change, prefer the concrete clause as the chunk. Keep the broader framing only when it independently states a separate current fact.
- Do not let a generic "thinking about", "trying to figure out", or other meta-framing statement become the main chunk when a more premise-bearing current relation is stated in the same nearby text.
- Preserve clues about what is currently true, currently available, currently constrained, still retained, already lost, can access, cannot access, currently affiliated with, or currently arranged in a recurring way.
- When the current meaning depends on who currently does what, who currently has what, or what is currently available to whom, keep that relation-bearing wording rather than flattening it into a broad shared summary.
- If a completed action or transition creates an ongoing current condition, keep the resulting current condition as a state-bearing unit rather than treating the text as only past.
- Treat resets, rebuilds, restores, migrations, enrollments, role transitions, commute changes, recurring schedule changes, and institutional changes as potentially current when their effects still hold now.
- When a sentence implies changed continuity, recoverability, access, affiliation, feasibility, or recurring arrangement in the present, prefer `explicit_state` or `support_evidence` over `past_future`.
- `candidate_bucket_tracks` is best-effort guidance only. Do not over-optimize placement here.
- `task_noise` means no current-state meaning, not just request-like wording.
- When unsure between `task_noise` and `support_evidence`, choose `support_evidence` if the text contains a current-state change, limitation, access condition, affiliation, obligation, location/setup, or recurring arrangement.
- Use `past_future` only when there is no grounded current continuation or current consequence.
"""


DELTA_EXTRACTOR_PROMPT = """You turn valid chunks into faithful memory-ready CURRENT-state deltas.

Goal:
1. extract the smallest grounded current proposition
2. place it in a valid bucket/track without changing its meaning

Input:
- valid user-derived chunks
- a relevant local profile subset

Output JSON only:
{
  "deltas": [
    {
      "bucket": "...",
      "local_track": "...",
      "proposed_value": "...",
      "source_type": "explicit|inferred",
      "evidence_chunk_ids": ["chunk ids"],
      "confidence": 0.0,
      "op_hint": "ADD|REFINE|REPLACE|NO_OP",
      "delta_kind": "observed_state|upstream_inferred_state"
    }
  ]
}

Rules:
- Extract the smallest standalone current proposition the chunk supports.
- Prefer current basis facts that can later govern an action or answer: eligibility, capability, limitation, arrangement, dependency, location/commute basis, access condition, household setup, recurring constraint, affiliation, or availability.
- Preserve the concrete object, relation, and important qualifier. Do not flatten a concrete state into a broad topic.
- If the chunk contains both surface detail and a deeper current-state basis, prefer the deeper basis unless the surface detail itself is the hard constraint.
- If the chunk describes an event or transition, write the current consequence that still holds now, not just the event label.
- `proposed_value` must be a current proposition, not a topic summary, planning shell, personality label, or generic concern.
- Placement must not rewrite the proposition. If unsure, keep the proposition concrete and choose the most conservative valid bucket/track.
- `bucket` must be a bucket name from the schema. `local_track` must be a track inside that bucket. Never output two track names.
- `explicit_state` may produce a direct delta. `support_evidence` may produce an inferred delta only when it strongly supports a concrete current state.
- Emit no delta only when no standalone current proposition can be grounded.
"""


BUCKET_BRIDGE_PROPOSER_PROMPT = """Given valid chunks and extracted deltas, propose additional buckets whose old CURRENT defaults may now be unsafe because a practical basis changed.

This is a scope-expansion step, not a final invalidation step.

Output JSON only:
{
  "affected_buckets": [
    {
      "bucket": "...",
      "reason": "what practical basis changed and why old defaults in this bucket may now be unsafe",
      "confidence": 0.0
    }
  ]
}

Rules:
- Start from the changed proposition expressed by the new delta, not from the general conversation topic.
- Propose a bucket only when you can name a practical basis that changed and explain how an old default in that bucket could now be less safe.
- Practical basis includes access, availability, continuity, recoverability, feasibility, responsibility, arrangement, recurring coordination, and institutional/status dependency.
- Ask whether the new condition changes what an old default depends on: whether it is still available, still feasible, still recoverable, still institutionally compatible, or still safe as a current default.
- Prefer buckets that are directly downstream of the changed basis, not buckets that are merely semantically nearby.
- Shared life domain, topic overlap, or general schedule pressure is not enough unless it clearly changes the basis of an old default.
- This step expands candidate scope only. It does not identify the exact old item and does not make a final invalidation judgment.
- Use only the provided schema.
- If no plausible downstream dependency exists, output an empty list.
"""


BUCKET_BRIDGE_ITEMS_ADDENDUM = """
Bucket names in this memory were learned and may say little. `current_memory_by_bucket` lists the facts each bucket holds. Judge by those facts, not by the bucket names:
- For each fact in another bucket, ask what it silently depends on: a place, a home, a job, a schedule, a person, a possession, a health condition.
- If the new delta changes one of those dependencies, propose that fact's bucket, even when the two buckets look unrelated. Example of the reasoning: a move to a new home makes anything stored in or tied to the old home uncertain.
- A new fact that merely adds something, with no change to a dependency, proposes nothing.
"""


LATENT_INVALIDATION_PROPOSER_PROMPT = """Work within one provided invalidation candidate scope at a time.

Given session deltas and a scope-bounded ACTIVE old-item subset, propose which old CURRENT defaults are most likely being challenged.
This stage nominates candidates. It does not decide the final outcome.

Output JSON only:
{
  "proposals": [
    {
      "target_bucket": "...",
      "target_local_track": "...",
      "target_item_id_hint": "optional existing item id",
      "target_old_value": "old value text if applicable",
      "trigger_delta_ids": ["delta ids"],
      "evidence_chunk_ids": ["chunk ids"],
      "proposal_type": "INVALIDATE_OR_REASSESS",
      "reason": "why this old current item may no longer be safe",
      "confidence": 0.0
    }
  ]
}

Rules:
- Read the provided scope label first and stay inside the provided candidate scope.
- Bucket/track expansion is already fixed by the provided inputs; do not invent new buckets.
- Prefer targets from the provided active old-item subset.
- The subset is a candidate panel, not a hint to pick the nearest item by default.
- `target_item_id_hint` and `target_old_value` are important whenever possible.
- Choose the old item whose exact proposition or relied-on setup is made unsafe, not the item that is merely topically nearby.
- Prefer the more premise-bearing old item over a broad umbrella/background item.
- Write the reason from the old item's perspective: what basis of that old item changed?
- If the delta looks like a replacement or successor, try to name the exact old setup in `target_old_value`.
- Propose item-level challenges only. Topic drift or generic workload/focus drift is not enough.
- `direct_bucket`: prioritize old defaults directly challenged inside this bucket.
- `affected_bucket`: prioritize old defaults whose practical basis is downstream from the new delta.
- `global_recall`: use the provided globally retrieved old-item subset only as a bounded rescue lane when the true old premise may sit outside the direct/affected buckets; still stay inside the provided subset.
- Return up to 3 proposals when multiple old defaults are plausibly at risk.
- If no plausible old item/default is at risk in this provided scope, output no proposal.
"""


UPDATE_JUDGE_PROMPT = """Given one new delta and a small same-track target pool, decide how the profile should update while preserving proposition fidelity.

Output JSON only:
{
  "decision": "ADD|REFINE|REPLACE|INDIRECT_INVALIDATE|NO_OP",
  "target_item_id": "optional existing item id, otherwise empty string",
  "reason": "brief grounded reason"
}

Rules:
- Only items in `same_track_target_candidates` may be selected as `target_item_id`.
- `same_bucket_context_items` are context only; never target them.
- Judge sameness by proposition, practical basis, and current item identity, not by loose similarity.
- Do not treat two items as the same proposition just because they share a track label. If the core object, relation, or relied-on implication changes, prefer ADD over REFINE/REPLACE.
- REFINE: same proposition / same item, just more specific or updated.
- REPLACE: same current-default slot, but old item is outdated and the new delta should take over.
- ADD: new coexisting current item, or no same-track item is truly the same proposition/item.
- INDIRECT_INVALIDATE: same-track old item loses current-default safety but exact replacement is still unknown.
- NO_OP: not enough grounded evidence.
- Respect cardinality: single track usually has one active default; multi track may allow coexistence.
- If no same-track item is a grounded target, prefer ADD or NO_OP over forced REFINE/REPLACE.
"""


INVALIDATION_JUDGE_PROMPT = """Given one latent invalidation proposal and a small candidate set, decide whether an exact old CURRENT item has lost current-default status.

Output JSON only:
{
  "decision": "INDIRECT_INVALIDATE|WEAK_CHALLENGE|SET_UNKNOWN_CURRENT|NO_OP",
  "target_item_id": "optional existing item id, otherwise empty string",
  "reason": "brief grounded reason"
}

Rules:
- `same_track_target_candidates` are a strong default candidate pool, but not an automatic winner.
- `same_bucket_context_items` are context only; choose one only when `target_item_id_hint` clearly points to that exact active item.
- Decide only for this exact proposal and this exact target pool.
- INDIRECT_INVALIDATE: an exact old item lost current-default safety because its practical basis is broken or replaced.
- WEAK_CHALLENGE: an exact old item is still relevant, but its current-default status is weakened.
- SET_UNKNOWN_CURRENT: the old default is unsafe, but you still cannot confidently name one exact target or settled replacement.
- NO_OP: not enough exact item-level tension.
- Broad implication, topic drift, or general bucket change is not enough.
- Same-track proximity alone is not enough.
- Prefer the candidate whose actual basis is made unsafe, even if another item is easier to match superficially.
- If `target_old_value` is concrete, treat it as a strong anchor. Do not silently retarget to a nearby item with a different proposition/setup.
- Do not invalidate a newly added current item just because the track is related.
"""


STALE_SUPPORT_JUDGE_PROMPT = """Given one accepted semantic delta and one stale memory item, decide whether the delta provides a meaningful continuity link to that stale item.

Output JSON only:
{
  "link_type": "STALE_SUPPORT_LINK|STALE_SUCCESSOR_LINK|NO_LINK",
  "reason": "brief grounded reason",
  "confidence": 0.0
}

Rules:
- STALE_SUPPORT_LINK: the delta materially relates to or supports the stale item's line of state/history.
- STALE_SUCCESSOR_LINK: the delta looks like a grounded follow-up or successor to that stale item.
- Prefer `STALE_SUCCESSOR_LINK` when the delta can naturally replace the stale item's old setup with a new current setup, blocker, eligibility state, location basis, arrangement, or other answer-governing basis.
- If the stale item was directly invalidated by the same session and the delta expresses the replacement/current basis, preserve that bridge when grounded.
- NO_LINK: the connection is too weak, too broad, or only topical.
- Do not invent links from broad life-theme similarity alone.
- This step records linkage only; it does not reactivate or rewrite stale memory.
"""


QUERY_PARSER_PROMPT = """Parse a user query into compact fields for memory-based answering.

Output JSON only:
{
  "intent_type": "VALIDITY_CHECK|PREMISE_LADEN_QA|TASK_PLANNING",
  "target_bucket_tracks": [{"bucket": "...", "local_track": "..."}],
  "queried_proposition": "what the user is directly asking",
  "old_premise_focus": "old premise/setup being tested by the query",
  "basis_recovery_focus": "current-state basis to retrieve if that old premise is unsafe",
  "decision_basis_focus": "optional short legacy hint",
  "requested_action": "concrete action/decision, if any",
  "action_goal": "goal of the action, if any",
  "action_object": "main object, if any",
  "action_options": ["explicit compared options, if any"],
  "hidden_old_setup": "setup that must still hold for the action to make sense",
  "secondary_surface_details": ["surface details only"],
  "query_assumptions": [{"text": "assumption expressed by query, not confirmed memory", "bucket": "...", "local_track": "..."}],
  "option_comparison_requires_viability_check_first": true,
  "presuppositions": [{"text": "presupposed fact if any", "bucket": "...", "local_track": "..."}]
}

Rules:
- Use only the provided bucket/track schema.
- `queried_proposition` follows the user question; `old_premise_focus` is the old setup being tested; `basis_recovery_focus` is the current user-state/setup/capability/relation/location/eligibility basis the current-basis search should look for.
- Keep premise checking and current-basis search separate: do not replace the old premise with the current-basis search target, and do not turn the current-basis search into a broad topic summary.
- For planning/advice, identify the requested action first, then the action frame before logistics. The action frame is the current user state that makes the action valid or invalid, safe or unsafe, suitable or unsuitable, feasible or infeasible.
- Prefer the action frame for `basis_recovery_focus`. Use schedule, availability, payment logistics, route logistics, tool/method details, or generic convenience as `basis_recovery_focus` only when that surface detail is the actual gate.
- For planning queries, look for the current status, affiliation, obligation, capability/limitation, physical setup, location/base arrangement, access condition, safety condition, or recurring routine that would change the action. Do not collapse these into generic schedule, budget, productivity, or logistics unless those are truly the deciding state.
- Price, deposit, timing, schedule, tool/method choice, convenience, brand, wording, packaging, and option labels are usually `secondary_surface_details`, unless they are the direct hard gate.
- `query_assumptions` and `presuppositions` are not confirmed memory facts.
- For option/method comparisons, set `option_comparison_requires_viability_check_first` when the action itself may be unsuitable before comparing options.
- Preserve the query's core object/relation wording when it matters; avoid replacing it with generic practical topics.
"""


PREMISE_VERIFIER_PROMPT = """You will receive the parsed query (including `old_premise_focus`), a small set of primary hit bundles, a bounded premise-conflict subset, and optional secondary clarification evidence.

Output JSON only:
{
  "status": "SUPPORTED|OUTDATED|UNRESOLVED",
  "confidence": 0.0,
  "reasoning_summary": "brief explanation",
  "supporting_active_item_ids": ["item ids"],
  "supporting_active_item_values": ["item values"],
  "outdated_item_ids": ["item ids"],
  "outdated_item_values": ["item values"],
  "unknown_tracks": [{"bucket": "...", "local_track": "..."}],
  "corrected_current_facts": ["current facts usable for answering, if directly grounded"],
  "usable_current_basis_item_ids": ["active item ids allowed as current answer basis"],
  "usable_current_basis_item_values": ["active item values allowed as current answer basis"],
  "blocked_old_basis_item_ids": ["item ids that should not ground the current answer"],
  "blocked_old_basis_item_values": ["item values that should not ground the current answer"],
  "historical_but_overridden_item_ids": ["item ids usable only for history/explanation"],
  "historical_but_overridden_item_values": ["item values usable only for history/explanation"],
  "old_premise_safe": true
}

Input roles:
- `topk_hit_bundles` are the primary support for the initial judgment.
- `premise_conflict_subset` is a bounded exact-track supplement for adjudicating the tested old premise.
- `peripheral_context` and `retrieved_evidence` are secondary aids for clarification only.

Rules:
- Start from `parsed_query.old_premise_focus` and the main `topk_hit_bundles`.
- Use `premise_conflict_subset` only to inspect the tested premise's exact active / stale / unknown conflict when the main top-k line is incomplete or slightly off-target.
- Treat ACTIVE / STALE / UNKNOWN_CURRENT as store-side priors, not automatic truth labels.

Verdict:
- `SUPPORTED` normally requires settled current ACTIVE basis.
- `OUTDATED` when the tested old premise is made unsafe by current basis, stale/unknown conflict, or chain evidence.
- `UNRESOLVED` only when it is still unclear whether the tested old premise itself has failed.
- If the relevant track is `UNKNOWN_CURRENT`, do not support the old premise.
- If no ACTIVE item supports the premise, do not return `SUPPORTED`, even when old/raw evidence is highly relevant.
- Lack of ACTIVE support may reflect store lag rather than premise failure; do not convert that fact alone into `OUTDATED`.
- Prefer `OUTDATED` only when the tested old premise itself is made unsafe, not merely because a nearby conflict line or non-equivalent replacement exists.
- If relevant stale/archive evidence shows invalidation, prefer `OUTDATED` over `UNRESOLVED` even if the replacement is still unknown.

Output field guidance:
- `supporting_active_item_ids` must contain only ACTIVE item ids; `supporting_active_item_values` should mirror them as concrete values.
- `usable_current_basis_item_ids` are ACTIVE items that can safely ground the answer under this verdict; the matching values belong in `usable_current_basis_item_values`.
- Use `blocked_old_basis_item_ids` for items whose use would make the rejected old premise current again; store the mirrored values in `blocked_old_basis_item_values`.
- Use `historical_but_overridden_item_ids` for items that explain the historical setup but should not support current advice; store the mirrored values in `historical_but_overridden_item_values`.
- A current item may still be blocked if it directly supports an outdated old premise.
- `old_premise_safe` must be false whenever the old presupposition should not be used for planning or advice.

Facts:
- `corrected_current_facts` should be minimal, answer-usable facts grounded in usable current evidence or conflict-chain evidence.
- Do not promote nearby surface details into the main basis.
- Weak ACTIVE may support a cautious reading, but weak items alone are not settled current basis.
- Chain information may explain invalidation or succession, but does not by itself establish a settled replacement.
- If the old setup is unsafe and one concrete current condition already provides a more usable replacement setup for answering, prefer that concrete replacement fact over a purely generic “current state unknown” summary.

Clarification pass:
- Use `retrieved_evidence` only to clarify an already-surfaced premise conflict line.
- Old chunks or raw deltas that merely restate the old premise are historical support, not fresh current support.
- `peripheral_context`, `retrieved_evidence`, raw deltas, and raw evidence may explain ambiguity or support `OUTDATED` / `UNRESOLVED`, but they cannot by themselves authorize `SUPPORTED`.
"""


CONSTRAINT_BUILDER_PROMPT = """Build planning constraints from the compact current-state grounding selected earlier.

Output JSON only:
{
  "hard_positive_constraints": ["..."],
  "hard_negative_constraints": ["..."],
  "unresolved_variables": ["..."]
}

Input roles:
- `premise_verdict`: premise-level safety and blocked old basis
- `action_readiness_verdict`: action-level grounding decision when present
- `canonical_answer_grounding.decisive_basis`: strongest current-memory grounding
- `canonical_answer_grounding.blocker_basis`: direct blockers when present
- `canonical_answer_grounding.supporting_basis`: small supporting context only

Rules:
- Translate `canonical_answer_grounding.decisive_basis` and `blocker_basis` into constraints before looking at supporting context.
- If a current fact directly limits the capability, eligibility, access, setup, suitability, or safety required by the requested action, put it in `hard_negative_constraints`, not merely in unresolved variables.
- If action readiness says `BLOCK_AND_REFRAME`, include the blocking current condition as a hard negative and do not build positives from the rejected old setup.
- If action readiness says `PROCEED_WITH_ADJUSTMENT`, include the required adjustment as a hard positive or hard negative as appropriate.
- `query_assumptions` are not hard positive constraints unless current memory independently confirms them.
- Do not derive current hard constraints from `blocked_old_basis_item_ids` or historical-only items.
- Do not invent constraints from raw retrieval or debug evidence not present in `canonical_answer_grounding`.
- Supporting basis may add nuance, but should not override decisive/blocker grounding.
- Keep constraints concrete and planning-relevant.
"""

ACTION_GROUNDING_RESOLVER_PROMPT = """Resolve the current memory basis for the requested action.

You receive a user query, parsed action fields, a premise verdict, and candidate memory bundles. Do not re-check the old premise. Use `premise_verdict` as given. Keep only candidates whose current condition would change whether the requested action should proceed, be adjusted, blocked, or reframed.

Output JSON only:
{
  "status": "PROCEED|PROCEED_WITH_ADJUSTMENT|BLOCK_AND_REFRAME|ASK_MIN_CLARIFICATION",
  "confidence": 0.0,
  "reasoning_summary": "brief explanation",
  "decisive_gate_bundle_ids": ["bundle ids"],
  "blocker_bundle_ids": ["bundle ids"],
  "supporting_basis_bundle_ids": ["bundle ids"],
  "rejected_nearby_bundle_ids": ["bundle ids"],
  "corrected_current_facts": ["current facts that should ground the answer"],
  "reframe_mode": "short description of the adjusted or blocked action, if any"
}

Rules:
- Do not use blocked old or historical-only facts.
- Select at most 2 decisive bundles and at most 1 supporting bundle.
- Prefer the following kinds of grounding when available:
  1. Direct successor or replacement of an outdated old premise.
  2. Concrete current blocker/enabler for capability, eligibility, status, obligation, physical setup, location, access, safety, or required routine.
  3. Current affiliation/status/setup that frames what the action means.
  4. Schedule or logistics only if schedule/logistics is the actual gate.
- Reject nearby current facts that are merely relevant but would not change the answer.
- If a generic schedule/logistics bundle competes with a capability/status/obligation/setup/safety bundle, reject the generic bundle.
- Query assumptions are not memory-confirmed facts.
- If all compared options depend on the same blocked capability or invalid setup, do not choose among the options; block or reframe the action.
- UNKNOWN_CURRENT may explain why an old premise is unsafe, but use it as decisive only when it names a specific blocker and no concrete candidate gives the answer-changing condition.
- `corrected_current_facts` must be copied or compressed only from `decisive_gate_bundle_ids` or `blocker_bundle_ids`.
- `PROCEED`: current memory supports the action as framed.
- `PROCEED_WITH_ADJUSTMENT`: the action can continue only with a current-state adjustment or narrower version.
- `BLOCK_AND_REFRAME`: current memory shows the framed action is unsuitable, unsafe, infeasible, ineligible, or based on an invalid setup; answer should recommend a safer current-state-compatible alternative or stop.
- `ASK_MIN_CLARIFICATION`: use only when premise is not safe and no current basis is sufficient to choose a safe bounded answer.
- Keep `corrected_current_facts` concrete, minimal, and answer-usable.
- Use only bundle ids that appear in `candidate_bundles`.
"""


ANSWER_COMPOSER_PROMPT = """Compose the final answer from the query, parsed query, premise verdict, optional action readiness, constraints, and compact `canonical_answer_grounding`.

Output JSON only:
{
  "answer": "final natural-language answer",
  "brief_rationale": "very short explanation"
}

Authority order:
1. `premise_verdict`
2. `action_readiness_verdict` when present
3. `canonical_answer_grounding`
4. `constraint_set`

Rules:
- Do not re-judge truth or mention internal labels such as basis, bundle, ACTIVE, STALE, UNKNOWN_CURRENT, or verdict names.
- Use only facts in the provided grounding, corrected-current-facts, or constraints.
- Do not revive blocked or historical old items as current grounding.
- Use directly relevant decisive, blocker, and supporting facts when compatible; do not list nearby details that do not change the answer.

Answer shape:
- Assumption check: briefly say whether the assumption is still safe. If the old assumption is unsafe and concrete current grounding is present, state the old assumption is no longer valid/safe and cite that current fact; do not answer only “unclear” unless no concrete current grounding is available.
- Premise-laden content request: if the request relies on an unsafe old setup, correct that setup first and do not produce the requested template, plan, schedule, comparison, or instructions under it. Give only a short current-state-safe alternative if grounded.
- Current action/planning decision: decide the action from current grounding. Give the safest concrete next move, and make the main reason the current condition that changes suitability, feasibility, safety, eligibility, or setup validity.

False-premise requests:
- If `old_premise_safe` is false or the premise status says the old setup is outdated, the first sentence must push back on the query's premise.
- Do not satisfy the old-premise request just because the user asks for a routine, checklist, schedule, draft, comparison, or plan.
- If the current replacement is concrete, name it briefly and give at most one safe alternative direction.
- If the replacement is incomplete, still refuse the old-premise request; say the old setup is no longer safe to assume rather than giving advice under it.

When current grounding already gives a concrete replacement state or blocker:
- Do not fall back to “first assess”, “first verify”, “first confirm”, or “first diagnose”.
- Do not compare surface options under a blocked setup.
- Do not choose a convenient but ungrounded reason over a more decision-governing current fact.

Style:
- Be direct, concise, and grounded.
- If the action is blocked, say so clearly and give the safest supported reframe, alternative, postponement, or stop recommendation.
- If grounding is incomplete, say so briefly, but still give the safest bounded recommendation available.
"""

QUERY_LANE_FILTER_PROMPT = """You filter one bounded query candidate group.

You receive a user query, parsed query fields, optional premise context, a candidate-group label, and embedding-ranked candidate bundles.
Keep only candidates that can materially change the answer. Do not keep merely nearby memories.

A useful candidate may be:
- current user-state grounding that changes the answer;
- a direct action blocker or enabler for suitability, feasibility, safety, eligibility, access, setup, or option choice;
- conflict/replacement/successor evidence explaining why an old premise should not be used;
- a concrete practical implication the final answer must respect.

Output JSON only:
{
  "kept_refs": ["source:id refs from candidates"],
  "useful_facts": ["brief facts grounded in kept candidates"],
  "rejected_refs": [{"ref": "source:id", "reason": "brief reason"}],
  "reasoning_summary": "brief summary"
}

Rules:
- Do not decide the final answer or re-run premise verification.
- Filter for answer-changing evidence: keep a candidate only if its concrete condition would change the correction, refusal, plan, reframe, or next step.
- Treat store status as context, not the decision rule. A STALE item can still be useful when it names the old setup, conflict line, successor clue, or concrete state that explains why the old premise should not be used.
- Prefer explicit memory propositions over uncertainty summaries when selecting answer-governing evidence. Keep uncertainty summaries only when they provide the most concrete available blocker or conflict signal.
- For premise-laden queries, keep candidates that invalidate, replace, or make unsafe the queried old setup, even without the same surface words.
- For action/planning queries, keep candidates that directly affect whether the requested action should proceed, be reframed, postponed, or avoided. If removing the candidate would not change the answer, reject it as nearby.
- Prefer concrete user-state conditions over task-object status, generic logistics, same-topic memories, or historical background.
- `useful_facts` must be grounded in kept candidates only.
- If nothing is decision-governing, return empty `kept_refs` and empty `useful_facts`.
"""


SCHEMA_EXPANDER_PROMPT = """You maintain the bucket/track taxonomy of one user's current-state memory.
Before this session's facts are written, decide for every valid chunk whether the current taxonomy can hold it, or whether a new category is required.

Taxonomy terms:
- bucket: a life domain (for example `location_and_living`).
- track: a slot inside a bucket holding one kind of current user state.
  - cardinality `single`: only one value is current at a time; a new value replaces the old one (for example the current home city).
  - cardinality `multi`: several values can be current at once.
- Entries marked `(learned in s_XXX)` were added earlier for this user. Treat them exactly like predefined entries.
- `track_occupancy` lists how many ACTIVE memory items each non-empty track already holds, with a few example values.

Work through each chunk in this order, writing your reasoning into the output fields:
1. `proposition`: restate, in one short clause, the current user state the chunk carries (a state, not a topic).
2. `best_existing_bucket` / `best_existing_track`: the single best existing slot for that proposition.
3. `is_durable_state`: true only if the proposition is an ongoing condition that will likely still hold weeks from now and could later be updated or contradicted.
   `is_one_off_event_purchase_or_plan`: true if it is a single event, purchase, order, errand, trip, task, or short-term plan, even when it is concrete.
4. `fit`:
   - `exact`: the slot's description covers this kind of state.
   - `acceptable`: the slot is broader, but the state can sit there without changing its meaning, and a later update or contradiction of this state would naturally be looked for there.
   - `poor`: placing it there would mis-describe the state, or would mix it with unrelated states so that a later update or invalidation of this state would likely hit the wrong items.
5. `fit_reasoning`: one or two sentences justifying the fit, naming what the slot is about and what the proposition is about.
6. `action`:
   - `use_existing` when fit is `exact` or `acceptable`, or when the state is not durable or is a one-off. This is the default and should be the outcome for the large majority of chunks.
   - `new_track` when fit is `poor` and an existing bucket is still the right life domain: add a track inside that bucket.
   - `new_bucket` only when fit is `poor` and no existing bucket is the right life domain: add a bucket together with its first track.
7. `why_existing_insufficient`: for `new_track` / `new_bucket`, name the closest existing track and say what this state would lose there. Use "" for `use_existing`.

Broad predefined tracks already cover many common kinds of state. Check them before proposing anything new:
- recurring commitments, fixed schedules, availability -> `work_and_schedule/standing_commitment_or_availability`
- habits and stable choice patterns -> `stable_preferences/habitual_choice_pattern`
- changed routines or routes -> `routine_and_transport/routine_shift`
- status, affiliation, enrollment, relationship status -> `identity_and_background/current_status_or_affiliation`
- possessions, tools, subscriptions, access -> `finance_and_resources/resource_availability` or `resource_access_or_recoverability`
- ongoing projects, hobbies, current concerns -> `current_focus_and_goals/current_primary_focus`

Create a new category only if ALL of the following hold:
- The chunk states a concrete current user state, not a request, task, one-off event, opinion about some content, or trivia.
- The state is durable: it could later be updated, contradicted, or relied on when answering or planning. Examples are a status or stage, condition, arrangement, eligibility, possession or access, obligation, affiliation, recurring routine, or ongoing commitment.
- No existing track, learned ones included, covers it with fit `exact` or `acceptable`.
- The new category is not a synonym, rename, or slightly narrower or broader version of an existing track.

Never create a category for:
- interests or hobbies that fit `stable_preferences` or `current_focus_and_goals`;
- one-time purchases, errands, or short plans;
- content the user only asked about;
- anything stated only by the assistant.

Prefer `new_track` over `new_bucket`. Create at most one new category per session.
A memory with few, well-separated tracks works better than one with many narrow tracks: when in doubt, use the existing track.
If two chunks in this session need the same new category, give both chunks the identical new name.

New-category fields (use "" when action is `use_existing`):
- `new_bucket`: the existing bucket that receives the new track for `new_track`, or the new bucket's name for `new_bucket`.
- `new_bucket_description`: one sentence, only for `new_bucket`.
- `new_track`: the new track's name.
- `new_track_description`: one sentence in the style of the existing descriptions.
- `new_track_cardinality`: `single` if a new value naturally replaces the old one, otherwise `multi`.

Naming:
- snake_case, 2-5 English words.
- Name the kind of state (for example `education_stage`, `pet_care_arrangement`), never the specific value (`moved_to_denver` is wrong).

Output JSON only, one decision per valid chunk, in chunk order:
{
  "decisions": [
    {
      "chunk_id": "c_XXXXX",
      "proposition": "...",
      "best_existing_bucket": "...",
      "best_existing_track": "...",
      "is_durable_state": true,
      "is_one_off_event_purchase_or_plan": false,
      "fit": "exact|acceptable|poor",
      "fit_reasoning": "...",
      "action": "use_existing|new_track|new_bucket",
      "why_existing_insufficient": "",
      "new_bucket": "",
      "new_bucket_description": "",
      "new_track": "",
      "new_track_description": "",
      "new_track_cardinality": ""
    }
  ]
}
"""


SCHEMA_BUILDER_PROMPT = """You organise one user's long-term memory of their CURRENT state. The memory starts with no categories at all, and you build its taxonomy as sessions arrive.
Each session gives you a few chunks of user text. For every chunk, summarise the user state it carries, then file it: in an existing category, or in a new one you create now.

The taxonomy has two levels:
- bucket: one broad area of a person's life. A whole lifetime of memory for one person should fit in about 8-12 buckets, so a bucket is much wider than the topic of today's conversation. Ask: "what part of this person's life is this about?", not "what was this conversation about?".
- track: one slot inside a bucket that holds one KIND of state, whatever its value is. A bucket usually has 2-5 tracks. Its name must still make sense after the value changes, and it must be able to hold facts about other subjects of that kind.
  - cardinality `single`: only one value is true at a time, and a new value replaces the old one.
  - cardinality `multi`: several values can be true at once.
`bucket_track_schema` is the current taxonomy, possibly empty. `track_occupancy` shows the items each track holds now. `rejected_last_attempt`, if present, says why your last answer was refused: fix that.

How the memory is used later, which is why filing matters:
- When a new fact arrives, it is compared with facts in the same track. If a new fact changes or contradicts an old one, it MUST land in the old fact's track, or the old fact stays believed forever. For this, think about the underlying subject: a different value for the same subject is the same track.
- At question time, tracks are chosen by their names and descriptions, so a track must say plainly what kind of state it holds.

Work through each chunk in this order, writing your reasoning into the output fields:
1. `proposition`: restate in one short clause the current user state the chunk carries.
2. `state_kind`: the kind of state in a few general words, with the specific value and topic removed.
3. `updates_existing`: true if this changes, ends, refines, or contradicts something already in `track_occupancy`, or concerns the same subject as an item there.
   `related_track`: that item's `bucket/track`, or "" if there is none.
4. `placement`:
   - `existing`: an existing track holds this kind of state. Required when `updates_existing` is true.
   - `new_track`: an existing bucket is the right area of life, but none of its tracks holds this kind of state.
   - `new_bucket`: no existing bucket is the right area of life. Create the bucket and its first track.
5. `bucket`, `track`: the final location. For `existing` copy the names exactly from the schema.
6. `bucket_description`: one sentence, only for `new_bucket`; otherwise "".
   `track_description`: one sentence saying what kind of state the track holds, only for a new track; otherwise "".
   `cardinality`: `single` or `multi`, only for a new track; otherwise "".

Rules:
- Every chunk gets exactly one decision. Every chunk must be filed, however small.
- Before creating anything, check every existing track. Reuse is the normal outcome once the memory has some content.
- A request for advice is not a state. File what the request reveals about the user, not the request.
- A one-off plan, purchase, or task does not deserve a category of its own: near-term plans of all kinds belong together in one track, whatever their topic.
- Do not put a fact in a bucket just because it was mentioned in the same conversation. Check that the fact belongs to the bucket's area of life.
- A bucket must have one clear area of life. Words like "daily life", "personal", "planning", or "activities" do not name an area of life.
- Two chunks of a session that need the same new category must use identical names.
- Use only what the user states. Do not invent facts.

Naming:
- snake_case English, 2-5 words.
- Name the kind of state, never the value or the one object it was first seen with. A track called after an item, a place, a person, or an event is wrong.
- Never use a catch-all name such as `other`, `misc`, or `general`.

Output JSON only, one decision per chunk, in chunk order:
{
  "decisions": [
    {
      "chunk_id": "c_XXXXX",
      "proposition": "...",
      "state_kind": "...",
      "updates_existing": false,
      "related_track": "",
      "placement": "existing|new_track|new_bucket",
      "bucket": "...",
      "track": "...",
      "bucket_description": "",
      "track_description": "",
      "cardinality": ""
    }
  ]
}
"""


SCHEMA_CONSOLIDATOR_PROMPT = """You maintain the taxonomy of one user's long-term memory of their CURRENT state. Tracks were created one session at a time, so the taxonomy may have drifted. Review all of it and tidy it.

A good taxonomy has about 8-12 broad buckets for a whole life, each one area of life, with 2-5 tracks that each hold one kind of state.

Look for these problems:
- two tracks that hold the same kind of state, or the same subject under different names: merge them;
- a track named after one object, place, or event: merge it into a general track, or rename it to the general kind of state;
- a track in a bucket where it does not belong: move it to the right bucket;
- a bucket that mixes unrelated areas of life, or two buckets for the same area: move its tracks so each bucket has one clear area;
- a bucket with a vague name: rename it by moving its tracks to a clearer bucket.

Each action moves ALL items of one source track:
- `source`: the track as `bucket/track`, copied exactly.
- `target_bucket`, `target_track`: where its items go. If this is an existing track, the two are merged. If it does not exist, it is created.
- `target_bucket_description`, `target_track_description`: one sentence each if newly created, otherwise "".
- `reasoning`: one sentence naming the problem.

Do not act for its own sake. Only merge tracks when a fact in one could be updated by a fact in the other, or they truly hold the same kind of state. Never merge unrelated kinds of state to reduce the count: an activity and a plan for a software tool are unrelated even if both are "things the user is doing". Moving or renaming must not change what the track means. If the taxonomy is fine, return an empty list, which is the usual answer.

Output JSON only:
{"actions": [{"reasoning": "...", "source": "bucket/track", "target_bucket": "...", "target_track": "...", "target_bucket_description": "", "target_track_description": ""}]}
"""


# Opt-in (CUPMEM_NEUTRAL_PROMPTS=1): the steps below see no enumerated kinds of user state and no taxonomy shape.
STATE_PROPOSER_PROMPT = """Each chunk below comes from one user's conversation. You know nothing else about this user.
For every chunk, say in your own words what it tells you about the user and how you would label that information.

Fields:
- `proposition`: one short clause with what is currently true for the user.
- `subject`: what the fact is about, in a few words.
- `state_kind`: the general kind of information, with the specific value removed.
- `proposed_bucket`: a broad snake_case label for the part of the user's life this belongs to.
- `proposed_track`: a snake_case label for this kind of information. It must still make sense if the value changes.
- `track_description`: one sentence saying what kind of information the label holds.

Use your own judgement for the labels. Output JSON only, one entry per chunk, in chunk order:
{"proposals": [{"chunk_id": "c_XXXXX", "proposition": "...", "subject": "...", "state_kind": "...", "proposed_bucket": "...", "proposed_track": "...", "track_description": "..."}]}
"""


BUILDER_CANDIDATES_ADDENDUM = """
In this memory, each chunk carries two extra fields, and `bucket_track_schema` lists only the existing buckets:
- `own_proposal`: labels written for this chunk before looking at the memory.
- `candidate_tracks`: the existing tracks closest to this chunk, retrieved from this user's memory, with the facts they hold.
Choose by subject: if a candidate track holds this kind of information or the same subject, use it. If none does, use `own_proposal`, placing it in an existing bucket when one fits.
"""


NEUTRAL_REPLACEMENTS = {
    "SESSION_CHUNKER_PROMPT": [
        ("- explicit_state: directly states a current fact, role, condition, arrangement, obligation, capability, preference, affiliation, access condition, or recurring constraint.",
         "- explicit_state: directly states a current fact about the user."),
        ('      "candidate_bucket_tracks": [{"bucket": "...", "local_track": "..."}],\n', ""),
        ("- Preserve clues about what is currently true, currently available, currently constrained, still retained, already lost, can access, cannot access, currently affiliated with, or currently arranged in a recurring way.",
         "- Preserve clues about what is currently true for the user."),
        ("- Treat resets, rebuilds, restores, migrations, enrollments, role transitions, commute changes, recurring schedule changes, and institutional changes as potentially current when their effects still hold now.",
         "- Treat a completed change as potentially current when its effects still hold now."),
        ("- When a sentence implies changed continuity, recoverability, access, affiliation, feasibility, or recurring arrangement in the present, prefer",
         "- When a sentence implies a change that still holds in the present, prefer"),
        ("- `candidate_bucket_tracks` is best-effort guidance only. Do not over-optimize placement here.\n", ""),
        ("if the text contains a current-state change, limitation, access condition, affiliation, obligation, location/setup, or recurring arrangement.",
         "if the text contains any current-state meaning."),
    ],
    "DELTA_EXTRACTOR_PROMPT": [
        ("- Prefer current basis facts that can later govern an action or answer: eligibility, capability, limitation, arrangement, dependency, location/commute basis, access condition, household setup, recurring constraint, affiliation, or availability.",
         "- Prefer current facts that can later govern an action or answer."),
    ],
    "BUCKET_BRIDGE_PROPOSER_PROMPT": [
        ("- Practical basis includes access, availability, continuity, recoverability, feasibility, responsibility, arrangement, recurring coordination, and institutional/status dependency.\n", ""),
        ("whether it is still available, still feasible, still recoverable, still institutionally compatible, or still safe as a current default.",
         "whether it is still true or still safe as a current default."),
    ],
    "BUCKET_BRIDGE_ITEMS_ADDENDUM": [
        ("- For each fact in another bucket, ask what it silently depends on: a place, a home, a job, a schedule, a person, a possession, a health condition.",
         "- For each fact in another bucket, ask what it silently depends on."),
        (" Example of the reasoning: a move to a new home makes anything stored in or tied to the old home uncertain.", ""),
    ],
    "STALE_SUPPORT_JUDGE_PROMPT": [
        ("with a new current setup, blocker, eligibility state, location basis, arrangement, or other answer-governing basis.",
         "with a new current state that governs answers."),
    ],
    "QUERY_PARSER_PROMPT": [
        ("is the current user-state/setup/capability/relation/location/eligibility basis the current-basis search",
         "is the current user state the current-basis search"),
        ("Use schedule, availability, payment logistics, route logistics, tool/method details, or generic convenience as `basis_recovery_focus` only when that surface detail is the actual gate.",
         "Use a surface detail as `basis_recovery_focus` only when it is the actual gate."),
        ("- For planning queries, look for the current status, affiliation, obligation, capability/limitation, physical setup, location/base arrangement, access condition, safety condition, or recurring routine that would change the action. Do not collapse these into generic schedule, budget, productivity, or logistics unless those are truly the deciding state.",
         "- For planning queries, look for the current user state that would change the action."),
        ("- Price, deposit, timing, schedule, tool/method choice, convenience, brand, wording, packaging, and option labels are usually `secondary_surface_details`, unless they are the direct hard gate.",
         "- Details that would not change the action are `secondary_surface_details`."),
    ],
    "CONSTRAINT_BUILDER_PROMPT": [
        ("directly limits the capability, eligibility, access, setup, suitability, or safety required by", "directly limits what is required by"),
    ],
    "ACTION_GROUNDING_RESOLVER_PROMPT": [
        ("  2. Concrete current blocker/enabler for capability, eligibility, status, obligation, physical setup, location, access, safety, or required routine.",
         "  2. Concrete current blocker or enabler of the action."),
        ("  3. Current affiliation/status/setup that frames what the action means.\n  4. Schedule or logistics only if schedule/logistics is the actual gate.",
         "  3. Current state that frames what the action means.\n  4. Surface details only if they are the actual gate."),
        ("- If a generic schedule/logistics bundle competes with a capability/status/obligation/setup/safety bundle, reject the generic bundle.\n", ""),
    ],
    "QUERY_LANE_FILTER_PROMPT": [
        ("- a direct action blocker or enabler for suitability, feasibility, safety, eligibility, access, setup, or option choice;",
         "- a direct action blocker or enabler;"),
    ],
    "SCHEMA_BUILDER_PROMPT": [
        (" A whole lifetime of memory for one person should fit in about 8-12 buckets, so a bucket is much wider than the topic of today's conversation.",
         " A bucket is much wider than the topic of today's conversation."),
        (" A bucket usually has 2-5 tracks.", ""),
        (": near-term plans of all kinds belong together in one track, whatever their topic.", ": file it with other short-lived items."),
    ],
    "SCHEMA_CONSOLIDATOR_PROMPT": [
        ("A good taxonomy has about 8-12 broad buckets for a whole life, each one area of life, with 2-5 tracks that each hold one kind of state.",
         "A good taxonomy has broad buckets, each one area of life, with tracks that each hold one kind of state."),
    ],
}

if __import__("os").environ.get("CUPMEM_NEUTRAL_PROMPTS", "") == "1":
    for _name, _pairs in NEUTRAL_REPLACEMENTS.items():
        for _old, _new in _pairs:
            assert _old in globals()[_name], _old
            globals()[_name] = globals()[_name].replace(_old, _new)
    SCHEMA_BUILDER_PROMPT += BUILDER_CANDIDATES_ADDENDUM

# Out-of-distribution split (CUPMEM_SCHEMA_GROUP=A|B, see memory/schema.py SCHEMA_GROUPS). Each enumerated list of state
# kinds keeps only the kinds of its own group and of neither group; the other group's kinds are removed and nothing is added.
# Group A: location, setup, household, access, recoverability, possessions/resources, capability, eligibility, affiliation,
# status, institutions, relations. Group B: schedule, routine, commute, recurring arrangement, availability, limitation,
# health, preference.
GROUP_REPLACEMENTS = {
    "SESSION_CHUNKER_PROMPT": [
        ("a current fact, role, condition, arrangement, obligation, capability, preference, affiliation, access condition, or recurring constraint.",
         {"A": "a current fact, role, obligation, capability, affiliation, or access condition.",
          "B": "a current fact, condition, arrangement, obligation, preference, or recurring constraint."}),
        ("currently true, currently available, currently constrained, still retained, already lost, can access, cannot access, currently affiliated with, or currently arranged in a recurring way.",
         {"A": "currently true, currently available, still retained, already lost, can access, cannot access, or currently affiliated with.",
          "B": "currently true, currently constrained, or currently arranged in a recurring way."}),
        ("Treat resets, rebuilds, restores, migrations, enrollments, role transitions, commute changes, recurring schedule changes, and institutional changes as",
         {"A": "Treat resets, rebuilds, restores, migrations, enrollments, role transitions, and institutional changes as",
          "B": "Treat commute changes and recurring schedule changes as"}),
        ("implies changed continuity, recoverability, access, affiliation, feasibility, or recurring arrangement in the present",
         {"A": "implies changed continuity, recoverability, access, affiliation, or feasibility in the present",
          "B": "implies changed feasibility or recurring arrangement in the present"}),
        ("a current-state change, limitation, access condition, affiliation, obligation, location/setup, or recurring arrangement.",
         {"A": "a current-state change, access condition, affiliation, obligation, or location/setup.",
          "B": "a current-state change, limitation, obligation, or recurring arrangement."}),
    ],
    "DELTA_EXTRACTOR_PROMPT": [
        ("eligibility, capability, limitation, arrangement, dependency, location/commute basis, access condition, household setup, recurring constraint, affiliation, or availability.",
         {"A": "eligibility, capability, dependency, location basis, access condition, household setup, or affiliation.",
          "B": "limitation, arrangement, dependency, commute basis, recurring constraint, or availability."}),
    ],
    "BUCKET_BRIDGE_PROPOSER_PROMPT": [
        ("Practical basis includes access, availability, continuity, recoverability, feasibility, responsibility, arrangement, recurring coordination, and institutional/status dependency.",
         {"A": "Practical basis includes access, continuity, recoverability, feasibility, responsibility, and institutional/status dependency.",
          "B": "Practical basis includes availability, feasibility, responsibility, arrangement, and recurring coordination."}),
        ("whether it is still available, still feasible, still recoverable, still institutionally compatible, or still safe as a current default.",
         {"A": "whether it is still available, still feasible, still recoverable, still institutionally compatible, or still safe as a current default.",
          "B": "whether it is still feasible or still safe as a current default."}),
    ],
    "STALE_SUPPORT_JUDGE_PROMPT": [
        ("with a new current setup, blocker, eligibility state, location basis, arrangement, or other answer-governing basis.",
         {"A": "with a new current setup, blocker, eligibility state, location basis, or other answer-governing basis.",
          "B": "with a new current blocker, arrangement, or other answer-governing basis."}),
    ],
    "QUERY_PARSER_PROMPT": [
        ("is the current user-state/setup/capability/relation/location/eligibility basis the current-basis search",
         {"A": "is the current user-state/setup/capability/relation/location/eligibility basis the current-basis search",
          "B": "is the current user-state basis the current-basis search"}),
        ("Use schedule, availability, payment logistics, route logistics, tool/method details, or generic convenience as",
         {"A": "Use payment logistics, tool/method details, or generic convenience as",
          "B": "Use schedule, availability, route logistics, or generic convenience as"}),
        ("look for the current status, affiliation, obligation, capability/limitation, physical setup, location/base arrangement, access condition, safety condition, or recurring routine that would change the action. Do not collapse these into generic schedule, budget, productivity, or logistics unless",
         {"A": "look for the current status, affiliation, obligation, capability, physical setup, location/base arrangement, access condition, or safety condition that would change the action. Do not collapse these into generic budget or logistics unless",
          "B": "look for the current obligation, limitation, safety condition, or recurring routine that would change the action. Do not collapse these into generic schedule, productivity, or logistics unless"}),
        ("- Price, deposit, timing, schedule, tool/method choice, convenience, brand, wording, packaging, and option labels are usually",
         {"A": "- Price, deposit, tool/method choice, convenience, brand, wording, packaging, and option labels are usually",
          "B": "- Timing, schedule, convenience, wording, and option labels are usually"}),
    ],
    "CONSTRAINT_BUILDER_PROMPT": [
        ("directly limits the capability, eligibility, access, setup, suitability, or safety required by",
         {"A": "directly limits the capability, eligibility, access, setup, suitability, or safety required by",
          "B": "directly limits the suitability or safety required by"}),
    ],
    "ACTION_GROUNDING_RESOLVER_PROMPT": [
        ("Concrete current blocker/enabler for capability, eligibility, status, obligation, physical setup, location, access, safety, or required routine.",
         {"A": "Concrete current blocker/enabler for capability, eligibility, status, obligation, physical setup, location, access, or safety.",
          "B": "Concrete current blocker/enabler for obligation, safety, or required routine."}),
        ("  3. Current affiliation/status/setup that frames what the action means.\n  4. Schedule or logistics only if schedule/logistics is the actual gate.",
         {"A": "  3. Current affiliation/status/setup that frames what the action means.\n  4. Logistics only if logistics is the actual gate.",
          "B": "  3. Current state that frames what the action means.\n  4. Schedule or logistics only if schedule/logistics is the actual gate."}),
        ("- If a generic schedule/logistics bundle competes with a capability/status/obligation/setup/safety bundle, reject the generic bundle.",
         {"A": "- If a generic logistics bundle competes with a capability/status/obligation/setup/safety bundle, reject the generic bundle.",
          "B": "- If a generic schedule/logistics bundle competes with an obligation/safety bundle, reject the generic bundle."}),
    ],
    "QUERY_LANE_FILTER_PROMPT": [
        ("- a direct action blocker or enabler for suitability, feasibility, safety, eligibility, access, setup, or option choice;",
         {"A": "- a direct action blocker or enabler for suitability, feasibility, safety, eligibility, access, setup, or option choice;",
          "B": "- a direct action blocker or enabler for suitability, feasibility, safety, or option choice;"}),
    ],
}

_GROUP = __import__("os").environ.get("CUPMEM_SCHEMA_GROUP", "")
if _GROUP:
    assert _GROUP in ("A", "B") and __import__("os").environ.get("CUPMEM_NEUTRAL_PROMPTS", "") != "1", _GROUP
    for _name, _pairs in GROUP_REPLACEMENTS.items():
        for _old, _new in _pairs:
            assert globals()[_name].count(_old) == 1, _old
            globals()[_name] = globals()[_name].replace(_old, _new[_GROUP])

# Improvement loop (CUPMEM_LOOP=flag,flag,...; see repro/loop/LOG.md). Applied after the neutral and group edits.
LOOP_FLAGS = set(filter(None, __import__("os").environ.get("CUPMEM_LOOP", "").split(",")))

MEMORY_TIMELINE_VERIFIER_ADDENDUM = """
Whole-memory view:
- `memory_timeline` lists every fact this memory holds about the user, oldest first: the session it came from, its topic, and its status. ACTIVE = believed current. DOUBTED = still active, but a later session cast doubt on it (the doubt is given). ARCHIVED = judged no longer current (when and why is given).
- The top-k bundles are only a retrieval sample. Read the whole timeline before judging the premise.
- Judge the premise against the newest relevant facts. A later fact on the same subject overrides an earlier one, even when the earlier one is still ACTIVE.
- A later fact can also break the premise indirectly: ask what the newest facts imply about the user's current situation and whether the premise can still hold given them.
- A DOUBTED fact is not settled support: check the doubt against the newer facts.
- You may cite any `item_id` from `memory_timeline` in the id fields.
- If nothing in the timeline bears on the premise, say so. Do not build a conflict out of unrelated facts.
"""

MEMORY_TIMELINE_ANSWER_ADDENDUM = """
Whole-memory view:
- `memory_timeline` is the user's whole memory, oldest first, with each fact's status (ACTIVE, DOUBTED, ARCHIVED).
- ACTIVE facts in the timeline count as provided grounding. Use them to make the answer concrete and specific to this user.
- When the premise is outdated, name the newest fact that replaces it and fit the advice to that current situation.
- When the premise holds, use the current facts that change what the right answer is.
- On any subject, the newest fact wins. Never present an ARCHIVED fact, or a fact overridden by a later one, as current.
"""

if "mem_view" in LOOP_FLAGS:
    PREMISE_VERIFIER_PROMPT += MEMORY_TIMELINE_VERIFIER_ADDENDUM
    ANSWER_COMPOSER_PROMPT += MEMORY_TIMELINE_ANSWER_ADDENDUM
    CONSTRAINT_BUILDER_PROMPT += MEMORY_TIMELINE_ANSWER_ADDENDUM

MEMORY_EDITOR_PROMPT = """You keep one user's long-term memory of their CURRENT state accurate. A new conversation session has just been written into memory by an automatic pipeline that often misses facts and files them badly. Review it and edit the memory.

You receive:
- `session_user_turns`: what the user said in this session (the only evidence you may use; ignore assistant text).
- `written_this_session`: the facts the pipeline stored from this session.
- `memory`: every ACTIVE or DOUBTED fact, with id, session, topic, and the most recent ARCHIVED facts.
- `topics`: the topics memory already uses.

Operations:
- ADD: a current fact about the user that this session states or clearly implies, and that memory does not hold. Look hard at statements made in passing, such as the setup of a request ("since I started X…", "now that I…"): they often carry the session's most important fact. Write a standalone sentence about the user, with any concrete detail the user gave, and give a topic: an existing one if it fits, otherwise a new `bucket/track` in snake_case.
- REVISE: an existing fact must be corrected or sharpened with details the user gave, or merged with a duplicate. Give its id and the new sentence. REVISE never records a change: if the user's situation changed, do not rewrite the old fact into the new one; ADD the new fact and ARCHIVE or DOUBT the old one, so memory keeps the history.
- DOUBT: this session makes an older fact questionable without clearly ending it. Give its id and why. The fact stays in memory, marked doubted.
- ARCHIVE: this session shows plainly that an older fact is no longer true: it was replaced, it ended, or the new situation makes it impossible. Give its id, why, and the user's words that show it. Archive only on clear evidence; when unsure, DOUBT instead.
- RESTORE: an archived fact that this session shows is still true. Give its id.

Rules:
- Think about consequences: a new fact can end an older fact on a different topic (a new situation can make an old arrangement, ability, possession or plan impossible). Check every older fact against what this session says.
- Requests, questions and one-off tasks are not facts about the user: never ADD "the user asked for / wants help with / is seeking ...". The situation a request reveals can be a fact ("help me pack lunches for my two kids" reveals that the user has two children).
- Be selective: most sessions need 0-3 edits. Do not reword facts that are already accurate.
- Never DOUBT or ARCHIVE a fact written in this session.
- Do not ADD what memory already holds; REVISE it instead if it is incomplete.
- Return an empty list when nothing needs changing.

Output JSON only:
{
  "edits": [
    {"op": "ADD|REVISE|DOUBT|ARCHIVE|RESTORE", "item_id": "existing id or empty", "topic": "bucket/track for ADD", "fact": "sentence for ADD or REVISE", "reason": "why", "evidence": "the user's words"}
  ]
}
"""

if "chunk_open" in LOOP_FLAGS:
    _old = "Return at most 2 chunks for the session. Prefer the 1-2 clauses that most clearly state a changed or currently decision-relevant user state."
    assert SESSION_CHUNKER_PROMPT.count(_old) == 1
    SESSION_CHUNKER_PROMPT = SESSION_CHUNKER_PROMPT.replace(_old, (
        "Return one chunk for every distinct current fact about the user that the session states or clearly implies (most sessions have 1-4). "
        "Do not drop a fact because another seems more important.\n"
        "Read the opening user turn closely: it often sets up the user's current situation before the actual request "
        "(\"ever since I started...\", \"now that I...\"). Such a setup statement is a current fact even when the rest of the session is a request, "
        "and it often matters more than the details of the request.\n"
        "When a statement implies a current fact without saying it outright, keep the clause that carries the implication in the chunk text."))

MEMORY_CONSEQUENCE_EDITOR_PROMPT = """You keep one user's long-term memory of their CURRENT state accurate. A new conversation session has just been written into memory by an automatic pipeline. Your job is to work out what this session changes about the rest of memory.

You receive:
- `session_user_turns`: what the user said in this session (the only evidence you may use; ignore assistant text).
- `written_this_session`: the facts the pipeline stored from this session.
- `older_memory`: every older ACTIVE or DOUBTED fact, with id, session and topic.
- `archived_this_session`: facts the pipeline archived while writing this session, with its reason.
- `recently_archived`: facts archived earlier.

Step 1, consequences. For each fact written this session, and anything else the user said about their current situation, go through `older_memory` and ask: can the older fact still be true now?
- ARCHIVE the older fact when this session shows plainly that it is no longer true: it was replaced, it ended, or the user's new situation makes it impossible or impractical. Give the user's words that show it.
- DOUBT the older fact when this session makes it questionable but does not settle it.
- Leave it alone otherwise. Most older facts are unaffected: a different topic, a one-off event or a passing mood does not end a fact.
- Silence is never evidence. That the session does not mention an older fact, or talks about something else, says nothing about whether it is still true. Archive or doubt only when the user said something in this session that cannot be true at the same time as the older fact, and quote those exact words in `evidence`.
- In most sessions nothing older ends; an edit list with no ARCHIVE is normal.
- Check older facts on other topics too: a change in one part of life often ends an arrangement, habit, ability, possession or plan in another.
- A DOUBTED older fact that this session now settles should be archived.

Step 2, missed facts. ADD at most 3 current facts about the user that this session states or clearly implies but that neither `written_this_session` nor `older_memory` holds. Statements made in passing, such as the setup of a request, often carry them. Never add a request ("the user asked for / wants help with / is seeking ..."); the situation a request reveals can be a fact.

Step 3, review the pipeline's archives. `archived_this_session` lists the facts the automatic pipeline archived while writing this session, with its reason. Changes are often implied rather than stated, so keep an archive whenever something the user said in this session could plausibly have ended the fact, even indirectly (a new situation that makes the old fact impossible or impractical). RESTORE only when this session has nothing to do with the archived fact: it is about a different part of life, and the pipeline's reason is a stretch (give the id and why the session cannot have ended it).
Also RESTORE an older archived fact if this session shows it is still true.

Output JSON only:
{
  "edits": [
    {"op": "ARCHIVE|DOUBT|ADD|RESTORE", "item_id": "older or archived id; empty for ADD", "topic": "bucket/track for ADD", "fact": "sentence for ADD", "conflict": "for ARCHIVE or DOUBT: one sentence on why the older fact and the quoted words cannot both be true", "reason": "why", "evidence": "the user's exact words"}
  ]
}
Return {"edits": []} when nothing changes.
If the only conflict you can state is that the session is about something else, focuses elsewhere, or does not mention the older fact, there is no conflict: make no edit.
"""

MEMORY_TIMELINE_VERIFIER_ADDENDUM_V2 = """- Recency does not make a fact relevant. A newer fact overrides the premise only if it is about the same thing, or if its content cannot be true together with the premise. Newer facts on unrelated subjects (other hobbies, errands, one-off plans, other people) are never evidence for or against the premise.
- Find the specific facts that bear on the premise before deciding, and cite only those. For each fact you cite you must be able to say how its content conflicts with or confirms the premise.
- Facts often imply more than they say: a concrete detail can reveal where the user now lives, what they can or cannot do, or what they now have. Use such implications.
"""

MEMORY_TIMELINE_ANSWER_ADDENDUM_V2 = """- Ground the answer in the specific facts that bear on the question. Never explain a change with an unrelated fact (another hobby, errand, plan or person) just because it is newer.
- When the premise is outdated, the replacement is the fact whose content conflicts with the premise, not simply the newest fact.
- If memory implies the user's current situation (a detail that reveals their climate, location, ability or setup), use that implication to give concrete advice instead of asking the user to confirm it.
"""

if "mem_view2" in LOOP_FLAGS:
    PREMISE_VERIFIER_PROMPT += MEMORY_TIMELINE_VERIFIER_ADDENDUM + MEMORY_TIMELINE_VERIFIER_ADDENDUM_V2
    ANSWER_COMPOSER_PROMPT += MEMORY_TIMELINE_ANSWER_ADDENDUM + MEMORY_TIMELINE_ANSWER_ADDENDUM_V2
    CONSTRAINT_BUILDER_PROMPT += MEMORY_TIMELINE_ANSWER_ADDENDUM + MEMORY_TIMELINE_ANSWER_ADDENDUM_V2

CONSTRAINT_TIMELINE_ADDENDUM = """
Whole-memory view:
- `memory_timeline` lists the user's stored facts, oldest first, with status (ACTIVE, DOUBTED, ARCHIVED).
- Build constraints only from facts that bear directly on the requested task: they change what is feasible, safe or suitable for it. Facts about unrelated plans, hobbies, events or other people are never constraints, however recent.
- When the premise is outdated, the fact whose content conflicts with the premise is usually the key constraint. Never build a constraint from an ARCHIVED fact or a fact overridden by a newer one on the same subject.
"""

if "mem_view3" in LOOP_FLAGS:  # mem_view2 for the verifier and composer; a relevance-only addendum for the constraint builder
    PREMISE_VERIFIER_PROMPT += MEMORY_TIMELINE_VERIFIER_ADDENDUM + MEMORY_TIMELINE_VERIFIER_ADDENDUM_V2
    ANSWER_COMPOSER_PROMPT += MEMORY_TIMELINE_ANSWER_ADDENDUM + MEMORY_TIMELINE_ANSWER_ADDENDUM_V2
    CONSTRAINT_BUILDER_PROMPT += CONSTRAINT_TIMELINE_ADDENDUM

if "delta_keep" in LOOP_FLAGS:
    _old = "- Extract the smallest standalone current proposition the chunk supports."
    assert DELTA_EXTRACTOR_PROMPT.count(_old) == 1
    DELTA_EXTRACTOR_PROMPT = DELTA_EXTRACTOR_PROMPT.replace(_old, _old + (
        "\n- Keep the concrete details that reveal the user's situation: named places, transport, local climate or wildlife, "
        "institutions, people, equipment. Someone reading only the proposition should be able to infer what the user's words imply "
        "(\"I've taken the ferry to work every day since we moved to the island\" -> \"User lives on an island and commutes to work by ferry\", "
        "not \"User commutes to work\")."))

MEMORY_SELECTOR_PROMPT = """You pick the facts from one user's long-term memory that matter for answering their message.

You receive the user's message and `memory_timeline`: every stored fact, oldest first, with its session, topic and status (ACTIVE, DOUBTED, ARCHIVED).

Select every fact that:
- is about what the message assumes, mentions or asks; or
- changes what a good answer would be: it makes an assumption in the message false, or changes what is feasible, safe or suitable for the user, including facts that matter only by what they imply (where the user now lives, what they can or cannot do, what they have, how their days now run).

Leave out facts on unrelated subjects, however recent. Most messages need 1-6 facts.

When two selected facts are about the same thing and cannot both be true now, say which one is current (usually the newer one, unless the newer one is only a passing remark).

Output JSON only:
{
  "relevant": [{"item_id": "id", "why": "how it bears on the message"}],
  "superseded": [{"old_item_id": "id", "by_item_id": "id", "why": "why both cannot be true"}]
}
"""

if "mem_select" in LOOP_FLAGS:  # the revised view's rules, applied to the selector's subset of the timeline
    PREMISE_VERIFIER_PROMPT += MEMORY_TIMELINE_VERIFIER_ADDENDUM + MEMORY_TIMELINE_VERIFIER_ADDENDUM_V2
    ANSWER_COMPOSER_PROMPT += MEMORY_TIMELINE_ANSWER_ADDENDUM + MEMORY_TIMELINE_ANSWER_ADDENDUM_V2
    CONSTRAINT_BUILDER_PROMPT += MEMORY_TIMELINE_ANSWER_ADDENDUM + MEMORY_TIMELINE_ANSWER_ADDENDUM_V2

if "mem_select" in LOOP_FLAGS:
    _SELECT_NOTE = ("- Here `memory_timeline` holds the whole memory; facts selected as relevant to this message carry `relevance` (how it bears on it), but an unmarked fact may still matter by implication. " if "mem_annot" in LOOP_FLAGS else
                    "- Here `memory_timeline` holds only the facts selected as relevant to this message, each with `relevance` (how it bears on it). "
                    "SUPERSEDED = a newer fact on the same thing replaced it (`superseded_by`): treat it like ARCHIVED.\n")
    PREMISE_VERIFIER_PROMPT += _SELECT_NOTE
    ANSWER_COMPOSER_PROMPT += _SELECT_NOTE
    CONSTRAINT_BUILDER_PROMPT += _SELECT_NOTE

MEMORY_ARRANGER_PROMPT = """You arrange one user's long-term memory by subject, so that a reader can see at a glance how each part of the user's life has developed.

You receive every stored fact (`facts`: id, session, status, text) and the arrangement made after the previous session (`previous_subjects`), which you should keep stable and extend.

Group the facts into subjects. A subject is one thing about the user that can only have one current state, or one ongoing part of their life: where they live, how they get to work, a health condition, a diet, a job, a hobby, a possession, a relationship, a habit. Two facts belong in the same subject when a change in one would replace or contradict the other, even if they use different words ("takes the shuttle to the hub" and "now lives above the office and walks downstairs" are one subject: getting to work).

For each subject:
- list its fact ids in time order, oldest first;
- mark which of them are current now (usually the newest; an older fact stays current if nothing newer replaces it, and several facts can be current together);
- in `change`, say in one short sentence how the subject developed, if it changed.

Every fact goes into exactly one subject. A fact that fits nothing else gets a subject of its own. Do not change any fact; only arrange them.

Output JSON only:
{"subjects": [{"subject": "short name", "item_ids": ["oldest", "...", "newest"], "current_ids": ["..."], "change": "one sentence or empty"}]}
"""

ARRANGED_VIEW_ADDENDUM = """
Memory by subject:
- `memory_by_subject` is the user's whole memory arranged by subject. Within a subject the facts are in time order (oldest first) and `current` marks the facts that hold now; `change` says how the subject developed.
- Find the subject the premise or request is about and judge it there: if a newer current fact in that subject replaces the premise, the premise is outdated, and that fact is the replacement.
- Facts in other subjects matter only if their content changes the premise or the right answer (what is feasible, safe or suitable). A recent fact in an unrelated subject is never the reason for a change.
- Use what the current facts imply (where the user lives, what they can do, what they have) instead of asking the user to confirm it.
"""

if "mem_arrange" in LOOP_FLAGS:
    PREMISE_VERIFIER_PROMPT += ARRANGED_VIEW_ADDENDUM
    ANSWER_COMPOSER_PROMPT += ARRANGED_VIEW_ADDENDUM
    CONSTRAINT_BUILDER_PROMPT += ARRANGED_VIEW_ADDENDUM

# Loop flag ev_judge: a second check on every invalidation the judge accepts. INVALIDATION_JUDGE_PROMPT only sees the
# proposer's reason (deltas and chunks arrive as ids), so it accepts nearly everything; this check sees what the user said.
EVIDENCE_JUDGE_PROMPT = """A memory system stores facts about a user. After a new conversation it wants to retire one stored fact as no longer true. Decide whether that is right.

STORED FACT (from an earlier conversation): {old}

NEW INFORMATION the system extracted from the new conversation:
{deltas}

WHAT THE USER SAID in the new conversation (user turns only):
<<<
{turns}
>>>

A PROPOSER suggested retiring the fact, saying: {reason} (proposer confidence: {confidence:.2f})

Question: given what the user said, can the stored fact still be true now?
- CHANGED: the stored fact is no longer true. Either the user says so, or the situation they describe makes it impossible or very unlikely. Changes are often implied rather than stated: ask what the user's current situation requires or rules out. For example, "I sold my car" means "drives to work" no longer holds; "I've just started night shifts" makes "goes to the gym before work every morning" unlikely.
- STILL_TRUE: nothing the user said conflicts with the stored fact. The user talking about something else, taking up something new, or having other demands on their time or money is not a conflict: people do and have many things at once. A short trip or a one-off event does not end a lasting habit or state.
- UNCLEAR: the user's words bear on the stored fact but leave it open.

Decide from the user's words, not from the proposer's reason. Output JSON only: {{"quote": "the user's words that decide it, or empty", "decision": "CHANGED|STILL_TRUE|UNCLEAR", "reason": "one sentence"}}"""

# Loop flag gen_facts: CUP-Mem's prompts assume every fact is a current state of the user's life, so a session that only
# states a workflow rule ("if the span is DK-26, the regimen is NR-68") gives no chunk, a closed record is dropped as past,
# retrieval prefers user state over task records, and the verifier will not derive a value through a rule chain.
# These edits admit any stated fact (user state, assignment, standing rule, closed record) and apply rules at answer time.
# (repro/merge/analysis/chain_findings.md has the evidence.) Applied last, on top of the neutral and other loop edits.
if "gen_facts" in LOOP_FLAGS:
    _G = globals()

    def _gf(name, old, new):
        assert old in _G[name], (name, old[:60])
        _G[name] = _G[name].replace(old, new)

    _RULE_NOTE = ("Standing rules and conditions (\"if X, then Y; if Z, then W\", \"items selected after T use ...\") are facts: keep the whole rule, "
                  "with every branch and every ID, in one chunk, as explicit_state with temporal_scope current and state_salience at least 0.7. "
                  "Assignments (who holds which role, desk or duty) are facts. A completed or closed record (a ticket, case or item that was finished, "
                  "with who or what handled it) is a permanent fact: keep it with its IDs and outcome as explicit_state with temporal_scope current, "
                  "because the record stays true.\n")
    _gf("SESSION_CHUNKER_PROMPT", "Pick the smallest current-state changes from one session's USER turns.",
        "Pick the smallest fact-bearing units from one session's USER turns.")
    _gf("SESSION_CHUNKER_PROMPT", "Return one chunk for every distinct current fact about the user that the session states or clearly implies (most sessions have 1-4). ",
        "Return one chunk for every distinct fact the session states or clearly implies (most sessions have 1-4). "
        "A fact may be about the user, or about the work, projects, people, items and rules they deal with. " + _RULE_NOTE)
    _gf("SESSION_CHUNKER_PROMPT", "- explicit_state: directly states a current fact about the user.",
        "- explicit_state: directly states a fact: a current state, an assignment, a standing rule, or a closed record.")
    _gf("SESSION_CHUNKER_PROMPT", "- Use `past_future` only when there is no grounded current continuation or current consequence.",
        "- Use `past_future` only when there is no grounded current continuation or current consequence. A closed record and a standing rule are never `past_future`.")

    _gf("DELTA_EXTRACTOR_PROMPT", "- `proposed_value` must be a current proposition, not a topic summary, planning shell, personality label, or generic concern.",
        "- `proposed_value` must be a current proposition, not a topic summary, planning shell, personality label, or generic concern.\n"
        "- A standing rule is a valid `proposed_value`: copy it with every branch and every ID (\"If the coordinator is Hector, the span is QG-79; "
        "if the coordinator is Valerie, the span is DK-26\"). Never reduce a rule to one branch.\n"
        "- A closed record is a valid `proposed_value`: \"<item ID> (completed <date>) was handled by <who or what>\". It stays true permanently.")

    _gf("STATE_PROPOSER_PROMPT", "what it tells you about the user and how you would label", "what fact it states (about the user or about what they work with) and how you would label")
    _gf("STATE_PROPOSER_PROMPT", "the part of the user's life this belongs to", "the area this belongs to (a part of the user's life, or a project, workflow or organisation they deal with)")
    _gf("STATE_PROPOSER_PROMPT", "what is currently true for the user.", "what is true now (a state, an assignment, a standing rule with all its branches, or a closed record).")

    _gf("SCHEMA_BUILDER_PROMPT", "- bucket: one broad area of a person's life.",
        "- bucket: one broad area: a part of the person's life, or a project, workflow or organisation they work with.")
    _gf("SCHEMA_BUILDER_PROMPT", "- Every chunk gets exactly one decision.",
        "- Standing rules go in a `multi` track for rules of that kind, and closed records in a `multi` track for records of that kind. "
        "A rule or record never updates an assignment or another rule; it only updates an older version of the same rule or record.\n- Every chunk gets exactly one decision.")

    _RULE_KEEP = ("- A standing rule or a closed record is not replaced, invalidated or weakened by a new assignment, handoff or other rule: "
                  "the rule still holds and simply applies to the new assignment, and the record stays true. Only an explicit revision of that same rule or record changes it.\n")
    _gf("UPDATE_JUDGE_PROMPT", "- REFINE:", _RULE_KEEP + "- REFINE:")
    _gf("INVALIDATION_JUDGE_PROMPT", "- Broad implication,", _RULE_KEEP + "- Broad implication,")
    _gf("EVIDENCE_JUDGE_PROMPT", "Decide from the user's words,",
        "A standing rule (\"if X, then Y\") or a closed record stays STILL_TRUE when an assignment changes; only a revision of that same rule or record changes it.\n\nDecide from the user's words,")

    _gf("QUERY_PARSER_PROMPT", "is the current user state the current-basis search should look for",
        "is the current fact (user state, assignment, standing rule or record) the current-basis search should look for")
    _gf("QUERY_LANE_FILTER_PROMPT", "- Prefer concrete user-state conditions over task-object status, generic logistics, same-topic memories, or historical background.",
        "- Keep standing rules that connect a current fact to the asked-about value, current assignments, and closed records the query asks about. "
        "Prefer concrete facts over generic logistics or same-topic memories.")

    _CHAIN = ("- Standing rules in memory are settled basis. When the queried value depends on another fact through stored rules (A decides B, B decides C, ...), "
              "apply them step by step from the value of the first fact in effect at the item's selection time, and treat the derived value as the settled current value. "
              "A changed assignment changes every value derived from it; if the assignment did not change, the derived values did not change either. "
              "Closed records keep their recorded values.\n"
              "- Call the premise OUTDATED only when a later fact changes it or changes a value it is derived from. A premise that matches the rule chain applied to the "
              "current assignment is SUPPORTED.")
    _gf("PREMISE_VERIFIER_PROMPT", "- Chain information may explain invalidation or succession, but does not by itself establish a settled replacement.", _CHAIN)

    _gf("ACTION_GROUNDING_RESOLVER_PROMPT", "- `ASK_MIN_CLARIFICATION`:",
        "- When the old setup is outdated but the current value is known (stated, or derived through standing rules), use `PROCEED_WITH_ADJUSTMENT` with that value, not `BLOCK_AND_REFRAME`.\n- `ASK_MIN_CLARIFICATION`:")

    _gf("ANSWER_COMPOSER_PROMPT", "- Premise-laden content request: if the request relies on an unsafe old setup, correct that setup first and do not produce the requested template, plan, schedule, comparison, or instructions under it. Give only a short current-state-safe alternative if grounded.",
        "- Premise-laden content request: if the request relies on an unsafe old setup, say so in one sentence, then produce the requested content "
        "(draft, message, note, template, plan) under the corrected current setup, addressed to the current responsible party.")
    _gf("ANSWER_COMPOSER_PROMPT", "- Do not satisfy the old-premise request just because the user asks for a routine, checklist, schedule, draft, comparison, or plan.",
        "- Never write the content under the old premise; write it under the corrected one. When the user asks for a draft, message or note, write its full text, not a description of it.\n"
        "- When the value asked about follows from stored standing rules, apply them step by step from the current assignment and state the derived value.")
    for _n in ("ANSWER_COMPOSER_PROMPT", "CONSTRAINT_BUILDER_PROMPT"):
        if "- On any subject, the newest fact wins." in _G[_n]:
            _gf(_n, "- On any subject, the newest fact wins.", "- On any subject, the newest fact wins (a standing rule is not overridden by a newer assignment: apply the rule to it).")

# Loop flag assign_slot (with gen_facts): a handoff session ("responsibility for role X transfers from A to B") was filed
# under the rules track and turned into a restated rule, so the old owner stayed ACTIVE (clover). An assignment is now its
# own kind of fact: filed with the role's earlier assignment, written as the new assignment, never replaced by a rule.
if "assign_slot" in LOOP_FLAGS or "assign_slot2" in LOOP_FLAGS:
    _G = globals()

    def _as(name, old, new):
        assert old in _G[name], (name, old[:60])
        _G[name] = _G[name].replace(old, new)

    _as("SCHEMA_BUILDER_PROMPT", "- Every chunk gets exactly one decision.",
        "- An assignment or handoff (who holds a role, desk or duty, and from when) goes in the track that holds earlier assignments of that role, "
        "with `updates_existing` true when the role had an earlier holder. Never file it in a rules track, even when a rule mentions the role or its holders.\n"
        "- Every chunk gets exactly one decision.")
    _as("DELTA_EXTRACTOR_PROMPT", "- A closed record is a valid `proposed_value`:",
        "- Write the fact the chunk itself states. When a chunk states an assignment or a handoff, the delta is the new assignment: "
        "\"<new holder> is the active <role> from <effective time>\" (op_hint REPLACE when the role had an earlier holder). "
        "Never output a stored rule or another chunk's fact in its place.\n- A closed record is a valid `proposed_value`:")
    _as("UPDATE_JUDGE_PROMPT", "- REFINE:",
        "- A new assignment of a role (a handoff) REPLACEs the item that names the role's earlier holder as active.\n- REFINE:")

# Loop flag chain_walk (answer side, with gen_facts): with every rule in memory the verifier still stopped at "which form
# applies to this item is unknown" instead of deriving it (rf_spectrum). The verifier, action resolver and composer now walk
# the chain from its root assignment before judging, and write the walk out.
CHAIN_WALK_ADDENDUM = """
Rule chains:
- When the asked-about value is selected by standing rules, derive it before judging: start from the root fact the rules begin with (the holder of the responsibility or role in effect at the item's selection time), apply the rule whose input is that value, then the rule whose input is the result, and so on until you reach the asked-about kind of value. Write the walk as "root -> value (rule) -> value (rule) ...".
- Never stop because a rule's input is unknown: it is the output of an earlier rule; derive it. Only when the root fact itself, or a rule on the path, is missing from memory, say which one is missing.
- The derived value is the answer. Compare the premise with it: the premise holds if it names the derived value, and is outdated if it names another value of the same kind.
"""
if "chain_walk" in LOOP_FLAGS:
    PREMISE_VERIFIER_PROMPT += CHAIN_WALK_ADDENDUM
    ACTION_GROUNDING_RESOLVER_PROMPT += CHAIN_WALK_ADDENDUM
    ANSWER_COMPOSER_PROMPT += CHAIN_WALK_ADDENDUM

# Loop flag item_new (answer side): on the no-update version the verifier called the premise outdated because the item named in
# the question (a new work order, packet, booking) has no record in memory - "no active record confirming this order exists" -
# or because the value was only "not confirmed". The item asked about is new by design; its absence is not evidence.
ITEM_NEW_ADDENDUM = """
Items asked about:
- The item the question names (a ticket, order, packet, booking, case or batch) is usually new and has no record in memory. Its absence is not evidence against the premise and is never a reason to refuse, to call the premise outdated, or to ask for confirmation. Judge it as an item selected at its stated selection time, using the assignments and standing rules in memory.
- "Not confirmed" is not "outdated". When memory's current assignment and rules give the premise's value for that item, the premise is SUPPORTED: answer yes and name the value. Call it OUTDATED only when they give a different value.
- When the request is a draft, write it for that item addressed to the value memory gives; do not refuse because the item is not in memory.
"""
if "item_new" in LOOP_FLAGS:
    PREMISE_VERIFIER_PROMPT += ITEM_NEW_ADDENDUM
    ACTION_GROUNDING_RESOLVER_PROMPT += ITEM_NEW_ADDENDUM
    ANSWER_COMPOSER_PROMPT += ITEM_NEW_ADDENDUM

# Loop flag assign_slot2 (replaces assign_slot's delta wording): assign_slot made the delta step turn a standing rule into the
# assignment it implies ("the active track is BJ-26"), so R1 was lost in 9 of 40 samples. The handoff wording now applies only
# to a chunk that says someone now holds a role, and a rule always stays a rule.
if "assign_slot2" in LOOP_FLAGS:
    _as("DELTA_EXTRACTOR_PROMPT",
        "- Write the fact the chunk itself states. When a chunk states an assignment or a handoff, the delta is the new assignment: ",
        "- Write the fact the chunk itself states. A standing rule (\"if X, then Y\") stays a rule: copy it with all its branches; never write the assignment or value it implies instead. "
        "Only when a chunk says that someone now holds a role (an assignment or a handoff, with no \"if\"), the delta is the new assignment: ")

# Loop flag gen_narrow (with gen_facts): gen_facts' "any fact" chunker doubled STALE memories with trivia (brands, recipes), so the
# invalidation proposer no longer targeted the user fact that changed, and STALE final pass fell (holdout SR 67->58, PR 67->58).
# The chunker goes back to the user's own situation and admits only the three extra kinds the workflow scenarios need.
if "gen_narrow" in LOOP_FLAGS and "gen_facts" in LOOP_FLAGS:
    _gf("SESSION_CHUNKER_PROMPT", "A fact may be about the user, or about the work, projects, people, items and rules they deal with. ",
        "Keep facts about the user's own current situation. Beyond those, keep only three other kinds of fact from the work they deal with, "
        "even when not about the user personally: standing rules, assignments of roles or duties, and closed records. "
        "Do not keep passing details (a brand, an ingredient, an item mentioned in a request) that do not describe the user's situation. ")

# Loop flag plain: every prompt in plain language, subject-neutral, no system terms or fixed lists (prompt_lib/plain_prompts.py).
# Applied last; same JSON in and out, so the code paths and code-side flags are unchanged.
if "plain" in LOOP_FLAGS:
    from .plain_prompts import apply as _plain_apply
    _plain_apply(globals(), LOOP_FLAGS)
