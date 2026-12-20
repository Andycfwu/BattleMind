"""One bounded pipe to a detached simulator. No files, opponent request or RNG returned."""
from contextlib import contextmanager
from dataclasses import replace
import json
import queue
import subprocess
import threading

from ..environment import ROOT, executable, process_env, sha256
from ..adapter import PublicTracker, _Seen, snapshot_request
from ..schema import DecisionSnapshot

ENGINE = ROOT/".local/pokemon-showdown"
WORKER = ROOT/"scripts/planning-sim.cjs"
_CURRENT = None


def engine_manifest():
    return {name:sha256(ENGINE/("dist/"+name+".js")) for name in (
        "sim/index","sim/battle","sim/battle-actions","sim/pokemon","sim/side","sim/prng","sim/team-validator",
        "data/mods/gen1/scripts","data/mods/gen1/conditions","data/mods/gen1/moves","data/rulesets")}


class Pipe:
    def __init__(self):
        self.process = subprocess.Popen([executable("node"),"--max-old-space-size=512",str(WORKER),str(ENGINE)],
                  cwd=ENGINE,env=process_env(),stdin=subprocess.PIPE,stdout=subprocess.PIPE)
        self.results = queue.Queue()
        self.counter = 0
        self.reader = threading.Thread(target=self._read,daemon=True)
        self.reader.start()

    def _read(self):
        for line in self.process.stdout:
            self.results.put(line)
        self.results.put(None)

    def call(self, op, **data):
        self.counter += 1
        message = json.dumps(dict(id=self.counter,op=op,**data),allow_nan=False,separators=(",",":")).encode()
        if len(message) > 65536:
            raise ValueError("Oversized simulation request")
        self.process.stdin.write(message+b"\n")
        self.process.stdin.flush()
        try:
            line = self.results.get(timeout=8 if op == "ready" else 2)
        except queue.Empty as exc:
            raise TimeoutError("Detached simulation timeout") from exc
        if not line or len(line) > 262144:
            raise ValueError("Detached simulator stopped or oversized message")
        packet = json.loads(line)
        if packet.get("id") != self.counter or "error" in packet:
            raise ValueError(packet.get("error","Detached simulation desynchronized"))
        return packet["result"]

    def close(self):
        try:
            self.process.stdin.close()
            if self.process.wait(timeout=3):
                raise RuntimeError("Detached simulation failed")
        finally:
            if self.process.poll() is None:
                self.process.kill()
                self.process.wait(timeout=3)
            self.reader.join(timeout=2)
            self.process.stdout.close()


def worker():
    if _CURRENT is None:
        raise RuntimeError("Search requires a scoped detached simulator")
    return _CURRENT


@contextmanager
def local_worker():
    # A single sequential campaign can reuse one worker. Each root clears pending nodes.
    global _CURRENT
    if _CURRENT is not None:
        yield _CURRENT
        return
    pipe = Pipe()
    try:
        expected = json.loads((ROOT/"configs/versions.json").read_bytes())
        if pipe.call("ready") != dict(gen=1,node=expected["node"],protocol=1):
            raise ValueError("Unexpected simulator version")
        _CURRENT = pipe
        yield pipe
    finally:
        _CURRENT = None
        pipe.close()


def project(root: DecisionSnapshot, item, prefix=()) -> DecisionSnapshot:
    """Replay only the observer channel. Preserve absent, already-fainted own slots."""
    if item["score"] is not None:
        raise ValueError("Terminal has no next request")
    tracker = PublicTracker()
    tracker.role = "p1"
    tracker.team_sizes["p2"] = root.opponent_team_size
    tracker.own_slots = {f"p1:U{p.slot}":p.slot for p in root.own_team}
    tracker.own_boosts = {f"p1:U{p.slot}":dict(p.boosts) for p in root.own_team}
    tracker.seen = {f"p2:R{p.slot}":_Seen(p.species,p.health,p.status,p.active,list(p.moves),dict(p.boosts))
                    for p in root.opponent_revealed}
    tracker.turn = root.turn
    for line in (*prefix,*item["lines"]):
        if line.startswith(("|split|","|request|","|player|","|choice|")):
            raise ValueError("Non-observer simulation channel")
        tracker.feed(line.split("|"))
    if tracker.turn != item["turn"] or tracker.turn != root.turn + (2 if prefix else 1):
        raise ValueError("Incorrect simulated turn")
    request = dict(item["request"],rqid=tracker.turn)
    projected,_ = snapshot_request(request,tracker.turn,tracker)
    absent = tuple(p for p in root.own_team if not p.health.current)
    party = tuple(sorted((*projected.own_team,*absent),key=lambda p:p.slot))
    if ([(m.species,m.slot) for m in party] != [(m.species,m.slot) for m in root.own_team]
            or projected.opponent_unseen is None or projected.opponent_unseen < 0
            or any(p.health.current and p.health.maximum not in (48,100)
                   for p in projected.opponent_revealed)
            or len(set(p.species for p in projected.opponent_revealed)) != len(projected.opponent_revealed)):
        raise ValueError("Projection changed observer roster")
    return replace(projected,own_team=party,public_history=root.public_history+projected.public_history)
