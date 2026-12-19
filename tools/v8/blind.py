"""Private task bank. The public package contains no test generator or answer key."""

import json
import os
import re
import secrets
import shutil
import subprocess
import sys
from pathlib import Path

from v6.seal import digest, encode, private, require, sha, unique

TRACKS = ("protocol", "controller", "device", "eda", "fab", "hbm")
VERSION = b"dram-bench/function/0.8.0"
PREFIX = """Implement one deterministic JavaScript function solve(x) for the DRAM engineering contract below. Return only source code, no prose. Standard ECMAScript, no modules, tools, I/O, external packages or global state. One invocation per fresh VM, 8 MiB, 50 ms CPU. All input integers and intermediate calculations fit exact JS integers. Return exactly the specified JSON value; array order matters. Work only from this contract. All limits are inclusive unless specified.\n"""
WORKER = Path(__file__).with_name("worker.py").resolve()


def prompt(item):
    return (
        PREFIX
        + item["brief"]
        + "\nPublic examples [input, expected output]:\n"
        + encode(item["examples"]).decode()
    )


def guest(src, inputs):
    cmd = [sys.executable, "-I", "-B", str(WORKER)]
    if sys.platform == "linux" and shutil.which("bwrap"):
        b = [
            "bwrap",
            "--unshare-all",
            "--die-with-parent",
            "--new-session",
            "--dev",
            "/dev",
            "--tmpfs",
            "/tmp",
        ]
        for d in dict.fromkeys(
            ["/usr", "/lib", "/lib64", sys.prefix, sys.base_prefix, str(WORKER)]
        ):
            if Path(d).exists():
                require(d != "/")
                b += ["--ro-bind", d, d]
        cmd = b + cmd
    elif sys.platform != "darwin":
        raise RuntimeError("guest sandbox unavailable")
    try:
        proc = subprocess.run(
            cmd,
            check=False,
            input=encode({"src": src, "inputs": inputs}),
            capture_output=True,
            timeout=8,
            cwd="/",
            env={"PATH": "/usr/bin:/bin"},
        )
    except subprocess.TimeoutExpired:
        return {"error": "guest timeout"}
    if proc.returncode < 0:
        return {"error": "guest resource limit"}
    if proc.returncode:
        raise RuntimeError(
            "guest startup or interpreter failure: "
            + proc.stderr.decode(errors="replace")[:280]
        )
    return json.loads(proc.stdout)


def grade(item, src):
    bad = {"passed": False, "correct": 0, "total": len(item["checks"])}
    if type(src) != str or len(src) > 32000:
        return dict(bad, error="invalid source")
    src = src.strip()
    block = re.fullmatch(
        r"`{3}(?:javascript|js)?\s*\n(.*?)\n`{3}", src, re.DOTALL | re.IGNORECASE
    )
    if block:
        src = block[1]
    rows = item["examples"] + item["checks"]
    data = guest(src, [x for x, _ in rows])
    if "error" in data:
        return dict(bad, error=data["error"])
    require(len(data["outputs"]) == len(rows))
    hits = [encode(y) == encode(z) for (_, y), z in zip(rows, data["outputs"])]
    n = len(item["examples"])
    return {
        "passed": all(hits),
        "correct": sum(hits[n:]),
        "total": len(rows) - n,
        "examples": sum(hits[:n]),
    }


def validate(items):
    require(items and len({i["family"] for i in items}) == len(items))
    require(len({i["brief"].casefold().strip() for i in items}) == len(items))
    for item in items:
        require(
            set(item) == {"track", "family", "brief", "examples", "checks", "reference"}
        )
        require(
            item["track"] in TRACKS
            and item["family"].strip()
            and len(item["brief"]) >= 60
        )
        checks = item["checks"]
        rows = item["examples"] + checks
        require(2 <= len(item["examples"]) <= 4 and 24 <= len(checks) <= 128)
        require(len({digest(x) for x, y in rows}) == len(rows))
        require(len({digest(y) for x, y in checks}) >= 2)
        require(
            len(prompt(item).encode()) <= 4400
            and grade(item, item["reference"])["passed"]
        )


def exclusive(path, data):
    with os.fdopen(
        os.open(path, os.O_WRONLY | os.O_EXCL | os.O_CREAT, 0o600), "wb"
    ) as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def seal(items, batch, key):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    batch, key = private(batch), private(key)
    require(not batch.exists() and not key.exists() and batch != key)
    validate(items)
    task_map = {secrets.token_hex(16): x for x in items}
    secret = secrets.token_bytes(32)
    nonce = secrets.token_bytes(12)
    encrypted = nonce + AESGCM(secret).encrypt(nonce, encode(task_map), VERSION)
    exclusive(key, secret)
    exclusive(batch, encrypted)
    return sha(encrypted)


def opened(batch, key, pin):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    batch, key = private(batch), private(key)
    require(key.stat().st_mode & 0o077 == 0)
    data = batch.read_bytes()
    require(sha(data) == pin)
    return json.loads(
        AESGCM(key.read_bytes()).decrypt(data[:12], data[12:], VERSION),
        object_pairs_hook=unique,
    )
