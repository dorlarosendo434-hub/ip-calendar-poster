"""Compose twelve approved IP calendar pages on a new, titled 4 x 3 poster."""
import argparse
from base64 import b64encode
from colorsys import rgb_to_hsv
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from xml.sax.saxutils import escape

from fontTools.ttLib import TTFont
from PIL import Image, ImageColor, ImageChops
from resvg_py import svg_to_bytes

# Coordinates in the 1200 x 1620 layout. At 4x each slot is exactly 1086 x 1448 px.
STYLES = {
    "rainbow": ("LXGWWenKai-Medium.ttf", [
        ("#6dd0bd", "#b53850", "#5b372d"), ("#ffb5c6", "#b23958", "#643528"),
        ("#7967b4", "#ffe391", "#fffaec"), ("#ffce71", "#bc3d50", "#59332b"),
    ]),
    "watercolor": ("LXGWWenKai-Medium.ttf", [
        ("#226961", "#ffdda1", "#fffaeb"), ("#97505a", "#ffe1bd", "#fff8ed"),
        ("#4f587e", "#ffe1b0", "#fff8e8"),
    ]),
    "grain": ("SourceHanSansSC-Regular.otf", [
        ("#943c38", "#ffe575", "#fff7de"), ("#285379", "#ffda68", "#fff7de"),
        ("#306249", "#ffda68", "#fff7de"),
    ]),
}

# Rounded strokes for the playful series. Other series use the supplied font.
DIGITS = [
    "M41 0 C-10 0 -14 110 40 110 C94 110 92 0 41 0Z",
    "M13 21 L44 0 L44 110 M15 110 H73",
    "M4 24 C12 -9 72 -11 73 23 C75 49 28 78 3 108 L78 108",
    "M6 15 C26 -9 73 -4 70 23 Q68 46 36 51 C95 50 85 113 39 110 Q14 111 3 94",
    "M62 110 V0 L-2 71 H82",
    "M72 0 H12 L7 52 C88 14 104 113 35 110 Q15 110 3 97",
    "M65 0 Q4 18 4 73 C4 123 79 122 79 75 C79 31 6 33 5 77",
    "M0 0 H81 Q47 47 30 110",
    "M40 52 C-16 35 5 0 40 0 C80 0 91 34 40 52 C-21 70 -2 110 40 110 C84 110 102 72 40 52Z",
    "M17 110 Q76 84 76 36 C76 -12 1 -13 1 34 C1 79 76 76 76 33",
]


def contrast(a, b):
    def light(rgb):
        return sum(w * (v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4)
                   for w, v in zip((.2126, .7152, .0722), (c / 255 for c in ImageColor.getrgb(rgb))))
    x, y = sorted((light(a), light(b)))
    return (y + .05) / (x + .05)


def lettering(font, text, size, baseline, ink, stroke, tracking=0):
    # Fit by actual advance widths, including the Latin/Chinese space.
    with TTFont(font) as face:
        cmap, metrics = face.getBestCmap(), face["hmtx"].metrics
        if any(ord(c) not in cmap for c in text):
            raise ValueError(f"Missing glyph in {font.name}: {text}")
        width = sum(metrics[cmap[ord(c)]][0] for c in text) / face["head"].unitsPerEm
        family = escape(face["name"].getBestFamilyName(), {'"': '&quot;'})
    size = min(size, (988 - len(text) * tracking) / width)
    if size < 37:
        raise ValueError("Shorten the IP name or title")
    return (f'<text x="600" y="{baseline}" font-family="{family}" font-size="{size}" '
            f'text-anchor="middle" letter-spacing="{tracking}" fill="{ink}" stroke="{ink}" '
            f'stroke-width="{stroke}" stroke-linejoin="round">{escape(text)}</text>')


def tint(base, target, amount):
    src, dst = ImageColor.getrgb(base), ImageColor.getrgb(target)
    return "#%02x%02x%02x" % tuple(round(a + amount * (b - a)) for a, b in zip(src, dst))


