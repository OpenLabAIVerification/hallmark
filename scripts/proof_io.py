"""Shared downloads, measurements and process limits for proof research."""

import os
import signal
import subprocess
import time
import urllib.request

from run_e2e import sha, write_json

from hallmark._worker import MAX_OPEN_FILES, limit_open_files

MEMORY_STOP = 4 * 1024**3


def require(condition, message):
    if not condition:
        raise ValueError(message)


def fetch(url, destination, expected, size):
    with urllib.request.urlopen(url, timeout=120) as source, destination.open("xb") as target:
        copied = 0
        while chunk := source.read(1024**2):
            copied += len(chunk)
            require(copied <= size, "download exceeds frozen size")
            target.write(chunk)
    require(copied == size and sha(destination) == expected, "download identity mismatch")


def summary(cost):
    return {
        k: cost[k]
        for k in ("elapsed_seconds", "max_rss_bytes", "user_seconds", "system_seconds", "exit_code")
    }


def process_group_rss(group):
    rows = subprocess.check_output(["/bin/ps", "-axo", "pgid=,rss="], text=True, timeout=5)
    total = 0
    for row in rows.splitlines():
        parts = row.split()
        require(len(parts) == 2, "invalid process monitor output")
        if int(parts[0]) == group:
            require(int(parts[1]) >= 0, "invalid process memory")
            total += int(parts[1]) * 1024
    return total


def bounded(args, folder, environment, seconds, *, cwd=None, memory_stop=MEMORY_STOP):
    """Bound compiler/worker descendants together; retain every failed attempt."""
    folder.mkdir()
    write_json(
        folder / "command.json",
        dict(argv=list(map(str, args)), seconds=seconds, max_open_files=MAX_OPEN_FILES),
    )
    start = time.monotonic()
    peak = 0
    failure = None
    with (folder / "output.log").open("x") as log:
        process = subprocess.Popen(
            list(map(str, args)),
            cwd=cwd,
            env=environment,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            preexec_fn=limit_open_files,
        )
        try:
            while process.poll() is None:
                peak = max(peak, process_group_rss(process.pid))
                require(peak <= memory_stop, "process-group memory limit")
                require(time.monotonic() - start <= seconds, "process-group time limit")
                time.sleep(0.25)
            require(process.returncode == 0, f"command exited {process.returncode}")
        except BaseException as error:
            failure = type(error).__name__
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
            raise
        finally:
            write_json(
                folder / "cost.json",
                dict(
                    exit_code=process.returncode,
                    seconds=time.monotonic() - start,
                    sampled_process_group_peak_rss_bytes=peak,
                    failure=failure,
                    memory_stop_bytes=memory_stop,
                    sample_seconds=0.25,
                ),
            )
