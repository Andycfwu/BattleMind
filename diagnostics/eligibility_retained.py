"""Read-only retained evidence comparison; never collects or updates policies."""
from dataclasses import asdict
import json
from pathlib import Path
import sys
import time
if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from battlemind.environment import ROOT, sha256
from battlemind.acceptance import read_chain, validate_acceptance
from battlemind.reinforce import load_checkpoint
from battlemind.trajectory_eligibility import AcceptanceEvidence, dry_run_report, normalization_category, replay_rows
from diagnostics.acceptance_preflight import DeadlineIO


def run(output):
    started=time.monotonic(); io=DeadlineIO(started+120)
    output.mkdir(parents=True,exist_ok=False)
    natural=ROOT/'runs/acceptance-instrumented-only-1'
    probes=ROOT/'runs/acceptance-normalization-launch-1'
    old=ROOT/'runs/reinforce-main/training/b1-vs-v5'
    inputs=[p for base in (natural/'instrumented',natural/'privileged/acceptance',natural/'inputs',
        probes/'instances',probes/'inputs',old) for p in io.files(base)]
    before={str(p):io.hash(p) for p in inputs}
    def save(name,value):
        (output/name).write_text(json.dumps(value,indent=2,allow_nan=False),encoding='utf-8')
    save('before-hashes.json',before)
    comparison=dry_run_report(natural/'instrumented',load_checkpoint(natural/'inputs/initial.json'),
        AcceptanceEvidence(natural/'privileged/acceptance',natural/'inputs/acceptance-build.json'))
    save('retained-natural.json',comparison)
    oldmeta=json.loads((old/'run.json').read_text())
    historical=dry_run_report(old,load_checkpoint(old/oldmeta['reinforce_checkpoints']['a']['path']),None)
    save('historical-no-acceptance.json',historical)
    checkpoint=load_checkpoint(probes/'inputs/c0.json'); cases=[]
    for path in sorted((probes/'instances').glob('*-instrumented')):
        io.check('retained probe')
        context=json.loads((path/'context.json').read_text()); life=json.loads((path/'lifecycle.json').read_text())
        private=path/'privileged'; room=life['room']; end=next((private/'engine').rglob('*.json'))
        clients=[private/f'{s}.client.jsonl' for s in ('subject','other')]
        result=validate_acceptance(clients,private/'acceptance'/f'{room}.room.jsonl',private/'acceptance'/f'{room}.sim.jsonl',
            session=context['session'],build=context['build'],engine_record=end,engine_sha256=io.hash(end))
        if result['integrity']!='valid':raise ValueError('Retained probe integrity changed')
        replayed=0; categories=[]
        for client in clients:
            records=[e['decision'] for e in read_chain(client,context['session'],context['build'],'client') if e['kind']=='attempt']
            if context['case']['kind']=='policy':
                replay_rows(records,checkpoint,1); replayed+=len(records)
        for a in result['attempts']:
            if a['status']=='committed':categories.append(normalization_category(a))
        if life['natural_completed_battles'] or life['reward'] is not None or not life['intentional_cleanup_forfeits']:
            raise ValueError('Unexpected retained probe outcome')
        cases.append(dict(case=context['case']['name'], acceptance=result, normalization_categories=categories,
            sampling_replayed=replayed,natural_outcome=False,episode_eligible=False,training_suitable=False,
            reason='synthetic_cleanup_probe',legacy_trajectory_comparison='not applicable: not a training-run schema',
            protocol_operations_ineligible=context['case']['kind']!='policy'))
    save('retained-probes.json',cases)
    after={name:io.hash(Path(name)) for name in before}
    if after!=before:raise ValueError('Historical input changed')
    save('closure.json',dict(inputs_unchanged=True,files_checked=len(before),seconds=time.monotonic()-started,
        natural_legacy=comparison['legacy_eligible'],natural_new=comparison['acceptance_eligible'],
        historical_legacy=historical['legacy_eligible'],historical_new=historical['acceptance_eligible'],
        targeted_probe_cases=len(cases),new_games=0,policy_updates=0))


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',type=Path,required=True)
    run(parser.parse_args().output)
