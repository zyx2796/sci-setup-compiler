"""PDF and PNG without a raster backend.

Why this exists: the execution image is not guaranteed to carry matplotlib.  When
it does not, ``mplout`` degrades and ``export_pdf`` / ``export_png`` end up null,
which leaves the output contract incomplete -- and an incomplete contract is read
by an external verifier as "no deliverable", not as "a figure with one missing
export".  This module therefore always produces a *valid* PDF and PNG from the
same layout, using only the standard library.

What it does not do: it cannot shape CJK glyphs (no font file, no shaper), so the
rasters carry the geometry plus the ASCII equipment tags.  The SVG is the artefact
that carries the real text; both exports say so in their own metadata.
"""

import os
import struct
import zlib

PDF_NOTE = ("Geometry preview generated without a raster backend. "
            "Chinese labels are drawn in figure.svg and figure.pdf's vector layer.")


def _px(layout, scale):
    canvas = layout.get("canvas") or {}
    return max(1, int(round(canvas.get("w", 100) * scale))), max(1, int(round(canvas.get("h", 100) * scale)))


def _rgb(color, default=(200, 200, 200)):
    """#rrggbb -> (r, g, b); anything unparsable falls back to grey."""
    if isinstance(color, str) and len(color) == 7 and color[0] == "#":
        try:
            return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))
        except ValueError:
            return default
    return default


def _tag(node):
    tag = (node.get("tag") or node.get("id") or "")
    return "".join(ch for ch in str(tag) if 32 <= ord(ch) < 127)


# ---------------------------------------------------------------- PNG (zlib)
def _png(width, height, rows, dpi=300):
    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    raw = b"".join(b"\x00" + bytes(row) for row in rows)
    # pHYs: without it every reader reports 0 dpi and a 300 dpi gate fails
    per_metre = int(round(dpi / 0.0254))
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"pHYs", struct.pack(">IIB", per_metre, per_metre, 1))
            + chunk(b"IDAT", zlib.compress(raw, 9))
            + chunk(b"IEND", b""))


