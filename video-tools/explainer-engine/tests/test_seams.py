"""Tests for seams.py (the scene-boundary check) and its qc.py section.

Run (from the engine folder): python3 -m unittest discover -s tests
The classification tests use synthetic profiles (no ffmpeg); the end-to-end tests make tiny videos with ffmpeg's lavfi
sources and skip when ffmpeg is missing.
"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # the engine root
import qc  # noqa: E402
import seams  # noqa: E402

TH = seams.THRESHOLDS
N = seams.ROWS * seams.COLS


def prof(E: dict, *, changed0=None, net=None, coarse0=None, flat=0.5, cells: dict | None = None, lo=-15, hi=40) -> dict:
    """A synthetic profile: E[k] = mean step energy (every cell alike unless `cells[k]` gives the 24 cells)."""
    steps = []
    for k in range(lo + 1, hi + 1):
        c = cells.get(k) if cells and k in cells else [E.get(k, 0.0)] * N
        steps.append({"k": k, "cells": c, "changed": changed0 if (k == 0 and changed0 is not None) else min(1.0, E.get(k, 0.0) / 20)})
    return {"b": 100, "steps": steps, "net": {str(k): [v] * N for k, v in (net or {}).items()},
            "coarse0": E.get(0, 0.0) if coarse0 is None else coarse0,
            "frames": {str(k): {"mean": 200.0, "median": 238, "flat": flat} for k in range(-2, 3)}}


def classify(p):
    return seams.classify(seams.features(p))


class Classify(unittest.TestCase):
    def test_cut_one_sharp_step(self):
        cls, why = classify(prof({0: 20.0}, changed0=0.5, coarse0=19.0))
        self.assertEqual(cls, "cut", why)

    def test_none_nothing_changes(self):
        self.assertEqual(classify(prof({}))[0], "none")

    def test_carry_small_step_most_pixels_persist(self):
        self.assertEqual(classify(prof({0: 2.0}, changed0=0.05))[0], "carry")

    def test_reframe_is_a_carry_not_a_cut(self):
        # a big step in detail that the blurred picture does not show: the same page moved a few px
        p = prof({0: 11.0}, changed0=0.4, coarse0=2.5)
        f = seams.features(p)
        self.assertTrue(f["reframed"])
        self.assertEqual(seams.classify(f)[0], "carry")

    def test_push_motion_through_the_cut(self):
        E = {k: 10.0 for k in range(-12, 13)}
        self.assertEqual(classify(prof(E, changed0=0.4, net={-15: 20.0, 12: 20.0}))[0], "push")

    def test_push_from_one_moving_half(self):
        E = {k: 3.0 for k in range(-10, 0)}  # outgoing camera push, no motion after the cut
        self.assertEqual(classify(prof(E, net={-11: 3.0}))[0], "push")  # path 30, net/path 0.1

    def test_dissolve_in_the_incoming_half(self):
        E = {k: 1.0 for k in range(3, 15)}  # a soft change that starts after the cut
        cls, why = classify(prof(E, net={12: 10.0}))
        self.assertEqual(cls, "dissolve", why)
        f = seams.features(prof(E, net={12: 10.0}))
        self.assertEqual((f["in"]["from"], f["in"]["to"]), (3, 12))  # the burst, cut to `head` frames

    def test_wipe_columns_change_in_order(self):
        cells = {}
        for c in range(seams.COLS):  # column c changes at step -10 + c
            k = -10 + c
            cells[k] = [30.0 if i % seams.COLS == c else 0.0 for i in range(N)]
        E = {k: sum(v) / N for k, v in cells.items()}
        p = prof(E, cells=cells, net={-11: 30.0})
        f = seams.features(p)
        self.assertEqual(f["out"]["shape"], "wipe")
        self.assertGreater(f["out"]["col_order"], 0.99)
        self.assertEqual(seams.classify(f)[0], "wipe")

    def test_same_energy_all_columns_at_once_is_not_a_wipe(self):
        E = {k: 3.75 for k in range(-10, -2)}
        f = seams.features(prof(E, net={-11: 30.0}))
        self.assertNotEqual(f["out"]["shape"], "wipe")


class Borderline(unittest.TestCase):
    def test_cut_min(self):
        lo = prof({0: TH["cut_min"] - 0.01}, changed0=0.5, coarse0=TH["cut_min"])
        hi = prof({0: TH["cut_min"]}, changed0=0.5, coarse0=TH["cut_min"])
        self.assertNotEqual(classify(lo)[0], "cut")
        self.assertEqual(classify(hi)[0], "cut")

    def test_cut_ratio_against_neighbours(self):
        ok = prof({0: 10.0, -1: 10.0 / TH["cut_ratio"]}, changed0=0.5, coarse0=10.0)
        busy = prof({0: 10.0, -1: 10.0 / TH["cut_ratio"] + 0.1}, changed0=0.5, coarse0=10.0)
        self.assertEqual(classify(ok)[0], "cut")
        self.assertNotEqual(classify(busy)[0], "cut")

    def test_carry_changed_share(self):
        self.assertEqual(classify(prof({0: 8.0}, changed0=TH["carry_changed"], coarse0=8.0))[0], "carry")
        self.assertEqual(classify(prof({0: 8.0}, changed0=TH["carry_changed"] + 0.01, coarse0=8.0))[0], "cut")

    def test_reframe_ratio(self):
        r = TH["reframe_ratio"]
        self.assertTrue(seams.features(prof({0: 10.0}, coarse0=10.0 * r - 0.01))["reframed"])
        self.assertFalse(seams.features(prof({0: 10.0}, coarse0=10.0 * r))["reframed"])
        self.assertFalse(seams.features(prof({0: TH["jump_min"] - 0.01}, coarse0=0.0))["reframed"])  # too small to see

    def test_straightness_decides_dissolve_or_motion(self):
        E = {k: 1.0 for k in range(3, 13)}  # path 10
        self.assertEqual(seams.features(prof(E, net={12: 10 * TH["straight"]}))["in"]["shape"], "dissolve")
        self.assertEqual(seams.features(prof(E, net={12: 10 * TH["straight"] - 0.1}))["in"]["shape"], "motion")

    def test_through_threshold(self):
        E = {-1: TH["through"], 2: TH["through"], 0: 1.0}
        self.assertEqual(seams.features(prof(E))["through"], TH["through"])
        self.assertEqual(classify(prof(E))[0], "push")
        E2 = {-1: TH["through"] - 0.01, 2: 9.0, 0: 1.0}
        self.assertNotEqual(classify(prof(E2))[0], "push")

    def test_burst_gap(self):
        E = {1: 0.5, 2: 0.5, **{k: 0.0 for k in range(3, 3 + TH["burst_gap"])}, 3 + TH["burst_gap"]: 0.5}
        self.assertEqual(seams.burst(prof(E))[-1], 3 + TH["burst_gap"])       # a gap of burst_gap frames is bridged
        E[3 + TH["burst_gap"]] = 0.0
        E[4 + TH["burst_gap"]] = 0.5
        self.assertEqual(seams.burst(prof(E)), [1, 2])                         # one more frame ends the burst


class Vocabulary(unittest.TestCase):
    # the kinds of words storyboards use, one or more per class
    CASES = {
        "cut": ["cut", "cut from the seed rows", "match cut on the bed card (detail → card on the board)"],
        "carry": ["match on the Find box → Seeds", "card-morph-anchor: the small card expands into the Bed card page",
                  "continuous; the red banner is the shared element", "continues from Frame 5",
                  "in place: the popover grows from the 9.1", "button-to-card morph",
                  "breadcrumb match: \"Seed list\" holds, the page title swaps",
                  "the pick card folds into the seed list (rows slide up in place)"],
        "none": ["none (same page as Frame 3)", "none (continues from Frame 6)"],
        "dissolve": ["crossfade", "content cross-dissolve (sidebar and header hold)", "fade from paper",
                     "gentle fade (0.8 s), nothing flashy", "soft fade (a later day)",
                     "in-place crossfade (same sidebar item, \"Calendar\")", "modal dissolves; the card slides",
                     "background dims; the modal scales in"],
        "wipe": ["band wipe reveals the screen", "red band wipes in from left over paper", "paper wipe",
                 "time-lapse wipe (sun icon)", "band wipes out onto the wizard"],
        "push": ["sidebar zoom", "sidebar zoom (pull back from \"Calendar\")", "push through the total",
                 "zoom through the bed title into the Bed page", "slide back to the seed list",
                 "fast-forward blur settles on the full page"],
    }

    def test_every_phrase_maps(self):
        for cls, phrases in self.CASES.items():
            for w in phrases:
                self.assertEqual(seams.declared_class(w)["class"], cls, w)

    def test_only_the_words_before_the_detail_count(self):
        # "hold" in the parenthesis must not turn a cross-dissolve into a carry
        self.assertEqual(seams.declared_class("content cross-dissolve (sidebar and header hold)")["class"], "dissolve")

    def test_unknown_and_undeclared(self):
        self.assertEqual(seams.declared_class("modal swap (card modal out)")["class"], "unmapped")
        for w in ("", "—", "TODO", None):
            self.assertEqual(seams.declared_class(w)["class"], "undeclared")

    def test_blank_ok_only_for_fades_through_a_ground(self):
        self.assertTrue(seams.declared_class("fade from paper")["blank_ok"])
        self.assertTrue(seams.declared_class("gentle fade (0.8 s)")["blank_ok"])
        self.assertFalse(seams.declared_class("crossfade")["blank_ok"])
        self.assertFalse(seams.declared_class("band wipe reveals the screen")["blank_ok"])

    def test_match_flag(self):
        self.assertTrue(seams.declared_class("match cut on the chart")["match"])
        self.assertFalse(seams.declared_class("cut")["match"])


B = {"scene": "s02", "t": 3.0, "frame": 90}


def decl(words):
    return {**seams.declared_class(words), "words": words}


class Findings(unittest.TestCase):
    def rules(self, words, p):
        f = seams.features(p)
        return [x["rule"] for x in seams.findings(B, decl(words), seams.classify(f)[0], f)]

    def test_truncated_wipe_is_a_mismatch(self):
        # declared a band wipe; the render cuts hard with nothing sweeping on either side
        self.assertEqual(self.rules("band wipe reveals the screen", prof({0: 59.0}, changed0=0.6, coarse0=70.0)),
                         ["seam_mismatch"])

    def test_kept_promise_has_no_finding(self):
        E = {k: 1.0 for k in range(3, 15)}
        self.assertEqual(self.rules("crossfade", prof(E, net={12: 10.0})), [])
        self.assertEqual(self.rules("cut", prof({0: 20.0}, changed0=0.5, coarse0=19.0)), [])

    def test_carry_that_reframes_jumps(self):
        self.assertEqual(self.rules("match on the Description card", prof({0: 2.4}, changed0=0.09, coarse0=0.8)), ["seam_jump"])

    def test_carry_with_a_step_far_above_the_motion_jumps(self):
        r = self.rules("continuous from Frame 5", prof({0: 8.0}, changed0=0.12, coarse0=8.0))
        self.assertEqual(r, ["seam_jump"])

    def test_carry_measured_as_cut_is_both(self):
        r = self.rules("continuous from Frame 5", prof({0: 8.0}, changed0=0.3, coarse0=8.0))
        self.assertEqual(r, ["seam_mismatch", "seam_jump"])

    def test_clean_carry_has_no_finding(self):
        self.assertEqual(self.rules("match on the rows", prof({0: 0.1}, changed0=0.0)), [])

    def test_blank_frame(self):
        self.assertEqual(self.rules("band wipe reveals the screen", prof({}, flat=1.0)), ["seam_mismatch", "seam_blank"])
        self.assertEqual(self.rules("fade from paper", prof({k: 1.0 for k in range(3, 15)}, net={12: 10.0}, flat=1.0)), [])

    def test_unmapped_is_a_warning_not_a_mismatch(self):
        self.assertEqual(self.rules("modal swap", prof({0: 20.0}, changed0=0.5, coarse0=19.0)), ["unmapped"])

    def test_match_cut_may_read_as_a_carry(self):
        self.assertEqual(self.rules("match cut on card A's photo", prof({0: 2.0}, changed0=0.05)), [])


TIMELINE_OLD = {"total": 6.0, "scenes": [{"id": "a", "start": 0.0, "duration": 1.8}, {"id": "b", "start": 1.8, "duration": 2.313},
                                         {"id": "c", "start": 4.113, "duration": 1.887}]}
TIMELINE_NEW = {"schema_version": 1, "fps": 30, "total": 6.0, "frames": 180,
                "scenes": [{"id": "a", "start": 0.0, "start_frame": 0}, {"id": "b", "start": 1.8, "start_frame": 54},
                           {"id": "c", "start": 4.133333, "start_frame": 124}]}
STORY = """# V

