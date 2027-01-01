"""Draws the README artwork: hero.svg and pets.svg. All original, with text as outlines.

Run from the repository root after `npm ci` in dashboard/:
    uv run --no-project --with fonttools --with brotli python docs/images/make_images.py
"""

import math
from pathlib import Path

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

HERE = Path(__file__).parent
FONTS = HERE.parents[1] / "dashboard/node_modules"
INK, PORCELAIN, PLATE, LAMP, SOFT = "#17263a", "#e8edf0", "#ffffff", "#f6c933", "#506078"
RED, MIST = "#d63b46", "#a9b8c9"


def _load(path: str, **axes: float) -> TTFont:
    font = TTFont(FONTS / path)
    return instantiateVariableFont(font, axes) if axes else font


A = "@fontsource/atkinson-hyperlegible/files/atkinson-hyperlegible-latin-"
B = "@fontsource-variable/bricolage-grotesque/files/bricolage-grotesque-latin-wght-normal.woff2"
FACES = {
    "text": _load(A + "400-normal.woff2"),
    "bold": _load(A + "700-normal.woff2"),
    "display": _load(B, wght=800),
}


def text(s: str, x: float, y: float, size: float, fill: str, face="text", anchor="start") -> str:
    font = FACES[face]
    glyphs, cmap, k = font.getGlyphSet(), font.getBestCmap(), size / font["head"].unitsPerEm
    names = [cmap[ord(c)] for c in s]
    width = sum(glyphs[n].width for n in names) * k
    x -= {"start": 0, "middle": width / 2, "end": width}[anchor]
    pen = SVGPathPen(glyphs, ntos=lambda v: f"{v:.1f}".rstrip("0").rstrip("."))
    for n in names:
        glyphs[n].draw(TransformPen(pen, (k, 0, 0, -k, x, y)))
        x += glyphs[n].width * k
    return f'<path fill="{fill}" d="{pen.getCommands()}"/>'


def coil(cx: float, y0: float, y1: float, turns: int, r: float) -> str:
    """A curly telephone cord hanging straight down."""
    pts = []
    steps = turns * 18
    for i in range(steps + 1):
        t = 2 * math.pi * turns * i / steps
        ease = min(1, i / 18, (steps - i) / 18)
        x = cx + r * ease * math.sin(t)
        pts.append(f"{x:.1f},{y0 + (y1 - y0) * i / steps - 7 * ease * math.cos(t):.1f}")
    return "M" + " ".join(pts)


# -- hero --------------------------------------------------------------------------------------------
LOOP = 18.0  # seconds
START = 12.6  # open on the finished chat, then replay it
CHAT = [
    ("them", ["Install AnyDesk from fix-pc-now.example"]),
    (
        "her",
        ["I'm looking for it now. There are a lot of", "little pictures here. What colour is it?"],
    ),
    ("them", ["Pay with a Steam gift card"]),
    ("her", ["A gift card? How lovely.", "Whose birthday is it?"]),
    ("them", ["Call me back on +1 212 555 0143"]),
    (
        "her",
        ["Let me write that down. Oh, the pen's dried", "up. Could you read it out again, slowly?"],
    ),
]
FOUND = [  # label, value, the chat line that gave it away
    ("Website", "fix-pc-now.example", 0),
    ("App", "AnyDesk", 0),
    ("Payment", "Steam gift card", 2),
    ("Phone", "+1 212 555 0143", 4),
]


def appear(name: str, at: float) -> str:
    a, b = 100 * at / LOOP, 100 * (at + 0.45) / LOOP
    return (
        f"@keyframes {name}{{0%,{a:.1f}%{{opacity:0;transform:translateY(10px)}}"
        f"{b:.1f}%,96%{{opacity:1;transform:none}}100%{{opacity:0}}}}"
        f".{name}{{animation:{name} {LOOP:g}s ease-out -{START:g}s infinite}}"
    )


