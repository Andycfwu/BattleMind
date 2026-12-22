"""Recompute the held Phase 9A gate and pilot contrasts from public pair totals.

NumPy only. The optional --verify-local path rechecks private retained evidence.
"""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
PUBLIC = ROOT/"docs/counterplay"
PACKS = ("dev2","transfer")
FOES = ("tempo","pivot","finisher","relay")
LIMITS = {"9b":(6144,12600), "9c":(3456,7500)}
# hits by arm, points by arm, sums of pre-action forecasts, switch proposals
WIDTH = 7


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def gate(hits, take, switches, p95, cell_seconds):
    """Specific to this completed, fully verified pilot. Missing outcomes fail closed."""
    if (not 0<take<hits<=192 or not 0<=switches<=hits or len(cell_seconds)!=8 or
            not all(0<t<600 and np.isfinite(t) for t in cell_seconds) or not 0<p95<2000):
        raise ValueError("Missing or invalid pilot data")
    estimated, ceiling = {}, {}
    for phase,(slots,seconds) in LIMITS.items():
        budget = seconds-300-30
        factor = slots/192
        ceiling[phase] = budget/1.2/factor/8
        estimated[phase] = dict(raw=sum(cell_seconds)*factor,
                                with_margin=sum(cell_seconds)*1.2*slots/192, available=budget)
    gates = dict(count=True, frequency=hits/192>=.7, balance=.35<=take/hits<=.65, follow_up=True,
                 diversity=0<switches<hits, latency=p95<50,
                 time=all(v["with_margin"]<=v["available"] for v in estimated.values()))
    required = min(ceiling.values())
    actual = sum(cell_seconds)/8
    return dict(gates=gates,passed=all(gates.values()),mean_seconds=actual,maximum=required,
                reduction=1-required/actual,projection=estimated)


def contrasts(pairs):
    """First row of each group is the point estimate. Preserve all 16 starts per pair."""
    x = np.array(pairs,dtype=float)
    if (x.shape!=(12,WIDTH) or not np.isfinite(x).all() or (x<0).any() or
            np.any(x[:,0]+x[:,1]>16) or np.any(x[:,6]>x[:,0]+x[:,1]) or
            np.any(x[:,2:4]>x[:,:2]) or np.any(x[:,4:6]>x[:,:2]) or
            np.any(x[:,[0,1,6]]%1) or np.any((x[:,2:4]*2)%1)):
        raise ValueError("Invalid paired evidence")
    draws = np.random.default_rng(9151).multinomial(6,[1/6]*6,size=(10000,2)).reshape(-1,12)
    n,m,a,b,u,v,_ = np.vstack([x.sum(0),draws@x]).T
    if min(n.min(),m.min())<=0:
        raise ValueError("Missing assignment in cluster resample")

    def interval(values):
        return dict(delta=float(values[0]),interval=np.quantile(values[1:],[.025,.975]).tolist())

    return dict(raw_triggered=interval(b/m-a/n), forecast_centered=interval(2*(b-v-a+u)/192),
                half_centered=interval(2*(b-.5*m-a+.5*n)/192),
                pre_action=[float(u[0]/n[0]),float(v[0]/m[0])])


def recompute(data):
    cells = data["cells"]
    if (len(cells)!=8 or {(r["pack"],r["foe"]) for r in cells}!={(p,f) for p in PACKS for f in FOES}
            or data["version"]!="counterplay-pilot-1"):
        raise ValueError("Broken pilot panel")
    pairs = np.zeros((12,WIDTH))
    for c in cells:
        block = np.array(c["pairs"],float)
        if (block.shape!=(6,WIDTH) or (block[:,:2].sum(1)>4).any() or (block<0).any()
                or np.any(block[:,2:4]>block[:,:2]) or np.any(block[:,4:6]>block[:,:2])
                or np.any(block[:,6]>block[:,0]+block[:,1]) or np.any(block[:,[0,1,6]]%1)
                or np.any(block[:,2:4]*2%1) or any(n<0 or type(n)!=int for n in c["wld"])
                or not np.isfinite(block).all() or c["usable"]!=24 or c["roles"]!=[12,12]
                or len(c["wld"])!=3 or sum(c["wld"])!=24
                or c["decisions"]!=c["verified"] or c["decisions"]<=0 or c["invalid"]):
            raise ValueError("Incomplete block or unverified outcome")
        start = 6*PACKS.index(c["pack"])
        pairs[start:start+6]+=block
    effects = contrasts(pairs)
    keep,take,_,_,_,_,switches = pairs.sum(0)
    decision = gate(int(keep+take),int(take),int(switches),data["p95_ms"],[c["seconds"] for c in cells])
    return dict(keep=int(keep),take=int(take),hits=int(keep+take),switches=int(switches),
                no_hit=192-int(keep+take), wld=[sum(c["wld"][i] for c in cells) for i in range(3)],
                decisions=sum(c["decisions"] for c in cells), effects=effects, **decision)


def portable(root=PUBLIC):
    files = read(root/"hashes.json")
    if (set(files)!={"summary.json","blocks.json"} or any(digest(root/k)!=h for k,h in files.items())):
        raise ValueError("Release changed")
    report = read(root/"summary.json")
    result = recompute(read(root/"blocks.json"))
    # Different NumPy builds can vary by a few ulps in the ratios of weighted sums.
    actual, expected = result.copy(), report["pilot"].copy()
    left, right = actual.pop("effects"), expected.pop("effects")
    if (actual!=expected or left.keys()!=right.keys() or
            not np.allclose(left["pre_action"],right["pre_action"],rtol=0,atol=1e-12)):
        raise ValueError("Unreproducible public results")
    for k in ("raw_triggered","forecast_centered","half_centered"):
        for field in ("delta","interval"):
            if not np.allclose(left[k][field],right[k][field],rtol=0,atol=1e-12):
                raise ValueError("Unreproducible pilot contrast")
    return result


if __name__=="__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--verify-local",action="store_true")
    args=cli.parse_args()
    if args.verify_local:
        from .counterplay_export import collect
        if collect()!=(read(PUBLIC/"blocks.json"),read(PUBLIC/"summary.json")):
            raise ValueError("Local inputs do not match release")
    print(json.dumps(portable(),indent=2,allow_nan=False))
