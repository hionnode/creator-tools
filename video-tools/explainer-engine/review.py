"""The review page for an explainer video's sequence checkpoint: one HTML file the owner opens in a browser.

    python3 $ENGINE/review.py <project> [--open]
    python3 $ENGINE/review.py <parent-dir> --all 01-a 02-b … [--open]   # one page for several videos

Builds <project>/review.html from what the earlier steps wrote:
  STORYBOARD.md        the sequence: one card per `## Frame N — Title`, with its beat table
  timeline.json        measured start and duration per scene (timeline.py)
  vo/<id>.wav          the voice clip, playable on the card; vo/verify.json flags words the STT heard differently
  vo/audition/*.wav    voice auditions (vo.py --audition), one player each
  .map/<Screen>.png    the screens the frame uses (screen_map.py)
  REVIEW.md            optional: the checkpoint's open questions, one `- ` bullet each

Each frame card and question has OK / Change and a note box. "Copy feedback" puts one plain-text summary on the
clipboard for the owner to paste back into Claude Code. Notes are kept in this browser only (localStorage).
Audio and images load by relative path, so the page works straight from disk (file://).

Measure overlay: click a screen to zoom it, then press G (or "Measure gaps") to outline every box of its
screen map (.map/<Screen>.json); hover a box to see the gaps, in screen pixels, to its nearest neighbour on each
side. The gaps are computed here (`neighbour_gaps`, pure), so the page only draws them. Screen names from the
storyboard go through safepath, so a name like "../x" never reaches the page. Idea seen in Graphite's measure
tool (MIT/Apache-2.0).
"""
import html, json, re, subprocess, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import safepath  # noqa: E402

CSS = """
:root{--paper:#F2F5F8;--card:#FFFFFF;--ink:#16212E;--muted:#6B665C;--line:#D3DBE4;--red:#B5305C;--blue:#1E5AA8;
--green:#1A6B5A;--amber:#7A4B12;--hl:#FFCF70}
*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font:15px/1.5 "IBM Plex Sans",system-ui,sans-serif}
header{position:sticky;top:0;z-index:5;background:var(--paper);border-bottom:1px solid var(--line);padding:14px 32px;
display:flex;gap:16px;align-items:center;flex-wrap:wrap}
h1{font:600 24px/1.2 'IBM Plex Sans',sans-serif;margin:0}h2{font:600 20px/1.3 'IBM Plex Sans',sans-serif;margin:0}
.mono{font-family:"IBM Plex Mono",ui-monospace,monospace;font-size:12px;letter-spacing:.04em;color:var(--muted)}
main{max-width:1180px;margin:0 auto;padding:24px 32px 80px}
.how{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px 20px;margin-bottom:24px}
.how ol{margin:6px 0 0;padding-left:20px}
section.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:18px 20px;margin:0 0 18px}
section.card.ok{border-color:var(--green)}section.card.change{border-color:var(--red);box-shadow:0 0 0 1px var(--red)}
.row{display:flex;gap:18px;align-items:flex-start;flex-wrap:wrap}
.shots{display:flex;gap:8px;flex-wrap:wrap}.shots img{width:240px;border:1px solid var(--line);border-radius:6px;cursor:zoom-in}
.vo{flex:1;min-width:300px}.vo q{display:block;font:17px/1.5 'IBM Plex Sans',sans-serif;margin:4px 0 8px}
audio{width:100%;height:34px}
.flag{background:#FBEFD0;color:var(--amber);border-radius:6px;padding:4px 8px;font-size:13px;display:inline-block;margin-top:6px}
details{margin-top:10px}summary{cursor:pointer;color:var(--blue)}
table{border-collapse:collapse;width:100%;margin-top:8px;font-size:13.5px}td,th{border-top:1px solid var(--line);
padding:6px 8px;text-align:left;vertical-align:top}th{font:500 11px "IBM Plex Mono",monospace;color:var(--muted)}
.verdict{display:flex;gap:8px;align-items:flex-start;margin-top:12px}
.verdict button{border:1px solid var(--line);background:#fff;border-radius:6px;padding:6px 12px;cursor:pointer;font:inherit}
.verdict button.on.okb{background:var(--green);color:#fff;border-color:var(--green)}
.verdict button.on.chb{background:var(--red);color:#fff;border-color:var(--red)}
textarea{flex:1;min-height:36px;border:1px solid var(--line);border-radius:6px;padding:6px 8px;font:inherit;resize:vertical}
.primary{background:var(--red);color:#fff;border:0;border-radius:6px;padding:8px 14px;font:600 14px inherit;cursor:pointer}
.voices{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:10px;margin-top:8px}
.voice{border:1px solid var(--line);border-radius:8px;padding:8px 10px;background:#fff}
.was{font-size:13px;color:var(--muted);margin:-4px 0 8px}.was::before{content:"✎ "}
h2.vid{font-size:30px;margin:40px 0 14px;padding-top:12px;border-top:2px solid var(--red)}.toc{columns:2}
#zoom{position:fixed;inset:0;background:rgba(22,33,46,.85);display:none;align-items:center;justify-content:center;z-index:9}
#zoom img{max-width:94vw;max-height:94vh}.count{margin-left:auto}
@media (max-width:700px){header,main{padding-left:16px;padding-right:16px}.shots img{width:100%}}
"""

