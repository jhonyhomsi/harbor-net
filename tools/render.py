#!/usr/bin/env python3
"""Render the school-net-console screens to PNG and measure the layout rules.
Usage: python3 tools/render.py [SITE_DIR] [OUT_DIR]
Pages load from file://. Every non-file request is blocked. No server is started."""
import json, re, sys, pathlib
from playwright.sync_api import sync_playwright

HERE = pathlib.Path(__file__).resolve().parent
SITE = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else HERE.parent
OUT = pathlib.Path(sys.argv[2]) if len(sys.argv) > 2 else SITE / "preview"
PAGES = ["index.html", "network.html", "approval.html"]
SIZES = [(1440, 900), (390, 844)]
LIMITS = {"families": 2, "sizes": 7, "weights": 3, "colors": 5, "radii": 3, "shadows": 1}
GAP = 48  # px of blank space that counts as a large empty area

MEASURE = r"""
(GAP) => {
  const px = v => parseFloat(v) || 0;
  const lum = c => { const m = c.match(/[\d.]+/g).map(Number);
    const f = x => { x /= 255; return x <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4; };
    return 0.2126 * f(m[0]) + 0.7152 * f(m[1]) + 0.0722 * f(m[2]); };
  const alpha = c => { const m = c.match(/[\d.]+/g); return m && m.length > 3 ? +m[3] : 1; };
  const bgOf = el => { for (let e = el; e; e = e.parentElement) {
      const b = getComputedStyle(e).backgroundColor; if (alpha(b) > 0.99) return b; }
    return 'rgb(255, 255, 255)'; };
  const ratio = (a, b) => { const x = lum(a), y = lum(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); };
  const name = el => el.tagName.toLowerCase() + (el.id ? '#' + el.id : '') +
    (el.classList.length ? '.' + [...el.classList].join('.') : '');
  const visible = el => { const r = el.getBoundingClientRect(), s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const all = [...document.querySelectorAll('body *')].filter(visible);
  const texty = all.filter(el => [...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim()));
  const out = {};
  const sw = document.documentElement.scrollWidth;
  out.hscroll = { scrollWidth: sw, innerWidth: innerWidth, ok: sw <= innerWidth };
  out.clipped = texty.filter(el => { const s = getComputedStyle(el);
      return s.textOverflow === 'ellipsis' || (el.scrollWidth > el.clientWidth + 1 && s.overflowX !== 'visible'); })
    .map(el => ({ el: name(el), text: el.textContent.trim().slice(0, 40) }));
  out.ellipsisChars = texty.filter(el => /\u2026|\.\.\.$/.test(el.textContent.trim())).map(name);
  out.wrappedLabels = [...document.querySelectorAll('label')].filter(visible).filter(el => {
      const s = getComputedStyle(el), lh = px(s.lineHeight) || px(s.fontSize) * 1.2;
      return el.getBoundingClientRect().height > lh * 1.5; })
    .map(el => ({ el: name(el), text: el.textContent.trim() }));
  out.leftEdges = [...document.querySelectorAll('[data-col]')].filter(visible).map(col => {
      const xs = [...col.children].filter(visible).map(c => Math.round(c.getBoundingClientRect().left));
      const edges = [...new Set(xs)].sort((a, b) => a - b);
      return { col: col.dataset.col, edges: edges, ok: edges.length <= 1 }; });
  const stuck = all.filter(el => getComputedStyle(el).position === 'sticky');
  stuck.forEach(el => { el.style.position = 'static'; });
  out.sticky = stuck.map(name);
  out.emptyAreas = [];
  document.querySelectorAll('[data-col], [data-card], main').forEach(box => {
    if (!visible(box)) return;
    const r = box.getBoundingClientRect(), s = getComputedStyle(box);
    const kids = [...box.children].filter(visible).map(c => c.getBoundingClientRect()).sort((a, b) => a.top - b.top);
    let y = r.top + px(s.paddingTop);
    for (const k of kids) {
      if (k.top - y > GAP) out.emptyAreas.push({ box: name(box), gap: Math.round(k.top - y), at: Math.round(y) });
      y = Math.max(y, k.bottom); }
    const end = r.bottom - px(s.paddingBottom);  // whole page, not only the first screen
    if (kids.length && end - y > GAP) out.emptyAreas.push({ box: name(box), gap: Math.round(end - y), at: Math.round(y), where: 'bottom' });
  });
  stuck.forEach(el => { el.style.position = ''; });
  const pairs = {}; let minR = 99;
  texty.forEach(el => { const c = getComputedStyle(el).color, b = bgOf(el), r = ratio(c, b);
    minR = Math.min(minR, r); const k = c + ' on ' + b;
    if (!pairs[k] || r < pairs[k].ratio) pairs[k] = { ratio: +r.toFixed(2), el: name(el) }; });
  out.contrast = { min: +minR.toFixed(2), pairs: pairs,
    fails: Object.entries(pairs).filter(([, v]) => v.ratio < 4.5).map(([k, v]) => ({ pair: k, ratio: v.ratio, el: v.el })) };
  const set = f => [...new Set(texty.map(el => f(getComputedStyle(el))))];
  out.counts = { families: set(s => s.fontFamily), sizes: set(s => s.fontSize),
    weights: set(s => s.fontWeight), colors: set(s => s.color),
    radii: [...new Set(all.flatMap(el => { const s = getComputedStyle(el);
      return [s.borderTopLeftRadius, s.borderTopRightRadius, s.borderBottomLeftRadius, s.borderBottomRightRadius]; })
      .filter(v => v !== '0px'))],
    shadows: [...new Set(all.map(el => getComputedStyle(el).boxShadow).filter(v => v !== 'none'))] };
  const focal = document.querySelector('[data-focal]');
  if (focal) {
    const r = focal.getBoundingClientRect(), s = getComputedStyle(focal);
    const areas = all.filter(el => el !== focal && el.matches('[data-card], section, article'))
      .map(el => { const q = el.getBoundingClientRect(); return q.width * q.height; });
    out.focal = { el: name(focal), top: Math.round(r.top), left: Math.round(r.left),
      w: Math.round(r.width), h: Math.round(r.height), aboveFold: r.top < innerHeight,
      hasShadow: s.boxShadow !== 'none', largerBlocks: areas.filter(a => a > r.width * r.height).length,
      blocks: areas.length };
  } else out.focal = null;
  return out;
}
"""

