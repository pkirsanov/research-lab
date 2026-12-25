import os, tempfile, unittest

os.environ["SHARED_DATA_DIR"] = tempfile.mkdtemp()
import harness as h
import shared_data as sd


class T(unittest.TestCase):
    def test_publish_appends_only_changes(self):
        self.assertEqual(sd.publish("a", [("2026-01-02", 1.0)], "u", "s", "m"), 1)
        self.assertEqual(sd.publish("a", [("2026-01-02", 1.0)], "u", "s", "m"), 0)
        self.assertEqual(sd.publish("a", [("2026-01-02", 2.0)], "u", "s", "m"), 1)
        self.assertEqual([r["value"] for r in sd.get("a")], [2.0])

    def test_hit_rule(self):
        self.assertEqual(h.hit({1: .5, 3: None}), 1)
        self.assertIsNone(h.hit({1: .2, 3: None}))
        self.assertEqual(h.hit({1: .2, 3: .75}), 1)
        self.assertEqual(h.hit({1: .2, 3: .74}), 0)

    def test_retrace_sign(self):
        class P:
            c = [100, 90, 95, 96, 100]
        self.assertEqual(h.retrace(P, 1), {1: .5, 3: 1.0})

    def test_log_parse(self):
        log = "x\n### 2026-01-02 — a\n- **Classification:** ECONOMIC-DRIVEN\n### 2026-01-03 — b (follow-up)\n- **Classification:** MIXED\n"
        got = h.parse_log(log)
        self.assertEqual([(e[0], e[3], e[4]) for e in got], [("2026-01-02", "FUNDAMENTAL", False), ("2026-01-03", "MIXED", True)])

    def test_y30_rollover_not_clobbered_by_later_series(self):
        days = [h.plus_days("2020-01-01", i) for i in range(300)]
        sd.publish("fred.DGS30", list(zip(days, [3 + i / 1000 for i in range(280)] + [3.0] * 20)), "percent", "t", "t")
        sd.publish("ism.employment", [("2021-01-01", 50.0), ("2021-02-01", 47.0)], "index", "t", "t")
        self.assertEqual(h.triggers()["Y30"], [h.plus_days(days[280], 1)])

    def test_tail(self):
        self.assertEqual(h.cvar10(list(range(20))), 0.5)

    def test_gate(self):
        self.assertIn("too small", h.gate({"n": 14, "months": 14, "lo": 1}))
        self.assertEqual(h.gate({"n": 15, "months": 10, "lo": .01}), "passes")


if __name__ == "__main__":
    unittest.main()
