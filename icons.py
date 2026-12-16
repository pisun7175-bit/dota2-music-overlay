# -*- coding: utf-8 -*-
"""
Генератор сглаженных (4x supersampling) RGBA-иконок для YaMusic Overlay:
- Иконка приложения (.ico / системный трей)
- Кнопки плеера с полной прозрачностью фона (для рендера поверх обоев и тем)
"""
import math
import os
import sys
from PIL import Image, ImageDraw, ImageFilter


def _asset_path(rel):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, rel)


def hex_to_rgba(h, alpha=255):
    if not h:
        return (0, 0, 0, 0)
    h = h.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), alpha)


def _draw_rounded_triangle(draw, pts, radius, fill):
    draw.polygon(pts, fill=fill)
    r = radius
    for x, y in pts:
        draw.ellipse((x - r, y - r, x + r, y + r), fill=fill)
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        draw.line((x1, y1, x2, y2), fill=fill, width=int(round(r * 2)))


def _with_shadow(fg_img, enabled=False):
    if not enabled:
        return fg_img
    w, h = fg_img.size
    alpha = fg_img.getchannel("A")
    sh = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    black = Image.new("RGBA", (w, h), (0, 0, 0, 175))
    sh.paste(black, (0, 1), alpha)
    sh = sh.filter(ImageFilter.GaussianBlur(radius=1.1))
    return Image.alpha_composite(sh, fg_img)


def make_app_icon(size=256, accent="#ffcc00"):
    custom_p = _asset_path(os.path.join("assets", "app_icon.jpg"))
    if os.path.isfile(custom_p):
        try:
            im = Image.open(custom_p).convert("RGB")
            w, h = im.size
            side = min(w, h)
            x0 = (w - side) // 2
            y0 = (h - side) // 2
            im = im.crop((x0, y0, x0 + side, y0 + side)).resize((size, size), Image.LANCZOS).convert("RGBA")
            # Сглаженная скруглённая маска (4x supersampling)
            ss = 4 if size <= 128 else 2
            S = size * ss
            mask = Image.new("L", (S, S), 0)
            rad = int(S * 0.18)
            ImageDraw.Draw(mask).rounded_rectangle((0, 0, S - 1, S - 1), radius=rad, fill=255)
            im.putalpha(mask.resize((size, size), Image.LANCZOS))
            return im
        except Exception:
            pass

    ss = 4 if size <= 128 else 2
    S = size * ss
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    pad = int(S * 0.04)
    rad = int(S * 0.24)
    d.rounded_rectangle((pad, pad, S - 1 - pad, S - 1 - pad), radius=rad,
                        fill=(20, 21, 30, 255), outline=(52, 55, 74, 255),
                        width=max(2, int(S * 0.025)))

    c1 = hex_to_rgba(accent)
    c2 = (max(0, c1[0] - 15), max(0, int(c1[1] * 0.62)), max(0, c1[2]), 255)
    disc_pad = int(S * 0.17)
    disc_d = S - 2 * disc_pad
    grad = Image.new("RGBA", (disc_d, disc_d), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grad)
    for y in range(disc_d):
        t = y / max(1, disc_d - 1)
        col = (
            int(c1[0] + (c2[0] - c1[0]) * t),
            int(c1[1] + (c2[1] - c1[1]) * t),
            int(c1[2] + (c2[2] - c1[2]) * t),
            255,
        )
        gd.line((0, y, disc_d, y), fill=col)
    mask = Image.new("L", (disc_d, disc_d), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, disc_d - 1, disc_d - 1), fill=255)
    img.paste(grad, (disc_pad, disc_pad), mask)

    fg = (18, 19, 26, 255)
    cx, cy = S * 0.52, S * 0.50
    r_tri = S * 0.145
    rad_corner = S * 0.032
    pts = [
        (cx - r_tri * 0.65, cy - r_tri * 0.88),
        (cx - r_tri * 0.65, cy + r_tri * 0.88),
        (cx + r_tri * 0.92, cy),
    ]
    _draw_rounded_triangle(d, pts, rad_corner, fg)
    return img.resize((size, size), Image.LANCZOS)


