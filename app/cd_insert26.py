"""Print-ready, artwork-coordinated 120 mm folding jewel-case inserts."""
from io import BytesIO
from pathlib import Path
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import landscape, letter
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib import colors
from PIL import Image, ImageOps, ImageFilter, ImageEnhance
import os
import math


def font(bold=False):
    name = 'InsertBold' if bold else 'InsertFont'
    for path in [Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts' / ('arialbd.ttf' if bold else 'arial.ttf'), Path('/usr/share/fonts/truetype/dejavu') / ('DejaVuSans-Bold.ttf' if bold else 'DejaVuSans.ttf')]:
        if path.is_file():
            if name not in pdfmetrics.getRegisteredFontNames():
                pdfmetrics.registerFont(TTFont(name, str(path)))
            return name
    return 'Helvetica-Bold' if bold else 'Helvetica'


def fitted(c, text, x, y, width, size, face, min_size=4.8):
    text = ' '.join(str(text or '').split())
    while size > min_size and pdfmetrics.stringWidth(text, face, size) > width:
        size = max(min_size, size - .2)
    if pdfmetrics.stringWidth(text, face, size) > width:
        while text and pdfmetrics.stringWidth(text + '…', face, size) > width:
            text = text[:-1]
        text += '…'
    c.setFont(face, size)
    c.drawString(x, y, text)


def artwork(cover):
    """Derive a subdued background and warm/cool accent from the actual cover."""
    default = (223, 188, 120)
    if not cover:
        return None, default
    try:
        with Image.open(cover) as im:
            im = ImageOps.fit(ImageOps.exif_transpose(im).convert('RGB'),
                              (720, 720), method=Image.Resampling.LANCZOS)
        small = im.resize((80, 80)).quantize(colors=18).convert('RGB')
        counts = small.getcolors(6400) or []
        candidates = [(n * (.25 + (max(rgb) - min(rgb)) / 255), rgb)
                      for n, rgb in counts if 38 < sum(rgb) / 3 < 220 and max(rgb) - min(rgb) > 28]
        color = max(candidates, default=(0, default))[1]
        # Keep accent legible against the deliberately dark artwork treatment.
        accent = tuple(round(v * .55 + 255 * .45) for v in color)
        blur = im.filter(ImageFilter.GaussianBlur(22))
        blur = ImageEnhance.Color(blur).enhance(.75)
        bg = Image.blend(blur, Image.new('RGB', blur.size, (12, 15, 22)), .87)
        return bg, accent
    except Exception:
        return None, default


def clock(t):
    n = max(0, int(float(t or 0) + .5))
    return f'{n // 60}:{n % 60:02d}'


def make_insert(mix, tracks, cover=None):
    out = BytesIO()
    w, h = landscape(letter)
    c = canvas.Canvas(out, pagesize=(w, h))
    c.setTitle('AVALONian CD case insert')
    face = font()
    bold = font(True)
    side = 120 * mm
    x = (w - 2 * side) / 2
    y = (h - side) / 2
    rx = x + side
    bg, accent = artwork(cover)
    ac = colors.Color(*(v / 255 for v in accent))
    light = colors.HexColor('#FCFAF4')
    muted = colors.HexColor('#CED0D6')
    c.setFillColor(colors.HexColor('#101319'))
    c.rect(x, y, side, side, fill=1, stroke=0)
    if cover:
        img = ImageReader(str(cover))
        iw, ih = img.getSize()
        scale = max(side / iw, side / ih)
        c.saveState()
        p = c.beginPath()
        p.rect(x, y, side, side)
        c.clipPath(p, stroke=0, fill=0)
        c.drawImage(img, x + (side - iw * scale) / 2, y + (side - ih * scale) /
                    2, iw * scale, ih * scale, mask='auto')
        c.restoreState()
    else:
        c.setFillColor(ac)
        fitted(c, mix.get('title', 'AVALONian'), x + 9 * mm, y + 65 * mm, 102 * mm, 23, bold)
        fitted(c, mix.get('subtitle', ''), x + 9 * mm, y + 52 * mm, 102 * mm, 15, face)
        fitted(c, 'MX ' + str(mix.get('number', '')), x + 9 * mm, y + 39 * mm, 102 * mm, 12, bold)
    # Back panel uses the cover's own palette, restrained music-media geometry,
    # a serial masthead and editorial two-level track typography.
    c.setFillColor(colors.HexColor('#101319'))
    c.rect(rx, y, side, side, fill=1, stroke=0)
    if bg:
        c.drawImage(ImageReader(bg), rx, y, side, side)
    c.saveState()
    path = c.beginPath()
    path.rect(rx, y, side, side)
    c.clipPath(path, stroke=0, fill=0)
    c.setStrokeColor(colors.Color(*[v / 255 for v in accent], alpha=.11))
    c.setLineWidth(.55)
    for r in range(24, 180, 10):
        c.circle(rx + side + 7 * mm, y + side - 6 * mm, r, fill=0, stroke=1)
    c.restoreState()
    left = rx + 6 * mm
    right = rx + 114 * mm
    top = y + 114 * mm
    c.setFillColor(ac)
    c.rect(left, top - 3.6 * mm, 19 * mm, 5.5 * mm, fill=1, stroke=0)
    c.setFillColor(colors.HexColor('#101319'))
    fitted(c, 'MX ' + str(mix.get('number', '')), left +
           1.6 * mm, top - 2.1 * mm, 16 * mm, 10, bold)
    c.setFillColor(ac)
    fitted(c, str(mix.get('title', 'AVALONian')).upper(),
           left + 22 * mm, top - 2 * mm, 86 * mm, 8, bold)
    c.setFillColor(light)
    fitted(c, mix.get('subtitle', '') or 'Untitled Mix',
           left, top - 11.2 * mm, 108 * mm, 19, bold, 8)
    c.setStrokeColor(ac)
    c.setLineWidth(.8)
    c.line(left, top - 14 * mm, right, top - 14 * mm)
    n = len(tracks)
    cols = 1 if n <= 23 else 2 if n <= 52 else 3
    rows = max(1, math.ceil(n / cols))
    width = 108 * mm / cols
    # Rows use the available height, bounded for short mixes. Dense discs switch
    # to columns rather than clipping the print area.
    first = y + 94 * mm
    bottom = y + 12 * mm
    step = min(19, (first - bottom) / rows)
    size = min(9.2, step * .55)
    artist_size = min(7.1, step * .43)
    two = cols == 1 and step >= 10
    for i, t in enumerate(tracks):
        col, row = divmod(i, rows)
        tx = left + col * width
        ty = first - row * step
        tw = width - 2 * mm
        c.setFillColor(ac)
        fitted(c, f'{i + 1:02d}', tx, ty, 12, min(8, size), bold)
        c.setFillColor(light)
        duration = clock(t.get('duration')) if t.get('duration') else '—'
        c.setFont(face, min(7, size))
        c.drawRightString(tx + tw, ty, duration)
        name = str(t.get('title', ''))
        artist = str(t.get('artist', '') or '')
        if two:
            fitted(c, name, tx + 17, ty, tw - 42, size, bold, 5.4)
            c.setFillColor(muted)
            fitted(c, artist, tx + 17, ty - artist_size - 1, tw - 42, artist_size, face, 4.8)
        else:
            fitted(c, name + (' · ' + artist if artist else ''), tx +
                   14, ty, tw - 37, min(7.5, max(4.8, size)), face, 4.2)
        if two and row < rows - 1:
            c.setStrokeColor(colors.Color(1, 1, 1, alpha=.12))
            c.setLineWidth(.25)
            c.line(tx + 17, ty - step + 2.6, tx + tw, ty - step + 2.6)
    c.setStrokeColor(ac)
    c.setLineWidth(.55)
    c.line(left, y + 9 * mm, right, y + 9 * mm)
    c.setFillColor(ac)
    duration = sum(float(t.get('duration') or 0) for t in tracks)
    fitted(c, f'{n:02d} TRACKS  /  {clock(duration)}', left, y + 4.5 * mm, 51 * mm, 8, bold)
    c.setFillColor(muted)
    c.setFont(face, 6.2)
    c.drawRightString(right, y + 4.5 * mm, 'COMPACT DISC  ·  DIGITAL AUDIO')
    c.setStrokeColor(colors.HexColor('#777777'))
    c.setLineWidth(.4)
    c.rect(x, y, 2 * side, side, fill=0, stroke=1)
    for xx in (x, rx, x + 2 * side):
        c.line(xx, y - 3 * mm, xx, y - 1 * mm)
        c.line(xx, y + side + 1 * mm, xx, y + side + 3 * mm)
    for yy in (y, y + side):
        c.line(x - 3 * mm, yy, x - 1 * mm, yy)
        c.line(x + 2 * side + 1 * mm, yy, x + 2 * side + 3 * mm, yy)
    c.setFillColor(colors.black)
    c.setFont(face, 9)
    c.drawCentredString(
        w / 2, y - 9 * mm, 'Print landscape at Actual Size / 100%. Cut outer edges; fold at center marks.')
    c.showPage()
    c.save()
    return out.getvalue()
