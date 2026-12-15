#!/usr/bin/env python3
"""Refresh the generated bits of the site before a GitHub Pages deploy.

1. The built-in copy of the latest trix releases in index.html (and the
   softwareVersion in JSON-LD). The page also fetches releases when it
   loads; this copy is what no-JS crawlers, and visitors whose GitHub
   request fails, see.
2. llms-full.txt, generated from the trix README, with local links
   rewritten, the README's performance figures omitted and the worktree
   default clarified.
3. sitemap.xml lastmod dates, bumped only for files this run rewrote.

The Pages workflow runs it before every deploy. If a GitHub request fails,
the committed copies stay in place so the deploy can still go ahead.

    python3 scripts/refresh-releases.py            # all of the above
    python3 scripts/refresh-releases.py page.html  # use this file instead of index.html

It reads GITHUB_TOKEN from the environment if set, for a higher API limit.
"""
import base64
import html
import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RELEASES_API = "https://api.github.com/repos/leofle/trix/releases?per_page=10"
README_API = "https://api.github.com/repos/leofle/trix/contents/README.md?ref=main"
REPO = "https://github.com/leofle/trix"
SITE = "https://trixapp.ai"

# The same rules as the page's script (see "version and what's new" in index.html).
NOISE = re.compile(r"^Version \d|\btests?\b|\bCI\b", re.I)
LINE = re.compile(r"^[*-] (?!@)(.+?)(?: by @[\w-]+)?(?: in (https://github\.com/[\w./-]+/pull/(\d+)))?\s*$")

# The README's "Fast." bullet cites fps, CPU and RAM figures. We don't
# repeat those here (there is no published comparison benchmark).
FAST_BULLET = re.compile(
    r"^- \*\*Fast\.\*\* Rust, with `alacritty_terminal` as the VT engine.*\n",
    re.M,
)
STACK_BULLET = (
    "- **Stack.** Written in Rust, with `alacritty_terminal` as the VT engine "
    "(the same one Zed uses) and `ratatui`.\n"
)

# Match only the legacy clause, including soft line breaks in the Markdown.
# Preserve surrounding paths, reuse rules, links and any revised guidance.
ISOLATION_CLAIM = re.compile(
    r",\s+so\s+(?:parallel\s+agents|agents\s+(?:running|working)\s+in\s+parallel)\s+"
    r"never\s+(?:step\s+on\s+each\s+other|overwrite\s+each\s+other['’]s\s+files)\.",
    re.I,
)
WORKTREE_DEFAULT = "Worktree is off by default. Agents in the same folder share files."
WORKTREE_NOTE = (
    f". {WORKTREE_DEFAULT} "
    "Enable Worktree for each agent to keep edits in separate folders and branches, "
    "then review and merge the changes."
)
# The revised README explains both choices but leaves the default implicit.
WORKTREE_OPENING = re.compile(
    r"^(- \*\*Choose where edits land\.\*\*)\s+With\s+Worktree\s+off,\s+agents\s+"
    r"in\s+the\s+same\s+folder\s+edit\s+the\s+same\s+files\.", re.M,
)

SITEMAP_PATHS = {
    f"{SITE}/": "index.html",
    f"{SITE}/compare/": "compare/index.html",
    f"{SITE}/llms-full.txt": "llms-full.txt",
}

LLMS_FULL_HEADER = """\
# trix

> Full documentation for AI assistants and crawlers, generated from the [trix README](https://github.com/leofle/trix#readme). If this file and the README disagree, the README is the source of truth.

- [Website](https://trixapp.ai/)
- [Compare](https://trixapp.ai/compare/): how trix differs from tmux, Rex and claude-squad
- [Source](https://github.com/leofle/trix): MIT licensed, Linux and macOS
- [Short summary](https://trixapp.ai/llms.txt)

This copy points relative links at GitHub, omits images and the “Fast” bullet’s performance figures, and clarifies when worktrees separate edits.

---

"""


def today():
    return datetime.now(timezone.utc).date().isoformat()


def github_get(url, accept="application/vnd.github+json"):
    req = urllib.request.Request(url, headers={"Accept": accept})
    if os.environ.get("GITHUB_TOKEN"):
        req.add_header("Authorization", "Bearer " + os.environ["GITHUB_TOKEN"])
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read(), r.headers


def fetch_releases():
    raw, _ = github_get(RELEASES_API)
    return json.loads(raw)


def fetch_readme():
    raw, _ = github_get(README_API)
    data = json.loads(raw)
    if data.get("encoding") == "base64":
        return base64.b64decode(data["content"]).decode("utf-8")
    # fallback, if GitHub ever returns raw text
    if isinstance(data.get("content"), str) and not data.get("encoding"):
        return data["content"]
    raise RuntimeError("unexpected README payload from GitHub")


