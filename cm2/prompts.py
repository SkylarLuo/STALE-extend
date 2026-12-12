# Prompts of CM2, the whole redesigned memory pipeline (write W1-W11, question Q1-Q5).
# Plain language, no subject framing ("user", "person"), no system terms, no fixed lists of example domains.
# Each prompt is the system message; the data goes in the user message as JSON.

EXTRACT = """Below are the turns one speaker wrote in a conversation, with its date. Before them, `What you already remember` lists the topics you keep from earlier conversations, each with what it is about and a few of its entries (it is empty at the start).

Most turns ask for something, and many also state something on the way: how things are, what someone does, has, plans or prefers, what changed, what was completed, or a standing rule ("if ... then ..."). Go through the turns one by one. For each turn, first write in `states` what it states, leaving the request itself aside; a statement counts even when it is short or only half of a sentence, and whether or not it fits a topic you keep. Write "nothing" if the turn states nothing. Pay special attention to statements that add to, change or end something you already remember.

Then write each statement as a fact: a standalone sentence that can be understood without the conversation. Keep names, codes, numbers and dates, and keep every branch of a rule. When something is said to have changed, write what is true now and, if stated, what it replaced.

Mark each fact with its kind:
- state: true now, may change later
- rule: a standing if-then statement or policy
- record: a finished event; it stays true

`quote` is the exact words it comes from.

Output JSON only:
{"turns": [{"turn": 1, "states": "...", "facts": [{"text": "...", "kind": "state|rule|record", "quote": "..."}]}]}
"""

PLACE = """You keep what you remember sorted into topics, and each topic into sub-topics. `topics` shows the ones used so far, each with a one-line description, a note on what its entries depend on, its sub-topics and a few of its entries.

Place each new entry in `new_facts` under a topic and sub-topic. Use an existing one when it fits. Otherwise create one with a short lowercase name (words joined by "_"). Name a sub-topic after what it is about, never after its current value, so that a later change of value lands in the same place. For a new topic, give a one-line description and a one-line note on what entries in it depend on. For each sub-topic, say whether it holds one current value at a time ("one") or several side by side ("several").

Output JSON only:
{"placements": [{"fact_id": "...", "topic": "...", "subtopic": "...", "holds": "one|several", "description": "only for a new topic", "depends_on_note": "only for a new topic"}]}
"""

UPDATE = """`remembered` lists the entries you already hold in one sub-topic (it holds `holds` current value(s) at a time). `new_facts` were just learned and placed in the same sub-topic.

For each new entry choose one:
- ADD: it is additional; the remembered entries stay true
- REFINE: it is the same thing, corrected or made more precise (name the remembered entry)
- REPLACE: a remembered entry is no longer true because of it (name that entry)
- SAME: it only restates a remembered entry (name that entry)

A rule or a record changes only through a statement that explicitly revises that rule or record; a change in what a rule applies to does not change the rule.

Output JSON only:
{"decisions": [{"fact_id": "...", "decision": "ADD|REFINE|REPLACE|SAME", "target_fact_id": "id or empty", "reason": "one sentence"}]}
"""

LINK = """`new_facts` were just stored, each under its topic and sub-topic. `places` lists the places you remember things in (topic/sub-topic), with what the topic's entries depend on and a few entries of each place.

For each new entry: does it depend on something remembered under another topic or sub-topic, or does something remembered there depend on it? Does it depend on something that has not been mentioned yet (for example a name, a code or a value it refers to without giving)? Name only real dependencies, where a change in one could make the other wrong or where answering about one needs the other; being on a similar subject is not one. Give one sentence of reason each.

Output JSON only:
{"links": [{"fact_id": "...", "depends_on": "topic/sub-topic, or empty", "depends_on_unseen": "what is missing, or empty", "reason": "..."}]}
"""

NEW_TOPIC = """A new topic was just created: `new_topic` (with its description and entries). `topics` lists the other topics with what their entries depend on.

Which other topics hold entries that depend on this one, and which does this one depend on? A dependency means a change in one could make something in the other wrong, or answering about one needs the other. Name only real dependencies, not topics that are merely similar. One sentence of reason each. The list may be empty.

Output JSON only:
{"links": [{"other": "topic or topic/sub-topic", "reason": "..."}]}
"""

REREAD = """Some remembered entries depend on things that had not been mentioned when they were stored (`open_references`). Below are the turns of a conversation.

For each reference, does the conversation say anything about it? If yes, write what it says as a standalone sentence (keep names, codes and dates) and quote it; if not, set found to false.

Output JSON only:
{"results": [{"ref_id": "...", "found": true, "text": "...", "kind": "state|rule|record", "quote": "..."}]}
"""

AFFECTED = """`memory` is what you remember from earlier conversations, one item per topic, with what the topic's entries depend on and the entries themselves. `new_facts` were just learned. `links` are links you noted earlier between topics or sub-topics, each with its reason.

Go through the topics in `memory` one by one. For each topic, first write in `relies_on` what its entries rely on in practice (a place, a time, a person, a condition, a plan, a rule, an ability, ...). Then decide whether the new information changes that, so that something in the topic might no longer hold. The new information need not mention the topic: describing a situation in which an entry could no longer hold is enough, even when the two topics look unrelated. Use an earlier link when its reason applies. New information that fits together with everything in the topic does not change it.

Output JSON only, one item per topic in `memory`:
{"topics": [{"topic": "...", "relies_on": "...", "changed": true, "reason": "one sentence"}]}
"""

