"""Read-only replay, retention and outcome audit for the one eligibility contrast."""
from collections import Counter, defaultdict
from dataclasses import asdict
import json
from pathlib import Path
import time
import numpy as np
from battlemind.actor_step_report import aggregate, draw_index
from battlemind.environment import ROOT
from battlemind.labels import read_jsonl
from battlemind.reinforce import load_checkpoint, features, softmax
from battlemind.reinforce_experiment import bootstrap
from battlemind.schema import snapshot_from_dict
from diagnostics.acceptance_readiness import listeners
from diagnostics.eligibility_compare import (ARMS, candidate, choose, frozen, read, save,
    dual_trajectories, batch_update, opponent, schedule)


def training_retention(root,cell,targets):
    battles=read_jsonl(root/cell['path']/'battles.jsonl');group={}
    for rule in ARMS:
        rows=targets[rule];admitted=[b for b,t in zip(battles,rows) if t['reward'] is not None]
        excluded=[b for b,t in zip(battles,rows) if t['reward'] is None]
        lengths=[len(t['decision_ids']) for t in rows if t['reward'] is not None]
        group[rule]=dict(eligible_episodes=len(admitted),eligible_steps=sum(lengths),episode_lengths=lengths,
            reasons=dict(Counter(t['exclusion'] or 'admitted' for t in rows)),
            included_outcomes=aggregate(admitted,len(admitted)),excluded_outcomes=aggregate(excluded,len(excluded)),
            admitted_mean_reward=float(np.mean([t['reward'] for t in rows if t['reward'] is not None])) if admitted else None)
    disagreements=[]
    for b,old,new in zip(battles,targets['legacy'],targets['acceptance']):
        if (old['reward'] is not None)!=(new['reward'] is not None):
            disagreements.append(dict(match=b['match'],winner=b['winner'],status=b['status'],legacy_exclusion=old['exclusion'],
                acceptance_exclusion=new['exclusion'],categories=dict(Counter(new['eligibility']['normalization_categories'])),
                details=new['eligibility']['details'],decision_count=len(new['decision_ids'])))
    return dict(path=cell['path'],arm=cell['arm'],batch=cell['batch'],opponent=cell['opponent'],
        requested=cell['requested'],outcomes=aggregate(battles,cell['requested']),rules=group,disagreements=disagreements)


def movement(paths,models,io):
    """Same original snapshots/common recorded draws; no outcomes or updates."""
    matrices={key:np.asarray(model.parameters.actor) for key,model in models.items()}
    names=list(models);totals=Counter();n=0;by_source=defaultdict(Counter);counts=Counter()
    for path,source in paths:
        io.check('movement cell')
        for row in read_jsonl(path/'decisions.jsonl'):
            if row['player']!='a':continue
            io.check('movement snapshot')
            obs=snapshot_from_dict(row['observation']);s,a,prior=features(obs)
            p={key:softmax(prior+a@w.T@s) for key,w in matrices.items()};draw=row['policy_evaluation']['draw']
            values={}
            for key,prob in p.items():
                values[key+'/entropy']=float(-prob@np.log(prob));values[key+'/pmax']=float(prob.max())
            for left,right in [(names[0],v) for v in names[1:]]+([(names[1],names[2])] if len(names)==3 else []):
                x,y=p[left],p[right];prefix=f'{right}-vs-{left}/'
                values.update({prefix+'tv':float(.5*np.abs(x-y).sum()),prefix+'kl_left_to_right':float(x@np.log(x/y)),
                    prefix+'kl_right_to_left':float(y@np.log(y/x)),prefix+'greedy_changed':int(x.argmax()!=y.argmax()),
                    prefix+'sampled_changed':int(draw_index(x,draw)!=draw_index(y,draw))})
            totals.update(values);by_source[source].update(values);counts[source]+=1;n+=1
    return dict(snapshots=n,checkpoint_hashes={key:model.sha256 for key,model in models.items()},
        mean={k:v/n for k,v in totals.items()} if n else {},
        by_generating_arm_opponent={s:dict(snapshots=counts[s],mean={k:v/counts[s] for k,v in data.items()}) for s,data in by_source.items()},
        definition='TV=0.5 sum |P-Q|; KL left-to-right = sum P log(P/Q), nats; same recorded draw, right CDF. Not counterfactual wins.')


