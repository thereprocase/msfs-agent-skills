"""Write the outline of a section cut as SVG or DXF, in millimetres in the plane of the cut.

The data is what the page worked out for the picture (OUT.json, key "cut"): for each side and plane, each part with
its closed loops and its open lines. u is to the right and v is up when one looks straight at the kept side.
"""
import re
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr


def _layer(name):
    return re.sub(r"[^A-Za-z0-9_-]", "_", name)[:60] or "part"


def _pairs(flat):
    return [(flat[i], flat[i + 1]) for i in range(0, len(flat) - 1, 2)]


def write_svg(plane, path, title=""):
    points = [p for part in plane["parts"] for line in part["loops"] + part["open_lines"] for p in _pairs(line)]
    if not points:
        raise ValueError("the cut meets no part: nothing to write")
    lo_u, hi_u = min(p[0] for p in points), max(p[0] for p in points)
    lo_v, hi_v = min(p[1] for p in points), max(p[1] for p in points)
    pad = 5.0
    width, height = hi_u - lo_u + 2 * pad, hi_v - lo_v + 2 * pad
    place = lambda p: f"{p[0] - lo_u + pad:.3f},{hi_v - p[1] + pad:.3f}"     # SVG y runs down
    rows = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.3f}mm" height="{height:.3f}mm" viewBox="0 0 {width:.3f} {height:.3f}">',
            f"<title>{escape(title)}</title>",
            f"<desc>Section cut, millimetres. Origin of the plane at u={-lo_u + pad:.3f}, v={hi_v + pad:.3f} of this sheet. "
            f"Dashed orange lines are open shells: an edge, not a solid.</desc>"]
    for part in plane["parts"]:
        rows.append(f'<g id={quoteattr(_layer(part["name"]))} data-part={quoteattr(part["name"])} data-area-mm2="{part["area_mm2"]}">')
        if part["loops"]:
            d = " ".join("M" + " L".join(place(p) for p in _pairs(loop)) + " Z" for loop in part["loops"])
            rows.append(f'<path d="{d}" fill="{part["colour"]}" fill-rule="evenodd" fill-opacity="0.55" stroke="#000" stroke-width="0.1"/>')
        for line in part["open_lines"]:
            rows.append(f'<polyline class="open-shell" points="{" ".join(place(p) for p in _pairs(line))}" fill="none" stroke="#ff7a00" stroke-width="0.15" stroke-dasharray="1 0.6"/>')
        rows.append("</g>")
    rows.append("</svg>")
    Path(path).write_text("\n".join(rows), encoding="utf-8")


def write_dxf(plane, path, title=""):
    """ASCII DXF R12, units millimetres: one layer for each part, closed loops as closed polylines, open shells on
    a layer of their own with the ending _OPEN."""
    rows = ["999", f"Section cut, millimetres. {title}"[:250], "0", "SECTION", "2", "HEADER", "9", "$INSUNITS", "70", "4", "0", "ENDSEC", "0", "SECTION", "2", "ENTITIES"]

    def polyline(layer, pts, closed):
        rows.extend(["0", "POLYLINE", "8", layer, "66", "1", "70", "1" if closed else "0"])
        for u, v in pts:
            rows.extend(["0", "VERTEX", "8", layer, "10", f"{u:.4f}", "20", f"{v:.4f}", "30", "0.0"])
        rows.extend(["0", "SEQEND"])

    count = 0
    for part in plane["parts"]:
        layer = _layer(part["name"])
        for loop in part["loops"]:
            polyline(layer, _pairs(loop), True)
            count += 1
        for line in part["open_lines"]:
            polyline(layer[:55] + "_OPEN", _pairs(line), False)
            count += 1
    if not count:
        raise ValueError("the cut meets no part: nothing to write")
    rows.extend(["0", "ENDSEC", "0", "EOF"])
    Path(path).write_text("\n".join(rows) + "\n", encoding="ascii", errors="replace")


def write(cut, path, side="new", plane=0, title=""):
    """cut: the "cut" of OUT.json. Writes the chosen side and plane (0: the cut, 1: the far face of a slice)."""
    if not cut or not cut.get(side):
        raise ValueError("the picture has no cut: give --cut or a spec with cut")
    data = cut[side][plane]
    suffix = Path(path).suffix.lower()
    if suffix == ".svg":
        write_svg(data, path, title)
    elif suffix == ".dxf":
        write_dxf(data, path, title)
    else:
        raise ValueError("an outline is FILE.svg or FILE.dxf")
    return path
