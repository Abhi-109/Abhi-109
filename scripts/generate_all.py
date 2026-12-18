"""Generate all animated SVG cards (dark + light) from config.json + data.json.

Animation: one shared CSS keyframe loop per card (assemble -> hold -> dissolve
-> repeat). Pixels carry staggered animation-delays. Base state (no animation
support / reduced motion) is the finished composition, so every card has a
readable static fallback.
"""
import io, json, re, sys, textwrap
from pathlib import Path
from xml.sax.saxutils import escape as esc

import requests
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent.parent
CFG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
DATA = {}
if (ROOT / "data.json").exists():
    DATA = json.loads((ROOT / "data.json").read_text(encoding="utf-8"))

FONT = "ui-monospace,SFMono-Regular,Menlo,Consolas,'Liberation Mono',monospace"
CSS = """
.pk,.fd,.up,.gr{animation-duration:__D__s;animation-timing-function:linear;animation-iteration-count:infinite;animation-fill-mode:both}
.pk{animation-name:pk}.fd{animation-name:fd}.up{animation-name:up}.gr{animation-name:gr}
@keyframes pk{0%{opacity:0}10%{opacity:1}82%{opacity:1}93%{opacity:0}100%{opacity:0}}
@keyframes fd{0%{opacity:0}12%{opacity:1}84%{opacity:1}95%{opacity:0}100%{opacity:0}}
@keyframes up{0%{opacity:0;transform:translateY(8px)}12%{opacity:1;transform:translateY(0)}84%{opacity:1;transform:translateY(0)}95%{opacity:0}100%{opacity:0}}
@keyframes gr{0%{transform:scaleY(0)}8%{transform:scaleY(0)}34%{transform:scaleY(1)}88%{transform:scaleY(1)}96%{transform:scaleY(0)}100%{transform:scaleY(0)}}
.gr{transform-box:fill-box;transform-origin:top}
@media (prefers-reduced-motion:reduce){.pk,.fd,.up,.gr{animation:none}}
"""
# per-element delay is baked into a generated class list, e.g. style="animation-delay:.4s"


def svg(w, h, pal, body, duration=10, label=""):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
            f'viewBox="0 0 {w} {h}" role="img" aria-label="{esc(label)}" font-family="{FONT}">'
            f'<title>{esc(label)}</title>'
            f'<style><![CDATA[{CSS.replace("__D__", str(duration))}]]></style>'
            f'<rect x="0" y="0" width="{w}" height="{h}" rx="6" fill="{pal["bg"]}"/>'
            f'<rect x="0.5" y="0.5" width="{w-1}" height="{h-1}" rx="6" fill="none" stroke="{pal["border"]}"/>'
            f'{body}</svg>')


def heading(pal, title, cmd, x=24, y=32, delay=0):
    d = f' style="animation-delay:{delay}s" class="fd"' if delay else ' class="fd"'
    cx = x + 20 + len(title) * 9.3
    return (f'<rect x="{x}" y="{y-10}" width="10" height="10" fill="{pal["accent"]}"{d}/>'
            f'<text x="{x+20}" y="{y}" font-size="15" font-weight="bold" fill="{pal["text"]}"{d}>{esc(title)}</text>'
            f'<text x="{cx:.0f}" y="{y}" font-size="12.5" fill="{pal["dim"]}"{d}>{esc(cmd)}</text>')


def rect(x, y, s, fill, cls="pk", delay=0, rx=1.5, h=None):
    return (f'<rect x="{x:.1f}" y="{y:.1f}" width="{s:.1f}" height="{(s if h is None else h):.1f}" rx="{rx}" '
            f'fill="{fill}" class="{cls}" style="animation-delay:{delay:.2f}s"/>')


# ---------------- pixel portrait + pixel name (hero) ----------------
PIXFONT = {
    "A": ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
    "B": ["11110", "10001", "10001", "11110", "10001", "10001", "11110"],
    "H": ["10001", "10001", "10001", "11111", "10001", "10001", "10001"],
    "I": ["11111", "00100", "00100", "00100", "00100", "00100", "11111"],
    "S": ["01111", "10000", "10000", "01110", "00001", "00001", "11110"],
    "E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
    "K": ["10001", "10010", "10100", "11000", "10100", "10010", "10001"],
}


