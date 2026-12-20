"""Screenshot design screens and map their elements, so a sequence can name exact cursor and camera targets.

    python3 $ENGINE/screen_map.py <screens-dir> <out-dir> Name [Name …]

For each screen writes <out>/<Name>.png (1440×900) and <out>/<Name>.json: every visible leaf-ish element with its
text, tag and box {x, y, w, h} in screen pixels, plus `words`: [[word, x, y, w, h], …] for its own text, so a
highlight can cover an exact phrase (kit: D.lines / D.hl with sub). Needs Python Playwright + Google Chrome.
Also records each screen's sha1 in <out>/_sources.json, so assemble.py can tell when the design folder was
regenerated after mapping (a sidebar that gains an item moves everything below it).

    python3 $ENGINE/screen_map.py --stale <screens-dir> <out-dir>   # list mapped screens that changed since
"""
import base64, hashlib, json, re, sys, time
from pathlib import Path
from playwright.sync_api import sync_playwright

JS = r"""() => {
  const out = [];
  for (const el of document.body.querySelectorAll('*')) {
    const r = el.getBoundingClientRect();
    if (r.width < 4 || r.height < 4 || r.bottom < 0 || r.top > 900) continue;
    const own = [...el.childNodes].filter(n => n.nodeType === 3).map(n => n.textContent.trim()).join(' ').trim();
    const img = el.tagName === 'IMG' ? el.getAttribute('src') : null;
    if (!own && !img) continue;
    const words = [];
    for (const n of el.childNodes) {
      if (n.nodeType !== 3) continue;
      const re = /\S+/g; let m;
      while ((m = re.exec(n.textContent))) {
        const rg = document.createRange(); rg.setStart(n, m.index); rg.setEnd(n, m.index + m[0].length);
        const b = rg.getBoundingClientRect();
        words.push([m[0], Math.round(b.x), Math.round(b.y), Math.round(b.width), Math.round(b.height)]);
      }
    }
    out.push({tag: el.tagName.toLowerCase(), text: own.slice(0, 90), img, words,
              x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height)});
  }
  return out;
}"""

def kit_fonts() -> str:
    """The kit's @font-face rules with each file inlined, so a screen is measured in the fonts the render uses (a page
    opened from disk may not load a font from another folder)."""
    d = Path(__file__).resolve().parent / "kit" / "fonts"
    inline = lambda m: "url('data:font/woff2;base64," + base64.b64encode((d / m[1]).read_bytes()).decode() + "')"  # noqa: E731
    return re.sub(r"url\('fonts/([^']+)'\)", inline, (d / "fonts.css").read_text())


def sha1(path: Path) -> str:
    return hashlib.sha1(path.read_bytes()).hexdigest()


def stale(src: str, out: str) -> list[str]:
    """Mapped screens whose design file changed (or vanished) since they were mapped."""
    src_dir, rec = Path(src).resolve(), Path(out) / "_sources.json"
    if not rec.exists():
        return []
    known = json.loads(rec.read_text())
    return sorted(n for n, v in known.items()
                  if not (src_dir / f"{n}.html").exists() or sha1(src_dir / f"{n}.html") != v["sha1"])


def main(src: str, out: str, names: list[str]) -> None:
    src_dir, out_dir = Path(src).resolve(), Path(out)
    out_dir.mkdir(parents=True, exist_ok=True)
    rec = out_dir / "_sources.json"
    known = json.loads(rec.read_text()) if rec.exists() else {}
    faces = kit_fonts()
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome")
        page = b.new_page(viewport={"width": 1440, "height": 900})
        for n in names:
            page.goto((src_dir / f"{n}.html").as_uri())
            page.add_style_tag(content=faces)
            page.wait_for_load_state("networkidle")
            page.evaluate("document.fonts.ready")
            page.screenshot(path=str(out_dir / f"{n}.png"))
            (out_dir / f"{n}.json").write_text(json.dumps(page.evaluate(JS), indent=0))
            known[n] = {"sha1": sha1(src_dir / f"{n}.html"), "mapped": time.strftime("%Y-%m-%d %H:%M")}
            print(n)
        b.close()
    rec.write_text(json.dumps(known, indent=1, sort_keys=True))


if __name__ == "__main__":
    if sys.argv[1] == "--stale":
        print("\n".join(stale(sys.argv[2], sys.argv[3])) or "no stale screens")
    else:
        main(sys.argv[1], sys.argv[2], sys.argv[3:])
