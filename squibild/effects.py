"""Pure image operations used by the editor (no widgets).

Every function takes and returns QImage objects in ARGB32 premultiplied
format so results can be composited, copied and flattened with full alpha.
"""
from __future__ import annotations

import math
import random
from collections import deque

from PIL import Image, ImageEnhance, ImageFilter, ImageOps
from .qt import QPoint, QPointF, QRect, Qt
from .qt import QColor, QImage, QPainter, QPainterPath, QPolygonF

FMT = QImage.Format.Format_ARGB32_Premultiplied


def to_argb(img: QImage) -> QImage:
    if img.format() == FMT:
        return img
    return img.convertToFormat(FMT)


def new_image(w: int, h: int, fill: QColor | None = None) -> QImage:
    img = QImage(max(1, int(w)), max(1, int(h)), FMT)
    img.fill(fill if fill is not None else QColor(0, 0, 0, 0))
    return img


def qimage_to_pil(img: QImage) -> Image.Image:
    """Convert QImage to an un-premultiplied RGBA Pillow Image."""
    rgba = img.convertToFormat(QImage.Format.Format_RGBA8888)
    w, h = rgba.width(), rgba.height()
    ptr = rgba.constBits()
    ptr.setsize(rgba.sizeInBytes())
    return Image.frombytes("RGBA", (w, h), bytes(ptr), "raw", "RGBA", rgba.bytesPerLine(), 1)


def pil_to_qimage(pil_img: Image.Image) -> QImage:
    """Convert a Pillow Image to ARGB32_Premultiplied QImage."""
    rgba = pil_img.convert("RGBA")
    data = rgba.tobytes("raw", "RGBA")
    qimg = QImage(data, rgba.width, rgba.height, rgba.width * 4, QImage.Format.Format_RGBA8888)
    return to_argb(qimg.copy())