def load_portrait(cols):
    p = ROOT / "assets" / "avatar.png"
    if p.exists():
        im = Image.open(p).convert("RGBA")
    else:  # fallback: GitHub API avatar, center square crop
        url = DATA.get("user", {}).get("avatar_url", "")
        r = requests.get(url, timeout=30)
        r.raise_for_status()
        im = ImageOps.fit(Image.open(io.BytesIO(r.content)).convert("RGBA"), (600, 600))
    alpha = im.getchannel("A")
    bbox = alpha.getbbox() or (0, 0, im.width, im.height)
    crop = im.crop(bbox)
    aspect = 0.74  # w/h of the head-and-torso crop shown in the hero
    if crop.height > crop.width / aspect:
        nh = int(crop.width / aspect)
        crop = crop.crop((0, 0, crop.width, nh))
    else:
        nw = int(crop.height * aspect)
        x0 = (crop.width - nw) // 2
        crop = crop.crop((x0, 0, x0 + nw, crop.height))
    rows = max(8, round(cols / aspect))
    return crop.resize((cols, rows), Image.LANCZOS), rows


def hero(pal):
    cols = CFG["hero"]["columns"]
    img, rows = load_portrait(cols)
    shades = pal["portrait_shades"]
    step = min(7.5, 306 / rows)
    cell = step - 1.1
    x0, y0 = 30, 40
    out = [f'<rect x="296" y="34" width="1" height="316" fill="{pal["border"]}"/>']
    px = img.load()
    for gy in range(rows):
        for gx in range(cols):
            r, g, b, a = px[gx, gy]
            if a < 90:
                continue
            lum = 0.299 * r + 0.587 * g + 0.114 * b
            idx = 0 if lum < 30 else 1 if lum < 65 else 2 if lum < 115 else 3 if lum < 165 else 4
            delay = 0.15 + (gx + gy) * 0.017
            out.append(rect(x0 + gx * step, y0 + gy * step, cell, shades[idx], delay=delay))
    # ABHISHEK built letter-by-letter from contribution squares
    name = CFG["display_name"]
    units = len(name) * 5 + (len(name) - 1)
    nstep = min(11.5, 548 / units)
    ncell = nstep - 2.2
    nx, ny = 322, 98
    for li, ch in enumerate(name):
        for gy, row in enumerate(PIXFONT[ch]):
            for gx, bit in enumerate(row):
                if bit == "1":
                    delay = 0.9 + (li * 6 + gx) * 0.045 + gy * 0.03
                    out.append(rect(nx + (li * 6 + gx) * nstep, ny + gy * nstep, ncell,
                                    pal["accent"] if (gx + gy) % 5 else "#FF3838",
                                    delay=delay, rx=2))
    ty = ny + 7 * nstep + 16
    fy = lambda t, y, size, fill, delay, weight="normal", anchor="start", x=322: (
        f'<text x="{x}" y="{y:.0f}" font-size="{size}" font-weight="{weight}" fill="{fill}" '
        f'text-anchor="{anchor}" class="fd" style="animation-delay:{delay}s">{esc(t)}</text>')
    out.append(fy(CFG["title"], ty + 22, 17, pal["text"], 2.6, "bold"))
    lines = textwrap.wrap(CFG["intro"], 46)
    for i, ln in enumerate(lines[:2]):
        out.append(fy(ln, ty + 52 + i * 21, 13.5, pal["dim"], 3.0 + i * 0.25))
    ly = ty + 52 + len(lines[:2]) * 21 + 14
    out.append(rect(322, ly - 11, 9, pal["accent"], cls="fd", delay=3.6, rx=1.5))
    out.append(fy(CFG["location"], ly, 13, pal["dim"], 3.6, x=340))
    out.append(fy("> " + CFG["philosophy"], ly + 26, 12, pal["dim"], 4.0))
    out.append(fy("currently building: Constellate \u00b7 CodeLens", ly + 54, 12.5, pal["text"], 4.3))
    return svg(900, 382, pal, "".join(out), duration=CFG["hero"]["duration"],
               label=f"{CFG['name']} \u2014 pixel portrait")


# ---------------- about: git log ----------------
def about(pal):
    items = CFG["about"]
    top, step = 66, 30
    out = [heading(pal, "about", "git log --graph")]
    line_h = (len(items) - 1) * step
    out.append(f'<rect x="150.5" y="{top+4}" width="2" height="{line_h}" fill="{pal["levels"][2]}" '
               f'class="gr" style="animation-delay:.3s"/>')
    for i, it in enumerate(items):
        y = top + i * step
        d = 0.4 + i * 0.45
        node = pal["accent"] if i == 0 else pal["levels"][3 if i < 3 else 2]
        out.append(rect(146, y - 4, 10, node, cls="fd", delay=d, rx=2))
        out.append(f'<text x="172" y="{y+5}" font-size="12.5" fill="{pal["dim"]}" class="fd" '
                   f'style="animation-delay:{d:.2f}s">{esc(it["hash"])}</text>')
        col = pal["accent"] if i == 0 else pal["text"]
        out.append(f'<text x="252" y="{y+5}" font-size="13.5" fill="{col}" class="fd" '
                   f'style="animation-delay:{d:.2f}s">{esc(it["msg"])}</text>')
    return svg(900, top + len(items) * step + 14, pal, "".join(out), duration=11,
               label="About \u2014 git log")


