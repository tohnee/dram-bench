"""One paid request per task, no implicit model fallback or billable retry."""

import argparse
import datetime
import hashlib
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from export import jobs, prompts, root


def resolve(entry):
    m = dict(entry)
    for f in ["url", "model"]:
        if f + "_env" in m:
            m[f] = os.environ.get(m[f + "_env"], "")
    return m


def request(m, prompt, cap, secret):
    w = m["wire"]
    model = m["model"]
    headers = {"Content-Type": "application/json"}
    url = m["url"].replace("{model}", urllib.parse.quote(model, safe=""))
    host = urllib.parse.urlparse(url)
    if (
        host.username
        or host.password
        or host.query
        or not host.hostname
        or (
            host.scheme != "https"
            and not (
                host.scheme == "http"
                and host.hostname in ["localhost", "127.0.0.1", "::1"]
            )
        )
    ):
        raise ValueError(
            "Use HTTPS or a loopback endpoint, without embedded credentials"
        )
    if w == "gemini":
        headers["x-goog-api-key"] = secret
        body = dict(
            contents=[dict(role="user", parts=[dict(text=prompt)])],
            generationConfig={"maxOutputTokens": cap},
        )
    elif w == "responses":
        headers["Authorization"] = "Bearer " + secret
        body = dict(model=model, input=prompt, max_output_tokens=cap, store=False)
    elif w in ("chat", "anthropic"):
        if w == "anthropic":
            headers.update({"x-api-key": secret, "anthropic-version": "2023-06-01"})
        else:
            headers["Authorization"] = "Bearer " + secret
        body = dict(
            model=model, messages=[dict(role="user", content=prompt)], max_tokens=cap
        )
        if w == "chat" and m.get("limit_key") == "max_completion_tokens":
            body["max_completion_tokens"] = body.pop("max_tokens")
    else:
        raise ValueError("wire")
    opts = m.get("options", {})
    allowed = {
        "temperature",
        "top_p",
        "seed",
        "reasoning",
        "reasoning_effort",
        "thinking",
        "output_config",
        "enable_thinking",
    }
    if not set(opts) <= allowed or (opts and w == "gemini"):
        raise ValueError("unsupported request options")
    body.update(opts)
    return urllib.request.Request(url, json.dumps(body).encode(), headers)


def decode(w, j):
    if w == "chat":
        t = j["choices"][0]
        return (
            t["message"].get("content") or "",
            t.get("finish_reason"),
            j.get("usage", {}),
        )
    if w == "responses":
        return (
            "".join(
                x.get("text", "")
                for o in j.get("output", [])
                if o.get("type") == "message"
                for x in o["content"]
                if x.get("type") == "output_text"
            ),
            j.get("status"),
            j.get("usage", {}),
        )
    if w == "anthropic":
        return (
            "".join(x["text"] for x in j["content"] if x["type"] == "text"),
            j.get("stop_reason"),
            j.get("usage", {}),
        )
    if w == "gemini":
        t = j["candidates"][0]
        return (
            "".join(
                x.get("text", "")
                for x in t.get("content", {}).get("parts", [])
                if not x.get("thought")
            ),
            t.get("finishReason"),
            j.get("usageMetadata", {}),
        )
    raise ValueError(w)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def run(m, suite, cap, dest, timeout):
    stamp = datetime.datetime.now(datetime.timezone.utc).isoformat()
    key = os.environ[m["key_env"]]
    digest = hashlib.sha256(prompts(suite).encode()).hexdigest()
    meta = dict(
        model=m["model"],
        label=m["label"],
        revision=m["revision"],
        protocol=m["wire"],
        source="api",
        engine=urllib.parse.urlparse(m["url"]).hostname,
        cap=cap,
        started=stamp,
        options=m.get("options", {}),
        dataset_hash=digest,
    )
    client = urllib.request.build_opener(NoRedirect)
    with dest.open("x") as out:
        for t in jobs(suite):
            q = request(m, t["prompt"], cap, key)
            tic = time.monotonic()
            fatal = False
            row = dict(
                id=t["id"], meta=meta, output="", finish=None, usage={}, cost_usd=None
            )
            try:
                with client.open(q, timeout=timeout) as r:
                    j = json.loads(r.read(8 * 1024 * 1024))
                row["output"], row["finish"], row["usage"] = decode(m["wire"], j)
                row["served"] = j.get("model", j.get("modelVersion"))
                row["request_id"] = j.get("id", j.get("responseId"))
                row["fingerprint"] = j.get("system_fingerprint")
                if (
                    isinstance(j.get("usage"), dict)
                    and type(j["usage"].get("cost")) in (int, float)
                    and m.get("usage_cost_currency") == "USD"
                ):
                    row["cost_usd"] = j["usage"]["cost"]
            except urllib.error.HTTPError as e:
                row["error"] = "HTTP_" + str(e.code)
                fatal = e.code in [400, 401, 402, 403, 404, 429]
            except (
                TimeoutError,
                ValueError,
                OSError,
                KeyError,
                IndexError,
                TypeError,
                AttributeError,
            ) as e:
                row["error"] = type(e).__name__
            row["seconds"] = round(time.monotonic() - tic, 4)
            print(json.dumps(row, ensure_ascii=False), file=out, flush=True)
            if fatal:
                raise RuntimeError(
                    "provider denied request, stopped; partial log retained: "
                    + row["error"]
                )


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--config", type=Path, default=root / "configs/models.json")
    p.add_argument("--suite", choices=["pilot", "dram72", "sample"], default="pilot")
    p.add_argument("--only", nargs="+", help="exact labels. Default: all rows")
    p.add_argument("--cap", type=int, default=2048)
    p.add_argument("--timeout", type=int, default=180)
    p.add_argument("--max-calls", type=int, default=0)
    p.add_argument("--out", type=Path)
    p.add_argument("--execute", action="store_true")
    a = p.parse_args()
    models = [
        resolve(x)
        for x in json.loads(a.config.read_text())
        if not a.only or x["label"] in a.only
    ]
    if (
        not models
        or len({m["label"] for m in models}) != len(models)
        or (a.only and set(a.only) != {m["label"] for m in models})
    ):
        p.error("unknown or duplicate label")
    if not 1 <= a.cap <= 131072 or a.timeout <= 0:
        p.error("invalid limits")
    missing = False
    for m in models:
        ok = bool(
            m.get("model")
            and m.get("url")
            and os.environ.get(m["key_env"])
            and m.get("revision")
        )
        if ok:
            request(m, "preflight", a.cap, "")
        print(m["label"], m["wire"], "ready" if ok else "needs deployment or secret")
        missing = missing or not ok
    count = len(models) * len(jobs(a.suite))
    print(
        "max requests",
        count,
        "max requested output tokens",
        count * a.cap,
        "serial execution; monetary limits must be set at the provider",
    )
    if not a.execute:
        return
    if missing or not a.out or a.max_calls < count:
        p.error("check deployment, --out (new directory), --max-calls")
    a.out.mkdir(mode=0o700, parents=True, exist_ok=False)
    for i, m in enumerate(models):
        run(m, a.suite, a.cap, a.out / (str(i + 1) + ".jsonl"), a.timeout)


if __name__ == "__main__":
    main()