## Frame 1 — Open
- src: compositions/a.html
- transition_in: fade from paper

## Frame 2 — B
- src: compositions/b.html
- transition_in: cut

## Frame 3 — C
- src: compositions/c.html
- transition_in: crossfade
"""


class Inputs(unittest.TestCase):
    def test_old_timeline_seconds_round_up_onto_the_frame_grid(self):
        self.assertEqual([(b["scene"], b["frame"]) for b in seams.boundaries(TIMELINE_OLD, 30)], [("b", 54), ("c", 124)])

    def test_new_timeline_uses_start_frame_and_fps(self):
        self.assertEqual([b["frame"] for b in seams.boundaries(TIMELINE_NEW)], [54, 124])
        self.assertEqual(seams.boundaries(TIMELINE_NEW)[1]["t"], 4.133)

    def test_loud_failures(self):
        with self.assertRaisesRegex(seams.SeamError, "no frame rate"):
            seams.boundaries(TIMELINE_OLD)
        with self.assertRaisesRegex(seams.SeamError, "timeline.py"):
            seams.boundaries({"scenes": []}, 30)
        with self.assertRaisesRegex(seams.SeamError, "neither start_frame nor start"):
            seams.boundaries({"scenes": [{"id": "a"}, {"id": "b"}]}, 30)

    def test_storyboard_by_src(self):
        frames = seams.parse_storyboard(STORY)
        words, warn = seams.declared_for(["a", "b", "c"], frames)
        self.assertEqual(words, {"a": "fade from paper", "b": "cut", "c": "crossfade"})
        self.assertEqual(warn, [])

    def test_storyboard_by_order_warns_on_count(self):
        frames = seams.parse_storyboard("## F1\n- transition_in: cut\n\n## F2\n- transition_in: crossfade\n")
        words, warn = seams.declared_for(["a", "b", "c"], frames)
        self.assertEqual(words, {"a": "cut", "b": "crossfade"})
        self.assertIn("matched by order", warn[0])


def frame(fill=200, box=None, w=seams.W, h=seams.H):
    """A grey frame; box = (x0, y0, x1, y1, value) drawn on it."""
    rows = []
    for y in range(h):
        row = bytearray([fill]) * w
        if box and box[1] <= y < box[3]:
            row[box[0]:box[2]] = bytes([box[4]]) * (box[2] - box[0])
        rows.append(bytes(row))
    return b"".join(rows)


class Pixels(unittest.TestCase):
    def test_cell_diff_and_caption_mask(self):
        a = frame(200)
        cells, ch = seams.cell_diff(a, frame(200, (0, 0, 40, 60, 100)))  # the top-left cell turns dark
        self.assertAlmostEqual(cells[0], 100.0)
        self.assertEqual(sum(cells[1:]), 0.0)
        self.assertAlmostEqual(ch, 40 * 60 / (seams.W * seams.H - 224 * 40), places=3)
        caption = frame(200, (100, 150, 220, 175, 30))  # inside the caption box
        self.assertEqual(sum(seams.cell_diff(a, caption)[0]), 0.0)

    def test_frame_stats_flat(self):
        self.assertEqual(seams.frame_stats(frame(238))["flat"], 1.0)
        self.assertLess(seams.frame_stats(frame(238, (0, 0, 160, 180, 20)))["flat"], 0.6)

    def test_coarse_step_sees_a_reframe_as_small(self):
        stripes = bytes(((x // 2) % 2) * 200 for y in range(seams.H) for x in range(seams.W))  # fine detail
        shifted = bytes(((x // 2 + 1) % 2) * 200 for y in range(seams.H) for x in range(seams.W))
        fine = sum(seams.cell_diff(stripes, shifted)[0]) / N
        self.assertGreater(fine, 150)
        self.assertLess(seams.coarse_step(stripes, shifted), 1.0)

    def test_profile_from_frames(self):
        frames = {n: frame(200 if n < 50 else 60) for n in range(40, 60)}
        p = seams.profile(frames, 50, pre=5, post=5)
        self.assertEqual([s["k"] for s in p["steps"]], list(range(-4, 6)))
        self.assertEqual(seams.classify(seams.features(p))[0], "cut")
        with self.assertRaisesRegex(seams.SeamError, "shorter than the timeline"):
            seams.profile(frames, 70)

    def test_windows_stop_short_of_the_neighbouring_cut(self):
        self.assertEqual(seams.windows([54, 124]), [(54, 15, 40), (124, 15, 40)])
        self.assertEqual(seams.windows([54, 74, 200]), [(54, 15, 19), (74, 15, 40), (200, 15, 40)])  # 20-frame scene
        self.assertEqual(seams.windows([10]), [(10, 10, 40)])                                     # film starts at 0

    def test_ranges(self):
        self.assertEqual(seams.ranges([5, 3, 4, 10, 11, 1, 3]), [(1, 1), (3, 5), (10, 11)])


class Report(unittest.TestCase):
    def report(self):
        profiles = {54: prof({0: 20.0}, changed0=0.5, coarse0=19.0),
                    124: prof({k: 1.0 for k in range(3, 15)}, net={12: 10.0})}
        return seams.check(TIMELINE_NEW, STORY, profiles)

    def test_schema_and_rows(self):
        r = self.report()
        self.assertEqual(r["schema_version"], 1)
        self.assertEqual([(b["scene"], b["declared_class"], b["measured"], b["kept"]) for b in r["boundaries"]],
                         [("b", "cut", "cut", True), ("c", "dissolve", "dissolve", True)])
        self.assertEqual(r["findings"], [])
        self.assertIn("thresholds", r)

    def test_deterministic_output(self):
        a = json.dumps(self.report(), sort_keys=True)
        b = json.dumps(self.report(), sort_keys=True)
        self.assertEqual(a, b)
        self.assertEqual("\n".join(seams.to_markdown(json.loads(a))), "\n".join(seams.to_markdown(json.loads(b))))

    def test_missing_profile_is_a_warning(self):
        r = seams.check(TIMELINE_NEW, STORY, {54: prof({0: 20.0}, changed0=0.5, coarse0=19.0)})
        self.assertEqual(len(r["boundaries"]), 1)
        self.assertIn("not measured", r["warnings"][0])

    def test_no_storyboard_means_no_findings(self):
        r = seams.check(TIMELINE_NEW, None, {54: prof({}, flat=1.0)})
        self.assertEqual(r["findings"], [])
        self.assertIn("no STORYBOARD.md", r["warnings"][0])


class QcSection(unittest.TestCase):
    S = {"mode": "warn", "kept": 5, "declared": 6, "findings": [
        {"rule": "seam_mismatch", "scene": "s06", "t": 52.3, "declared": "band wipe", "measured": "cut", "detail": "x"},
        {"rule": "unmapped", "scene": "s05", "t": 54.7, "declared": "modal swap", "measured": "push", "detail": "y"}]}

    def test_warnings_do_not_fail_qc(self):
        v = qc.seam_verdicts(self.S)
        self.assertTrue(all(x["ok"] for x in v))
        mm = next(x for x in v if x["check"] == "seams: declared transition seen")
        self.assertEqual(mm["level"], "warn")
        self.assertIn("5/6", mm["detail"])
        self.assertIn("s06 52.30 s", mm["detail"])

    def test_error_mode_fails(self):
        v = qc.seam_verdicts({**self.S, "mode": "error"})
        self.assertFalse(next(x for x in v if x["check"] == "seams: declared transition seen")["ok"])
        self.assertTrue(next(x for x in v if x["check"] == "seams: no empty frame at a cut")["ok"])

    def test_verdicts_include_the_section(self):
        r = {"motion": {"longest_hold": 1.0, "frozen_share": 0.0, "pops": []}, "loudness": None, "seams": self.S}
        checks = [x["check"] for x in qc.verdicts(r, {**qc.COMMON, **qc.PRESETS["explainer"]})]
        self.assertIn("seams: carried frames hold", checks)


@unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
class EndToEnd(unittest.TestCase):
    """Tiny renders from static lavfi pictures: a hard cut, a crossfade and a wipe must measure as such."""

    def make(self, d: Path, xfade: str | None) -> Path:
        v = d / "final.mp4"
        a = "smptebars=s=320x180:r=30:d=3"
        b = "rgbtestsrc=s=320x180:r=30:d=3"
        if xfade:  # the incoming scene starts at 1.5 s with the transition (as our compositions do)
            fc = f"[0][1]xfade=transition={xfade}:duration=0.4:offset=1.5,format=yuv420p[v]"
        else:
            fc = "[0]trim=duration=1.5[x];[1]trim=duration=1.5[y];[x][y]concat=n=2:v=1,format=yuv420p[v]"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", a, "-f", "lavfi", "-i", b, "-filter_complex", fc,
                        "-map", "[v]", "-c:v", "libx264", "-crf", "12", str(v)], check=True)
        (d / "timeline.json").write_text(json.dumps({"schema_version": 1, "fps": 30, "scenes": [
            {"id": "a", "start": 0.0, "start_frame": 0}, {"id": "b", "start": 1.5, "start_frame": 45}]}))
        word = {None: "cut", "fade": "crossfade", "wipeleft": "wipe"}[xfade]
        (d / "STORYBOARD.md").write_text(f"## F1\n- src: compositions/a.html\n- transition_in: fade from paper\n\n"
                                         f"## F2\n- src: compositions/b.html\n- transition_in: {word}\n")
        return v

    def measured(self, xfade):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            self.make(d, xfade)
            r = seams.run(d)
        self.assertEqual(r["schema_version"], 1)
        return r["boundaries"][0], r["findings"]

    def test_hard_cut(self):
        b, found = self.measured(None)
        self.assertEqual(b["measured"], "cut", b["why"])
        self.assertEqual(found, [])

    def test_crossfade(self):
        b, found = self.measured("fade")
        self.assertEqual(b["measured"], "dissolve", b["why"])
        self.assertEqual(found, [])

    def test_wipe(self):
        b, found = self.measured("wipeleft")
        self.assertEqual(b["measured"], "wipe", b["why"])
        self.assertEqual(found, [])


if __name__ == "__main__":
    unittest.main()