def raw_values(css):
    """Raw colour/length values outside the :root token block (media queries excepted)."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    root = re.search(r":root\s*\{.*?\}", css, re.S)
    rest = css.replace(root.group(0), "") if root else css
    rest = re.sub(r"@media[^{]*", "", rest)
    hits = []
    for prop, val in re.findall(r"([\w-]+)\s*:\s*([^;{}]+)", rest):
        if re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(|(?<![\w-])\d*\.?\d+(px|rem|em)\b", val):
            hits.append(f"{prop}: {val.strip()}")
    return hits

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    report = {"site": str(SITE), "css_raw_values": {p.name: raw_values(p.read_text())
              for p in sorted(SITE.glob("*.css"))}, "shots": {}}
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for w, h in SIZES:
            ctx = browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=1)
            ctx.route("**/*", lambda route: route.continue_()
                      if route.request.url.startswith(("file:", "data:")) else route.abort())
            page = ctx.new_page()
            for name in PAGES:
                src, key = SITE / name, f"{pathlib.Path(name).stem}-{w}x{h}"
                if not src.exists():
                    report["shots"][key] = {"missing": True}
                    continue
                page.goto(src.as_uri(), wait_until="load")
                png = OUT / f"{key}.png"
                page.screenshot(path=str(png))
                m = page.evaluate(MEASURE, GAP)
                m["png"] = str(png)
                report["shots"][key] = m
            ctx.close()
        browser.close()
    (OUT / "measure.json").write_text(json.dumps(report, indent=2))
    print("css raw values outside :root:", {k: len(v) for k, v in report["css_raw_values"].items()})
    for k, v in report["css_raw_values"].items():
        for hit in v[:10]:
            print(f"  {k}: {hit}")
    for key, m in report["shots"].items():
        if m.get("missing"):
            print(f"{key}: MISSING")
            continue
        c = m["counts"]
        over = [f"{n}={len(c[n])}>{lim}" for n, lim in LIMITS.items() if len(c[n]) > lim]
        bad_cols = [x for x in m["leftEdges"] if not x["ok"]]
        print(f"{key}: hscroll={'ok' if m['hscroll']['ok'] else 'FAIL ' + str(m['hscroll'])}"
              f" clipped={len(m['clipped'])} ellipsis={len(m['ellipsisChars'])}"
              f" wrappedLabels={len(m['wrappedLabels'])} colsOffEdge={len(bad_cols)}"
              f" emptyAreas={len(m['emptyAreas'])} contrastMin={m['contrast']['min']}"
              f" contrastFails={len(m['contrast']['fails'])}"
              f" counts={ {n: len(c[n]) for n in LIMITS} } over={over or 'none'}")
        print(f"   focal={m['focal']}")
        for label, items in (("clipped", m["clipped"]), ("labels", m["wrappedLabels"]),
                             ("cols", bad_cols), ("empty", m["emptyAreas"]),
                             ("contrast", m["contrast"]["fails"])):
            for it in items[:5]:
                print(f"   {label}: {it}")
    print("report:", OUT / "measure.json")

if __name__ == "__main__":
    main()