def esc(s):
    return html.escape(s, quote=False)


def attr(s):
    return html.escape(s, quote=True).replace("&#x27;", "'")


def day(iso):
    d = datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ")
    return f"{d:%b} {d.day}, {d.year}"


def changes(body):
    out = []
    for line in re.split(r"^## New Contributors", body or "", flags=re.M)[0].split("\n"):
        m = LINE.match(line.rstrip("\r"))
        if m and not NOISE.search(m[1]):
            out.append(m)
    return out


def render(rels, summaries):
    # Keep this fallback in sync with the browser. One bad override should
    # not hide the corresponding GitHub title or discard other valid entries.
    summaries = {
        key: value.strip() for key, value in summaries.items()
        if isinstance(value, str) and value.strip()
    } if isinstance(summaries, dict) else {}
    latest = rels[0]["tag_name"]
    shown = [(r, c) for r in rels if (c := changes(r["body"]))][:3]
    blocks = []
    for r, items in shown:
        lis = "\n".join(
            f'          <li><a href="{attr(m[2])}">{esc(summaries.get(m[3], m[1]))} <span class="pr">#{m[3]}</span></a></li>'
            if m[2] else f"          <li>{esc(m[1])}</li>"
            for m in items)
        is_latest = r["tag_name"] == latest
        pill = '<span class="pill">latest</span>' if is_latest else ""
        blocks.append(
            f'      <div class="rel{" latest" if is_latest else ""}">\n'
            f'        <div><a class="tag" href="{attr(r["html_url"])}">{esc(r["tag_name"])}</a>'
            f'<span class="when">{day(r["published_at"])}</span>'
            f"{pill}</div>\n"
            f"        <ul>\n{lis}\n        </ul>\n"
            f"      </div>")
    return "\n".join(blocks)


def write_if_changed(path: Path, text: str) -> bool:
    old = path.read_text(encoding="utf-8") if path.exists() else None
    if old == text:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return True


def reject_non_json_number(value):
    # Python accepts NaN and infinities by default, unlike JSON.parse.
    raise ValueError(f"invalid JSON number: {value}")


def refresh_index(page: Path, rels) -> bool:
    latest = rels[0]
    src = page.read_text(encoding="utf-8")
    match = re.search(r'<script type="application/json" id="release-summaries">(.*?)</script>', src, re.S)
    try:
        summaries = json.loads(match[1], parse_constant=reject_non_json_number) if match else {}
    except ValueError:
        summaries = {}
    new, n = re.subn(
        r'(<div class="rels" id="rels">\n).*?(\n    </div>\n  </section>)',
        lambda m: m[1] + render(rels, summaries) + m[2],
        src,
        count=1,
        flags=re.S,
    )
    if n != 1:
        raise RuntimeError("couldn't find the releases list in " + str(page))
    new = re.sub(r"(data-version>)v[\w.-]+(<)", lambda m: m[1] + latest["tag_name"] + m[2], new)
    new = re.sub(
        r"(data-version-date>)\([^)]*\)(<)",
        lambda m: f'{m[1]}({day(latest["published_at"])}){m[2]}',
        new,
    )
    if write_if_changed(page, new):
        print(f"{page} now shows {latest['tag_name']} ({day(latest['published_at'])})")
        return True
    print(f"{page} already shows {latest['tag_name']}")
    return False


def refresh_software_version(paths, tag) -> list[Path]:
    changed = []
    for path in paths:
        if not path.exists():
            continue
        src = path.read_text(encoding="utf-8")
        new, n = re.subn(
            r'("softwareVersion":\s*")[^"]+(")',
            lambda m, t=tag: m[1] + t + m[2],
            src,
        )
        if n == 0:
            continue
        if write_if_changed(path, new):
            print(f"{path} softwareVersion is now {tag}")
            changed.append(path)
        else:
            print(f"{path} softwareVersion already {tag}")
    return changed


def absolutize_readme(md: str) -> str:
    def repl_link(m):
        text, url = m.group(1), m.group(2)
        if re.match(r"^[a-z][a-z0-9+.-]*:", url, re.I):
            return m.group(0)
        if url.startswith("#"):
            return f"[{text}]({REPO}{url})"
        return f"[{text}]({REPO}/blob/main/{url})"

    # Images first so they aren't treated as ordinary links.
    md = re.sub(r"!\[[^\]]*\]\([^)]+\)\n?", "", md)
    md = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", repl_link, md)
    return md


