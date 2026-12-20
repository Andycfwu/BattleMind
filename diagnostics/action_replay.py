"""Read-only Phase 3A replay. Independent sparse arithmetic, no torch or fitting."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
import math
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parents[1]


def verify(base, hashes):
    for name, digest in hashes.items():
        file = (base / name).resolve()
        if not file.is_relative_to(base.resolve()) or sha256(file.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Changed evidence: {name}")


def replay(path):
    def load(name):
        return json.loads((path / name).read_bytes())

    hashes = load("hashes.json")
    verify(path, hashes["artifacts"])
    verify(ROOT, hashes["source"])
    verify(ROOT/"runs/v4-development", load("inputs.json"))
    model = load("model.json")
    weights = dict(zip(model["vocabulary"], model["coefficients"], strict=True))
    expected = load("report.json")["check"]
    games = {}
    seen = set()
    fit_vectors = set()
    validation = []
    choices, offers = Counter(), Counter()
    vocab = set()
    with (path/"menus.jsonl").open() as menus, (path/"targets.jsonl").open() as targets:
        for data, label in zip(map(json.loads, menus), map(json.loads, targets), strict=True):
            key = label["battle"]
            uid = key, label["decision"]
            if uid != (data["battle"], data["decision"]) or uid in seen:
                raise ValueError("Broken join")
            seen.add(uid)
            if games.setdefault(key, label["partition"]) != label["partition"]:
                raise ValueError("Battle split overlap")
            if label["group"] != "ordinary":
                continue
            menu = data["candidates"]
            y = [a["id"] for a in menu].index(label["choice"])
            # Ignore order and slot number. Compare only columns used by the model.
            fingerprint = tuple(sorted(tuple(sorted((k,v) for k,v in a["values"] if k in weights))
                                       for a in menu))
            if label["partition"] == "development_fit":
                fit_vectors.add(fingerprint)
                offers.update(a["token"] for a in menu)
                choices[menu[y]["token"]] += 1
                vocab.update(k for a in menu for k,_ in a["values"])
            else:
                validation.append((menu,y,key,label["side"],fingerprint))
    if (len(seen) != 9599 or len(validation) != 1966 or vocab != set(weights)
            or Counter(games.values()) != {"development_fit":108,"development_check":36}
            or model["frequency"] != {k:(choices[k]+1)/(n+2) for k,n in offers.items()}):
        raise ValueError("Unexpected census, vocabulary or frequencies")

    stats = defaultdict(lambda: defaultdict(list))
    seen_before = Counter()
    for menu,y,key,side,fp in validation:
        scores = [math.fsum(weights.get(k,0)*x for k,x in a["values"]) for a in menu]
        masses = dict(uniform=[1.]*len(menu), frequency=[model["frequency"].get(a["token"],.5) for a in menu],
                      linear=[math.exp(x-max(scores)) for x in scores])
        bucket = "repeated" if fp in fit_vectors else "distinct"
        seen_before[bucket] += 1
        for name, mass in masses.items():
            top = max(range(len(menu)), key=mass.__getitem__)
            stats[name + "_nll"][key,side].append(math.log(sum(mass)/mass[y]))
            stats[name + "_top1"][key,side].append(float(top == y))
            if name == "linear":
                stats[bucket + "_top1"][key,side].append(float(top == y))
        stats["uniform_expected"][key,side].append(1/len(menu))
    result = {}
    for metric, observations in stats.items():
        by_game = defaultdict(list)
        for (key,_), values in observations.items():
            by_game[key].append(mean(values))
        result[metric] = mean(mean(v) for v in by_game.values())
    for name in ("linear","frequency","uniform"):
        for metric in ("top1","nll"):
            if abs(result[name+"_"+metric] - expected[name]["overall"][metric]) > 1e-10:
                raise ValueError("Independent replay differs")
    return dict(decisions=len(seen), battles=len(games), overlap=seen_before, scores=result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    print(json.dumps(replay(parser.parse_args().run), indent=2))
