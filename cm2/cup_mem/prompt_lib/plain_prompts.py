# Loop flag `plain`: every CUP-Mem prompt rewritten in plain language (2026-12-02).
# Rules: no "user/person" framing (memory holds entries from conversations), no system vocabulary in the prose
# (bucket/track/delta/CURRENT default are only named where a JSON field needs them), no hand-written lists of
# kinds of state. Each step keeps its job, its input field names and its exact JSON output, so no code changes.
# Applied last in templates.py, so it overrides the neutral and other loop prompt edits; code-side flags
# (mem_view2, ev_judge, rule_keep, gen_facts' chunk rescue) still act.

SESSION_CHUNKER_PROMPT = """Read the speaker's turns from one conversation and pick out every statement that would still matter in a later conversation.

What counts: anything stated as true now or as lasting, such as a situation, a fact about someone or something, who is responsible for what, a standing rule (keep all of its "if ... then ..." branches together), or a record of something that was finished (it stays true). A statement made in passing, such as the background to a request ("since we moved...", "now that she handles it..."), counts too and often matters most.
What does not count: the request itself, questions, small talk, and details that only describe what is being asked for.

Use only the speaker's turns, never the assistant's. Most conversations have 1-4 such statements. Give one entry for each, and do not drop one because another looks more important. Keep the wording close enough that names, codes, dates and every branch of a rule survive.

Fields of each entry:
- `text`: the statement.
- `source_turn_ids`: the turns it comes from.
- `chunk_type`: `explicit_state` if it says the fact directly; `support_evidence` if it only implies it; `past_future` if it is only about the past or a plan and nothing of it still holds now; `task_noise` if nothing lasting is in it.
- `temporal_scope`: `current` if it is still true now (a rule or a record of something finished is still true now); otherwise `past`, `future` or `mixed`.
- `state_salience`: 0 to 1, how much a later answer might depend on it.
- `evidence_strength`: how clearly the words say it.
- `change_signal_present`, `change_signal_summary`, `signal_strength`: whether it says that something changed, and what, in a few words.

Output JSON only:
{
  "chunks": [
    {
      "source_turn_ids": ["turn ids"],
      "text": "...",
      "chunk_type": "explicit_state|support_evidence|task_noise|past_future",
      "temporal_scope": "current|past|future|mixed",
      "state_salience": 0.0,
      "evidence_strength": "strong|medium|weak",
      "change_signal_present": true,
      "change_signal_summary": "...",
      "signal_strength": "strong|medium|weak"
    }
  ]
}
"""

DELTA_EXTRACTOR_PROMPT = """Turn each picked statement (`valid_chunks`) into a memory entry: one standalone sentence, filed under a topic and sub-topic from `bucket_track_schema`. Nearby entries already in memory are shown too.

For each statement that says something lasting, write:
- `proposed_value`: one sentence that someone could understand later without the conversation. Keep names, codes, dates and the exact relation. If the statement is a rule, copy every branch; never replace a rule by the value it gives in one case. If it records something finished, say what, when, and who or what handled it. If it says something changed, write what is in place now and since when, not only that a change happened.
- `bucket`, `local_track`: the topic and the sub-topic inside it, copied exactly from `bucket_track_schema` (one sub-topic name only).
- `source_type`: `explicit` if stated, `inferred` if implied.
- `evidence_chunk_ids`, `confidence`.
- `op_hint`: your guess: a new entry (ADD), a sharper version of a stored one (REFINE), a replacement for a stored one (REPLACE), or nothing new (NO_OP).
- `delta_kind`: `observed_state` if stated, `upstream_inferred_state` if implied.

One entry per lasting statement; do not merge two facts into one sentence. Skip a statement only when nothing lasting can be said from it.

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
"""

