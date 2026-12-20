"""A prepped timeline and its writers: FCPXML 1.8 (DaVinci Resolve), FCP7 XML / xmeml v5 (Premiere Pro), SRT.

The desk hands the editor a timeline, not a render. Everything on it stays editable in the NLE: cuts are clips,
punch-ins are scale keyframes, graphics are clips on their own track, captions are a subtitle file, and markers carry
what the prep found. One model, several writers:

    Timeline(name, fps=(25, 1), width=1920, height=1080)
      .sources  {id: Source(path, duration, fps, width, height, has_video, has_audio, audio_channels)}
      .tracks   [Track("V1", "video", [Item(src, t_in, t_out, at, scale_keys=[(t, 1.12)], volume_db=None)]), ...]
      .markers  [Marker(at, name, note, kind="chapter" | "marker", color="purple", dur=0)]

Every time is snapped to the timeline's frame grid before it is written, so what the readers parse back
(`scripts/verify_export.py`) can be compared to the model frame for frame. Stdlib only: `xml.etree`.

Resolve imports FCPXML reliably up to 1.8 (1.10 is reported as not imported by Resolve Studio 20.2.3) and reads
captions separately as SRT; Premiere reads FCP7 XML. Nothing here is claimed to import until the editor test kit
(`reel.py shoot testkit`) has been run in each NLE.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path
from urllib.parse import quote

MARKER_COLORS = {"red", "orange", "yellow", "green", "cyan", "blue", "purple", "pink"}


@dataclass
class Source:
    path: str
    duration: float
    fps: tuple[int, int] = (25, 1)
    width: int = 1920
    height: int = 1080
    has_video: bool = True
    has_audio: bool = True
    audio_channels: int = 2
    audio_rate: int = 48000
    name: str = ""


@dataclass
class Item:
    src: str
    t_in: float          # source seconds
    t_out: float
    at: float            # timeline seconds
    enabled: bool = True
    scale_keys: list[tuple[float, float]] = field(default_factory=list)   # (seconds from the item's start, scale ×)
    volume_db: float | None = None
    name: str = ""
    video_only: bool = False     # picture only: its sound is elsewhere on the timeline (a mic, or an audio track)


@dataclass
class Track:
    name: str
    kind: str            # "video" | "audio"
    items: list[Item] = field(default_factory=list)


@dataclass
class Marker:
    at: float
    name: str
    note: str = ""
    kind: str = "marker"   # "marker" | "chapter"
    color: str = "blue"
    dur: float = 0.0


@dataclass
class Timeline:
    name: str
    fps: tuple[int, int] = (25, 1)
    width: int = 1920
    height: int = 1080
    sources: dict[str, Source] = field(default_factory=dict)
    tracks: list[Track] = field(default_factory=list)
    markers: list[Marker] = field(default_factory=list)

    # ---- frame grid
    def frames(self, seconds: float) -> int:
        n, d = self.fps
        return int(round(seconds * n / d))

    def duration_frames(self) -> int:
        end = 0
        for tr in self.tracks:
            for it in tr.items:
                end = max(end, self.frames(it.at) + self.frames(it.t_out - it.t_in))
        return end

    def video_tracks(self) -> list[Track]:
        return [t for t in self.tracks if t.kind == "video"]

    def audio_tracks(self) -> list[Track]:
        return [t for t in self.tracks if t.kind == "audio"]


def tracks_for(name: str, kind: str, items: list[Item], fps: tuple[int, int]) -> list[Track]:
    """Clips on one NLE track may not overlap: pack the items into as few tracks as it takes (first fit, by start)."""
    lanes: list[list[Item]] = []
    ends: list[int] = []
    for it in sorted(items, key=lambda x: x.at):
        a = int(round(it.at * fps[0] / fps[1]))
        b = a + int(round((it.t_out - it.t_in) * fps[0] / fps[1]))
        k = next((i for i, e in enumerate(ends) if e <= a), None)
        if k is None:
            lanes.append([it]); ends.append(b)
        else:
            lanes[k].append(it); ends[k] = b
    return [Track(name if i == 0 else f"{name} ({i + 1})", kind, lane) for i, lane in enumerate(lanes)]


def fps_of(rate: float) -> tuple[int, int]:
    """23.976/29.97/59.94 → NTSC rationals; everything else integer."""
    for n in (24, 30, 60, 120):
        if abs(rate - n * 1000 / 1001) < 0.01:
            return (n * 1000, 1001)
    return (max(1, int(round(rate))), 1)


def file_url(path: str) -> str:
    return "file://" + quote(str(Path(path).resolve()))


# -------- FCPXML 1.8 -------------------------------------------------------------


def _t(frames: int, fps: tuple[int, int]) -> str:
    """Rational seconds on the frame grid: 3 frames at 30000/1001 → '3003/30000s'."""
    n, d = fps
    if frames == 0:
        return "0s"
    f = Fraction(frames * d, n)
    return f"{f.numerator}s" if f.denominator == 1 else f"{f.numerator}/{f.denominator}s"


def _q(f: Fraction) -> str:
    """An exact rational time."""
    if f == 0:
        return "0s"
    return f"{f.numerator}s" if f.denominator == 1 else f"{f.numerator}/{f.denominator}s"


def _src_t(seconds: float, fps: tuple[int, int]) -> Fraction:
    """Source time on the source's own frame grid: an in-point of 15.0 s in a 30 fps file stays 15 s even on a
    29.97 timeline (snapping it to the timeline's grid would move it by a fraction of a frame)."""
    n, d = fps
    return Fraction(int(round(seconds * n / d)) * d, n)


def to_fcpxml(tl: Timeline) -> str:
    fps = tl.fps
    root = ET.Element("fcpxml", version="1.8")
    res = ET.SubElement(root, "resources")
    ET.SubElement(res, "format", id="r0", name=f"FFVideoFormat{tl.height}p{round(fps[0] / fps[1] * 100) / 100:g}",
                  frameDuration=_t(1, fps), width=str(tl.width), height=str(tl.height))
    asset_id: dict[str, str] = {}
    for i, (sid, s) in enumerate(tl.sources.items(), start=1):
        attrs = {"id": f"a{i}", "name": s.name or Path(s.path).name, "src": file_url(s.path), "start": "0s",
                 "duration": _t(tl.frames(s.duration), fps), "hasVideo": "1" if s.has_video else "0",
                 "hasAudio": "1" if s.has_audio else "0"}
        if s.has_video:
            fid = f"f{i}"
            ET.SubElement(res, "format", id=fid, frameDuration=_t(1, s.fps), width=str(s.width), height=str(s.height))
            attrs["format"] = fid
        if s.has_audio:
            attrs.update({"audioSources": "1", "audioChannels": str(s.audio_channels), "audioRate": str(s.audio_rate)})
        ET.SubElement(res, "asset", **attrs)
        asset_id[sid] = f"a{i}"

    lib = ET.SubElement(root, "library")
    ev = ET.SubElement(lib, "event", name=tl.name)
    proj = ET.SubElement(ev, "project", name=tl.name)
    total = tl.duration_frames()
    seq = ET.SubElement(proj, "sequence", format="r0", duration=_t(total, fps), tcStart="0s",
                        tcFormat="DF" if fps[1] == 1001 and fps[0] in (30000, 60000) else "NDF",
                        audioLayout="stereo", audioRate="48k")
    spine = ET.SubElement(seq, "spine")

    # the primary storyline: V1, with gaps so every moment has a parent for connected clips and markers
    v = tl.video_tracks()
    primary = sorted(v[0].items, key=lambda x: x.at) if v else []
    parents: list[tuple[int, int, ET.Element, Fraction]] = []   # (offset, duration) in timeline frames, element, local start
    cursor = 0
    for it in primary:
        at, dur = tl.frames(it.at), tl.frames(it.t_out - it.t_in)
        if at > cursor:
            g = ET.SubElement(spine, "gap", name="Gap", offset=_t(cursor, fps), start="0s", duration=_t(at - cursor, fps))
            parents.append((cursor, at - cursor, g, Fraction(0)))
        el = _asset_clip(spine, tl, it, asset_id, lane=None, offset=Fraction(at * fps[1], fps[0]))
        parents.append((at, dur, el, _src_t(it.t_in, tl.sources[it.src].fps)))
        cursor = at + dur
    if cursor < total:
        g = ET.SubElement(spine, "gap", name="Gap", offset=_t(cursor, fps), start="0s", duration=_t(total - cursor, fps))
        parents.append((cursor, total - cursor, g, Fraction(0)))

    def local(p: tuple, frame: int) -> Fraction:
        """A timeline frame in the parent's own time (its source time for a clip, from 0 for a gap)."""
        return p[3] + Fraction((frame - p[0]) * fps[1], fps[0])

    def parent_at(frame: int) -> tuple[int, int, ET.Element, Fraction]:
        for p in parents:
            if p[0] <= frame < p[0] + p[1]:
                return p
        return parents[-1]

    # connected clips: V2.. above (lanes 1, 2, …), audio below (lanes -1, -2, …)
    lanes = [(tr, i + 1) for i, tr in enumerate(v[1:])] + [(tr, -(i + 1)) for i, tr in enumerate(tl.audio_tracks())]
    connected: list[tuple[int, int, ET.Element, Fraction]] = []
    for tr, lane in lanes:
        for it in sorted(tr.items, key=lambda x: x.at):
            at = tl.frames(it.at)
            p = parent_at(at)
            el = _asset_clip(p[2], tl, it, asset_id, lane=lane, offset=local(p, at), audio_only=tr.kind == "audio")
            connected.append((at, tl.frames(it.t_out - it.t_in), el, _src_t(it.t_in, tl.sources[it.src].fps)))   # pictures first

    for m in sorted(tl.markers, key=lambda x: x.at):
        at = tl.frames(m.at)
        p = parent_at(at)
        if p[2].tag == "gap":
            # a marker on a gap is dropped by OpenTimelineIO's reader (and unproven in the NLEs): hang it on the
            # picture that is on screen at that frame instead, in that clip's own time
            p = next((c for c in connected if c[0] <= at < c[0] + c[1]), p)
        # chapters go out as plain markers named "Chapter: …": every reader and NLE takes <marker>, while
        # <chapter-marker> is dropped by OpenTimelineIO's reader and unproven in Resolve
        attrs = {"start": _q(local(p, at)), "duration": _t(max(1, tl.frames(m.dur)), fps),
                 "value": ("Chapter: " if m.kind == "chapter" else "") + m.name}
        if m.note:
            attrs["note"] = m.note
        ET.SubElement(p[2], "marker", **attrs)
    _indent(root)
    return '<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE fcpxml>\n' + ET.tostring(root, encoding="unicode") + "\n"


def _asset_clip(parent: ET.Element, tl: Timeline, it: Item, asset_id: dict, lane: int | None, offset: Fraction,
                audio_only: bool = False) -> ET.Element:
    """offset: in the parent's time (the sequence for the spine). start: the source's own grid. duration: the
    timeline's grid, so every cut lands on a timeline frame."""
    fps = tl.fps
    src = tl.sources[it.src]
    start = _src_t(it.t_in, src.fps) if src.has_video else Fraction(tl.frames(it.t_in) * fps[1], fps[0])
    attrs = {"ref": asset_id[it.src], "offset": _q(offset), "name": it.name or Path(src.path).stem,
             "start": _q(start), "duration": _t(tl.frames(it.t_out - it.t_in), fps)}
    if lane is not None:
        attrs["lane"] = str(lane)
    if audio_only and src.has_video:
        attrs["srcEnable"] = "audio"
    elif it.video_only and src.has_audio:
        attrs["srcEnable"] = "video"
    if not it.enabled:
        attrs["enabled"] = "0"
    el = ET.SubElement(parent, "asset-clip", **attrs)
    if it.scale_keys and src.has_video:
        at = ET.SubElement(el, "adjust-transform")
        p = ET.SubElement(at, "param", name="scale", key="scale", value="1 1")
        ka = ET.SubElement(p, "keyframeAnimation")
        for t, s in it.scale_keys:
            ET.SubElement(ka, "keyframe", time=_q(start + Fraction(tl.frames(t) * fps[1], fps[0])), value=f"{s:.4f} {s:.4f}")
    if it.volume_db is not None and src.has_audio:
        ET.SubElement(el, "adjust-volume", amount=f"{it.volume_db:.1f}dB")
    return el


# -------- FCP7 XML (xmeml v5) --------------------------------------------------------


def _rate(parent: ET.Element, fps: tuple[int, int]) -> None:
    r = ET.SubElement(parent, "rate")
    ET.SubElement(r, "timebase").text = str(round(fps[0] / fps[1]))
    ET.SubElement(r, "ntsc").text = "TRUE" if fps[1] == 1001 else "FALSE"


def to_xmeml(tl: Timeline) -> str:
    fps = tl.fps
    root = ET.Element("xmeml", version="5")
    seq = ET.SubElement(root, "sequence", id="sequence-1")
    ET.SubElement(seq, "name").text = tl.name
    ET.SubElement(seq, "duration").text = str(tl.duration_frames())
    _rate(seq, fps)
    media = ET.SubElement(seq, "media")
    video = ET.SubElement(media, "video")
    fmt = ET.SubElement(ET.SubElement(video, "format"), "samplecharacteristics")
    _rate(fmt, fps)
    ET.SubElement(fmt, "width").text = str(tl.width)
    ET.SubElement(fmt, "height").text = str(tl.height)
    ET.SubElement(fmt, "pixelaspectratio").text = "square"
    audio = ET.SubElement(media, "audio")
    files_written: set[str] = set()
    n = [0]

    def clipitem(track_el: ET.Element, it: Item, kind: str) -> None:
        n[0] += 1
        src = tl.sources[it.src]
        ci = ET.SubElement(track_el, "clipitem", id=f"clipitem-{n[0]}")
        ET.SubElement(ci, "name").text = it.name or Path(src.path).stem
        ET.SubElement(ci, "enabled").text = "TRUE" if it.enabled else "FALSE"
        ET.SubElement(ci, "duration").text = str(tl.frames(src.duration))
        _rate(ci, fps)
        start, dur = tl.frames(it.at), tl.frames(it.t_out - it.t_in)
        ET.SubElement(ci, "start").text = str(start)
        ET.SubElement(ci, "end").text = str(start + dur)
        ET.SubElement(ci, "in").text = str(tl.frames(it.t_in))
        ET.SubElement(ci, "out").text = str(tl.frames(it.t_in) + dur)
        fid = f"file-{it.src}"
        f = ET.SubElement(ci, "file", id=fid)
        if fid not in files_written:
            files_written.add(fid)
            ET.SubElement(f, "name").text = Path(src.path).name
            ET.SubElement(f, "pathurl").text = file_url(src.path)
            _rate(f, fps)
            ET.SubElement(f, "duration").text = str(tl.frames(src.duration))
            fm = ET.SubElement(f, "media")
            if src.has_video:
                sc = ET.SubElement(ET.SubElement(fm, "video"), "samplecharacteristics")
                _rate(sc, src.fps)
                ET.SubElement(sc, "width").text = str(src.width)
                ET.SubElement(sc, "height").text = str(src.height)
            if src.has_audio:
                au = ET.SubElement(fm, "audio")
                sc = ET.SubElement(au, "samplecharacteristics")
                ET.SubElement(sc, "depth").text = "16"
                ET.SubElement(sc, "samplerate").text = str(src.audio_rate)
                ET.SubElement(au, "channelcount").text = str(src.audio_channels)
        if kind == "audio":
            st = ET.SubElement(ci, "sourcetrack")
            ET.SubElement(st, "mediatype").text = "audio"
            ET.SubElement(st, "trackindex").text = "1"
            if it.volume_db is not None:
                flt = ET.SubElement(ci, "filter")
                eff = ET.SubElement(flt, "effect")
                ET.SubElement(eff, "name").text = "Audio Levels"
                ET.SubElement(eff, "effectid").text = "audiolevels"
                ET.SubElement(eff, "effectcategory").text = "audiolevels"
                ET.SubElement(eff, "effecttype").text = "audiolevels"
                ET.SubElement(eff, "mediatype").text = "audio"
                prm = ET.SubElement(eff, "parameter")
                ET.SubElement(prm, "parameterid").text = "level"
                ET.SubElement(prm, "name").text = "Level"
                ET.SubElement(prm, "value").text = f"{10 ** (it.volume_db / 20):.6f}"
        elif it.scale_keys:
            flt = ET.SubElement(ci, "filter")
            eff = ET.SubElement(flt, "effect")
            ET.SubElement(eff, "name").text = "Basic Motion"
            ET.SubElement(eff, "effectid").text = "basic"
            ET.SubElement(eff, "effectcategory").text = "motion"
            ET.SubElement(eff, "effecttype").text = "motion"
            ET.SubElement(eff, "mediatype").text = "video"
            prm = ET.SubElement(eff, "parameter")
            ET.SubElement(prm, "parameterid").text = "scale"
            ET.SubElement(prm, "name").text = "Scale"
            ET.SubElement(prm, "value").text = "100"
            for t, s in it.scale_keys:
                k = ET.SubElement(prm, "keyframe")
                ET.SubElement(k, "when").text = str(tl.frames(it.t_in) + tl.frames(t))
                ET.SubElement(k, "value").text = f"{s * 100:.2f}"

    for tr in tl.video_tracks():
        t_el = ET.SubElement(video, "track")
        for it in sorted(tr.items, key=lambda x: x.at):
            clipitem(t_el, it, "video")
    for tr in tl.audio_tracks():
        t_el = ET.SubElement(audio, "track")
        for it in sorted(tr.items, key=lambda x: x.at):
            clipitem(t_el, it, "audio")
    for m in sorted(tl.markers, key=lambda x: x.at):
        mk = ET.SubElement(seq, "marker")
        ET.SubElement(mk, "name").text = ("Chapter: " if m.kind == "chapter" else "") + m.name
        ET.SubElement(mk, "comment").text = m.note
        ET.SubElement(mk, "in").text = str(tl.frames(m.at))
        ET.SubElement(mk, "out").text = str(tl.frames(m.at + m.dur) if m.dur else -1)
    _indent(root)
    return '<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE xmeml>\n' + ET.tostring(root, encoding="unicode") + "\n"


# -------- SRT -----------------------------------------------------------------------


def _srt_time(t: float) -> str:
    ms = int(round(max(0.0, t) * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def to_srt(cues: list[tuple[float, float, str]]) -> str:
    out = []
    for i, (a, b, text) in enumerate(cues, start=1):
        out.append(f"{i}\n{_srt_time(a)} --> {_srt_time(max(b, a + 0.05))}\n{text.strip()}\n")
    return "\n".join(out)


def _indent(el: ET.Element) -> None:
    if hasattr(ET, "indent"):
        ET.indent(el, space="  ")


def summary(tl: Timeline) -> dict:
    """What the readers must find again: per track, (name, frames in, frames out, frames at)."""
    rates = {tuple(s.fps) for s in tl.sources.values() if s.has_video}
    return {"fps": list(tl.fps), "mixed_rates": bool(rates - {tuple(tl.fps)}), "tracks": [
        {"name": tr.name, "kind": tr.kind, "items": [
            {"src": it.src, "in": tl.frames(it.t_in), "out": tl.frames(it.t_in) + tl.frames(it.t_out - it.t_in),
             "at": tl.frames(it.at)} for it in sorted(tr.items, key=lambda x: x.at)]} for tr in tl.tracks],
        "markers": [{"at": tl.frames(m.at), "name": m.name, "kind": m.kind} for m in sorted(tl.markers, key=lambda x: x.at)],
        "duration": tl.duration_frames()}

