"""Use pinned verifier programs. Never equate a process return code with a task pass."""

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from . import chip as chipbench
from .source import (
    ROOT,
    SI,
    V,
    cv,
    digest,
    dram,
    load,
    need,
    nv,
    public,
    seal,
    targets,
)


class Blocked(Exception):
    pass


def machine(work):
    v = V / "mac-tools"
    return {
        "PATH": os.environ["PATH"],
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONNOUSERSITE": "1",
        "HOME": str(work),
        "TMPDIR": str(work),
        "PIP_NO_INDEX": "1",
        "PIP_TARGET": str(work / "deps"),
        "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
        "LANG": "en_US.UTF-8",
        "OMP_NUM_THREADS": "1",
        "OPENBLAS_NUM_THREADS": "1",
        "MKL_NUM_THREADS": "1",
        "MAKEFLAGS": "-j1",
        "SILICONBENCH_TOOLS": os.environ.get("SILICONBENCH_TOOLS", str(v)),
        "SILICONBENCH_NANGATE45": str(SI / "environments/pdk/Nangate45"),
    }


def shield(argv, w, env):
    """Untrusted submissions only execute inside a restricted child process."""
    if sys.platform == "darwin":
        read = [
            str(Path(p).resolve())
            for p in (
                "/System",
                "/Library/Developer",
                "/bin",
                "/sbin",
                "/usr",
                "/opt/homebrew",
                sys.prefix,
                V / "iv11",
                V / "mac-tools",
                V / "isolated-tools",
                V / "eda",
                V / "oss-cad-suite",
                SI,
                ROOT / "vault/v7/OpenSTA/build",
                ROOT.parent / "tmp/tools7",
                w,
            )
        ]
        policy = (
            '(version 1)(allow default)(deny network* file-write*)(deny file-read* (subpath "/Users") (subpath "/Volumes") (subpath "/private/tmp") (subpath "/private/var/folders") (subpath "/private/var/root") (subpath "/private/var/run") (subpath "/private/var/log"))(allow file-read-metadata)(allow file-read-data (literal "/private/tmp"))(allow file-read* (subpath "/private/var/db/dyld") (subpath "/System/Volumes/Preboot/Cryptexes") (subpath "/private/var/db/timezone"))(allow file-read* '
            + "".join("(subpath " + json.dumps(p) + ")" for p in read)
            + '(subpath "/dev")(subpath "/private/etc"))(allow file-write* (subpath '
            + json.dumps(str(w))
            + ')(literal "/dev/null"))(deny network*)'
        )
        return ["/usr/bin/sandbox-exec", "-p", policy, *argv]
    if sys.platform.startswith("linux") and shutil.which("bwrap"):
        cmd = [
            "bwrap",
            "--unshare-all",
            "--die-with-parent",
            "--new-session",
            "--proc",
            "/proc",
            "--dev",
            "/dev",
            "--tmpfs",
            "/tmp",
        ]
        for p in dict.fromkeys(
            [
                "/usr",
                "/bin",
                "/sbin",
                "/lib",
                "/lib64",
                "/opt",
                sys.prefix,
                str(SI),
                env["SILICONBENCH_TOOLS"],
            ]
        ):
            if Path(p).exists():
                cmd += ["--ro-bind", p, p]
        return [*cmd, "--bind", str(w), str(w), "--chdir", str(w), "--", *argv]
    raise Blocked("no_isolation")


def run(argv, w, timeout=120, protect=False):
    env = machine(w)
    args = [str(s) for s in argv]
    wheel = V / "wheels/aes-1.2.0-py3-none-any.whl"
    if "verifier.py" in str(args[1:2]) and wheel.exists() and not protect:
        need(
            cv.sha(wheel)
            == "0290afcf2ad8382ba9bc345274252f04c5207980befffbb4463d5fbcc7310f2a",
            "unexpected dependency",
        )
        env.update(PIP_FIND_LINKS=str(wheel.parent), PYTHONPATH=str(wheel))
        # Some heavy services set PYTHONPATH=/src. Supply a private pytest entry point.
        if "--src-root" in args:
            bindir = w / "host-bin"
            bindir.mkdir()
            test = bindir / "pytest"
            test.write_text(
                "#!"
                + sys.executable
                + "\nimport sys\nsys.path.insert(0,"
                + repr(str(wheel))
                + ")\nimport pytest\nsys.exit(pytest.console_main())\n"
            )
            test.chmod(0o700)
            env["PATH"] = str(bindir) + os.pathsep + env["PATH"]
    if protect:
        if (V / "isolated-tools").is_dir() and env["SILICONBENCH_TOOLS"] == str(
            V / "mac-tools"
        ):
            env["SILICONBENCH_TOOLS"] = str(V / "isolated-tools")
        args = shield(args, w, env)
    with tempfile.TemporaryFile(dir=w) as log:
        p = subprocess.Popen(
            args,
            cwd=w,
            stdout=log,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            env=env,
            start_new_session=True,
        )
        try:
            p.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            p.wait()
            raise Blocked("timeout")
        log.seek(max(0, log.tell() - 65536))
        text = log.read().decode(errors="replace")
    if p.returncode < 0 and not text:
        raise Blocked("process_signal")
    if "sandbox_apply:" in text or "bwrap:" in text:
        raise Blocked("isolation_unavailable")
    return p.returncode, text