# ------------------------------------------------------------------ blur styles
def pixelate(img: QImage, block: int) -> QImage:
    """Mosaic the image using square blocks of *block* pixels."""
    block = max(2, int(block))
    w, h = img.width(), img.height()
    small = img.scaled(max(1, w // block), max(1, h // block),
                       Qt.AspectRatioMode.IgnoreAspectRatio,
                       Qt.TransformationMode.SmoothTransformation)
    return to_argb(small.scaled(w, h, Qt.AspectRatioMode.IgnoreAspectRatio,
                                Qt.TransformationMode.FastTransformation))


def gaussian_blur(img: QImage, radius: int) -> QImage:
    """True Gaussian blur via Pillow, preserving alpha."""
    radius = max(1, int(radius))
    pil = qimage_to_pil(img)
    return pil_to_qimage(pil.filter(ImageFilter.GaussianBlur(radius=radius * 0.6)))


def box_blur(img: QImage, radius: int) -> QImage:
    """Box blur via Pillow, preserving alpha."""
    radius = max(1, int(radius))
    pil = qimage_to_pil(img)
    return pil_to_qimage(pil.filter(ImageFilter.BoxBlur(radius=max(1, int(radius * 0.5)))))


def blur(img: QImage, radius: int) -> QImage:
    """Backwards-compatible alias for Gaussian blur."""
    return gaussian_blur(img, radius)


# ------------------------------------------------------------------ canvas / flood fill
def expand_canvas(img: QImage, rect: QRect, fill: QColor | None = None) -> QImage:
    """Return a new image covering *rect* (in the old image's coordinates).

    Default fill for newly exposed area is transparent (0, 0, 0, 0).
    """
    out = new_image(rect.width(), rect.height(), fill if fill is not None else QColor(0, 0, 0, 0))
    p = QPainter(out)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
    p.drawImage(QPoint(-rect.left(), -rect.top()), img)
    p.end()
    return out


def anchored_rect(w: int, h: int, new_w: int, new_h: int, anchor: tuple[float, float]) -> QRect:
    """Rect (in old coordinates) for resizing a w x h canvas to new_w x new_h."""
    ax, ay = anchor
    left = int(round((w - new_w) * ax))
    top = int(round((h - new_h) * ay))
    return QRect(left, top, int(new_w), int(new_h))


def content_bbox(img: QImage) -> QRect | None:
    """Return the tight QRect bounding all non-transparent pixels, or None if fully transparent."""
    pil = qimage_to_pil(img)
    bb = pil.getbbox()
    if bb is None:
        return None
    left, top, right, bottom = bb
    return QRect(left, top, max(1, right - left), max(1, bottom - top))


def flood_fill(img: QImage, x: int, y: int, fill_color: QColor, tolerance: int = 24) -> QImage:
    """RGBA scanline flood-fill that works on both colored and transparent regions."""
    w, h = img.width(), img.height()
    if not (0 <= x < w and 0 <= y < h):
        return to_argb(img.copy())
    pil = qimage_to_pil(img)
    buf = bytearray(pil.tobytes("raw", "RGBA"))
    stride = w * 4
    idx0 = y * stride + x * 4
    tr, tg, tb, ta = buf[idx0], buf[idx0 + 1], buf[idx0 + 2], buf[idx0 + 3]
    c = QColor(fill_color)
    fr, fg, fb, fa = c.red(), c.green(), c.blue(), c.alpha()

    if ta == 0 and fa == 0:
        return to_argb(img.copy())
    if ta > 0 and tr == fr and tg == fg and tb == fb and ta == fa:
        return to_argb(img.copy())

    tol = max(0, int(tolerance))
    target_transparent = (ta <= tol)
    visited = bytearray(w * h)

    def matches(px: int, py: int) -> bool:
        i = py * stride + px * 4
        a = buf[i + 3]
        if target_transparent:
            return a <= tol
        if a <= tol:
            return False
        return (abs(buf[i] - tr) <= tol and abs(buf[i + 1] - tg) <= tol and
                abs(buf[i + 2] - tb) <= tol and abs(a - ta) <= tol)

    if not matches(x, y):
        return to_argb(img.copy())

    stack = deque([(x, y)])
    while stack:
        sx, sy = stack.pop()
        if visited[sy * w + sx] or not matches(sx, sy):
            continue
        lx = sx
        while lx > 0 and not visited[sy * w + (lx - 1)] and matches(lx - 1, sy):
            lx -= 1
        rx = sx
        while rx + 1 < w and not visited[sy * w + (rx + 1)] and matches(rx + 1, sy):
            rx += 1
        row_off = sy * stride
        v_off = sy * w
        for cx in range(lx, rx + 1):
            visited[v_off + cx] = 1
            ci = row_off + cx * 4
            buf[ci] = fr
            buf[ci + 1] = fg
            buf[ci + 2] = fb
            buf[ci + 3] = fa
        for ny in (sy - 1, sy + 1):
            if 0 <= ny < h:
                in_span = False
                for cx in range(lx, rx + 1):
                    if not visited[ny * w + cx] and matches(cx, ny):
                        if not in_span:
                            stack.append((cx, ny))
                            in_span = True
                    else:
                        in_span = False

    out_pil = Image.frombytes("RGBA", (w, h), bytes(buf))
    return pil_to_qimage(out_pil)


# ------------------------------------------------------------------ Cut Out
CUTOUT_EDGES = ("smooth", "blurred", "sawtooth", "wave", "torn")


def _seam_profile(length: int, edge_style: str, amp: int = 8, seed: int = 19) -> list[float]:
    """Return an offset in [-amp, +amp] for each pixel along the cut seam."""
    if edge_style == "sawtooth":
        period = max(12, amp * 2)
        out = []
        for i in range(length):
            t = (i % period) / period
            val = (4 * t - 1) if t < 0.5 else (3 - 4 * t)
            out.append(val * amp)
        return out
    if edge_style == "wave":
        period = max(24, amp * 4)
        return [math.sin(2 * math.pi * i / period) * amp for i in range(length)]
    if edge_style == "torn":
        rnd = random.Random(seed)
        step = max(5, amp)
        knots = [(0, rnd.uniform(-amp, amp))]
        x = step
        while x < length:
            knots.append((x, rnd.uniform(-amp, amp)))
            x += rnd.randint(max(3, step // 2), max(6, int(step * 1.4)))
        knots.append((length, rnd.uniform(-amp, amp)))
        out = []
        ki = 0
        for i in range(length):
            while ki + 1 < len(knots) - 1 and knots[ki + 1][0] <= i:
                ki += 1
            x0, y0 = knots[ki]
            x1, y1 = knots[ki + 1]
            t = (i - x0) / max(1, x1 - x0)
            out.append(y0 + (y1 - y0) * t)
        return out
    return [0.0] * length


def _blur_gap_edges(out: QImage, horizontal: bool, edge_a: int, edge_b: int,
                   size_a: int, size_b: int) -> None:
    """Blurred Edges + gap: soften each straight cut edge facing the transparent gap.

    *edge_a* is where the first piece ends (gap starts) and *edge_b* where the second
    piece begins (gap ends), along the cut axis. Each side is blurred on its own so the
    gap stays transparent in the middle.
    """
    span = out.width() if horizontal else out.height()
    for edge, avail, before in ((edge_a, size_a, True), (edge_b, size_b, False)):
        band = min(14, avail, max(2, (edge_b - edge_a) // 2 + 2))
        if band < 2:
            continue
        if before:
            lo = edge - band
        else:
            lo = edge - band // 2
        if horizontal:
            strip = out.copy(0, lo, span, band + band // 2) if not before else out.copy(0, lo, span, band * 2)
        else:
            strip = out.copy(lo, 0, band + band // 2, span) if not before else out.copy(lo, 0, band * 2, span)
        # Include transparent gap pixels so the blur feathers the edge into the gap.
        blurred = gaussian_blur(strip, max(3, band // 2))
        p2 = QPainter(out)
        if horizontal:
            p2.drawImage(0, lo, blurred)
        else:
            p2.drawImage(lo, 0, blurred)
        p2.end()


def cut_out(img: QImage, orientation: str, pos1: int, pos2: int,
            edge_style: str = "smooth", gap: bool = False, gap_px: int = 12) -> QImage:
    """Remove the slice between pos1 and pos2 across the entire image and stitch.

    orientation: 'horizontal' (cuts across full width, removing rows pos1..pos2)
                 'vertical'   (cuts across full height, removing cols pos1..pos2)
    edge_style:  'smooth' | 'blurred' | 'sawtooth' | 'wave' | 'torn'
    gap:         when True, leaves a transparent gap of *gap_px* between the two pieces.
                 Both edges of the gap follow *edge_style* (the second edge is the same
                 profile shifted by the gap width, so the gap keeps a constant width).
    """
    img = to_argb(img)
    w, h = img.width(), img.height()
    c1, c2 = sorted((int(pos1), int(pos2)))
    gp = max(1, int(gap_px)) if gap else 0
    horizontal = orientation == "horizontal"
    if horizontal:
        c1 = max(0, min(h - 1, c1))
        c2 = max(c1 + 1, min(h, c2))
        if c1 == 0 and c2 >= h:
            return new_image(w, 1)
        part_a = img.copy(0, 0, w, c1) if c1 > 0 else None
        part_b = img.copy(0, c2, w, h - c2) if c2 < h else None
    else:
        c1 = max(0, min(w - 1, c1))
        c2 = max(c1 + 1, min(w, c2))
        if c1 == 0 and c2 >= w:
            return new_image(1, h)
        part_a = img.copy(0, 0, c1, h) if c1 > 0 else None
        part_b = img.copy(c2, 0, w - c2, h) if c2 < w else None
    eff_gap = gp if (part_a is not None and part_b is not None) else 0
    if horizontal:
        new_h = max(1, h - (c2 - c1) + eff_gap)
        out = new_image(w, new_h)
        new_len = new_h
        along = w
    else:
        new_w = max(1, w - (c2 - c1) + eff_gap)
        out = new_image(new_w, h)
        new_len = new_w
        along = h

    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    styled = edge_style in ("sawtooth", "wave", "torn")
    if not styled or part_a is None or part_b is None:
        if part_a is not None:
            p.drawImage(0, 0, part_a)
        if part_b is not None:
            if horizontal:
                p.drawImage(0, c1 + eff_gap, part_b)
            else:
                p.drawImage(c1 + eff_gap, 0, part_b)
        p.end()
        if edge_style == "blurred" and part_a is not None and part_b is not None:
            if eff_gap == 0:
                band = min(14, c1, new_len - c1)
                if band >= 2:
                    if horizontal:
                        strip = out.copy(0, c1 - band, w, band * 2)
                    else:
                        strip = out.copy(c1 - band, 0, band * 2, h)
                    blurred = gaussian_blur(strip, max(3, band // 2))
                    p2 = QPainter(out)
                    if horizontal:
                        p2.drawImage(0, c1 - band, blurred)
                    else:
                        p2.drawImage(c1 - band, 0, blurred)
                    p2.end()
            else:
                size_b = new_len - (c1 + eff_gap)
                _blur_gap_edges(out, horizontal, c1, c1 + eff_gap, c1, size_b)
        return out

    # Styled jagged/wave/torn seam. With a gap, the far piece's edge is the same
    # profile shifted by eff_gap so both sides of the gap mirror each other.
    piece_b = new_len - c1 - eff_gap
    amp = min(8, max(3, min(c1, piece_b) // 2))
    prof = _seam_profile(along + 1, edge_style, amp=amp)
    seam_b = c1 + eff_gap  # position of the second piece's cut edge

    path_a = QPainterPath()
    path_b = QPainterPath()
    if horizontal:
        path_a.moveTo(0, 0)
        path_a.lineTo(w, 0)
        for x in range(w, -1, -1):
            path_a.lineTo(x, c1 + prof[x])
        path_a.closeSubpath()

        path_b.moveTo(0, new_h)
        for x in range(0, w + 1):
            path_b.lineTo(x, seam_b + prof[x])
        path_b.lineTo(w, new_h)
        path_b.closeSubpath()
    else:
        path_a.moveTo(0, 0)
        for y in range(0, h + 1):
            path_a.lineTo(c1 + prof[y], y)
        path_a.lineTo(0, h)
        path_a.closeSubpath()

        path_b.moveTo(new_w, 0)
        path_b.lineTo(new_w, h)
        for y in range(h, -1, -1):
            path_b.lineTo(seam_b + prof[y], y)
        path_b.closeSubpath()

    # Draw part B shifted so its cut edge lands on seam_b, clipped to path_b.
    shift = seam_b - c2
    p.save()
    p.setClipPath(path_b)
    if horizontal:
        src_y = max(0, c2 - amp)
        p.drawImage(0, src_y + shift, img.copy(0, src_y, w, h - src_y))
    else:
        src_x = max(0, c2 - amp)
        p.drawImage(src_x + shift, 0, img.copy(src_x, 0, w - src_x, h))
    p.restore()

    # Draw part A clipped to path_a
    p.save()
    p.setClipPath(path_a)
    if horizontal:
        p.drawImage(0, 0, img.copy(0, 0, w, min(h, c1 + amp + 1)))
    else:
        p.drawImage(0, 0, img.copy(0, 0, min(w, c1 + amp + 1), h))
    p.restore()

    # Subtle seam line / shadow so the styled cut edge is crisp and legible
    pen_alpha = 120 if edge_style == "torn" else 90
    for seam_at in ((c1, seam_b) if eff_gap > 0 else (c1,)):
        seam = QPainterPath()
        if horizontal:
            seam.moveTo(0, seam_at + prof[0])
            for x in range(1, w + 1):
                seam.lineTo(x, seam_at + prof[x])
        else:
            seam.moveTo(seam_at + prof[0], 0)
            for y in range(1, h + 1):
                seam.lineTo(seam_at + prof[y], y)
        p.setPen(QColor(0, 0, 0, pen_alpha))
        p.drawPath(seam)
    p.end()
    return out


# ------------------------------------------------------------------ structural effects
def _silhouette(img: QImage, color: QColor) -> QImage:
    sil = to_argb(QImage(img).copy())
    p = QPainter(sil)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    p.fillRect(sil.rect(), color)
    p.end()
    return sil


def drop_shadow(img: QImage, offset: int = 8, radius: int = 10,
                color: QColor | None = None) -> tuple[QImage, QPoint]:
    """Add a soft drop shadow. Returns (new image, shift of the original)."""
    color = color or QColor(0, 0, 0, 150)
    pad = max(2, radius * 2)
    w = img.width() + pad * 2 + abs(offset)
    h = img.height() + pad * 2 + abs(offset)
    layer = new_image(w, h)
    p = QPainter(layer)
    p.drawImage(QPoint(pad + offset, pad + offset), _silhouette(img, color))
    p.end()
    layer = gaussian_blur(layer, radius)
    p = QPainter(layer)
    p.drawImage(QPoint(pad, pad), img)
    p.end()
    return layer, QPoint(pad, pad)


def border(img: QImage, width: int = 6, color: QColor | None = None) -> tuple[QImage, QPoint]:
    """Surround the image with a solid border of *width* pixels."""
    width = max(1, int(width))
    color = color or QColor("#202124")
    out = new_image(img.width() + 2 * width, img.height() + 2 * width, color)
    p = QPainter(out)
    p.drawImage(QPoint(width, width), img)
    p.end()
    return out, QPoint(width, width)


def torn_edge_path(w: int, h: int, depth: int, sides: tuple[str, ...], seed: int) -> QPainterPath:
    rnd = random.Random(seed)
    step = max(6, depth)

    def jag(length):
        pts, x = [], 0.0
        while x < length:
            pts.append((x, rnd.uniform(0.15, 1.0) * depth))
            x += rnd.uniform(step * 0.5, step * 1.2)
        pts.append((length, rnd.uniform(0.15, 1.0) * depth))
        return pts

    poly = QPolygonF()
    if "top" in sides:
        for x, d in jag(w):
            poly.append(QPointF(x, d))
    else:
        poly.append(QPointF(0, 0)); poly.append(QPointF(w, 0))
    if "right" in sides:
        for y, d in jag(h):
            poly.append(QPointF(w - d, y))
    else:
        poly.append(QPointF(w, h))
    if "bottom" in sides:
        for x, d in jag(w):
            poly.append(QPointF(w - x, h - d))
    else:
        poly.append(QPointF(0, h))
    if "left" in sides:
        for y, d in jag(h):
            poly.append(QPointF(d, h - y))
    path = QPainterPath()
    path.addPolygon(poly)
    path.closeSubpath()
    return path


def torn_edge(img: QImage, depth: int = 10, sides: tuple[str, ...] = ("bottom", "right"),
              seed: int = 7, shadow: bool = True) -> tuple[QImage, QPoint]:
    """Cut a ragged 'torn paper' edge on the given sides (transparent outside)."""
    depth = max(3, int(depth))
    path = torn_edge_path(img.width(), img.height(), depth, sides, seed)
    cut = new_image(img.width(), img.height())
    p = QPainter(cut)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setClipPath(path)
    p.drawImage(QPoint(0, 0), img)
    p.end()
    if shadow:
        return drop_shadow(cut, offset=4, radius=5, color=QColor(0, 0, 0, 110))
    return cut, QPoint(0, 0)


# ------------------------------------------------------------------ v2 color / transform effects
def greyscale(img: QImage) -> tuple[QImage, QPoint]:
    pil = qimage_to_pil(img)
    r, g, b, a = pil.split()
    gray = pil.convert("L")
    return pil_to_qimage(Image.merge("RGBA", (gray, gray, gray, a))), QPoint(0, 0)


def invert_colors(img: QImage) -> tuple[QImage, QPoint]:
    pil = qimage_to_pil(img)
    r, g, b, a = pil.split()
    inv = ImageOps.invert(Image.merge("RGB", (r, g, b)))
    ir, ig, ib = inv.split()
    return pil_to_qimage(Image.merge("RGBA", (ir, ig, ib, a))), QPoint(0, 0)


def sharpen(img: QImage, factor: float | None = None, *, percent: int | None = None,
            radius: float = 2.0, threshold: int = 3) -> tuple[QImage, QPoint]:
    """Unsharp Mask sharpening of the RGB channels; the alpha channel is preserved.

    *percent* is the sharpening strength (Unsharp Mask amount, default 150%),
    *radius* the blur radius in pixels (default 2.0) and *threshold* the minimum
    tonal difference that is sharpened (default 3).

    Backward compatibility: the old API was ``sharpen(img, factor=2.0)`` using
    Pillow's ImageEnhance.Sharpness. If *factor* is given (positionally or by
    keyword) and *percent* is not given, it is mapped to
    ``percent = round((factor - 1.0) * 150)`` so the legacy default 2.0 gives
    the new default 150% (factor 1.0 = no change).
    """
    if percent is None:
        pct = 150.0 if factor is None else (float(factor) - 1.0) * 150.0
    else:
        pct = float(percent)
    pct = max(0.0, pct)
    rad = max(0.1, float(radius))
    thr = max(0, int(threshold))
    pil = qimage_to_pil(img)
    r, g, b, a = pil.split()
    rgb = Image.merge("RGB", (r, g, b))
    if pct > 0:
        rgb = rgb.filter(ImageFilter.UnsharpMask(radius=rad, percent=int(round(pct)), threshold=thr))
    sr, sg, sb = rgb.split()
    return pil_to_qimage(Image.merge("RGBA", (sr, sg, sb, a))), QPoint(0, 0)


def rotate_image(img: QImage, angle: float = 90.0) -> tuple[QImage, QPoint]:
    """Rotate clockwise by *angle* degrees, expanding canvas with transparency."""
    pil = qimage_to_pil(img)
    # PIL rotates CCW, so negate angle for clockwise rotation
    rot = pil.rotate(-float(angle), resample=Image.Resampling.BICUBIC, expand=True, fillcolor=(0, 0, 0, 0))
    return pil_to_qimage(rot), QPoint(0, 0)


def set_opacity(img: QImage, opacity: float = 0.5) -> tuple[QImage, QPoint]:
    """Scale the image alpha channel by *opacity* (0.0 to 1.0)."""
    op = max(0.0, min(1.0, float(opacity)))
    pil = qimage_to_pil(img)
    r, g, b, a = pil.split()
    a = a.point(lambda v: int(round(v * op)))
    return pil_to_qimage(Image.merge("RGBA", (r, g, b, a))), QPoint(0, 0)


def color_filter(img: QImage, preset: str = "warm", tint_color: str | None = None,
                 brightness: float = 1.0, contrast: float = 1.0) -> tuple[QImage, QPoint]:
    """Apply a color filter preset while preserving alpha."""
    pil = qimage_to_pil(img)
    r, g, b, a = pil.split()
    rgb = Image.merge("RGB", (r, g, b))
    if preset == "warm":
        # Warm sepia-leaning tone
        rr = r.point(lambda v: min(255, int(v * 1.12 + 12)))
        gg = g.point(lambda v: min(255, int(v * 1.03 + 4)))
        bb = b.point(lambda v: max(0, int(v * 0.84)))
        rgb = Image.merge("RGB", (rr, gg, bb))
    elif preset == "cool":
        rr = r.point(lambda v: max(0, int(v * 0.88)))
        gg = g.point(lambda v: min(255, int(v * 1.02)))
        bb = b.point(lambda v: min(255, int(v * 1.16 + 10)))
        rgb = Image.merge("RGB", (rr, gg, bb))
    elif preset == "vivid":
        rgb = ImageEnhance.Color(rgb).enhance(1.6)
        rgb = ImageEnhance.Contrast(rgb).enhance(1.15)
    elif preset == "vintage":
        rgb = ImageEnhance.Color(rgb).enhance(0.65)
        rr, gg, bb = rgb.split()
        rr = rr.point(lambda v: min(255, int(v * 1.08 + 14)))
        gg = gg.point(lambda v: min(255, int(v * 1.01 + 6)))
        bb = bb.point(lambda v: max(0, int(v * 0.85 + 10)))
        rgb = Image.merge("RGB", (rr, gg, bb))
    elif preset == "tint" and tint_color:
        c = QColor(tint_color)
        overlay = Image.new("RGB", rgb.size, (c.red(), c.green(), c.blue()))
        rgb = Image.blend(rgb, overlay, 0.35)
    elif preset == "brightness_contrast":
        rgb = ImageEnhance.Brightness(rgb).enhance(brightness)
        rgb = ImageEnhance.Contrast(rgb).enhance(contrast)
    nr, ng, nb = rgb.split()
    return pil_to_qimage(Image.merge("RGBA", (nr, ng, nb, a))), QPoint(0, 0)


def flip_horizontal(img: QImage) -> tuple[QImage, QPoint]:
    """#4: Mirror the image horizontally (left-right), preserving alpha."""
    pil = qimage_to_pil(img)
    return pil_to_qimage(pil.transpose(Image.Transpose.FLIP_LEFT_RIGHT)), QPoint(0, 0)


def flip_vertical(img: QImage) -> tuple[QImage, QPoint]:
    """#4: Flip the image vertically (top-bottom), preserving alpha."""
    pil = qimage_to_pil(img)
    return pil_to_qimage(pil.transpose(Image.Transpose.FLIP_TOP_BOTTOM)), QPoint(0, 0)


def clarity(img: QImage, amount: int = 0, radius: float = 2.0) -> tuple[QImage, QPoint]:
    """#17/#18: Two-way Clarity effect (-100 soften/blur .. 0 unchanged .. +100 strong sharpen)."""
    amt = max(-100, min(100, int(amount)))
    if amt == 0:
        return to_argb(QImage(img).copy()), QPoint(0, 0)
    pil = qimage_to_pil(img)
    r, g, b, a = pil.split()
    rgb = Image.merge("RGB", (r, g, b))
    if amt < 0:
        # Soften / blur up to radius ~10px
        blur_r = (abs(amt) / 100.0) * max(4.0, float(radius) * 4.5)
        rgb = rgb.filter(ImageFilter.GaussianBlur(radius=blur_r))
    else:
        # Strong Unsharp Mask up to 800% at +100
        pct = int(round((amt / 100.0) * 800.0))
        rad = max(0.5, float(radius))
        rgb = rgb.filter(ImageFilter.UnsharpMask(radius=rad, percent=pct, threshold=2))
    sr, sg, sb = rgb.split()
    return pil_to_qimage(Image.merge("RGBA", (sr, sg, sb, a))), QPoint(0, 0)


def brightness(img: QImage, amount: int = 0) -> tuple[QImage, QPoint]:
    """#16: Two-way Brightness (-100 darker .. 0 unchanged .. +100 brighter), preserving alpha."""
    amt = max(-100, min(100, int(amount)))
    if amt == 0:
        return to_argb(QImage(img).copy()), QPoint(0, 0)
    factor = (1.0 + amt / 105.0) if amt < 0 else (1.0 + amt / 66.0)
    factor = max(0.05, min(2.5, factor))
    pil = qimage_to_pil(img)
    r, g, b, a = pil.split()
    rgb = ImageEnhance.Brightness(Image.merge("RGB", (r, g, b))).enhance(factor)
    nr, ng, nb = rgb.split()
    return pil_to_qimage(Image.merge("RGBA", (nr, ng, nb, a))), QPoint(0, 0)


def contrast(img: QImage, amount: int = 0) -> tuple[QImage, QPoint]:
    """#20: Two-way Contrast (-100 flatter .. 0 unchanged .. +100 punchier), preserving alpha."""
    amt = max(-100, min(100, int(amount)))
    if amt == 0:
        return to_argb(QImage(img).copy()), QPoint(0, 0)
    factor = (1.0 + amt / 105.0) if amt < 0 else (1.0 + amt / 50.0)
    factor = max(0.05, min(3.0, factor))
    pil = qimage_to_pil(img)
    r, g, b, a = pil.split()
    rgb = ImageEnhance.Contrast(Image.merge("RGB", (r, g, b))).enhance(factor)
    nr, ng, nb = rgb.split()
    return pil_to_qimage(Image.merge("RGBA", (nr, ng, nb, a))), QPoint(0, 0)


def find_realesrgan(configured: str = "") -> str | None:
    """Return path to bundled, configured, or PATH realesrgan-ncnn-vulkan binary."""
    import os
    import shutil
    import sys
    from pathlib import Path

    exe_name = "realesrgan-ncnn-vulkan.exe" if sys.platform == "win32" else "realesrgan-ncnn-vulkan"
    if configured:
        p = Path(os.path.expanduser(configured))
        if p.is_file() and (sys.platform == "win32" or os.access(str(p), os.X_OK)):
            return str(p)

    # Check bundled package locations (offline out of the box)
    dirs: list[Path] = []
    env_dir = os.environ.get("SQUIBILD_REALESRGAN_DIR")
    if env_dir:
        dirs.append(Path(env_dir))
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        dirs.append(Path(meipass) / "realesrgan")
    snap = os.environ.get("SNAP")
    if snap:
        dirs.append(Path(snap) / "lib" / "squibild" / "realesrgan")
    appdir = os.environ.get("APPDIR")
    if appdir:
        dirs.append(Path(appdir) / "usr" / "lib" / "squibild" / "realesrgan")
    dirs.extend([
        Path("/app/lib/squibild/realesrgan"),
        Path("/usr/lib/squibild/realesrgan"),
        Path(__file__).resolve().parent / "realesrgan",
        Path(__file__).resolve().parents[1] / "realesrgan",
    ])
    for d in dirs:
        cand = d / exe_name
        if cand.is_file() and (sys.platform == "win32" or os.access(str(cand), os.X_OK)):
            return str(cand)
    return shutil.which(exe_name) or shutil.which("realesrgan-ncnn-vulkan")


def realesrgan_models_dir(exe_path: str) -> str | None:
    """Return the models/ directory adjacent to *exe_path* if present."""
    from pathlib import Path
    d = Path(exe_path).resolve().parent / "models"
    return str(d) if d.is_dir() else None


MAX_ENHANCE_DIM = 8192
MAX_ENHANCE_PIXELS = 24_000_000


def _capped_target_size(w: int, h: int, scale: int) -> tuple[int, int]:
    """Compute safe upscale target dimensions capped to prevent OOM / huge QImage crashes."""
    tw, th = max(1, int(w) * scale), max(1, int(h) * scale)
    factor = 1.0
    if tw > MAX_ENHANCE_DIM or th > MAX_ENHANCE_DIM:
        factor = min(factor, MAX_ENHANCE_DIM / max(tw, th))
    if tw * th > MAX_ENHANCE_PIXELS:
        factor = min(factor, (MAX_ENHANCE_PIXELS / float(tw * th)) ** 0.5)
    if factor < 1.0:
        tw = max(1, int(tw * factor))
        th = max(1, int(th * factor))
    return tw, th



_SOFTWARE_GPU_MARKERS = (
    "llvmpipe",
    "lavapipe",
    "swiftshader",
    "microsoft basic render",
    "software rasterizer",
)

_VULKAN_PROBE_CACHE: dict[str, dict] = {}


def parse_vulkan_devices(output: str) -> list[tuple[int, str]]:
    """Parse ncnn / realesrgan-ncnn-vulkan startup lines like '[0 Intel(R) UHD Graphics]  queueC=...'."""
    import re
    seen: set[int] = set()
    devices: list[tuple[int, str]] = []
    for m in re.finditer(r"\[(\d+)\s+([^\]]+)\]", output or ""):
        idx = int(m.group(1))
        name = m.group(2).strip()
        if idx not in seen and name:
            seen.add(idx)
            devices.append((idx, name))
    return devices


def is_software_vulkan_device(name: str) -> bool:
    """Return True if *name* identifies a CPU/software Vulkan driver (llvmpipe, lavapipe, etc.)."""
    low = (name or "").strip().lower()
    if any(m in low for m in _SOFTWARE_GPU_MARKERS):
        return True
    # Match standalone 'cpu' token (e.g. 'CPU', 'Vulkan CPU') without matching GPU names
    import re
    return bool(re.search(r"\bcpu\b", low))


def select_vulkan_gpu(devices: list[tuple[int, str]]) -> dict:
    """Choose the best non-software Vulkan GPU from *devices*.

    Returns dict with keys: gpu_id (int | None), gpu_name (str), is_cpu_only (bool), devices (list).
    """
    if not devices:
        return {"gpu_id": None, "gpu_name": "", "is_cpu_only": False, "devices": []}
    hw = [d for d in devices if not is_software_vulkan_device(d[1])]
    if hw:
        return {"gpu_id": hw[0][0], "gpu_name": hw[0][1], "is_cpu_only": False, "devices": list(devices)}
    return {"gpu_id": None, "gpu_name": devices[0][1], "is_cpu_only": True, "devices": list(devices)}


def clear_vulkan_probe_cache() -> None:
    _VULKAN_PROBE_CACHE.clear()


def probe_vulkan_devices(exe: str, timeout: float = 5.0, use_cache: bool = True) -> dict:
    """Enumerate Vulkan devices by running *exe* with a fast non-processing probe and parsing [N name]."""
    import subprocess
    import tempfile
    from pathlib import Path

    if not exe:
        return {"gpu_id": None, "gpu_name": "", "is_cpu_only": False, "devices": []}
    if use_cache and exe in _VULKAN_PROBE_CACHE:
        return dict(_VULKAN_PROBE_CACHE[exe])

    devices: list[tuple[int, str]] = []
    try:
        with tempfile.TemporaryDirectory(prefix="squibild-vkprobe-") as td:
            missing_in = str(Path(td) / "probe_nonexistent_in.png")
            missing_out = str(Path(td) / "probe_out.png")
            proc = subprocess.run(
                [exe, "-i", missing_in, "-o", missing_out, "-s", "4"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=max(1.0, float(timeout)),
            )
            combined = ((proc.stdout or b"") + b"\n" + (proc.stderr or b"")).decode("utf-8", errors="replace")
            devices = parse_vulkan_devices(combined)
    except Exception:
        devices = []

    res = select_vulkan_gpu(devices)
    if use_cache:
        _VULKAN_PROBE_CACHE[exe] = dict(res)
    return res


AI_MODEL_SCREENSHOTS = "screenshots"
AI_MODEL_PHOTOS = "photos"
DEFAULT_AI_MODEL = AI_MODEL_SCREENSHOTS

# Hang guard only (not a processing limit): a run is killed only if it exceeds
# max(30 min, 6x its size-based estimate).
AI_HANG_GUARD_SECONDS = 30 * 60.0
AI_HANG_GUARD_ESTIMATE_FACTOR = 6.0

# Calibration from Joseph's laptop (Intel UHD CML GT2), 400x300 image at 4x, -t 128:
#   realesr-animevideov3-x4: 1.7 s ; realesrgan-x4plus: 42.4 s
_CALIBRATION_PIXELS = 400 * 300
_CALIBRATION_TILE = 128
_TILE_PREPADDING = 10  # realesrgan-ncnn-vulkan prepadding for the bundled models dir
_SECONDS_PER_PIXEL_AT_128 = {
    AI_MODEL_SCREENSHOTS: 1.7 / _CALIBRATION_PIXELS,
    AI_MODEL_PHOTOS: 42.4 / _CALIBRATION_PIXELS,
}
# Fixed overhead: process start, Vulkan init, model load, PNG encode/decode.
_STARTUP_SECONDS = {AI_MODEL_SCREENSHOTS: 0.5, AI_MODEL_PHOTOS: 1.0}
# Warn before running when the estimate exceeds this (slow Photos model on large images).
AI_SLOW_WARNING_SECONDS = 120.0


def normalize_ai_model(model: str | None) -> str:
    """Map a model choice/name to 'screenshots' (animevideov3) or 'photos' (x4plus)."""
    m = str(model or "").strip().lower()
    if m in (AI_MODEL_PHOTOS, "photo", "realesrgan-x4plus", "x4plus", "high detail"):
        return AI_MODEL_PHOTOS
    return AI_MODEL_SCREENSHOTS


def realesrgan_model_name(model: str | None) -> str:
    return "realesrgan-x4plus" if normalize_ai_model(model) == AI_MODEL_PHOTOS else "realesr-animevideov3"


def realesrgan_run_scale(model: str | None, scale: int) -> int:
    """Scale passed via -s.

    realesr-animevideov3 ships native x2 and x4 weights, so -s matches the request.
    realesrgan-x4plus is a native 4x network; passing -s 2 would mis-size tiles, so
    2x requests run at -s 4 and the result is downsampled to 2x with Lanczos.
    """
    sc = 4 if int(scale) >= 4 else 2
    if normalize_ai_model(model) == AI_MODEL_PHOTOS:
        return 4
    return sc


def resolve_realesrgan_tile(tile_size: int = 128) -> int:
    import os
    env_tile = os.environ.get("SQUIBILD_REALESRGAN_TILE", "").strip()
    if env_tile.isdigit() and int(env_tile) >= 32:
        return int(env_tile)
    return max(32, int(tile_size))


def _tile_overhead(tile: int) -> float:
    t = float(max(32, int(tile)))
    return ((t + 2 * _TILE_PREPADDING) / t) ** 2


def estimate_ai_enhance_seconds(width: int, height: int, scale: int = 4,
                                model: str | None = DEFAULT_AI_MODEL,
                                tile_size: int = 128) -> float:
    """Estimate AI Enhance wall time from input pixels, model rate, and tile overhead."""
    m = normalize_ai_model(model)
    pixels = max(1, int(width)) * max(1, int(height))
    tile = resolve_realesrgan_tile(tile_size)
    factor = _tile_overhead(tile) / _tile_overhead(_CALIBRATION_TILE)
    secs = _STARTUP_SECONDS[m] + pixels * _SECONDS_PER_PIXEL_AT_128[m] * factor
    # x4plus always runs its 4x network; animevideov3 x2 is no slower than x4. Use the
    # calibrated 4x rate for both scales (slightly conservative for 2x).
    return float(secs)


def format_enhance_estimate(seconds: float) -> str:
    """Human text like 'about 5 seconds', 'about 1 minute', 'about 12 minutes'."""
    s = max(1.0, float(seconds))
    if s < 90:
        n = int(round(s))
        return f"about {n} second{'s' if n != 1 else ''}"
    mins = s / 60.0
    if mins < 10:
        txt = f"{mins:.1f}".rstrip("0").rstrip(".")
        return f"about {txt} minute{'s' if txt != '1' else ''}"
    return f"about {int(round(mins))} minutes"


def ai_hang_guard_seconds(estimate: float) -> float:
    return max(AI_HANG_GUARD_SECONDS, AI_HANG_GUARD_ESTIMATE_FACTOR * float(estimate))


def build_realesrgan_cmd(exe: str, in_path: str, out_path: str, scale: int,
                         models_dir: str | None = None, tile_size: int = 128,
                         gpu_id: str | None = None,
                         model: str | None = DEFAULT_AI_MODEL) -> list[str]:
    """Build a safe realesrgan-ncnn-vulkan CLI invocation with small tiles for iGPUs.

    Default model is realesr-animevideov3 (fast, best for screenshots/UI/text).
    """
    import os
    run_scale = realesrgan_run_scale(model, scale)
    model_name = realesrgan_model_name(model)
    tile = resolve_realesrgan_tile(tile_size)
    cmd = [exe, "-i", str(in_path), "-o", str(out_path), "-s", str(run_scale),
           "-n", model_name, "-t", str(tile)]
    if models_dir:
        cmd.extend(["-m", str(models_dir)])
    env_gpu = gpu_id if gpu_id is not None else os.environ.get("SQUIBILD_REALESRGAN_GPU", "").strip()
    if env_gpu:
        cmd.extend(["-g", str(env_gpu)])
    return cmd


def enhance_upscale_detailed(
    img: QImage,
    scale: int = 2,
    strength: int = 60,
    mode: str = "auto",
    realesrgan_bin: str = "",
    keep_original_size: bool = False,
    timeout: float | None = None,
    cancel_check=None,
    model: str | None = DEFAULT_AI_MODEL,
) -> tuple[QImage, QPoint, dict]:
    """F3/F4: Crash-proof upscale (2x or 4x) with bundled offline Real-ESRGAN AI when available,
    small iGPU tiles, output-size cap, cancellation, optional keep_original_size
    downscale, and automatic fallback to fast Lanczos + detail sharpening.

    *model*: 'screenshots' (default, realesr-animevideov3) or 'photos' (realesrgan-x4plus).
    *timeout*: None (default) means no processing time limit; only a generous hang guard
    of max(30 min, 6x the size-based estimate) applies. An explicit value is honoured."""
    import subprocess
    import tempfile
    import time
    from pathlib import Path

    sc = 4 if int(scale) >= 4 else 2
    st = max(0, min(100, int(strength)))
    pil = qimage_to_pil(img)
    orig_size = (max(1, pil.width), max(1, pil.height))
    target_size = _capped_target_size(pil.width, pil.height, sc)
    # Keep AI input size reasonable so output stays within cap
    ai_in = pil
    if pil.width * sc > target_size[0] or pil.height * sc > target_size[1]:
        in_w = max(1, int(round(target_size[0] / sc)))
        in_h = max(1, int(round(target_size[1] / sc)))
        ai_in = pil.resize((in_w, in_h), Image.Resampling.LANCZOS)

    lanczos = pil.resize(target_size, Image.Resampling.LANCZOS)
    info: dict = {
        "used_ai": False,
        "cancelled": False,
        "fallback_reason": "",
        "keep_original_size": bool(keep_original_size),
        "target_size": orig_size if keep_original_size else target_size,
        "model": normalize_ai_model(model),
    }

    ai_img = None
    exe = find_realesrgan(realesrgan_bin) if mode in ("auto", "ai") else None
    if mode == "ai" and exe is None:
        info["fallback_reason"] = "Real-ESRGAN binary not found; used Fast mode instead."

    if exe is not None:
        import os
        env_gpu = os.environ.get("SQUIBILD_REALESRGAN_GPU", "").strip()
        chosen_gpu: str | None = env_gpu if env_gpu else None
        skip_ai = False
        if chosen_gpu is None:
            probe = probe_vulkan_devices(exe)
            info["gpu_id"] = probe.get("gpu_id")
            info["gpu_name"] = probe.get("gpu_name", "")
            info["is_cpu_only"] = bool(probe.get("is_cpu_only", False))
            if probe.get("is_cpu_only"):
                skip_ai = True
                info["fallback_reason"] = (
                    f"Only a CPU/software Vulkan driver ({probe.get('gpu_name') or 'llvmpipe'}) "
                    "was detected; used Fast mode instead of slow CPU AI."
                )
            elif probe.get("gpu_id") is not None:
                chosen_gpu = str(probe["gpu_id"])

        proc = None
        try:
            if not skip_ai:
                models = realesrgan_models_dir(exe)
                with tempfile.TemporaryDirectory(prefix="squibild-esrgan-") as td:
                    in_p = Path(td) / "in.png"
                    out_p = Path(td) / "out.png"
                    ai_in.save(in_p, "PNG")
                    cmd = build_realesrgan_cmd(exe, str(in_p), str(out_p), sc, models_dir=models,
                                               gpu_id=chosen_gpu, model=model)
                    estimate = estimate_ai_enhance_seconds(ai_in.width, ai_in.height, sc, model)
                    info["estimated_seconds"] = round(estimate, 1)
                    if timeout is None:
                        limit = ai_hang_guard_seconds(estimate)
                        limit_reason = (
                            f"AI Enhance stopped after {int(limit // 60)} min without finishing "
                            "(hang guard); fell back to Fast mode."
                        )
                    else:
                        limit = max(1.0, float(timeout))
                        limit_reason = f"AI Enhance timed out after {int(timeout)}s; fell back to Fast mode."
                    proc = subprocess.Popen(
                        cmd,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                    )
                    deadline = time.monotonic() + limit
                    while proc.poll() is None:
                        if callable(cancel_check) and cancel_check():
                            proc.terminate()
                            try:
                                proc.wait(timeout=2.0)
                            except Exception:
                                proc.kill()
                            info["cancelled"] = True
                            return QImage(img), QPoint(0, 0), info
                        if time.monotonic() > deadline:
                            proc.terminate()
                            try:
                                proc.wait(timeout=2.0)
                            except Exception:
                                proc.kill()
                            info["fallback_reason"] = limit_reason
                            proc = None
                            break
                        time.sleep(0.05)

                    if proc is not None:
                        _out, err = proc.communicate(timeout=5.0)
                        if proc.returncode == 0 and out_p.is_file() and out_p.stat().st_size > 0:
                            with Image.open(out_p) as opened:
                                ai_img = opened.convert("RGBA")
                            if ai_img.size != target_size:
                                ai_img = ai_img.resize(target_size, Image.Resampling.LANCZOS)
                            info["used_ai"] = True
                        else:
                            err_txt = (err or b"").decode("utf-8", errors="replace").strip().splitlines()
                            hint = err_txt[-1][:140] if err_txt else f"exit code {proc.returncode}"
                            info["fallback_reason"] = f"AI Enhance failed ({hint}); fell back to Fast mode."
        except Exception as exc:
            if proc is not None and proc.poll() is None:
                try:
                    proc.kill()
                except Exception:
                    pass
            ai_img = None
            info["fallback_reason"] = f"AI Enhance error ({type(exc).__name__}: {exc}); fell back to Fast mode."

    if ai_img is not None:
        result_pil = Image.blend(lanczos, ai_img, st / 100.0)
    else:
        # Fast built-in Lanczos + adaptive detail sharpening (alpha preserved)
        r, g, b, a = lanczos.split()
        rgb = Image.merge("RGB", (r, g, b))
        if st > 0:
            pct = int(round(st * 3.0))
            rgb = rgb.filter(ImageFilter.UnsharpMask(radius=1.4, percent=pct, threshold=2))
        nr, ng, nb = rgb.split()
        result_pil = Image.merge("RGBA", (nr, ng, nb, a))

    if keep_original_size and result_pil.size != orig_size:
        result_pil = result_pil.resize(orig_size, Image.Resampling.LANCZOS)

    return pil_to_qimage(result_pil), QPoint(0, 0), info


def enhance_upscale(img: QImage, scale: int = 2, strength: int = 60,
                    mode: str = "auto", realesrgan_bin: str = "",
                    keep_original_size: bool = False,
                    model: str | None = DEFAULT_AI_MODEL) -> tuple[QImage, QPoint]:
    """#19/F3/F4: Upscale (2x or 4x) with bundled offline Real-ESRGAN AI when available and
    Vulkan is present, automatically falling back to Lanczos + detail sharpening."""
    out, offset, _info = enhance_upscale_detailed(
        img, scale=scale, strength=strength, mode=mode,
        realesrgan_bin=realesrgan_bin, keep_original_size=keep_original_size,
        model=model,
    )
    return out, offset


EFFECTS = {
    "drop_shadow": drop_shadow,
    "border": border,
    "torn_edge": torn_edge,
    "greyscale": greyscale,
    "invert_colors": invert_colors,
    "sharpen": sharpen,
    "clarity": clarity,
    "brightness": brightness,
    "contrast": contrast,
    "enhance": enhance_upscale,
    "flip_horizontal": flip_horizontal,
    "flip_vertical": flip_vertical,
    "rotate": rotate_image,
    "opacity": set_opacity,
    "color_filter": color_filter,
}
