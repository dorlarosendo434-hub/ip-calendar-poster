"""Render a text-free, transparent vector scene and a verified calendar as one print."""
from __future__ import annotations

import argparse
import calendar
from io import BytesIO
import json
import re
from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np
from PIL import Image, ImageChops, ImageColor, ImageDraw, ImageFont
from fontTools.ttLib import TTFont
from resvg_py import svg_to_bytes

from render_calendar_card import PRESET_FONT_FILES, save_verified_png, validate_data

WIDTH, HEIGHT, SPLIT = 3072, 4096, 2116
INK, GOLD, OCHRE = "#221F1C", "#F5BC40", "#B77916"
BACKGROUNDS = (
    "#4788b8", "#bf4640", "#4a947f", "#4a86a3", "#597ead", "#348a86",
    "#367eb5", "#c85847", "#484f89", "#ae503a", "#496c64", "#3a6191",
)
MONTHS = "January February March April May June July August September October November December".split()


def read_month(data):
    year, month, name, labels, kinds = validate_data(data)
    if not 1000 <= year <= 9999 or name != MONTHS[month - 1]:
        raise ValueError("Check the four-digit year and English month name")
    if not kinds.keys() <= labels.keys() or set(kinds.values()) - {"lunar", "festival", "solar_term"}:
        raise ValueError("Invalid day or kind in kinds")
    if any(len(text.splitlines()) != 1 or text != text.strip() for text in data["labels"].values()):
        raise ValueError("Remove newlines or surrounding spaces in labels")
    flags = {}
    if "days" in data:
        for row in data["days"]:
            day = row["day"]
            if type(day) is not int or day not in labels or day in flags or row.get("label") != labels[day]:
                raise ValueError(f"Unexpected day or inconsistent label on {day}")
            if row.get("weekday") != calendar.weekday(year, month, day):
                raise ValueError(f"Wrong Monday-first weekday on {day}")
            flags[day] = row.get("flag", "")
            if flags[day] not in {"", "休", "班"}:
                raise ValueError(f"Invalid schedule flag on {day}")
        if flags.keys() != labels.keys():
            raise ValueError("When provided, days must cover the full month")
    return year, month, name, labels, kinds, flags


def vector_layer(path):
    # Only our static drawing vocabulary. No scripts, external resources or font fallback.
    source = path.read_text(encoding="utf-8-sig")
    if re.search(r"<!\s*(DOCTYPE|ENTITY)", source, re.I):
        raise ValueError("Use plain inline SVG without DTDs or entities")
    root = ET.fromstring(source)
    if root.get("viewBox", "").split() != ["0", "0", "900", "620"]:
        raise ValueError("Expected viewBox='0 0 900 620'")
    shapes = {"svg", "g", "defs", "path", "use", "circle", "ellipse", "rect", "line", "polyline", "polygon"}
    for el in root.iter():
        if el.tag.split("}")[-1] not in shapes:
            raise ValueError(f"Unsupported element {el.tag}. Supply a text-free illustration")
        for key, val in el.attrib.items():
            attr = key.split("}")[-1].lower()
            if attr.startswith("on") or attr == "style" or "url(" in val.lower() or (
                attr == "href" and not val.startswith("#")
            ):
                raise ValueError("Use static presentation attributes and local fragment references")
    root.set("width", str(WIDTH))
    root.set("height", str(SPLIT))
    png = svg_to_bytes(svg_string=ET.tostring(root, encoding="unicode"), skip_system_fonts=True)
    layer = Image.open(BytesIO(png)).convert("RGBA")
    if layer.size != (WIDTH, SPLIT) or layer.getchannel("A").getbbox() is None:
        raise ValueError("SVG must contain visible artwork")
    return layer


