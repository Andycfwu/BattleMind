"""Build a portable postgame exhibit from the public release only. No player or engine."""
import argparse
from hashlib import sha256
from html import escape
import io
import json
from math import isclose
from pathlib import Path
from string import Template
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if __name__ == "__main__":
    sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from battlemind.planning.display import index
from diagnostics import endgame_results, phase6_results, transfer_results

# Fixed public inputs. Do not discover runs or fall back to the most recent replay.
PINS = {
    "phase6/spotlight.json": "6de77334cafe77c1b3b843a59e7dccc8bd6c85c29d5a828be8037d60ababc9be",
    "phase6/blocks.csv": "96142bc63a722111e25968cfee2e1ab103d597b217da3042411c60539c35f719",
    "phase6/forecasts.csv": "467d04e8745acc1210d89ae2c4ee000cdcc6116b37891cd1b663465b4c10c6f6",
    "phase6/engineering.json": "c81574888e924dfbf79759ab76d97a68644164bdee8d8fd58914180479f6a885",
    "phase8cd/schedule.json": "729f3716e6de5dbb0982b5202ff1734b92a63a4d3ec41b4ffd0b5cc114f9c497",
    "phase8e/blocks.json": "833cc6aaef7c2a05d5077213bdd66a198da5ff50a62ad52d5a9de61e5fafccd7",
}
LABELS = {
    "plan-calibrated": "Calibrated tree", "plan-adaptive": "Adaptive search",
    "plan-tree": "Phase 5 tree", "neural-tactical": "Tactical",
    "neural-belief": "Integrated", "neural-3b": "Imitation",
}
STATUS = {"slp": "asleep", "par": "paralyzed", "fnt": "fainted"}
STATS = {"spe": "Speed", "spa": "Special Attack", "spd": "Special Defense"}


def require(truth, message):
    if not truth:
        raise ValueError(message)


def source(name):
    pin = PINS[name]
    raw = (ROOT / "docs" / name).read_bytes()
    require(sha256(raw).hexdigest() == pin, f"Changed public release: {name}")
    return raw.decode("utf-8")


def replay(data):
    """Translate only the events present in this pinned spectator projection."""
    frames = index(data)
    game = data["replay"]
    require(game["outcome"] == "b" and list(frames) == list(range(1, 33)), "Wrong recording")
    states, active, turns = {}, {}, []
    lost = [0, 0]
    notes = []
    for line in game["lines"]:
        _, kind, *args = line.split("|")
        if kind in {"gen", "gametype", "tier", "player", "teamsize", "start"}:
            continue
        if kind == "turn":
            n = int(args[0])
            require(n == len(turns)+1, "Missing turn")
            # Keep the opening position separate from the later announcements.
            opening = [dict(states[active[i]], remaining=6-lost[i]) for i in (0, 1)]
            choices = [{k: f[k] for k in ("choice", "direct", "budget", "nodes", "ms")}
                       for f in frames[n]]
            notes = []
            turns.append(dict(opening=opening, choices=choices, events=notes))
            continue
        if kind == "win":
            require(args == ["Side 2"] and len(turns) == 32 and lost[0] == 6, "Wrong outcome")
            notes.append([1, "Pressure won the battle."])
            continue
        actor = args[0]
        side = int(actor[1])-1
        if kind == "switch":
            name = args[1]
            active[side] = actor
            states[actor] = dict(name=name, hp=0, status="")
        require(active[side] == actor, "Unknown public actor")
        state = states[actor]
        name = state["name"]
        if kind in {"switch", "-damage", "-heal"}:
            hp, *status = args[-1].split()
            value = 0 if hp == "0" else int(hp.removesuffix("/100"))
            require(0 <= value <= 100, "Invalid public health")
            old = state["hp"]
            state.update(hp=value, status=STATUS[status[0]] if status else "")
            if kind == "switch":
                message = f"{name} entered at {value}% HP."
            else:
                message = f"{name} HP {old}% → {value}%."
        elif kind == "move":
            message = f"{name} used {args[1]}."
        elif kind == "cant":
            message = f"{name} was {STATUS[args[1]]} and could not act."
        elif kind == "faint":
            lost[side] += 1
            message = f"{name} fainted."
        elif kind == "-status":
            state["status"] = STATUS[args[1]]
            message = f"{name} " + ("fell asleep." if args[1] == "slp" else "was paralyzed.")
        elif kind in {"-boost", "-unboost"}:
            sign = "+" if kind == "-boost" else "−"
            message = f"{name} · {STATS[args[1]]} {sign}{args[2]} stage" + ("." if args[2] == "1" else "s.")
        else:
            raise ValueError(f"Unsupported public event: {kind}")
        notes.append([side, message])
    require(len(turns) == 32 and len(data["frames"]) == 37 and lost == [6, 3], "Incomplete game")
    require([i for i, fs in frames.items() if any(f["direct"] != f["choice"] for f in fs)]
            == [1, 2, 7, 13], "Changed decision landmarks")
    require(sum(f["nodes"] > 0 for f in data["frames"]) == 15, "Unexpected search count")
    require([s["name"] for s in turns[6]["opening"]] == ["Exeggutor", "Dragonite"]
            and [e[1] for e in turns[6]["events"][:4]] == [
                "Dragonite used Agility.", "Dragonite · Speed +2 stages.",
                "Exeggutor used Psychic.", "Dragonite HP 100% → 40%."], "Unexpected turn 7")
    return turns, frames[7][0]