def apply_files(root, allowed, answer):
    need(
        isinstance(answer, dict) and answer and set(answer) <= set(allowed),
        "undeclared edit or missing files",
    )
    for name, body in answer.items():
        need(
            type(name) == str
            and all(t not in ("", ".", "..", ".git") for t in name.split("/"))
            and "\\" not in name,
            "unsafe path",
        )
        dest = root / name
        need(
            dest.resolve() == dest
            and dest.is_relative_to(root)
            and type(body) == str
            and len(body.encode()) <= 2048000,
            "unsafe content or symlink",
        )
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(body)


def sv_source(body):
    if not isinstance(body, str) or len(body.encode()) > 512000:
        raise ValueError("expected RTL text")
    if re.search(
        r"(?i)\$\s*(?:system|fopen|readmem\w*|writemem\w*|display|write|monitor|strobe|finish|stop|fatal|dump\w*)\b|\x60\s*include|DPI\s*-|\b(?:bind|force|release)\b",
        body,
    ):
        raise Blocked("policy_review")
    return body


def grade_text(x, response):
    # No LLM configuration or network scoring. Report both original metrics.
    _, _, m = nv()
    from src.repository import Repository

    cat = int(x["categories"][0][3:])
    need(cat in (6, 8, 9, 10), "not a comprehension task")
    ref = x["output"]["response"]
    need(type(response) == str and type(ref) == str)
    with tempfile.TemporaryDirectory() as d:
        engine = Repository(d, 1, {}, {}, {}, manage_network=False)
        entries, errors = engine.sbj(response, ref, cat)
    if errors == 3 or len(entries) != 2:
        raise Blocked("metric_undefined")
    bleu = m.calculate_BLEU(response, ref, engine.n_gram)
    rouge = m.calculate_ROUGE(response, ref, engine.n_gram)
    need(errors == (bleu <= engine.bleu_th) + (rouge <= engine.rouge_th))
    return {
        "metric": "BLEU-2",
        "value": bleu,
        "rouge2": rouge,
        "dual_pass": errors == 0,
        "category": cat,
        "mode": "lexical" if cat in (6, 8) else "lexical_only_no_llm_judge",
    }


def tb_result(kind, text):
    if kind == "chipbench":
        pairs = re.findall(r"(?m)^\s*Mismatches:\s*(\d+) in (\d+) samples\s*$", text)
        if len(pairs) != 1 or int(pairs[0][1]) <= 0:
            raise Blocked("no_sample_verdict")
        return int(pairs[0][0]) == 0
    success = re.findall(r"(?im)^\s*=+\s*Your Design Passed\s*=+\s*$", text)
    bad = re.search(
        r"(?i)=+\s*(?:test completed with|error|failed)|^HARD ", text, re.MULTILINE
    )
    if len(success) == 1 and not bad:
        return True
    if bad and not success:
        return False
    raise Blocked("no_unique_verdict")


def rtl(card, w, answer=None, defer=False):
    kind, _, p = card
    chip = kind == "chipbench"
    if chip:
        b = p.name.removesuffix("_prompt.txt")
        ref = p.with_name(b + "_ref.sv").read_text()
        test = p.with_name(b + "_test.sv")
        candidate = chipbench.reference(p.read_text(), ref, test.read_text())
        (w / "reference.sv").write_text(ref)
    else:
        test = p.parent / "testbench.v"
        (ref,) = p.parent.glob("verified_*.v")
        candidate = re.sub(r"\bverified_(\w+)", r"\1", ref.read_text())
        alias = {
            "adder_pipe_64bit": "adder_64bit",
            "multi_pipe_4bit": "multi_pipe",
        }.get(p.parent.name)
        if alias:
            candidate = re.sub(r"\b" + alias + r"\b", p.parent.name, candidate)
        for q in p.parent.iterdir():
            if q.is_file() and q not in (ref, p, test):
                shutil.copyfile(q, w / q.name)
    if answer is not None:
        need(isinstance(answer, dict) and set(answer) == {"candidate.sv"})
        candidate = sv_source(answer["candidate.sv"])
    (w / "candidate.sv").write_text(candidate)
    shutil.copyfile(test, w / "test.sv")
    iv = Path(os.environ.get("DRAM_IV_DIR", str(V / "iv11/bin")))
    ivtool = lambda tool: str(iv / tool) if (iv / tool).exists() else tool
    compile_args = [ivtool("iverilog"), "-g2012", "-o", "sim.vvp"] + (
        [
            "-Wall",
            "-Winfloop",
            "-Wno-timescale",
            "-s",
            "tb",
            "candidate.sv",
            "test.sv",
            "reference.sv",
        ]
        if chip
        else ["candidate.sv", "test.sv"]
    )
    rc, build = run(compile_args, w, 30, answer is not None)
    if rc:
        return dict(
            status="compile_error",
            log_hash=digest(build),
            detail=build[:450],
            **({"_analysis": [candidate, build]} if chip else {}),
        )
    rc, out = run([ivtool("vvp"), "sim.vvp"], w, 30, answer is not None)
    if rc:
        raise Blocked("simulation_exit")
    if chip:
        r = {
            "_analysis": [candidate, build + out],
            "log_hash": digest(build + out),
            "status": "analyze",
        }
        if answer is not None and not defer:
            analyze({"task": r})
        return r
    try:
        passed = tb_result(kind, out)
    except Blocked as e:
        return {"status": str(e), "log_hash": digest(out), "detail": out[-300:]}
    return {"status": "verdict", "passed": passed, "log_hash": digest(out)}


