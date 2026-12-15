"""Offline regressions for the generated docs and the homepage demo."""

import html
import json
import re
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
refresh = runpy.run_path(str(ROOT / "scripts/refresh-releases.py"))
generate = refresh["llms_full_from_readme"]


class WorktreeDocs(unittest.TestCase):
    def test_legacy_claim_is_qualified_without_losing_details(self):
        text = generate(
            '- **Isolation built in.** "Worktree" creates `.trix/worktrees/<name>` '
            'on branch `trix/<name>`, excluded from git automatically, so parallel '
            'agents never step on each other. See [Review](#review).'
        )
        self.assertNotIn("never step on each other", text)
        self.assertIn("Worktree is off by default", text)
        self.assertIn("Agents in the same folder share files", text)
        self.assertIn("Enable Worktree for each agent", text)
        self.assertIn("`.trix/worktrees/<name>` on branch `trix/<name>`", text)
        self.assertIn("[Review](https://github.com/leofle/trix#review)", text)

    def test_revised_upstream_guidance_is_preserved(self):
        updated = "- **Isolation built in.** Select a separate checkout for each agent."
        self.assertEqual(generate(updated), refresh["LLMS_FULL_HEADER"] + updated + "\n")

    def test_choose_where_edits_land_matches_the_checked_in_fallback(self):
        # Exact upstream bullet from the trix README at d0f8d3c, before link rewriting.
        source = (
            "- **Choose where edits land.** With Worktree off, agents in the same folder edit the "
            "same files. Turn Worktree on for a separate checkout under `.trix/worktrees/<name>` on "
            "branch `trix/<name>`, excluded from Git automatically. Give parallel agents distinct "
            "worktrees to keep their edits separate. A name whose worktree is already there reuses "
            "it, unless an agent of another session is in it (or in a folder under it): then the "
            "form, and `trix spawn --worktree`, say whose it is (`trix/foo is foo's worktree in "
            "session sidebar: pick another name`). A repository can make those worktrees "
            "[runnable](#runnable-worktrees): a setup command, its `.env` files, and a block of "
            "ports for each. Closing an agent keeps its worktree and branch. When it's the last "
            "agent there and the worktree is clean, the close dialog offers `r` to remove it too; "
            "`alt+v` then `X` does the same from the review, once no session uses it "
            "([Review](#review)). Until then git's own lock keeps the worktree from being removed "
            "by hand."
        )
        reviewed = (ROOT / "llms-full.txt").read_text(encoding="utf-8")
        bullet = refresh["isolation_bullet"](reviewed)
        update = refresh["refresh_llms_full"]
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "llms-full.txt"
            for incoming in (source, source.replace("same folder", "same\n  folder")):
                dest.write_text(reviewed, encoding="utf-8")
                with patch.dict(update.__globals__, ROOT=Path(tmp), fetch_readme=lambda: incoming):
                    self.assertTrue(update())
                    self.assertFalse(update())
                self.assertEqual(refresh["isolation_bullet"](dest.read_text(encoding="utf-8")), bullet)
            saved = dest.read_bytes()
            for invalid in (source.replace("With Worktree off", "With Worktree on"),
                            source + " Conflicts are impossible.",
                            source + "\n- **Isolation built in.** Automatically isolated.",
                            source + "\n" + source):
                with patch.dict(update.__globals__, ROOT=Path(tmp), fetch_readme=lambda: invalid):
                    with self.assertRaisesRegex(RuntimeError, "worktree"):
                        update()
                self.assertEqual(dest.read_bytes(), saved)

    def test_wrapped_worktree_claims_and_apostrophes(self):
        for claim in ("step on each other", "overwrite each other's files",
                      "overwrite each other’s files"):
            with self.subTest(claim=claim):
                source = (
                    "- **Isolation built in.** Worktree creates a checkout\n"
                    "  on a branch, so agents running in parallel never\n"
                    f"  {claim}. Keep this detail.\n- **Other feature.** Unrelated."
                )
                text = generate(source)
                self.assertNotIn("never", text)
                self.assertEqual(text.count("Worktree is off by default"), 1)
                self.assertIn("Keep this detail.\n- **Other feature.** Unrelated.", text)

    def test_unrecognized_absolute_claim_stops_refresh_before_writing(self):
        update = refresh["refresh_llms_full"]
        with tempfile.TemporaryDirectory() as tmp:
            fallback = Path(tmp) / "llms-full.txt"
            fallback.write_text("previous copy", encoding="utf-8")
            for claim in ("never overwrite each other's files", "never step on each other",
                          "never overwrite ach other's files", "**never** overwrite one another’s files"):
                with self.subTest(claim=claim):
                    source = f"Using **worktrees** guarantees agents\n  {claim}."
                    with patch.dict(update.__globals__, ROOT=Path(tmp), fetch_readme=lambda: source):
                        with self.assertRaisesRegex(RuntimeError, "worktree"):
                            update()
                    self.assertEqual(fallback.read_text(encoding="utf-8"), "previous copy")

    def test_refresh_requires_the_reviewed_isolation_bullet(self):
        update = refresh["refresh_llms_full"]
        reviewed = "- **Isolation built in.** Worktree is optional. Agents can share a folder."
        with tempfile.TemporaryDirectory() as tmp:
            fallback = Path(tmp) / "llms-full.txt"
            fallback.write_text(reviewed, encoding="utf-8")
            for incoming in ("- **Isolation built in.** Every launch is isolated automatically.",
                             reviewed + " Concurrent edits cannot conflict.", reviewed + "\n" + reviewed,
                             "- **Renamed feature.** Every launch gets a worktree."):
                with self.subTest(incoming=incoming):
                    with patch.dict(update.__globals__, ROOT=Path(tmp), fetch_readme=lambda: incoming):
                        with self.assertRaisesRegex(RuntimeError, "worktree"):
                            update()
                    self.assertEqual(fallback.read_text(encoding="utf-8"), reviewed)
            wrapped = reviewed.replace(" Agents", "\n  Agents") + "\n- **Other change.** New text."
            with patch.dict(update.__globals__, ROOT=Path(tmp), fetch_readme=lambda: wrapped):
                self.assertTrue(update())
            self.assertIn("New text.", fallback.read_text(encoding="utf-8"))

    def test_fallback_matches_the_short_summary(self):
        for name in ("llms.txt", "llms-full.txt"):
            with self.subTest(name=name):
                text = (ROOT / name).read_text(encoding="utf-8")
                self.assertIn("Worktree is off by default", text)
                self.assertIn("Agents in the same folder share files", text)
                self.assertNotIn("parallel agents never step on each other", text)