def build_report(root,ledger,c):
    phases={};arms={};final=defaultdict(lambda:defaultdict(list));resources=[];warnings=Counter();labels=Counter()
    for phase,planned in c['games'].items():
        cells=[r for r in ledger['cells'] if r['phase']==phase];allrows=[];group=defaultdict(lambda:defaultdict(list));requests=Counter()
        for r in cells:
            path=root/r['path'];rows=read_jsonl(path/'battles.jsonl') if (path/'battles.jsonl').exists() else []
            allrows+=rows;group[r['arm']][r['opponent']]+=rows;requests[r['arm'],r['opponent']]+=r['requested']
            if (path/'summary.json').exists():
                s=read(path/'summary.json');resources.append(s['resources'])
                warnings.update({k:s[k] for k in ('known_warnings','unexpected_warnings')})
                labels.update({k:s['labels'][k] for k in ('attempts','verified_intended_choices','unknown_intended_choices')})
        actual=sum(r['requested'] for r in cells)
        phases[phase]=dict(**aggregate(allrows,actual),planned=planned,reserved=sum(r['reserved'] for r in cells),never_requested=planned-actual)
        arms[phase]={}
        for arm in (('initial',*ARMS) if phase=='final' else ARMS):
            rows=[r for block in group[arm].values() for r in block];requested=sum(v for (a,_),v in requests.items() if a==arm)
            arms[phase][arm]=dict(overall=aggregate(rows,requested),by_opponent={o:aggregate(rs,requests[arm,o]) for o,rs in group[arm].items()})
        if phase=='final':final=group
    comparisons={}
    for i,(left,right) in enumerate((('legacy','acceptance'),('initial','acceptance'),('initial','legacy'))):
        comparisons[f'{right}-minus-{left}']=bootstrap(dict(initial=final[left],selected=final[right]),c['bootstrap_seed']+i)
    return dict(phases=phases,by_arm=arms,comparisons=comparisons,warnings=dict(warnings),labels=dict(labels),
        resources=dict(python_cpu_seconds=sum(r['python_cpu_seconds'] for r in resources),
            sampled_server_cpu_seconds=sum(r['managed_server_cpu_seconds_last_sample'] for r in resources),
            max_python_rss=max((r['python_peak_sampled_rss_bytes'] for r in resources),default=0),
            max_server_rss=max((r['managed_server_peak_sampled_rss_bytes'] for r in resources),default=0)),
        scope='Fixed four teams, fixed opponents; one pair of training seeds; unmatched simulator randomness.')