JS = """
const KEY='review:'+document.body.dataset.project;let S={};try{S=JSON.parse(localStorage.getItem(KEY)||'{}')}catch(e){}
function save(){try{localStorage.setItem(KEY,JSON.stringify(S))}catch(e){}count()}
function paint(id){const c=document.getElementById(id),v=(S[id]||{}).v;c.classList.toggle('ok',v==='ok');
c.classList.toggle('change',v==='change');c.querySelector('.okb').classList.toggle('on',v==='ok');
c.querySelector('.chb').classList.toggle('on',v==='change')}
document.querySelectorAll('[data-item]').forEach(c=>{const id=c.id,t=c.querySelector('textarea');S[id]=S[id]||{};
t.value=S[id].n||'';paint(id);c.querySelector('.okb').onclick=()=>{S[id].v='ok';save();paint(id)};
c.querySelector('.chb').onclick=()=>{S[id].v='change';save();paint(id)};t.oninput=()=>{S[id].n=t.value;save()}});
function count(){const all=[...document.querySelectorAll('[data-item]')],done=all.filter(c=>(S[c.id]||{}).v).length;
document.getElementById('count').textContent=done+' of '+all.length+' reviewed'}count();
document.getElementById('copy').onclick=()=>{const L=['Review of '+document.body.dataset.project+':'];
document.querySelectorAll('[data-item]').forEach(c=>{const s=S[c.id]||{};if(!s.v&&!s.n)return;
L.push('- '+c.dataset.item+': '+(s.v==='ok'?'OK':s.v==='change'?'CHANGE':'note')+(s.n?' — '+s.n.trim():''))});
const txt=L.length>1?L.join('\\n'):'Review: nothing marked yet.';navigator.clipboard.writeText(txt).then(
()=>{document.getElementById('copy').textContent='Copied: paste it into Claude Code'},
()=>{prompt('Copy this and paste it into Claude Code:',txt)})};
document.querySelectorAll('.shots img').forEach(i=>i.onclick=()=>{const z=document.getElementById('zoom');
z.querySelector('img').src=i.src;z.dataset.map=i.dataset.map||'';z.style.display='flex';measure(MEAS.on)});
document.getElementById('zoom').onclick=e=>{if(e.target.closest('#mtool')||(MEAS.on&&e.target.closest('#msvg')))return;e.currentTarget.style.display='none'};
"""

