"""Standalone cover illustrations for the two comparison briefing layouts."""
from __future__ import annotations

from math import cos, radians, sin, sqrt
from typing import Sequence


Point = tuple[float, float, float]


def _polygon(points: Sequence[Sequence[float]], fill: str, stroke: str = "", width: float = 1) -> str:
    xy = " ".join(f"{p[0]:.2f},{p[1]:.2f}" for p in points)
    outline = f' stroke="{stroke}" stroke-width="{width}"' if stroke else ""
    return f'<polygon points="{xy}" fill="{fill}"{outline}/>'


def _line(first: Sequence[float], second: Sequence[float], color: str, width: float) -> str:
    return (f'<path d="M{first[0]:.2f},{first[1]:.2f} L{second[0]:.2f},{second[1]:.2f}" '
            f'fill="none" stroke="{color}" stroke-width="{width}"/>')


def _glass() -> str:
    # Orthographic projection with the horizontal axes receding in opposite directions.
    def project(x: float, y: float, z: float) -> tuple[float, float]:
        return 1165 + .81*x - .67*y, 846 + .35*x + .30*y - z

    elements = ["""<defs>
      <radialGradient id="glow"><stop stop-color="#15646A"/><stop offset="1" stop-color="#082F34" stop-opacity="0"/></radialGradient>
      <linearGradient id="front" x1="0" y1="0" x2=".35" y2="1" gradientUnits="objectBoundingBox">
        <stop stop-color="#CEFA87" stop-opacity=".83"/><stop offset=".20" stop-color="#63DEAD" stop-opacity=".61"/>
        <stop offset=".58" stop-color="#166878" stop-opacity=".62"/><stop offset="1" stop-color="#0A333D" stop-opacity=".90"/>
      </linearGradient>
      <linearGradient id="side" x1="0" y1="0" x2=".82" y2="1" gradientUnits="objectBoundingBox">
        <stop stop-color="#C9FCA0" stop-opacity=".90"/><stop offset=".38" stop-color="#62EBD5" stop-opacity=".46"/>
        <stop offset="1" stop-color="#176570" stop-opacity=".61"/>
      </linearGradient>
      <linearGradient id="edge" x1="0" y1="0" x2="0" y2="1" gradientUnits="objectBoundingBox">
        <stop stop-color="#EBFFB3"/><stop offset=".42" stop-color="#67C7AA"/><stop offset="1" stop-color="#2D736A"/>
      </linearGradient>
      <linearGradient id="front-glint" x1="0" y1="1" x2=".55" y2="0" gradientUnits="objectBoundingBox">
        <stop stop-color="#E5FFCB" stop-opacity="0"/><stop offset=".44" stop-color="#BAFCE0" stop-opacity=".13"/>
        <stop offset=".75" stop-color="#D9FFE4" stop-opacity=".06"/><stop offset="1" stop-color="#E3FFC3" stop-opacity=".44"/>
      </linearGradient>
      <linearGradient id="glass-mask"><stop stop-color="#000"/><stop offset=".13" stop-color="#FFF"/></linearGradient>
      <mask id="glass"><rect x="850" y="0" width="750" height="900" fill="url(#glass-mask)"/></mask>
      </defs><g mask="url(#glass)">
      <ellipse cx="1350" cy="440" rx="620" ry="710" fill="url(#glow)"/>"""]
    # Large interrupted fascias with thin polished edges and a diagonal internal reflection.
    # Each entry is an individually placed slab in painter order.
    slabs = (
        (680, -355, 320, 66, 1290), (460, -275, 215, 58, 1124),
        (235, -172, 263, 68, 1015), (58, -66, 215, 47, 882),
        (393, 50, 294, 76, 856), (85, 132, 247, 51, 640),
        (339, 243, 290, 75, 649), (95, 354, 223, 53, 416),
        (403, 404, 270, 89, 483), (221, 575, 229, 62, 304),
    )
    for x, y, w, depth, height in slabs:
        far = y - depth
        tl, tr, fr, fl = [project(a, b, height) for a, b in ((x, far), (x + w, far), (x + w, y), (x, y))]
        bl, br, back = [project(a, b, 0) for a, b in ((x, y), (x + w, y), (x + w, far))]
        elements.extend((
            _polygon((tr, fr, br, back), "url(#side)", "#519E85", .75),
            _polygon((fl, fr, br, bl), "url(#front)", "#539F84", .8),
            _polygon((tl, tr, fr, fl), "#B8ECAE", "#E7FFC0", 1.5),
            _polygon(tuple(project(a, y, z) for a, z in (
                (x, height * .79), (x + w, height * .54), (x + w, height * .84), (x, height * .95),
            )), "url(#front-glint)"),
            _line(fl, fr, "#E6FFD0", 1.3),
            _line(fr, br, "url(#edge)", 2.2),
            _line(tl, fl, "#BBFED0", .75),
        ))
    return "".join(elements) + "</g>"


