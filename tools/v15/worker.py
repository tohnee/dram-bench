"""Bounded guest. The parent supplies input vectors but never expected output or file access."""

import json
import resource
import sys

import quickjs

resource.setrlimit(resource.RLIMIT_CPU, (4, 5))
resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def run(src, inputs):
    budget = inputs[0]["millis"]
    if budget not in (50, 250):
        raise ValueError("budget")
    out = []
    for item in inputs:
        vm = quickjs.Context()
        vm.set_memory_limit(8 << 20)
        vm.set_max_stack_size(256 << 10)
        vm.set_time_limit(budget / 1000)
        try:
            vm.eval(src)
            f = vm.get("solve")
            arg = vm.parse_json(json.dumps(item["x"], allow_nan=False))
            v = f(arg)
            if isinstance(v, quickjs.Object):
                v = v.json()
                if not isinstance(v, str) or len(v) > 32768:
                    return {"error": "invalid output"}
                v = json.loads(v)
            if len(json.dumps(v, allow_nan=False)) > 32768:
                return {"error": "invalid output"}
            out.append(v)
        except (
            quickjs.JSException,
            TypeError,
            ValueError,
            OverflowError,
            RecursionError,
        ) as exc:
            reason = "exception"
            if isinstance(exc, quickjs.JSException):
                if "interrupted" in str(exc):
                    reason = "interrupted"
                elif "out of memory" in str(exc):
                    reason = "memory"
            out.append(reason)
        finally:
            del vm
    return {"outputs": out}


if __name__ == "__main__":
    if sys.platform == "darwin":
        import ctypes

        # Load Python and the VM, then seal the process before reading any guest input.
        lib = ctypes.CDLL("/usr/lib/libsandbox.dylib")
        lib.sandbox_init.argtypes = [ctypes.c_char_p, ctypes.c_uint64, ctypes.c_void_p]
        if lib.sandbox_init(b"(version 1)(deny default)(allow sysctl-read)", 0, None):
            raise RuntimeError("guest sandbox unavailable")
    print(json.dumps(run(**json.load(sys.stdin)), allow_nan=False))
