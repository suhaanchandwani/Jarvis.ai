"""Small osascript helper shared by tools."""
import os
import subprocess
from typing import List, Optional, Tuple


def quiet_env():
    env = os.environ.copy()
    env["MallocStackLogging"] = "0"
    env["MallocNanoZone"] = "0"
    return env


def run(cmd, **kwargs):
    """subprocess.run that hides macOS malloc warnings from `open` / osascript."""
    kwargs.setdefault("env", quiet_env())
    kwargs.setdefault("start_new_session", True)
    if "capture_output" not in kwargs and "stderr" not in kwargs:
        kwargs["stderr"] = subprocess.DEVNULL
    if "capture_output" not in kwargs and "stdout" not in kwargs:
        kwargs["stdout"] = subprocess.DEVNULL
    return subprocess.run(cmd, **kwargs)


def osascript(source: str, args: Optional[List[str]] = None, timeout: int = 25,
              language: str = "AppleScript") -> Tuple[bool, str]:
    cmd = ["osascript", "-l", language, "-"]
    if args:
        cmd.extend(str(a) for a in args)
    try:
        p = subprocess.run(
            cmd, input=source, capture_output=True, text=True, timeout=timeout,
            env=quiet_env(), start_new_session=True,
        )
    except subprocess.TimeoutExpired:
        return False, "timed out"
    out = (p.stdout or "").strip()
    err = "\n".join(
        ln for ln in (p.stderr or "").splitlines()
        if "MallocStackLogging" not in ln and ln.strip()
    )
    if p.returncode != 0:
        return False, err or out or "AppleScript failed."
    return True, out
