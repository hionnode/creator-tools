"""The render review page: watch the rendered video and leave notes at exact times (with the beat strip #9).

    python3 $ENGINE/review_render.py <project> [--open]

Writes <project>/review-render.html, one self-contained page (works from file://; the video loads by relative path):
  player      final.mp4, else preview.mp4 (fingerprint.pick_video)
  keys        M note at the current time · Space play/pause (loops the range when one is set) · I / O set the range
              in / out (or Shift+drag on the bar) · X clear the range · , . one frame back / forward (30 fps)
              · [ ] previous / next scene start · #t=12.4 in the URL opens at that time; "Copy link" makes one
  scenes      from timeline.json, with start times; click to seek
  notes       sorted by time, each with its timecode (mm:ss.ff at 30 fps) and the scene it falls in; kept in this
              browser (localStorage) under the project and the render fingerprint, so a new render starts clean
  beat strip  from review/timeline-audit.json (audit.py, `./xv audit NN`), when present: per scene, every tween
              as a bar, the voice-over words as ticks, the audit findings as markers; click any of them to seek
  before/after  for every range `xv render NN --scene|--range` rendered twice from different sources,
              renders/prev-<label>.mp4 and renders/partial-<label>.mp4 side by side; "Play both" starts them together
              and seeking one seeks the other (partial.py keeps the previous render)
"Copy feedback" writes plain text in the storyboard review's shape, so `./xv feedback` files it:

    Review of 00-overview (render):
    render: video:3f1c0a9e5b21
    - 00-overview s02-seeds 00:14.12: note — <the owner's words>
    - 00-overview s03-watering 00:25.03-00:27.00: note — <the owner's words>

The page only shows the video and collects the owner's notes; it never writes script or voice-over text.
Same inputs give a byte-identical page (no clock, no randomness; JSON with sorted keys).
"""
import argparse, json, math, re, subprocess, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import safepath  # noqa: E402
from fingerprint import fingerprint, inputs_label, num, pick_video  # noqa: E402
from review import CSS as HOUSE_CSS, esc, frames as story_frames  # noqa: E402

FPS = 30
AUDIT = Path("review") / "timeline-audit.json"
STRIP_W = 1000  # beat-strip SVG width in user units (scaled to the column)


# ---------------------------------------------------------------- pure: time
def frame_of(t: float, fps: int = FPS) -> int:
    """Seconds → whole frame index, rounding half up (same as the page's JS, unlike Python's round())."""
    return math.floor(t * fps + 0.5)


def timecode(t: float, fps: int = FPS) -> str:
    """mm:ss.ff with ff the frame within the second (00–29 at 30 fps). Negative times clamp to 00:00.00."""
    f = max(0, frame_of(t, fps))
    return f"{f // (60 * fps):02d}:{f % (60 * fps) // fps:02d}.{f % fps:02d}"


def scene_at(scenes: list[dict], t: float, fps: int = FPS) -> str:
    """The id of the scene playing at `t`: half-open [start, start + duration) on the frame grid. Before the first
    scene → the first; at or past the end → the last."""
    if not scenes:
        raise ValueError("no scenes (fix: run ./xv voice NN so timeline.json lists them)")
    f, hit = frame_of(t, fps), scenes[0]["id"]
    for s in scenes:
        if frame_of(s["start"], fps) <= f:
            hit = s["id"]
    return hit


def step_scene(scenes: list[dict], t: float, direction: int, fps: int = FPS) -> float | None:
    """The scene start `[` (direction -1) or `]` (+1) jumps to from `t`: the nearest start strictly before / after
    the current frame, so `[` at a scene's start goes to the previous scene. None when there is nowhere to go."""
    if direction not in (-1, 1):
        raise ValueError("direction must be -1 or 1")
    f = frame_of(t, fps)
    starts = [s["start"] for s in scenes]
    if direction < 0:
        before = [s for s in starts if frame_of(s, fps) < f]
        return before[-1] if before else None
    after = [s for s in starts if frame_of(s, fps) > f]
    return after[0] if after else None


