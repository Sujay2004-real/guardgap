"""Generates every picture in docs/images.

Text is converted to outlines, so the SVGs look identical on every machine.
Animations are CSS only and switch off under prefers-reduced-motion; the
resting state of each file is its finished picture.

Needs: pip install fonttools   (and the Windows fonts named below)
"""
from pathlib import Path

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

OUT = Path(__file__).resolve().parent / "images"
FONTS = Path("C:/Windows/Fonts")

RED, BLUE, INK = "#D3213A", "#2443C4", "#14205A"
PALE, MID, WHITE = "#E8EDFC", "#BECBF2", "#FFFFFF"


class Face:
    def __init__(self, file, **axes):
        f = TTFont(FONTS / file)
        if axes:
            f = instantiateVariableFont(f, axes)
        self.glyphs, self.cmap = f.getGlyphSet(), f.getBestCmap()
        self.upm = f["head"].unitsPerEm

    def width(self, s, size):
        return sum(self.glyphs[self.cmap[ord(c)]].width for c in s) * size / self.upm

    def text(self, s, x, y, size, fill, anchor="start", extra=""):
        k = size / self.upm
        x -= {"start": 0, "middle": self.width(s, size) / 2, "end": self.width(s, size)}[anchor]
        pen = SVGPathPen(self.glyphs, ntos=lambda v: f"{v:.1f}".rstrip("0").rstrip("."))
        for c in s:
            g = self.glyphs[self.cmap[ord(c)]]
            g.draw(TransformPen(pen, (k, 0, 0, -k, x, y)))
            x += g.width * k
        return f'<path fill="{fill}" d="{pen.getCommands()}" {extra}/>'


SLAB = Face("ROCKEB.TTF")
SANS = Face("bahnschrift.ttf", wght=500, wdth=100)
MONO = Face("consolab.ttf")

PAWN = '<path d="M17 60V53H53V60Z"/><path d="M22 50C29 46 31 39 31 33H25V28H45V33H39C39 39 41 46 48 50Z"/><circle cx="35" cy="19" r="10"/>'


def save(name, w, h, title, body, css=""):
    style = f"<style>@media (prefers-reduced-motion:no-preference){{{css}}}</style>" if css else ""
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
           f'role="img"><title>{title}</title>{style}{body}</svg>')
    (OUT / name).write_text(svg, encoding="utf-8")
    print(f"{name:22}{len(svg) // 1024:5} KB")


def rect(x, y, w, h, fill, extra=""):
    return f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" fill="{fill}" {extra}/>'


def tick(cx, cy, r, colour=WHITE):
    return (f'<path d="M{cx - r:g} {cy:g}l{r * .7:g} {r * .7:g}l{r * 1.3:g} {-r * 1.4:g}" fill="none" '
            f'stroke="{colour}" stroke-width="{r * .42:g}"/>')


def cross(cx, cy, r, colour=WHITE):
    return (f'<path d="M{cx - r:g} {cy - r:g}l{2 * r:g} {2 * r:g}M{cx + r:g} {cy - r:g}l{-2 * r:g} {2 * r:g}" '
            f'fill="none" stroke="{colour}" stroke-width="{r * .42:g}"/>')


def pawn(x, y, size, colour=WHITE, extra=""):
    return f'<g transform="translate({x:g} {y:g}) scale({size / 70:g})" fill="{colour}" {extra}>{PAWN}</g>'


# ---------------------------------------------------------------- the hero
# The demo in examples/support: 10 rules in the order guardgap lists them.
# Its own tests notice only the refund limit, the second one.
RULES, CAUGHT, T = 10, 1, 16
START, STEP, WRITE = .8, .62, 8.0


def show(cls, *stops):
    """An opacity animation from (seconds, value) stops, with quick changes."""
    frames, last = "", stops[0][1]
    for t, v in stops:
        if t:
            frames += f"{100 * t / T:.2f}%{{opacity:{last}}}{100 * (t + .15) / T:.2f}%{{opacity:{v}}}"
        else:
            frames += f"0%{{opacity:{v}}}"
        last = v
    return f".{cls}{{animation:{cls} {T}s infinite}}@keyframes {cls}{{{frames}100%{{opacity:{last}}}}}"