# the measure overlay on a zoomed screen. Boxes and gaps come precomputed (review.neighbour_gaps).
MEASURE_JS = """
const MAPS=JSON.parse(document.getElementById('maps').textContent),MEAS={on:false},NS='http://www.w3.org/2000/svg';
function el(t,a){const e=document.createElementNS(NS,t);for(const k in a)e.setAttribute(k,a[k]);return e}
function measure(on){MEAS.on=on;const z=document.getElementById('zoom'),svg=document.getElementById('msvg'),m=MAPS[z.dataset.map];
svg.innerHTML='';document.getElementById('mbtn').classList.toggle('on',on);if(!on||!m){svg.style.display='none';return}
svg.style.display='block';svg.setAttribute('viewBox','0 0 '+m.w+' '+m.h);const lines=el('g',{});
m.boxes.forEach((b,i)=>{const r=el('rect',{x:b[0],y:b[1],width:b[2],height:b[3],class:'mb'});
const t=el('title',{});t.textContent=b[4]+' · '+b[2]+'×'+b[3]+' at '+b[0]+','+b[1];r.appendChild(t);
r.onmouseenter=()=>{lines.innerHTML='';m.gaps.filter(g=>g[0]===i||g[1]===i).forEach(g=>{
lines.appendChild(el('line',{x1:g[4],y1:g[5],x2:g[6],y2:g[7],class:'mg'}));const lb=el('text',{x:(g[4]+g[6])/2+4,
y:(g[5]+g[7])/2-4,class:'ml'});lb.textContent=g[3]+'px';lines.appendChild(lb)})};svg.appendChild(r)});svg.appendChild(lines)}
document.getElementById('mbtn').onclick=e=>{e.stopPropagation();measure(!MEAS.on)};
document.addEventListener('keydown',e=>{if(/^(TEXTAREA|INPUT)$/.test(e.target.tagName)||e.metaKey||e.ctrlKey||e.altKey)return;
if((e.key==='g'||e.key==='G')&&document.getElementById('zoom').style.display==='flex'){measure(!MEAS.on);e.preventDefault()}});
"""
MEASURE_CSS = """
#zoom .zw{position:relative;max-width:94vw;max-height:94vh}#zoom .zw img{display:block;max-width:94vw;max-height:94vh}
#msvg{position:absolute;inset:0;width:100%;height:100%;display:none}
#msvg .mb{fill:transparent;stroke:#1E5AA8;stroke-width:1;stroke-opacity:.55}#msvg .mb:hover{fill:rgba(255,207,112,.25)}
#msvg .mg{stroke:#B5305C;stroke-width:2}#msvg .ml{font:600 14px "IBM Plex Mono",monospace;fill:#B5305C;paint-order:stroke;
stroke:#fff;stroke-width:3}
#mtool{position:fixed;top:12px;right:16px;display:flex;gap:8px;align-items:center;color:#fff;font:12px "IBM Plex Mono",monospace}
#mbtn{border:1px solid #fff;background:transparent;color:#fff;border-radius:6px;padding:4px 10px;cursor:pointer}
#mbtn.on{background:#fff;color:#16212E}
"""


def gap_segment(a: list, b: list) -> tuple[str, int, list[float]] | None:
    """The gap from box a to box b ([x, y, w, h]) when b lies wholly to the right of or below a and their spans
    overlap on the other axis: (axis, gap px, [x1, y1, x2, y2] drawn through the middle of the shared span).
    None when they overlap, only touch at a corner, or sit diagonally (no straight gap to measure). Pure."""
    ax0, ay0, ax1, ay1 = a[0], a[1], a[0] + a[2], a[1] + a[3]
    bx0, by0, bx1, by1 = b[0], b[1], b[0] + b[2], b[1] + b[3]
    lo, hi = max(ay0, by0), min(ay1, by1)
    if bx0 >= ax1 and hi > lo:
        y = (lo + hi) / 2
        return "x", round(bx0 - ax1), [ax1, y, bx0, y]
    lo, hi = max(ax0, bx0), min(ax1, bx1)
    if by0 >= ay1 and hi > lo:
        x = (lo + hi) / 2
        return "y", round(by0 - ay1), [x, ay1, x, by0]
    return None


def neighbour_gaps(boxes: list[list]) -> list[list]:
    """For each box, the nearest box on each side (right, left, below, above) with a straight gap to it:
    [[i, j, axis, gap, x1, y1, x2, y2], …] with i the box on the left / above, each pair once, sorted. Ties go to
    the lower index, so the same map always gives the same list. Pure."""
    pairs = {}
    for i, a in enumerate(boxes):
        for forward in (True, False):
            for axis in ("x", "y"):
                best = None
                for j, b in enumerate(boxes):
                    if j == i:
                        continue
                    seg = gap_segment(a, b) if forward else gap_segment(b, a)
                    if seg and seg[0] == axis and (best is None or seg[1] < best[1][1]):
                        best = (j, seg)
                if best:
                    j, seg = best
                    lo, hi = (i, j) if forward else (j, i)
                    pairs[(lo, hi, axis)] = [lo, hi, axis, seg[1], *[round(v, 1) for v in seg[2]]]
    return [pairs[k] for k in sorted(pairs)]


def map_data(map_json: Path) -> dict | None:
    """A screen map (.map/<Screen>.json from screen_map.py) → {w, h, boxes: [[x, y, w, h, label]], gaps}."""
    if not map_json.exists():
        return None
    els = json.loads(map_json.read_text())
    boxes = [[e["x"], e["y"], e["w"], e["h"], (e.get("text") or e.get("img") or e.get("tag", ""))[:40]]
             for e in els if isinstance(e, dict) and all(k in e for k in ("x", "y", "w", "h"))]
    return {"w": 1440, "h": 900, "boxes": boxes, "gaps": neighbour_gaps(boxes)}


