#!/usr/bin/env python3
"""Generate an Emerald Graphite animated SVG contribution graph for GitHub profile README.

Uses zero external dependencies. Fetches live public contributions from
https://github-contributions-api.jogruber.de/v4/<username>?y=last or reads a
local JSON snapshot via --input.
"""

from __future__ import annotations

import argparse
import json
import os
import urllib.request
from collections import defaultdict
from datetime import datetime
from pathlib import Path

MONTH_NAMES = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def fetch_contributions(username: str, input_path: str | None) -> dict:
    if input_path:
        with open(input_path, "r", encoding="utf-8") as f:
            return json.load(f)
    url = f"https://github-contributions-api.jogruber.de/v4/{username}?y=last"
    req = urllib.request.Request(url, headers={"User-Agent": "tahsin000-profile-graph"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def build_monthly_series(contributions: list[dict]) -> list[tuple[str, str, int]]:
    totals: dict[str, int] = defaultdict(int)
    for item in contributions:
        date_str = item.get("date", "")
        count = int(item.get("count", 0))
        if len(date_str) >= 7:
            totals[date_str[:7]] += count

    # Keep the latest 12 distinct months ending with the most recent month present.
    keys = sorted(totals.keys())[-12:]
    series: list[tuple[str, str, int]] = []
    for key in keys:
        year, month = key.split("-")
        label = MONTH_NAMES[int(month)]
        series.append((key, label, totals[key]))
    return series


def smooth_path(points: list[tuple[float, float]]) -> str:
    if not points:
        return ""
    if len(points) == 1:
        return f"M {points[0][0]:.2f} {points[0][1]:.2f}"
    # Catmull-Rom to cubic Bezier conversion clamped inside chart bounds.
    ys = [p[1] for p in points]
    y_max = max(ys)
    y_min = min(ys)
    parts = [f"M {points[0][0]:.2f} {points[0][1]:.2f}"]
    n = len(points)
    for i in range(n - 1):
        p0 = points[i - 1] if i > 0 else points[i]
        p1 = points[i]
        p2 = points[i + 1]
        p3 = points[i + 2] if i + 2 < n else points[i + 1]
        c1x = p1[0] + (p2[0] - p0[0]) / 6.0
        c1y = max(y_min - 8, min(y_max, p1[1] + (p2[1] - p0[1]) / 6.0))
        c2x = p2[0] - (p3[0] - p1[0]) / 6.0
        c2y = max(y_min - 8, min(y_max, p2[1] - (p3[1] - p1[1]) / 6.0))
        parts.append(f"C {c1x:.2f} {c1y:.2f}, {c2x:.2f} {c2y:.2f}, {p2[0]:.2f} {p2[1]:.2f}")
    return " ".join(parts)


def render_svg(data: dict, username: str) -> str:
    contributions = data.get("contributions", [])
    series = build_monthly_series(contributions)
    total_year = int(data.get("total", {}).get("lastYear", sum(c.get("count", 0) for c in contributions)))
    active_days = sum(1 for c in contributions if int(c.get("count", 0)) > 0)

    max_month_key, max_month_label, max_val = max(series, key=lambda x: x[2]) if series else ("", "-", 0)
    # Round Y axis max to a clean multiple of 20 so 4-interval ticks are exact integers.
    y_axis_max = max(20, ((max_val + 19) // 20) * 20)
    if y_axis_max == max_val:
        y_axis_max += 20

    w, h = 1000, 300
    pad_left, pad_right = 68, 44
    pad_top, pad_bottom = 84, 52
    plot_w = w - pad_left - pad_right
    plot_h = h - pad_top - pad_bottom
    baseline_y = pad_top + plot_h

    count = max(1, len(series) - 1)
    points: list[tuple[float, float]] = []
    for idx, (_, _, val) in enumerate(series):
        x = pad_left + (idx / count) * plot_w
        y = baseline_y - (val / y_axis_max) * plot_h
        points.append((x, y))

    line_d = smooth_path(points)
    area_d = f"{line_d} L {points[-1][0]:.2f} {baseline_y:.2f} L {points[0][0]:.2f} {baseline_y:.2f} Z"

    # Horizontal gridlines (4 intervals)
    grid_lines = []
    for i in range(5):
        frac = i / 4.0
        y = baseline_y - frac * plot_h
        val = int(round(frac * y_axis_max))
        opacity = "0.28" if i == 0 else "0.14"
        grid_lines.append(
            f'<line x1="{pad_left}" y1="{y:.1f}" x2="{w - pad_right}" y2="{y:.1f}" '
            f'stroke="#6EF0C0" stroke-opacity="{opacity}" stroke-width="1"'
            + ("" if i == 0 else ' stroke-dasharray="4 6"')
            + "/>"
        )
        grid_lines.append(
            f'<text x="{pad_left - 14}" y="{y + 4:.1f}" text-anchor="end" fill="#CFDCE4" '
            f'opacity="0.72" font-size="11" font-weight="500">{val}</text>'
        )

    # X-axis labels + data nodes
    x_labels = []
    nodes = []
    for idx, ((_, label, val), (x, y)) in enumerate(zip(series, points)):
        is_peak = val == max_val and val > 0
        x_labels.append(
            f'<text x="{x:.1f}" y="{baseline_y + 24:.1f}" text-anchor="middle" '
            f'fill="{"#6EF0C0" if is_peak else "#CFDCE4"}" '
            f'opacity="{"1" if is_peak else "0.78"}" '
            f'font-size="11" font-weight="{"700" if is_peak else "500"}">{label}</text>'
        )
        if is_peak:
            nodes.append(
                f'<circle cx="{x:.1f}" cy="{y:.1f}" r="11" fill="url(#peakHalo)">'
                f'<animate attributeName="opacity" values="0.45;0.95;0.45" dur="3.4s" repeatCount="indefinite"/></circle>'
                f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4.2" fill="#C9FBE6" stroke="#04120E" stroke-width="1.5"/>'
                f'<text x="{x:.1f}" y="{y - 12:.1f}" text-anchor="middle" fill="#FFFFFF" '
                f'font-size="11.5" font-weight="700">{val}</text>'
            )
        else:
            nodes.append(
                f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.2" fill="#6EF0C0" stroke="#04120E" stroke-width="1.2"/>'
            )

    updated = contributions[-1]["date"] if contributions else datetime.utcnow().strftime("%Y-%m-%d")
    meta_text = f"{total_year} public contributions  ·  {active_days} active days  ·  Peak: {max_val} ({max_month_label})"

    return f'''<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none" xmlns="http://www.w3.org/2000/svg">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="{w}" y2="{h}" gradientUnits="userSpaceOnUse">
      <stop offset="0" stop-color="#04120E"/>
      <stop offset="0.48" stop-color="#06190F"/>
      <stop offset="1" stop-color="#072019"/>
    </linearGradient>
    <radialGradient id="glowL" cx="0.1" cy="0.95" r="0.48">
      <stop offset="0" stop-color="#1FC98D" stop-opacity="0.22"/>
      <stop offset="1" stop-color="#04120E" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="glowR" cx="0.88" cy="0.15" r="0.4">
      <stop offset="0" stop-color="#6EF0C0" stop-opacity="0.16"/>
      <stop offset="1" stop-color="#04120E" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="areaFill" x1="0" y1="{pad_top}" x2="0" y2="{baseline_y}" gradientUnits="userSpaceOnUse">
      <stop offset="0" stop-color="#1FC98D" stop-opacity="0.42"/>
      <stop offset="0.55" stop-color="#0F6B4F" stop-opacity="0.20"/>
      <stop offset="1" stop-color="#04120E" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="lineGrad" x1="{pad_left}" y1="0" x2="{w - pad_right}" y2="0" gradientUnits="userSpaceOnUse">
      <stop offset="0" stop-color="#0F6B4F"/>
      <stop offset="0.35" stop-color="#1FC98D"/>
      <stop offset="0.72" stop-color="#6EF0C0"/>
      <stop offset="1" stop-color="#1FC98D"/>
    </linearGradient>
    <linearGradient id="borderGrad" x1="0" y1="0" x2="{w}" y2="{h}" gradientUnits="userSpaceOnUse">
      <stop offset="0" stop-color="#6EF0C0" stop-opacity="0.52"/>
      <stop offset="0.5" stop-color="#0F6B4F" stop-opacity="0.38"/>
      <stop offset="1" stop-color="#6EF0C0" stop-opacity="0.48"/>
    </linearGradient>
    <linearGradient id="glint" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0" stop-color="#6EF0C0" stop-opacity="0"/>
      <stop offset="0.5" stop-color="#FFFFFF" stop-opacity="0.9"/>
      <stop offset="1" stop-color="#6EF0C0" stop-opacity="0"/>
    </linearGradient>
    <radialGradient id="peakHalo" cx="0.5" cy="0.5" r="0.5">
      <stop offset="0" stop-color="#6EF0C0" stop-opacity="0.9"/>
      <stop offset="1" stop-color="#1FC98D" stop-opacity="0"/>
    </radialGradient>
    <clipPath id="clip">
      <rect x="0.75" y="0.75" width="{w - 1.5}" height="{h - 1.5}" rx="14"/>
    </clipPath>
  </defs>

  <g clip-path="url(#clip)" font-family="Inter, -apple-system, BlinkMacSystemFont, 'Segoe UI', Arial, sans-serif">
    <rect width="{w}" height="{h}" fill="url(#bg)"/>
    <rect width="{w}" height="{h}" fill="url(#glowL)"/>
    <rect width="{w}" height="{h}" fill="url(#glowR)"/>
    <rect width="{w}" height="64" fill="#FFFFFF" fill-opacity="0.028"/>

    <!-- Header -->
    <circle cx="32" cy="30" r="4" fill="#6EF0C0">
      <animate attributeName="opacity" values="0.4;1;0.4" dur="3.2s" repeatCount="indefinite"/>
    </circle>
    <text x="46" y="34" fill="#F5F7FA" font-size="16" font-weight="800" letter-spacing="-0.2">Contribution Graph</text>
    <text x="46" y="53" fill="#CFDCE4" opacity="0.82" font-size="11.5" font-weight="500">{meta_text}</text>
    <text x="{w - 30}" y="34" text-anchor="end" fill="#6EF0C0" opacity="0.85" font-size="10.5" font-weight="700" letter-spacing="1.2">@{username.upper()}  ·  LAST 12 MONTHS</text>
    <text x="{w - 30}" y="53" text-anchor="end" fill="#CFDCE4" opacity="0.55" font-size="10" font-weight="500">Updated {updated}</text>

    <!-- Grid -->
    {"".join(grid_lines)}

    <!-- Area & Line -->
    <path d="{area_d}" fill="url(#areaFill)"/>
    <path d="{line_d}" fill="none" stroke="url(#lineGrad)" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>
    <path d="{line_d}" fill="none" stroke="#C9FBE6" stroke-width="2.4" stroke-linecap="round" stroke-dasharray="110 1200" opacity="0.88">
      <animate attributeName="stroke-dashoffset" from="1310" to="0" dur="6.8s" repeatCount="indefinite"/>
    </path>

    <!-- Data Nodes & X Labels -->
    {"".join(nodes)}
    {"".join(x_labels)}

    <!-- Glossy top edge sheen -->
    <line x1="18" y1="0.8" x2="{w - 18}" y2="0.8" stroke="#FFFFFF" stroke-opacity="0.24" stroke-width="0.9"/>
    <rect x="-180" y="0" width="180" height="1.5" fill="url(#glint)">
      <animate attributeName="x" from="-180" to="{w}" dur="7.5s" repeatCount="indefinite"/>
    </rect>
  </g>

  <rect x="0.75" y="0.75" width="{w - 1.5}" height="{h - 1.5}" rx="14" stroke="url(#borderGrad)" stroke-width="1" fill="none"/>
</svg>
'''


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate Emerald Graphite GitHub activity graph SVG.")
    parser.add_argument("--username", default="tahsin000")
    parser.add_argument("--input", dest="input_path", default=None)
    parser.add_argument("--output", default="assets/activity-graph.svg")
    args = parser.parse_args()

    data = fetch_contributions(args.username, args.input_path)
    svg = render_svg(data, args.username)
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(svg, encoding="utf-8")
    print(f"Wrote {out} ({len(svg)} bytes)")


if __name__ == "__main__":
    main()
