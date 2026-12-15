"""Offline regressions for the generated docs and the homepage demo."""

import html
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


class DemoLayout(unittest.TestCase):
    def test_notices_and_terminal_rows_fit(self):
        chrome = find_chrome()
        if not chrome:
            self.skipTest("Set CHROME_BIN to an existing Chromium or Chrome executable")
        # Iframes allow true narrow layouts even when Chrome limits window size.
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            page = (ROOT / "index.html").read_text(encoding="utf-8")
            for asset in ("commands.css", "commands.js"):
                shutil.copyfile(ROOT / asset, folder / asset)
            page = page.replace("<head>", """<head>
<meta http-equiv="Content-Security-Policy" content="connect-src 'none'; style-src 'self' 'unsafe-inline'">""")

            widths = [320, 375, 760, 761, 768, 800, 840, 850, 851, 901, 960, 961, 1280]
            runner = folder / "check.html"
            runner.write_text(f"""<!doctype html><body>
<template id="source">{html.escape(page)}</template>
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
</script>""", encoding="utf-8")
            result = subprocess.run([
                chrome, "--headless", "--no-first-run", "--disable-background-networking",
                "--force-prefers-reduced-motion", "--dump-dom", "--virtual-time-budget=2000",
                f"--user-data-dir={folder / 'profile'}", runner.as_uri(),
            ], capture_output=True, text=True, timeout=30, check=True)
            for width in widths:
                with self.subTest(width=width):
                    self.assertIn(f'data-passed="{width}"', result.stdout.split('</template>')[-1])


if __name__ == "__main__":
    unittest.main()
