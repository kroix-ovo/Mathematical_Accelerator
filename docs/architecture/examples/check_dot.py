"""Check a Graphviz drawing for labels that touch lines or circles.

dot places every edge label, but on a steep diagonal it can still let the line
graze the text. This asks dot for its finished layout as JSON (every label's
position and width, every edge's Bezier curve, every node's size) and tests
each label's box against all of them, the same rule I use for the matplotlib
figures: a label may sit near a line but never touch it.

Usage: python check_dot.py cmd_proc_fsm.dot
"""
import json
import subprocess
import sys

DOT = r"C:\Program Files\Graphviz\bin\dot.exe"
MARGIN = 1.5  # points of clear space I want around every label


def layout(path):
    # -Tjson gives the layout in points (1/72 inch), y pointing up.
    out = subprocess.run([DOT, "-Tjson", path], capture_output=True, check=True)
    return json.loads(out.stdout)


def text_boxes(ops):
    # The label is drawn by "F" (font size) then "T" (text) operations; T gives
    # the anchor point, justification and width, so I can rebuild each line's box.
    size, boxes = 10.0, []
    for op in ops:
        if op["op"] == "F":
            size = op["size"]
        elif op["op"] == "T":
            x, y = op["pt"]
            w = op["width"]
            x0 = {"l": x, "c": x - w / 2, "r": x - w}[op["align"]]
            # the anchor is on the baseline: about 0.25 em below, 0.75 em above
            boxes.append((x0, y - 0.25 * size, x0 + w, y + 0.75 * size, op["text"]))
    return boxes


def bezier_points(pts, n=40):
    # Sample each cubic Bezier piece of an edge into short straight steps.
    out = []
    for k in range(0, len(pts) - 3, 3):
        p0, p1, p2, p3 = pts[k:k + 4]
        for i in range(n + 1):
            t = i / n
            a, b, c, d = (1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3
            out.append((a * p0[0] + b * p1[0] + c * p2[0] + d * p3[0],
                        a * p0[1] + b * p1[1] + c * p2[1] + d * p3[1]))
    return out


def edge_points(edge):
    # Edge curves are "b" (Bezier) operations; arrowheads are polygons ("P").
    pts = []
    for key in ("_draw_", "_hdraw_", "_tdraw_"):
        for op in edge.get(key, []):
            if op["op"] == "b":
                pts.append(bezier_points(op["points"]))
            elif op["op"] in ("P", "p"):
                pts.append(op["points"] + op["points"][:1])
    return pts


def hits(box, poly, m):
    # True when any sampled point of the line falls inside the label box grown by m.
    x0, y0, x1, y1 = box[:4]
    return any(x0 - m <= x <= x1 + m and y0 - m <= y <= y1 + m for x, y in poly)


def main(path):
    g = layout(path)
    edges = g.get("edges", [])
    nodes = g.get("objects", [])
    labels = []
    for i, e in enumerate(edges):
        for b in text_boxes(e.get("_ldraw_", [])):
            labels.append((i, b))
    issues = 0
    for i, box in labels:
        # every edge, including its own: a label must not touch its own line either
        for j, e in enumerate(edges):
            if any(hits(box, poly, MARGIN) for poly in edge_points(e)):
                print(f"label '{box[4]}' touches edge {nodes[e['tail']]['name']}->{nodes[e['head']]['name']}")
                issues += 1
        # nodes are ellipses: test the label corners and edge midpoints against them
        for n in nodes:
            if "pos" not in n or "width" not in n:
                continue
            cx, cy = map(float, n["pos"].split(","))
            rx, ry = float(n["width"]) * 36 + MARGIN, float(n["height"]) * 36 + MARGIN
            x0, y0, x1, y1 = box[:4]
            px, py = min(max(cx, x0), x1), min(max(cy, y0), y1)  # nearest box point
            if ((px - cx) / rx) ** 2 + ((py - cy) / ry) ** 2 < 1:
                print(f"label '{box[4]}' touches state {n['name']}")
                issues += 1
    # labels against each other
    for a in range(len(labels)):
        for b in range(a + 1, len(labels)):
            p, q = labels[a][1], labels[b][1]
            if labels[a][0] == labels[b][0]:
                continue  # two lines of the same label sit together on purpose
            if p[0] < q[2] and q[0] < p[2] and p[1] < q[3] and q[1] < p[3]:
                print(f"labels '{p[4]}' and '{q[4]}' overlap")
                issues += 1
    print(f"layout issues: {issues}")
    return issues


if __name__ == "__main__":
    sys.exit(1 if main(sys.argv[1]) else 0)