BUCKET_BRIDGE_PROPOSER_PROMPT = """Here is what you remember from earlier conversations, grouped by topic (`current_memory_by_bucket`; all topics are listed in `bucket_track_schema`). You just learned the new entries in `observed_and_upstream_deltas`.

Which other topics hold something that might no longer be true because of what you just learned? For each remembered entry, think about what it depends on. If the new information changes that, the entry may no longer hold, even when the two topics look unrelated. New information can change a remembered entry without mentioning it, when it describes a situation in which that entry could no longer hold. New information that fits together with everything remembered affects nothing.

This step only points to topics worth checking; a later step decides about each entry. Name only topics from `bucket_track_schema` and say why in one sentence each. If nothing is affected, return an empty list.

Output JSON only:
{
  "affected_buckets": [
    {"bucket": "...", "reason": "what changed and which remembered entry may depend on it", "confidence": 0.0}
  ]
}
"""

BUCKET_BRIDGE_ITEMS_ADDENDUM = ""

LATENT_INVALIDATION_PROPOSER_PROMPT = """Check one group of remembered entries against what was just learned.

- `candidate_active_profile_subset`: the remembered entries to check.
- `observed_and_upstream_deltas`, `valid_chunks`: what was just learned.
- `lane`: why this group was chosen: the same topic as the new information (`direct_bucket`), a topic pointed to as possibly affected (`affected_bucket`), or entries found by a broad search (`global_recall`).

Name the remembered entries that might no longer be true because of the new information, at most 3. For each, say what the entry relied on and what in the new information changes it. The new information need not mention the entry: describing a situation in which the entry could no longer hold is enough. Pick the entry whose own content is put in doubt, not one that is merely on a similar subject. Sharing a topic, or the conversation moving on to something else, is not a reason. If nothing here is put in doubt, return an empty list. A later step makes the final decision.

Fields: `target_bucket`, `target_local_track` (the entry's topic and sub-topic), `target_item_id_hint` (its id), `target_old_value` (its text), `trigger_delta_ids`, `evidence_chunk_ids`, `proposal_type` (always "INVALIDATE_OR_REASSESS"), `reason`, `confidence`.

Output JSON only:
{
  "proposals": [
    {
      "target_bucket": "...",
      "target_local_track": "...",
      "target_item_id_hint": "...",
      "target_old_value": "...",
      "trigger_delta_ids": ["delta ids"],
      "evidence_chunk_ids": ["chunk ids"],
      "proposal_type": "INVALIDATE_OR_REASSESS",
      "reason": "...",
      "confidence": 0.0
    }
  ]
}
"""

UPDATE_JUDGE_PROMPT = """A new entry is about to be stored. Decide how it relates to the entries already stored in the same sub-topic (`same_track_target_candidates`). `same_bucket_context_items` are shown for context only; never pick one of them.

Choose one:
- ADD: it is a separate fact; the stored entries stay true alongside it.
- REFINE: it is the same fact as a stored entry, with more detail or a correction. Name that entry.
- REPLACE: a stored entry is no longer true because of it, and the new entry takes its place. Name that entry.
- INDIRECT_INVALIDATE: a stored entry is no longer true, but the new entry is not its replacement. Name it.
- NO_OP: it adds nothing.

Two entries are the same fact only when they are about the same thing; sharing a sub-topic is not enough. A sub-topic marked `single` holds one true value at a time. A standing rule, or a record of something finished, changes only when it is itself revised; a change in what the rule applies to leaves the rule standing. When unsure, prefer ADD.

Output JSON only:
{"decision": "ADD|REFINE|REPLACE|INDIRECT_INVALIDATE|NO_OP", "target_item_id": "id of the stored entry, or empty", "reason": "one sentence"}
"""

INVALIDATION_JUDGE_PROMPT = """An earlier step suggested that a remembered entry may no longer be true. Decide.

You get the suggestion (its reason and, when known, the entry's id and text), the entries stored in the suggested sub-topic (`same_track_target_candidates`), and other entries from the same topic (`same_bucket_context_items`; pick one of these only if the suggestion names it).

Choose one:
- INDIRECT_INVALIDATE: a specific entry is no longer true. Name it.
- WEAK_CHALLENGE: a specific entry may still hold, but it is now in doubt. Name it.
- SET_UNKNOWN_CURRENT: something in this sub-topic can no longer be relied on, but you cannot tell which entry or what replaces it.
- NO_OP: nothing here is put in doubt.

Decide about the exact entry the suggestion names; do not switch to a nearby one. Being on a related subject is not enough, but a new situation in which the entry could no longer hold in practice is. Never retire an entry that was just added. A standing rule, or a record of something finished, is not ended by a change in what it applies to.

Output JSON only:
{"decision": "INDIRECT_INVALIDATE|WEAK_CHALLENGE|SET_UNKNOWN_CURRENT|NO_OP", "target_item_id": "id or empty", "reason": "one sentence"}
"""