def analyze(rows):
    codes = chipbench.score({k: r["_analysis"] for k, r in rows.items()})
    for k, r in rows.items():
        _src, log = r.pop("_analysis")
        r["upstream_code"] = codes[k]
        if r["status"] == "analyze":
            try:
                passes = tb_result("chipbench", log)
            except Blocked:
                r["status"] = "no_sample_verdict"
                continue
            if passes != (codes[k] == "."):
                r["status"] = "verdict_disagreement"
                continue
            r.update(status="verdict", passed=passes)


def seed_ids(row, seeds):
    """Some original graders emit only stages or metrics, without a seed ID."""
    reports = row.get("seed_results", [])
    need(type(reports) == list and len(reports) <= len(seeds), "extra seed reports")
    ids = []
    for expected, r in zip(seeds, reports, strict=False):
        require_id = r.get("seed")
        if require_id is not None:
            need(
                type(require_id) == int and require_id == expected,
                "unexpected explicit seed",
            )
        text = " ".join(str(r.get(field, "")) for field in ("detail", "reason"))
        found = re.search(r"\bseed\s*[=: ]\s*(\d+)", text, re.IGNORECASE)
        if found:
            need(int(found[1]) == expected, "unexpected seed in upstream log")
            require_id = expected
        ids.append(require_id)
    return ids


def silicon(card, w, answer):
    p = card[2]
    dest = w / "solution"
    apply_files(dest, public(card)["paths"], answer)
    logs = w / "logs"
    rc, _out = run([p / "tests/test.sh", dest, logs], w, 1200, True)
    if rc or not (logs / "reward.json").is_file():
        raise Blocked("missing_reward")
    r = load(logs / "reward.json")
    need(r["task_id"] == p.name)
    if r.get("verdict") not in ("PASS", "FAIL"):
        raise Blocked("invalid_reward")
    if r.get("reward") != int(r["verdict"] == "PASS"):
        raise Blocked("inconsistent_reward")
    if r["verdict"] == "PASS":
        from .source import DATA

        seeds = next(
            x["seeds"]
            for x in load(DATA / "catalog.json")
            if x["id"] == "silicon/" + p.name
        )
        try:
            seed_ids(r, seeds)
        except ValueError as err:
            raise Blocked("inconsistent_seeds") from err
        if len(r.get("seed_results", [])) != len(seeds) or not all(
            x["verdict"] == "PASS" for x in r["seed_results"]
        ):
            raise Blocked("incomplete_seeds")
    return {
        "status": "verdict",
        "passed": bool(r["reward"] == 1 and r["verdict"] == "PASS"),
        "log_hash": seal(r),
        "stage": r.get("stage", "done"),
        "detail": r.get("reason", "")[-2400:],
    }


def cvdp(card, w, answer=None, *, seconds=150):
    h, _, _ = nv()
    _kind, _n, x = card
    try:
        base = h.convert_task(x, w / "task", "no_commercial")
    except ValueError as exc:
        stage = (
            "repository_unsupported"
            if "gitlinks" in str(exc)
            else "native_compose_required"
        )
        return {"status": stage, "detail": str(exc)[:160]}
    return execute_cvdp(card, w, answer, base, seconds=seconds)


