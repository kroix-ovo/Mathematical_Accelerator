"""Check a finished PDF figure for text that touches a line.

This works on the PDF itself, so it does not care which tool drew the figure
(TikZ, Graphviz or matplotlib). PyMuPDF gives me every piece of text with its
baseline and size, and every stroke on the page as straight lines, Bezier
curves and rectangles. I rebuild a tight box around each text line (cap height
above the baseline, descender below) and report any stroke that comes within
MARGIN points of it, plus any two text lines that overlap.

Text inside a block is fine; text touching the block's outline is not, and the
same test catches both.

Usage: python check_pdf.py figure.pdf [more.pdf ...]
"""
import sys

import pymupdf as fitz  # PyMuPDF

MARGIN = 1.0   # points of clear space I want around every piece of text
CAP = 0.72     # Helvetica/Arial cap height, as a fraction of the font size
DESC = 0.21    # descender depth, as a fraction of the font size


def text_boxes(page):
    # One box per span (a run of text in one font). The x extent comes from
    # PyMuPDF; the y extent I rebuild from the baseline so it hugs the glyphs.
    boxes = []
    for bi, block in enumerate(page.get_text("dict")["blocks"]):
        for li, line in enumerate(block.get("lines", [])):
            for span in line["spans"]:
                txt = span["text"].strip()
                if not txt:
                    continue
                x0, _, x1, _ = span["bbox"]
                by = span["origin"][1]
                s = span["size"]
                # the last field says which text line the span belongs to, so
                # a superscript is not reported as overlapping its own base
                boxes.append((x0, by - CAP * s, x1, by + DESC * s, txt, (bi, li)))
    return boxes


def bezier(p0, p1, p2, p3, n=24):
    # Sample a cubic Bezier into short straight pieces.
    pts = []
    for i in range(n + 1):
        t = i / n
        a, b, c, d = (1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3
        pts.append((a * p0.x + b * p1.x + c * p2.x + d * p3.x,
                    a * p0.y + b * p1.y + c * p2.y + d * p3.y))
    return list(zip(pts, pts[1:]))


def strokes(page):
    # Every drawn edge as a list of straight segments ((x0, y0), (x1, y1)).
    segs = []
    for path in page.get_drawings():
        # A white fill with no outline is a background (matplotlib paints one
        # behind the whole figure); its edges are not lines anyone can see.
        fill = path.get("fill")
        if path.get("color") is None and (fill is None or min(fill) > 0.98):
            continue
        for it in path["items"]:
            kind = it[0]
            if kind == "l":
                segs.append(((it[1].x, it[1].y), (it[2].x, it[2].y)))
            elif kind == "c":
                segs.extend(bezier(*it[1:5]))
            elif kind == "re":
                r = it[1]
                c = [(r.x0, r.y0), (r.x1, r.y0), (r.x1, r.y1), (r.x0, r.y1)]
                segs.extend(zip(c, c[1:] + c[:1]))
            elif kind == "qu":
                q = it[1]
                c = [(q.ul.x, q.ul.y), (q.ur.x, q.ur.y), (q.lr.x, q.lr.y), (q.ll.x, q.ll.y)]
                segs.extend(zip(c, c[1:] + c[:1]))
    return segs


def seg_hits_box(seg, box, m):
    # Liang-Barsky clip of the segment against the box grown by m.
    (x0, y0), (x1, y1) = seg
    bx0, by0, bx1, by1 = box[0] - m, box[1] - m, box[2] + m, box[3] + m
    dx, dy = x1 - x0, y1 - y0
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, x0 - bx0), (dx, bx1 - x0), (-dy, y0 - by0), (dy, by1 - y0)):
        if p == 0:
            if q < 0:
                return False
        else:
            t = q / p
            if p < 0:
                t0 = max(t0, t)
            else:
                t1 = min(t1, t)
            if t0 > t1:
                return False
    return True


def check(pdf):
    issues = 0
    doc = fitz.open(pdf)
    for page in doc:
        boxes, segs = text_boxes(page), strokes(page)
        for b in boxes:
            n = sum(seg_hits_box(s, b, MARGIN) for s in segs)
            if n:
                print(f"  '{b[4]}' is within {MARGIN} pt of {n} stroke piece(s) at "
                      f"({b[0]:.0f}, {b[1]:.0f})")
                issues += 1
        for i, p in enumerate(boxes):
            for q in boxes[i + 1:]:
                if p[5] == q[5]:
                    continue
                # real overlap, not two glyph boxes kissing (a superscript set
                # as its own line sits right against its base)
                ox = min(p[2], q[2]) - max(p[0], q[0])
                oy = min(p[3], q[3]) - max(p[1], q[1])
                if ox > 1.0 and oy > 1.0:
                    print(f"  '{p[4]}' overlaps '{q[4]}'")
                    issues += 1
    print(f"{pdf}: layout issues: {issues}")
    return issues


if __name__ == "__main__":
    total = sum(check(p) for p in sys.argv[1:])
    sys.exit(1 if total else 0)