def _rotate(point: Point, lean: float, pitch: float, angle: float) -> Point:
    x, y, z = point
    y, z = y*cos(lean) - z*sin(lean), y*sin(lean) + z*cos(lean)
    x, z = x*cos(pitch) + z*sin(pitch), -x*sin(pitch) + z*cos(pitch)
    return x*cos(angle) - y*sin(angle), x*sin(angle) + y*cos(angle), z


def _surface_color(points: Sequence[Point], red: Sequence[int]) -> str:
    first, second, _, fourth = points
    u = tuple(y - x for x, y in zip(first, second))
    v = tuple(y - x for x, y in zip(first, fourth))
    nx, ny, nz = u[1]*v[2] - u[2]*v[1], u[2]*v[0] - u[0]*v[2], u[0]*v[1] - u[1]*v[0]
    norm = sqrt(nx*nx + ny*ny + nz*nz) or 1.0
    if nz < 0:
        norm = -norm
    toward_light = max(0., (-.43*nx - .42*ny + .80*nz) / norm)
    lacquer = toward_light**11
    shades = [round(channel*(.47 + .60*toward_light) + tint*lacquer)
              for channel, tint in zip(red, (40, 62, 48))]
    return "#" + "".join(f"{min(255, shade):02x}" for shade in shades)


def _ribbon(
    name: str, center: Point, rotation: Point, start: float, sweep: float, stretch: float, red: tuple[int, int, int],
) -> tuple[str, str]:
    """A twisted lacquer band, projected panel by panel with directional lighting."""
    def point(theta: float, across: float) -> Point:
        twist = sin(theta * .90 + stretch) * .92
        radius = (265 + 23*cos(theta + stretch)) + across*cos(twist)
        pos = _rotate((radius*cos(theta), .96*radius*sin(theta), across*sin(twist)), *rotation)
        return pos[0] + center[0], pos[1] + center[1], pos[2] + center[2]

    steps = 155
    samples = [radians(start + sweep * i/steps) for i in range(steps + 1)]
    offsets = (-86, -83, -63, -36, -10, 14, 40, 64, 83, 86)
    strip = [[point(a, across) for across in offsets] for a in samples]
    hot_edge = [min(c + n, 255) for c, n in zip(red, (28, 20, 16))]
    gradients = []
    panels = []
    for cell, (left, right) in enumerate(zip(strip, strip[1:])):
        paints = []
        for index, (near, far) in enumerate(zip(offsets, offsets[1:])):
            patch = left[index], right[index], right[index + 1], left[index + 1]
            edge = index in (0, len(offsets) - 2)
            offset = (near + far + 172) / 344
            paints.append(f'<stop offset="{offset:.4f}" stop-color="{_surface_color(patch, hot_edge if edge else red)}"/>')
        x1, y1, _ = left[0]
        x2, y2, _ = left[-1]
        key = f"{name}{cell}"
        gradients.append(f'<linearGradient id="{key}" gradientUnits="userSpaceOnUse" x1="{x1:.2f}" y1="{y1:.2f}" '
                         f'x2="{x2:.2f}" y2="{y2:.2f}">{"".join(paints)}</linearGradient>')
        corners = (left[0], right[0], right[-1], left[-1])
        depth = sum(p[2] for p in corners) / 4
        paint = f"url(#{key})"
        panels.append((depth, _polygon(corners, paint, paint, .85)))
    return "".join(gradients), "".join(polygon for _, polygon in sorted(panels))


def _lacquer() -> str:
    # Each arc wraps over the other once. Clip the foreground crossing to keep the edge crisp.
    scarlet_defs, scarlet = _ribbon("red", (1285, 396, 19), (.55, -.43, -.38), -62, 280, .40, (220, 44, 36))
    wine_defs, wine = _ribbon("wine", (1419, 532, -12), (-.44, .54, .72), 83, 300, -1.12, (153, 26, 47))
    return f"""
      <defs>{scarlet_defs}{wine_defs}
      <radialGradient id="shadow"><stop stop-color="#702B34" stop-opacity=".15"/><stop offset="1" stop-color="#702B34" stop-opacity="0"/></radialGradient>
      <clipPath id="art"><rect x="850" width="750" height="900"/></clipPath>
      <clipPath id="crossing"><path d="M1285,223 L1600,217 L1600,592 L1370,440 Z"/></clipPath>
      <g id="wine-shape">{wine}</g>
      </defs><g clip-path="url(#art)">
      <ellipse cx="1340" cy="800" rx="470" ry="195" fill="url(#shadow)"/>
      <use href="#wine-shape"/>{scarlet}<use href="#wine-shape" clip-path="url(#crossing)"/></g>
      """


def cover_svg(duel: bool) -> str:
    """Return unlabelled 16:9 SVG art, leaving x < 850 clear for editable slide text."""
    background = "#FAF6ED" if duel else "#082F34"
    art = _lacquer() if duel else _glass()
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="1600" height="900" viewBox="0 0 1600 900">'
        f'<rect width="1600" height="900" fill="{background}"/>{art}</svg>'
    )