def decision(frame):
    menu = {r["action"]: r for r in frame["ranking"]}
    first, picked = menu[frame["direct"]], menu[frame["choice"]]
    require((first["action"], picked["action"], frame["nodes"], frame["budget"]) ==
            ("move:sleeppowder", "move:psychic", 12, "deep") and len(menu) == 7
            and sum(r["value"] is not None for r in menu.values()) == 2, "Wrong search")
    penalty = (.10 + .25 * frame["entropy"]) * picked["downside"]
    advantage = picked["value"] - first["value"]
    bonus = max(-.60, min(.60, 4 * (advantage - penalty)))
    require(first["before"] == first["score"] == max(r["before"] for r in menu.values())
            and first["before"] > picked["before"] and picked["score"] == max(r["score"] for r in menu.values())
            and isclose(picked["before"] + bonus, picked["score"], abs_tol=1e-9)
            and picked["score"] > first["score"], "Search did not reverse the ranking")
    replies = frame["replies"]
    return dict(before=f'{first["before"] - picked["before"]:.4f}',
                after=f'{picked["score"] - first["score"]:.4f}', bonus=f"{bonus:.4f}",
                sleep=f'{first["score"]:.4f}', psychic=f'{picked["before"]:.4f}',
                final=f'{picked["score"]:.4f}', cost=f'{frame["ms"]:.2f}',
                setup=f'{replies["setup"]:.2%}', attack=f'{replies["attack"]:.2%}',
                attack_bar=f'{385*replies["attack"]:.3f}', setup_bar=f'{385*replies["setup"]:.3f}',
                switch_bar=f'{385*(replies["known-switch"] + replies["new-switch"]):.3f}',
                switch=f'{replies["known-switch"] + replies["new-switch"]:.2%}',
                penalty=f"{penalty:.6f}", advantage=f"{advantage:.6f}",
                v1=f'{first["value"]:.6f}', v2=f'{picked["value"]:.6f}')


def signed(value):
    return f"{100*value:+.2f}".replace("-", "−") if value else "0.00"


def contrast(result, interval="interval"):
    lo, hi = result[interval]
    return f'{signed(result["delta"])} pp (95% interval {signed(lo)} to {signed(hi)})'