# ---------------------------------------------------------------- pure: notes export
def note_label(scenes: list[dict], note: dict) -> str:
    """'<scene id> <timecode>' or '<scene id> <in>-<out>' for a note made while a range was set."""
    lab = f"{scene_at(scenes, note['t'])} {timecode(note['t'])}"
    return lab + (f"-{timecode(note['t2'])}" if note.get("t2") is not None else "")


def export_text(project: str, fp: str, scenes: list[dict], notes: list[dict]) -> str:
    """The "Copy feedback" text. The page's JS (exportText) mirrors this function line for line."""
    lines = [f"Review of {project} (render):", f"render: {fp}"]
    for n in sorted(notes, key=lambda n: (frame_of(n["t"]), n.get("id", 0))):
        text = re.sub(r"\s+", " ", n.get("text", "")).strip()
        if text:
            lines.append(f"- {project} {note_label(scenes, n)}: note — {text}")
    return "\n".join(lines) if len(lines) > 2 else "Review: nothing marked yet."


# ---------------------------------------------------------------- pure: beat strip
def lanes(intervals: list[tuple[float, float]], gap: float = 0.0) -> list[int]:
    """Greedy lane per interval (in the given order): the first lane free by the interval's start (+ gap)."""
    free: list[float] = []
    out = []
    for a, b in intervals:
        for i, end in enumerate(free):
            if end + gap <= a:
                free[i] = b
                out.append(i)
                break
        else:
            free.append(b)
            out.append(len(free) - 1)
    return out


def load_audit(p: Path) -> dict | None:
    f = p / AUDIT
    if not f.exists():
        return None
    audit = json.loads(f.read_text())
    if audit.get("schema_version") != 1:
        sys.exit(f"{f}: schema_version {audit.get('schema_version')!r}, this page reads 1.\n"
                 f"  fix: ./xv audit {num(p.name)}   (rewrite it with the current audit.py)")
    return audit


def strip_items(scene: dict) -> dict:
    """One audit scene → what its strip draws, times converted to global seek targets (start + local).
    tweens: [{a, b, lane, g, label}], words: [{t, g, w, row}], findings: [{t, g, code, severity, detail}]."""
    start = float(scene["start"])
    tw = sorted(scene.get("tweens", []), key=lambda x: (x["start"], x["end"], str(x.get("target", ""))))
    ln = lanes([(x["start"], max(x["end"], x["start"])) for x in tw], gap=0.02)
    tweens = [{"a": x["start"], "b": max(x["end"], x["start"]), "lane": l, "g": round(start + x["start"], 3),
               "label": f'{x.get("target", "?")} · {", ".join(x.get("props", []))} · {x.get("ease", "")} · '
                        f'{x["start"]:.2f}–{x["end"]:.2f}s'} for x, l in zip(tw, ln)]
    words = sorted(scene.get("words", []), key=lambda w: w["t"])
    dur = max(float(scene.get("duration", 0)), 0.001)
    # label rows: a word's label needs about 7 units per character at the strip's scale
    rows = lanes([(w["t"] / dur * STRIP_W, w["t"] / dur * STRIP_W + 7 * len(w["w"]) + 6) for w in words])
    words_out = [{"t": w["t"], "g": round(start + w["t"], 3), "w": w["w"], "row": r % 3} for w, r in zip(words, rows)]
    findings = [{"t": x["t"], "g": round(start + x["t"], 3), "code": x.get("code", ""),
                 "severity": x.get("severity", "warn"), "detail": x.get("detail", "")}
                for x in sorted(scene.get("findings", []), key=lambda x: (x["t"], x.get("code", "")))]
    return {"tweens": tweens, "words": words_out, "findings": findings}


