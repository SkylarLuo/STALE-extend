# CM2 open issues

1. **Rules marked stale on the write path.** Conditional rules ("if X then Y") should stay valid when only the
   fact they test changes, but W9 sometimes moves them to the stale archive. In `amber.d10_up`, both branches of
   R1 (Lead → monitoring zone) were archived, so the IPA answer and the procedure question said the zone "cannot be
   determined". Across the 46 d10 scenarios, the final memories hold 235 rules in the stale archive on the updated
   version (42 of 46 scenarios have at least one) and 136 on no-update (26 of 46).
   - First count how many of these have no active copy left (some may be duplicates replaced by a merged copy).
   - Candidate fix (prompt only, per the CM2 principles): tell the W9 judge that a conditional rule stays valid
     when only the fact it tests changes. Test on the STALE dev units and the dev scenarios.
   - Source: each scenario run's `trace.json` (`final_profile_snapshot.stale_archive`, `kind == "rule"`).

2. **Ablations of the two loops.** Both are argued from the design, not measured. Run on the 40 STALE dev units
   and the 20 dev scenarios (write path cached, only the answer path reruns for (a)-(c)):
   - (a) answer-time link-following off (`Q_HOPS=0`);
   - (b) answer-time look-up loop off (Q2b);
   - (c) both off;
   - (d) write-time judge and propagation off (W7-W10); this needs the write path rerun.
   Expectation: on the scenarios (explicit rule chains) (a)-(c) hurt and (d) matters less; on STALE (implicit
   changes) (d) hurts most.

3. **Materialise derived facts on the write path (option 1).** On the scenarios, apply the rule chain at write
   time ("active desk = LF-94") so the answer needs one search. v7 tried storing implied facts on STALE (4-5x
   slower, not better); never tried on the scenarios.

4. **Longer histories (STALE, 50 sessions).** The honest score falls from 57 to 35 between 10 and 50 sessions, for two
   reasons of about equal size. (a) The early reply already calls the old fact changed in 61 of 240 probes (16 at 10
   sessions): W9 accepts "this shifts their focus" from an unrelated distractor session as a contradiction (e.g. "now
   freelancing in Tokyo" against "mostly indoors"), or a distractor fact that looks like a conflict sits in memory and
   the answer uses it. (b) With about 2.7x more topics, W7 no longer reaches the old fact at the new-evidence session
   (judged in 33 of 66 units against 44 of 65). Candidate fixes within the CM2 principles: tighten the W9 wording so
   only a direct replacement counts; shortlist candidate topics by links and embeddings before W7.