# ---------------- stack: embedded simple-icons ----------------
_icon_cache = {}


def icon(slug):
    if slug in _icon_cache:
        return _icon_cache[slug]
    got = None
    try:
        t = requests.get(f"https://cdn.simpleicons.org/{slug}", timeout=15).text
        d = re.search(r'd="([^"]+)"', t)
        f = re.search(r'fill="(#[0-9A-Fa-f]{6})"', t)
        if d:
            got = (d.group(1), f.group(1) if f else "#8B949E")
    except Exception as e:
        print(f"icon {slug} unavailable: {e}", file=sys.stderr)
    _icon_cache[slug] = got
    return got


def stack(pal, theme):
    out = [heading(pal, "stack", "ls ~/stack | wc -l")]
    idx = 0
    y = 64
    for row in CFG["stack_rows"]:
        items = [(lbl, icon(slug)) for slug, lbl in row["icons"]]
        items = [(lbl, ic) for lbl, ic in items if ic]
        if not items:
            continue
        cw = (900 - 48) / max(len(items), 1)
        for j, (lbl, (d, fill)) in enumerate(items):
            if theme == "dark" and len(fill) == 7:
                lum = int(fill[1:3], 16) * 0.299 + int(fill[3:5], 16) * 0.587 + int(fill[5:7], 16) * 0.114
                if lum < 70:  # near-black brand marks would vanish on the dark card
                    fill = pal["text"]
            cx = 24 + cw * j + cw / 2
            delay = 0.4 + idx * 0.14
            out.append(f'<g class="up" style="animation-delay:{delay:.2f}s">'
                       f'<g transform="translate({cx-16:.0f},{y}) scale(1.333)">'
                       f'<path d="{d}" fill="{fill}"/></g></g>')
            out.append(f'<text x="{cx:.0f}" y="{y+50}" font-size="11" fill="{pal["dim"]}" '
                       f'text-anchor="middle" class="fd" style="animation-delay:{delay:.2f}s">{esc(lbl)}</text>')
            idx += 1
        y += 74
    out.append(f'<text x="24" y="{y+2}" font-size="10.5" fill="{pal["dim"]}" class="fd">'
               f'{idx} core tools shown \u00b7 also: FastEmbed \u00b7 UMAP \u00b7 HDBSCAN \u00b7 pgvector \u00b7 Pyodide \u00b7 Groq</text>')
    return svg(900, y + 22, pal, "".join(out), duration=11, label="Technology stack")


# ---------------- stats: segmented bars ----------------
def stats(pal):
    st = DATA.get("stats", {})
    rows = [("Commits", st.get("commits")), ("Pull requests", st.get("prs")),
            ("Issues", st.get("issues")), ("Stars", st.get("stars")),
            ("Repositories", st.get("repos"))]
    out = [heading(pal, "stats", "")]
    vals = [v or 0 for _, v in rows]
    mx = max(vals) or 1
    base_y, seg_h, seg_gap = 196, 9, 3
    import math
    for i, (lbl, v) in enumerate(rows):
        cx = 66 + i * 78
        n = 0 if not v else max(1, round(10 * math.sqrt(v / mx)))
        for s in range(n):
            y = base_y - (s + 1) * seg_h - s * seg_gap
            delay = 0.4 + s * 0.16 + i * 0.1
            out.append(rect(cx - 17, y, 34, pal["accent"] if s == n - 1 else pal["levels"][3],
                            cls="fd", delay=delay, rx=1.5, h=seg_h))
        top_y = base_y - n * (seg_h + seg_gap)
        txt = "\u2014" if v is None else f"{v:,}"
        out.append(f'<text x="{cx}" y="{top_y-10}" font-size="17" font-weight="bold" '
                   f'fill="{pal["text"]}" text-anchor="middle" class="fd" '
                   f'style="animation-delay:{0.5+i*0.1}s">{esc(txt)}</text>')
        out.append(f'<text x="{cx}" y="{base_y+22}" font-size="11" fill="{pal["dim"]}" '
                   f'text-anchor="middle" class="fd">{esc(lbl)}</text>')
    out.append(f'<rect x="36" y="{base_y+1}" width="373" height="1.5" fill="{pal["border"]}"/>')
    out.append(f'<text x="36" y="252" font-size="10.5" fill="{pal["dim"]}" class="fd">'
               f'{esc(st.get("period", ""))}</text>')
    return svg(445, 268, pal, "".join(out), duration=10, label="GitHub statistics")