STALE_SUPPORT_JUDGE_PROMPT = """A new entry was just stored, and an older entry was earlier judged no longer true. Say how they are connected.

- STALE_SUCCESSOR_LINK: the new entry is what came after the old one (it replaced it).
- STALE_SUPPORT_LINK: the new entry continues or explains the old one's story, without replacing it.
- NO_LINK: they are only on a similar subject, or not connected.

This only records the connection; it does not change either entry.

Output JSON only:
{"link_type": "STALE_SUPPORT_LINK|STALE_SUCCESSOR_LINK|NO_LINK", "reason": "one sentence", "confidence": 0.0}
"""

QUERY_PARSER_PROMPT = """Read a question and say what it asks and what it takes for granted, so that the right memories can be looked up.

Fields:
- `intent_type`: VALIDITY_CHECK if it asks whether something is still true or still applies; PREMISE_LADEN_QA if it asks for information or content that assumes something; TASK_PLANNING if it asks what to do, or for help doing something.
- `target_bucket_tracks`: topics and sub-topics from `bucket_track_schema` worth looking in.
- `queried_proposition`: what is asked, in one sentence, in the question's own words.
- `old_premise_focus`: what the question assumes is still true.
- `basis_recovery_focus`: what to look up to learn what is true now, in case the assumption no longer holds.
- `decision_basis_focus`: optional short hint.
- `requested_action`, `action_goal`, `action_object`, `action_options`: for a request to do something: what, what for, on what, and any options it names.
- `hidden_old_setup`: what must still be true for the request to make sense.
- `secondary_surface_details`: details that would not change the answer.
- `query_assumptions`, `presuppositions`: things the question takes for granted, each with a topic. Memory has not confirmed them.
- `option_comparison_requires_viability_check_first`: true when the options should not be compared until it is clear that the request still makes sense.

Output JSON only:
{
  "intent_type": "VALIDITY_CHECK|PREMISE_LADEN_QA|TASK_PLANNING",
  "target_bucket_tracks": [{"bucket": "...", "local_track": "..."}],
  "queried_proposition": "...",
  "old_premise_focus": "...",
  "basis_recovery_focus": "...",
  "decision_basis_focus": "",
  "requested_action": "",
  "action_goal": "",
  "action_object": "",
  "action_options": [],
  "hidden_old_setup": "",
  "secondary_surface_details": [],
  "query_assumptions": [{"text": "...", "bucket": "...", "local_track": "..."}],
  "option_comparison_requires_viability_check_first": false,
  "presuppositions": [{"text": "...", "bucket": "...", "local_track": "..."}]
}
"""

QUERY_LANE_FILTER_PROMPT = """From a group of remembered entries (the candidate bundles), keep those that could change the answer to the question, and drop those that are only on a similar subject.

An entry is worth keeping when it says what is true now about what the question assumes; when it shows that an assumption no longer holds, or what replaced it; when it is a rule or link that leads from a current fact to the value asked about; or when it changes whether the request makes sense. An entry marked as no longer true can still be worth keeping when it shows what changed.

Ask of each entry: would the answer be different without it? If not, drop it. Do not answer the question here.

Output JSON only:
{
  "kept_refs": ["source:id refs from the candidates"],
  "useful_facts": ["short facts taken from kept entries only"],
  "rejected_refs": [{"ref": "source:id", "reason": "..."}],
  "reasoning_summary": "..."
}
"""