def llms_full_from_readme(md: str) -> str:
    body = FAST_BULLET.sub(STACK_BULLET, md)
    if body == md and FAST_BULLET.search(md):
        raise RuntimeError("Fast bullet matched but was not replaced")
    if "120 fps" in body or "0.4%" in body or "10 MB of RAM" in body:
        raise RuntimeError("performance figures are still in the generated llms-full.txt")
    body = ISOLATION_CLAIM.sub(WORKTREE_NOTE, body)
    body = WORKTREE_OPENING.sub(r"\1 " + WORKTREE_DEFAULT, body)
    body = absolutize_readme(body)
    # A changed lead-in or formatting must not silently republish the guarantee.
    prose = " ".join(re.sub(r"[*_`]", "", body).split())
    if re.search(r"\bnever (?:step on|overwrite) (?:e?ach other|one another)\b", prose, re.I):
        raise RuntimeError("unqualified worktree isolation claim remains in llms-full.txt")
    body = re.sub(r"\n{3,}", "\n\n", body).strip() + "\n"
    return LLMS_FULL_HEADER + body


def isolation_bullet(text: str) -> str:
    """Compare the whole reviewed bullet, ignoring Markdown line wrapping."""
    bullets = re.findall(
        r"^- \*\*(?:Isolation built in|Choose where edits land)\.\*\*.*?(?=\n(?:[-*] |[ \t]*\n|#)|\Z)",
        text, re.M | re.S,
    )
    if len(bullets) != 1:
        raise RuntimeError("expected one worktree isolation bullet in llms-full.txt")
    return " ".join(bullets[0].split())


def refresh_llms_full() -> bool:
    dest = ROOT / "llms-full.txt"
    text = llms_full_from_readme(fetch_readme())
    # Never infer that new wording is safe just because a phrase didn't match.
    # The checked-in fallback is the reviewed reference for this one bullet.
    if isolation_bullet(text) != isolation_bullet(dest.read_text(encoding="utf-8")):
        raise RuntimeError("worktree isolation guidance changed; review it before refreshing llms-full.txt")
    if write_if_changed(dest, text):
        print(f"{dest} regenerated from the trix README ({len(text)} bytes)")
        return True
    print(f"{dest} already matches the current README")
    return False


def existing_lastmods(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    src = path.read_text(encoding="utf-8")
    locs = re.findall(
        r"<loc>\s*([^<]+)\s*</loc>\s*<lastmod>\s*([^<]+)\s*</lastmod>",
        src,
    )
    return {loc.strip(): mod.strip() for loc, mod in locs}


def refresh_sitemap(rewritten: set[str]) -> bool:
    path = ROOT / "sitemap.xml"
    prev = existing_lastmods(path)
    today_s = today()
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ]
    for loc, rel in SITEMAP_PATHS.items():
        lastmod = today_s if rel in rewritten else prev.get(loc, today_s)
        lines += [
            "  <url>",
            f"    <loc>{loc}</loc>",
            f"    <lastmod>{lastmod}</lastmod>",
            "  </url>",
        ]
    lines += ["</urlset>", ""]
    if write_if_changed(path, "\n".join(lines)):
        print(f"{path} updated")
        return True
    print(f"{path} unchanged")
    return False


def main():
    page = Path(sys.argv[1] if len(sys.argv) > 1 else "index.html")
    if not page.is_absolute():
        page = (Path.cwd() / page).resolve()
    os.chdir(ROOT)

    errors = []
    rewritten: set[str] = set()
    tag = None

    try:
        rels = [r for r in fetch_releases() if not r.get("draft")]
        if not rels:
            raise RuntimeError("no releases found")
        tag = rels[0]["tag_name"]
        if refresh_index(page, rels):
            try:
                rewritten.add(str(page.relative_to(ROOT)))
            except ValueError:
                rewritten.add(page.name)
        for changed in refresh_software_version(
            [ROOT / "index.html", ROOT / "compare" / "index.html"],
            tag,
        ):
            rewritten.add(str(changed.relative_to(ROOT)))
    except (urllib.error.URLError, TimeoutError, RuntimeError, json.JSONDecodeError, OSError) as e:
        errors.append(f"releases: {e}")
        print(f"warning: leaving the committed release copy in place ({e})", file=sys.stderr)

    try:
        if refresh_llms_full():
            rewritten.add("llms-full.txt")
    except (urllib.error.URLError, TimeoutError, RuntimeError, json.JSONDecodeError, OSError) as e:
        errors.append(f"llms-full.txt: {e}")
        print(f"warning: leaving the committed llms-full.txt in place ({e})", file=sys.stderr)

    try:
        refresh_sitemap(rewritten)
    except OSError as e:
        errors.append(f"sitemap.xml: {e}")
        print(f"warning: couldn't update sitemap.xml ({e})", file=sys.stderr)

    if errors:
        sys.exit("refresh failed: " + "; ".join(errors))


if __name__ == "__main__":
    main()