def icon_play_pause(size, playing, fg="#14151e", pill="#ffcc00", bg=None, shadow=False):
    ss = 4
    S = size * ss
    img = Image.new("RGBA", (S, S), hex_to_rgba(bg, 255) if bg else (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    pad = int(S * 0.06)
    d.ellipse((pad, pad, S - 1 - pad, S - 1 - pad), fill=hex_to_rgba(pill))
    fg_c = hex_to_rgba(fg)

    if playing:
        bw = int(S * 0.105)
        bh = int(S * 0.36)
        gap = int(S * 0.075)
        cx, cy = S // 2, S // 2
        r = bw // 2
        d.rounded_rectangle((cx - gap - bw, cy - bh // 2, cx - gap, cy + bh // 2), radius=r, fill=fg_c)
        d.rounded_rectangle((cx + gap, cy - bh // 2, cx + gap + bw, cy + bh // 2), radius=r, fill=fg_c)
    else:
        cx, cy = S * 0.535, S * 0.50
        h = S * 0.175
        w = S * 0.165
        rc = S * 0.036
        pts = [(cx - w * 0.72, cy - h), (cx - w * 0.72, cy + h), (cx + w * 0.95, cy)]
        _draw_rounded_triangle(d, pts, rc, fg_c)

    out = img.resize((size, size), Image.LANCZOS)
    return _with_shadow(out, shadow and bg is None)


def icon_skip(size, direction="next", color="#f2f3f7", bg=None, hover_bg=None, shadow=False):
    ss = 4
    S = size * ss
    img = Image.new("RGBA", (S, S), hex_to_rgba(bg, 255) if bg else (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    if hover_bg:
        pad = int(S * 0.06)
        hb = hex_to_rgba(hover_bg, 200 if bg is None else 255)
        d.ellipse((pad, pad, S - 1 - pad, S - 1 - pad), fill=hb)

    col = hex_to_rgba(color)
    cy = S * 0.50
    th = S * 0.185
    rc = S * 0.036
    bw = S * 0.085
    bh = S * 0.40

    if direction == "next":
        pts = [(S * 0.27, cy - th), (S * 0.27, cy + th), (S * 0.60, cy)]
        _draw_rounded_triangle(d, pts, rc, col)
        bx = S * 0.67
        d.rounded_rectangle((bx, cy - bh / 2, bx + bw, cy + bh / 2), radius=bw / 2, fill=col)
    else:
        pts = [(S * 0.73, cy - th), (S * 0.73, cy + th), (S * 0.40, cy)]
        _draw_rounded_triangle(d, pts, rc, col)
        bx = S * 0.33 - bw
        d.rounded_rectangle((bx, cy - bh / 2, bx + bw, cy + bh / 2), radius=bw / 2, fill=col)

    out = img.resize((size, size), Image.LANCZOS)
    return _with_shadow(out, shadow and bg is None)


def icon_volume(size, level=1.0, muted=False, color="#b8bac9", bg=None, shadow=False):
    ss = 4
    S = size * ss
    img = Image.new("RGBA", (S, S), hex_to_rgba(bg, 255) if bg else (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    col = hex_to_rgba(color)

    d.rounded_rectangle((S * 0.14, S * 0.37, S * 0.32, S * 0.63), radius=S * 0.04, fill=col)
    pts = [(S * 0.26, S * 0.40), (S * 0.48, S * 0.21), (S * 0.48, S * 0.79), (S * 0.26, S * 0.60)]
    _draw_rounded_triangle(d, [pts[0], pts[1], pts[2]], S * 0.03, col)
    _draw_rounded_triangle(d, [pts[0], pts[2], pts[3]], S * 0.03, col)

    lw = max(4, int(S * 0.075))
    if muted or level <= 0.005:
        x1, y1, x2, y2 = S * 0.60, S * 0.37, S * 0.82, S * 0.63
        d.line((x1, y1, x2, y2), fill=col, width=lw)
        d.line((x1, y2, x2, y1), fill=col, width=lw)
    else:
        if level > 0.01:
            r1 = S * 0.16
            d.arc((S * 0.45 - r1, S * 0.5 - r1, S * 0.45 + r1, S * 0.5 + r1),
                  start=-42, end=42, fill=col, width=lw)
        if level >= 0.50:
            r2 = S * 0.31
            d.arc((S * 0.45 - r2, S * 0.5 - r2, S * 0.45 + r2, S * 0.5 + r2),
                  start=-45, end=45, fill=col, width=lw)

    out = img.resize((size, size), Image.LANCZOS)
    return _with_shadow(out, shadow and bg is None)


def icon_heart(size, liked=False, color="#d8dce8", liked_color="#ff4769", bg=None, shadow=False):
    """Сглаженная иконка сердечка (контурная или закрашенная при лайке)."""
    ss = 4
    S = size * ss
    base_bg = hex_to_rgba(bg, 255) if bg else (0, 0, 0, 0)
    img = Image.new("RGBA", (S, S), base_bg)
    d = ImageDraw.Draw(img)
    col = hex_to_rgba(liked_color if liked else color)

    # Строим гладкий контур сердца параметрически
    pts = []
    cx, cy = S * 0.50, S * 0.47
    scale = S * 0.0235
    for i in range(90):
        t = (2 * math.pi * i) / 90
        x = 16 * (math.sin(t) ** 3)
        y = -(13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t))
        pts.append((cx + x * scale, cy + y * scale))

    if liked:
        d.polygon(pts, fill=col)
    else:
        lw = max(4, int(S * 0.085))
        for i in range(len(pts)):
            d.line((pts[i], pts[(i + 1) % len(pts)]), fill=col, width=lw)
            r = lw / 2
            px, py = pts[i]
            d.ellipse((px - r, py - r, px + r, py + r), fill=col)

    out = img.resize((size, size), Image.LANCZOS)
    return _with_shadow(out, shadow and bg is None)


def icon_gear(size, color="#8b8ea3", bg=None, shadow=False):
    ss = 4
    S = size * ss
    base_bg = hex_to_rgba(bg, 255) if bg else (0, 0, 0, 0)
    img = Image.new("RGBA", (S, S), base_bg)
    d = ImageDraw.Draw(img)
    col = hex_to_rgba(color)

    cx = cy = S / 2
    teeth = 6
    tw = S * 0.14
    r_out = S * 0.40
    for i in range(teeth):
        ang = i * (2 * math.pi / teeth)
        tx = cx + math.cos(ang) * (r_out * 0.78)
        ty = cy + math.sin(ang) * (r_out * 0.78)
        d.ellipse((tx - tw, ty - tw, tx + tw, ty + tw), fill=col)

    r_body = S * 0.31
    d.ellipse((cx - r_body, cy - r_body, cx + r_body, cy + r_body), fill=col)
    r_hole = S * 0.14
    d.ellipse((cx - r_hole, cy - r_hole, cx + r_hole, cy + r_hole), fill=base_bg)

    out = img.resize((size, size), Image.LANCZOS)
    return _with_shadow(out, shadow and bg is None)


def icon_clock(size, color="#b8bac9", bg=None, shadow=False):
    """Сглаженная иконка часов (4x supersampling) для реального времени в плеере."""
    ss = 4
    S = size * ss
    base_bg = hex_to_rgba(bg, 255) if bg else (0, 0, 0, 0)
    img = Image.new("RGBA", (S, S), base_bg)
    d = ImageDraw.Draw(img)
    col = hex_to_rgba(color)

    pad = max(2, int(S * 0.08))
    lw = max(3, int(S * 0.095))
    d.ellipse((pad, pad, S - 1 - pad, S - 1 - pad), outline=col, width=lw)

    cx = cy = (S - 1) / 2.0
    # Минутная стрелка (вверх на 12) и часовая (вправо-вниз на ~4)
    hy_top = cy - S * 0.24
    hx_side = cx + S * 0.19
    hy_side = cy + S * 0.10
    r = lw / 2.0
    d.line((cx, cy, cx, hy_top), fill=col, width=lw)
    d.line((cx, cy, hx_side, hy_side), fill=col, width=lw)
    for px, py in ((cx, cy), (cx, hy_top), (hx_side, hy_side)):
        d.ellipse((px - r, py - r, px + r, py + r), fill=col)

    out = img.resize((size, size), Image.LANCZOS)
    return _with_shadow(out, shadow and bg is None)



