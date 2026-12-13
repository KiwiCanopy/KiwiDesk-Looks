"""Tells a submitter how their look is doing after review, with one
comment on the submission issue for each step:

- merged: the pull request is merged; the look goes live with the
  next website update.
- live:   after a rebuild request (deploy.yml), once the gallery page
  itself shows the look as merged, with a link to its spot there.

Each comment carries a hidden marker, so a step comments once per
submission however often a workflow reruns. Commenting on a closed
issue leaves it closed.

Run by .github/workflows/merged.yml and deploy.yml with GH_TOKEN set.
Usage: python3 scripts/announce.py merged <pr-number>
       python3 scripts/announce.py live
"""

import datetime
import json
import os
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPO = os.environ.get("GITHUB_REPOSITORY", "KiwiCanopy/KiwiDesk-Looks")
SITE = "https://kiwidesk.kiwicanopy.com/looks/"
BRANCH = "submission/"
# A look merged up to this long before the last rebuild request may
# have reached index.json only after it, so it is still looked for.
WINDOW = datetime.timedelta(days=7)
MARKERS = {"merged": "<!-- looks:merged -->", "live": "<!-- looks:live -->"}
ID = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
CLOSES = re.compile(r"^closes #(\d+)\s*$", re.IGNORECASE | re.MULTILINE)
# A look's detail section (KiwiDesk site/src/components/Looks.astro);
# card and title ids carry a suffix after `_`, which an id cannot hold.
DETAIL = re.compile(r'<article\b[^>]*\bid="look-([a-z0-9-]+)"')
VERSION = re.compile(r"\bversion (\d+)\b")

MERGED_TEXT = (
    "Merged, thanks! Your look goes live with the next website update,"
    " which can take up to a day. I'll comment here once it's on the"
    " site."
)


def live_text(ident):
    return f"Your look is live now: {SITE}#look-{ident}"


def issue_from_body(body):
    """The submission issue a pull request body closes, or None."""
    match = CLOSES.search(body or "")
    return int(match.group(1)) if match else None


def look_id(branch):
    """The look id of a `submission/<id>` branch, or None."""
    if not branch.startswith(BRANCH):
        return None
    ident = branch[len(BRANCH):]
    return ident if ID.match(ident) else None


BOT = "github-actions"


def has_marker(comments, step):
    """Whether one of the issue's comments already made this step.
    comments: a list of {"body", "author": {"login"}}; only the bot's
    own comments count, so a quoted marker never silences it."""
    marker = MARKERS[step]
    return any(marker in (c.get("body") or "")
               and (c.get("author") or {}).get("login") == BOT
               for c in comments)


def page_versions(html):
    """{look id: version} as the gallery page shows them. A look
    without a version line was never updated: version 1."""
    starts = [(m.start(), m.group(1)) for m in DETAIL.finditer(html)]
    shown = {}
    for i, (start, ident) in enumerate(starts):
        end = starts[i + 1][0] if i + 1 < len(starts) else len(html)
        match = VERSION.search(html, start, end)
        shown[ident] = int(match.group(1)) if match else 1
    return shown


def rebuilt_merges(prs, rebuilt, since):
    """The (issue, look id) of each submission merged after `since`
    whose merge the last rebuild request includes.

    prs:     merged pull requests, each {"headRefName", "body",
             "mergedAt" (ISO 8601), "mergeCommit": {"oid"}}
    rebuilt: sha -> whether the rebuild's index.json includes it
    since:   aware datetime; older merges are left alone
    """
    found = []
    for pr in prs:
        ident = look_id(pr.get("headRefName", ""))
        issue = issue_from_body(pr.get("body"))
        if not ident or not issue:
            continue
        merged = datetime.datetime.fromisoformat(
            pr["mergedAt"].replace("Z", "+00:00"))
        if merged >= since and rebuilt(pr["mergeCommit"]["oid"]):
            found.append((issue, ident))
    return found


def is_live(ident, expected, shown):
    """Whether the page shows the look at least at the version the
    rebuild's index.json holds: an update counts once it shows."""
    return ident in expected and shown.get(ident, 0) >= expected[ident]


def gh(*args):
    return subprocess.run(["gh", *args], check=True, capture_output=True,
                          text=True).stdout


def comments_of(issue):
    out = gh("issue", "view", str(issue), "--repo", REPO,
             "--json", "comments")
    return json.loads(out)["comments"]


def comment(issue, step, text):
    gh("issue", "comment", str(issue), "--repo", REPO,
       "--body", f"{text}\n\n{MARKERS[step]}")
    print(f"#{issue}: told ({step})")


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True,
                          text=True)


def merged(number):
    pr = json.loads(gh("pr", "view", str(number), "--repo", REPO, "--json",
                       "headRefName,body,state"))
    issue = issue_from_body(pr["body"])
    if pr["state"] != "MERGED" or not look_id(pr["headRefName"]) or not issue:
        print("Not a merged look submission")
    elif has_marker(comments_of(issue), "merged"):
        print(f"#{issue}: already told (merged)")
    else:
        comment(issue, "merged", MERGED_TEXT)


def live():
    tag = "refs/tags/deployed"
    if git("rev-parse", "-q", "--verify", tag).returncode:
        print("No rebuild requested yet")
        return
    # The last index.json the rebuild read, and the merges it holds.
    head = git("log", "-1", "--format=%H", tag, "--", "index.json")
    head = head.stdout.strip()
    stamp = git("for-each-ref", "--format=%(taggerdate:unix)", tag)
    since = datetime.datetime.fromtimestamp(
        int(stamp.stdout.strip()), datetime.timezone.utc) - WINDOW
    index = json.loads(git("show", f"{head}:index.json").stdout)
    expected = {l["id"]: l.get("version", 1) for l in index["looks"]}
    prs = json.loads(gh("pr", "list", "--repo", REPO, "--state", "merged",
                        "--search", f"head:{BRANCH}", "--limit", "50",
                        "--json", "headRefName,body,mergedAt,mergeCommit"))

    def rebuilt(sha):
        return git("merge-base", "--is-ancestor", sha, head).returncode == 0

    waiting = [(issue, ident)
               for issue, ident in rebuilt_merges(prs, rebuilt, since)
               if not has_marker(comments_of(issue), "live")]
    if not waiting:
        print("No look waiting to be told it is live")
        return
    # The site refuses Python's default user agent.
    req = urllib.request.Request(SITE, headers={"User-Agent": "Mozilla/5.0"
                                                " (KiwiDesk-Looks)"})
    try:
        with urllib.request.urlopen(req, timeout=30) as res:
            shown = page_versions(res.read().decode("utf-8"))
    except OSError as err:
        print(f"::warning::Gallery page unread, next run retries: {err}")
        return
    for issue, ident in waiting:
        if is_live(ident, expected, shown):
            comment(issue, "live", live_text(ident))
        else:
            print(f"#{issue}: {ident} not on the site yet")


def main(argv):
    if argv[1:2] == ["merged"] and len(argv) == 3 and argv[2].isdigit():
        merged(int(argv[2]))
    elif argv[1:] == ["live"]:
        live()
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv)
