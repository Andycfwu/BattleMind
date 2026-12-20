"""Observer-only position features and offline joins for retained V4 battles."""
from collections import Counter
from pathlib import Path

import numpy as np

from .environment import sha256
from .labels import snapshot_hash
from .schema import DecisionSnapshot, snapshot_from_dict
from .trajectory_eligibility import natural_reward, read, rows, contained

SIDE = ('alive_seen', 'fainted', 'hp_sum', 'missing_hp', 'disabled', 'active_missing',
        'active_hp', 'active_hp_missing', 'active_status', 'attack', 'special', 'speed')
NAMES = tuple(prefix + k for prefix in ('own_', 'foe_') for k in SIDE) + (
    'unseen', 'unseen_missing', 'turn', 'forced', 'trapped', 'move_count', 'switch_count')


def encode(obs: DecisionSnapshot):
    if not isinstance(obs, DecisionSnapshot) or obs.format != 'gen1ou' or obs.schema_version != '1.1':
        raise ValueError('Expected frozen Gen 1 v1.1 observation')
    values = []
    for team in (obs.own_team, obs.opponent_revealed):
        alive = [m for m in team if m.health.current > 0]
        active = next((m for m in team if m.active), None)
        boosts = dict(active.boosts) if active else {}
        hp = active.health if active else None
        values.extend([
            len(alive)/6, (len(team)-len(alive))/6,
            sum(m.health.current/m.health.maximum for m in alive if m.health.maximum)/6,
            sum(not m.health.maximum for m in alive)/6,
            sum(m.status in ('frz', 'slp') for m in alive)/6, active is None,
            hp.current/hp.maximum if hp and hp.maximum else 0,
            hp is None or (hp.current > 0 and not hp.maximum),
            bool(active and active.status not in ('healthy', None)),
            *(boosts.get(k, 0)/6 for k in ('atk', 'spa', 'spe'))])
    values.extend([(obs.opponent_unseen or 0)/6, obs.opponent_unseen is None,
                   min(obs.turn, 100)/100, obs.request_kind == 'forced_switch', obs.trapped,
                   sum(a.kind == 'move' for a in obs.legal_actions)/4,
                   sum(a.kind == 'switch' for a in obs.legal_actions)/5])
    return np.asarray(values, dtype=np.float32)


def weights(records):
    counts = Counter((key, side) for key, side, *_ in records)
    keys = {k for k, _ in counts}
    if not keys or set(counts) != {(k, side) for k in keys for side in 'ab'}:
        raise ValueError('Need both observers per battle')
    return np.array([0.5 / len(keys) / counts[k, s] for k, s, *_ in records])


def load_partition(root: Path, role: str, inventory: dict, *, encoder=encode):
    hashes = read(root/'artifact-hashes.json')
    inventory[str(root/'artifact-hashes.json')] = sha256(root/'artifact-hashes.json')

    def checked(name):
        path = contained(root, name)
        digest = sha256(path)
        if hashes[name] != digest:
            raise ValueError(f'Changed evidence {name}')
        inventory[str(path)] = digest
        return path

    splits = read(checked(f'{role}-data/manifest.json'))['battle_partitions']
    groups = {}
    for name in sorted(n for n in hashes if n.endswith('/run.json')):
        prefix = name[:-len('run.json')]
        run_id = sha256(checked(name))
        events = rows(checked(prefix+'events.jsonl'))
        outcomes = {}
        for b in rows(checked(prefix+'battles.jsonl')):
            match = b['match']
            key = f'{run_id}:{match}'
            if key in groups or b['labels']['unknown_intended_choices']:
                raise ValueError('Duplicate battle or unverifiable commitments')
            end = checked(prefix+b['engine_record']['path'])
            if sha256(end) != b['engine_record']['sha256']:
                raise ValueError('Engine record mismatch')
            reward = natural_reward(b, read(end), [e for e in events if e.get('match', match) == match])
            outcomes[match] = key, reward, b['decisions']
            groups[key] = []
        seen = set()
        for d in rows(checked(prefix+'decisions.jsonl')):
            key, reward, _ = outcomes[d['match']]
            if snapshot_hash(d['observation']) != d['snapshot_sha256'] or d['decision_id'] in seen:
                raise ValueError('Duplicate or changed decision')
            seen.add(d['decision_id'])
            obs = snapshot_from_dict(d['observation'])
            side = d['player']
            won = reward == {'a': 1, 'b': -1}[side]
            groups[key].append((key, side, obs.turn, encoder(obs), float(won)))
        if any(len(groups[k]) != count for k, _, count in outcomes.values()):
            raise ValueError('Missing decision')
    if groups.keys() != splits.keys():
        raise ValueError('Split membership differs')
    return splits, groups