def execute_cvdp(card, w, answer, base, *, seconds=150):
    h, _, _ = nv()
    kind = card[0]
    test = base / "tests"
    code = base / "environment/workspace/code"
    log = w / "logs"
    if answer is not None:
        apply_files(code, targets(card), answer)
    cmd = [
        sys.executable,
        test / "verifier.py",
        "--plan",
        test / h.PLAN_NAME,
        "--code-root",
        code,
        "--tests-root",
        test,
        "--log-dir",
        log,
    ]
    if kind == "heavy":
        cmd += ["--src-root", w / "src", "--rundir-root", w / "rundir"]
    rc, text = run(cmd, w, seconds, answer is not None)
    if rc or not (log / "reward.json").is_file():
        return {
            "status": "verifier_error",
            "log_hash": digest(text),
            "detail": text[-350:],
        }
    r = load(log / "reward.json")
    need(r["reward"] in (0, 1))
    if (
        not (log / "commands.jsonl").is_file()
        or not (log / "commands.jsonl").stat().st_size
    ):
        raise Blocked("missing_command_receipt")
    status = "verdict"
    if not r["reward"] and re.search(
        r"(ModuleNotFoundError|command not found|No module named|[Pp]ermission denied|[Oo]peration not permitted|cannot import name|INTERNALERROR|unrecognized arguments)",
        text,
    ):
        status = "environment_error"
    return {
        "status": status,
        "passed": bool(r["reward"]) if status == "verdict" else None,
        "log_hash": digest(text),
        "detail": text[-370:] if not r["reward"] else "",
    }


def evaluate(card, answer, defer=False):
    need(answer is not None, "answer required")
    k = card[0]
    with tempfile.TemporaryDirectory(
        dir="/private/tmp" if sys.platform == "darwin" else None
    ) as d:
        w = Path(d).resolve()
        if k == "qa":
            return dict(status="metric", **grade_text(card[2], answer))
        if k == "silicon":
            return silicon(card, w, answer)
        if k in ("chipbench", "rtllm"):
            r = rtl(card, w, answer, defer)
            if "_analysis" in r and not defer:
                analyze({"task": r})
            return r
        if k in ("code", "heavy"):
            return cvdp(card, w, answer)
        raise Blocked("commercial_license_required")


def drams():
    lock = load(dram.LOCK)
    archive = dram.check_archive(lock)
    with tempfile.TemporaryDirectory() as d:
        from .source import unpack

        base = Path(d).resolve() / "upstream"
        unpack(archive, base)
        env = machine(base)
        env["PYTHONPATH"] = str(base) + os.pathsep + str(ROOT / "tools")
        z = subprocess.run(
            [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q", "tests"],
            cwd=base,
            env=env,
            capture_output=True,
            text=True,
            timeout=150,
            check=True,
        )
        need(re.search(r"\b10 passed\b", z.stdout), "upstream test count")
        y = subprocess.run(
            [sys.executable, "-m", "v20.trace"],
            cwd=base,
            env=env,
            capture_output=True,
            input=json.dumps(lock["profiles"]),
            text=True,
            timeout=900,
            check=True,
        )
        r = dram.report(lock, json.loads(y.stdout))
        need(r == load(dram.REPORT), "DRAM observations drift")
        return {k: v for k, v in r.items() if k != "rows"} | {"replay_sha256": seal(r)}


heavy_lock = threading.Lock()


def control(item):
    k, card = item
    kind, _, x = card
    row = {
        "id": k,
        "control": {"qa": "identity", "code": "starter", "heavy": "starter"}.get(
            kind, "reference"
        ),
    }
    try:
        with tempfile.TemporaryDirectory() as d:
            w = Path(d).resolve()
            if kind == "qa":
                r = dict(status="metric", **grade_text(x, x["output"]["response"]))
                r["empty_value"] = grade_text(x, "")["value"]
            elif kind == "heavy":
                with heavy_lock:
                    r = cvdp(card, w)
            elif kind == "code":
                r = cvdp(card, w)
            elif kind in ("chipbench", "rtllm"):
                r = rtl(card, w)
            else:
                raise ValueError(kind)
    except Blocked as e:
        r = {"status": str(e)}
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as e:
        r = {"status": "error", "detail": str(e)[:230]}
    return row | r


def controls(which, out, jobs):
    from .source import bank

    nv()
    work = [
        (k, c)
        for k, c in bank().items()
        if c[0] in which and not k.startswith("extension/")
    ]
    work.sort(key=lambda r: r[1][0] == "heavy")
    out.parent.mkdir(exist_ok=True, parents=True)
    with out.open("x") as log, ThreadPoolExecutor(jobs) as ex:
        pending = {}
        tasks = [ex.submit(control, v) for v in work]
        for i, f in enumerate(as_completed(tasks)):
            r = f.result()
            if "_analysis" in r:
                pending[r["id"]] = r
                continue
            print(json.dumps(r, sort_keys=True), file=log, flush=True)
            if i % 50 == 0:
                print(i, r["id"], r["status"], flush=True)

        if pending:
            analyze(pending)
            for r in pending.values():
                print(json.dumps(r, sort_keys=True), file=log)