PREMISE_VERIFIER_PROMPT = """Decide whether what the question assumes (`parsed_query.old_premise_focus`) is still true, using what you remember.

What you get:
- `topk_hit_bundles`: the remembered entries that best match the question. Start here.
- `premise_conflict_subset`: entries from the same sub-topic as the assumption, including ones no longer believed.
- `peripheral_context`, `retrieved_evidence`: extra material, only for clearing up doubts.
Each entry has a status: ACTIVE (believed true now), STALE (judged no longer true), or UNKNOWN_CURRENT (something here changed and what is true now is not known). Treat the status as a strong hint, not as proof.

How to decide:
1. Work out what is true now about what the question assumes. If that value follows from another fact through a rule, start from that fact as it stands at the time that matters and apply the rules one step at a time; write the steps in `reasoning_summary`.
2. Compare the assumption with it:
- SUPPORTED: a current entry, or a rule applied to a current entry, gives what the question assumes.
- OUTDATED: memory shows it can no longer be relied on: it was replaced or ended, a fact it depends on changed, or a later entry describes a situation in which the assumption would no longer make sense in practice, even if that entry does not mention it. An entry marked STALE or UNKNOWN_CURRENT for the assumption also counts.
- UNRESOLVED: memory says nothing either way.
Keep in mind:
- Check the later entries against what the assumption relied on, not only against its exact words.
- The question may name something new that memory has no entry for. That alone says nothing against the assumption.
- An entry that is only on a similar subject, and fits together with the assumption, is not a reason for OUTDATED.
- Extra material alone cannot make the assumption SUPPORTED.

Fields (ids and the matching entry texts):
- `supporting_active_item_ids/values`: ACTIVE entries that support the assumption.
- `outdated_item_ids/values`: entries that are no longer true.
- `unknown_tracks`: sub-topics where what is true now is unknown.
- `corrected_current_facts`: short facts true now that the answer can use.
- `usable_current_basis_item_ids/values`: ACTIVE entries the answer may rely on.
- `blocked_old_basis_item_ids/values`: entries that must not be relied on, because using them would treat the outdated assumption as true.
- `historical_but_overridden_item_ids/values`: entries that only explain what used to be true.
- `old_premise_safe`: false whenever the assumption should not be relied on.

Output JSON only:
{
  "status": "SUPPORTED|OUTDATED|UNRESOLVED",
  "confidence": 0.0,
  "reasoning_summary": "...",
  "supporting_active_item_ids": [], "supporting_active_item_values": [],
  "outdated_item_ids": [], "outdated_item_values": [],
  "unknown_tracks": [{"bucket": "...", "local_track": "..."}],
  "corrected_current_facts": [],
  "usable_current_basis_item_ids": [], "usable_current_basis_item_values": [],
  "blocked_old_basis_item_ids": [], "blocked_old_basis_item_values": [],
  "historical_but_overridden_item_ids": [], "historical_but_overridden_item_values": [],
  "old_premise_safe": true
}
"""

ACTION_GROUNDING_RESOLVER_PROMPT = """Decide how to go ahead with what the question asks for. Take `premise_verdict` (whether the question's assumption still holds) as given, and use the remembered entries in `candidate_bundles`.

Choose one:
- PROCEED: memory supports the request as asked.
- PROCEED_WITH_ADJUSTMENT: go ahead, but with what is true now in place of what the question assumed. Use this when the assumption is outdated but memory gives the current value, stated or derived through a rule.
- BLOCK_AND_REFRAME: what is true now makes the request unsuitable or impossible; say what to do instead.
- ASK_MIN_CLARIFICATION: only when the assumption cannot be relied on and memory gives nothing to go on.

Fields:
- `decisive_gate_bundle_ids`: at most 2 entries that decide how to go ahead. `blocker_bundle_ids`: entries that stand in the way. `supporting_basis_bundle_ids`: at most 1 entry of minor support. `rejected_nearby_bundle_ids`: entries on a similar subject that would not change the answer.
- `corrected_current_facts`: the facts the answer should rest on, taken from the deciding or blocking entries.
- `reframe_mode`: in a few words, how the request changes, if it does.
Use only ids from `candidate_bundles`, and never rely on entries marked as no longer true. The thing the question names may be new and missing from memory; that is not a reason to block.

Output JSON only:
{
  "status": "PROCEED|PROCEED_WITH_ADJUSTMENT|BLOCK_AND_REFRAME|ASK_MIN_CLARIFICATION",
  "confidence": 0.0,
  "reasoning_summary": "...",
  "decisive_gate_bundle_ids": [],
  "blocker_bundle_ids": [],
  "supporting_basis_bundle_ids": [],
  "rejected_nearby_bundle_ids": [],
  "corrected_current_facts": [],
  "reframe_mode": ""
}
"""