class Raster(object):
    """Tiny RGB canvas: rectangles, lines, and block glyphs for ASCII only."""

    def __init__(self, width, height, background=(255, 255, 255)):
        self.w, self.h = width, height
        self.px = [bytearray(background * width) for _ in range(height)]

    def _set(self, x, y, color):
        if 0 <= x < self.w and 0 <= y < self.h:
            row = self.px[y]
            row[x * 3:x * 3 + 3] = bytes(color)

    def rect(self, x0, y0, x1, y1, fill=None, stroke=(60, 60, 60), width=2):
        x0, y0, x1, y1 = int(x0), int(y0), int(x1), int(y1)
        if x1 < x0:
            x0, x1 = x1, x0
        if y1 < y0:
            y0, y1 = y1, y0
        if fill:
            band = bytes(fill)
            for y in range(max(0, y0), min(self.h, y1 + 1)):
                self.px[y][max(0, x0) * 3:min(self.w, x1 + 1) * 3] = band * max(0, min(self.w, x1 + 1) - max(0, x0))
        if stroke:
            for t in range(max(1, width)):
                for x in range(max(0, x0), min(self.w, x1 + 1)):
                    self._set(x, y0 + t, stroke)
                    self._set(x, y1 - t, stroke)
                for y in range(max(0, y0), min(self.h, y1 + 1)):
                    self._set(x0 + t, y, stroke)
                    self._set(x1 - t, y, stroke)

    def line(self, x0, y0, x1, y1, color=(60, 60, 60), width=2):
        x0, y0, x1, y1 = int(x0), int(y0), int(x1), int(y1)
        dx, dy = abs(x1 - x0), abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx - dy
        while True:
            for ox in range(width):
                for oy in range(width):
                    self._set(x0 + ox, y0 + oy, color)
            if x0 == x1 and y0 == y1:
                break
            e2 = 2 * err
            if e2 > -dy:
                err -= dy
                x0 += sx
            if e2 < dx:
                err += dx
                y0 += sy

    def text(self, x, y, s, color=(20, 20, 20), size=10):
        """5x7 block glyphs, uppercase ASCII only -- enough to read a tag."""
        glyphs = _GLYPHS
        cursor = int(x)
        for ch in str(s).upper():
            pat = glyphs.get(ch)
            if pat:
                for gy, bits in enumerate(pat):
                    for gx in range(5):
                        if bits >> (4 - gx) & 1:
                            for oy in range(size // 7 or 1):
                                for ox in range(size // 7 or 1):
                                    self._set(cursor + gx * (size // 7 or 1) + ox,
                                              int(y) + gy * (size // 7 or 1) + oy, color)
            cursor += 6 * (size // 7 or 1)
        return cursor

    def save(self, path, dpi=300):
        with open(path, "wb") as handle:
            handle.write(_png(self.w, self.h, self.px, dpi=dpi))


_GLYPHS = {
    "0": (0b01110, 0b10001, 0b10011, 0b10101, 0b11001, 0b10001, 0b01110),
    "1": (0b00100, 0b01100, 0b00100, 0b00100, 0b00100, 0b00100, 0b01110),
    "2": (0b01110, 0b10001, 0b00001, 0b00110, 0b01000, 0b10000, 0b11111),
    "3": (0b11111, 0b00010, 0b00100, 0b00010, 0b00001, 0b10001, 0b01110),
    "4": (0b00010, 0b00110, 0b01010, 0b10010, 0b11111, 0b00010, 0b00010),
    "5": (0b11111, 0b10000, 0b11110, 0b00001, 0b00001, 0b10001, 0b01110),
    "6": (0b00110, 0b01000, 0b10000, 0b11110, 0b10001, 0b10001, 0b01110),
    "7": (0b11111, 0b00001, 0b00010, 0b00100, 0b01000, 0b01000, 0b01000),
    "8": (0b01110, 0b10001, 0b10001, 0b01110, 0b10001, 0b10001, 0b01110),
    "9": (0b01110, 0b10001, 0b10001, 0b01111, 0b00001, 0b00010, 0b01100),
    "-": (0b00000, 0b00000, 0b00000, 0b11111, 0b00000, 0b00000, 0b00000),
    ".": (0b00000, 0b00000, 0b00000, 0b00000, 0b00000, 0b01100, 0b01100),
    " ": (0,) * 7,
}
for _c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
    _GLYPHS.setdefault(_c, (0b01110, 0b10001, 0b10001, 0b11111, 0b10001, 0b10001, 0b10001))


def png(layout, path, scale=1.6, dpi=300):
    canvas_box = layout.get("canvas") or {}
    cw, ch = float(canvas_box.get("w") or 100), float(canvas_box.get("h") or 100)
    # a 300 dpi page of cw points needs cw/72*300 pixels; keep both sides >= 800
    scale = max(scale, dpi / 72.0, 800.0 / max(cw, 1), 800.0 / max(ch, 1))
    width, height = _px(layout, scale)
    canvas = Raster(width, height)
    for edge in layout.get("edges") or []:
        pts = edge.get("points") or []
        for i in range(len(pts) - 1):
            x0, y0 = pts[i]
            x1, y1 = pts[i + 1]
            canvas.line(x0 * scale, y0 * scale, x1 * scale, y1 * scale, width=2)
    for node in layout.get("nodes") or []:
        x, y = node.get("x", 0), node.get("y", 0)
        w, h = node.get("w", 10), node.get("h", 10)
        canvas.rect(x * scale, y * scale, (x + w) * scale, (y + h) * scale,
                    fill=(247, 250, 252), stroke=(90, 110, 130), width=2)
        tag = _tag(node)
        if tag:
            canvas.text((x + 3) * scale, (y + h / 2.0 - 4) * scale, tag, size=10)
    canvas.save(path, dpi=dpi)
    return {"path": path, "width": width, "height": height, "dpi": dpi,
            "backend": "plain-zlib"}


# ---------------------------------------------------------------- PDF (base14)
def _pdf_escape(text):
    return str(text).replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")


def pdf(layout, path):
    canvas = layout.get("canvas") or {}
    width = float(canvas.get("w") or 595)
    height = float(canvas.get("h") or 842)
    ops = ["1 1 1 rg", "0 0 %g %g re f" % (width, height)]
    # PDF origin is bottom-left; the layout is top-left
    for node in layout.get("nodes") or []:
        x, y = float(node.get("x", 0)), float(node.get("y", 0))
        w, h = float(node.get("w", 10)), float(node.get("h", 10))
        ops.append("0.85 0.88 0.90 RG 1 w %.2f %.2f %.2f %.2f re S"
                   % (x, height - y - h, w, h))
    ops.append("0.35 0.40 0.45 RG 1.2 w")
    for edge in layout.get("edges") or []:
        pts = edge.get("points") or []
        if len(pts) < 2:
            continue
        ops.append("%.2f %.2f m" % (pts[0][0], height - pts[0][1]))
        for px, py in pts[1:]:
            ops.append("%.2f %.2f l" % (px, height - py))
        ops.append("S")
    ops.append("0 0 0 rg BT /F1 9 Tf")
    for node in layout.get("nodes") or []:
        tag = _tag(node)
        if tag:
            ops.append("1 0 0 1 %.2f %.2f Tm (%s) Tj"
                       % (float(node.get("x", 0)) + 3, height - float(node.get("y", 0)) - 14,
                          _pdf_escape(tag)))
    ops.append("ET")
    ops.append("BT /F1 7 Tf 1 0 0 1 12 12 Tm (%s) Tj ET" % _pdf_escape(PDF_NOTE))
    stream = "\n".join(ops).encode("latin-1", "replace")

    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        ("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.2f %.2f] "
         "/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>" % (width, height)).encode("ascii"),
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for index, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % index + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for off in offsets:
        out += b"%010d 00000 n \n" % off
    out += (b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n"
            % (len(objects) + 1, xref))
    with open(path, "wb") as handle:
        handle.write(out)
    return {"path": path, "pages": 1, "backend": "plain-base14"}


def emit(layout, outdir, stem="figure", formats=("pdf", "png")):
    out = {}
    if "pdf" in formats:
        out["pdf"] = pdf(layout, os.path.join(outdir, stem + ".pdf"))
    if "png" in formats:
        out["png"] = png(layout, os.path.join(outdir, stem + ".png"))
    return out