def strip_svg(scene: dict) -> str:
    """The beat strip of one audit scene as inline SVG (scene-local x axis, 0 → duration)."""
    it = strip_items(scene)
    dur = max(float(scene.get("duration", 0)), 0.001)
    x = lambda t: round(min(max(t, 0), dur) / dur * STRIP_W, 1)  # noqa: E731
    n_lanes = max([t["lane"] for t in it["tweens"]], default=-1) + 1
    lane_h, top = 7, 18
    words_y = top + n_lanes * lane_h + 10
    find_y = words_y + 3 * 13 + 14
    h = find_y + 16
    out = [f'<svg class="strip" viewBox="0 0 {STRIP_W} {h}" data-dur="{dur}" data-start="{scene["start"]}" '
           f'role="img" aria-label="beat strip of {esc(scene["id"])}">']
    for s in range(0, int(dur) + 1):  # the axis: a tick per second, a label every 2 s
        out.append(f'<line class="ax" x1="{x(s)}" y1="10" x2="{x(s)}" y2="{h}"/>')
        if s % 2 == 0:
            out.append(f'<text class="axl" x="{x(s) + 2}" y="9">{s}s</text>')
    for t in it["tweens"]:
        w = max(x(t["b"]) - x(t["a"]), 1.5)
        out.append(f'<rect class="tw seek" data-t="{t["g"]}" x="{x(t["a"])}" y="{top + t["lane"] * lane_h}" '
                   f'width="{round(w, 1)}" height="{lane_h - 2}" rx="1.5"><title>{esc(t["label"])}</title></rect>')
    for w in it["words"]:
        y = words_y + w["row"] * 13
        out.append(f'<g class="wd seek" data-t="{w["g"]}"><line x1="{x(w["t"])}" y1="{words_y - 6}" x2="{x(w["t"])}" '
                   f'y2="{y + 2}"/><text x="{x(w["t"]) + 2}" y="{y + 9}">{esc(w["w"])}</text>'
                   f'<title>{esc(w["w"])} · {w["t"]:.2f}s</title></g>')
    for f in it["findings"]:
        cx = x(f["t"])
        out.append(f'<g class="fd {esc(f["severity"])} seek" data-t="{f["g"]}"><path d="M{cx} {find_y}l-6 11h12z"/>'
                   f'<title>{esc(f["code"])} · {f["t"]:.2f}s · {esc(f["detail"])}</title></g>')
    out.append(f'<line class="sph" x1="-10" y1="0" x2="-10" y2="{h}"/></svg>')
    fl = "".join(f'<li><button class="tc seek" data-t="{f["g"]}">{timecode(f["g"])}</button> '
                 f'<b class="sev {esc(f["severity"])}">{esc(f["code"])}</b> {esc(f["detail"])}</li>' for f in it["findings"])
    counts = f'{len(it["tweens"])} tweens · {len(it["words"])} words · {len(it["findings"])} findings'
    return "".join(out) + f'<div class="mono">{counts}</div>' + (f'<ul class="finds">{fl}</ul>' if fl else "")


def beat_strip(p: Path, audit: dict | None) -> str:
    if audit is None:
        return (f'<div class="notice">No beat strip yet: run <code>./xv audit {esc(num(p.name))}</code> to write '
                f'<code>review/timeline-audit.json</code>, then rebuild this page.</div>')
    if audit.get("fps", FPS) != FPS:
        sys.exit(f"{p / AUDIT}: fps {audit.get('fps')}, this page steps at {FPS}.\n  fix: re-run ./xv audit {num(p.name)}")
    return "".join(f'<div class="bs" data-scene="{esc(s["id"])}" hidden><div class="mono">BEAT STRIP · '
                   f'{esc(s["id"])}</div>{strip_svg(s)}</div>' for s in audit["scenes"])


# ---------------------------------------------------------------- before / after
def partial_pairs(p: Path) -> list[dict]:
    """Every range rendered before and after: renders/prev-<label>.mp4 with its renders/partial-<label>.mp4, sorted by
    label. Each: {label, before, after, scenes, start} (paths relative to the project, checked by safepath)."""
    out = []
    for prev in sorted((p / "renders").glob("prev-*.mp4")) if (p / "renders").is_dir() else []:
        label = prev.stem.removeprefix("prev-")
        before, after = f"renders/prev-{label}.mp4", f"renders/partial-{label}.mp4"
        try:
            if not safepath.inside(p, after).exists():
                continue
        except safepath.SafePathError:
            continue
        meta = p / "renders" / f"partial-{label}.json"
        m = json.loads(meta.read_text()) if meta.exists() else {}
        out.append({"label": label, "before": before, "after": after, "scenes": m.get("scenes", []),
                    "start": m.get("source_start")})
    return out


