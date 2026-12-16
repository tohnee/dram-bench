"""Local earliest-command questions derived from the upstream DDR3 timed Petri net."""

from pathlib import Path
import json, tarfile, tempfile
import box

SOURCE = Path("vendor/DRAMBench.tar.gz")
TASKS = {
    "open": (["0 ACT0"], ["RD0", "WR0", "ACT1", "PRE0", "REF"]),
    "read": (["0 ACT0", "25 RD0"], ["WR0", "PRE0", "RD0", "ACT1"]),
    "write": (["0 ACT1", "12 WR1"], ["PRE1", "RD1", "WR1", "ACT0"]),
    "dual": (["0 ACT0", "5 ACT1", "15 RD0", "23 WR1"], ["RD0", "PRE1", "PRE0", "WR0"]),
    "close": (["0 ACT0", "28 PRE0"], ["ACT0", "REF", "RD0"]),
    "refresh": (["0 REF"], ["REF", "ACT1", "RD1"]),
    "turn": (["0 ACT1", "10 WR1", "12 ACT0"], ["RD0", "WR0", "PRE0", "PRE1"]),
    "precharge": (["0 ACT1", "10 RD1", "28 PREA"], ["ACT1", "REF", "ACT0"]),
}


def public():
    return {
        "instructions": "For each trace answer the earliest absolute integer cycle strictly after the last event when each proposed command could legally fire, considering each proposal independently with no intervening commands. -1 if impossible. Return JSON mapping trace label to array of integers in query order. One rank, bank suffix 0 or 1, initially both closed. ACT requires closed bank, RD and WR require open, REF requires both closed. PRE closes that bank, PREA closes both. Apply timing to every relevant prior issue, including across banks where specified. Constraints in cycles: rank ACT-to-ACT 5, same bank ACT-to-ACT 38, ACT to same-bank RD/WR 10, ACT to closing its bank 28, RD to closing its bank 6, WR to closing its bank 24, PRE or PREA to ACT of affected bank 10, ACT to REF 38, PRE/PREA to REF 10, REF to REF/ACT 88. Rank RD-RD and WR-WR 4, RD-WR 8, WR-RD 18. These are the declared DDR3_1600 model's simplified timing rules. Ignore any real-device additional constraints.",
        "tasks": {k: dict(trace=t, queries=q) for k, (t, q) in TASKS.items()},
    }


WORKER = """
import sys,json
sys.path.insert(0,"/dbdeps")
from drampyml.standards.ddr3 import create_standard
from drampyml.memspecs.ddr3 import DDR3_1600
answers={}
for label,(events,options) in json.load(sys.stdin).items():
 p=create_standard(DDR3_1600).petri_net
 ids={str(cmd)+('' if c.bank is None else str(c.bank)):x[0] for (c,cmd),x in p.transitions.items()}
 for event in events:
  t,name=event.split()
  p.current_time=int(t)
  p.evaluate()
  if not p.fire_transition(ids[name]):raise ValueError((label,event))
 start=p.current_time
 out=[]
 for name in options:
  i=ids[name]
  p.ignore_timing_constraints=True
  possible=p.can_fire_transition(i)
  p.ignore_timing_constraints=False
  if not possible:out.append(-1);continue
  for u in range(start+1,start+1025):
   p.current_time=u
   if p.can_fire_transition(i):
    out.append(u);break
  else:raise RuntimeError('horizon exceeded')
 answers[label]=out
print(json.dumps(answers))
"""


def ground():
    with tempfile.TemporaryDirectory() as d:
        with tarfile.open(SOURCE) as t:
            t.extractall(d, filter="data")
        root = next(Path(d).glob("*/drampyml")).parent
        r = box.run(
            ["python3", "-c", WORKER],
            root,
            json.dumps(TASKS),
            timeout=110,
            mounts=[("vault/v3/dbdeps", "/dbdeps")],
        )
        if r.returncode:
            raise RuntimeError(r.stderr[-600:])
        return json.loads(r.stdout)