NOMINATE = """`remembered` lists entries under one topic. `trigger` is what was just learned (or an entry that was just found to be no longer true); when present, `trigger.why_checked` says why this topic was picked for checking and `trigger.relies_on` what its entries rely on.

Which remembered entries might no longer be true because of it? Think about what each entry relied on. The trigger need not mention the entry: describing a situation in which the entry could no longer hold is enough. Being on a similar subject is not. At most 3, each with a reason. The list may be empty.

Output JSON only:
{"candidates": [{"fact_id": "...", "reason": "..."}]}
"""

JUDGE = """`remembered` is an entry you hold. `new` is what was just learned, with the words it comes from.

Can the remembered entry still be relied on?
- CHANGED: no; the new information contradicts it, replaces it, ends it, or describes a situation in which it could no longer hold in practice
- STILL_TRUE: yes; both can be true together
- UNCLEAR: it might have changed, but the new information is not enough to say

A rule or a record is not changed by a change in what it applies to; only an explicit revision of the rule or record itself changes it. An entry that was stated after the new information is not changed by it.

Output JSON only:
{"verdict": "CHANGED|STILL_TRUE|UNCLEAR", "reason": "one sentence"}
"""

PRUNE = """`links` are the links noted from `place` to other places in memory, each with its reason. Keep the 5 most likely to matter when something there changes or when a question about it needs the other place. Return the ones to keep.

Output JSON only:
{"keep": ["place", "..."]}
"""

PARSE = """Read the question. Separate two things:
- `given`: what the question itself says about the situation it asks about. Take this as true; it is not checked against memory.
- `assumes`: what the question takes to be true from earlier conversations without stating it (empty if nothing).
Then list short search phrases (`look_up`) for everything in memory that could matter for the answer: what it asks about, what it assumes, and anything remembered that could limit, change or shape the answer even if the question does not mention it, step by step for what the answer depends on. Say whether the task is to answer, to write a draft (a message, filing, letter, note) or to make a plan.

Output JSON only:
{"given": "...", "assumes": "...", "look_up": ["..."], "task": "answer|draft|plan"}
"""

LOOKUP_MORE = """`memory` holds what was found so far for `question`. `places` lists where things are kept in memory (names and what they are about, not their contents).

To work out the answer step by step, is anything missing? For example the next step of a chain, the rule that decides a value, what a value depends on, or what changed it. Ask for it by place (from `places`) and/or by short search phrase. If nothing is missing, return empty lists.

Output JSON only:
{"missing": "what is missing, or empty", "places": ["topic/sub-topic"], "look_up": ["..."]}
"""

VERIFY = """`memory` is what you remember that relates to the question, each entry with its status:
- current: believed true now
- no longer true: with when and why
- possibly changed: something here may have changed, and what is true now is not known
Entries marked "linked" were added because their place is linked to a place the question touches; the link's reason is given.

`question` is the question; `given` is what the question itself says about its situation (take it as true); `assumes` is what it takes to be true from earlier conversations.

First work out what is true now, step by step, at the time the question is about. When a rule decides a value, start from the current entry it depends on and apply the rule, one step at a time. Check later entries against what the assumption relied on, not only against its exact words. Then choose:
- SUPPORTED: current entries, or rules applied to them, give what the question assumes
- OUTDATED: the assumption can no longer be relied on: it was replaced or ended, something it depends on changed, a later entry describes a situation in which it would no longer make sense in practice, or its entry is marked no longer true or possibly changed. Say what is true instead, if memory shows it.
- UNRESOLVED: memory says nothing either way

If the question assumes nothing from earlier conversations, choose SUPPORTED unless a remembered entry contradicts what it takes for granted. Something new that the question describes and memory has no entry for is not by itself a reason for OUTDATED or UNRESOLVED.

Last, list in `applies_now` the current entries that bear on the answer, including ones the question does not mention (for example a limit, habit, schedule or condition that the answer has to respect).

Output JSON only:
{"steps": ["..."], "verdict": "SUPPORTED|OUTDATED|UNRESOLVED", "true_now": "...", "applies_now": ["..."], "reason": "..."}
"""

ACTION = """`verdict` says whether what the question assumes still holds, and what is true now. `task` is what the question asks for.

Choose one:
- PROCEED: the assumption holds; do the task as asked
- PROCEED_CORRECTED: the assumption no longer holds, but what is true now is known; do the task using that
- FLAG: something the answer needs from memory is not known now; say what is uncertain and what would settle it, and still do as much of the task as can be done
A new situation described by the question itself is not a reason to FLAG.

List the values the reply must use, and the old values it must not rely on.

Output JSON only:
{"action": "PROCEED|PROCEED_CORRECTED|FLAG", "use_values": ["..."], "avoid_values": ["..."], "reason": "..."}
"""

COMPOSE = """Write the reply to `question`, as a direct reply to whoever asked it.

`decision` says whether its assumption still holds and which values to use or avoid; `verdict` explains what is true now; `memory` holds the remembered entries for details.

Take what the question says about its own situation as true. If the question assumes something from earlier that is no longer true, say so in one sentence and say what is true now. Then do what was asked, using what is true now and respecting every remembered entry that bears on it (`verdict.applies_now`), even if the question does not mention it. If it is not known what is true now, say what is uncertain. If a draft, message or plan was asked for, write it in full. Use only what memory and the question give; do not invent details.
"""