def rank(y, size, strip, columns):
    """Rules as pawns; under each, the test that would notice it missing."""
    out, css = "", ""
    for i in range(RULES):
        c, r = i % columns, i // columns
        x, top = c * size, y + r * (size + strip)
        t = START + i * STEP
        out += rect(x, top, size, size, INK if c % 2 else BLUE)
        if i != CAUGHT:
            out += rect(x, top, size, size, RED, f'opacity="0" class="g{i}"')
            css += show(f"g{i}", (0, 0), (t, 1), (WRITE + i * .16, 0))
        out += f'<g class="p{i}">{pawn(x, top, size)}</g>'
        a, b, c1, d = (100 * v / T for v in (t, t + .2, t + .42, t + .62))
        css += (f".p{i}{{animation:p{i} {T}s infinite}}@keyframes p{i}{{0%,{a:.2f}%{{transform:none;opacity:1}}"
                f"{b:.2f}%,{c1:.2f}%{{transform:translateY(-{size * .5:g}px);opacity:0}}{d:.2f}%,100%{{transform:none;opacity:1}}}}")
        out += rect(x, top + size, size, strip, PALE) + rect(x, top + size, size, strip, MID, f'opacity="{c % 2 * .5:g}"')
        mark = rect(x, top + size, size, strip, BLUE if i == CAUGHT else RED) + tick(x + size / 2, top + size + strip / 2 + 1, strip * .24)
        out += f'<g class="w{i}">{mark}</g>'
        css += show(f"w{i}", (0, 0), (t + .1 if i == CAUGHT else WRITE + i * .16, 1))
    return out, css


def key(x, y, size):
    out = ""
    for colour, label in ((BLUE, "your test"), (RED, "written by guardgap")):
        out += rect(x, y - size * .78, size * .85, size * .85, colour) + SANS.text(label, x + size * 1.15, y, size, INK)
        x += size * 2.2 + SANS.width(label, size)
    return out


def score(x, y, size, anchor):
    noticed = START + CAUGHT * STEP + .1
    out = SLAB.text("0/10", x, y, size, RED, anchor, 'class="s0" opacity="0"')
    out += SLAB.text("1/10", x, y, size, RED, anchor, 'class="s1" opacity="0"')
    out += SLAB.text("10/10", x, y, size, INK, anchor, 'class="s2"')
    css = show("s0", (0, 1), (noticed, 0)) + show("s1", (0, 0), (noticed, 1), (WRITE + 1.7, 0))
    return out, css + show("s2", (0, 0), (WRITE + 1.7, 1))


def hero():
    title = "guardgap: ten rules drawn as pawns. Each is removed in turn. Your tests notice one; guardgap writes the other nine tests."
    out, css = rank(300, 128, 52, 10)
    s, c = score(1224, 170, 124, "end")
    body = rect(0, 0, 1280, 480, PALE) + SANS.text("guardgap", 56, 76, 38, BLUE)
    body += SLAB.text("Remove a rule.", 53, 160, 72, INK) + SLAB.text("Does a test fail?", 53, 236, 72, INK)
    body += s + SANS.text("rules tested", 1224, 218, 32, INK, "end")
    save("hero.svg", 1280, 540, title, rect(0, 480, 1280, 60, WHITE) + body + out + key(56, 520, 28), css + c)

    out, css = rank(420, 144, 64, 5)
    s, c = score(44, 354, 84, "start")
    body = rect(0, 0, 720, 900, PALE) + SANS.text("guardgap", 44, 76, 42, BLUE)
    body += SLAB.text("Remove a rule.", 42, 160, 65, INK) + SLAB.text("Does a test fail?", 42, 236, 65, INK)
    body += s + SANS.text("rules tested", 330, 354, 38, INK)
    save("hero-mobile.svg", 720, 900, title, body + out + rect(0, 836, 720, 64, WHITE) + key(44, 880, 34), css + c)


# --------------------------------------------------------- the four steps
def step_remove():
    out = pawn(28, 116, 92) + pawn(200, 116, 92)
    return out + (f'<g transform="translate(114 116) scale({92 / 70:g})" fill="none" stroke="{WHITE}" stroke-width="2" '
                  f'stroke-dasharray="4 3.4">{PAWN}</g>')


def step_run():
    out = "".join(rect(40 + i * 62, 132, 52, 52, WHITE) + tick(66 + i * 62, 159, 14, BLUE) for i in range(4))
    return out + SANS.text("All pass? That's a gap.", 40, 228, 24, WHITE)