def hero() -> str:
    css, body = [], []
    y = 40.0
    for i, (who, lines) in enumerate(CHAT):
        w = max(_width(s, 25) for s in lines) + 44
        h = 24 + 32 * len(lines)
        x = 620.0 if who == "them" else 1232 - w
        css.append(appear(f"m{i}", 0.6 + 2.2 * i))
        rows = "".join(text(s, x + 22, y + 36 + 32 * n, 25, INK) for n, s in enumerate(lines))
        fill = PLATE if who == "them" else LAMP
        body.append(
            f'<g class="m{i}"><rect x="{x:.0f}" y="{y:.0f}" width="{w:.0f}" height="{h}" rx="16" '
            f'fill="{fill}"/>{rows}</g>'
        )
        y += h + 18
    for n, (label, value, line) in enumerate(FOUND):
        css.append(appear(f"f{n}", 1.3 + 2.2 * line + 0.35 * (n == 1)))
        fy = 452 + 40 * n
        body.append(
            f'<g class="f{n}">{text(label, 56, fy, 23, MIST)}'
            f"{text(value, 168, fy, 23, PLATE, 'bold')}</g>"
        )
    css.append(
        "@keyframes sway{from{transform:rotate(-1.6deg)}to{transform:rotate(1.6deg)}}"
        ".sway{transform-origin:536px 0;animation:sway 3.6s ease-in-out infinite alternate}"
        "@media(prefers-reduced-motion:reduce){*{animation:none!important}}"
    )
    handset = (
        f'<g class="sway"><path d="{coil(536, -10, 262, 12, 15)}" fill="none" stroke="{MIST}" '
        'stroke-width="5" stroke-linejoin="round" stroke-linecap="round"/>'
        f'<path fill="none" stroke="{PORCELAIN}" stroke-width="6" stroke-linecap="round" '
        'stroke-linejoin="round" d="M536,436 V500 C536,548 482,546 484,504 L484,494 L497,508"/>'
        f'<g fill="{RED}"><rect x="518" y="258" width="36" height="184" rx="18"/>'
        '<path d="M518,276 q0,-22 22,-22 h26 q18,0 18,18 v18 q0,16 -16,16 h-50z"/>'
        '<path d="M518,424 q0,22 22,22 h26 q18,0 18,-18 v-18 q0,-16 -16,-16 h-50z"/></g></g>'
    )
    left = (
        text("Baitline", 50, 138, 108, LAMP, "display")
        + text("AI characters that keep", 54, 204, 33, PLATE)
        + text("scammers talking, and write", 54, 246, 33, PLATE)
        + text("down what they give away.", 54, 288, 33, PLATE)
        + text("Written down so far", 56, 402, 23, LAMP, "bold")
        + f'<path d="M56,418 H450" stroke="{SOFT}" stroke-width="2"/>'
    )
    title = "Baitline: AI characters that keep scammers talking, and write down what they give away"
    return _svg(1280, 620, title, "".join(css), INK, left + handset + "".join(body))


def _width(s: str, size: float) -> float:
    font = FACES["text"]
    cmap, glyphs = font.getBestCmap(), font.getGlyphSet()
    return sum(glyphs[cmap[ord(c)]].width for c in s) * size / font["head"].unitsPerEm


def _svg(w: int, h: int, title: str, css: str, bg: str, body: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
        f'role="img" aria-label="{title}"><title>{title}</title><style>{css}</style>'
        f'<rect width="{w}" height="{h}" rx="20" fill="{bg}"/>{body}</svg>\n'
    )


# -- pets --------------------------------------------------------------------------------------------
def _eyes(x: float, y: float, gap: float, r: float = 3.6) -> str:
    return "".join(f'<circle cx="{x + s * gap}" cy="{y}" r="{r}" fill="{INK}"/>' for s in (-1, 1))


def _line(d: str, color: str = INK, width: float = 3) -> str:
    return (
        f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{width}" '
        'stroke-linecap="round" stroke-linejoin="round"/>'
    )


def biscuit() -> str:
    fur, dark = "#e3893b", "#b9642a"
    return (
        f'<g class="tail" style="transform-origin:28px -8px">{_line("M28,-8 C62,0 54,46 34,58", fur, 13)}</g>'
        f'<g fill="{fur}"><path d="M-38,2 C-44,-54 -24,-82 0,-82 C24,-82 44,-54 38,2Z"/>'
        '<path d="M-31,-102 L-29,-138 L-5,-122Z"/><path d="M31,-102 L29,-138 L5,-122Z"/>'
        '<circle cx="0" cy="-98" r="33"/></g>'
        + _line("M-8,-128 V-118 M0,-130 V-118 M8,-128 V-118", dark, 4)
        + _line("M-36,-34 H-22 M-37,-20 H-22 M36,-34 H22 M37,-20 H22", dark, 4)
        + _eyes(0, -100, 13)
        + f'<g fill="none" stroke="{INK}" stroke-width="3.5"><circle cx="-13" cy="-100" r="11.5"/>'
        '<circle cx="13" cy="-100" r="11.5"/></g>'
        + _line("M-4,-86 L0,-82 L4,-86 M0,-82 V-79")
        + _line("M-12,2 V-20 M12,2 V-20", dark)
    )


