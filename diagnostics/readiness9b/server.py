"""One startup deadline, two verified handshakes, zero retries."""
import asyncio
from contextlib import contextmanager
import json
import os
import re
import subprocess
from time import monotonic

from websockets.asyncio.client import connect

from battlemind.comparison import ensure_closed
from battlemind.environment import LocalServer, executable, process_env
from ..throughput.server import owned

PORT = 8000
STARTUP = 20
CHECKS = ("server", "runner")
ENDPOINT = f"ws://127.0.0.1:{PORT}/showdown/websocket"


class Direct(connect):
    def process_redirect(self, exc):
        return exc  # Never follow a redirect away from the verified listener.


class Room(LocalServer):
    """The runner calls confirm once after entering the server context."""

    @contextmanager
    def stage(self, name):
        start = monotonic()
        error = None
        try:
            if name != "cleanup" and start >= self.deadline:
                raise TimeoutError("startup deadline")
            yield
            if name != "cleanup" and monotonic() >= self.deadline:
                raise TimeoutError("startup deadline")
        except BaseException as exc:
            error = type(exc).__name__
            if isinstance(exc, Exception):
                raise RuntimeError(f"{name} failed ({error}) after {monotonic()-start:.3f}s") from exc
            raise
        finally:
            self.trace.append(dict(stage=name,seconds=monotonic()-start,error=error))

    def require_owner(self):
        if self.process.poll() is not None or not owned(self.process.pid, self.port):
            raise RuntimeError("Showdown listener lost")
        if "CRASH:" in self.log_path.read_text(encoding="utf8"):
            raise RuntimeError("Showdown crash")

    async def handshake(self, name):
        # No nested 3 s open or 5 s challenge cutoffs. All operations spend
        # the same remaining time, including a clean WebSocket close.
        ws = None
        try:
            with self.stage(name+".open"):
                self.require_owner()
                async with asyncio.timeout_at(self.end):
                    ws = await Direct(ENDPOINT, proxy=None, open_timeout=None, close_timeout=None)
            with self.stage(name+".challenge"):
                async with asyncio.timeout_at(self.end):
                    for _ in range(10):
                        message = await ws.recv()
                        if any(re.fullmatch(r"\|challstr\|[0-9]+\|[0-9a-f]{256}", line)
                               for line in message.splitlines()):
                            break
                    else:
                        raise ValueError("Missing Showdown challenge")
            with self.stage(name+".close"):
                async with asyncio.timeout_at(self.end):
                    await ws.close()
                if ws.close_code != 1000:
                    raise ValueError("Unclean WebSocket close")
                self.require_owner()
        except BaseException:
            if ws is not None:
                ws.transport.abort()
            raise

    async def __aenter__(self):
        if self.port != PORT:
            raise ValueError("Unexpected port")
        ensure_closed(PORT)
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self.log = self.log_path.open("x", encoding="utf8")
        self.trace = []
        self.deadline = monotonic()+STARTUP
        self.end = asyncio.get_running_loop().time()+STARTUP
        self.confirmed = False
        try:
            with self.stage("spawn"):
                self.engine_log_dir.mkdir(parents=True, exist_ok=True)
                env = dict(process_env(), BATTLEMIND_LOG_DIR=str(self.engine_log_dir.resolve()))
                self.process = subprocess.Popen(
                    [executable("node"),"pokemon-showdown","start","--skip-build",str(PORT)],
                    cwd=self.showdown, env=env, stdout=self.log, stderr=subprocess.STDOUT,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name=="nt" else 0)
            with self.stage("listener"):
                async with asyncio.timeout_at(self.end):
                    while not owned(self.process.pid, PORT):
                        if self.process.poll() is not None:
                            raise RuntimeError("Showdown exited before binding")
                        await asyncio.sleep(.08)
            await self.handshake(CHECKS[0])
            return self
        except BaseException:
            await self.__aexit__()
            raise

    async def confirm(self, port):
        if port != PORT or self.confirmed:
            raise RuntimeError("Unexpected confirmation")
        await self.handshake(CHECKS[1])
        self.confirmed = True

    async def __aexit__(self, *args):
        try:
            with self.stage("cleanup"):
                await super().__aexit__(*args)
                ensure_closed(PORT)
        finally:
            self.log.close()
            with self.log_path.with_name("startup.json").open("x",encoding="utf8") as file:
                json.dump(dict(pid=self.process.pid if self.process else None,
                               confirmed=self.confirmed,trace=self.trace),file,indent=2)


def validate(record):
    expected = ["spawn","listener",*(f"{name}.{part}" for name in CHECKS
                for part in ("open","challenge","close")),"cleanup"]
    steps = record["trace"]
    if (record["confirmed"] is not True or not record["pid"]
            or [s["stage"] for s in steps]!=expected
            or any(s["error"] is not None or not 0<=s["seconds"]<STARTUP for s in steps)
            or sum(s["seconds"] for s in steps[:-1])>=STARTUP):
        raise ValueError("Incomplete startup proof")