def grain(rng, height, step):
    values = rng.standard_normal((height // step, WIDTH // step), dtype=np.float32)
    return np.asarray(Image.fromarray(values).resize((WIDTH, height), Image.Resampling.BICUBIC))


def printed(art, rng):
    def field(step):
        return grain(rng, SPLIT, step)

    def offsets():
        return np.rint(1.2 * field(14) + 1.4 * field(3) + .48 * field(1)).astype(np.int32)

    # Disturb the ink edge, then tint the substrate. Keep cream highlights clean.
    x = (np.arange(WIDTH, dtype=np.int32) + offsets()).clip(0, WIDTH - 1)
    y = (np.arange(SPLIT, dtype=np.int32)[:, None] + offsets()).clip(0, SPLIT - 1)
    rgb = np.asarray(art)[y, x].astype(np.float32)
    noise = 7 * field(1) + 5.5 * field(3) + 3.5 * field(7) + 2 * field(30) + 2 * field(122)
    noise *= np.where(rgb[:, :, 0] > 221, .65, 1)
    noise -= np.maximum(field(4) - 2, 0) * 65
    noise += np.maximum(field(3) - 2, 0) * 35
    rgb += noise[:, :, None]
    return Image.fromarray(rgb.clip(0, 255).astype(np.uint8))


def paper(rng):
    h = HEIGHT - SPLIT
    noise = sum(scale * grain(rng, h, step) for step, scale in
                [(1, 1.35), (3, 1.6), (7, 1.5), (21, 1), (60, .65)])
    noise -= np.maximum(0, grain(rng, h, 4) - 2.48) * 20
    rgb = noise[:, :, None] + np.float32([252, 251, 247])
    return Image.fromarray(rgb.clip(0, 255).astype(np.uint8))


class Lettering:
    """Position by the visible ink bounds, including stroke, rather than the font baseline."""
    def __init__(self, directory):
        self.files = [directory / PRESET_FONT_FILES[key] for key in ("font_title", "font_cn")]
        self.glyphs = []
        for file in self.files:
            with TTFont(file) as face:
                self.glyphs.append(set(face.getBestCmap()))
        self.fonts = {}

    def mask(self, text, size, stroke=0, sans=False):
        if not text.strip() or "\n" in text or "\r" in text or len(text.splitlines()) != 1 or any(
            ord(c) not in self.glyphs[sans] for c in text
        ):
            raise ValueError(f"Missing glyph or invalid single line: {text!r}")
        key = (size, sans)
        if key not in self.fonts:
            self.fonts[key] = ImageFont.truetype(str(self.files[sans]), size)
        font = self.fonts[key]
        x, y, r, b = font.getbbox(text, stroke_width=stroke)
        mask = Image.new("L", (r - x, b - y))
        ImageDraw.Draw(mask).text((-x, -y), text, font=font, fill=255, stroke_width=stroke)
        if mask.getbbox() is None:
            raise ValueError(f"No visible glyphs for {text}")
        return mask.crop(mask.getbbox())


def place(page, mask, cx, cy, color, bounds, avoid=None):
    left, top = round(cx - mask.width / 2), round(cy - mask.height / 2)
    box = left, top, left + mask.width, top + mask.height
    x0, y0, x1, y1 = bounds
    if left < x0 or top < y0 or box[2] > x1 or box[3] > y1:
        raise ValueError(f"Text outside safe area {bounds}: {box}")
    if avoid is not None and ImageChops.multiply(avoid.crop(box), mask).getbbox():
        raise ValueError(f"Illustration touches headline or caption at {box}. Move artwork or shorten text")
    page.paste(ImageColor.getrgb(color), box, mask)
    return box


def illustration(args, year, month, letters, rng):
    layer = vector_layer(args.svg)
    background = args.background or BACKGROUNDS[month - 1]
    def luminance(color):
        r, g, b = ImageColor.getrgb(color)
        return .2126*r + .7152*g + .0722*b
    if abs(luminance(background) - luminance(args.ink)) < 65:
        raise ValueError("Increase contrast between lettering and paper")
    art = Image.new("RGB", layer.size, background)
    art.paste(layer, mask=layer.getchannel("A"))
    avoid = layer.getchannel("A")
    # The oversized year shares the print texture. Fine captions need crisp edges.
    year_mask = letters.mask(str(year), 285, 13)
    place(art, year_mask, 105 + year_mask.width / 2, 220, args.ink, (52, 34, 985, 366), avoid)
    art = printed(art, rng)
    for i, line in enumerate(args.line or []):
        mask = letters.mask(line, 74, 1)
        place(art, mask, 106 + 32*i + mask.width/2, 440 + 104*i, args.ink,
              (80, 392 + 104*i, 1000, 490 + 104*i), avoid)
    if args.caption:
        place(art, letters.mask(args.caption, 69), WIDTH/2, 1990, args.ink,
              (140, 1925, WIDTH-140, 2060), avoid)
    return art

def calendar_panel(page, letters, values):
    year, month, name, labels, kinds, flags = values
    title = SPLIT + 222
    place(page, letters.mask(f"{month}月", 247, 11), 529 if month < 10 else 572,
          title, GOLD, (146, SPLIT+45, 1130, SPLIT+400))
    place(page, letters.mask(str(year), 128, 6), 2580, title-60,
          GOLD, (2060, SPLIT+60, 3060, title+8))
    place(page, letters.mask(name, 91, 1), 2580, title+77,
          OCHRE, (2060, title+10, 3060, title+165))
    weeks = calendar.Calendar(0).monthdayscalendar(year, month)
    row_h = (HEIGHT - 147 - SPLIT - 606) / len(weeks)
    number_size = min(110, round(row_h * .498))
    label_size = min(49, round(row_h * .235))
    for col, weekday in enumerate("一二三四五六日"):
        x = WIDTH // 2 + (col - 3) * 352
        place(page, letters.mask(weekday, 79, 3), x, SPLIT+531, INK,
              (x-155, SPLIT+470, x+155, SPLIT+600))
        for row, week in enumerate(weeks):
            day = week[col]
            if not day:
                continue
            top = SPLIT + 606 + row * row_h
            cell = x-160, round(top), x+160, round(top+row_h)
            number = letters.mask(str(day), number_size, 2)
            label = letters.mask(labels[day], label_size, 1, sans=True)
            y = round(top + (row_h - label.height - 20) / 2)
            flag = flags.get(day)
            if flag:
                r = round(number_size * .574)
                rest = flag == "休"
                ImageDraw.Draw(page).ellipse((x-r, y-r, x+r, y+r), "#F9CD62" if rest else "#F2B19B")
                tag = letters.mask(flag, 56, 2)
                tag_y = max(y-r+2, cell[1]+tag.height/2+6)
                place(page, tag, x+r+44, tag_y, OCHRE if rest else "#B5563A",
                      (x+r+3, cell[1], cell[2], cell[3]))
            bottom = place(page, number, x, y, INK, cell)[3]
            color = OCHRE if kinds.get(day, "lunar") == "lunar" else "#B96022"
            place(page, label, x, bottom+20+label.height/2, color, cell)
    return len(weeks)


def render(args):
    if args.out.suffix.lower() != ".png" or args.out.resolve() in {args.data.resolve(), args.svg.resolve()}:
        raise ValueError("Choose a separate PNG output path")
    if len(args.line or []) > 2:
        raise ValueError("At most two headline lines")
    values = read_month(json.loads(args.data.read_text(encoding="utf-8-sig")))
    year, month, _, labels, _, flags = values
    letters = Lettering(args.font_dir)
    rng = np.random.default_rng(year * 100 + month)
    page = Image.new("RGB", (WIDTH, HEIGHT))
    page.paste(illustration(args, year, month, letters, rng))
    page.paste(paper(rng), (0, SPLIT))
    rows = calendar_panel(page, letters, values)
    save_verified_png(page, args.out)
    return dict(final_png=str(args.out.resolve()), year=year, month=month, rows=rows,
                days_rendered=len(labels), flags_rendered=sum(bool(f) for f in flags.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("svg", "data", "font-dir", "out"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--line", action="append", help="Short headline. Repeat once for the second line.")
    parser.add_argument("--caption", help="Optional line under the scene")
    parser.add_argument("--background", help="Override the monthly paper color")
    parser.add_argument("--ink", default="#FFE49B", help="Upper lettering color")
    print(json.dumps(render(parser.parse_args()), ensure_ascii=True))