def shot_src(p: Path, name: str) -> Path | None:
    """The .map/<name>.png of a storyboard screen name, or None when the name is unsafe or the shot is missing."""
    try:
        png = safepath.inside(p / ".map", f"{name}.png")
    except safepath.SafePathError as e:
        print(f"warn: {p.name}: screen {e}", file=sys.stderr)
        return None
    return png if png.exists() else None



def esc(s: str) -> str:
    return html.escape(s, quote=True)


def md_inline(s: str) -> str:
    s = esc(s)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    return re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", s)


def frames(story: str) -> list[dict]:
    out = []
    for block in re.split(r"(?=^## Frame )", story, flags=re.M)[1:]:
        head = re.match(r"## Frame (\d+) — (.+)", block)
        meta = dict(re.findall(r"^- (\w+): (.*)$", block, flags=re.M))
        rows = [r for r in re.findall(r"^\|(.+)\|$", block, flags=re.M) if not re.match(r"\s*-+\s*\|", r)]
        body = [l for l in block.splitlines()[1:] if l and not l.startswith(("- ", "|"))]
        out.append({"n": int(head[1]), "title": head[2].strip(), "meta": meta,
                    "rows": [[c.strip() for c in r.split("|")] for r in rows], "notes": body})
    return out


def changed_lines(p: Path) -> dict:
    """vo id → the original wording, from SCRIPT.md `**Changed from prompt…:** "<original>"` notes."""
    out, cur = {}, None
    if not (p / "SCRIPT.md").exists():
        return out
    for raw in (p / "SCRIPT.md").read_text().splitlines():
        if (f := re.match(r"\*\*File:\*\* vo/([\w-]+)\.wav", raw)):
            cur = f[1]
        elif cur and (c := re.match(r"\*\*Changed from (?:prompt|Prompt 00)[^*]*:\*\*\s*(.*)", raw)):
            out[cur] = c[1].strip()
    return out


def voice_card(p: Path, vo_id: str, verify: dict, tl: dict, rel: str = "", was: str = "") -> str:
    wav = p / "vo" / f"{vo_id}.wav"
    if not wav.exists():
        return ""
    v = verify.get(vo_id, {})
    flag = ""
    if v.get("diff"):
        flag = '<div class="flag">Listen for: ' + "; ".join(
            f"“{esc(x)}” (STT heard “{esc(y)}”)" for _, x, y in v["diff"]) + "</div>"
    elif v.get("note"):
        flag = '<div class="flag">STT answered in another script; check this one by ear.</div>'
    was_html = f'<div class="was">was: {esc(was)}</div>' if was else ""
    return (f'<q>{esc(tl.get("text", ""))}</q>{was_html}<audio controls preload="none" src="{rel}vo/{vo_id}.wav"></audio>'
            f'<div class="mono">voice {tl.get("vo_duration", 0):.2f}s</div>{flag}')