def before_after(pairs: list[dict]) -> str:
    """The side-by-side section; empty when no range was rendered twice."""
    if not pairs:
        return ""
    rows = []
    for x in pairs:
        where = (f" · from {timecode(x['start'])}" if isinstance(x["start"], (int, float)) else "")
        rows.append(f'<div class="ba" data-label="{esc(x["label"])}"><div class="mono">BEFORE / AFTER · '
                    f'{esc(", ".join(x["scenes"]) or x["label"])}{where} <button class="baplay">Play both</button></div>'
                    f'<div class="bav"><figure><video src="{esc(x["before"])}" preload="metadata" muted playsinline>'
                    f'</video><figcaption class="mono">before · {esc(x["before"])}</figcaption></figure>'
                    f'<figure><video src="{esc(x["after"])}" preload="metadata" muted playsinline></video>'
                    f'<figcaption class="mono">after · {esc(x["after"])}</figcaption></figure></div></div>')
    return "".join(rows)


BA_JS = r"""
document.querySelectorAll('.ba').forEach(b=>{const [x,y]=b.querySelectorAll('video');let lock=false;
const sync=(a,c)=>a.addEventListener('seeked',()=>{if(lock)return;lock=true;c.currentTime=a.currentTime;
setTimeout(()=>{lock=false},0)});sync(x,y);sync(y,x);
b.querySelector('.baplay').onclick=()=>{x.currentTime=0;y.currentTime=0;x.play();y.play()}});
"""


# ---------------------------------------------------------------- page
EXTRA_CSS = """
main.rr{max-width:1440px}.grid{display:grid;grid-template-columns:minmax(0,1fr) 360px;gap:22px;align-items:start}
video{width:100%;background:#000;border-radius:8px;display:block;aspect-ratio:16/9}
#bar{position:relative;height:30px;margin:10px 0 6px;background:#fff;border:1px solid var(--line);border-radius:6px;
cursor:pointer;user-select:none;overflow:hidden}
#bar .seg{position:absolute;top:0;bottom:0;border-right:1px solid var(--line);font:10px "IBM Plex Mono",monospace;
color:var(--muted);padding:2px 3px;overflow:hidden;white-space:nowrap}
#bar .seg.cur{background:#EEF2F6}#rng{position:absolute;top:0;bottom:0;background:rgba(255,207,112,.45);display:none}
#ph{position:absolute;top:0;bottom:0;width:2px;background:var(--red);left:0}
#bar .nm{position:absolute;bottom:0;width:2px;height:9px;background:var(--blue)}
.ctl{display:flex;gap:6px;flex-wrap:wrap;align-items:center}
.ctl button,.tc,.side button{border:1px solid var(--line);background:#fff;border-radius:6px;padding:5px 10px;
cursor:pointer;font:13px "IBM Plex Sans",system-ui,sans-serif;color:var(--ink)}
#now{font:600 18px "IBM Plex Mono",monospace;min-width:108px}#nowscene{margin-right:auto}
.tc{font-family:"IBM Plex Mono",monospace;font-size:12px;padding:2px 6px}
.keys{font-size:12.5px;color:var(--muted);margin:10px 0 0}.keys kbd{font:11px "IBM Plex Mono",monospace;
border:1px solid var(--line);border-bottom-width:2px;border-radius:4px;padding:0 4px;background:#fff;color:var(--ink)}
.side section.card{padding:14px 16px}.side h2{font-size:17px;margin-bottom:8px}
ol.scenes{list-style:none;margin:0;padding:0;max-height:340px;overflow:auto}
ol.scenes li{display:flex;gap:8px;align-items:baseline;padding:3px 4px;border-radius:5px;cursor:pointer}
ol.scenes li.cur{background:#EEF2F6}ol.scenes li span.t{font-size:13px}
#notes .note{border-top:1px solid var(--line);padding:8px 0}#notes .note:first-child{border-top:0}
#notes .note textarea{width:100%;margin-top:4px}#notes .del{float:right;border:0;background:none;color:var(--muted);
cursor:pointer;font-size:12px}.empty{color:var(--muted);font-size:13.5px}
.bs{margin-top:14px;background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px 12px}
svg.strip{width:100%;height:auto;display:block;margin-top:4px}
svg .ax{stroke:#ECE8DF;stroke-width:1}svg .axl{font:10px "IBM Plex Mono",monospace;fill:var(--muted)}
svg .tw{fill:var(--blue);opacity:.75;cursor:pointer}svg .tw:hover{opacity:1}
svg .wd line{stroke:var(--muted);stroke-width:1}svg .wd text{font:11px "IBM Plex Sans",sans-serif;fill:var(--ink);cursor:pointer}
svg .fd path{fill:var(--amber);cursor:pointer}svg .fd.error path{fill:var(--red)}svg .fd.info path{fill:var(--muted)}
svg .sph{stroke:var(--red);stroke-width:2}
ul.finds{margin:6px 0 0;padding-left:0;list-style:none;font-size:13px}ul.finds li{margin:3px 0}
.sev{font:500 11px "IBM Plex Mono",monospace;color:var(--amber)}.sev.error{color:var(--red)}
.notice{margin-top:14px;background:var(--card);border:1px dashed var(--line);border-radius:10px;padding:10px 14px;
font-size:13.5px;color:var(--muted)}
.ba{margin-top:14px;background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px 12px}
.bav{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:6px}.bav figure{margin:0}
.bav video{width:100%;background:#000;border-radius:6px;display:block;aspect-ratio:16/9}
.baplay{border:1px solid var(--line);background:#fff;border-radius:6px;padding:2px 8px;cursor:pointer;margin-left:8px}
@media (max-width:1000px){.grid{grid-template-columns:1fr}}
"""

