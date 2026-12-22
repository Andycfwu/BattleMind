"""Local-only lifecycle for 9A.1. Avoid Windows TCP refusal backoff."""
import asyncio
import os
import subprocess

import psutil

from battlemind.environment import LocalServer, executable, healthcheck, process_env
from battlemind.comparison import ensure_closed


def owned(pid, port):
    listeners = [(c.pid,c.laddr.ip) for c in psutil.net_connections(kind="tcp")
                 if c.status == psutil.CONN_LISTEN and c.laddr.port == port]
    if listeners and listeners != [(pid,"127.0.0.1")]:
        raise RuntimeError("Unexpected listener owner or binding")
    return bool(listeners)


class PilotServer(LocalServer):
    """Same launch and inherited teardown. Verify PID and bind before connecting."""
    async def __aenter__(self):
        ensure_closed(self.port)
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self.log = self.log_path.open("x", encoding="utf-8")
        try:
            self.engine_log_dir.mkdir(parents=True, exist_ok=True)
            env = dict(process_env(), BATTLEMIND_LOG_DIR=str(self.engine_log_dir.resolve()))
            self.process = subprocess.Popen(
                [executable("node"),"pokemon-showdown","start","--skip-build",str(self.port)],
                cwd=self.showdown, env=env, stdout=self.log, stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name=="nt" else 0)
            async with asyncio.timeout(20):
                while self.process.poll() is None:
                    if owned(self.process.pid,self.port):
                        await healthcheck(self.port)
                        if "CRASH:" in self.log_path.read_text(encoding="utf-8"):
                            raise RuntimeError("Startup crash in server log")
                        return self
                    await asyncio.sleep(.08)
                raise RuntimeError("Server exited before handshake")
        except BaseException:
            await self.__aexit__(None,None,None)
            raise
