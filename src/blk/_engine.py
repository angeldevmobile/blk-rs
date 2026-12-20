"""Talks to `blk serve`, the engine that comes installed with Blake.

One engine process per Python process, started on first use. Orders go as one JSON
line on its standard input and answers come back the same way: no network, no ports.
"""

from __future__ import annotations

import atexit
import json
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any, Optional

from ._errors import BlkError, BlkNotFound, NoPro

NO_PRO_EXIT = 2


def _candidates() -> list[Path]:
    found: list[Path] = []
    if os.environ.get("BLK_PATH"):
        found.append(Path(os.environ["BLK_PATH"]))
    on_path = shutil.which("blk")
    if on_path:
        found.append(Path(on_path))
    if sys.platform == "win32":
        local = os.environ.get("LOCALAPPDATA")
        if local:
            found.append(Path(local) / "Blake" / "blk.exe")
        for root in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")):
            if root:
                found.append(Path(root) / "Blake" / "blk.exe")
    elif sys.platform == "darwin":
        found.append(Path("/Applications/Blake.app/Contents/MacOS/blk"))
        found.append(Path.home() / "Applications/Blake.app/Contents/MacOS/blk")
    else:
        found.append(Path("/usr/bin/blk"))
    return found


def find_blk() -> Path:
    for path in _candidates():
        if path.is_file():
            return path
    raise BlkNotFound(
        "blk was not found. Install Blake from https://blake.fluxtechsoft.com "
        "or set BLK_PATH to the full path of blk."
    )


class Engine:
    def __init__(self, path: Optional[Path] = None) -> None:
        self._path = path or find_blk()
        self._lock = threading.Lock()
        self._next = 0
        env = dict(os.environ)
        env.setdefault("BLK_LANG", "en")
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        self._proc = subprocess.Popen(
            [str(self._path), "serve"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            env=env,
            creationflags=flags,
        )

    def call(self, op: str, **fields: Any) -> Any:
        with self._lock:
            self._next += 1
            order = {"id": self._next, "op": op, **{k: v for k, v in fields.items() if v is not None}}
            try:
                self._proc.stdin.write(json.dumps(order) + "\n")
                self._proc.stdin.flush()
                line = self._proc.stdout.readline()
            except (BrokenPipeError, OSError):
                line = ""
            if not line:
                self._stopped()
            answer = json.loads(line)
        if not answer.get("ok"):
            raise BlkError(answer.get("error") or "blk failed")
        return answer.get("result")

    def _stopped(self) -> None:
        code = self._proc.wait(timeout=10)
        message = (self._proc.stderr.read() or "").strip()
        if code == NO_PRO_EXIT:
            raise NoPro(message or "blk is part of Blake Pro.")
        raise BlkError(message or f"blk stopped (exit code {code})")

    def close(self) -> None:
        if self._proc.poll() is None:
            try:
                self.call("quit")
            except BlkError:
                pass
            try:
                self._proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._proc.kill()


_engine: Optional[Engine] = None
_engine_lock = threading.Lock()


def engine() -> Engine:
    global _engine
    with _engine_lock:
        if _engine is None or _engine._proc.poll() is not None:
            _engine = Engine()
        return _engine


@atexit.register
def _close() -> None:
    if _engine is not None:
        _engine.close()