def report_and_audit(root,io):
    started=time.monotonic();ledger=read(root/'ledger.json')
    if not (root/'freeze.json').exists():
        save(root/'report.json',dict(failure=ledger.get('collection_failure'),requested=0,complete=False));return
    f=frozen(root,io);c=f['configuration'];report=build_report(root,ledger,c);save(root/'report.json',report)
    if ledger.get('collection_failure'):
        save(root/'verification.json',dict(ok=False,reason='Collection incomplete; partial report retained'));return
    keys={};historical=set(read(root/'historical-identities.json'));replayed=0;normalizations=Counter();rewrites=0
    for cell,entry in zip(ledger['cells'],f['schedule']):
        io.check('audit recorded cell')
        if any(cell[k]!=v for k,v in entry.items()) or cell['state']!='recorded' or cell['requested']!=cell['games']:
            raise ValueError('Cell schedule not completed exactly')
        path=root/cell['path'];meta=read(path/'run.json');run_id=io.hash(path/'run.json')
        for name,h in read(path/'collection-hashes.json').items():
            if io.hash(path/name)!=h:raise ValueError('Audited collection bytes changed: '+name)
        if run_id!=cell['run_id'] or meta['config']['seed']!=entry['seed'] or meta['config']['schedule_offset']!=entry['offset']:
            raise ValueError('Seed/schedule identity changed')
        if meta['trajectory_provenance']['phase']!=cell['phase'] or meta['trajectory_provenance']['arm']!=cell['arm']:
            raise ValueError('Provenance mismatch')
        if io.hash(candidate(root,cell['candidate']))!=cell['candidate_sha256']:raise ValueError('Frozen candidate changed')
        _,opp=opponent(root,cell['opponent'])
        if (io.hash(opp) if opp else None)!=cell['opponent_sha256']:raise ValueError('Frozen opponent changed')
        audits=read_jsonl(path/'match-audits.jsonl');battles=read_jsonl(path/'battles.jsonl')
        if not read(path/'policy-label-audit.json')['ok'] or len(audits)!=cell['games']:raise ValueError('Cell audit incomplete')
        for b,a in zip(battles,audits):
            from battlemind.runner import scheduled_match
            assignments,challenger=scheduled_match(b['match']+entry['offset'],4)
            if b['team_indices']!=assignments or b['challenger']!=challenger or a['match']!=b['match'] or a['integrity']!='valid':raise ValueError('Cell schedule/linkage changed')
            key=f"{run_id}:{b['match']}"
            if key in keys or key in historical:raise ValueError('Phase/historical overlap')
            keys[key]=cell['phase'];replayed+=a['replayed_decisions']
            for attempt in read(path/f"privileged/{b['match']:03d}-acceptance-report.json")['attempts']:
                if attempt['normalization']:normalizations[attempt['normalization']]+=1
                if attempt['normalization'] and attempt['accepted_choice']!='move '+attempt['sampled_id'].split(':')[1]:rewrites+=1
    retention=[];updates=[];batch_movement={}
    for batch in range(1,7):
        for arm in ARMS:
            io.check('update audit')
            record=read(root/f'batches/{arm}-update-{batch}.json');parent=load_checkpoint(candidate(root,f'{arm}-c{batch-1}'))
            expected=[e for e in ledger['cells'] if e['phase']=='training' and e['batch']==batch and e['arm']==arm]
            if record['run_paths']!=[e['path'] for e in expected]:raise ValueError('Cross-arm or nontraining update')
            episodes=[]
            for cell in expected:
                path=root/cell['path'];admitted,diagnostic=dual_trajectories(root,path,parent,arm);episodes+=admitted
                if json.loads(json.dumps(diagnostic))!=read(path/'eligibility.json'):raise ValueError('Eligibility replay mismatch')
                retention.append(training_retention(root,cell,diagnostic));io.check('eligibility audit complete')
            params,metrics=batch_update(parent,episodes);child=load_checkpoint(candidate(root,f'{arm}-c{batch}'))
            if params!=child.parameters or metrics!=record['metrics'] or child.sha256!=record['checkpoint_sha256'] or parent.sha256!=record['parent_sha256']:
                raise ValueError('Update did not reconstruct')
            updates.append(record)
            batch_movement[f'{arm}-b{batch}']=movement([(root/e['path'],arm+'/'+e['opponent']) for e in expected],dict(parent=parent,child=child),io)
    selected=read(root/'selection.json')
    if json.loads(json.dumps(choose(root,ledger['cells'])))!=selected:raise ValueError('Selection mismatch')
    final=read(root/'final-freeze.json')
    if io.hash(root/'selection.json')!=final['selection_sha256']:raise ValueError('Final selection mutated')
    for name,h in final['arms'].items():
        if io.hash(candidate(root,name))!=h:raise ValueError('Evaluation changed model')
    final_moves=movement([(root/e['path'],e['arm']+'/'+e['opponent']) for e in ledger['cells'] if e['phase']=='final'],
        {name:load_checkpoint(candidate(root,name)) for name in ('initial',*ARMS)},io)
    frozen(root,io)
    for name,h in read(root/'required-inputs.json').items():
        if io.hash(ROOT/name)!=h:raise ValueError('Original input changed')
    if listeners(8000):raise ValueError('Remaining listener')
    save(root/'retention.json',retention);save(root/'updates.json',updates);save(root/'movement.json',dict(batches=batch_movement,final=final_moves))
    save(root/'battle-partitions.json',keys)
    hashes={p.relative_to(root).as_posix():io.hash(p) for p in io.files(root)
            if p.name not in ('ledger.json','reporting-console.txt')}
    save(root/'artifact-hashes.json',hashes)
    save(root/'verification.json',dict(ok=True,source_unchanged=True,input_files_checked=len(read(root/'required-inputs.json')),
        disjoint_battles=len(keys),historical_overlap=0,replayed_decisions=replayed,
        reconstructed_updates=sum(not u['metrics']['skipped'] for u in updates),skipped_updates=sum(u['metrics']['skipped'] for u in updates),
        normalization_events=dict(normalizations),semantic_rewrites_both_sides=rewrites,remaining_listeners=listeners(8000),
        seconds=time.monotonic()-started,files_hashed=len(hashes),artifact_bytes=sum((root/n).stat().st_size for n in hashes),
        audit_scope='Sampling, private commitments and labels replayed within each cell before use; both eligibility rules and all updates independently reconstructed in reporting. Input artifacts rehashed. No replay-source substitution.'))
    io.check('report/audit completion')