# ---------------- languages: contribution-square matrix ----------------
LANG_COLORS = ["#FF3838", "#DC2626", "#B91C1C", "#7F1D1D", "#FF6B6B", "#450A0A"]


def languages(pal):
    langs = DATA.get("languages", {})
    total = sum(langs.values()) or 1
    ranked = sorted(langs.items(), key=lambda kv: -kv[1])
    disp = CFG.get("language_display", {})
    out = [heading(pal, "languages", "")]
    cols, rows, step, cell = 26, 6, 14, 11
    cells = cols * rows
    bounds, acc = [], 0.0
    for name, v in ranked:
        acc += v / total
        bounds.append((acc, name))
    def color_for(k):
        frac = (k + 0.5) / cells
        for i, (b, _) in enumerate(bounds):
            if frac <= b:
                return LANG_COLORS[min(i, len(LANG_COLORS) - 1)]
        return LANG_COLORS[-1]
    k = 0
    for gy in range(rows):
        for gx in range(cols):
            out.append(rect(24 + gx * step, 56 + gy * step, cell, color_for(k),
                            delay=0.3 + gx * 0.045 + gy * 0.1, rx=2))
            k += 1
    top = ranked[:5]
    rest_pct = 100 - sum(v / total * 100 for _, v in top[:5])
    legend = [(disp.get(n, n), round(v / total * 100, 1), LANG_COLORS[min(i, 5)])
              for i, (n, v) in enumerate(top)]
    if rest_pct > 0.05 and len(ranked) > 5:
        legend.append(("Other", round(rest_pct, 1), LANG_COLORS[5]))
    for i, (name, pct, col) in enumerate(legend):
        lx = 24 + (i % 2) * 205
        ly = 172 + (i // 2) * 20
        out.append(rect(lx, ly - 10, 10, col, cls="fd", delay=0.8 + i * 0.15, rx=2))
        out.append(f'<text x="{lx+17}" y="{ly}" font-size="11.5" fill="{pal["dim"]}" class="fd" '
                   f'style="animation-delay:{0.8+i*0.15:.2f}s">{esc(name)} \u00b7 {pct}%</text>')
    out.append(f'<text x="24" y="252" font-size="10.5" fill="{pal["dim"]}" class="fd">'
               f'share of code bytes \u00b7 non-fork repositories</text>')
    return svg(445, 268, pal, "".join(out), duration=10, label="Programming languages")


# ---------------- streak: contribution calendar ----------------
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def streak(pal):
    cal = DATA.get("calendar", {})
    stk = DATA.get("streaks", {})
    out = [heading(pal, "streak", "contributions \u00b7 last year")]
    weeks = cal.get("weeks") or []
    if not weeks:
        out.append(f'<text x="24" y="110" font-size="13" fill="{pal["dim"]}" class="fd">'
                   f'contribution calendar unavailable \u2014 run the daily workflow with a token</text>')
        return svg(900, 200, pal, "".join(out), duration=10, label="Contribution streak")
    x0, y0, step, cell = 54, 62, 12.5, 10
    for ri, lbl in [(1, "Mon"), (3, "Wed"), (5, "Fri")]:
        out.append(f'<text x="8" y="{y0 + ri*step + 9:.0f}" font-size="10" fill="{pal["dim"]}" '
                   f'class="fd">{lbl}</text>')
    prev_month = None
    for wi, week in enumerate(weeks):
        if week and week[0].get("date"):
            mon = int(week[0]["date"][5:7]) - 1
            if mon != prev_month:
                out.append(f'<text x="{x0 + wi*step:.0f}" y="{y0-12}" font-size="10" '
                           f'fill="{pal["dim"]}" class="fd">{MONTHS[mon]}</text>')
                prev_month = mon
        for di, day in enumerate(week):
            lvl = 0 if day is None else min(4, max(0, day.get("level", 0)))
            out.append(rect(x0 + wi * step, y0 + di * step, cell, pal["levels"][lvl],
                            delay=0.3 + (wi * 7 + di) * 0.011, rx=2))
    ly = y0 + 7 * step + 22
    out.append(f'<text x="{x0}" y="{ly}" font-size="10" fill="{pal["dim"]}" class="fd">less</text>')
    for i in range(5):
        out.append(rect(x0 + 32 + i * 14, ly - 9, 10, pal["levels"][i], cls="fd", delay=1 + i * 0.1))
    out.append(f'<text x="{x0 + 112}" y="{ly}" font-size="10" fill="{pal["dim"]}" class="fd">more</text>')
    panel = [("total contributions", stk.get("total", cal.get("total"))),
             ("current streak", stk.get("current")), ("longest streak", stk.get("longest"))]
    for i, (lbl, v) in enumerate(panel):
        y = 80 + i * 48
        out.append(f'<text x="884" y="{y}" font-size="21" font-weight="bold" fill="{pal["text"]}" '
                   f'text-anchor="end" class="fd" style="animation-delay:{0.8+i*0.3:.2f}s">'
                   f'{"\u2014" if v is None else f"{v:,}"}</text>')
        out.append(f'<text x="884" y="{y+18}" font-size="10.5" fill="{pal["dim"]}" text-anchor="end" '
                   f'class="fd">{esc(lbl)}</text>')
    return svg(900, max(ly + 16, 218), pal, "".join(out), duration=12, label="Contribution streak")


# ---------------- project cards ----------------
def project_card(pal, pr, meta):
    out = []
    for i, (dx, dy) in enumerate([(0, 0), (9, 0), (0, 9), (9, 9)]):
        out.append(rect(24 + dx, 22 + dy, 7, pal["accent"] if i == 0 else pal["levels"][3],
                        cls="fd", delay=0.2 + i * 0.1, rx=1.5))
    out.append(f'<text x="52" y="38" font-size="16" font-weight="bold" fill="{pal["accent"]}" '
               f'class="fd" style="animation-delay:.3s">{esc(pr["name"])}</text>')
    out.append(f'<text x="416" y="38" font-size="12" fill="{pal["dim"]}" text-anchor="end" '
               f'class="fd">{esc(pr["n"])}</text>')
    out.append(f'<text x="52" y="58" font-size="11" fill="{pal["dim"]}" class="fd" '
               f'style="animation-delay:.45s">{esc(pr["category"])}</text>')
    y = 84
    for ln in textwrap.wrap(pr["description"], 55)[:3]:
        out.append(f'<text x="24" y="{y}" font-size="12.5" fill="{pal["text"]}" class="fd" '
                   f'style="animation-delay:.6s">{esc(ln)}</text>')
        y += 18
    y += 4
    for ln in textwrap.wrap(pr["tech"], 58)[:2]:
        out.append(f'<text x="24" y="{y}" font-size="11.5" fill="{pal["levels"][3] if pal["bg"]=="#09090D" else "#B91C1C"}" '
                   f'class="fd" style="animation-delay:.8s">{esc(ln)}</text>')
        y += 17
    meta_txt = f'\u2605 {meta.get("stars", 0)}  \u00b7  forks {meta.get("forks", 0)}'
    out.append(f'<text x="24" y="182" font-size="11.5" fill="{pal["dim"]}" class="fd" '
               f'style="animation-delay:1s">{esc(meta_txt)}</text>')
    for i in range(8):
        col = pal["levels"][1 + (i * 7) % 4]
        out.append(rect(356 + (i % 4) * 15, 166 + (i // 4) * 15, 11, col, delay=1 + i * 0.08, rx=2))
    return svg(440, 196, pal, "".join(out), duration=12, label=pr["name"])


BUILDERS = {"hero": hero, "about": about, "stack": stack, "stats": stats,
            "languages": languages, "streak": streak}


def main(wanted=None):
    wanted = wanted or sys.argv[1:] or list(BUILDERS) + ["projects"]
    repos = {r["name"]: r for r in DATA.get("repos", [])}
    for theme, pal in CFG["themes"].items():
        base = ROOT / "assets" / theme
        base.mkdir(parents=True, exist_ok=True)
        for name in wanted:
            if name == "projects":
                pdir = base / "projects"
                pdir.mkdir(exist_ok=True)
                for pr in CFG["projects"]:
                    meta = repos.get(pr["repo"], {})
                    content = project_card(pal, pr, meta)
                    (pdir / f"{pr['n']}-{pr['slug']}.svg").write_text(content, encoding="utf-8")
                print(f"[{theme}] projects")
                continue
            content = BUILDERS[name](pal, theme) if name == "stack" else BUILDERS[name](pal)
            (base / f"{name}.svg").write_text(content, encoding="utf-8")
            print(f"[{theme}] {name}.svg")


if __name__ == "__main__":
    main()
