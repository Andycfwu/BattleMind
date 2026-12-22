"""Only the post-match recorder can combine private records with randomized decisions."""
from collections import Counter
from random import Random

from battlemind.adapter import resolve_action
from battlemind.comparison import verify_cell
from battlemind.comparison_stats import SCORE
from battlemind.labels import read_jsonl, snapshot_hash
from battlemind.runner import policy_seed
from battlemind.schema import snapshot_from_dict
from ..phase5_collect import verify_other
from .budget import read
from .panel import ARMS, TRIAL


def eligibility(game, battle):
    if game["result"] not in SCORE:
        if game["result"] not in ("truncated","clause_mismatch"):
            raise ValueError("Blocking game failure")
        return None,game["result"]
    if (battle["status"]!="completed" or battle.get("cleanup_failed") or battle.get("detail")
            or battle["invalid_actions"] or battle["winner"]!=game["result"]):
        raise ValueError("Unverified terminal")
    if battle["labels"]["unknown_intended_choices"]:
        return None,"uncertain_commitment"
    return SCORE[game["result"]],None


def check_assignment(t, row, seed, randomizing):
    p = row["policy_evaluation"]
    obs = snapshot_from_dict(row["observation"])
    keep, other = t["keep"], t["alternative"]
    menu = [a.id for a in obs.legal_actions]
    if (keep==other or p["reference_action"]!=keep or not {keep,other}<=set(menu)
            or t["z"]!=int(row["chosen_action"]==other) or row["chosen_action"] not in (keep,other)
            or t["count"]<=0 or t["proposal_probability"]!=1/t["count"]):
        raise ValueError("Substituted pair or draw")
    for a in (keep,other):
        resolve_action(a,obs,row["legal_mapping"])
    rng = Random(seed)
    if t["proposal_draw"]!=rng.random():
        raise ValueError("Bad proposal draw")
    options = [k for k in menu if k not in p["action_values"]]
    if t["kind"]=="outside":
        if len(options)!=t["count"] or options[int(t["proposal_draw"]*len(options))]!=other or t["x"]:
            raise ValueError("Outside proposal mismatch")
    elif t["count"]!=1 or other not in p["action_values"]:
        raise ValueError("Bad shortlist")
    if randomizing:
        coin = rng.random()
        if t["coin"]!=coin or t["z"]!=int(coin<.5) or t["p_alternative"]!=.5 or t["prediction"] is not None:
            raise ValueError("Assigned action mismatch")
    elif t["coin"] is not None or t["p_alternative"]!=t["z"]:
        raise ValueError("Unexpected evaluation draw")
    expected = dict.fromkeys(menu,0.)
    expected[keep],expected[other] = 1-t["p_alternative"],t["p_alternative"]
    if p["probabilities"]!=expected:
        raise ValueError("Non-reproducible action probabilities")


def audit(folder, cell, source, vocab):
    cfg = cell.config
    games, proof = verify_cell(folder,cfg,source,vocab,cell.pack,cell.cycle)
    proof["other"] = verify_other(folder,cfg)
    attempts = read_jsonl(folder/"decisions.jsonl")
    battles = read_jsonl(folder/"battles.jsonl")
    if len(games)!=24 or len(attempts)!=proof["other"]+proof["audit"]["neural_decisions"]:
        raise ValueError("Incomplete audit")
    randomized = cfg.agent_a in TRIAL.values()
    rows = []
    for g,battle in zip(games,battles,strict=True):
        i = g["match"]
        score, exclusion = eligibility(g,battle)
        trial, content, turn, identity = None,None,None,None
        decisions = [a for a in attempts if a["match"]==i and a["player"]=="a"]
        for a in decisions:
            d = a["policy_evaluation"]
            if a["policy_ns"]>=2e9 or d.get("planning",{}).get("nodes",0)>15:
                raise ValueError("Budget exceeded")
            if d.get("trial"):
                if trial is not None or not (randomized or cfg.agent_a==ARMS[0]):
                    raise ValueError("Multiple or prohibited interventions")
                trial = d["trial"]
                check_assignment(trial,a,policy_seed(cfg.seed,i,"a"),randomized)
                content = snapshot_hash(dict(a["observation"],request_id=0))
                turn,identity = a["observation"]["turn"],a["decision_id"]
            elif d.get("reference_action",a["chosen_action"])!=a["chosen_action"]:
                raise ValueError("Unlogged intervention")
        rows.append(dict(split=cell.split,pack=cell.pack,cycle=cell.cycle,match=i,pair=i//4,
                         arm=cfg.agent_a,foe=cfg.agent_b,side=battle["player_roles"]["a"],
                         key=g["key"],engine=g["engine"],result=g["result"],score=score,
                         exclusion=exclusion,trial=trial,turn=turn,content=content,decision=identity,
                         decisions=battle["decisions"],unknown=battle["labels"]["unknown_intended_choices"],
                         ns=g["ns"]))
    proof["exclusions"] = dict(Counter(r["exclusion"] for r in rows if r["exclusion"]))
    return rows,proof
