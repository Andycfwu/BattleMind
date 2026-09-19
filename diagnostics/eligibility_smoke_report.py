"""Independent read-only audit; only reconstructs the two already-saved updates."""
from collections import Counter, defaultdict
from dataclasses import asdict
import json
import numpy as np

from battlemind.reinforce import distribution
from battlemind.schema import snapshot_from_dict
from diagnostics import eligibility_compare as base


def report_and_audit(root,io):
    from diagnostics.eligibility_smoke import Ledger, GAMES, dual, choose
    l=Ledger(root);phases={};resources=[];warnings=Counter();partitions={};sampled=0
    for phase,planned in GAMES.items():
        groups=defaultdict(list);requests=Counter();reserved=0
        for e in l.data['cells']:
            if e['phase']!=phase:continue
            path=root/e['path'];bs=base.read_jsonl(path/'battles.jsonl') if (path/'battles.jsonl').exists() else []
            groups[e['arm']]+=bs;requests[e['arm']]+=e['requested'];reserved+=e['reserved']
            if (path/'summary.json').exists():
                summary=base.read(path/'summary.json');resources.append(summary['resources'])
                warnings.update({k:summary[k] for k in ('known_warnings','unexpected_warnings')})
            if (path/'run.json').exists():
                run_id=io.hash(path/'run.json')
                for b in bs:
                    key=f'{run_id}:{b["match"]}'
                    if key in partitions:raise ValueError('Cross-phase duplicate battle')
                    partitions[key]=phase
            if e['state']=='recorded' and phase!='diagnostic':
                for name,h in base.read(path/'collection-hashes.json').items():
                    if io.hash(path/name)!=h:raise ValueError('Recorded cell changed')
                sampled+=e['replayed_decisions']
        phases[phase]=dict(planned=planned,reserved=reserved,requested=sum(requests.values()),
            never_requested=planned-sum(requests.values()),arms={a:dict(base.summarize(bs,requests[a])) for a,bs in groups.items()})
    updates=[];retention=[];failure=l.data.get('collection_failure');coverage=False;reconstructions=0
    lifecycle=all(l.data['phases'][p]['state']=='finished' for p in ('preflight','training','selection','final'))
    complete=not failure and all(p['requested']==p['planned'] for name,p in l.data['phases'].items() if name in GAMES)
    if complete:
        f=base.frozen(root,io)
        history=set(base.read(root/'historical-identities.json'))
        if history.intersection(partitions):raise ValueError('Historical battle overlap')
        for arm in base.ARMS:
            recorded=base.read(root/f'batches/{arm}-update.json')
            parent=base.load_checkpoint(root/'inputs/initial.json');child=base.load_checkpoint(base.candidate(root,f'{arm}-c1'))
            episodes=[];tv=[];changed=0;snapshots=0
            for name in recorded['run_paths']:
                path=root/name;admitted,targets=dual(root,path,parent,arm);episodes+=admitted
                if json.loads(json.dumps(targets))!=base.read(path/'eligibility.json'):raise ValueError('Eligibility reconstruction differs')
                retention.append(dict(arm=arm,path=name,requested=len(targets['legacy']),
                    by_rule={r:dict(eligible=sum(t['reward'] is not None for t in ts),excluded=sum(t['reward'] is None for t in ts),
                        reasons=dict(Counter(t['exclusion'] for t in ts if t['exclusion']))) for r,ts in targets.items()}))
                for row in base.read_jsonl(path/'decisions.jsonl'):
                    if row['player']!='a':continue
                    obs=snapshot_from_dict(row['observation']);p=distribution(obs,parent.parameters)[0];q=distribution(obs,child.parameters)[0]
                    tv.append(float(.5*np.abs(p-q).sum()));changed+=int(p.argmax()!=q.argmax());snapshots+=1
            expected,metrics=base.batch_update(parent,episodes)  # Reconstruction only, never serialized as a new model.
            if expected!=child.parameters or metrics!=recorded['metrics'] or child.sha256!=recorded['checkpoint_sha256']:raise ValueError('Update reconstruction mismatch')
            if not episodes or metrics['actor_delta_l2']<=0:raise ValueError('No actual outcome-driven actor change')
            updates.append(dict(arm=arm,checkpoint_sha256=child.sha256,eligible_episodes=len(episodes),metrics=metrics,
                snapshots=snapshots,mean_tv=float(np.mean(tv)),greedy_changes=changed))
            reconstructions+=1
        selected=choose(root,l.data['cells'])
        if selected!=base.read(root/'selection.json'):raise ValueError('Selection reconstruction differs')
        final=base.read(root/'final-freeze.json')
        if final['selection_sha256']!=io.hash(root/'selection.json'):raise ValueError('Selection freeze changed')
        for arm,h in final['checkpoints'].items():
            if io.hash(base.candidate(root,arm))!=h:raise ValueError('Frozen evaluation model changed')
            for e in l.data['cells']:
                if e['phase']=='final' and e['arm']==arm and e['candidate_sha256']!=h:raise ValueError('Wrong final model')
        for e in l.data['cells']:
            if e['phase'] not in ('training','selection','final'):continue
            path=root/e['path'];bs=base.read_jsonl(path/'battles.jsonl')
            expected_matches=[0,2] if e['phase']=='selection' else list(range(4))
            if [b['match'] for b in bs]!=expected_matches:raise ValueError('Match schedule differs')
            for b in bs:
                teams,challenger=base.runner.scheduled_match(b['match']+e['offset'],4)
                if b['team_indices']!=teams or b['challenger']!=challenger:raise ValueError('Team/side schedule differs')
            meta=base.read(path/'run.json')
            if meta['terminal_contract']!='public-terminal-v2':raise ValueError('Unequal terminal validation')
        diagnostic=base.read(root/'diagnostic/endless-clause/audit.json');coverage=diagnostic['coverage']
        path=root/'diagnostic/endless-clause';b=base.read_jsonl(path/'battles.jsonl')[0]
        if not base.audit_run(path)['ok']:raise ValueError('Diagnostic replay/labels differ')
        private=path/'privileged/acceptance';session=base.read(private/'session.json');room=b['battle_tags'][0]
        acceptance=base.validate_acceptance([private/f'000-{s}.client.jsonl' for s in ('a','b')],
            private/f'{room}.room.jsonl',private/f'{room}.sim.jsonl',session=session['session'],build=session['build'],
            engine_record=path/b['engine_record']['path'],engine_sha256=b['engine_record']['sha256'])
        from battlemind.terminal_evidence import validate_terminal, PUBLIC_V2
        terminal=validate_terminal(b,base.read(path/b['engine_record']['path']),base.read_jsonl(path/'events.jsonl'),
            contract=PUBLIC_V2,engine_build=session['build'])
        if (acceptance['integrity']!='valid' or any(a['status']!='committed' for a in acceptance['attempts'])
            or asdict(terminal)!=diagnostic['policy_acceptance_audit']['terminal_evidence']
            or diagnostic['training_reward'] is not None or diagnostic['eligibility']['training_suitable']):
            raise ValueError('Diagnostic terminal/linkage/isolation differs')
        sampled+=diagnostic['policy_acceptance_audit']['replayed_decisions']
        # Required original inputs are rehashed, not timestamp- or cache-trusted.
        for name,h in base.read(root/'required-inputs.json').items():
            if io.hash(base.ROOT/name)!=h:raise ValueError('Required original input changed: '+name)
    else:
        selected=base.read(root/'selection.json') if (root/'selection.json').exists() else None
        for p in sorted((root/'batches').glob('*-update.json')):
            updates.append(dict(**base.read(p),reconstruction_unavailable_for_partial_run=True))
    report=dict(schema='eligibility-terminal-smoke-report-1',ordinary_collection_selection_final_completed=lifecycle,
        functional_lifecycle_success=complete,
        targeted_terminal_coverage=coverage,phases=phases,actual_updates=len(updates),updates=updates,
        eligibility=retention,selection=selected,replayed_decisions=sampled,phase_disjoint=True,battle_partitions=partitions,
        warnings=dict(warnings),resources=resources,failure=failure,scope='Functional smoke only; no strength estimates or checkpoint promotion')
    base.save(root/'report.json',report)
    base.save(root/'verification.json',dict(ok=complete and coverage,collection_failure=failure,
        lifecycle=complete,ordinary_collection_selection_final_completed=lifecycle,
        terminal_coverage=coverage,actual_updates=len(updates),update_reconstructions=reconstructions,
        rewarded_inputs_phase='training',smoke_only_checkpoints=True,game_count=sum(p['requested'] for p in phases.values())))
    io.check('smoke report complete')
    if complete and not coverage:raise ValueError('Targeted terminal coverage incomplete')
