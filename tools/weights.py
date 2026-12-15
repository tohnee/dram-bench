"""Acquire only the three public GGUF checkpoints used in this diagnostic."""

import subprocess

from assets import sha
from export import root

MODELS = [
    (
        "Qwen2.5-0.5B-Instruct",
        "9217f5db79a29953eb74d5343926648285ec7e67",
        "74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db",
    ),
    (
        "Qwen2.5-Coder-0.5B-Instruct",
        "ebb2015119c907b064c512bf053e945850b5875f",
        "1d9614638d18024d0fbb36575a15f1302a3adf044df10345688ec4f6e1c4ff32",
    ),
    (
        "Qwen2.5-Coder-1.5B-Instruct",
        "f86cb2c1fa58255f8052cc32aeede1b7482d4361",
        "cc324af070c2ecbfd324a30884d2f951a7ff756aba85cb811a6ec436933bb046",
    ),
]
if __name__ == "__main__":
    (root / "weights").mkdir(exist_ok=True)
    for m, rev, checksum in MODELS:
        p = root / "weights" / (m.lower() + "-q4_k_m.gguf")
        if not p.exists() or sha(p) != checksum:
            temp = p.with_suffix(".part")
            subprocess.run(
                [
                    "curl",
                    "-fsSL",
                    "--retry",
                    "3",
                    "--proto",
                    "=https",
                    "--proto-redir",
                    "=https",
                    "https://huggingface.co/Qwen/"
                    + m
                    + "-GGUF/resolve/"
                    + rev
                    + "/"
                    + p.name,
                    "-o",
                    str(temp),
                ],
                check=True,
            )
            if sha(temp) != checksum:
                raise RuntimeError("weights drift")
            temp.replace(p)
        print("Verified", p.name)
