Design an independent dependency chain
Stay in the changing-project-responsibilities domain, but use a different organizational situation.
For example, change the owner of a project's security review, with downstream effects on approval responsibility, deployment readiness, and escalation.
Define the old and new values of every belief and the explicit policy supporting each dependency.
Output: one dependency graph, ideally 2–4 edges.



Generate a short chronological conversation
Aim for approximately 6–10 short observations, covering the policies, old role and responsibilities, a concrete example of the previous workflow, and one new observation establishing the role change.
Only the upstream state change should be stated in M_new. The downstream consequences should be inferred.
Output: an evidence-only history.



Construct the gold answers and probes
Independently derive the correct dependent states at each depth. Include SR, PR, and operational IPA queries, plus a retained historical fact or unknown-state control.
Output: STALE-format evaluation records and private gold annotations.



Perform one blind logical review
In a separate Project chat, provide the evidence-only history and probes first, withholding gold. Have the reviewer derive the answers and flag unsupported edges.
Then compare its conclusions against the gold. Reject a scenario if its central dependency is merely plausible.
Output: ACCEPT, REVISE, or REJECT.



Run automatic validation
Reuse the existing Python checks for JSON fields, timestamps, session indices, graph depth, answer leakage, and evidence removal.
Do not create a new validator from scratch for every scenario.
Output: a passing validation report.



Run the Gemini baseline
Start with the evidence-only scenario. Run three depth-4 probes, or all 12 depth-grid probes if the scenario has four edges.
Keep trimming off and use the same Gemini model and prompt-building procedure as Meridian.
Output: model responses to score against gold.



Record results and freeze the sample
Score state correctness and action correctness separately. Log whether errors arose from stale-premise acceptance, missing evidence, unsupported inference, or incomplete action fulfillment.
Once the sample is valid, don't keep redesigning it to induce a model failure.
Output: one scenario-level result for subsequent analysis.