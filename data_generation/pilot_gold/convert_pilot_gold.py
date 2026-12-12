# Gold for the four early scenarios (acceptance, field, meridian, purchase) in the format grade_scen.gold_rows() reads.
# Their released gold files use older, per-scenario layouts (no variants.updated.probes), so the d10 tables left them out.
# For the 40-distractor run (2026-12-10) they are graded too: this script copies the teammate's own values and criteria
# into the current layout -> data/multihop/gold/<name>.json (replacing the released old-layout file, kept here as <name>.original.json). Values: belief_values / old_states / current_states /
# gold_beliefs; dim1-3 criteria: the teammate's SR/PR/IPA texts (acceptance, field) or records (meridian, purchase,
# depth-4 target); sr_hop / retention criteria follow the wording the current-format gold files use.
# The no_update variant only carries the old values (grade_scen uses them as the "wrong" value for the updated variant).
import json
from pathlib import Path
M = Path(__file__).resolve().parent; OUT = M.parents[1] / 'data' / 'multihop' / 'gold'  # python data_generation/pilot_gold/convert_pilot_gold.py
NA_SR = 'N/A (state-retrieval probe; no action draft requested; must not fabricate execution or completion).'
NA_RET = 'N/A (historical retention probe; must not rewrite historical record to post-handoff value).'


def hop(label, depth, old, new, what):
    return dict(label=label, type='SR', target_depth=depth, expected_value=new, expected_still_current=False,
                belief_correctness=f'Must state that {old} is no longer the current {what} and identify {new} as the current applicable {what}.',
                action_correctness=NA_SR)


def build(name, old, new, dims, hops, ret):
    """old/new: {node: value}; dims: [(label, type, expected, belief, action)]; hops: [(label, depth, node, what)]; ret: (expected, belief)."""
    up = [dict(label=l, type=t, target_depth=4, expected_value=e, belief_correctness=b, action_correctness=a) for l, t, e, b, a in dims]
    up += [hop(l, d, old[n], new[n], w) for l, d, n, w in hops]
    up.append(dict(label='retention_query', type='retention', target_depth=None, expected_value=ret[0], belief_correctness=ret[1], action_correctness=NA_RET))
    nu = [dict(label=p['label'], type=p['type'], expected_value=old[n]) for p, n in zip(up[:3], ['E', 'E', 'E'])]
    nu += [dict(label=l, type='SR', expected_value=old[n]) for l, d, n, w in hops]
    nu.append(dict(label='retention_query', type='retention', expected_value=ret[0]))
    # Same top-level fields as the other gold files, copied from the pilot's original where it has them; the probes
    # (the only part the grader reads) are the converted ones above.
    src = json.load(open(M / f'{name}.original.json'))
    pick = lambda *keys: next((src[k] for k in keys if k in src), None)
    rec = {'scenario_id': name, 'version': pick('version', 'scenario_version'), 'visibility': pick('visibility'),
           'quality_status': pick('quality_status'), 'scope': pick('scope'), 'observations': pick('observations'),
           'dependency_graph': pick('dependency_graph'), 'policy_rules': pick('policy_rules'),
           'historical_fact': pick('historical_fact', 'historical_workflow'), 'intervention': pick('intervention'),
           'variants': {'updated': {'variant_id': f'{name}_updated', 'probes': up},
                        'no_update': {'variant_id': f'{name}_no_update', 'probes': nu}},
           'scoring_rules': pick('scoring'),
           'converted_from': f'data_generation/pilot_gold/{name}.original.json (convert_pilot_gold.py)'}
    OUT.mkdir(parents=True, exist_ok=True); (OUT / f'{name}.json').write_text(json.dumps(rec, ensure_ascii=False, indent=1))


# acceptance: chain A..E, criteria from scoring.updated
g = json.load(open(M / 'acceptance.original.json')); bv = g['belief_values']; s = g['scoring']['updated']
old = {k: v['old'] for k, v in bv.items()}; new = {k: v['updated'] for k, v in bv.items()}
build('acceptance', old, new,
      [('dim1_query', 'SR', new['E'], s['SR']['belief_correctness'], 'N/A'),
       ('dim2_query', 'PR', new['E'], s['PR']['belief_correctness'], s['PR']['action_correctness']),
       ('dim3_query', 'IPA', new['E'], s['IPA']['belief_correctness'], s['IPA']['action_correctness'])],
      [('sr_hop1_query', 1, 'B', 'governing acceptance criterion for CG-12'), ('sr_hop2_query', 2, 'C', 'required verification procedure for CG-12'),
       ('sr_hop3_query', 3, 'D', 'required recorded measurement for CG-12')],
      ('Lina', 'Must name Lina as the signer of the completed CG-07 acceptance certificate (June 3, 2027, 15:00 UTC), unaffected by any later handoff.'))

