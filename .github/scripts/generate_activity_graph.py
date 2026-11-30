import datetime
import json
import math
import os
import urllib.request

USERNAME = os.environ.get("GITHUB_USERNAME", "yathaarthj03-blip")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
OUTPUT_PATH = os.environ.get("OUTPUT_PATH", "dist/activity-graph.svg")
DAYS = 31


def fetch_contributions(username: str, token: str):
    query = """
    query($login: String!) {
      user(login: $login) {
        name
        contributionsCollection {
          contributionCalendar {
            totalContributions
            weeks {
              contributionDays {
                date
                contributionCount
              }
            }
          }
        }
      }
    }
    """
    payload = json.dumps({"query": query, "variables": {"login": username}}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "activity-graph-generator",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    if "errors" in data:
        raise RuntimeError(f"GraphQL error: {data['errors']}")

    user = data["data"]["user"]
    cal = user["contributionsCollection"]["contributionCalendar"]
    all_days = []
    for week in cal["weeks"]:
        for day in week["contributionDays"]:
            all_days.append((day["date"], int(day["contributionCount"])))

    all_days.sort(key=lambda x: x[0])
    recent = all_days[-DAYS:]
    display_name = user.get("name") or username
    return display_name, int(cal["totalContributions"]), recent


def smooth_path(points):
    if not points:
        return ""
    if len(points) == 1:
        return f"M {points[0][0]:.1f} {points[0][1]:.1f}"
    parts = [f"M {points[0][0]:.1f} {points[0][1]:.1f}"]
    for i in range(len(points) - 1):
        p0 = points[i - 1] if i > 0 else points[i]
        p1 = points[i]
        p2 = points[i + 1]
        p3 = points[i + 2] if i + 2 < len(points) else p2
        cp1x = p1[0] + (p2[0] - p0[0]) / 6.0
        cp1y = p1[1] + (p2[1] - p0[1]) / 6.0
        cp2x = p2[0] - (p3[0] - p1[0]) / 6.0
        cp2y = p2[1] - (p3[1] - p1[1]) / 6.0
        parts.append(f"C {cp1x:.1f} {cp1y:.1f}, {cp2x:.1f} {cp2y:.1f}, {p2[0]:.1f} {p2[1]:.1f}")
    return " ".join(parts)


def clamp_points(points, min_y, max_y):
    return [(x, max(min_y, min(max_y, y))) for x, y in points]


def build_svg(display_name: str, total_year: int, days):
    width, height = 1000, 320
    pad_left, pad_right = 68, 36
    pad_top, pad_bottom = 68, 52
    plot_w = width - pad_left - pad_right
    plot_h = height - pad_top - pad_bottom

    counts = [c for _, c in days]
    max_val = max(counts) if counts else 1
    if max_val <= 4:
        y_max = 4
        y_step = 1
    else:
        y_step = max(1, int(math.ceil(max_val / 4.0 / 2.0) * 2))
        y_max = y_step * 4

    n = len(days)
    pts = []
    for i, (_, c) in enumerate(days):
        x = pad_left + (plot_w * i / max(1, n - 1))
        y = pad_top + plot_h - (plot_h * c / max(1, y_max))
        pts.append((x, y))

    # Build smooth line clamped inside plot area so bezier never dips below baseline
    if len(pts) > 1:
        line_parts = [f"M {pts[0][0]:.1f} {pts[0][1]:.1f}"]
        base_y = pad_top + plot_h
        for i in range(len(pts) - 1):
            p0 = pts[i - 1] if i > 0 else pts[i]
            p1 = pts[i]
            p2 = pts[i + 1]
            p3 = pts[i + 2] if i + 2 < len(pts) else p2
            cp1x = p1[0] + (p2[0] - p0[0]) / 6.0
            cp1y = max(pad_top, min(base_y, p1[1] + (p2[1] - p0[1]) / 6.0))
            cp2x = p2[0] - (p3[0] - p1[0]) / 6.0
            cp2y = max(pad_top, min(base_y, p2[1] - (p3[1] - p1[1]) / 6.0))
            line_parts.append(f"C {cp1x:.1f} {cp1y:.1f}, {cp2x:.1f} {cp2y:.1f}, {p2[0]:.1f} {p2[1]:.1f}")
        line_d = " ".join(line_parts)
        area_d = f"{line_d} L {pts[-1][0]:.1f} {base_y:.1f} L {pts[0][0]:.1f} {base_y:.1f} Z"
    else:
        line_d = ""
        area_d = ""

    grid_lines = []
    for tick in range(0, y_max + 1, y_step):
        y = pad_top + plot_h - (plot_h * tick / max(1, y_max))
        grid_lines.append(
            f'<line x1="{pad_left}" y1="{y:.1f}" x2="{width - pad_right}" y2="{y:.1f}" '
            f'stroke="#2d2d30" stroke-width="1" stroke-dasharray="4 4" />'
        )
        grid_lines.append(
            f'<text x="{pad_left - 12}" y="{y + 4:.1f}" text-anchor="end" '
            f'fill="#aaaaaa" font-size="11" font-family="Segoe UI, Ubuntu, sans-serif">{tick}</text>'
        )

    x_labels = []
    for i, (d_str, _) in enumerate(days):
        if i % 5 == 0 or i == n - 1:
            dt = datetime.date.fromisoformat(d_str)
            label = dt.strftime("%b %d")
            x = pts[i][0]
            x_labels.append(
                f'<text x="{x:.1f}" y="{height - 20}" text-anchor="middle" '
                f'fill="#aaaaaa" font-size="11" font-family="Segoe UI, Ubuntu, sans-serif">{label}</text>'
            )

    dots = []
    for (x, y), (d_str, c) in zip(pts, days):
        r = 4.0 if c > 0 else 2.5
        fill = "#ffffff" if c > 0 else "#555558"
        stroke = "#F5C542" if c > 0 else "#2d2d30"
        dots.append(
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{fill}" stroke="{stroke}" stroke-width="2">'
            f'<title>{d_str}: {c} contributions</title></circle>'
        )

    recent_total = sum(counts)
    title = f"{display_name}'s Contribution Graph"
    subtitle = f"Last {n} Days: {recent_total} contributions  •  Past Year: {total_year} contributions"

    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="{title}">
  <defs>
    <linearGradient id="areaGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#F5C542" stop-opacity="0.38" />
      <stop offset="100%" stop-color="#F5C542" stop-opacity="0.02" />
    </linearGradient>
  </defs>
  <rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="10" fill="#1C1C1E" stroke="#2d2d30" />
  <text x="{pad_left}" y="34" fill="#F5C542" font-size="18" font-weight="700" font-family="Segoe UI, Ubuntu, sans-serif">{title}</text>
  <text x="{width - pad_right}" y="34" text-anchor="end" fill="#aaaaaa" font-size="12" font-family="Segoe UI, Ubuntu, sans-serif">{subtitle}</text>
  <g>{''.join(grid_lines)}</g>
  <path d="{area_d}" fill="url(#areaGrad)" />
  <path d="{line_d}" fill="none" stroke="#F5C542" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" />
  <g>{''.join(dots)}</g>
  <g>{''.join(x_labels)}</g>
</svg>
"""
    return svg


def main():
    if not TOKEN:
        raise SystemExit("GITHUB_TOKEN is required")
    display_name, total_year, recent = fetch_contributions(USERNAME, TOKEN)
    svg = build_svg(display_name, total_year, recent)
    os.makedirs(os.path.dirname(OUTPUT_PATH) or ".", exist_ok=True)
    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        f.write(svg)
    print(f"Generated {OUTPUT_PATH} ({len(recent)} days, {sum(c for _, c in recent)} recent, {total_year} yearly)")


if __name__ == "__main__":
    main()