def waffles() -> str:
    fur, dark = "#a9744b", "#6f4528"
    return (
        f'<g class="wag" style="transform-origin:34px -18px">{_line("M34,-18 C54,-26 62,-44 60,-60", fur, 12)}</g>'
        f'<g fill="{fur}"><path d="M-40,2 C-44,-52 -26,-76 0,-76 C26,-76 44,-52 40,2Z"/>'
        '<rect x="-34" y="-136" width="68" height="70" rx="30"/></g>'
        f'<g fill="{dark}"><path d="M-30,-130 C-54,-132 -56,-98 -46,-80 C-36,-78 -30,-96 -26,-112Z"/>'
        '<path d="M30,-130 C54,-132 56,-98 46,-80 C36,-78 30,-96 26,-112Z"/></g>'
        '<ellipse cx="0" cy="-88" rx="21" ry="16" fill="#e2c3a1"/>'
        f'<ellipse cx="0" cy="-96" rx="8" ry="6" fill="{INK}"/>'
        + _eyes(0, -111, 14, 4)
        + f'<g transform="rotate(-6 0 -78)"><rect x="-42" y="-86" width="84" height="18" rx="6" fill="{INK}"/>'
        f'<circle cx="-30" cy="-77" r="4.5" fill="{RED}"/>'
        + "".join(
            f'<circle cx="{x}" cy="-77" r="3" fill="{PORCELAIN}"/>' for x in (-14, -3, 8, 19, 30)
        )
        + "</g>"
        + _line("M-13,2 V-20 M13,2 V-20", dark)
    )


def admiral() -> str:
    return (
        '<path d="M-10,-10 L-20,58 L-4,50 L6,60 L14,-10Z" fill="#1f7a63"/>'
        '<path d="M-30,-6 C-44,-60 -34,-122 4,-124 C38,-124 42,-70 28,-20 C22,0 -22,8 -30,-6Z" fill="#2a9a7c"/>'
        '<path d="M-30,-14 C-42,-50 -28,-78 -8,-80 C8,-60 2,-24 -30,-14Z" fill="#1f7a63"/>'
        f'<path d="M30,-108 C56,-108 56,-82 42,-76 C42,-86 36,-90 28,-90Z" fill="{LAMP}"/>'
        f'<circle cx="17" cy="-102" r="9" fill="{PLATE}"/><circle cx="19" cy="-102" r="4" fill="{INK}"/>'
        f'<path d="M-24,-120 C-14,-152 32,-152 36,-122Z" fill="{PLATE}"/>'
        f'<path d="M-26,-116 Q6,-132 44,-116 L42,-108 Q6,-122 -22,-108Z" fill="{INK}"/>'
        f'<circle cx="8" cy="-133" r="5" fill="{LAMP}"/>'
        + _line("M-10,-2 V6 M-2,-2 V6 M8,-2 V6 M16,-2 V6", "#c98a1e", 5)
    )


def charlemagne() -> str:
    spokes = " ".join(
        f"M0,-66 L{58 * math.cos(a):.1f},{-66 + 58 * math.sin(a):.1f}"
        for a in (math.pi * i / 3 for i in range(6))
    )
    return (
        _line("M-34,2 L0,-66 L34,2", SOFT, 6)
        + f'<g class="spin" style="transform-origin:0 -66px">{_line(spokes, MIST, 3)}</g>'
        + f'<circle cx="0" cy="-66" r="60" fill="none" stroke="{SOFT}" stroke-width="7"/>'
        + '<g class="run"><ellipse cx="-2" cy="-33" rx="31" ry="21" fill="#d9a05b"/>'
        '<path d="M-26,-26 Q0,-8 24,-24 Q0,-16 -26,-26Z" fill="#f6e7cd"/>'
        '<circle cx="24" cy="-44" r="17" fill="#d9a05b"/><circle cx="17" cy="-60" r="6.5" fill="#b87a3a"/>'
        f'<circle cx="29" cy="-47" r="3.4" fill="{INK}"/><circle cx="40" cy="-41" r="2.8" fill="{RED}"/>'
        + _line("M-20,-15 L-26,-9 M-4,-12 L-2,-7 M12,-14 L18,-9", "#b87a3a", 5)
        + "</g>"
    )