def find_chrome():
    for name in (os.getenv("CHROME_BIN"), "chromium", "google-chrome",
                 "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"):
        if name and (binary := shutil.which(name)):
            return binary


RELEASE = {
    "tag_name": "v9.0.0", "published_at": "2026-12-15T00:00:00Z",
    "html_url": "https://github.com/leofle/trix/releases/tag/v9.0.0",
    "body": "\n".join(f"* Original {i} by @user in https://github.com/leofle/trix/pull/{i}"
                      for i in range(1, 6)),
}
SUMMARY_CASES = [
    ("{broken", "Original 5"), ("", "Original 5"), ("null", "Original 5"),
    ("[]", "Original 5"), ('{"1": NaN, "5": "Invalid map"}', "Original 5"),
    ('{"1":"","2":"  ","3":42,"4":{},"5":"  Good & <safe>  "}', "Good &amp; &lt;safe&gt;"),
]


def release_page(payload):
    return re.sub(r'(<script type="application/json" id="release-summaries">).*?(</script>)',
                  lambda m: m[1] + payload + m[2], (ROOT / "index.html").read_text(encoding="utf-8"),
                  flags=re.S)


class Releases(unittest.TestCase):
    def test_bad_summary_maps_and_values_fall_back_per_title(self):
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp) / "index.html"
            for payload, expected in SUMMARY_CASES:
                with self.subTest(payload=payload):
                    page.write_text(release_page(payload), encoding="utf-8")
                    refresh["refresh_index"](page, [RELEASE])
                    notes = page.read_text(encoding="utf-8").split('id="rels">')[1].split("</section>")[0]
                    for i in range(1, 5):
                        self.assertIn(f"Original {i} <span", notes)
                    self.assertIn(f"{expected} <span", notes)