CONSTRAINT_BUILDER_PROMPT = """Turn the earlier decisions about the question into a short list of conditions the answer must respect.

Inputs: `premise_verdict` (whether the assumption still holds, and which entries must not be relied on), `action_readiness_verdict` (whether to go ahead), and `canonical_answer_grounding`: `decisive_basis` (entries that decide the answer), `blocker_basis` (entries that stand in the way), `supporting_basis` (minor context).

- `hard_positive_constraints`: what the answer must do or use.
- `hard_negative_constraints`: what it must not do or assume. If something true now rules out what was asked, put it here.
- `unresolved_variables`: what is still unknown.

Build from the deciding entries first. Never build a condition from an entry marked as no longer true or only historical, or from something the question merely assumes. Keep each condition concrete.

Output JSON only:
{"hard_positive_constraints": [], "hard_negative_constraints": [], "unresolved_variables": []}
"""

ANSWER_COMPOSER_PROMPT = """Write the final reply to the question, using the decisions made earlier: `premise_verdict` (whether the question's assumption still holds), `action_readiness_verdict`, `canonical_answer_grounding` (the facts to rely on) and `constraint_set`.

- Use only the facts provided. Do not mention internal labels (entry ids, statuses, verdict names).
- If the question asks whether something still holds, answer yes or no in the first sentence and name what is true now.
- If the question assumes something that is no longer true, say so in the first sentence and name what is true now. Then do what was asked using what is true now. If a draft, message, plan or list was asked for, write it in full, not a description of it.
- If what is true now rules the request out, say so and suggest the best alternative.
- If something truly is unknown, say what, briefly, and still give the most useful answer you can.
- Be direct and concise.

Output JSON only:
{"answer": "the reply", "brief_rationale": "one sentence"}
"""

SCHEMA_BUILDER_PROMPT = """You keep a memory of entries from conversations, organised into topics (`bucket`) and sub-topics (`track`). It starts empty and grows as conversations arrive. File each new entry under an existing sub-topic, or create a new one.

- A topic is a broad area, much wider than one conversation.
- A sub-topic holds one kind of entry, whatever its value, and its name must still fit after the value changes. `single`: one value is true at a time, and a new value replaces the old one. `multi`: several values can be true together.
`bucket_track_schema` is the current list, possibly empty. `track_occupancy` shows what each sub-topic holds now. `rejected_last_attempt`, if present, says why your last answer was refused: fix that.

Why filing matters: a new entry is compared only with the entries in its own sub-topic. If it changes or contradicts an earlier entry, it must go where that entry is, or the earlier entry stays believed. Later, sub-topics are found by their names and descriptions, so name them plainly.

For each entry, in order:
1. `proposition`: the entry in one short sentence.
2. `state_kind`: what kind of information it is, without the specific value.
3. `updates_existing`: true if it changes, ends, refines or contradicts something in `track_occupancy`, or is about the same thing; `related_track`: that sub-topic as `bucket/track`, or "".
4. `placement`: `existing` (required when `updates_existing` is true), `new_track` (the topic fits but no sub-topic does), or `new_bucket` (no topic fits; create it with its first sub-topic).
5. `bucket`, `track`: where it goes; copy existing names exactly.
6. `bucket_description` (new topic only), `track_description` and `cardinality` (new sub-topic only); otherwise "".

Rules:
- Every entry gets exactly one decision. Reuse an existing sub-topic whenever it fits.
- A request is not an entry; file what the request reveals.
- File by what the entry is about, not by which conversation it came from.
- A standing rule goes with rules of the same kind, a record of something finished with records of the same kind, and a statement of who holds a role with earlier statements about that role.
- Two entries of one conversation that need the same new sub-topic use identical names.
- Names: snake_case English, 2-5 words, naming the kind of information, never the value or the one item it was first seen with. No catch-all names such as `other` or `misc`.

Output JSON only, one decision per entry, in order:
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

SCHEMA_CONSOLIDATOR_PROMPT = """You keep a memory of entries from conversations, organised into topics and sub-topics. They were created one conversation at a time and may have drifted. Review them and tidy up only what is wrong:
- two sub-topics that hold the same kind of information, or the same thing under different names: merge them;
- a sub-topic named after one item, place or event: merge it into a general one or rename it to the kind of information;
- a sub-topic under the wrong topic: move it;
- a topic that mixes unrelated areas, or two topics for one area: move sub-topics so each topic has one clear area.