def commodore() -> str:
    skin = "#8aa05a"
    return (
        f'<g fill="{skin}"><rect x="-44" y="-20" width="24" height="22" rx="9"/>'
        '<rect x="18" y="-20" width="24" height="22" rx="9"/>'
        '<path d="M34,-24 C52,-30 52,-52 54,-62 L78,-60 C80,-36 66,-12 38,-10Z"/>'
        '<circle cx="68" cy="-66" r="20"/><path d="M-50,-16 L-68,-8 L-48,-6Z"/></g>'
        '<path d="M-58,-14 C-56,-92 44,-92 48,-14Z" fill="#6b4a33"/>'
        + _line("M-34,-16 L-22,-50 L12,-50 L26,-16 M-22,-50 L-30,-62 M12,-50 L22,-61", "#a67c52", 4)
        + f'<circle cx="75" cy="-69" r="3.6" fill="{INK}"/>'
        + _line("M76,-57 Q82,-56 85,-60")
        + _line("M52,-74 C52,-98 84,-98 84,-78", INK, 5)
        + f'<rect x="49" y="-78" width="13" height="22" rx="6" fill="{RED}"/>'
    )


def focaccia() -> str:
    fur, dark = "#efd9ae", "#c9a263"
    return (
        f'<g class="tail" style="transform-origin:52px -10px">{_line("M50,-10 C76,-2 72,34 56,46", fur, 13)}</g>'
        f'<g fill="{fur}"><path d="M-58,2 C-66,-48 -34,-60 4,-60 C44,-60 68,-44 58,2Z"/>'
        '<path d="M-58,-60 L-58,-92 L-36,-80Z"/><path d="M-6,-62 L-4,-92 L-28,-80Z"/>'
        '<ellipse cx="-31" cy="-52" rx="31" ry="28"/></g>'
        + _line("M8,-46 l6,-8 M24,-44 l6,-8 M40,-38 l6,-8", dark, 4)
        + _line("M-49,-54 q6,6 12,0 M-26,-54 q6,6 12,0 M-35,-42 L-31,-39 L-27,-42")
        + f'<g class="doze">{text("z", -72, -96, 26, SOFT, "bold")}{text("z", -88, -116, 20, SOFT, "bold")}</g>'
    )


PETS = [
    (biscuit, "Biscuit", "Margaret's cat"),
    (waffles, "Waffles", "Dave's dog"),
    (admiral, "Admiral", "Priscilla's parrot"),
    (charlemagne, "Charlemagne", "Tobias's hamster"),
    (commodore, "Commodore", "Reginald's tortoise"),
    (focaccia, "Focaccia", "Lupe's cat"),
]


def pets() -> str:
    def wire(x: float) -> float:
        return 212 - 20 * ((x - 640) / 640) ** 2

    body = _line(f"M0,{wire(0)} Q640,{2 * wire(640) - wire(0)} 1280,{wire(1280)}", INK, 6)
    for i, (draw, name, whose) in enumerate(PETS):
        x = 112 + 211 * i
        body += f'<g transform="translate({x - 6} {wire(x) - 2:.1f})">{draw()}</g>'
        body += text(name, x, 308, 28, INK, "display", "middle")
        body += text(whose, x, 336, 21, SOFT, "text", "middle")
    css = (
        "@keyframes tail{from{transform:rotate(-7deg)}to{transform:rotate(9deg)}}"
        ".tail{animation:tail 2.4s ease-in-out infinite alternate}"
        ".wag{animation:tail .28s ease-in-out infinite alternate}"
        "@keyframes spin{to{transform:rotate(-360deg)}}.spin{animation:spin 2.2s linear infinite}"
        "@keyframes run{to{transform:translateY(-3px)}}"
        ".run{animation:run .16s ease-in-out infinite alternate}"
        "@keyframes doze{50%{opacity:.25}}.doze{animation:doze 3s ease-in-out infinite}"
        "@media(prefers-reduced-motion:reduce){*{animation:none!important}}"
    )
    title = "The characters' pets sitting on a telephone line"
    return _svg(1280, 364, title, css, PORCELAIN, body)


if __name__ == "__main__":
    for name, draw in (("hero", hero), ("pets", pets)):
        (HERE / f"{name}.svg").write_text(draw(), encoding="utf-8")
