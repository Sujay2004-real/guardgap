"""Generates the pictures in docs/images, except banner.svg.

banner.svg comes from tools/build_uv.py in github.com/Sujay2004-real/Sujay2004-real.

Text is converted to outlines, so the SVGs look identical on every machine.
Needs: pip install fonttools   (and the Windows fonts named below)
"""
from pathlib import Path

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

OUT = Path(__file__).resolve().parent / "images"
FONTS = Path("C:/Windows/Fonts")

NIGHT, DEEP, FAINT, SOFT, PAPER = "#0B0620", "#170D3A", "#38287A", "#A797EC", "#F1EDFF"
LIME, AQUA, HOT = "#D8FF3E", "#3DF2DE", "#FF5147"


class Face:
    def __init__(self, file):
        f = TTFont(FONTS / file)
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


NUM = Face("COPRGTB.TTF")
OCR = Face("OCRAEXT.TTF")

PAWN = '<path d="M17 60V53H53V60Z"/><path d="M22 50C29 46 31 39 31 33H25V28H45V33H39C39 39 41 46 48 50Z"/><circle cx="35" cy="19" r="10"/>'


def save(name, w, h, title, body):
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
           f'role="img"><title>{title}</title>{body}</svg>')
    (OUT / name).write_text(svg, encoding="utf-8")
    print(f"{name:22}{len(svg) // 1024:5} KB")


def rect(x, y, w, h, fill, extra=""):
    return f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" fill="{fill}" {extra}/>'


def tick(cx, cy, r, colour=PAPER):
    return (f'<path d="M{cx - r:g} {cy:g}l{r * .7:g} {r * .7:g}l{r * 1.3:g} {-r * 1.4:g}" fill="none" '
            f'stroke="{colour}" stroke-width="{r * .42:g}"/>')


def cross(cx, cy, r, colour=PAPER):
    return (f'<path d="M{cx - r:g} {cy - r:g}l{2 * r:g} {2 * r:g}M{cx + r:g} {cy - r:g}l{-2 * r:g} {2 * r:g}" '
            f'fill="none" stroke="{colour}" stroke-width="{r * .42:g}"/>')


def pawn(x, y, size, colour=PAPER, extra=""):
    return f'<g transform="translate({x:g} {y:g}) scale({size / 70:g})" fill="{colour}" {extra}>{PAWN}</g>'


# --------------------------------------------------------- the four steps
def step_remove():
    out = pawn(28, 116, 92) + pawn(200, 116, 92)
    return out + (f'<g transform="translate(114 116) scale({92 / 70:g})" fill="none" stroke="{HOT}" stroke-width="2" '
                  f'stroke-dasharray="4 3.4">{PAWN}</g>')


def step_run():
    out = "".join(rect(40 + i * 62, 132, 52, 52, NIGHT) + tick(66 + i * 62, 159, 14, LIME) for i in range(4))
    return out + OCR.text("All pass? A gap.", 40, 228, 24, HOT)


def step_search():
    """The demo's credit approval: 49 goes through, 50 needs a person."""
    out = rect(40, 172, 120, 8, LIME) + rect(160, 172, 120, 8, HOT) + rect(157, 122, 6, 104, PAPER)
    out += f'<circle cx="120" cy="176" r="13" fill="{LIME}"/><circle cx="200" cy="176" r="13" fill="{HOT}"/>'
    out += NUM.text("49", 116, 150, 38, LIME, "middle") + NUM.text("50", 206, 150, 38, HOT, "middle")
    return out + OCR.text("runs", 116, 224, 25, PAPER, "middle") + OCR.text("asks", 206, 224, 25, PAPER, "middle")


def step_prove():
    out = ""
    for y, label, mark, colour in ((122, "Rule in place", tick, LIME), (180, "Rule removed", cross, HOT)):
        out += rect(40, y, 48, 48, NIGHT) + mark(64, y + 25, 12 if mark is tick else 10, colour)
        out += OCR.text(label, 104, y + 33, 24, PAPER)
    return out


def steps():
    title = "Four steps: remove a rule, run your tests, find the boundary, prove the new test."
    cards = [("1", "Remove a rule", step_remove, NIGHT), ("2", "Run your tests", step_run, DEEP),
             ("3", "Find the edge", step_search, NIGHT), ("4", "Prove the test", step_prove, DEEP)]
    for name, columns in (("steps.svg", 4), ("steps-mobile.svg", 2)):
        body = ""
        for i, (n, label, draw, ground) in enumerate(cards):
            if columns == 2:
                ground = (NIGHT, DEEP, DEEP, NIGHT)[i]
            body += f'<g transform="translate({i % columns * 320} {i // columns * 260})">{rect(0, 0, 320, 260, ground)}'
            body += NUM.text(n, 40, 66, 40, AQUA) + OCR.text(label, 80, 64, 26, PAPER) + draw() + "</g>"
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
            return rect(x + 3, y + 3, w - 6, h - 6, NIGHT, f'stroke="{AQUA}" stroke-width="6"')
        return rect(x, y, w, h, HOT if kind == "g" else AQUA)

    def grid(x, y, x2, w):
        out = ""
        for r, (name, row) in enumerate(AGENTS):
            out += OCR.text(name, x, y + r * 58 + 32, 27, PAPER)
            out += "".join(cell(k, x2 + i * (w + 12), y + r * 58, w, 46) for i, k in enumerate(row))
        return out

    def legend(spots):
        labels = (("t", "tested"), ("f", "false alarm"), ("g", "real gap"))
        return "".join(cell(k, x, y - 23, 26, 26) + OCR.text(label, x + 38, y, 26, PAPER) for (k, label), (x, y) in zip(labels, spots))

    body = rect(0, 0, 960, 400, NIGHT) + rect(960, 0, 320, 400, DEEP) + grid(56, 36, 330, 102)
    body += legend([(56, 366), (240, 366), (490, 366)])
    body += NUM.text(str(gaps), 1120, 210, 190, HOT, "middle") + OCR.text(f"real gaps in {total} rules", 1120, 272, 22, PAPER, "middle")
    save("results.svg", 1280, 400, title, body)
    body = rect(0, 0, 640, 400, NIGHT) + rect(0, 400, 640, 150, DEEP) + grid(36, 36, 276, 54)
    body += legend([(36, 366), (186, 366), (424, 366)])
    body += NUM.text(str(gaps), 40, 516, 120, HOT) + OCR.text(f"real gaps in {total} rules", 150, 490, 34, PAPER)
    save("results-mobile.svg", 640, 550, title, body)


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    steps()
    results()
