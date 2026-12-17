"""Rootless isolated workers, with no host home, credentials or outbound sockets.
Only trusted supervisors choose mounts. Never select a host execution fallback.
"""

import ctypes
import errno
import os
import resource
import shutil
import signal
import subprocess
import tempfile
from pathlib import Path


def policy(fd, leaf):
    lib = ctypes.CDLL("libseccomp.so.2")
    lib.seccomp_init.restype = ctypes.c_void_p
    ctx = ctypes.c_void_p(lib.seccomp_init(0x7FFF0000))
    if not ctx:
        raise RuntimeError("seccomp unavailable")
    names = "socket socketpair connect bind listen accept accept4 sendto sendmsg recvmsg io_uring_setup io_uring_enter io_uring_register mount umount2 move_mount open_tree fsopen fsconfig fsmount mount_setattr setns unshare ptrace process_vm_writev process_vm_readv pidfd_getfd bpf keyctl add_key request_key userfaultfd perf_event_open".split()
    if leaf:
        names += ["clone", "clone3", "vfork", "fork"]
    try:
        for name in names:
            n = lib.seccomp_syscall_resolve_name(name.encode())
            if n < 0 or lib.seccomp_rule_add(ctx, 0x50000 | errno.EPERM, n, 0):
                raise RuntimeError("seccomp rule " + name)
        if lib.seccomp_export_bpf(ctx, fd):
            raise RuntimeError("seccomp export")
    finally:
        lib.seccomp_release(ctx)
    os.lseek(fd, 0, 0)


def bound(cpu, big_rtl=False):
    for k, limit in [
        (resource.RLIMIT_AS, (5 if big_rtl else 2) << 30),
        (resource.RLIMIT_FSIZE, (128 if big_rtl else 16) << 20),
        (resource.RLIMIT_CPU, cpu),
        (resource.RLIMIT_NOFILE, 192),
        (resource.RLIMIT_CORE, 0),
    ]:
        hard = resource.getrlimit(k)[1]
        v = min(hard, limit) if hard >= 0 else limit
        resource.setrlimit(k, (v, v))


def run(args, work=None, stdin="", timeout=25, leaf=True, mounts=(), *, big_rtl=False):
    """Allow larger synthesis jobs and C++ files only for explicit RTL verifier jobs."""
    deps = Path(os.environ.get("BENCH_DEPS", "vault/deps")).resolve()
    tools = Path(os.environ.get("BENCH_EDA", "/usr")).resolve()
    if not shutil.which("bwrap") or not deps.is_dir():
        raise RuntimeError(
            "Install bubblewrap and prepare BENCH_DEPS. No host fallback."
        )
    with (
        tempfile.TemporaryFile() as rules,
        tempfile.TemporaryFile() as out,
        tempfile.TemporaryFile() as err,
    ):
        fd = rules.fileno()
        policy(fd, leaf)
        cmd = [
            "bwrap",
            "--die-with-parent",
            "--new-session",
            "--unshare-user",
            "--unshare-pid",
            "--unshare-ipc",
            "--unshare-uts",
            "--cap-drop",
            "ALL",
            "--clearenv",
            "--ro-bind",
            "/usr",
            "/usr",
            "--symlink",
            "usr/lib",
            "/lib",
            "--symlink",
            "usr/lib64",
            "/lib64",
            "--symlink",
            "usr/bin",
            "/bin",
            "--dev",
            "/dev",
            "--proc",
            "/proc",
            "--size",
            str((512 if big_rtl else 96) << 20),
            "--tmpfs",
            "/tmp",
            "--ro-bind",
            str(deps),
            "/deps",
            "--ro-bind",
            str(tools),
            "/eda",
            "--dir",
            "/work",
        ]
        if work:
            cmd += ["--ro-bind", str(Path(work).resolve()), "/work"]
        for src, dst in mounts:
            cmd += ["--ro-bind", str(Path(src).resolve()), dst]
        for k, v in dict(
            PATH="/eda/bin:/usr/bin",
            LANG="C.UTF-8",
            HOME="/tmp",
            PYTHONPATH="/work:/work/src:/deps",
            PYTHONHASHSEED="42",
            PYTHONDONTWRITEBYTECODE="1",
            PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
            OPENBLAS_NUM_THREADS="1",
            OMP_THREAD_LIMIT="1",
            OMP_NUM_THREADS="1",
            TZ="UTC",
        ).items():
            cmd += ["--setenv", k, v]
        cmd += ["--chdir", "/work", "--seccomp", str(fd), "--", *args]
        p = subprocess.Popen(
            cmd,
            pass_fds=(fd,),
            stdin=subprocess.PIPE,
            stdout=out,
            stderr=err,
            preexec_fn=lambda: bound(timeout, big_rtl),
            start_new_session=True,
            env={"PATH": "/usr/bin:/bin"},
        )
        try:
            p.communicate(stdin.encode(), timeout=timeout)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            p.wait()
            raise

        def read(f):
            f.seek(0)
            return f.read(12 << 20).decode("utf-8", "replace")

        output, error = read(out), read(err)
        if error.startswith("bwrap:"):
            raise RuntimeError(error[:240])
        return subprocess.CompletedProcess(args, p.returncode, output, error)


def preflight():
    check = run(
        [
            "/usr/bin/python3",
            "-c",
            """import socket,os,sys,json,klayout.db as db,pytest
assert not os.path.exists("/home") and not os.path.exists("/workspace") and not os.path.exists("/root")
assert not any(("KEY" in k or "TOKEN" in k) for k in os.environ)
for typ in [socket.AF_INET,socket.AF_INET6,socket.AF_UNIX]:
 try:s=socket.socket(typ)
 except PermissionError:continue
 raise RuntimeError("socket creation allowed")
try:os.fork()
except PermissionError:pass
else:raise RuntimeError("unrestricted subprocess")
print(json.dumps(dict(python=sys.version.split()[0],klayout=db.__version__,pytest=pytest.__version__,area=db.Region(db.Box(0,0,2,5)).area(),socket_denied=True,fork_denied=True)))""",
        ]
    )
    if check.returncode:
        raise RuntimeError(check.stderr[:650])
    return check.stdout.strip()


if __name__ == "__main__":
    print(preflight())
