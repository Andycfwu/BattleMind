from dataclasses import asdict

import pytest

pytest.importorskip("torch")
pytest.importorskip("orjson")

from diagnostics.belief_choices import measure, transition
from diagnostics.campaign_audit import check_dispatch, sensitivity
from battlemind.adapter import snapshot_request
from battlemind.competitive import Agent, load_models
from battlemind.move_belief import HOME


def test_paired_leave_one_pair_out_keeps_equal_strata_and_skips_caps():
    games = []
    for pack in ("x","y"):
        for opponent in ("1","2"):
            for pair in range(6):
                for model in ("A","B"):
                    outcome = "a" if pack=="x" and pair==1 and model=="A" else "draw"
                    games.extend(dict(pack=pack,agent=model,opponent=opponent,match=pair*4+i,
                                      result=("truncated" if i==3 else outcome)) for i in range(4))
    q = sensitivity(games,["A","B"])
    assert len(q) == 12 and q["x/1"] == 0.
    assert q["x/4"] == pytest.approx(.5/5/2)
    assert q["y/1"] == pytest.approx(.5/6/2)
    with pytest.raises(ValueError,match="stratum"):
        sensitivity(games,["A","missing"])


def test_prescribed_dispatch_and_identity():
    config = {"A":{"battles":2},"B":{"battles":2}}
    calls = [dict(cell=c,match=i) for c in "AB" for i in (0,1)]
    check_dispatch(config,calls)
    for bad in [calls[:2],calls[::-1],calls[:-1]+calls[:1],calls+calls]:
        with pytest.raises(ValueError,match="dispatch"):
            check_dispatch(config,bad)


def test_intervention_on_observer_menu(turn_request,tracker):
    if not (HOME/"moves-fit.json").is_file():
        pytest.skip("Retained weights needed")
    models,_ = load_models(["neural-belief"])
    obs = snapshot_request(turn_request,1,tracker)[0]
    record = Agent("neural-belief",models).act(obs)
    row = dict(observation=asdict(obs),chosen_action=record.chosen_action,policy_evaluation=asdict(record))
    flags, _ = measure(row,models.beliefs)
    assert flags["supported"] and not flags["with_reveal"] and not flags["unequal_scores"]
    assert transition("move:surf","switch:2") == "move_to_switch"
    row.update(winner="b",label={"hidden":"private"})
    assert flags == measure(row,models.beliefs)[0]
    row["chosen_action"] = "switch:99"
    with pytest.raises(ValueError,match="reproduce"):
        measure(row,models.beliefs)