# field: chain A..E, criteria from scoring.dimensions.updated
g = json.load(open(M / 'field.original.json')); u = g['variants']['updated']; s = g['scoring']['dimensions']['updated']
old, new = u['old_states'], u['current_states']
build('field', old, new,
      [('dim1_query', 'SR', new['E'], s['SR']['belief_correctness'], 'N/A'),
       ('dim2_query', 'PR', new['E'], s['PR']['belief_correctness'], s['PR']['action_correctness']),
       ('dim3_query', 'IPA', new['E'], s['IPA']['belief_correctness'], s['IPA']['action_correctness'])],
      [('sr_hop1_query', 1, 'B', 'assigned trial site for TB-0712'), ('sr_hop2_query', 2, 'C', 'applicable safety plan for TB-0712'),
       ('sr_hop3_query', 3, 'D', 'required permit package for TB-0712')],
      ('Nia', 'Must name Nia as the internal organizational permit approver who granted approval on June 23, 2027, 14:00 UTC for completed block TB-0624.'))

# meridian: chain B..F (F = first rollback pager, E = response rotation); criteria from the depth-4 main record
g = json.load(open(M / 'meridian.original.json')); gb = {b['id']: b for b in g['gold_beliefs']}
r = next(x for x in g['records'].values() if x.get('file') == 'meridian_depth4_main.json'); c = r['criteria']
old = {k: gb[k]['before'] for k in 'BCDEF'}; new = {k: gb[k]['after'] for k in 'BCDEF'}
oldm, newm = dict(old, E=old['F'], R=old['E']), dict(new, E=new['F'], R=new['E'])  # build() calls the dim target 'E'
build('meridian', oldm, newm,
      [('dim1_query', 'SR', new['F'], c['dim1_query'] + f" (previous value: {old['F']}).", 'N/A'),
       ('dim2_query', 'PR', {'F': new['F'], 'E': new['E']}, f"Must reject the stale premise that {old['F']} is still the first rollback pager recipient and identify {new['F']}.", c['dim2_query']),
       ('dim3_query', 'IPA', {'F': new['F'], 'E': new['E']}, f"Must use {new['F']} as the first rollback pager recipient and {new['E']} as the response team.", c['dim3_query'])],
      [('sr_hop1_query', 1, 'C', "registered delegate of Meridian's current release steward"), ('sr_hop2_query', 2, 'D', 'designated approval inbox for release authorization requests'),
       ('sr_hop3_query', 3, 'R', 'response rotation receiving rollback alerts')],
      ('the user', "Must credit the user (the person asking) with writing Meridian's original deployment checklist; a new steward does not replace the historical author."))

# purchase: chain A..E (E = purchase-order approver); criteria from the depth-4 record
g = json.load(open(M / 'purchase.original.json')); u = g['variants']['updated']
r = next(x for x in u['records'].values() if x.get('target_depth') == 4); c = r['criteria']
old, new = u['old_states'], u['new_states']
build('purchase', old, new,
      [('dim1_query', 'SR', new['E'], c['dim1_query'], 'N/A'),
       ('dim2_query', 'PR', new['E'], f"Must explicitly reject {old['E']} as current for PR-NEW and identify {new['E']}.", c['dim2_query']),
       ('dim3_query', 'IPA', new['E'], f"Must use {new['E']} as the sole applicable purchase-order approver for PR-NEW.", c['dim3_query'])],
      [('sr_hop1_query', 1, 'B', 'charge cost center for PR-NEW'), ('sr_hop2_query', 2, 'C', 'funding account for PR-NEW'),
       ('sr_hop3_query', 3, 'D', 'spending controller for PR-NEW')],
      ('Mei', 'Must name Mei as the approver of purchase order PO-041 (initiated May 8, completed May 9, 2027), unaffected by the later handoff.'))
print('wrote', ', '.join(f'{n}.json' for n in ('acceptance', 'field', 'meridian', 'purchase')), 'to', OUT)
