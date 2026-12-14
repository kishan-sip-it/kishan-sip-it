#!/usr/bin/env python3
"""Refresh the live numbers on the profile page.

Runs from .github/workflows/profile-stats.yml (daily, and by hand from the Actions tab).
Only the standard library is used.

What it changes:
  assets/profile-stats.svg  - the "Total Contributions" and "Repositories" numbers and labels.
                              "Stars Earned" and "Commit Streak" are left exactly as written.
  README.md                 - the block between <!-- recent-repos:start --> and
                              <!-- recent-repos:end --> (latest pushed public repos).

Token:
  PROFILE_TOKEN (optional repo secret, read-only fine-grained token) lets the count include
  private repos and private contributions. Without it the built-in GITHUB_TOKEN is used and
  only public repos are counted (the label then says so).
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.request
from datetime import datetime
from pathlib import Path

USER = os.environ.get("PROFILE_USER", "kishan-sip-it")
ROOT = Path(__file__).resolve().parents[2]
SVG = ROOT / "assets" / "profile-stats.svg"
README = ROOT / "README.md"
RECENT_COUNT = 5
START, END = "<!-- recent-repos:start -->", "<!-- recent-repos:end -->"

QUERY = """
query($login: String!) {
  user(login: $login) {
    contributionsCollection {
      contributionCalendar { totalContributions }
      restrictedContributionsCount
    }
    owned: repositories(ownerAffiliations: OWNER, isFork: false, first: 100,
                        orderBy: {field: PUSHED_AT, direction: DESC}) {
      totalCount
      nodes {
        name url description isPrivate pushedAt
        primaryLanguage { name }
      }
    }
  }
}
"""


def graphql(token: str) -> dict:
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": QUERY, "variables": {"login": USER}}).encode(),
        headers={"Authorization": f"bearer {token}", "User-Agent": "profile-stats"},
    )
    with urllib.request.urlopen(req, timeout=30) as res:
        body = json.load(res)
    if body.get("errors"):
        sys.exit(f"GitHub API error: {body['errors']}")
    return body["data"]["user"]


def short_number(n: int) -> str:
    """1951 -> '1.9k+', 640 -> '640'. Rounded down so the card never overstates."""
    if n < 1000:
        return str(n)
    whole, tenth = divmod(n // 100, 10)
    return f"{whole}.{tenth}k+" if tenth else f"{whole}k+"


def set_text(svg: str, x: int, y: int, value: str) -> str:
    """Replace the text of the <text x=".." y=".."> node at that spot."""
    pattern = re.compile(rf'(<text x="{x}" y="{y}">)[^<]*(</text>)')
    if not pattern.search(svg):
        sys.exit(f"profile-stats.svg: no <text> at x={x} y={y}")
    return pattern.sub(lambda m: f"{m.group(1)}{escape(value)}{m.group(2)}", svg, count=1)


def escape(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def cell(s: str | None, limit: int = 90) -> str:
    s = " ".join((s or "").split()).replace("|", "\\|")
    return s if len(s) <= limit else s[: limit - 1].rstrip(" ,.;") + "…"


def recent_block(repos: list[dict]) -> str:
    rows = [
        f"| **[{r['name']}]({r['url']})** | {cell(r['description']) or '—'} | "
        f"{'`' + r['primaryLanguage']['name'] + '`' if r['primaryLanguage'] else '—'} | "
        f"{datetime.fromisoformat(r['pushedAt'].replace('Z', '+00:00')).strftime('%d %b %Y')} |"
        for r in repos
    ]
    return "\n".join([
        START,
        "### recently pushed",
        "",
        "| repo | what it is | language | last push |",
        "|---|---|---|---|",
        *rows,
        "",
        "<sub>this list updates itself every day</sub>",
        END,
    ])


def main() -> None:
    private_token = os.environ.get("PROFILE_TOKEN", "").strip()
    token = private_token or os.environ.get("GITHUB_TOKEN", "").strip()
    if not token:
        sys.exit("Set GITHUB_TOKEN (or PROFILE_TOKEN).")
    user = graphql(token)

    owned = user["owned"]["nodes"]
    public = [r for r in owned if not r["isPrivate"]]
    sees_private = any(r["isPrivate"] for r in owned)
    repo_count = user["owned"]["totalCount"] if sees_private else len(public)
    cal = user["contributionsCollection"]
    contributions = cal["contributionCalendar"]["totalContributions"]

    svg = SVG.read_text()
    svg = set_text(svg, 28, 86, short_number(contributions))
    svg = set_text(svg, 28, 151, "in the last 12 months")
    svg = set_text(svg, 326, 86, str(repo_count))
    svg = set_text(svg, 326, 151, "public + private" if sees_private else "public, my own")
    SVG.write_text(svg)

    recent = [r for r in public if r["name"].lower() != USER.lower()][:RECENT_COUNT]
    readme = README.read_text()
    block = recent_block(recent)
    if START in readme and END in readme:
        readme = re.sub(re.escape(START) + r".*?" + re.escape(END), lambda _: block, readme, flags=re.S)
    else:
        sys.exit(f"README.md: add the {START} / {END} markers where the list should go.")
    README.write_text(readme)

    print(f"repos={repo_count} ({'public + private' if sees_private else 'public'}) "
          f"contributions={contributions} recent={[r['name'] for r in recent]}")


if __name__ == "__main__":
    main()