def project_parts(p: Path, rel: str = "", key: str = "") -> tuple[list[str], int, float]:
    """The review cards of one project. `rel` prefixes media paths (for a combined page one level up), `key`
    prefixes card ids and feedback labels (the video id)."""
    story = (p / "STORYBOARD.md").read_text()
    tl = {s["id"]: s for s in json.loads((p / "timeline.json").read_text())["scenes"]} if (p / "timeline.json").exists() else {}
    total = json.loads((p / "timeline.json").read_text())["total"] if tl else 0
    verify = {r["id"]: r for r in json.loads((p / "vo" / "verify.json").read_text())} if (p / "vo" / "verify.json").exists() else {}
    voice = json.loads((p / "vo" / "voice.json").read_text()) if (p / "vo" / "voice.json").exists() else {}
    was = changed_lines(p)
    questions = [l[2:].strip() for l in (p / "REVIEW.md").read_text().splitlines() if l.startswith("- ")] \
        if (p / "REVIEW.md").exists() else []
    lab = f"{key} " if key else ""
    idp = re.sub(r"\W", "", key)

    parts = []
    if questions:
        parts.append('<h2 style="margin:8px 0 12px">Decisions for you</h2>')
        for i, q in enumerate(questions, 1):
            parts.append(f'<section class="card" id="{idp}q{i}" data-item="{esc(lab)}Decision {i}"><div>{md_inline(q)}</div>'
                         '<div class="verdict"><button class="okb">OK</button><button class="chb">Change</button>'
                         '<textarea placeholder="Your answer or note"></textarea></div></section>')
    auditions = sorted((p / "vo" / "audition").glob("*.wav")) if (p / "vo" / "audition").exists() else []
    if auditions and not key:
        parts.append('<section class="card" id="voice" data-item="Voice"><h2>Voice</h2>'
                     f'<div class="mono">in use: {esc(voice.get("model", ""))} · {esc(voice.get("speaker", ""))} · '
                     f'pace {voice.get("pace", "")}. Auditions below are line 1 at pace 1.0.</div><div class="voices">'
                     + "".join(f'<div class="voice"><b>{esc(a.stem)}</b><audio controls preload="none" '
                               f'src="{rel}vo/audition/{esc(a.name)}"></audio></div>' for a in auditions)
                     + '</div><div class="verdict"><button class="okb">Keep current</button><button class="chb">Change'
                     '</button><textarea placeholder="Which voice, and pace (e.g. kavya, 0.9)"></textarea></div></section>')

    if not key:
        parts.append('<h2 style="margin:24px 0 12px">The sequence</h2>')
    fr = frames(story)
    for f in fr:
        m = f["meta"]
        sid = re.sub(r"^compositions/|\.html$", "", m.get("src", ""))
        t = tl.get(sid, {})
        vo_id = Path(t["vo"]).stem if t.get("vo") else ""
        shots = "".join(f'<img loading="lazy" src="{rel}.map/{esc(s.strip())}.png" alt="{esc(s.strip())}" '
                        f'data-map="{esc(rel)}{esc(s.strip())}">'
                        for s in m.get("screens", "").split(",") if s.strip() and shot_src(p, s.strip()))
        table = ""
        if f["rows"]:
            head, *body = f["rows"]
            table = ("<details><summary>Beat by beat</summary><table><tr>" + "".join(f"<th>{esc(h)}</th>" for h in head)
                     + "</tr>" + "".join("<tr>" + "".join(f"<td>{md_inline(c)}</td>" for c in r) + "</tr>" for r in body)
                     + "</table></details>")
        notes = "".join(f"<p>{md_inline(n)}</p>" for n in f["notes"] if not n.startswith("#"))
        when = f'{int(t["start"] // 60)}:{t["start"] % 60:04.1f} · {t["duration"]:.1f}s' if t else m.get("duration", "")
        vo_html = voice_card(p, vo_id, verify, t, rel, was.get(vo_id, "")) if vo_id else "<div class=mono>no voice</div>"
        parts.append(
            f'<section class="card" id="{idp}f{f["n"]}" data-item="{esc(lab)}Frame {f["n"]} ({esc(f["title"])})">'
            f'<div class="mono">{esc(lab)}FRAME {f["n"]} · {esc(when)} · in: {esc(m.get("transition_in", ""))}</div>'
            f'<h2>{esc(f["title"])}</h2><div class="row" style="margin-top:10px"><div class="shots">{shots}</div>'
            f'<div class="vo">{vo_html}</div></div>'
            f'{notes}{table}<div class="verdict"><button class="okb">OK</button><button class="chb">Change</button>'
            '<textarea placeholder="What should change?"></textarea></div></section>')
    return parts, len(fr), total


HOW = ('<div class="how"><b>How to review</b><ol>'
       '<li>Answer the decisions at the top, if any.</li>'
       '<li>For each frame: look at the screen, play the voice, open “Beat by beat” if you want the motion detail. '
       'Ask: does this say the right thing, over the right screen, in the right order? A “was:” line shows wording '
       'changed from the prompt.</li>'
       '<li>Mark each card <b>OK</b> or <b>Change</b> and add a note where something should differ.</li>'
       '<li>Click <b>Copy feedback</b> and paste it into Claude Code. Nothing is built until you approve.</li>'
       '</ol><div class="mono" style="margin-top:6px">This page is the plan, not the video: motion is described, '
       'not shown. Your marks stay in this browser.</div></div>')


