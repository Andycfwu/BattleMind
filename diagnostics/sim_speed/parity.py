"""Full 9A.1 audit with the optimized inference path and a warm detached simulator."""
from contextlib import closing
from pathlib import Path
from time import monotonic
from unittest.mock import patch

import torch

from ..counterplay import player
from ..phase7_data import preflight
from ..throughput import profile as baseline
from . import capture, profile, session

OUT = capture.ROOT/"runs/sim-parity-9a2-1"


def screening(old_seconds, fresh, warm):
    # One simulation stream per live cell and another for the independent replay.
    return (old_seconds-2*(fresh-warm))/8


def parity():
    start = monotonic()
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    OUT.mkdir(exist_ok=False)
    cells = capture.verify()
    _,source = baseline.verify()
    _,vocab = preflight()
    blocks = profile.inputs()
    result = capture.read(profile.OUT/"profile.json")
    if (result["manifest"]!=profile.PIN or result["stage"]["nodes"]!=17719
            or any(capture.digest(profile.HERE/k)!=v for k,v in result["source"].items())):
        raise ValueError("Changed timing inputs")
    old = capture.read(capture.PANEL.parent/"report.json")["summary"]["cell_seconds"]
    prediction = screening(sum(old),**result["totals"])
    metrics, times = [], []
    with closing(session.Session()) as warm, patch.object(player,"replay_choices",session.replay), \
            patch.object(baseline,"PANEL",capture.PANEL):
        for i,(cell,b) in enumerate(zip(cells,blocks,strict=True)):
            if monotonic()-start>300:
                raise TimeoutError("Parity deadline")
            with warm.block(last=i==7):
                row, latency = baseline.measure(cell,source,vocab,True)
            if row["count"]!=b["count"]:
                raise ValueError("Coverage mismatch")
            metrics.append(row)
            times.extend(latency)
            print(cell.name,row,flush=True)
    capture.verify()
    counts = [sum(b[k] for b in metrics) for k in ("count","other","hits")]
    p95 = float(baseline.np.percentile(times,95))*1000
    passed = counts==[6471,6603,169] and prediction<=baseline.TARGET and p95<50 and warm.closed
    capture.write(OUT/"parity.json",dict(blocks=metrics,counts=counts,p95=p95,projected=prediction,
        passed=passed,source=capture.digest(Path(__file__)),profile=capture.digest(profile.OUT/"profile.json"),
        seconds=monotonic()-start))
    print(passed,counts,p95,prediction)


if __name__=="__main__":
    parity()
