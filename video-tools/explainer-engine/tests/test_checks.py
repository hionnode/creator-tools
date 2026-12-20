"""Tests for the checks (probe, audit, goldens, curves, the build's D.expect report): pure functions only.

Run (from the engine folder): python3 -m unittest discover -s tests   (no browser, no network)
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # the engine root
import assemble  # noqa: E402
import audit  # noqa: E402
import curves  # noqa: E402
import goldens  # noqa: E402
import probe  # noqa: E402


def tw(start, end, target="#a", props=("x",), frm=None, targets=None):
    return {"start": start, "end": end, "target": target, "targets": targets or [target], "props": list(props),
            "ease": "power2.out", "from": frm or {}}


def codes(fs):
    return [f["code"] for f in fs]


class AuditRules(unittest.TestCase):
    D = 10.0

    def run_audit(self, tweens, emphasis=None, before=None, dead_beat=2.0):
        return audit.audit(tweens, self.D, [], emphasis, 30, scene="s", dead_beat=dead_beat, before=before)

    def busy(self):  # keeps dead_beat quiet: a tween every 1.4 s on its own target, the last ending at 9.4 s
        return [tw(i * 1.4, i * 1.4 + 1.0, f"#busy{i}") for i in range(7)]

    def test_clean_scene_has_no_findings(self):
        self.assertEqual(self.run_audit(self.busy()), [])

    def test_mid_cut(self):
        fs = self.run_audit(self.busy() + [tw(9.2, 10.0, "#cam", ("scale",))])
        self.assertEqual(codes(fs), ["mid_cut"])
        self.assertEqual(fs[0]["severity"], "warn")
        self.assertEqual(fs[0]["target"], "#cam")

    def test_ending_two_frames_before_the_cut_is_fine(self):
        self.assertEqual(self.run_audit(self.busy() + [tw(9.0, 10.0 - 2 / 30, "#cam")]), [])

    def test_overrun_is_an_error_and_not_also_mid_cut(self):
        fs = self.run_audit(self.busy() + [tw(9.5, 10.5, "#x")])
        self.assertEqual(codes(fs), ["overrun"])
        self.assertEqual(fs[0]["severity"], "error")

    def test_one_frame_past_the_end_is_not_overrun(self):
        self.assertNotIn("overrun", codes(self.run_audit(self.busy() + [tw(9.5, 10.0 + 1 / 30, "#x")])))

    def test_ambient_drift_is_not_mid_cut(self):
        self.assertEqual(self.run_audit(self.busy() + [tw(0, 10.0, ".dk-drift", ("scale",))]), [])

    def test_conflict_same_target_same_prop(self):
        fs = self.run_audit(self.busy() + [tw(1.0, 2.0, "#k", ("x", "y")), tw(1.5, 2.5, "#k", ("x",))])
        self.assertEqual(codes(fs), ["conflict"])
        self.assertIn("#k x", fs[0]["detail"])
        self.assertEqual(fs[0]["t"], 1.5)

    def test_no_conflict_other_prop_back_to_back_or_set(self):
        ws = [tw(1.0, 2.0, "#k", ("x",)), tw(1.5, 2.5, "#k", ("y",)), tw(2.0, 3.0, "#k", ("x",)),
              tw(1.2, 1.2, "#k", ("x",))]
        self.assertEqual(self.run_audit(self.busy() + ws), [])

    def test_conflict_through_a_multi_target_tween(self):
        ws = [tw(1.0, 2.0, "#p +1", ("opacity",), targets=["#p", "#q"]), tw(1.5, 2.0, "#q", ("opacity",))]
        fs = self.run_audit(self.busy() + ws)
        self.assertEqual([(f["code"], f["target"]) for f in fs], [("conflict", "#q")])

    def test_dead_beat(self):
        fs = self.run_audit([tw(0, 1.0), tw(4.0, 9.9), tw(0, 10.0, ".dk-drift", ("scale",))])
        self.assertEqual(codes(fs), ["dead_beat"])
        self.assertEqual(fs[0]["t"], 1.0)
        self.assertIn("3.00s", fs[0]["detail"])
        self.assertEqual(self.run_audit([tw(0, 1.0), tw(4.0, 9.9)], dead_beat=3.5), [])

    def test_longest_gap_includes_the_edges(self):
        self.assertEqual(audit.longest_gap([tw(3.0, 4.0)], 5.0), (0.0, 3.0))
        self.assertEqual(audit.longest_gap([tw(0.0, 1.0)], 5.0), (1.0, 5.0))
        self.assertEqual(audit.longest_gap([tw(0.0, 3.0), tw(1.0, 5.0)], 5.0), (0.0, 0.0))

    def test_idle_emphasis(self):
        em = [{"phrase": "nine gardens", "t": 5.0}, {"phrase": "hooked", "t": 3.1}]
        fs = self.run_audit(self.busy(), em)  # busy starts at 0, 1.4, 2.8, 4.2, 5.6, 7.0, 8.4
        self.assertEqual(codes(fs), [])
        fs = self.run_audit(self.busy(), [{"phrase": "late", "t": 6.3}])
        self.assertEqual(codes(fs), ["idle_emphasis"])
        self.assertIn('"late"', fs[0]["detail"])

    def test_emphasis_none_skips_the_rule(self):
        self.assertEqual(self.run_audit(self.busy(), None), [])

    def test_ambient_start_does_not_satisfy_emphasis(self):
        fs = audit.audit([tw(0, 10.0, ".dk-drift"), tw(0.5, 1.5), tw(2, 3, "#b"), tw(4, 5), tw(6, 7), tw(8, 9.5)],
                         10.0, [], [{"phrase": "p", "t": 0.2}], 30, scene="s")
        self.assertEqual(codes(fs), [])  # tw(0.5) is within 0.6 s
        fs = audit.audit([tw(0, 10.0, ".dk-drift"), tw(1.0, 2.5), tw(2, 3, "#b"), tw(4, 5), tw(6, 7), tw(8, 9.5)],
                         10.0, [], [{"phrase": "p", "t": 0.2}], 30, scene="s")
        self.assertEqual(codes(fs), ["idle_emphasis"])

    def test_flash_before_entry(self):
        ws = self.busy() + [tw(2.0, 2.4, "#in", ("opacity",), {"opacity": 0}),
                            tw(3.0, 3.4, "#ok", ("opacity",), {"opacity": 0}),
                            tw(0.0, 0.4, "#first", ("opacity",), {"opacity": 0})]
        reqs = audit.flash_requests(ws)
        self.assertEqual(reqs, [(1.967, "#in"), (2.967, "#ok")])  # t = 0 has no frame before it
        before = {"1.967": {"#in": {"opacity": 1, "visible": True}}, "2.967": {"#ok": {"opacity": 0, "visible": False}}}
        fs = self.run_audit(ws, before=before)
        self.assertEqual([(f["code"], f["target"]) for f in fs], [("flash_before_entry", "#in")])
        self.assertEqual(self.run_audit(ws, before=None), [])

    def test_findings_are_sorted_and_carry_the_fields(self):
        ws = [tw(0, 1.0), tw(9.5, 10.5, "#o"), tw(1.0, 2.0, "#k"), tw(1.5, 2.5, "#k")]
        fs = self.run_audit(ws, [{"phrase": "z", "t": 7.0}])
        self.assertEqual(fs, sorted(fs, key=lambda f: (f["t"], f["code"], f["target"], f["detail"])))
        for f in fs:
            self.assertEqual(set(f), {"scene", "code", "severity", "t", "target", "detail"})
            self.assertEqual(f["severity"], audit.SEVERITY[f["code"]])
        self.assertEqual(fs, self.run_audit(list(reversed(ws)), [{"phrase": "z", "t": 7.0}]))  # order-independent


class AuditWords(unittest.TestCase):
    SPOKEN = {"text": "The table ranks. Here, nine gardens asked.", "at": {"0": 0.0, "4": 0.3, "10": 0.6, "17": 1.2,
                                                                         "23": 1.5, "28": 1.8, "36": 2.2}}

    def test_words_from_spoken(self):
        w = audit.words_from_spoken(self.SPOKEN, 1.0)
        self.assertEqual(w[0], {"w": "The", "t": 1.0})
        self.assertEqual(w[4], {"w": "nine", "t": 2.5})
        self.assertEqual(len(w), 7)

    def test_phrase_time_matches_say(self):
        self.assertEqual(audit.phrase_time("nine gardens", self.SPOKEN, 1.0), 2.5)
        self.assertEqual(audit.phrase_time("HERE,", self.SPOKEN, 0.0), 1.2)
        self.assertEqual(audit.phrase_time("ine gard", self.SPOKEN, 0.0), 1.5)  # latest word start ≤ index
        self.assertIsNone(audit.phrase_time("absent", self.SPOKEN, 0.0))

    def test_script_emphasis(self):
        md = ("## Line 1 — Cold open\n\n**File:** vo/s01.wav\n**Delivery:** Unhurried; a lift on “the whole way”.\n\n"
              "## Line 2\n\n**File:** vo/s02.wav\n**Delivery:** Matter-of-fact.\n\n"
              "## Line 3\n\n**File:** vo/s03.wav\n**Delivery:** Curious on “Here, nine gardens…”; firm on “asked”.\n")
        self.assertEqual(audit.script_emphasis(md), {"vo/s01.wav": ["the whole way"],
                                                     "vo/s03.wav": ["Here, nine gardens", "asked"]})

    def test_storyboard_emphasis(self):
        md = ("## Frame 3 — Watering\n\n- src: compositions/s03-watering.html\n\n| t | on screen | camera | sound |\n"
              "|---|---|---|---|\n| 2.5 | \"shows its evidence\": the \"Where water comes from\" panel. | — | — |\n"
              "| 5.5 | \"…nine gardens\": bubbles. | — | pop |\n")
        self.assertEqual(audit.storyboard_emphasis(md), {"s03-watering": [(2.5, "shows its evidence"),
                                                                       (2.5, "Where water comes from"),
                                                                       (5.5, "nine gardens")]})

    def test_scene_emphasis_drops_labels_and_notes_missing_script_phrases(self):
        script = {"vo/s03.wav": ["Here, nine gardens", "not said"]}
        board = {"s03": [(2.5, "Where water comes from"), (5.5, "nine gardens"), (6, "here, nine gardens")]}
        ems, notes = audit.scene_emphasis("s03", "vo/s03.wav", self.SPOKEN, 0.0, script, board)
        self.assertEqual([(e["phrase"], e["t"], e["source"]) for e in ems],
                         [("Here, nine gardens", 1.2, "SCRIPT.md delivery"), ("nine gardens", 1.5, "STORYBOARD.md")])
        self.assertEqual(len(notes), 1)
        self.assertIn("not said", notes[0])

    def test_summary(self):
        sc = [{"findings": [{"code": "conflict", "severity": "error"}, {"code": "mid_cut", "severity": "warn"}]},
              {"findings": [{"code": "mid_cut", "severity": "warn"}]}]
        self.assertEqual(audit.summarise(sc), {"counts": {"conflict": 1, "mid_cut": 2}, "errors": 1, "warnings": 2,
                                               "scenes": 2})


class Goldens(unittest.TestCase):
    A = {"0.000": {"#a": {"x": 0, "y": 0, "scale": 1, "opacity": 1, "visible": True, "rotation": 0},
                   "#b": {"x": 5, "y": 0, "scale": 1, "opacity": 0, "visible": False, "rotation": 0}}}

    def test_default_times(self):
        self.assertEqual(goldens.default_times(5.1), [0.0, 1.0, 2.0, 3.0, 4.0, 5.0])
        self.assertEqual(len(goldens.default_times(4.0)), 6)
        self.assertEqual(goldens.default_times(4.0)[-1], 3.9)

    def test_identical_and_within_tolerance(self):
        self.assertEqual(goldens.diff_states(self.A, json.loads(json.dumps(self.A))), [])
        b = json.loads(json.dumps(self.A))
        b["0.000"]["#a"].update(x=0.4, scale=1.009, rotation=0.49)
        self.assertEqual(goldens.diff_states(self.A, b), [])

    def test_changes_added_removed(self):
        b = json.loads(json.dumps(self.A))
        b["0.000"]["#a"].update(x=0.6, visible=False)
        del b["0.000"]["#b"]
        b["0.000"]["#c"] = dict(self.A["0.000"]["#a"])
        d = goldens.diff_states(self.A, b)
        self.assertEqual([(r["target"], r["prop"]) for r in d],
                         [("#a", "visible"), ("#a", "x"), ("#b", "(element)"), ("#c", "(element)")])
        self.assertEqual(d[1]["want"], 0)
        self.assertEqual(d[1]["got"], 0.6)

    def test_missing_time_and_scene(self):
        d = goldens.diff_states(self.A, {"1.000": self.A["0.000"]})
        self.assertEqual([r["prop"] for r in d], ["(time)", "(time)"])
        rec = {"scenes": {"s1": {"states": self.A}, "s2": {"states": self.A}}}
        cur = {"scenes": {"s1": {"states": self.A}}}
        rows = goldens.diff_goldens(rec, cur)
        self.assertEqual([(r["scene"], r["prop"]) for r in rows], [("s2", "(scene)")])
        self.assertIn("s2", goldens.fmt_row(rows[0]))


class Curves(unittest.TestCase):
    def test_lurch_inside_a_motion_is_a_spike(self):
        v = [0, 1, 2, 3, 20, 21, 22, 23]
        s = curves.spikes(v, floor=2.0)
        self.assertEqual([(x["frame"], x["speed"], x["prev"], x["next"]) for x in s], [(4, 17, 1, 1)])

    def test_smooth_motion_start_from_rest_and_small_values_are_not(self):
        self.assertEqual(curves.spikes([0, 1, 2, 3, 4, 5, 6], 2.0), [])
        self.assertEqual(curves.spikes([0, 0, 0, 30, 45, 52, 55, 56], 2.0), [])  # snappy ease-out from rest
        self.assertEqual(curves.spikes([0, 0.1, 0.2, 1.5, 1.6, 1.7], 2.0), [])  # under the floor

    def test_first_and_last_frames_and_invisible_jumps(self):
        self.assertEqual(curves.spikes([0, 50, 51, 52], 2.0), [])
        self.assertEqual(curves.spikes([0, 1, 2, 3, 20, 21, 22], 2.0, visible=[True, True, True, False, True, True, True]), [])

    def test_find_spikes_order_and_frame_times(self):
        self.assertEqual(curves.frame_times(0.1, 30), [0.0, 0.033, 0.067, 0.1])
        times = [i / 10 for i in range(8)]
        vals = [0, 1, 2, 3, 20, 21, 22, 23]
        st = {f"{t:.3f}": {"#b": {"x": v, "visible": True}, "#a": {"x": v, "visible": True}} for t, v in zip(times, vals)}
        s = curves.find_spikes(st, times, ["#b", "#a"], ["x"], 10)
        self.assertEqual([(x["target"], x["t"]) for x in s], [("#a", 0.4), ("#b", 0.4)])

    def test_svg_and_csv_are_deterministic(self):
        times = [0.0, 0.5, 1.0]
        st = {f"{t:.3f}": {"#a": {"x": t * 10, "y": 0, "scale": 1, "opacity": 1, "visible": True, "rotation": 0}}
              for t in times}
        c = curves.to_csv(st, times, ["#a"])
        self.assertEqual(c.splitlines()[0], "frame,t,target,x,y,scale,opacity,visible,rotation")
        self.assertEqual(c.splitlines()[2], "1,0.500,#a,5,0,1,1,1,0")
        s1 = curves.svg_plot("t <x>", times, {"#a": [0, 5, 10]}, [(0.5, 5)])
        self.assertEqual(s1, curves.svg_plot("t <x>", times, {"#a": [0, 5, 10]}, [(0.5, 5)]))
        self.assertIn("t &lt;x&gt;", s1)
        self.assertIn("<circle", s1)


class ProbeAndBuild(unittest.TestCase):
    def test_schema_versions(self):
        for m in (probe, audit, goldens, curves):
            self.assertEqual(m.SCHEMA_VERSION, 1)

    def test_norm_times(self):
        self.assertEqual(probe.norm_times([2, 0.0004, 1.23456, 2.0]), [0.0, 1.235, 2.0])
        self.assertEqual(probe.tkey(1.5), "1.500")

    def test_composition_meta_reads_what_assemble_writes(self):
        frag = assemble.parse_fragment("<!-- screens: none -->\n<script>tl.to({}, {duration: 1}, 0);</script>")
        sc = {"id": "s1", "start": 0, "duration": 4.0}
        html = assemble.compose_scene("s1", frag, sc, Path("/nonexistent"), Path("/nonexistent"), set())
        m = probe.composition_meta(html)
        self.assertEqual((m["duration"], m["vo"], m["overlay"], m["spoken"]), (4.0, 0.0, 0.0, {}))
        self.assertIn('window.__hfChecks = window.__hfChecks || {})["s1"] = D.checks || []', html)

    def test_unknown_scene_suggests_the_nearest(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            (p / "timeline.json").write_text(json.dumps({"total": 1, "scenes": [{"id": "s03-watering"}, {"id": "s04-board"}]}))
            with self.assertRaises(SystemExit) as cm:
                probe.check_scene(p, "s03-rader")
            self.assertIn("did you mean s03-watering", str(cm.exception))
            with self.assertRaises(SystemExit) as cm:
                probe.check_scene(p, "s04-board")
            self.assertIn("xv build", str(cm.exception))

    def test_check_failures_format(self):
        res = {"n": 2, "failures": [{"label": "card is in", "t": 1.5, "prop": "opacity", "want": 1, "got": 0.25},
                                    {"label": "hidden", "t": 0, "prop": "visible", "want": False, "got": True}]}
        self.assertEqual(assemble.check_failures("s03", res),
                         ['s03: expect "card is in" at 1.5s: opacity want 1 got 0.25',
                          's03: expect "hidden" at 0s: visible want false got true'])
        self.assertEqual(assemble.check_failures("s03", {"n": 0, "failures": []}), [])
        self.assertIn("readProps", assemble.check_failures("s03", {"n": 1, "error": "the kit has no Desk.readProps"})[0])


if __name__ == "__main__":
    unittest.main()