def screen_maps(p: Path, rel: str = "") -> dict:
    """{rel + screen name: map_data} for every screen the storyboard uses that has a map (the measure overlay)."""
    if not (p / "STORYBOARD.md").exists():
        return {}
    out = {}
    for f in frames((p / "STORYBOARD.md").read_text()):
        for s in (x.strip() for x in f["meta"].get("screens", "").split(",")):
            if s and shot_src(p, s):
                d = map_data(safepath.inside(p / ".map", f"{s}.json"))
                if d:
                    out[f"{rel}{s}"] = d
    return out


def page(title: str, meta: str, body: str, maps: dict | None = None) -> str:
    maps_json = json.dumps(maps or {}, sort_keys=True, separators=(",", ":")).replace("</", "<\\/")
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" '
            f'content="width=device-width,initial-scale=1"><title>Review · {esc(title)}</title>'
            '<link rel="preconnect" href="https://fonts.googleapis.com"><link href="https://fonts.googleapis.com/css2?'
            'family=IBM+Plex+Mono&family=IBM+Plex+Sans:wght@400;500;600'
            f'&display=swap" rel="stylesheet"><style>{CSS}{MEASURE_CSS}</style></head><body data-project="{esc(title)}">'
            f'<header><h1>Review · {esc(title)}</h1><span class="mono">{meta}</span><span class="mono count" id="count"></span>'
            f'<button class="primary" id="copy">Copy feedback</button></header><main>{HOW}{body}</main>'
            '<div id="zoom"><div id="mtool"><span>G: measure gaps</span><button id="mbtn">Measure gaps</button></div>'
            '<div class="zw"><img alt=""><svg id="msvg" aria-label="screen map boxes and gaps"></svg></div></div>'
            f'<script id="maps" type="application/json">{maps_json}</script><script>{JS}{MEASURE_JS}</script></body></html>')


def main(project: str, open_it: bool) -> None:
    p = Path(project).resolve()
    parts, n, total = project_parts(p)
    out = p / "review.html"
    out.write_text(page(p.name, f"{n} frames · {int(total // 60)}:{total % 60:04.1f}", "".join(parts), screen_maps(p)))
    print(out)
    if open_it:
        subprocess.run(["open", str(out)], check=False)


def main_all(parent: str, names: list[str], open_it: bool) -> None:
    """One page for several projects under `parent` (e.g. all section videos): a contents list, then each video."""
    root = Path(parent).resolve()
    projects = [root / n for n in names if (root / n / "STORYBOARD.md").exists()]
    body, toc, frames_n, total_all, maps = [], [], 0, 0.0, {}
    for p in projects:
        parts, n, total = project_parts(p, rel=f"{p.name}/", key=p.name)
        maps.update(screen_maps(p, rel=f"{p.name}/"))
        frames_n, total_all = frames_n + n, total_all + total
        anchor = re.sub(r"\W", "", p.name)
        toc.append(f'<li><a href="#v{anchor}">{esc(p.name)}</a> <span class="mono">{n} frames · '
                   f'{int(total // 60)}:{total % 60:04.1f}</span></li>')
        body.append(f'<h2 id="v{anchor}" class="vid">{esc(p.name)}</h2>' + "".join(parts))
    contents = f'<div class="how"><b>Videos</b><ol class="toc">{"".join(toc)}</ol></div>'
    if (root / "REVIEW.md").exists():  # decisions that span the batch sit above the videos
        qs = [l[2:].strip() for l in (root / "REVIEW.md").read_text().splitlines() if l.startswith("- ")]
        contents += '<h2 style="margin:8px 0 12px">Decisions for the whole batch</h2>' + "".join(
            f'<section class="card" id="allq{i}" data-item="Batch decision {i}"><div>{md_inline(q)}</div>'
            '<div class="verdict"><button class="okb">OK</button><button class="chb">Change</button>'
            '<textarea placeholder="Your answer or note"></textarea></div></section>' for i, q in enumerate(qs, 1))
    out = root / "review-all.html"
    out.write_text(page(f"{root.name} · {len(projects)} videos",
                        f"{frames_n} frames · {int(total_all // 60)}:{total_all % 60:04.1f} in all", contents + "".join(body),
                        maps))
    print(out)
    if open_it:
        subprocess.run(["open", str(out)], check=False)


if __name__ == "__main__":
    if "--all" in sys.argv:
        i = sys.argv.index("--all")
        main_all(sys.argv[1], sys.argv[i + 1:] and [x for x in sys.argv[i + 1:] if not x.startswith("--")],
                 "--open" in sys.argv)
    else:
        main(sys.argv[1], "--open" in sys.argv[2:])
