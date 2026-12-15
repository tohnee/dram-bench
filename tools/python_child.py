"""Linux-only defense in depth for local regression samples. Restrict syscalls before compilation.
For independently submitted code use an isolated disposable VM in addition.
"""

import ast
import ctypes
import json
import os
import resource
import sys

# Preload the allowlisted modules before the worker loses filesystem access.
for dependency in "typing collections math re random statistics itertools functools string bisect heapq fractions operator decimal".split():
    __import__(dependency)


def quiet(*args, **kwargs):
    pass


def restrict():
    for k, v in [
        (resource.RLIMIT_AS, 256 << 20),
        (resource.RLIMIT_CPU, 2),
        (resource.RLIMIT_FSIZE, 0),
        (resource.RLIMIT_CORE, 0),
    ]:
        resource.setrlimit(k, (v, v))
    lib = ctypes.CDLL("libseccomp.so.2")
    lib.seccomp_init.restype = ctypes.c_void_p
    ctx = ctypes.c_void_p(lib.seccomp_init(0x00050001))
    if not ctx:
        raise RuntimeError()
    for n in "exit exit_group rt_sigreturn brk mmap mprotect munmap mremap madvise futex clock_gettime getpid gettid rt_sigaction rt_sigprocmask sigaltstack".split():
        nr = lib.seccomp_syscall_resolve_name(n.encode())
        if nr < 0 or lib.seccomp_rule_add(ctx, 0x7FFF0000, nr, 0) != 0:
            raise RuntimeError()
    if lib.seccomp_load(ctx) != 0:
        raise RuntimeError()
    try:
        open("/dev/null")
    except PermissionError:
        return
    os._exit(99)


def main():
    j = json.load(sys.stdin)
    src = j["code"]
    test = j["test"]
    entry = j["entry"]
    if len(src) > 16384:
        os._exit(3)
    try:
        tree = ast.parse(src)
        for n in ast.walk(tree):
            if isinstance(n, (ast.Import, ast.ImportFrom)):
                modules = (
                    [n.module]
                    if isinstance(n, ast.ImportFrom)
                    else [a.name for a in n.names]
                )
                if not all(
                    m
                    in "typing math itertools collections string functools bisect heapq re random statistics operator fractions decimal".split()
                    for m in modules
                ):
                    os._exit(3)
                if any(a.name.startswith("_") for a in n.names):
                    os._exit(3)
            if isinstance(n, ast.Attribute) and n.attr.startswith("_"):
                os._exit(3)
            if isinstance(n, ast.Name) and (
                n.id.startswith("__")
                or n.id
                in "open exec eval exit quit compile vars locals globals dir getattr setattr delattr breakpoint help input memoryview".split()
            ):
                os._exit(3)
    except SyntaxError:
        os._exit(2)
    try:
        restrict()
    except BaseException:
        os._exit(99)
    try:
        env = {"print": quiet}
        exec(compile(tree, "candidate", "exec"), env)
        testenv = {}
        exec(compile(test, "checks", "exec"), testenv)
        testenv["check"](env[entry])
    except BaseException:
        os._exit(1)
    os._exit(0)


if __name__ == "__main__":
    main()