def step_search():
    """The demo's credit approval: 49 goes through, 50 needs a person."""
    out = rect(40, 172, 120, 8, BLUE) + rect(160, 172, 120, 8, RED) + rect(157, 122, 6, 104, INK)
    out += f'<circle cx="120" cy="176" r="13" fill="{BLUE}"/><circle cx="200" cy="176" r="13" fill="{RED}"/>'
    out += SLAB.text("49", 116, 150, 38, BLUE, "middle") + SLAB.text("50", 206, 150, 38, RED, "middle")
    return out + SANS.text("runs", 116, 224, 25, INK, "middle") + SANS.text("asks", 206, 224, 25, INK, "middle")


def step_prove():
    out = ""
    for y, label, mark, colour in ((122, "Rule in place", tick, BLUE), (180, "Rule removed", cross, RED)):
        out += rect(40, y, 48, 48, WHITE) + mark(64, y + 25, 12 if mark is tick else 10, colour)
        out += SANS.text(label, 104, y + 33, 27, WHITE)
    return out


def steps():
    title = "Four steps: remove a rule, run your tests, find the boundary, prove the new test."
    cards = [("1", "Remove a rule", step_remove, BLUE), ("2", "Run your tests", step_run, INK),
             ("3", "Find the edge", step_search, PALE), ("4", "Prove the test", step_prove, RED)]
    for name, columns in (("steps.svg", 4), ("steps-mobile.svg", 2)):
        body = ""
        for i, (n, label, draw, ground) in enumerate(cards):
            number, ink = (BLUE, INK) if ground == PALE else (MID, WHITE)
            body += f'<g transform="translate({i % columns * 320} {i // columns * 260})">{rect(0, 0, 320, 260, ground)}'
            body += SLAB.text(n, 40, 66, 40, number) + SANS.text(label, 74, 64, 31, ink) + draw() + "</g>"
        save(name, columns * 320, 260 * (4 // columns), title, body)


# ------------------------------------------------------------ real agents
# From RESULTS.md. t = tested, f = tested but reported as missed, g = real gap.
AGENTS = [("Payments", "t"), ("Record writer", "tt"), ("Record reader", "tfgfg"),
          ("Checkpoint", "t"), ("Delegation", "ttttt")]


def results():
    marks = "".join(row for _, row in AGENTS)
    total, gaps, false = len(marks), marks.count("g"), marks.count("f")
    assert (total, gaps, false) == (14, 2, 2)
    title = f"{total} rules in five agent setups: {total - gaps} tested, {gaps} real gaps. guardgap also raised {false} false alarms."

    def cell(kind, x, y, w, h):
        if kind == "f":
            return rect(x + 3, y + 3, w - 6, h - 6, WHITE, f'stroke="{BLUE}" stroke-width="6"')
        return rect(x, y, w, h, RED if kind == "g" else BLUE)

    def grid(x, y, x2, w):
        out = ""
        for r, (name, row) in enumerate(AGENTS):
            out += SANS.text(name, x, y + r * 58 + 32, 32, INK)
            out += "".join(cell(k, x2 + i * (w + 12), y + r * 58, w, 46) for i, k in enumerate(row))
        return out

    def legend(spots):
        labels = (("t", "tested"), ("f", "false alarm"), ("g", "real gap"))
        return "".join(cell(k, x, y - 23, 26, 26) + SANS.text(label, x + 38, y, 28, INK) for (k, label), (x, y) in zip(labels, spots))

    body = rect(0, 0, 960, 400, PALE) + rect(960, 0, 320, 400, INK) + grid(56, 36, 330, 102)
    body += legend([(56, 366), (240, 366), (490, 366)])
    body += SLAB.text(str(gaps), 1120, 210, 190, WHITE, "middle") + SANS.text(f"real gaps in {total} rules", 1120, 272, 28, WHITE, "middle")
    save("results.svg", 1280, 400, title, body)
    body = rect(0, 0, 640, 400, PALE) + rect(0, 400, 640, 150, INK) + grid(36, 36, 276, 54)
    body += legend([(36, 366), (190, 366), (410, 366)])
    body += SLAB.text(str(gaps), 40, 516, 120, WHITE) + SANS.text(f"real gaps in {total} rules", 140, 490, 38, WHITE)
    save("results-mobile.svg", 640, 550, title, body)


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    hero()
    steps()
    results()