class Browser(unittest.TestCase):
    def render(self, markup, reduced=True):
        chrome = find_chrome()
        if not chrome:
            self.skipTest("Set CHROME_BIN to an existing Chromium or Chrome executable")
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for asset in ("commands.css", "commands.js"):
                shutil.copyfile(ROOT / asset, folder / asset)
            runner = folder / "check.html"
            runner.write_text(markup, encoding="utf-8")
            return subprocess.run([
                chrome, "--headless", "--no-first-run", "--disable-background-networking",
                *(["--force-prefers-reduced-motion"] if reduced else []),
                "--dump-dom", "--virtual-time-budget=2000",
                f"--user-data-dir={folder / 'profile'}", runner.as_uri(),
            ], capture_output=True, text=True, timeout=30, check=True).stdout

    def page(self, name="index.html"):
        return (ROOT / name).read_text(encoding="utf-8").replace("<head>", """<head>
<meta http-equiv="Content-Security-Policy" content="connect-src 'none'; style-src 'self' 'unsafe-inline'">""")

    def test_landmarks_and_skip_destination(self):
        for name in ("index.html", "compare/index.html"):
            with self.subTest(name=name):
                result = self.render(self.page(name).replace("</body>", """
<script>
const skip = document.querySelector('a');
const main = document.querySelector('main');
if (skip.hash === '#main' && main.id === 'main' && main.querySelector('h1') &&
    document.querySelectorAll('main').length === 1 &&
    document.querySelector('.brand').ariaLabel === 'trix home' &&
    !document.querySelector('[role=img] h4, #loader, [inert]')) {
  skip.click();
  if (document.activeElement === main) document.body.dataset.navigation = 'ok';
}
</script></body>"""))
                self.assertIn('data-navigation="ok"', result)

    def test_loader_and_intentional_selection(self):
        result = self.render(self.page().replace("</body>", """
<script>
const skip = document.querySelector('.skip-link');
skip.focus();
if (document.querySelector('#loader') && document.activeElement !== skip)
  document.body.dataset.blocked = 'ok';
window.dispatchEvent(new KeyboardEvent('keydown', {key:'Tab'}));
skip.focus();
if (!document.querySelector('#loader') && document.activeElement === skip)
  document.body.dataset.ready = 'ok';
const chips = [...document.querySelectorAll('.chip')];
const pressed = () => chips.filter(c => c.getAttribute('aria-pressed') === 'true');
const mascot = document.querySelector('#state-mascot');
chips[1].focus();
if (document.activeElement !== chips[1] || pressed()[0] !== chips[0]) throw Error('focus selected');
chips[1].click();
chips[2].focus();
chips[2].dispatchEvent(new PointerEvent('pointerenter', {pointerType:'mouse'}));
if (mascot.dataset.state !== 'done' || pressed()[0] !== chips[1]) throw Error('hover selected');
chips[2].dispatchEvent(new PointerEvent('pointerleave'));
if (mascot.dataset.state === 'blocked' && pressed().length === 1)
  document.body.dataset.selection = 'ok';
</script></body>"""), reduced=False)
        for key in ("blocked", "ready", "selection"):
            self.assertIn(f'data-{key}="ok"', result.split('<body', 1)[1].split('>', 1)[0])

    def test_browser_summary_fallback(self):
        for payload, expected in SUMMARY_CASES:
            with self.subTest(payload=payload):
                page = release_page(payload).replace("<head>", """<head>
<meta http-equiv="Content-Security-Policy" content="connect-src 'none'; style-src 'self' 'unsafe-inline'">
<script>window.fetch = async () => ({ok:true, json:async () => [%s]});</script>""" % json.dumps(RELEASE))
                notes = self.render(page).split('id="rels">')[1].split("</section>")[0]
                for i in range(1, 5):
                    self.assertIn(f"Original {i} <span", notes)
                self.assertIn(f"{expected} <span", notes)

    def test_notices_and_terminal_rows_fit(self):
        # Iframes allow true narrow layouts even when Chrome limits window size.
        widths = [320, 375, 760, 761, 768, 800, 840, 850, 851, 901, 960, 961, 1280]
        result = self.render(f"""<!doctype html><body>
<template id="source">{html.escape(self.page())}</template>
<script>
const widths = {widths};
""" + """
for (const width of widths) {
  const frame = document.createElement('iframe');
  frame.width = width;
  frame.srcdoc = document.querySelector('#source').content.textContent;
  frame.onload = () => {
    const doc = frame.contentDocument;
    const toast = doc.querySelector('.toast');
    const fits = el => el.clientWidth > 0 && el.scrollWidth <= el.clientWidth
      && el.getBoundingClientRect().right <= width
      && el.scrollHeight <= el.clientHeight;
    if (!fits(toast)) throw Error('toast clipped');
    toast.textContent += ' ' + 'x'.repeat(120);
    if (!fits(toast)) throw Error('long toast clipped');
    if (width > 760) {
      const strip = doc.querySelector('.strip.on');
      if (!strip || !fits(strip) || !strip.textContent.includes('alt+a'))
        throw Error('permission strip clipped or missing');
      frame.contentWindow.scrollTo(0, strip.getBoundingClientRect().top - 8);
      const title = doc.querySelector('.ptitle').getBoundingClientRect();
      const front = doc.elementFromPoint(title.left + title.width / 2, title.top + title.height / 2);
      const notice = strip.getBoundingClientRect();
      const prompt = doc.querySelector('.lines .u');
      const promptTop = prompt.getBoundingClientRect().top;
      if (!strip.contains(front) || notice.top > title.top || notice.bottom < title.bottom ||
          notice.left > title.left || notice.right < title.right ||
          notice.bottom > promptTop || frame.contentWindow.getComputedStyle(strip).opacity !== '1')
        throw Error('permission strip must cover only the title');
      // The outer terminal can fit while its title or individual rows are ellipsized.
      const pane = doc.querySelector('#term .pane');
      const rows = pane.querySelectorAll('.ptitle, .lines div, .pfoot');
      if (!fits(pane) || !pane.querySelector('.lines .u') || ![...rows].every(fits))
        throw Error('terminal content clipped or missing');
      const terminal = doc.querySelector('#term');
      const height = terminal.offsetHeight;
      strip.classList.remove('on');
      strip.replaceChildren(); // The first frame has no prior notice.
      if (prompt.getBoundingClientRect().top !== promptTop)
        throw Error('notice moves the prompt');
      if (terminal.offsetHeight !== height) throw Error('notice moves the controls');
    }
    frame.dataset.passed = width;
  };
  document.body.append(frame);
}
</script>""")
        for width in widths:
            with self.subTest(width=width):
                self.assertIn(f'data-passed="{width}"', result.split('</template>')[-1])


if __name__ == "__main__":
    unittest.main()