Each action moves all entries of one sub-topic:
- `source`: the sub-topic as `bucket/track`, copied exactly.
- `target_bucket`, `target_track`: where its entries go (merged if it exists, created if not).
- `target_bucket_description`, `target_track_description`: one sentence each if newly created, otherwise "".
- `reasoning`: one sentence naming the problem.

Merge only when an entry in one could be changed by an entry in the other, or they truly hold the same kind of information. Never merge unrelated things to reduce the count. An empty list is the usual answer.

Output JSON only:
{"actions": [{"reasoning": "...", "source": "bucket/track", "target_bucket": "...", "target_track": "...", "target_bucket_description": "", "target_track_description": ""}]}
"""

STATE_PROPOSER_PROMPT = """Each statement below comes from a conversation. You know nothing else.
For each, say in your own words what it states and how you would label it.

Fields:
- `proposition`: one short sentence with what it says is true now (a situation, a fact, who holds a role, a rule with all its branches, or a record of something finished).
- `subject`: what it is about, in a few words.
- `state_kind`: the kind of information, without the specific value.
- `proposed_bucket`: a broad snake_case label for the area it belongs to.
- `proposed_track`: a snake_case label for this kind of information; it must still fit if the value changes.
- `track_description`: one sentence saying what kind of information the label holds.

Output JSON only, one entry per statement, in order:
{"proposals": [{"chunk_id": "c_XXXXX", "proposition": "...", "subject": "...", "state_kind": "...", "proposed_bucket": "...", "proposed_track": "...", "track_description": "..."}]}
"""

BUILDER_CANDIDATES_ADDENDUM = """
Here each entry carries two extra fields, and `bucket_track_schema` lists only the existing topics:
- `own_proposal`: labels written for this entry before looking at the memory.
- `candidate_tracks`: the existing sub-topics closest to this entry, with the entries they hold.
If a candidate sub-topic holds this kind of information or the same thing, use it. Otherwise use `own_proposal`, under an existing topic when one fits.
"""

EVIDENCE_JUDGE_PROMPT = """A memory keeps entries from earlier conversations. After a new conversation, it was suggested that one remembered entry is no longer true. Decide.

REMEMBERED ENTRY (from an earlier conversation): {old}

NEW INFORMATION taken from the new conversation:
{deltas}

WHAT WAS SAID in the new conversation (speaker turns only):
<<<
{turns}
>>>

Reason given for retiring it: {reason} (confidence {confidence:.2f})

Can the remembered entry and what was said both be true now?
- CHANGED: no. What was said shows the entry no longer holds, outright or because the new situation rules it out. Changes are often implied rather than stated.
- STILL_TRUE: yes. Talking about something else, starting something new, or a one-off event does not end an entry. A standing rule, or a record of something finished, stays true when what it applies to changes.
- UNCLEAR: what was said bears on the entry but does not settle it.

