"""Two strictly sequential, independently warmed detached Showdown processes."""
from contextlib import contextmanager
from dataclasses import asdict
from unittest.mock import patch

from battlemind import runner
from battlemind.adapter import resolve_action
from battlemind.planning import bridge
from battlemind.schema import snapshot_from_dict


class Session:
    """Only the process survives a block. No results or pending branches survive it."""
    def __init__(self):
        self.manager = self.pipe = None
        self.active = self.closed = False
        self.blocks = 0

    def close(self):
        if self.closed:
            return
        self.closed = True
        if self.manager:
            try:
                self.manager.__exit__(None,None,None)
            finally:
                bridge._CURRENT = None
            if self.pipe.process.poll()!=0 or self.pipe.reader.is_alive():
                raise RuntimeError("Detached simulator did not exit cleanly")

    @contextmanager
    def block(self, last=False):
        if self.active or self.closed or bridge._CURRENT is not None:
            raise RuntimeError("Detached simulator lease conflict")
        self.active = True
        try:
            if self.pipe is None:
                # The original context owns the version handshake and teardown.
                manager = bridge.local_worker()
                self.pipe = manager.__enter__()
                self.manager = manager
            else:
                bridge._CURRENT = self.pipe
            if self.pipe.process.poll() is not None:
                raise RuntimeError("Detached simulator exited between blocks")
            yield self.pipe
            # Existing protocol clears and destroys even unexpanded siblings.
            if self.pipe.call("expand",edges=[],more=False)!=[]:
                raise ValueError("Unexpected continuation on reset")
            self.blocks += 1
        except BaseException:
            self.close()
            raise
        finally:
            bridge._CURRENT = None
            self.active = False
        if last:
            self.close()


def replay(rows, models, make, cfg):
    """Same as player.replay_choices with process exit checked by Session.close."""
    agents, count = {}, 0
    bridge.worker()
    for row in rows:
        if row["player"]!="a":
            continue
        i = row["match"]
        if i not in agents:
            agents[i] = make(cfg.agent_a,runner.policy_seed(cfg.seed,i,"a"),checkpoint=models)
        obs = snapshot_from_dict(row["observation"])
        record = agents[i].act(obs)
        if (record.chosen_action!=row["chosen_action"] or asdict(record)!=row["policy_evaluation"]
                or resolve_action(record.chosen_action,obs,row["legal_mapping"])!=row["command"]):
            raise ValueError("Trial replay mismatch")
        count += 1
    return count
