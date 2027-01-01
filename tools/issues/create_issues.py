#!/usr/bin/env python3
"""Create photo-post GitHub issues from tickets.md and write docs/ROADMAP.md.

Usage:
    python3 create_issues.py --repo jmtrachy/photo-post [--dry-run] [--roadmap-out PATH]

Uses only the `gh` CLI (REST via `gh api`). Idempotent: issues are matched by exact
title, labels/milestones are reused if they exist.
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

MILESTONES = {
    "M0": (
        "M0 · Foundation",
        "Project skeleton, CI, settings, data store, CLI, open questions.",
    ),
    "M1": ("M1 · v1 Analysis", "Ingest, detection, metrics, reject checks, scoring."),
    "M2": (
        "M2 · v1 Review UI",
        "Local review app, keyboard flow, filmstrip, learning mode, team profiles.",
    ),
    "M3": ("M3 · v1 Commit", "Copy keepers/culled, naming, manifests."),
    "M4": (
        "M4 · Trust phase & evaluation",
        "Replay evaluation, error reports, versioning.",
    ),
    "M5": (
        "M5 · Learning",
        "Calibration, decision layer, burst ranker, taste model, retrain.",
    ),
    "M6": ("M6 · v2 Team identification", "Kit classification and team-based checks."),
    "M7": (
        "M7 · v3 Player identification",
        "Numbers, faces, identity fusion, opt-out, purge.",
    ),
}

LABELS = {
    "area:foundation": ("5319e7", "Project setup, config, data store"),
    "area:ingest": ("1d76db", "Reading files, EXIF, previews"),
    "area:analysis": ("0e8a16", "Detection, metrics, checks, scoring"),
    "area:ui": ("fbca04", "Review UI"),
    "area:commit": ("c5def5", "Copying, naming, manifests"),
    "area:eval": ("d93f0b", "Evaluation and error reports"),
    "area:learning": ("b60205", "Training and learned models"),
    "area:team-id": ("006b75", "Team/kit identification"),
    "area:player-id": ("0052cc", "Player identification"),
    "type:feature": ("a2eeef", "New functionality"),
    "type:chore": ("cfd3d7", "Setup and maintenance"),
    "type:spike": ("f9d0c4", "Time-boxed investigation"),
    "type:tracking": ("ededed", "Tracking issue"),
    "phase:v1": ("bfdadc", "v1 / trust phase"),
    "phase:learning": ("d4c5f9", "Learning phase"),
    "phase:v2": ("c2e0c6", "v2: team identification"),
    "phase:v3": ("fef2c0", "v3: player identification"),
}

TREF = re.compile(r"\bT(\d{2})\b")


def parse_tickets(path):
    text = path.read_text()
    blocks = re.split(r"^### ", text, flags=re.MULTILINE)[1:]
    tickets = []
    for block in blocks:
        header, _, rest = block.partition("\n")
        tid, title = [s.strip() for s in header.split("|", 1)]
        meta = {}
        lines = rest.split("\n")
        i = 0
        while i < len(lines) and re.match(r"^(milestone|labels|depends):", lines[i]):
            k, v = lines[i].split(":", 1)
            meta[k] = v.strip()
            i += 1
        body = "\n".join(lines[i:]).strip()
        tickets.append(
            {
                "id": tid,
                "title": title,
                "milestone": meta.get("milestone", ""),
                "labels": [
                    x.strip() for x in meta.get("labels", "").split(",") if x.strip()
                ],
                "depends": [
                    x.strip() for x in meta.get("depends", "").split(",") if x.strip()
                ],
                "body": body,
            }
        )
    return tickets


def execution_order(tickets):
    """Topological order; among ready tickets, earlier milestone first, then ticket number."""
    by_id = {t["id"]: t for t in tickets}
    for t in tickets:
        for d in t["depends"]:
            if d not in by_id:
                sys.exit(f"{t['id']} depends on unknown {d}")
    done, order = set(), []
    remaining = sorted(by_id)
    while remaining:
        ready = [
            tid for tid in remaining if all(d in done for d in by_id[tid]["depends"])
        ]
        if not ready:
            sys.exit(f"Dependency cycle among: {remaining}")
        mkeys = list(MILESTONES)
        nxt = min(
            ready,
            key=lambda tid: (
                mkeys.index(by_id[tid]["milestone"])
                if by_id[tid]["milestone"] in mkeys
                else 99,
                tid,
            ),
        )
        order.append(nxt)
        done.add(nxt)
        remaining.remove(nxt)
    return order


def gh(args, dry):
    if dry:
        print("DRY:", " ".join(args[:6]), "...")
        return None
    res = subprocess.run(["gh", *args], check=False, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"gh {' '.join(args[:4])} failed: {res.stderr.strip()}")
    return res.stdout


def gh_json(args, dry):
    out = gh(args, dry)
    return json.loads(out) if out else None


def paged(repo, path, dry):
    if dry:
        return []
    out = gh(["api", "--paginate", f"repos/{repo}/{path}"], False)
    # --paginate concatenates JSON arrays; normalise.
    out = out.replace("][", ",")
    return json.loads(out) if out.strip() else []


def ensure_labels(repo, dry):
    existing = {lab["name"] for lab in paged(repo, "labels?per_page=100", dry)}
    for name, (color, desc) in LABELS.items():
        if name in existing:
            continue
        gh(
            [
                "api",
                "-X",
                "POST",
                f"repos/{repo}/labels",
                "-f",
                f"name={name}",
                "-f",
                f"color={color}",
                "-f",
                f"description={desc}",
            ],
            dry,
        )
        print(f"label created: {name}")


def ensure_milestones(repo, dry):
    existing = {
        m["title"]: m["number"]
        for m in paged(repo, "milestones?state=all&per_page=100", dry)
    }
    numbers = {}
    for key, (title, desc) in MILESTONES.items():
        if title in existing:
            numbers[key] = existing[title]
            continue
        res = gh_json(
            [
                "api",
                "-X",
                "POST",
                f"repos/{repo}/milestones",
                "-f",
                f"title={title}",
                "-f",
                f"description={desc}",
            ],
            dry,
        )
        numbers[key] = res["number"] if res else 0
        print(f"milestone created: {title}")
    return numbers


def render_body(t, pos, total, num, repo):
    body = t["body"]
    deps = ", ".join(f"T{d[1:]}" for d in t["depends"]) or "none"
    footer = (
        "\n\n---\n"
        f"**Depends on:** {deps}\n\n"
        f"Ticket `{t['id']}` · suggested order **{pos} of {total}** "
        f"(see [`docs/ROADMAP.md`](https://github.com/{repo}/blob/main/docs/ROADMAP.md)) · "
        f"requirements: [`docs/requirements.md`](https://github.com/{repo}/blob/main/docs/requirements.md)"
    )
    text = body + footer
    if num:
        text = TREF.sub(
            lambda m: (
                f"#{num['T' + m.group(1)]}" if ("T" + m.group(1)) in num else m.group(0)
            ),
            text,
        )
    return text


def write_roadmap(tickets, order, num, closed, out_path, repo):
    by_id = {t["id"]: t for t in tickets}
    lines = [
        "# photo-post roadmap",
        "",
        "Recommended order of execution for the GitHub issues. Order is a dependency-respecting",
        "sequence (earlier milestones first, then ticket number). Tickets in the same milestone whose dependencies",
        "are all done can be worked in parallel. Completed issues are struck through.",
        "",
        "Requirements and rationale: [`docs/requirements.md`](requirements.md).",
        "",
    ]
    for key, (mtitle, mdesc) in MILESTONES.items():
        items = [tid for tid in order if by_id[tid]["milestone"] == key]
        if not items:
            continue
        lines += [
            f"## {mtitle}",
            "",
            mdesc,
            "",
            "| # | Issue | Title | Depends on |",
            "|---|---|---|---|",
        ]
        for tid in items:
            t = by_id[tid]
            ref = f"#{num[tid]}" if num.get(tid) else tid
            deps = (
                ", ".join(f"#{num[d]}" if num.get(d) else d for d in t["depends"])
                or "–"
            )
            title = f"~~{t['title']}~~" if num.get(tid) in closed else t["title"]
            lines.append(f"| {order.index(tid) + 1} | {ref} | {title} | {deps} |")
        lines.append("")
    lines += [
        "## Notes",
        "",
        "- **v1 done** = M0–M4 complete and one real game taken from start to commit. The 4–5 game trust phase",
        "  in learning mode (band 0/100) follows, and is where accuracy is judged.",
        "- M5 (learning) only pays off once several games have been reviewed; the taste model (T45) needs roughly 5–10.",
        "- `T35` (manual player tagging) and `T47` (team profiles) are in v1 because naming at commit needs them,",
        "  and the tags become training data for v3 player identification.",
    ]
    text = "\n".join(lines) + "\n"
    if num:
        text = TREF.sub(
            lambda m: (
                f"#{num['T' + m.group(1)]}" if ("T" + m.group(1)) in num else m.group(0)
            ),
            text,
        )
    # GitHub doesn't turn #123 into a link inside a file, so write the links out.
    text = re.sub(r"`?#(\d+)`?", rf"[#\1](https://github.com/{repo}/issues/\1)", text)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(text)
    print(f"roadmap written: {out_path}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    ap.add_argument("--tickets", default=str(HERE / "tickets.md"))
    ap.add_argument("--roadmap-out", default=str(HERE / "docs" / "ROADMAP.md"))
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    tickets = parse_tickets(Path(a.tickets))
    order = execution_order(tickets)
    by_id = {t["id"]: t for t in tickets}
    total = len(order)
    print(f"{total} tickets parsed")

    ensure_labels(a.repo, a.dry_run)
    ms = ensure_milestones(a.repo, a.dry_run)

    issues = [
        i
        for i in paged(a.repo, "issues?state=all&per_page=100", a.dry_run)
        if "pull_request" not in i
    ]
    existing = {i["title"]: i["number"] for i in issues}
    closed = {i["number"] for i in issues if i["state"] == "closed"}
    num = {}
    # Pass 1: create in execution order (so issue numbers roughly follow the roadmap).
    for pos, tid in enumerate(order, 1):
        t = by_id[tid]
        if t["title"] in existing:
            num[tid] = existing[t["title"]]
            print(f"exists: #{num[tid]} {t['title']}")
            continue
        args = [
            "api",
            "-X",
            "POST",
            f"repos/{a.repo}/issues",
            "-f",
            f"title={t['title']}",
            "-f",
            f"body={render_body(t, pos, total, None, a.repo)}",
        ]
        for lab in t["labels"]:
            args += ["-f", f"labels[]={lab}"]
        if t["milestone"] and ms.get(t["milestone"]):
            args += ["-F", f"milestone={ms[t['milestone']]}"]
        res = gh_json(args, a.dry_run)
        num[tid] = res["number"] if res else 0
        print(f"created: #{num[tid]} [{tid}] {t['title']}")

    # Pass 2: rewrite Txx references to real issue numbers.
    if not a.dry_run:
        for pos, tid in enumerate(order, 1):
            gh(
                [
                    "api",
                    "-X",
                    "PATCH",
                    f"repos/{a.repo}/issues/{num[tid]}",
                    "-f",
                    f"body={render_body(by_id[tid], pos, total, num, a.repo)}",
                ],
                False,
            )
        print("issue bodies updated with #references")
        (HERE / "issue-map.json").write_text(json.dumps(num, indent=2))

    write_roadmap(
        tickets,
        order,
        num if not a.dry_run else {},
        closed,
        Path(a.roadmap_out),
        a.repo,
    )


if __name__ == "__main__":
    main()
