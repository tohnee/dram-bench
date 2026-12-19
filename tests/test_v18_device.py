"""Strict public adjudication and timestamp controls, independent of live endpoints."""

import unittest
from copy import deepcopy

from v18 import device as d


def stamp(second):
    return f"2025-01-01T00:00:{second:02}Z"


def issue(events=None):
    user, other = {"id": 1}, {"id": 2}
    ticket = {
        "state": "closed",
        "comments": 1,
        "url": "issue",
        "user": user,
        "closed_by": other,
        "created_at": stamp(1),
        "closed_at": stamp(4),
        "state_reason": "completed",
        "body": "128GB DDR5",
    }
    answer = {
        "id": 1881982253,
        "issue_url": "issue",
        "created_at": stamp(2),
        "updated_at": stamp(3),
        "user": user,
        "body": "memtest86 and it failed, seated in  another slot, subsequent memory tests passed. BIOS settings",
    }
    if events is None:
        events = [{"event": "closed", "actor": other, "created_at": stamp(5)}]
    return d.projection(ticket, [answer], events)


def trace(code=48):
    header = f"[{stamp(1)[:-1]}] gh001 JobId=2 [gh001][{stamp(3)[:-1]}]"
    error = "framebuffer" if code == 48 else "Contained ECC: SM"
    end = f"[{stamp(14)[:-1]}] JobId=2 ExitStatus=1"
    if code == 48:
        return f"{header} {error} ErrorCode=XID {code} {end} [{stamp(15)[:-1]}] reaccepting jobs"
    return f"{header} {error} ErrorCode=XID {code} {end} [{stamp(15)[:-1]}] [{stamp(17)[:-1]}] rebooted"


class DeviceReview(unittest.TestCase):
    def test_locked(self):
        v = d.verify()
        self.assertEqual(v["closed_public_issues"], 4)
        self.assertEqual(v["disagreeing_clocks"], 2)
        self.assertEqual(v["negative_controls"], 8)
        self.assertFalse(v["rankable"])
        self.assertEqual(v["enterprise"], "pending")
        self.assertEqual(v["adjudicated_die_failures"], dict.fromkeys(d.PARTS))

    def test_reopening_and_closer(self):
        with self.assertRaises(ValueError):
            issue([{"event": "reopened"}, {"event": "closed"}])
        with self.assertRaises(ValueError):
            issue([{"event": "closed", "actor": {"id": 7}}])

    def test_strict_edit_cut(self):
        x = issue()
        self.assertEqual(d.slot(x)["test_transition_at_close"], "fail_to_pass")
        for edited in [4, 5, 6]:
            x["comments"][0]["updated_at"] = stamp(edited)
            self.assertIsNone(d.slot(x)["test_transition_at_close"])
            self.assertEqual(d.slot(x)["not_strictly_prior"], 1)
        x = issue() | {"closed_event": stamp(3)}
        self.assertIsNone(d.slot(x)["test_transition_at_close"])
        self.assertEqual(d.slot(x)["event_minus_close_s"], -1)
        x["comments"][0]["updated_at"] = stamp(1)
        with self.assertRaises(ValueError):
            d.slot(x)

    def test_artifact_and_duplicate_guard(self):
        x = issue() | {"body": f"DDR5 DRAM {d.ASSETS['crash']} replaced the RAM"}
        with self.assertRaises(ValueError):
            d.runtime(x, b"#  SIGSEGV other")
        x["comments"] *= 2
        with self.assertRaises(ValueError):
            d.slot(x)

    def test_inconsistent_jobs(self):
        for change in [
            ("JobId=2", "JobId=3"),
            ("gh001", "gh002"),
            ("00:00:14", "00:00:01"),
            ("XID 48", "XID 64"),
        ]:
            with self.assertRaises(ValueError):
                d.incident(trace().replace(*change, 1), 48)

    def test_recovery_and_equal_time(self):
        x = d.incident(trace(48), 48)
        y = d.incident(trace(94).replace("2025-01-01", "2025-01-02"), 94)
        t = d.timing([x, y])
        self.assertEqual(t["node_count"], 1)
        self.assertEqual(t["separation_s"], 86400)
        self.assertEqual(t["finish_before_job_failure"]["11"], 0)
        self.assertEqual(t["finish_before_job_failure"]["10"], 2)
        self.assertEqual(x[2]["recovery_observation"], "new_job")
        self.assertEqual(y[2]["recovery_observation"], "reboot")
        self.assertFalse(y[2]["framebuffer_explicit"])
        self.assertIsNone(y[2]["pre_error_warning_s"])

    def test_typed_complete_score(self):
        source = d.read(d.R)
        form = d.form(source)
        self.assertEqual(form["adjudicated_die_failures"]["DDR5"], "?")
        self.assertFalse(any(d.grade(source, form)["sections"].values()))
        answer = deepcopy(d.target(source))
        self.assertTrue(d.grade(source, answer)["all"])
        answer["sc"]["incidents"][0]["framebuffer_explicit"] = 1
        score = d.grade(source, answer)
        self.assertFalse(score["all"])
        self.assertFalse(score["sections"]["sc"])
        with self.assertRaises(ValueError):
            d.grade(source, answer | {"hint": 0})
        del answer["vehicle"]["io"]
        with self.assertRaises(ValueError):
            d.grade(source, answer)

    def test_truncated_prototype(self):
        with self.assertRaises(ValueError):
            d.prototype("<p>Mechanical Test Vehicle (MTV)</p>")
