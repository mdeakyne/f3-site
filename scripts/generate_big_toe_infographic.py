#!/usr/bin/env python3
"""Generate a self-contained scrolling infographic about Big Toe's F3 record."""

from __future__ import annotations

import argparse
import html
import json
import re
import statistics
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any, Sequence

if __package__:
    from .analyze_exercises import extract_exercises_from_body, normalize_exercise
else:
    from analyze_exercises import extract_exercises_from_body, normalize_exercise


ROOT = Path(__file__).resolve().parents[1]
BACKBLASTS_DIR = ROOT / "content" / "backblasts"
OUTPUT_PATH = ROOT / "big-toe.html"
FEATURED_COMPANIONS = ("404", "waco", "dizzy")


def _scalar(value: str) -> Any:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
        return value[1:-1]
    if value in {"null", "~"}:
        return None
    if re.fullmatch(r"-?\d+", value):
        return int(value)
    return value


def _parse_backblast(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8", errors="replace")
    match = re.match(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", text, re.DOTALL)
    if not match:
        return {}
    frontmatter, body = match.groups()
    result: dict[str, Any] = {"body": body, "file": path.name}
    lines = frontmatter.splitlines()
    index = 0
    while index < len(lines):
        item = re.match(r"^([A-Za-z_][\w-]*):\s*(.*)$", lines[index])
        if not item:
            index += 1
            continue
        key, raw = item.groups()
        values: list[Any] = []
        cursor = index + 1
        while cursor < len(lines) and re.match(r"^\s*-\s+", lines[cursor]):
            values.append(_scalar(re.sub(r"^\s*-\s+", "", lines[cursor])))
            cursor += 1
        result[key] = values if values else _scalar(raw)
        index = cursor if values else index + 1
    return result


def _slugify(name: Any) -> str:
    value = re.sub(r"\s*\(.*?\)\s*$", "", str(name or "")).strip().lower()
    value = value.replace("'", "")
    return re.sub(r"[^a-z0-9]+", "-", value).strip("-")


def _companion_identity(name: Any) -> str:
    value = str(name or "").strip()
    fng_match = re.fullmatch(r"FNG\s*\(([^)]+)\)", value, re.IGNORECASE)
    return _slugify(fng_match.group(1) if fng_match else value)


def _roster(backblast: dict[str, Any], identity=_slugify) -> set[str]:
    roster = {identity(name) for name in backblast.get("pax", []) if name is not None}
    if backblast.get("q") is not None:
        roster.add(identity(backblast["q"]))
    roster.discard("")
    return roster


def _q_slug(backblast: dict[str, Any]) -> str:
    return _slugify(backblast.get("q_slug") or backblast.get("q"))


def _longest_streak(eligible: list[dict[str, Any]], target: str) -> dict[str, Any]:
    best: list[dict[str, Any]] = []
    current: list[dict[str, Any]] = []
    for backblast in eligible:
        if target in backblast["roster"]:
            current.append(backblast)
        else:
            if len(current) > len(best):
                best = current
            current = []
    if len(current) > len(best):
        best = current
    return {
        "count": len(best),
        "start": best[0]["date"] if best else None,
        "end": best[-1]["date"] if best else None,
    }


def _latest_three_ao_run(events: list[dict[str, Any]], target: str) -> list[dict[str, str]]:
    """Find the latest three consecutive archived workouts at all local AOs within a week."""
    local_aos = {"ad-astra", "beehive", "caffeine"}
    for end in range(len(events), 2, -1):
        group = events[end - 3:end]
        if {event.get("ao") for event in group} != local_aos:
            continue
        if not all(target in event["roster"] for event in group):
            continue
        elapsed = date.fromisoformat(group[-1]["date"]) - date.fromisoformat(group[0]["date"])
        if elapsed.days <= 7:
            return [
                {"date": event["date"], "ao": event["ao"], "title": event.get("title") or "Untitled"}
                for event in group
            ]
    return []


def build_infographic_data(
    backblasts_dir: Path,
    target_slug: str = "big-toe",
    featured: Sequence[str] = FEATURED_COMPANIONS,
) -> dict[str, Any]:
    """Build the JSON-ready data model used by the Big Toe infographic."""
    target = _slugify(target_slug)
    featured_slugs = tuple(_slugify(name) for name in featured)
    archive: list[dict[str, Any]] = []
    for path in sorted(backblasts_dir.glob("*.md")):
        backblast = _parse_backblast(path)
        if not backblast.get("date"):
            continue
        backblast["date"] = str(backblast["date"])
        backblast["roster"] = _roster(backblast)
        backblast["companion_roster"] = _roster(backblast, _companion_identity)
        backblast["q_resolved"] = _q_slug(backblast)
        archive.append(backblast)
    archive.sort(key=lambda item: (item["date"], str(item.get("ao") or "unknown")))

    posts = [item for item in archive if target in item["roster"]]
    if not posts:
        raise ValueError(f"No workouts found for {target_slug!r}")
    qs = [item for item in posts if item["q_resolved"] == target]
    cutoff = archive[-1]["date"]
    eligible = [item for item in archive if posts[0]["date"] <= item["date"] <= cutoff]

    attendance_values = [
        item["total_pax"]
        if isinstance(item.get("total_pax"), int)
        else len(item["roster"])
        for item in posts
    ]
    derived_count = sum(not isinstance(item.get("total_pax"), int) for item in posts)
    companions: Counter[str] = Counter()
    led: Counter[str] = Counter()
    for item in posts:
        companions.update(item["companion_roster"] - {target})
    for item in qs:
        led.update(item["companion_roster"] - {target})
    exercises_by_q = [
        {
            normalize_exercise(exercise)
            for exercise in extract_exercises_from_body(item["body"])
            if not exercise.lstrip().startswith("#")
        }
        for item in qs
    ]
    exercise_counts = Counter(exercise for exercises in exercises_by_q for exercise in exercises)

    overlaps: dict[str, Any] = {}
    for companion in featured_slugs:
        shared = [item for item in posts if companion in item["roster"]]
        overlaps[companion] = {
            "shared": len(shared),
            "target_q": sum(item["q_resolved"] == target for item in shared),
            "companion_q": sum(item["q_resolved"] == companion for item in shared),
            "first": shared[0]["date"] if shared else None,
            "last": shared[-1]["date"] if shared else None,
        }
    overlaps["all_four"] = sum(
        all(companion in item["roster"] for companion in featured_slugs)
        for item in posts
    )

    workout_records = [
        {
            "date": item["date"],
            "title": str(item.get("title") or "Untitled"),
            "ao": str(item.get("ao") or "unknown"),
            "q": item["q_resolved"],
            "is_q": item["q_resolved"] == target,
            "attendance": (
                item["total_pax"]
                if isinstance(item.get("total_pax"), int)
                else len(item["roster"])
            ),
            "attendance_source": (
                "recorded" if isinstance(item.get("total_pax"), int) else "roster-derived"
            ),
            "companions": sorted(item["companion_roster"] - {target}),
            "featured": [name for name in featured_slugs if name in item["roster"]],
        }
        for item in posts
    ]

    all_time_posts: Counter[str] = Counter()
    all_time_qs: Counter[str] = Counter()
    current_year_posts: Counter[str] = Counter()
    current_year = cutoff[:4]
    for item in archive:
        all_time_posts.update(item["roster"])
        if item["q_resolved"]:
            all_time_qs[item["q_resolved"]] += 1
        if item["date"].startswith(current_year):
            current_year_posts.update(item["roster"])

    def rank(counter: Counter[str]) -> int:
        return 1 + sum(count > counter[target] for count in counter.values())

    ao_counts = Counter(str(item.get("ao") or "unknown") for item in posts)
    q_ao_counts = Counter(str(item.get("ao") or "unknown") for item in qs)
    year_counts = Counter(item["date"][:4] for item in posts)
    q_year_counts = Counter(item["date"][:4] for item in qs)
    attendance_distribution = Counter(attendance_values)

    return {
        "generated": date.today().isoformat(),
        "target": target,
        "display_name": "Big Toe",
        "featured_companions": list(featured_slugs),
        "summary": {
            "posts": len(posts),
            "qs": len(qs),
            "first": posts[0]["date"],
            "latest": posts[-1]["date"],
            "cutoff": cutoff,
            "eligible": len(eligible),
            "absences": len(eligible) - len(posts),
            "attendance_rate": round(100 * len(posts) / len(eligible), 1),
            "pax_appearances": sum(attendance_values),
            "average_attendance": round(statistics.mean(attendance_values), 2),
            "median_attendance": statistics.median(attendance_values),
            "min_attendance": min(attendance_values),
            "max_attendance": max(attendance_values),
            "attendance_derived_count": derived_count,
            "longest_streak": _longest_streak(eligible, target),
            "people_led": len(led),
            "co_attendances_led": sum(led.values()),
            "unique_companions": len(companions),
        },
        "aos": dict(sorted(ao_counts.items())),
        "q_aos": dict(sorted(q_ao_counts.items())),
        "years": dict(sorted(year_counts.items())),
        "q_years": dict(sorted(q_year_counts.items())),
        "exercises": [
            {"name": name, "count": count}
            for name, count in sorted(exercise_counts.items(), key=lambda item: (-item[1], item[0]))[:10]
        ],
        "qs_with_exercises": sum(bool(exercises) for exercises in exercises_by_q),
        "three_ao_run": _latest_three_ao_run(eligible, target),
        "attendance_distribution": {
            str(key): value for key, value in sorted(attendance_distribution.items())
        },
        "overlaps": overlaps,
        "companions": [
            {"slug": slug, "count": count}
            for slug, count in sorted(companions.items(), key=lambda item: (-item[1], item[0]))
        ],
        "led": [
            {"slug": slug, "count": count}
            for slug, count in sorted(led.items(), key=lambda item: (-item[1], item[0]))
        ],
        "rankings": {
            "all_time_posts": rank(all_time_posts),
            "all_time_qs": rank(all_time_qs),
            "current_year_posts": rank(current_year_posts),
        },
        "attendance_events": [
            {
                "date": item["date"],
                "ao": str(item.get("ao") or "unknown"),
                "q": item["q_resolved"],
                "attended": target in item["roster"],
            }
            for item in eligible
        ],
        "workouts": workout_records,
        "q_workouts": [item for item in workout_records if item["is_q"]],
    }


def _nice_slug(value: str) -> str:
    if value == "404":
        return value
    return " ".join(part.capitalize() for part in value.split("-"))


def _short_date(value: str | None) -> str:
    if not value:
        return "—"
    parsed = date.fromisoformat(value)
    return parsed.strftime("%b %d, %Y").replace(" 0", " ")


def render_infographic_html(data: dict[str, Any]) -> str:
    """Render a single-file editorial scroll from infographic data."""
    summary = data["summary"]
    streak = summary["longest_streak"]
    payload = json.dumps(data, separators=(",", ":"), ensure_ascii=True).replace(
        "</", "<\\/"
    )
    workout_rows = "".join(
        '<article class="workout-row{q_class}">'
        '<time datetime="{date}">{date_label}</time>'
        '<div><h3>{title}</h3><p>{ao} · Q: {q}</p></div>'
        '<strong>{attendance}<span>PAX</span></strong>'
        "</article>".format(
            q_class=" is-q" if workout["is_q"] else "",
            date=workout["date"],
            date_label=_short_date(workout["date"]),
            title=html.escape(workout["title"]),
            ao=html.escape(_nice_slug(workout["ao"])),
            q=html.escape(_nice_slug(workout["q"])),
            attendance=workout["attendance"],
        )
        for workout in reversed(data["workouts"])
    )
    q_cards = "".join(
        '<article class="q-card"><time datetime="{date}">{date_label}</time>'
        '<h3>{title}</h3><p>{ao} · {attendance} PAX</p></article>'.format(
            date=workout["date"],
            date_label=_short_date(workout["date"]),
            title=html.escape(workout["title"]),
            ao=html.escape(_nice_slug(workout["ao"])),
            attendance=workout["attendance"],
        )
        for workout in reversed(data["q_workouts"])
    )
    derived_note = (
        f'{summary["attendance_derived_count"]} workout headcounts are roster-derived.'
        if summary["attendance_derived_count"]
        else "Every workout headcount is recorded in the archive."
    )
    exercise_max = max((exercise["count"] for exercise in data["exercises"]), default=1)
    exercise_rows = "".join(
        '<li><span>{name}</span><span class="exercise-bar" style="--width:{width:.2f}%" '
        'aria-hidden="true"></span><b>{count}</b></li>'.format(
            name=html.escape(exercise["name"].title()),
            width=100 * exercise["count"] / exercise_max,
            count=exercise["count"],
        )
        for exercise in data["exercises"]
    ) or "<li>No exercises identified in the published Q write-ups.</li>"
    q_milestones = "".join(
        f'<li><b>{label}</b><span>{_short_date(workout["date"])} · '
        f'{html.escape(workout["title"])}</span></li>'
        for label, workout in (
            [("First Q", data["q_workouts"][0]), ("Latest Q", data["q_workouts"][-1])]
            if data["q_workouts"] else []
        )
    )
    three_ao_rows = "".join(
        f'<li><b>{html.escape(_nice_slug(workout["ao"]))}</b>'
        f'<span>{_short_date(workout["date"])} · {html.escape(workout["title"])}</span></li>'
        for workout in data["three_ao_run"]
    )
    three_ao_section = (
        '<h3>Three consecutive posts at three different AOs</h3>'
        f'<ul class="milestones">{three_ao_rows}</ul>' if three_ao_rows else ""
    )
    companion_rows = "".join(
        f'<li><span>{html.escape(_nice_slug(person["slug"]))}</span><b>{person["count"]}</b></li>'
        for person in data["companions"]
    )

    template = r'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#ffffff">
<title>Big Toe — Built in the Gloom</title>
<style>
:root{--ink:#000;--paper:#fff;--muted:#555;--line:#bbb;--serif:Georgia,'Times New Roman',serif;--sans:'Arial Narrow',Impact,Haettenschweiler,sans-serif;--mono:'SFMono-Regular',Consolas,'Liberation Mono',monospace;color-scheme:light}
*{box-sizing:border-box}html{scroll-behavior:smooth;background:var(--ink)}body{margin:0;background:var(--paper);color:var(--ink);font-family:Arial,Helvetica,sans-serif;overflow-x:hidden}a{color:inherit}button{font:inherit}.skip-link{position:absolute;left:1rem;top:-5rem;z-index:99;background:var(--paper);padding:.75rem 1rem}.skip-link:focus{top:1rem}.progress{position:fixed;inset:0 0 auto;z-index:50;height:5px;background:#1112}.progress span{display:block;width:0;height:100%;background:var(--ink)}
.rail{position:fixed;z-index:40;right:1.2rem;top:50%;transform:translateY(-50%);display:grid;gap:.55rem}.rail a{display:block;width:9px;height:9px;border:1px solid var(--ink);border-radius:50%;background:var(--paper);text-indent:999px;overflow:hidden}.rail a:hover,.rail a:focus{background:var(--ink);outline:2px solid var(--paper)}
.chapter{position:relative;min-height:100svh;padding:clamp(5rem,10vw,9rem) max(6vw,calc((100vw - 1280px)/2));border-bottom:1px solid var(--line);overflow:hidden}.chapter-inner{position:relative;z-index:2;max-width:1280px;margin:auto}.kicker{margin:0 0 1.5rem;font:700 clamp(.72rem,1.2vw,.92rem)/1 var(--mono);letter-spacing:.16em;text-transform:uppercase}.display{margin:0;font:900 clamp(4.5rem,16vw,14rem)/.72 var(--sans);letter-spacing:-.055em;text-transform:uppercase}.display em{font-family:var(--serif);font-weight:400;text-transform:none}.section-title{max-width:900px;margin:0 0 clamp(3rem,8vw,6rem);font:900 clamp(3.2rem,9vw,8rem)/.79 var(--sans);letter-spacing:-.04em;text-transform:uppercase}.lede{max-width:720px;margin:2rem 0 0;font:400 clamp(1.3rem,2.5vw,2.2rem)/1.25 var(--serif)}.rule{width:min(20rem,60vw);margin:2rem 0;border:0;border-top:.65rem solid currentColor;transform:rotate(-2deg);transform-origin:left}.reveal{opacity:0;transform:translateY(32px);transition:opacity .65s ease,transform .65s ease}.reveal.visible{opacity:1;transform:none}
.hero{display:grid;align-items:end;background:var(--paper);isolation:isolate}.hero:before{content:'BT';position:absolute;right:-.06em;top:.02em;z-index:-1;font:900 min(64vw,52rem)/.8 var(--sans);letter-spacing:-.12em;color:#0000000c;transform:rotate(3deg)}.hero .display{font-size:clamp(7rem,23vw,21rem)}.hero-bottom{display:flex;justify-content:space-between;align-items:end;gap:3rem;margin-top:3rem;border-top:3px solid;padding-top:1rem}.hero-bottom p{margin:0;font:700 .78rem/1.4 var(--mono);text-transform:uppercase}.scroll-cue{display:flex;align-items:center;gap:.75rem}.scroll-cue:after{content:'↓';display:grid;place-items:center;width:2.6rem;height:2.6rem;border:2px solid;border-radius:50%;font-size:1.35rem}
.record{background:var(--ink);color:var(--paper)}.record .section-title span{color:var(--paper)}.stat-grid{display:grid;grid-template-columns:repeat(12,1fr);gap:1rem}.stat-card{min-height:17rem;padding:1.5rem;border:1px solid #ffffff55;display:flex;flex-direction:column;justify-content:space-between}.stat-card:nth-child(1){grid-column:span 7;background:var(--paper);color:var(--ink);border-color:var(--paper);transform:rotate(-.6deg)}.stat-card:nth-child(2){grid-column:span 5}.stat-card:nth-child(n+3){grid-column:span 4;min-height:13rem}.stat-card strong{font:900 clamp(4rem,10vw,9rem)/.75 var(--sans);letter-spacing:-.04em}.stat-card span{font:700 .8rem/1.3 var(--mono);letter-spacing:.08em;text-transform:uppercase}.stat-card small{font:400 1rem/1.4 var(--serif);opacity:.75}
.attendance{background:var(--paper)}.timeline-wrap{position:relative;padding:2rem 0 3rem;border-top:3px solid;border-bottom:3px solid}.timeline{display:grid;grid-template-columns:repeat(30,1fr);gap:clamp(3px,.45vw,8px)}.tick{aspect-ratio:1;border:1px solid var(--ink);border-radius:50%;background:transparent}.tick.attended{background:var(--ink)}.tick.q{background:var(--ink);border-color:var(--ink);transform:scale(1.3)}.timeline-legend{display:flex;gap:2rem;flex-wrap:wrap;margin-top:1rem;font:700 .72rem var(--mono);text-transform:uppercase}.timeline-legend i{display:inline-block;width:.8rem;height:.8rem;margin-right:.4rem;border:1px solid;border-radius:50%;vertical-align:-.1rem}.timeline-legend .yes{background:var(--ink)}.timeline-legend .q{background:var(--ink);border-color:var(--ink)}.streak{display:grid;grid-template-columns:auto 1fr;align-items:center;gap:2rem;margin-top:clamp(3rem,7vw,6rem)}.streak strong{font:900 clamp(7rem,20vw,18rem)/.7 var(--sans);color:var(--ink)}.streak p{max-width:420px;margin:0;font:400 clamp(1.3rem,2.4vw,2rem)/1.2 var(--serif)}
.places{background:var(--paper);color:var(--ink)}.split{display:grid;grid-template-columns:1fr 1fr;gap:clamp(3rem,8vw,8rem)}.chart-title{margin:0 0 2rem;font:700 .76rem/1.3 var(--mono);letter-spacing:.12em;text-transform:uppercase}.bar-chart{display:grid;gap:1.25rem}.bar-row{display:grid;grid-template-columns:minmax(6rem,10rem) 1fr auto;gap:1rem;align-items:center}.bar-row span{font:700 .75rem var(--mono);text-transform:uppercase}.bar-row b{font:900 2.7rem/1 var(--sans)}.bar-track{height:2.4rem;border:1px solid #0008}.bar-fill{height:100%;width:0;background:var(--ink);transition:width 1s cubic-bezier(.2,.8,.2,1)}.visible .bar-fill{width:var(--width)}.histogram{height:20rem;display:flex;align-items:flex-end;gap:.6rem;border-bottom:2px solid #000;padding:0 1rem}.hist-col{flex:1;display:grid;grid-template-rows:1fr auto;align-items:end;text-align:center;height:100%}.hist-bar{min-height:2px;height:var(--height);background:var(--ink);border:1px solid var(--ink);position:relative}.hist-bar b{position:absolute;left:0;right:0;top:-1.35rem;font:.7rem var(--mono);color:var(--ink)}.hist-col span{padding-top:.5rem;font:.7rem var(--mono)}
.companions{background:var(--paper)}.featured-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:1rem}.person-card{min-height:20rem;padding:1.5rem;border:3px solid;display:flex;flex-direction:column;justify-content:space-between}.person-card:nth-child(2){background:var(--paper);transform:translateY(2rem) rotate(.7deg)}.person-card h3{margin:0;font:900 clamp(2.5rem,6vw,5.5rem)/.8 var(--sans);text-transform:uppercase}.person-card strong{font:900 clamp(5rem,11vw,9rem)/.7 var(--sans);color:var(--ink)}.person-card p{margin:0;font:.75rem/1.5 var(--mono);text-transform:uppercase}.constellation{display:flex;flex-wrap:wrap;justify-content:center;align-items:center;gap:.75rem;margin-top:7rem}.companion{display:grid;place-items:center;width:var(--size);height:var(--size);min-width:5rem;min-height:5rem;padding:.7rem;border:2px solid;border-radius:50%;text-align:center;background:#fff}.companion b{display:block;font:700 clamp(.65rem,1vw,.85rem)/1.05 var(--mono);text-transform:uppercase}.companion strong{font:900 clamp(1.6rem,3vw,2.7rem)/1 var(--sans);color:var(--ink)}
.leadership{background:var(--ink);color:#fff}.lead-number{font:900 clamp(12rem,34vw,31rem)/.65 var(--sans);letter-spacing:-.06em;color:var(--paper)}.lead-copy{display:grid;grid-template-columns:1fr 1fr;gap:2rem;align-items:end;margin-top:-2rem}.lead-copy p{margin:0;font:400 clamp(1.6rem,3.4vw,3.4rem)/1.05 var(--serif)}.lead-mini{display:grid;grid-template-columns:1fr 1fr;gap:1rem}.lead-mini div{border-top:2px solid;padding-top:1rem}.lead-mini strong{display:block;font:900 clamp(3rem,6vw,5rem)/.8 var(--sans)}.lead-mini span{font:.72rem var(--mono);text-transform:uppercase}.q-list{display:grid;grid-template-columns:repeat(3,1fr);gap:.75rem;margin-top:5rem}.q-card{min-height:9rem;padding:1rem;border:1px solid #fff8;background:#00000014}.q-card time,.q-card p{font:.68rem/1.35 var(--mono);text-transform:uppercase}.q-card h3{margin:.65rem 0;font:700 1rem/1.05 Arial,sans-serif}
.arc{background:var(--paper)}.year-chart{display:flex;align-items:end;gap:clamp(1rem,4vw,4rem);height:32rem;padding:0 clamp(1rem,5vw,5rem);border-bottom:4px solid}.year-col{flex:1;display:flex;flex-direction:column;justify-content:flex-end;text-align:center;height:100%;min-width:0}.year-stack{display:flex;align-items:end;justify-content:center;height:calc(var(--posts) * 1%);min-height:1rem;background:var(--ink);color:var(--paper);position:relative}.year-stack:after{content:'';width:100%;height:calc(var(--q-share) * 1%);background:repeating-linear-gradient(135deg,#fff 0 3px,#000 3px 6px)}.year-col strong{position:absolute;left:0;right:0;top:-3rem;font:900 2.6rem var(--sans);color:var(--ink)}.year-col span{padding-top:.75rem;font:700 .8rem var(--mono)}.rank-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:1rem;margin-top:6rem}.rank{border-top:3px solid;padding-top:1rem}.rank strong{font:900 clamp(4rem,10vw,8rem)/.8 var(--sans)}.rank span{display:block;font:.72rem/1.4 var(--mono);text-transform:uppercase}
.index-section{background:var(--ink);color:var(--paper)}.record-index{display:grid;grid-template-columns:1fr 1fr;gap:0 2rem}.workout-row{display:grid;grid-template-columns:8.5rem 1fr auto;gap:1rem;align-items:start;padding:1rem 0;border-top:1px solid #ffffff33;break-inside:avoid}.workout-row.is-q{border-top:3px solid var(--paper)}.workout-row time,.workout-row p{font:.66rem/1.4 var(--mono);text-transform:uppercase;color:#ffffff99}.workout-row h3{margin:0 0 .3rem;font:700 .95rem/1.1 Arial,sans-serif}.workout-row p{margin:0}.workout-row>strong{font:900 2rem/.8 var(--sans);text-align:right;color:var(--paper)}.workout-row>strong span{display:block;font:.55rem var(--mono);letter-spacing:.1em}
.finale{min-height:85svh;display:grid;place-items:center;background:var(--paper);text-align:center}.finale .display{font-size:clamp(6rem,21vw,19rem)}.finale .display span{display:block;color:var(--ink)}.finale p{margin:2rem auto 0;font:.75rem/1.5 var(--mono);text-transform:uppercase}
@media (max-width: 900px){.rail{display:none}.stat-card:nth-child(1),.stat-card:nth-child(2){grid-column:span 6}.stat-card:nth-child(n+3){grid-column:span 4}.split,.lead-copy{grid-template-columns:1fr}.featured-grid{grid-template-columns:1fr 1fr}.person-card:last-child{grid-column:span 2}.q-list{grid-template-columns:repeat(2,1fr)}.record-index{grid-template-columns:1fr}}
@media (max-width: 760px){.chapter{min-height:auto;padding:5rem 1.25rem}.hero{min-height:100svh}.hero-bottom{align-items:start;flex-direction:column}.stat-grid{display:grid;grid-template-columns:1fr 1fr}.stat-card,.stat-card:nth-child(n){grid-column:span 1;min-height:11rem;padding:1rem}.stat-card:nth-child(1){grid-column:span 2;min-height:15rem}.timeline{grid-template-columns:repeat(18,1fr)}.streak{grid-template-columns:1fr;gap:1rem}.split{gap:4rem}.featured-grid{grid-template-columns:1fr}.person-card,.person-card:last-child{grid-column:auto;min-height:15rem}.person-card:nth-child(2){transform:rotate(.7deg)}.lead-copy{margin-top:1rem}.lead-mini,.rank-grid{grid-template-columns:1fr}.q-list{grid-template-columns:1fr}.year-chart{height:22rem;padding:0;gap:.7rem}.workout-row{grid-template-columns:6.6rem 1fr}.workout-row>strong{grid-column:2}.finale{min-height:80svh}}
@media (prefers-reduced-motion: reduce){html{scroll-behavior:auto}*,*:before,*:after{animation-duration:.01ms!important;animation-iteration-count:1!important;transition-duration:.01ms!important}.reveal{opacity:1;transform:none}}
.chapter h3 { margin-top: 2rem; }
.section-note { margin: 1rem 0 2rem; max-width: 65ch; line-height: 1.5; }
.exercise-list, .milestones, .companion-ranks { max-width: 55rem; padding: 0; margin: 2rem 0; }
.exercise-list li, .milestones li, .companion-ranks li {
  display: grid;
  grid-template-columns: 1fr auto;
  gap: .75rem;
  align-items: center;
  padding: .75rem 0;
  border-top: 1px solid currentColor;
}
.exercise-list li:has(.exercise-bar) {
  grid-template-columns: minmax(0, 1fr) minmax(3rem, 2fr) 2ch;
}
.exercise-bar {
  display: block;
  width: var(--width);
  height: 1.15rem;
  background: repeating-linear-gradient(135deg, #000 0 2px, #fff 2px 6px);
  border: 1px solid #000;
}
.milestones li { grid-template-columns: minmax(5rem, 10rem) 1fr; }
.tick.q, .timeline-legend .q { background: #fff; border: 2px solid #000; transform: none; }
.tick:not(.attended) { transform: scale(.32); background: #000; }
.timeline-legend .miss { background: #000; transform: scale(.45); }
.reveal { opacity: 1; transform: none; }
.bar-fill { width: var(--width); }
.chapter summary { cursor: pointer; text-decoration: underline; text-underline-offset: 3px; }
.q-list .q-card h3, .record-index .workout-row h3, .featured-grid .person-card h3 { margin-top: 0; }
@media (max-width: 760px) {
  .stat-card strong { font-size: clamp(2.2rem, 9vw, 4rem); }
  .stat-card:first-child strong { font-size: clamp(4rem, 18vw, 7rem); }
}
</style>
</head>
<body>
<a class="skip-link" href="#record">Skip to the record</a>
<div class="progress" aria-hidden="true"><span id="progress-bar"></span></div>
<nav class="rail" aria-label="Infographic chapters"><a href="#hero">Start</a><a href="#record">Record</a><a href="#attendance">Attendance</a><a href="#places">Places</a><a href="#companions">Companions</a><a href="#exercises">Exercises</a><a href="#leadership">Leadership</a><a href="#arc">Arc</a><a href="#index">Index</a></nav>
<main id="story">
<section class="chapter hero" id="hero"><div class="chapter-inner"><p class="kicker">F3 Lawrence · The archive through __CUTOFF__</p><h1 class="display">Big<br>Toe.</h1><hr class="rule"><p class="lede">A record of early alarms, hard-earned reps, and the men who kept showing up beside him.</p><div class="hero-bottom"><p>First recorded post<br>__FIRST__</p><div class="scroll-cue"><p>Scroll the record</p></div><p>Latest recorded post<br>__LATEST__</p></div></div></section>
<section class="chapter record" id="record"><div class="chapter-inner"><p class="kicker">The record</p><h2 class="section-title reveal">He kept<br><span>showing up.</span></h2><div class="stat-grid reveal"><article class="stat-card"><strong>__POSTS__</strong><span>__POSTS__ POSTS</span><small>From __FIRST__ through __LATEST__.</small></article><article class="stat-card"><strong>__QS__</strong><span>__QS__ Qs</span><small>Times Big Toe stepped out front.</small></article><article class="stat-card"><strong>__RATE__%</strong><span>Attendance rate</span><small>__ABSENCES__ misses across __ELIGIBLE__ archived workouts.</small></article><article class="stat-card"><strong>__PAX_TOTAL__</strong><span>PAX appearances</span><small>Everybody counted, every time.</small></article><article class="stat-card"><strong>__UNIQUE__</strong><span>Unique companions</span><small>Different men sharing the gloom.</small></article></div></div></section>
<section class="chapter attendance" id="attendance"><div class="chapter-inner"><p class="kicker">Every alarm</p><h2 class="section-title reveal">Attendance</h2><div class="timeline-wrap reveal"><div class="timeline" id="timeline" role="img" aria-label="Attendance timeline"></div><div class="timeline-legend"><span><i class="yes"></i>Attended</span><span><i class="q"></i>Big Toe Q</span><span><i class="miss"></i>Missed</span></div></div><div class="streak reveal"><strong>__STREAK__</strong><p>consecutive archived workouts, from __STREAK_START__ through __STREAK_END__. His longest recorded streak.</p></div>__THREE_AO__</div></section>
<section class="chapter places" id="places"><div class="chapter-inner"><p class="kicker">Where and with how many</p><h2 class="section-title reveal">AOs and<br>the crowd.</h2><p class="section-note">__POSTS__ attended · __ABSENCES__ missed · __AVERAGE__ average headcount</p><div class="split"><div class="reveal"><h3 class="chart-title">Posts by AO</h3><div class="bar-chart" id="ao-chart" role="img" aria-label="Posts by AO"></div><p class="section-note">__QS_BY_AO__</p></div><div class="reveal"><h3 class="chart-title">Workout headcount distribution</h3><div class="histogram" id="headcount-chart" role="img" aria-label="Workout headcount distribution"></div><p class="kicker" style="margin-top:1rem">__DERIVED_NOTE__</p></div></div></div></section>
<section class="chapter companions" id="companions"><div class="chapter-inner"><p class="kicker">The men beside him</p><h2 class="section-title reveal">Shared<br>gloom.</h2><div class="featured-grid reveal" id="featured-grid"></div><div class="constellation reveal" id="constellation" aria-label="Most frequent workout companions"></div><p class="section-note">__ALL_FOUR__ workouts with 404, Waco, and Dizzy.</p><details><summary>All workout companions</summary><ol class="companion-ranks">__COMPANION_RANKS__</ol></details></div></section>
<section class="chapter exercises" id="exercises"><div class="chapter-inner"><h2 class="section-title">Top exercises</h2><p class="section-note">Each bar counts how many of Big Toe’s Qs included that exercise. Repeats in one workout count once. Exercises were identified in __EXERCISE_COVERAGE__ of __QS__ Q write-ups.</p><ol class="exercise-list">__EXERCISE_ROWS__</ol></div></section>
<section class="chapter leadership" id="leadership"><div class="chapter-inner"><p class="kicker">Leadership</p><div class="lead-number reveal">__QS__</div><div class="lead-copy reveal"><p>times out front — calling the work and bringing <em>__PEOPLE_LED__ different men</em> through it.</p><div class="lead-mini"><div><strong>__CO_LED__</strong><span>co-attendances while Q</span></div><div><strong>__Q_AOS__</strong><span>AOs led</span></div></div></div><ul class="milestones">__Q_MILESTONES__</ul><details class="q-record"><summary>All __QS__ Qs</summary><div class="q-list">__Q_CARDS__</div></details></div></section>
<section class="chapter arc" id="arc"><div class="chapter-inner"><p class="kicker">By year</p><h2 class="section-title reveal">Posts and Qs<br>by year.</h2><p class="section-note">Bars show total posts. Hatching marks Qs.</p><div class="year-chart reveal" id="year-chart" role="img" aria-label="Posts and Qs by year"></div><div class="rank-grid reveal"><article class="rank"><strong>#__RANK_POSTS__</strong><span>all-time archive posts</span></article><article class="rank"><strong>#__RANK_QS__</strong><span>all-time archive Qs</span></article><article class="rank"><strong>#__RANK_YEAR__</strong><span>posts in the cutoff year</span></article></div></div></section>
<section class="chapter index-section" id="index"><div class="chapter-inner"><p class="kicker">Every recorded post · newest first</p><h2 class="section-title reveal">The whole<br>record.</h2><div class="record-index">__WORKOUT_ROWS__</div></div></section>
<section class="chapter finale" id="finale"><div class="chapter-inner reveal"><p class="kicker">__FIRST__ → __LATEST__</p><h2 class="display">Big Toe<span>Found.</span></h2><p>__POSTS__ posts · __QS__ Qs · __PAX_TOTAL__ PAX appearances<br>Built from the F3 Lawrence backblast archive.</p></div></section>
</main>
<script id="infographic-data" type="application/json">__DATA__</script>
<script>
const D=JSON.parse(document.getElementById('infographic-data').textContent);
const nice=s=>s==='404'?'404':s.split('-').map(x=>x.charAt(0).toUpperCase()+x.slice(1)).join(' ');
const dateLabel=s=>new Date(`${s}T12:00:00`).toLocaleDateString('en-US',{month:'short',day:'numeric',year:'numeric'});
const progress=document.getElementById('progress-bar');
const updateProgress=()=>{const max=document.documentElement.scrollHeight-innerHeight;progress.style.width=`${max?scrollY/max*100:0}%`};
addEventListener('scroll',updateProgress,{passive:true});updateProgress();
const reveals=[...document.querySelectorAll('.reveal')];
if('IntersectionObserver' in window){const observer=new IntersectionObserver(entries=>entries.forEach(entry=>{if(entry.isIntersecting){entry.target.classList.add('visible');observer.unobserve(entry.target)}}),{threshold:.12});reveals.forEach(node=>observer.observe(node))}else{reveals.forEach(node=>node.classList.add('visible'))}
const timeline=document.getElementById('timeline');
D.attendance_events.forEach(event=>{const mark=document.createElement('i');const workout=D.workouts.find(w=>w.date===event.date&&w.ao===event.ao);mark.className=`tick ${event.attended?'attended':''} ${workout?.is_q?'q':''}`;mark.title=`${dateLabel(event.date)} · ${nice(event.ao)} · ${event.attended?'attended':'missed'}`;mark.setAttribute('aria-hidden','true');timeline.append(mark)});
const aoChart=document.getElementById('ao-chart'),aoMax=Math.max(...Object.values(D.aos));
Object.entries(D.aos).sort((a,b)=>b[1]-a[1]).forEach(([ao,count])=>{const row=document.createElement('div');row.className='bar-row';row.innerHTML=`<span>${nice(ao)}</span><div class="bar-track"><div class="bar-fill" style="--width:${count/aoMax*100}%"></div></div><b>${count}</b>`;aoChart.append(row)});
const hist=document.getElementById('headcount-chart'),histMax=Math.max(...Object.values(D.attendance_distribution));
Object.entries(D.attendance_distribution).forEach(([pax,count])=>{const col=document.createElement('div');col.className='hist-col';col.innerHTML=`<div class="hist-bar" style="--height:${count/histMax*88}%"><b>${count}</b></div><span>${pax}</span>`;hist.append(col)});
const featured=document.getElementById('featured-grid');
D.featured_companions.forEach(name=>{const x=D.overlaps[name],card=document.createElement('article');card.className='person-card';card.innerHTML=`<h3>${nice(name)}</h3><strong>${x.shared}</strong><p>together · ${x.target_q} when Big Toe Q'd<br>${x.first?`first: ${dateLabel(x.first)}`:'no shared posts'}</p>`;featured.append(card)});
const cloud=document.getElementById('constellation'),maxCompanion=Math.max(...D.companions.map(x=>x.count));
D.companions.slice(0,18).forEach(person=>{const node=document.createElement('div');node.className='companion';node.style.setProperty('--size',`${5+7*Math.sqrt(person.count/maxCompanion)}rem`);node.innerHTML=`<div><b>${nice(person.slug)}</b><strong>${person.count}</strong></div>`;cloud.append(node)});
const yearChart=document.getElementById('year-chart'),maxYear=Math.max(...Object.values(D.years));
Object.entries(D.years).forEach(([year,posts])=>{const qs=D.q_years[year]||0,col=document.createElement('div');col.className='year-col';col.innerHTML=`<div class="year-stack" style="--posts:${Math.max(8,posts/maxYear*88)};--q-share:${posts?qs/posts*100:0}"><strong>${posts}</strong></div><span>${year}<br>${qs} Q${qs===1?'':'s'}</span>`;yearChart.append(col)});
</script>
</body>
</html>'''
    tokens = {
        "__DATA__": payload,
        "__CUTOFF__": _short_date(summary["cutoff"]),
        "__FIRST__": _short_date(summary["first"]),
        "__LATEST__": _short_date(summary["latest"]),
        "__POSTS__": str(summary["posts"]),
        "__QS__": str(summary["qs"]),
        "__RATE__": f'{summary["attendance_rate"]:.1f}',
        "__ABSENCES__": str(summary["absences"]),
        "__ELIGIBLE__": str(summary["eligible"]),
        "__PAX_TOTAL__": f'{summary["pax_appearances"]:,}',
        "__UNIQUE__": str(summary["unique_companions"]),
        "__STREAK__": str(streak["count"]),
        "__STREAK_START__": _short_date(streak["start"]),
        "__STREAK_END__": _short_date(streak["end"]),
        "__THREE_AO__": three_ao_section,
        "__AVERAGE__": f'{summary["average_attendance"]:.1f}',
        "__QS_BY_AO__": " · ".join(
            f'{count} Q{"s" if count != 1 else ""} at {html.escape(_nice_slug(ao))}'
            for ao, count in data["q_aos"].items()
        ),
        "__EXERCISE_ROWS__": exercise_rows,
        "__EXERCISE_COVERAGE__": str(data["qs_with_exercises"]),
        "__Q_MILESTONES__": q_milestones,
        "__COMPANION_RANKS__": companion_rows,
        "__ALL_FOUR__": str(data["overlaps"]["all_four"]),
        "__DERIVED_NOTE__": html.escape(derived_note),
        "__PEOPLE_LED__": str(summary["people_led"]),
        "__CO_LED__": str(summary["co_attendances_led"]),
        "__Q_AOS__": str(len(data["q_aos"])),
        "__Q_CARDS__": q_cards,
        "__RANK_POSTS__": str(data["rankings"]["all_time_posts"]),
        "__RANK_QS__": str(data["rankings"]["all_time_qs"]),
        "__RANK_YEAR__": str(data["rankings"]["current_year_posts"]),
        "__WORKOUT_ROWS__": workout_rows,
    }
    for token, value in tokens.items():
        template = template.replace(token, value)
    return template


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT_PATH)
    output = parser.parse_args().output
    data = build_infographic_data(BACKBLASTS_DIR)
    output.write_text(render_infographic_html(data), encoding="utf-8")
    print(
        f"Wrote {output}: {data['summary']['posts']} posts, "
        f"{data['summary']['qs']} Qs, archive through {data['summary']['cutoff']}"
    )


if __name__ == "__main__":
    main()