JS = r"""
const D=JSON.parse(document.getElementById('data').textContent),FPS=D.fps,v=document.getElementById('v');
const KEY='review-render:'+D.project+':'+D.fp;let S={notes:[],next:1};
try{S=Object.assign(S,JSON.parse(localStorage.getItem(KEY)||'{}'))}catch(e){}
function save(){try{localStorage.setItem(KEY,JSON.stringify(S))}catch(e){}}
// time: whole frames, rounding half up (review_render.frame_of / timecode / scene_at / step_scene)
const fr=t=>Math.floor(t*FPS+0.5),p2=n=>String(n).padStart(2,'0');
function tc(t){const f=Math.max(0,fr(t));return p2(Math.floor(f/(60*FPS)))+':'+p2(Math.floor(f%(60*FPS)/FPS))+'.'+p2(f%FPS)}
function sceneAt(t){const f=fr(t);let h=D.scenes[0].id;for(const s of D.scenes)if(fr(s.start)<=f)h=s.id;return h}
function stepScene(t,d){const f=fr(t),st=D.scenes.map(s=>s.start);
if(d<0){const b=st.filter(s=>fr(s)<f);return b.length?b[b.length-1]:null}const a=st.filter(s=>fr(s)>f);return a.length?a[0]:null}
function label(n){return sceneAt(n.t)+' '+tc(n.t)+(n.t2!=null?'-'+tc(n.t2):'')}
function exportText(){const L=['Review of '+D.project+' (render):','render: '+D.fp];
[...S.notes].sort((a,b)=>fr(a.t)-fr(b.t)||a.id-b.id).forEach(n=>{const x=(n.text||'').replace(/\s+/g,' ').trim();
if(x)L.push('- '+D.project+' '+label(n)+': note — '+x)});return L.length>2?L.join('\n'):'Review: nothing marked yet.'}
// player
const snap=f=>Math.min(Math.max(f,0),fr(D.total))/FPS;
function seek(t){v.currentTime=snap(fr(t))}
let R=null;// the range {a,b} in seconds
function paintRange(){const r=document.getElementById('rng');if(!R){r.style.display='none';
document.getElementById('rtxt').textContent='no range';return}r.style.display='block';
r.style.left=(R.a/D.total*100)+'%';r.style.width=((R.b-R.a)/D.total*100)+'%';
document.getElementById('rtxt').textContent='range '+tc(R.a)+'-'+tc(R.b)}
function setIn(t){R={a:t,b:R&&R.b>t?R.b:Math.min(D.total,t+2)};paintRange()}
function setOut(t){R={a:R&&R.a<t?R.a:Math.max(0,t-2),b:t};paintRange()}
function toggle(){if(v.paused){if(R&&(v.currentTime<R.a||v.currentTime>=R.b))seek(R.a);v.play()}else v.pause()}
function tick(){if(R&&!v.paused&&v.currentTime>=R.b)v.currentTime=R.a;paint();requestAnimationFrame(tick)}
let lastScene='';
function paint(){const t=v.currentTime,sid=sceneAt(t);document.getElementById('now').textContent=tc(t);
document.getElementById('ph').style.left=(t/D.total*100)+'%';
if(sid!==lastScene){lastScene=sid;document.getElementById('nowscene').textContent=sid;
document.querySelectorAll('[data-scene]').forEach(e=>{const on=e.dataset.scene===sid;
if(e.classList.contains('bs'))e.hidden=!on;else e.classList.toggle('cur',on)})}
const bs=document.querySelector('.bs:not([hidden]) svg.strip');if(bs){const x=(t-+bs.dataset.start)/+bs.dataset.dur*1000,
l=bs.querySelector('.sph');l.setAttribute('x1',x);l.setAttribute('x2',x)}}
// the bar: click / drag seeks; Shift+drag sets the range
const bar=document.getElementById('bar');let drag=null;
const tAt=e=>{const b=bar.getBoundingClientRect();return snap(fr(Math.min(Math.max((e.clientX-b.left)/b.width,0),1)*D.total))};
bar.onmousedown=e=>{const t=tAt(e);drag={shift:e.shiftKey,a:t};if(!e.shiftKey)seek(t);e.preventDefault()};
window.addEventListener('mousemove',e=>{if(!drag)return;const t=tAt(e);if(drag.shift){R={a:Math.min(drag.a,t),b:Math.max(drag.a,t)};
paintRange()}else seek(t)});
window.addEventListener('mouseup',()=>{if(drag&&drag.shift&&R&&R.b-R.a<1/FPS){R=null;paintRange()}drag=null});
// notes
function renderNotes(){const box=document.getElementById('notes');box.innerHTML='';
const ns=[...S.notes].sort((a,b)=>fr(a.t)-fr(b.t)||a.id-b.id);
document.getElementById('count').textContent=ns.filter(n=>(n.text||'').trim()).length+' notes';
document.querySelectorAll('#bar .nm').forEach(e=>e.remove());
if(!ns.length){box.innerHTML='<div class="empty">No notes yet. Pause where something should change and press M.</div>'}
ns.forEach(n=>{const d=document.createElement('div');d.className='note';
d.innerHTML='<button class="del" title="Delete this note">delete</button><button class="tc"></button> <span class="mono"></span><textarea placeholder="What should change here?"></textarea>';
d.querySelector('.tc').textContent=tc(n.t)+(n.t2!=null?'-'+tc(n.t2):'');d.querySelector('.tc').onclick=()=>{seek(n.t);
if(n.t2!=null){R={a:n.t,b:n.t2};paintRange()}};d.querySelector('.mono').textContent=sceneAt(n.t);
const ta=d.querySelector('textarea');ta.value=n.text||'';ta.oninput=()=>{n.text=ta.value;save();
document.getElementById('count').textContent=S.notes.filter(n=>(n.text||'').trim()).length+' notes'};
ta.onkeydown=e=>{if(e.key==='Escape'){ta.blur()}};
d.querySelector('.del').onclick=()=>{S.notes=S.notes.filter(x=>x.id!==n.id);save();renderNotes()};
box.appendChild(d);n._ta=ta;const m=document.createElement('div');m.className='nm';m.style.left=(n.t/D.total*100)+'%';bar.appendChild(m)})}
function addNote(){v.pause();const t=snap(fr(v.currentTime)),n={id:S.next++,t:t,text:''};
if(R){n.t=R.a;n.t2=R.b}S.notes.push(n);save();renderNotes();n._ta.focus()}
// keys
document.addEventListener('keydown',e=>{if(/^(TEXTAREA|INPUT)$/.test(e.target.tagName)||e.metaKey||e.ctrlKey||e.altKey)return;
const t=v.currentTime,k=e.key;let s;
if(k===' '){toggle()}else if(k==='m'||k==='M'){addNote()}else if(k===','){v.pause();seek((fr(t)-1)/FPS)}
else if(k==='.'){v.pause();seek((fr(t)+1)/FPS)}else if(k==='['){if((s=stepScene(t,-1))!=null)seek(s)}
else if(k===']'){if((s=stepScene(t,1))!=null)seek(s)}else if(k==='i'||k==='I'){setIn(snap(fr(t)))}
else if(k==='o'||k==='O'){setOut(snap(fr(t)))}else if(k==='x'||k==='X'){R=null;paintRange()}else return;e.preventDefault()});
// clicks, links, copy
document.addEventListener('click',e=>{const el=e.target.closest('.seek,[data-seek]');if(!el)return;
seek(+(el.dataset.t||el.dataset.seek))});
const bind=(id,f)=>document.getElementById(id).onclick=f;
bind('bplay',toggle);bind('bback',()=>{v.pause();seek((fr(v.currentTime)-1)/FPS)});
bind('bfwd',()=>{v.pause();seek((fr(v.currentTime)+1)/FPS)});bind('bin',()=>setIn(snap(fr(v.currentTime))));
bind('bout',()=>setOut(snap(fr(v.currentTime))));bind('bclr',()=>{R=null;paintRange()});bind('bnote',addNote);
function copy(txt,btn,done){navigator.clipboard.writeText(txt).then(()=>{btn.textContent=done},
()=>{prompt('Copy this:',txt)})}
bind('blink',e=>copy(location.href.split('#')[0]+'#t='+(fr(v.currentTime)/FPS).toFixed(2),e.currentTarget,'Link copied'));
bind('copy',e=>copy(exportText(),e.currentTarget,'Copied: paste it into Claude Code'));
function fromHash(){const m=location.hash.match(/t=([\d.]+)/);if(m)seek(parseFloat(m[1]))}
window.addEventListener('hashchange',fromHash);
if(v.readyState>=1)fromHash();else v.addEventListener('loadedmetadata',fromHash,{once:true});
renderNotes();paintRange();requestAnimationFrame(tick);
"""


