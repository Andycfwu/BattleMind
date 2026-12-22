"""8F simulator for design diagnostics only. No game or opponent simulation."""
import numpy as np

from .contracts import NAMES
from .model import contrast, fit, select, weights


def sample(rng, n, coverage, effect):
    """Repeated pair difficulty, independent observer contexts and two potential means."""
    block = np.repeat(rng.uniform(-.12,.12,n//128),128)
    x = rng.normal(size=(n,len(NAMES)))
    x[:,0] = np.where(x[:,0] > 0, 1., -1.)
    hit = rng.random(n) < coverage
    z = rng.integers(0,2,n)
    m = .5 + block + .10*np.sign(x[:,1])
    delta = effect*x[:,0] if effect > 0 else np.full(n,effect)
    r = (rng.random(n) < m + z*delta).astype(float)
    return x, hit, delta, contrast(z,r,m)*hit


def experiment(effect, coverage, n=512):
    """The true effect changes sign with a visible feature, or is uniformly zero/harmful."""
    rng = np.random.default_rng(8651)
    w = weights(2, 8652)
    changes, truth, vs_keep, vs_take, bias, enough = [], [], [], [], [], []
    for _ in range(n):
        x, hit, _, y = sample(rng,3072,coverage,effect)
        model = fit(x[hit],y[hit])
        x, hit, _, y = sample(rng,768,coverage,effect)
        t, _ = select(model.predict(x[hit]),y[hit])
        x, hit, delta, y = sample(rng,1536,coverage,effect)
        take = (model.predict(x)>t) & hit
        simple = (x[:,2] > .5) & hit
        gains = (take*y, (take.astype(float)-1)*y)
        vs_keep.append(gains[0].reshape(12,128).mean(1))
        vs_take.append(gains[1].reshape(12,128).mean(1))
        enough.append(min(take.sum(),(hit & ~take).sum()) >= 100 and ((take*1.-simple)*y).mean()>0)
        changes.append(take.mean())
        truth.append((take*delta).mean())
        bias.append((y-hit*delta).mean())

    def lower(blocks):
        estimates = np.array(blocks) @ w.T / 12
        return np.quantile(estimates,.025,axis=1)
    advanced = (lower(vs_keep)>0) & (lower(vs_take)>0) & enough
    return dict(effect=effect, repeats=n, advance_rate=float(advanced.mean()),
                override_fraction=float(np.mean(changes)), randomized_bias=float(np.mean(bias)),
                estimate=float(np.mean(vs_keep)), true_gain=float(np.mean(truth)))


def power_curve(coverage, n=1024):
    """One-sided success requires a positive lower two-sided 95% interval.
    Pooled 9B ITT includes no-hit zeros. 9C here measures direction vs one control only.
    """
    rng = np.random.default_rng(8653)
    # 7 packs, 6 pairs, 128 games per pair in 9B. Four packs with 48 games/arm/pair in 9C.
    out = {}
    for name,k,games in (("pooled_randomization",7,128),("final_two_arms",4,48)):
        w = weights(k,8654,2000)
        curves = {}
        base = rng.uniform(.32,.68,size=(n,6*k,1))
        for effect in (0.,.01,.02,.03,.04,.05,.06,.07,.08,.10):
            if k==7:
                # Draw joint counts without exploding per-turn memory.
                hit = rng.binomial(games,coverage,size=(n,6*k))
                b = rng.binomial(hit,.5)
                a = hit-b
                m = base[:,:,0]
                delta = 2*(rng.binomial(b,m+effect/coverage)-b*m-rng.binomial(a,m)+a*m)/games
            else:
                delta = (rng.binomial(games,base[:,:,0]+effect)-rng.binomial(games,base[:,:,0]))/games
            lo = np.quantile(delta @ w.T/(6*k),.025,axis=1)
            curves[str(effect)] = float(np.mean(lo>0))
        out[name] = dict(power=curves, first_80=next((float(d) for d,p in curves.items() if p>=.8),None))
    return out


def run(coverage):
    scenarios = [experiment(x,coverage) for x in (0.,-.10,.10,.20)]
    curves = power_curve(coverage)
    passed = (all(abs(e["randomized_bias"])<.01 for e in scenarios)
              and max(x["advance_rate"] for x in scenarios[:2])<=.05
              and scenarios[-1]["advance_rate"]>=.8
              and curves["pooled_randomization"]["power"]["0.05"]>=.8)
    return dict(scenarios=scenarios, curves=curves, passed=passed)