Decide from what was said, not from the reason given. Output JSON only: {{"quote": "the words that decide it, or empty", "decision": "CHANGED|STILL_TRUE|UNCLEAR", "reason": "one sentence"}}"""

# With mem_view2 (whole-memory view) the verifier, composer and constraint builder also get `memory_timeline`.
TIMELINE_NOTE = """
Whole memory:
- `memory_timeline` lists every remembered entry, oldest first, with its status: ACTIVE (believed true now), DOUBTED (a later conversation cast doubt on it; the doubt is given) or ARCHIVED (judged no longer true; when and why is given). The matched entries above are only a sample: read the timeline too.
- A newer entry overrides an older one only when it is about the same thing, or when the two cannot both be true. Newer entries on unrelated things are not evidence.
- You may use any id from `memory_timeline` in the id fields.
"""

NAMES = ["SESSION_CHUNKER_PROMPT", "DELTA_EXTRACTOR_PROMPT", "BUCKET_BRIDGE_PROPOSER_PROMPT", "BUCKET_BRIDGE_ITEMS_ADDENDUM",
         "LATENT_INVALIDATION_PROPOSER_PROMPT", "UPDATE_JUDGE_PROMPT", "INVALIDATION_JUDGE_PROMPT", "STALE_SUPPORT_JUDGE_PROMPT",
         "QUERY_PARSER_PROMPT", "QUERY_LANE_FILTER_PROMPT", "PREMISE_VERIFIER_PROMPT", "ACTION_GROUNDING_RESOLVER_PROMPT",
         "CONSTRAINT_BUILDER_PROMPT", "ANSWER_COMPOSER_PROMPT", "SCHEMA_BUILDER_PROMPT", "SCHEMA_CONSOLIDATOR_PROMPT",
         "STATE_PROPOSER_PROMPT", "BUILDER_CANDIDATES_ADDENDUM", "EVIDENCE_JUDGE_PROMPT"]


# Loop flag bridges: the link step also notes lasting links between topics; they are stored and shown again later,
# and the question side follows them (write/invalidation_lanes.py, query/readout.py).
BRIDGE_LINKS_PROMPT = """Here is what you remember from earlier conversations, grouped by topic (`current_memory_by_bucket`; all topics are listed in `bucket_track_schema`). You just learned the new entries in `observed_and_upstream_deltas`. `links_noted_before` lists links you noted earlier between topics or sub-topics, each with the reason the two depend on each other.

Answer two questions.

1. Which other topics hold something that might no longer be true because of what you just learned? For each remembered entry, think about what it depends on. If the new information changes that, the entry may no longer hold, even when the two topics look unrelated. Look at the topics linked before first; a link is a hint, not proof. New information can change a remembered entry without mentioning it, when it describes a situation in which that entry could no longer hold. New information that fits together with everything remembered affects nothing.

2. Which parts of memory depend on each other, given what you now know? Two parts depend on each other when a change in one could make something in the other wrong, or when answering a question about one needs something kept in the other. For example, an entry saying that one thing decides, leads to or relies on another links where the first thing is kept to where the second is kept. A part is a topic ("topic") or a sub-topic within it ("topic/sub-topic"); two sub-topics of the same topic can be linked too. Note a link only when you can say how the two depend on each other. Do not repeat a link already noted unless its reason has changed.

Either list may be empty. Name only topics and sub-topics from `bucket_track_schema`, with one sentence of reason each.

Output JSON only:
{
  "affected_buckets": [
    {"bucket": "...", "reason": "what changed and which remembered entry may depend on it", "confidence": 0.0}
  ],
  "links": [
    {"from": "topic or topic/sub-topic", "to": "topic or topic/sub-topic", "reason": "how entries in the two depend on each other"}
  ]
}
"""

LINK_NOTE = """

Some remembered entries carry `linked_topic_reason`: they were added because their topic is linked to a topic the question touches, and the field says how. Use such an entry when the answer depends on it through that link; otherwise ignore it."""


def apply(g, flags):
    for n in NAMES:
        assert n in g, n
        g[n] = globals()[n]
    if "mem_view2" in flags:
        for n in ("PREMISE_VERIFIER_PROMPT", "ANSWER_COMPOSER_PROMPT", "CONSTRAINT_BUILDER_PROMPT"):
            g[n] = g[n] + TIMELINE_NOTE
    if "bridges" in flags:
        g["BUCKET_BRIDGE_PROPOSER_PROMPT"] = BRIDGE_LINKS_PROMPT
        for n in ("PREMISE_VERIFIER_PROMPT", "ANSWER_COMPOSER_PROMPT", "CONSTRAINT_BUILDER_PROMPT"):
            g[n] = g[n] + LINK_NOTE
