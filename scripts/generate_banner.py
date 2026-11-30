#!/usr/bin/env python3
"""
Generates profile-banner.svg for Shambhavi's GitHub profile README.

  * time of day (in BANNER_TZ)   -> moon / rising sun / high sun / setting sun + sky colours
  * today's GitHub contributions -> sleepy sloth (0), working sloth (1..TIRED_AT-1), exhausted sloth (>= TIRED_AT)

Local test (no token needed):
  MOCK_COUNT=3 MOCK_HOUR=14 python3 scripts/generate_banner.py
"""
import html
import json
import os
import random
import sys
import urllib.request
import urllib.error
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

NAME = "Shambhavi"
TZ_NAME = os.environ.get("BANNER_TZ", "Asia/Kolkata")
USER = os.environ.get("GH_USER") or os.environ.get("GITHUB_REPOSITORY_OWNER")
TOKEN = os.environ.get("GH_PAT") or os.environ.get("GITHUB_TOKEN")
TIRED_AT = int(os.environ.get("TIRED_AT", "6"))      # this many contributions today = exhausted sloth
OUT = os.environ.get("BANNER_OUT", "profile-banner.svg")

W, H = 900, 360
FONT = "ui-monospace,SFMono-Regular,Menlo,Consolas,monospace"

PHRASES = ["I build things for the web.", "Ideas in progress.","Code is just another creative medium.","Currently learning something new."]
CHIPS_ROW1 = ["JavaScript", "React", "Python", "Docker", "Git"]
CHIPS_ROW2 = ["SonarQube", "Supabase", "MERN Stack", "Kubernetes", "TypeScript"]