def benchmarks():
    groups = phase6_results.decode(io.StringIO(source("phase6/blocks.csv")))
    report = phase6_results.report(groups)
    forecasts = phase6_results.forecast_report(io.StringIO(source("phase6/forecasts.csv")), groups["final"])
    agents = json.loads(source("phase6/engineering.json"))["agents"]
    transfer = transfer_results.report(json.loads(source("phase8cd/schedule.json")))["groups"]["transfer_new"]
    end = endgame_results.portable(json.loads(source("phase8e/blocks.json")))
    records = report["final"]
    require(set(records) == set(agents) == set(LABELS) and all(r["requested"] == 576 for r in records.values())
            and sum(r["scored"] for r in records.values()) == 3455 and records["plan-adaptive"]["caps"] == 1,
            "Wrong comparison panel")
    require((forecasts["rows"], forecasts["games"]) == (45834, 1728), "Wrong forecast support")
    require(all((r["wins"], r["losses"], r["draws"]) == (28, 20, 0) for r in transfer["arms"].values())
            and end["battle"]["n"] == 192, "Wrong transfer or endgame panel")
    times = {k: a["policy_ms"] for k, a in agents.items()}
    rows = []
    for k in sorted(records, key=lambda a: -records[a]["score"]):
        r, t = records[k], times[k]
        rows.append([LABELS[k], f'{r["wins"]} / {r["losses"]} / {r["draws"]}', str(r["scored"]),
                     f'{r["score"]:.2%}', f'{t["p50"]:.2f}', f'{t["p95"]:.2f}'])
    diff = report["differences"]
    loss = forecasts["models"]
    speed = 1 - times["plan-adaptive"]["p95"] / times["plan-tree"]["p95"]
    return rows, dict(speed=f"{speed:.1%}", primary=contrast(diff[report["primary"]]["overall"], "interval_95"),
                      tactical=contrast(diff["plan-adaptive minus neural-tactical"]["overall"], "interval_95"),
                      tactical_ms=f'{times["neural-tactical"]["p95"]:.2f}',
                      loss1=f'{loss["original"]["log_loss"]:.5f}', loss2=f'{loss["adaptive"]["log_loss"]:.5f}',
                      transfer=contrast(transfer), endgame=contrast(end["battle"]),
                      old=f'{end["scores"]["search-7d"]["score"]:.2%}',
                      new=f'{end["scores"]["search-8e"]["score"]:.2%}')


def render(name, values):
    text = (HERE / "templates" / name).read_text(encoding="utf-8")
    return Template(text).substitute(values)


def outputs():
    turns, frame = replay(json.loads(source("phase6/spotlight.json")))
    rows, metrics = benchmarks()
    values = dict(**decision(frame), **metrics, pin=PINS["phase6/spotlight.json"])
    diagram = render("decision.svg", values)
    md_table = "\n".join("| " + " | ".join(row) + " |" for row in rows)
    html_table = "\n".join("<tr><th scope='row'>" + escape(row[0]) + "</th>" +
                          "".join(f"<td>{escape(v)}</td>" for v in row[1:]) + "</tr>" for row in rows)
    payload = json.dumps(turns, separators=(",", ":"), ensure_ascii=False, allow_nan=False).replace("<", r"\u003c")
    page = render("page.html", dict(**values, diagram=diagram, rows=html_table, turns=payload,
                  script=(HERE/"templates/replay.js").read_text(encoding="utf-8"),
                  css=(HERE/"templates/style.css").read_text(encoding="utf-8")))
    return {"index.html": page, "turn-07.svg": diagram, "README.md": render("summary.md", dict(**values, rows=md_table))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Compare only. Never write files.")
    args = parser.parse_args()
    for name, content in outputs().items():
        path = HERE / name
        if args.check:
            require(path.read_text(encoding="utf-8") == content, f"Stale exhibit: {name}")
        else:
            path.write_text(content, encoding="utf-8", newline="\n")
        print(name, sha256(content.encode()).hexdigest())


if __name__ == "__main__":
    main()