def choose_palette(paths, palettes):
    # Equal-area samples from each illustration, excluding paper, ink and dates.
    hues = []
    for path in paths:
        with Image.open(path) as im:
            im = im.convert("RGB")
            step = max(1, im.width // 64)
            for y in range(step // 2, int(im.height * .41), step):
                for x in range(step // 2, im.width, step):
                    hue, saturation, value = rgb_to_hsv(*im.getpixel((x, y)))
                    if value > 153 and saturation > .20:
                        hues.append(hue)

    def separation(palette):
        hue = rgb_to_hsv(*ImageColor.getrgb(palette[0]))[0]
        # Prefer distant hues, penalizing colors already prominent in some months.
        distances = [abs((hue - h + .5) % 1 - .5) for h in hues]
        return sum(distances) - sum(d < 1 / 12 for d in distances)

    return max(palettes, key=separation)


def heading(style, year, title, font, ink, sub, bg):
    if style == "watercolor":
        return (lettering(font, year, 219, 225, ink, 4, 11) +
                f'<path d="M432 257 Q591 251 768 257" stroke="{ink}" fill="none" stroke-width="2"/>'
                + lettering(font, title, 71, 347, sub, 1.6, 3))
    if style == "grain":
        return (lettering(font, year, 204, 226, ink, 10, 8) +
                lettering(font, title, 69, 341, sub, 3, 4))
    light = contrast(bg, "#ffffff") < 3
    rim = "#fffaf0" if light else sub
    shadow = tint(bg, sub if light else "#251631", .39)
    heart = "#ff747c" if light else "#ff9890"
    accent = rim if light else ink
    parts = []
    for n, digit in enumerate(year):
        x = 345 + n * 143
        y = [94, 80, 80, 94][n]
        angle = [-7, -3, 3, 7][n]
        parts.append(f'<g transform="translate({x} {y}) rotate({angle} 40 55)" '
                     'fill="none" stroke-linecap="round" stroke-linejoin="round">')
        for color, weight, shift in [(shadow, 57, 9), (rim, 56, 0), (ink, 42, 0)]:
            parts.append(f'<path d="{DIGITS[int(digit)]}" stroke="{color}" stroke-width="{weight}" '
                         f'transform="translate(0 {shift})"/>')
        parts.append('</g>')
    # Hand-drawn side accents, kept clear of the title and the first row.
    for transform in ("translate(0 0)", "translate(1200 0) scale(-1 1)"):
        parts.append(f'<g transform="{transform}"><path d="M246 105 l23 24 M216 151 l39 7 M229 202 l29 -14" '
                     f'stroke="{accent}" stroke-linecap="round" stroke-width="10" fill="none"/>'
                     f'<path d="M126 224 Q130 253 154 258 Q130 262 126 292 Q122 262 98 258 Q122 253 126 224" fill="{rim}"/>'
                     f'<path d="M152 106 C121 87 131 65 148 78 C155 54 187 68 152 106" fill="{heart}" '
                     f'stroke="{rim}" stroke-width="4" stroke-linejoin="round"/></g>')
    parts.append(lettering(font, title, 79, 338, sub, 3.6, 2))
    return ''.join(parts)


def compose(args):
    subject = args.ip if args.ip is not None else args.theme
    if not 1000 <= args.year <= 9999 or not subject.strip() or not subject.isprintable():
        raise ValueError("Supply a four-digit year and a single-line IP name or theme")
    if args.out.suffix.lower() != ".png" or args.out.exists():
        raise ValueError("Use a new .png path to preserve previous editions")
    paths = [Path(args.pattern.format(year=args.year, month=m)) for m in range(1, 13)]
    filename, palettes = STYLES[args.style]
    if args.background:
        bg = args.background.lower()
        fallback = ("#753342", "#472b25") if contrast(bg, "#ffffff") < 3 else ("#fff3bf", "#fffdf5")
        ink, sub = next((p[1:] for p in palettes if p[0] == bg), fallback)
    else:
        bg, ink, sub = choose_palette(paths, palettes)
    ink, sub = args.year_color or ink, args.title_color or sub
    for c in (bg, ink, sub):
        if not (len(c) == 7 and c.startswith("#") and len(ImageColor.getrgb(c)) == 3):
            raise ValueError("Colors must be #RRGGBB")
    if min(contrast(bg, ink), contrast(bg, sub)) < 3:
        raise ValueError("Choose more contrasting lettering (at least 3:1)")
    title = subject.strip() + (" 可爱日常" if args.ip is not None else "")
    font = args.font or args.font_dir / filename
    head = heading(args.style, str(args.year), title, font, ink, sub, bg)
    dot = "#fffaf0" if contrast(bg, "#ffffff") < 3 else ink
    dots = []
    for j in range(28):
        for i in range(15):
            x, y = 12 + 84*i + (j%2)*42, 27 + 58*j
            if 39 < y < 367 and 90 < x < 1110:
                continue
            if 390 <= y <= 1544 and 28 < x < 1172:
                continue
            dots.append(f'<circle cx="{x}" cy="{y}" r="3.5" fill="{dot}" opacity=".88"/>')
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
           'width="4800" height="6480" viewBox="0 0 1200 1620">',
           f'<rect width="1200" height="1620" fill="{bg}"/>', *dots, head]
    seen, tiles = set(), []
    for month, path in enumerate(paths, 1):
        raw = path.read_bytes()
        digest = sha256(raw).digest()
        if digest in seen:
            raise ValueError(f"Repeated monthly artwork: {path}")
        seen.add(digest)
        with Image.open(BytesIO(raw)) as im:
            if im.format != "PNG" or im.width * 4 != im.height * 3:
                raise ValueError(f"Expected a 3:4 PNG for month {month}: {path}")
            im.load()
            if im.getbands()[-1] == "A" and im.getextrema()[-1][0] != 255:
                raise ValueError(f"Expected opaque monthly page: {path}")
        row, col = divmod(month - 1, 4)
        x, y = 36 + col * 285.5, 398 + row * 388
        tiles.append((path, int(x * 4), y * 4))
        uri = b64encode(raw).decode("ascii")
        svg.append(f'<image x="{x}" y="{y}" width="271.5" height="362" xlink:href="data:image/png;base64,{uri}"/>')
    svg.append('</svg>')
    out = svg_to_bytes(svg_string=''.join(svg), skip_system_fonts=True, font_files=[str(font.resolve())])
    with Image.open(BytesIO(out)) as check:
        if check.size != (4800, 6480):
            raise ValueError("Unexpected output dimensions")
        check.load()
        for path, x, y in tiles:
            cell = check.crop((x, y, x+1086, y+1448)).convert("RGB")
            with Image.open(path) as src:
                if src.size == cell.size and ImageChops.difference(src.convert("RGB"), cell).getbbox():
                    raise ValueError(f"Source pixels changed: {path}")
                if all(lo == hi for lo, hi in cell.getextrema()):
                    raise ValueError(f"Empty page: {path}")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("xb") as saved:
        saved.write(out)
    return {"overview": str(args.out.resolve()), "months": len(tiles), "title": [args.year, title],
            "size": [4800, 6480], "style": args.style, "colors": [bg, ink, sub]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--year", type=int, required=True)
    subject = parser.add_mutually_exclusive_group(required=True)
    subject.add_argument("--ip", help="IP name, followed by 可爱日常")
    subject.add_argument("--theme", help="Use this original theme as the complete subtitle")
    parser.add_argument("--style", choices=STYLES, required=True)
    parser.add_argument("--pattern", required=True, help="e.g. outputs/{year}-{month:02d}-calendar.png")
    parser.add_argument("--font-dir", type=Path, default=Path(__file__).resolve().parents[1] / "fonts")
    parser.add_argument("--font", type=Path)
    parser.add_argument("--background")
    parser.add_argument("--year-color")
    parser.add_argument("--title-color")
    parser.add_argument("--out", type=Path, required=True)
    print(json.dumps(compose(parser.parse_args()), ensure_ascii=False))