# ----------------------------------------------------------------- data
def fetch_today(now):
    """Fetch today's count from the daily squares in GitHub's contribution graph.

    The date boundary is midnight in BANNER_TZ, not the last 24 hours.
    """
    if not USER:
        raise RuntimeError("GH_USER is not set. Set it to your GitHub username.")
    if not TOKEN:
        raise RuntimeError("Neither GH_PAT nor GITHUB_TOKEN is set.")

    # Start of today in the configured timezone. Convert both boundaries to UTC
    # for GitHub's GraphQL DateTime arguments.
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    fmt = "%Y-%m-%dT%H:%M:%SZ"
    query = """
    query($login: String!, $from: DateTime!, $to: DateTime!) {
      user(login: $login) {
        contributionsCollection(from: $from, to: $to) {
          contributionCalendar {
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

    body = json.dumps({
        "query": query,
        "variables": {
            "login": USER,
            "from": start.astimezone(timezone.utc).strftime(fmt),
            "to": now.astimezone(timezone.utc).strftime(fmt),
        },
    }).encode("utf-8")

    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=body,
        headers={
            "Authorization": f"Bearer {TOKEN}",
            "Content-Type": "application/json",
            "User-Agent": "profile-banner",
        },
    )

    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            data = json.load(response)
    except urllib.error.HTTPError as exc:
        details = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(
            f"GitHub API returned HTTP {exc.code}: {details}"
        ) from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Could not reach GitHub API: {exc.reason}") from exc

    if data.get("errors"):
        raise RuntimeError(f"GitHub GraphQL error: {data['errors']}")

    user_data = data.get("data", {}).get("user")
    if not user_data:
        raise RuntimeError(
            f"GitHub user {USER!r} was not found or is not accessible."
        )

    weeks = user_data["contributionsCollection"]["contributionCalendar"]["weeks"]
    today = now.date().isoformat()

    for week in weeks:
        for day in week["contributionDays"]:
            if day["date"] == today:
                count = day["contributionCount"]
                print(f"GitHub contribution graph: {today} = {count}")
                return count

    # If GitHub returns no day for the requested date, treat it as zero.
    print(f"GitHub contribution graph: no entry for {today}; using 0")
    return 0


def phase_for(hour):
    if hour >= 20 or hour < 5:
        return "night"
    if hour < 11:
        return "morning"      # rising sun
    if hour < 16:
        return "afternoon"    # high sun
    return "evening"          # setting sun


def mood_for(count):
    if count == 0:
        return "sleepy"
    if count < TIRED_AT:
        return "working"
    return "tired"


# ----------------------------------------------------------------- palettes
PAL = {
    "night": dict(sky=[(0, "#090a2a"), (.6, "#1a1647"), (1, "#33206b")], hills=("#1b1a4b", "#120f33"),
                  stars=(60, 1.0), cloud=.07, chip=("#ffffff", .14, .35, "#fff7e6"),
                  title="#fff7e6", typed="#ffd9a0", leaf="#1f5a45", trunk="#2a1a10"),
    "morning": dict(sky=[(0, "#2b3a7a"), (.5, "#d9779a"), (1, "#ffd29a")], hills=("#5a3f7e", "#3a2a5e"),
                    stars=(14, .45), cloud=.22, chip=("#ffffff", .16, .4, "#fff7e6"),
                    title="#fff7e6", typed="#ffe9b8", leaf="#3fa66a", trunk="#4b2f1d",
                    sun=("#fff4c9", "#ffc268"), sun_y=(292, -24), sun_r=50),
    "afternoon": dict(sky=[(0, "#155fb8"), (.55, "#3d9be0"), (1, "#a9dcff")], hills=("#3f9a64", "#2b7a4d"),
                      stars=(0, 0), cloud=.6, chip=("#0a3060", .38, .5, "#ffffff"),
                      title="#ffffff", typed="#fffbe0", leaf="#2f9a5e", trunk="#5b3a22",
                      sun=("#fffbe0", "#ffe066"), sun_y=(80, -10), sun_r=36),
    "evening": dict(sky=[(0, "#1a1647"), (.55, "#5a2a86"), (.85, "#e8506e"), (1, "#ffb26b")],
                    hills=("#3a1d63", "#241148"), stars=(30, .8), cloud=.18,
                    chip=("#ffffff", .14, .35, "#fff7e6"),
                    title="#fff7e6", typed="#ffd9a0", leaf="#3fa66a", trunk="#3a2216",
                    sun=("#fff2c9", "#ff9a5c"), sun_y=(288, 16), sun_r=50),
}

SUN_X = 660


# ----------------------------------------------------------------- pieces
def typing_clips(char_w=15.6, left=48, T=15.0):
    """Clip rects + cursor that 'type' each phrase in turn (pure SMIL, no JS)."""
    win = T / len(PHRASES)
    defs, cursor_ev, texts = [], [], []
    for i, p in enumerate(PHRASES):
        n, start = len(p), i * win
        ev = [(0.0, 0.0)] if start == 0 else [(0.0, 0.0), (start, 0.0)]
        for s in range(1, n + 1):
            ev.append((start + 0.2 + 1.9 * s / n, s * char_w))
        ev.append((start + win - 0.5, 0.0))
        ks = ";".join(f"{t / T:.4f}" for t, _ in ev)
        vs = ";".join(f"{v:.1f}" for _, v in ev)
        defs.append(f'<clipPath id="c{i}"><rect x="{left}" y="100" height="48" width="0">'
                    f'<animate attributeName="width" calcMode="discrete" dur="{T}s" repeatCount="indefinite" '
                    f'keyTimes="{ks}" values="{vs}"/></rect></clipPath>')
        texts.append((i, p, n))
        cursor_ev += [(t, v) for t, v in ev]
    seen = {}
    for t, v in cursor_ev:
        seen[round(t, 4)] = v
    ev = sorted(seen.items())
    ks = ";".join(f"{t / T:.4f}" for t, _ in ev)
    vs = ";".join(f"{left + v:.1f}" for _, v in ev)
    return defs, texts, ks, vs


def stars(n, peak):
    rnd = random.Random(7)
    out = []
    for _ in range(n):
        x, y, r = rnd.uniform(10, 890), rnd.uniform(8, 200), rnd.choice([0.9, 1.2, 1.6])
        d, b = rnd.uniform(1.8, 4.5), rnd.uniform(0, 3)
        out.append(f'<circle cx="{x:.0f}" cy="{y:.0f}" r="{r}" fill="#fff"><animate attributeName="opacity" '
                   f'values="{peak * .15:.2f};{peak:.2f};{peak * .15:.2f}" dur="{d:.1f}s" begin="-{b:.1f}s" repeatCount="indefinite"/></circle>')
    return "\n".join(out)


def sun_svg(P):
    inner, outer = P["sun"]
    r = P["sun_r"]
    base, delta = P["sun_y"]
    rays = "".join(
        f'<line x1="{(r + 9):.0f}" y1="0" x2="{(r + 24):.0f}" y2="0" transform="rotate({a})"/>' for a in range(0, 360, 30))
    return f'''<g transform="translate({SUN_X} {base})">
<animateTransform attributeName="transform" type="translate" additive="sum" values="0 0;0 {delta};0 0" dur="12s" repeatCount="indefinite" calcMode="spline" keyTimes="0;.5;1" keySplines=".4 0 .6 1;.4 0 .6 1"/>
<circle r="{r * 1.9:.0f}" fill="{outer}" opacity=".22"><animate attributeName="opacity" values=".16;.3;.16" dur="5s" repeatCount="indefinite"/></circle>
<g stroke="{outer}" stroke-width="4" stroke-linecap="round" opacity=".8"><animateTransform attributeName="transform" type="rotate" values="0;360" dur="40s" repeatCount="indefinite"/>{rays}</g>
<circle r="{r}" fill="url(#sun)"/>
</g>'''


def moon_svg():
    """Crescent drawn as a plain path (no mask), so it renders the same everywhere."""
    import math
    cx, cy, R = SUN_X, 80, 34          # outer circle
    ix, iy, r = SUN_X + 17, 72, 33     # circle that is cut away
    d = math.hypot(ix - cx, iy - cy)
    a = (R * R - r * r + d * d) / (2 * d)
    h = math.sqrt(R * R - a * a)
    mx, my = cx + a * (ix - cx) / d, cy + a * (iy - cy) / d
    p1 = (mx + h * (iy - cy) / d, my - h * (ix - cx) / d)
    p2 = (mx - h * (iy - cy) / d, my + h * (ix - cx) / d)
    path = (f"M{p1[0]:.1f} {p1[1]:.1f} A{R} {R} 0 1 0 {p2[0]:.1f} {p2[1]:.1f} "
            f"A{r} {r} 0 1 1 {p1[0]:.1f} {p1[1]:.1f}Z")
    return f'''<g><animateTransform attributeName="transform" type="translate" values="0 0;0 -6;0 0" dur="9s" repeatCount="indefinite" calcMode="spline" keyTimes="0;.5;1" keySplines=".4 0 .6 1;.4 0 .6 1"/>
<circle cx="{cx}" cy="{cy}" r="62" fill="#f5f0d8" opacity=".10"/>
<path d="{path}" fill="#f5f0d8"/></g>'''


def sloth(mood):
    """Sloth sitting on a branch. Origin (0,0) = top of the branch."""
    fur, fur_d, belly, face, patch, ink = "#8a6a4f", "#6e533c", "#b8987a", "#d2b894", "#3f2d20", "#2a1d14"
    amp, dur = {"sleepy": (1.5, 7), "working": (1.2, 4.5), "tired": (3, 6)}[mood]
    g = [f'<g transform="translate(800 205)"><g>'
         f'<animateTransform attributeName="transform" type="rotate" values="{-amp} 0 0;{amp} 0 0;{-amp} 0 0" '
         f'dur="{dur}s" repeatCount="indefinite" calcMode="spline" keyTimes="0;.5;1" keySplines=".4 0 .6 1;.4 0 .6 1"/>']
    breathe = {"sleepy": ("34;37;34", "5s"), "working": ("34;35;34", "3s"), "tired": ("34;36;34", "2s")}[mood]
    g.append(f'<ellipse cx="0" cy="-30" rx="30" ry="34" fill="{fur}"><animate attributeName="ry" values="{breathe[0]}" dur="{breathe[1]}" repeatCount="indefinite"/></ellipse>')
    g.append(f'<ellipse cx="0" cy="-26" rx="19" ry="24" fill="{belly}"/>')
    for sx in (-1, 1):
        g.append(f'<ellipse cx="{sx * 17}" cy="-3" rx="11" ry="8" fill="{fur_d}"/>')
        g.append(f'<ellipse cx="{sx * 20}" cy="8" rx="7" ry="10" fill="{fur_d}"/>')
        for k in (-3, 0, 3):
            g.append(f'<line x1="{sx * 20 + k}" y1="15" x2="{sx * 20 + k}" y2="21" stroke="#e8dcc8" stroke-width="1.6" stroke-linecap="round"/>')

    if mood == "sleepy":
        for sx in (-1, 1):
            g.append(f'<path d="M{sx * 24} -44 C{sx * 32} -24 {sx * 12} -14 0 -20" stroke="{fur_d}" stroke-width="9" stroke-linecap="round" fill="none"/>')
    else:
        err = mood == "tired"
        line_cols = ["#ff7a7a", "#ffb3b3", "#ff7a7a"] if err else ["#7ad7f0", "#ffd27a", "#9be59b"]
        g.append('<rect x="-26" y="-46" width="52" height="34" rx="4" fill="#2b2d42"/>')
        g.append('<rect x="-22" y="-42" width="44" height="26" rx="2" fill="#1b1f33"/>')
        for i, c in enumerate(line_cols):
            w = 30 - i * 6
            g.append(f'<rect x="-18" y="{-38 + i * 7}" width="{w}" height="3" rx="1.5" fill="{c}">'
                     f'<animate attributeName="width" values="{w * .4:.0f};{w};{w * .6:.0f};{w}" dur="{2 + i * .7:.1f}s" repeatCount="indefinite"/></rect>')
        g.append('<rect x="-32" y="-12" width="64" height="5" rx="2.5" fill="#9aa0b5"/>')
        if mood == "working":
            for sx, d in ((-1, 0), (1, .15)):
                g.append(f'<path d="M{sx * 24} -44 C{sx * 36} -30 {sx * 28} -16 {sx * 14} -10" stroke="{fur_d}" stroke-width="9" stroke-linecap="round" fill="none"/>')
                g.append(f'<circle cx="{sx * 14}" cy="-10" r="5.5" fill="{fur_d}"><animate attributeName="cy" values="-10;-14;-10" dur=".5s" begin="{d}s" repeatCount="indefinite"/></circle>')
        else:
            g.append(f'<path d="M-24 -44 C-38 -30 -38 -14 -34 -2" stroke="{fur_d}" stroke-width="9" stroke-linecap="round" fill="none"/>')
            g.append(f'<path d="M24 -44 C36 -46 38 -40 36 -34" stroke="{fur_d}" stroke-width="9" stroke-linecap="round" fill="none"/>')
            g.append('<rect x="34" y="-48" width="16" height="16" rx="3" fill="#f5f3ff"/>')
            g.append('<path d="M50 -44 C58 -44 58 -35 50 -35" stroke="#f5f3ff" stroke-width="3" fill="none"/>')
            g.append('<rect x="36" y="-46" width="12" height="4" fill="#7a4a2b"/>')
            g.append(f'<circle cx="36" cy="-34" r="5" fill="{fur_d}"/>')
            for i, dx in enumerate((38, 44)):
                g.append(f'<path d="M{dx} -52 q-4 -6 0 -11 q4 -5 0 -10" stroke="#fff" stroke-width="2" fill="none" stroke-linecap="round" opacity="0">'
                         f'<animate attributeName="opacity" values="0;.7;0" dur="2.4s" begin="{i * .8}s" repeatCount="indefinite"/></path>')

    tilt = {"sleepy": "rotate(9 0 -48)", "working": "rotate(0 0 -48)", "tired": "rotate(-12 0 -48)"}[mood]
    g.append(f'<g transform="{tilt}">')
    g.append(f'<circle cx="0" cy="-66" r="23" fill="{face}"/>')
    for sx in (-1, 1):
        g.append(f'<ellipse cx="{sx * 9}" cy="-66" rx="7.5" ry="5" fill="{patch}" transform="rotate({sx * 25} {sx * 9} -66)"/>')
    if mood == "sleepy":
        for sx in (-1, 1):
            g.append(f'<path d="M{sx * 9 - 4} -67 Q{sx * 9} -62 {sx * 9 + 4} -67" stroke="#f3e9d6" stroke-width="1.8" fill="none" stroke-linecap="round"/>')
        mouth = '<path d="M-4 -51 Q0 -48 4 -51" stroke="#2a1d14" stroke-width="1.6" fill="none" stroke-linecap="round"/>'
    elif mood == "working":
        for sx in (-1, 1):
            g.append(f'<circle cx="{sx * 9}" cy="-66" r="2.6" fill="#fff"><animate attributeName="ry" values="2.6;2.6;0.3;2.6" keyTimes="0;.9;.95;1" dur="4s" repeatCount="indefinite"/></circle>')
            g.append(f'<circle cx="{sx * 9}" cy="-66" r="1.2" fill="{ink}"/>')
            g.append(f'<circle cx="{sx * 9}" cy="-66" r="9" fill="#9fd8ff" fill-opacity=".15" stroke="#f5f5f5" stroke-width="1.6"/>')
        g.append('<line x1="-1" y1="-66" x2="1" y2="-66" stroke="#f5f5f5" stroke-width="1.6"/>')
        mouth = '<path d="M-5 -51 Q0 -47 5 -51" stroke="#2a1d14" stroke-width="1.6" fill="none" stroke-linecap="round"/>'
    else:
        for sx in (-1, 1):
            g.append(f'<path d="M{sx * 9 - 4} -65 L{sx * 9 + 4} {-67 if sx < 0 else -63}" stroke="#f3e9d6" stroke-width="1.8" stroke-linecap="round"/>')
            g.append(f'<path d="M{sx * 9 - 5} -60 Q{sx * 9} -56 {sx * 9 + 5} -60" stroke="#6b4f8f" stroke-width="1.6" fill="none" stroke-linecap="round"/>')
        mouth = '<path d="M-7 -51 Q-3.5 -54 0 -51 T7 -51" stroke="#2a1d14" stroke-width="1.6" fill="none" stroke-linecap="round"/>'
    g.append(f'<ellipse cx="0" cy="-58" rx="4" ry="3" fill="{ink}"/>')
    g.append(mouth)
    g.append('</g>')

    if mood == "sleepy":
        for i, (ch, fs) in enumerate((("z", 13), ("Z", 17), ("Z", 21))):
            g.append(f'<text x="22" y="-86" font-family="{FONT}" font-weight="700" font-size="{fs}" fill="#fff" opacity="0">{ch}'
                     f'<animateTransform attributeName="transform" type="translate" values="0 0;16 -30" dur="4.5s" begin="{i * 1.5}s" repeatCount="indefinite"/>'
                     f'<animate attributeName="opacity" values="0;.95;0" dur="4.5s" begin="{i * 1.5}s" repeatCount="indefinite"/></text>')
    if mood == "tired":
        for i in range(2):
            g.append(f'<path d="M26 -78 q-4 7 0 10 q4 -3 0 -10z" fill="#8fd3ff" opacity="0">'
                     f'<animateTransform attributeName="transform" type="translate" values="0 0;4 26" dur="2.2s" begin="{i * 1.1}s" repeatCount="indefinite"/>'
                     f'<animate attributeName="opacity" values="0;.95;0" dur="2.2s" begin="{i * 1.1}s" repeatCount="indefinite"/></path>')
    g.append('</g></g>')
    return "\n".join(g)


def tree(P):
    out = [f'<rect x="868" y="192" width="26" height="180" rx="6" fill="{P["trunk"]}"/>',
           f'<path d="M884 206 Q830 196 732 208" stroke="{P["trunk"]}" stroke-width="10" stroke-linecap="round" fill="none"/>']
    for x, y, rx, ry, rot in [(880, 186, 30, 16, -15), (858, 176, 22, 12, 20), (748, 203, 14, 7, -25), (760, 213, 12, 6, 30), (840, 215, 12, 6, -20)]:
        out.append(f'<ellipse cx="{x}" cy="{y}" rx="{rx}" ry="{ry}" fill="{P["leaf"]}" transform="rotate({rot} {x} {y})"/>')
    return "\n".join(out)


# ----------------------------------------------------------------- compose
def build(phase, mood, count):
    P = PAL[phase]
    defs, texts, cks, cvs = typing_clips()
    sky = "".join(f'<stop offset="{o}" stop-color="{c}"/>' for o, c in P["sky"])
    sun_grad = ""
    if "sun" in P:
        sun_grad = f'<radialGradient id="sun"><stop offset="0" stop-color="{P["sun"][0]}"/><stop offset="1" stop-color="{P["sun"][1]}"/></radialGradient>'
    flame = '<linearGradient id="flame" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#fff2c9"/><stop offset="1" stop-color="#ff5c5c" stop-opacity="0"/></linearGradient>'

    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" '
         f'aria-label="Animated banner for {NAME}: {phase} sky, a {mood} sloth, {count} contributions today">',
         f'<defs><linearGradient id="sky" x1="0" y1="0" x2="0" y2="1">{sky}</linearGradient>{sun_grad}{flame}',
         f'<clipPath id="round"><rect width="{W}" height="{H}" rx="18"/></clipPath>', *defs, '</defs>',
         '<g clip-path="url(#round)">', f'<rect width="{W}" height="{H}" fill="url(#sky)"/>']

    if P["stars"][0]:
        o.append(stars(*P["stars"]))
    if phase == "night":
        o.append(moon_svg())
        o.append('<line x1="0" y1="0" x2="-70" y2="28" stroke="#fff" stroke-width="2" stroke-linecap="round" opacity="0">'
                 '<animateTransform attributeName="transform" type="translate" values="520 30;300 120" dur="12s" begin="3s" repeatCount="indefinite"/>'
                 '<animate attributeName="opacity" values="0;1;0;0" keyTimes="0;.04;.08;1" dur="12s" begin="3s" repeatCount="indefinite"/></line>')
    else:
        o.append(sun_svg(P))

    for y, w, dur, b in [(70, 90, 40, 0), (120, 60, 55, -20), (40, 70, 48, -33)]:
        o.append(f'<g opacity="{P["cloud"]}" fill="#fff"><ellipse cx="0" cy="{y}" rx="{w}" ry="9"/>'
                 f'<ellipse cx="{w * .4:.0f}" cy="{y - 6}" rx="{w * .5:.0f}" ry="9"/>'
                 f'<animateTransform attributeName="transform" type="translate" values="-150 0;1050 0" dur="{dur}s" begin="{b}s" repeatCount="indefinite"/></g>')

    h1, h2 = P["hills"]
    o.append(f'<path d="M0 310 C120 280 220 300 330 292 S560 272 680 298 S820 288 900 280 V360 H0Z" fill="{h1}"/>')
    o.append(f'<path d="M0 338 C150 312 260 332 380 324 S620 306 760 330 S860 324 900 320 V360 H0Z" fill="{h2}"/>')

    o.append(tree(P))
    o.append(sloth(mood))

    # rocket
    o.append('<g><animateMotion dur="11s" repeatCount="indefinite" rotate="auto" path="M -80 250 C 150 70, 330 290, 520 140 S 780 40, 990 180"/>'
             '<g><animateTransform attributeName="transform" type="translate" values="0 0;0 -3;0 0" dur=".5s" repeatCount="indefinite"/>'
             '<path d="M-30 0 L-62 0" stroke="url(#flame)" stroke-width="10" stroke-linecap="round"><animate attributeName="d" values="M-30 0 L-62 0;M-30 0 L-78 0;M-30 0 L-58 0;M-30 0 L-62 0" dur=".35s" repeatCount="indefinite"/></path>'
             '<path d="M-30 -9 L-48 -20 L-40 0 L-48 20 L-30 9Z" fill="#ff5c5c"/>'
             '<path d="M-34 0 C-34 -14 0 -16 26 0 C0 16 -34 14 -34 0Z" fill="#f5f3ff"/>'
             '<path d="M26 0 C14 -8 8 -11 0 -12 C14 -14 22 -8 26 0 C22 8 14 14 0 12 C8 11 14 8 26 0Z" fill="#ff5c5c"/>'
             '<circle cx="-2" cy="0" r="6.5" fill="#7ad7f0" stroke="#1a1647" stroke-width="2"/><circle cx="-4" cy="-2" r="1.8" fill="#fff"/></g>')
    for k in range(6):
        o.append(f'<circle r="{3 + k % 3}" cy="{(k % 3 - 1) * 4}" fill="#ffd27a"><animate attributeName="cx" values="-40;-120" dur="1.2s" begin="-{k * .2:.1f}s" repeatCount="indefinite"/>'
                 f'<animate attributeName="opacity" values="0.9;0" dur="1.2s" begin="-{k * .2:.1f}s" repeatCount="indefinite"/></circle>')
    o.append('</g>')

    # headline + typing
    o.append(f'<text x="48" y="78" font-family="{FONT}" font-size="40" font-weight="700" fill="{P["title"]}">Hi, I\'m {html.escape(NAME)}</text>')
    for i, p, n in texts:
        o.append(f'<text clip-path="url(#c{i})" x="48" y="130" font-family="{FONT}" font-size="26" fill="{P["typed"]}" '
                 f'textLength="{n * 15.6:.1f}" lengthAdjust="spacingAndGlyphs">{html.escape(p)}</text>')
    o.append(f'<rect x="48" y="104" width="3" height="38" rx="1.5" fill="{P["title"]}">'
             f'<animate attributeName="x" calcMode="discrete" dur="15s" repeatCount="indefinite" keyTimes="{cks}" values="{cvs}"/>'
             f'<animate attributeName="opacity" values="1;1;0;0" keyTimes="0;.5;.5;1" dur=".9s" repeatCount="indefinite" calcMode="discrete"/></rect>')

    # chips
    cf, co, cs, ct = P["chip"]
    for row, (labels, y) in enumerate(((CHIPS_ROW1, 160), (CHIPS_ROW2, 198))):
        x = 48
        for j, name in enumerate(labels):
            w = len(name) * 9 + 22
            b = (row * 5 + j) * .4
            o.append(f'<g><rect x="{x}" y="{y}" width="{w}" height="28" rx="14" fill="{cf}" fill-opacity="{co}" stroke="#fff" stroke-opacity="{cs}"/>'
                     f'<text x="{x + w / 2}" y="{y + 19}" text-anchor="middle" font-family="{FONT}" font-size="13" fill="{ct}">{name}</text>'
                     f'<animateTransform attributeName="transform" type="translate" values="0 0;0 -5;0 0" dur="3s" begin="-{b:.1f}s" repeatCount="indefinite" calcMode="spline" keyTimes="0;.5;1" keySplines=".4 0 .6 1;.4 0 .6 1"/></g>')
            x += w + 8

    # contributions pill
    label = {"sleepy": "napping", "working": "in the zone", "tired": "need a nap"}[mood]
    plural = "contribution" if count == 1 else "contributions"
    txt = f"Today: {count} {plural}, {label}"
    pw = len(txt) * 8.8 + 28
    o.append(f'<rect x="48" y="246" width="{pw:.0f}" height="32" rx="16" fill="#000" fill-opacity=".38"/>'
             f'<text x="{48 + pw / 2:.0f}" y="267" text-anchor="middle" font-family="{FONT}" font-size="15" fill="#fff">{txt}</text>')

    o.append('</g></svg>')
    return "\n".join(o)


def main():
    now = datetime.now(ZoneInfo(TZ_NAME))
    if os.environ.get("MOCK_HOUR"):
        now = now.replace(hour=int(os.environ["MOCK_HOUR"]))
    if os.environ.get("MOCK_COUNT"):
        count = int(os.environ["MOCK_COUNT"])
    else:
        if not USER or not TOKEN:
            sys.exit("Set GH_USER and GITHUB_TOKEN (or GH_PAT), or use MOCK_COUNT for a local test.")
        count = fetch_today(now)
    phase, mood = phase_for(now.hour), mood_for(count)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(build(phase, mood, count))
    print(f"{OUT}: hour={now.hour} phase={phase} contributions={count} mood={mood}")


if __name__ == "__main__":
    main()