def scene_titles(p: Path) -> dict:
    """scene id → frame title from STORYBOARD.md (`- src: compositions/<id>.html`); {} without a storyboard."""
    if not (p / "STORYBOARD.md").exists():
        return {}
    out = {}
    for f in story_frames((p / "STORYBOARD.md").read_text()):
        sid = re.sub(r"^compositions/|\.html$", "", f["meta"].get("src", ""))
        if sid:
            out[sid] = f"Frame {f['n']} · {f['title']}"
    return out


def page(project: str, fp: str, video: str, scenes: list[dict], total: float, strip: str, has_audit: bool,
         inputs: str | None = None, pairs: str = "") -> str:
    """The whole page. Pure: same arguments → the same string."""
    data = {"fp": fp, "fps": FPS, "project": project, "total": total,
            "scenes": [{"id": s["id"], "start": s["start"]} for s in scenes]}
    js_data = json.dumps(data, sort_keys=True, separators=(",", ":")).replace("</", "<\\/")
    segs = "".join(f'<div class="seg" data-scene="{esc(s["id"])}" style="left:{s["start"] / total * 100:.4f}%;'
                   f'width:{s["duration"] / total * 100:.4f}%" title="{esc(s["id"])}">{esc(s["id"])}</div>' for s in scenes)
    items = "".join(f'<li data-scene="{esc(s["id"])}" data-seek="{s["start"]}"><span class="tc" data-seek="{s["start"]}">'
                    f'{timecode(s["start"])}</span><span class="t" data-seek="{s["start"]}"><b>{esc(s["id"])}</b>'
                    + (f'<br><span class="mono">{esc(s["title"])}</span>' if s.get("title") else "")
                    + "</span></li>" for s in scenes)
    keys = ('<p class="keys"><kbd>M</kbd> note here · <kbd>Space</kbd> play/pause (loops the range) · <kbd>I</kbd> '
            '<kbd>O</kbd> range in/out, or <kbd>Shift</kbd>+drag on the bar · <kbd>X</kbd> clear range · <kbd>,</kbd> '
            '<kbd>.</kbd> one frame · <kbd>[</kbd> <kbd>]</kbd> scene start</p>')
    how = ('<section class="card"><h2>How to review</h2><div style="font-size:13.5px">Watch it through once. Where '
           'something should change, pause and press <b>M</b> (with a range set, the note covers the range). '
           'Then <b>Copy feedback</b> and paste it into Claude Code. Notes stay in this browser, for this render.'
           '</div></section>')
    meta = (f"{len(scenes)} scenes · {timecode(total)} · {esc(video)} · render {esc(fp)}"
            + (f" ({esc(inputs)})" if inputs else "")
            + ("" if has_audit else " · no audit"))
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" '
            f'content="width=device-width,initial-scale=1"><title>Render review · {esc(project)}</title>'
            '<link rel="preconnect" href="https://fonts.googleapis.com"><link href="https://fonts.googleapis.com/css2?'
            'family=IBM+Plex+Mono&family=IBM+Plex+Sans:wght@400;500;600'
            f'&display=swap" rel="stylesheet"><style>{HOUSE_CSS}{EXTRA_CSS}</style></head>'
            f'<body data-project="{esc(project)}"><header><h1>Render review · {esc(project)}</h1>'
            f'<span class="mono">{meta}</span><span class="mono count" id="count"></span>'
            '<button class="primary" id="copy">Copy feedback</button></header>'
            f'<main class="rr"><div class="grid"><div class="left"><video id="v" src="{esc(video)}" preload="auto" '
            'playsinline></video>'
            f'<div id="bar">{segs}<div id="rng"></div><div id="ph"></div></div>'
            '<div class="ctl"><span id="now">00:00.00</span><span class="mono" id="nowscene"></span>'
            '<button id="bback" title="One frame back (,)">‹</button><button id="bplay" title="Play / pause (Space)">Play'
            '</button><button id="bfwd" title="One frame forward (.)">›</button><button id="bin" title="Range in (I)">In'
            '</button><button id="bout" title="Range out (O)">Out</button><button id="bclr" title="Clear the range (X)">'
            'Clear</button><span class="mono" id="rtxt"></span>'
            '<button id="blink">Copy link</button><button class="primary" id="bnote">Note here (M)</button></div>'
            f'{keys}{strip}{pairs}</div>'
            f'<aside class="side">{how}<section class="card"><h2>Notes</h2><div id="notes"></div></section>'
            f'<section class="card"><h2>Scenes</h2><ol class="scenes">{items}</ol></section></aside></div></main>'
            f'<script id="data" type="application/json">{js_data}</script><script>{JS}{BA_JS if pairs else ""}</script></body></html>')


