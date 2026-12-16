"""Worker dispatch. Only candidate and grader input cross the process boundary."""

import json
import sys


def main():
    task, record = json.load(sys.stdin)
    if "entry_point" in task or "tb" in task:
        from execute import classify

        state = classify(task, record)
    else:
        from judge import grade

        state = grade(task, record)
    print(json.dumps(state))


if __name__ == "__main__":
    main()
