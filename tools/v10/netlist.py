"""Run upstream NetlistBench oracles on reference, negative control and bundled text predictions."""

import os
import sys
import tempfile
from collections import Counter
from pathlib import Path

from v10.core import V, output, read, require


def replay():
    root = V / "NetlistBench"
    prev = Path.cwd()
    sys.path.insert(0, str((root / "scripts").resolve()))
    os.chdir(root)
    try:
        import eval_equivalence_label as eq
        import eval_ir_match as ir
        import eval_recognition as rec

        def passed(case, pred):
            if "equivalence_judgment_mixed" in case.parts:
                return bool(eq.evaluate(case, pred)["pass"])
            return bool(ir.evaluate(case, pred, "spice", None)["pass"])

        demo = Path("example_run/deepseek_demo")
        report = {}
        with tempfile.TemporaryDirectory() as tmp:
            txt = Path(tmp) / "answer.txt"
            for path in sorted(
                Path("benchmark/Cases/v2_edit_raw").glob("*/cases/*/case.json")
            ):
                family = path.parents[2].name
                counter = report.setdefault(family, Counter())
                if family == "equivalence_judgment_mixed":
                    label = read(path)["judgment_label"]["expected_answer"]
                    require(label in ("yes", "no"))
                    txt.write_text(label)
                    ok = passed(path, txt)
                    txt.write_text("no" if label == "yes" else "yes")
                    wrong = passed(path, txt)
                else:
                    ok = passed(path, path.with_name("expected.sp"))
                    wrong = passed(path, path.with_name("source.sp"))
                counter.update(
                    dict(total=1, accepted=int(ok), negative_accepted=int(wrong))
                )
            for path in sorted(
                Path("benchmark/Cases/v2_recognition_raw").glob("*/cases/*/case.json")
            ):
                kind = "recognition_" + path.parent.name.split("__")[1]
                counter = report.setdefault(kind, Counter())
                ok = rec.grade_with_expected_as_output(path.parent)["verdict"] == "pass"
                wrong = rec.grade_case(path.parent, "{}")["verdict"] == "pass"
                counter.update(
                    dict(total=1, accepted=int(ok), negative_accepted=int(wrong))
                )
        examples = []
        for f in sorted((demo / "edit").glob("*/run.json")):
            for item in read(f)["results"]:
                case = Path(item["case_path"])
                (choice,) = f.parent.glob(item["case_id"] + ".*")
                ok = passed(case, choice)
                examples.append(
                    dict(
                        task=item["case_id"], group="edit", ok=ok, upstream=item["pass"]
                    )
                )
        for f in sorted((demo / "recognition").glob("*/*.txt")):
            case = (
                Path("benchmark/Cases/v2_recognition_raw")
                / f.parent.name
                / "cases"
                / f.stem
            )
            ok = rec.grade_case(case, f.read_text())["verdict"] == "pass"
            report0 = read(f.parent / "oracle_report.json")
            (original,) = [r for r in report0["results"] if r["case_id"] == f.stem]
            examples.append(
                dict(
                    task=f.stem,
                    group="recognition",
                    ok=ok,
                    upstream=original["verdict"] == "pass",
                )
            )
        return dict(families=report, examples=examples)
    finally:
        os.chdir(prev)
        sys.path.pop(0)


if __name__ == "__main__":
    output(replay())