def build(p: Path) -> Path:
    tlf = p / "timeline.json"
    if not tlf.exists():
        sys.exit(f"{p.name}: no timeline.json.\n  fix: ./xv voice {num(p.name)}   (it writes the measured timeline)")
    tl = json.loads(tlf.read_text())
    titles = scene_titles(p)
    scenes = [{"id": s["id"], "start": s["start"], "duration": s["duration"], "title": titles.get(s["id"], "")}
              for s in tl["scenes"]]
    video = pick_video(p)
    audit = load_audit(p)
    html_ = page(p.name, fingerprint(p), video.name, scenes, tl["total"], beat_strip(p, audit), audit is not None,
                 inputs_label(p), before_after(partial_pairs(p)))
    out = p / "review-render.html"
    if not out.exists() or out.read_text() != html_:  # an unchanged page is not rewritten
        out.write_text(html_)
    return out


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Build <project>/review-render.html, the render review page.")
    ap.add_argument("project")
    ap.add_argument("--open", action="store_true", help="open the page in the default browser")
    a = ap.parse_args(argv)
    p = Path(a.project).resolve()
    if not p.is_dir():
        sys.exit(f"no project folder {a.project}")
    out = build(p)
    print(out)
    if a.open:
        subprocess.run(["open", str(out)], check=False)


if __name__ == "__main__":
    main()
