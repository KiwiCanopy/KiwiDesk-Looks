"""Tests for scripts/announce.py. Run: python3 -m unittest discover tests"""

import datetime
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import announce  # noqa: E402

SINCE = datetime.datetime(2026, 12, 6, tzinfo=datetime.timezone.utc)


def pr(ident, issue, merged="2026-12-13T01:13:15Z", sha=None):
    return {"headRefName": f"submission/{ident}",
            "body": f"Submitted by @anna in #{issue}.\n\nCloses #{issue}\n",
            "mergedAt": merged, "mergeCommit": {"oid": sha or ident}}


def page(*looks):
    """A gallery page with one detail section per (id, version line)."""
    parts = ["<html><ul id=\"looks-grid\"></ul>"]
    for ident, line in looks:
        parts.append(f'<article class="detail astro-u7ouxo6h" '
                     f'id="look-{ident}" '
                     f'role="dialog"><h2 id="look-{ident}_title">x</h2>'
                     f"<p>{line}</p></article>")
    return "".join(parts) + "</html>"


class IssueAndId(unittest.TestCase):
    def test_closes_line_names_the_issue(self):
        body = "Submitted by @anna in #27.\n\nCloses #27\n"
        self.assertEqual(announce.issue_from_body(body), 27)

    def test_mention_alone_is_no_issue(self):
        self.assertIsNone(announce.issue_from_body("Submitted in #27."))
        self.assertIsNone(announce.issue_from_body(None))

    def test_only_submission_branches_name_a_look(self):
        self.assertEqual(announce.look_id("submission/dusk-2"), "dusk-2")
        self.assertIsNone(announce.look_id("feat/look-format-6"))
        self.assertIsNone(announce.look_id("submission/../x"))


class Marker(unittest.TestCase):
    def test_the_bots_marked_comment_counts(self):
        comments = [{"body": "Merged!\n\n<!-- looks:merged -->",
                     "author": {"login": "github-actions"}}]
        self.assertTrue(announce.has_marker(comments, "merged"))
        self.assertFalse(announce.has_marker(comments, "live"))

    def test_a_quoted_marker_from_a_person_does_not(self):
        comments = [{"body": "> <!-- looks:live -->",
                     "author": {"login": "anna"}}]
        self.assertFalse(announce.has_marker(comments, "live"))

    def test_text_carries_the_link_to_the_looks_spot(self):
        self.assertEqual(announce.live_text("dusk"),
                         "Your look is live now: "
                         "https://kiwidesk.kiwicanopy.com/looks/#look-dusk")


class PageVersions(unittest.TestCase):
    def test_reads_each_looks_version(self):
        html = page(("dusk", "Added Dec 13, 2026"),
                    ("noon", "Updated Nov 28, 2026 · version 3"))
        self.assertEqual(announce.page_versions(html),
                         {"dusk": 1, "noon": 3})

    def test_card_ids_are_not_detail_sections(self):
        html = ('<li id="look-dusk_card" data-look="dusk"></li>'
                '<article class="detail" id="look-dusk_title"></article>')
        self.assertEqual(announce.page_versions(html), {})


class RebuiltMerges(unittest.TestCase):
    def test_new_since_the_rebuild(self):
        prs = [pr("dusk", 21), pr("noon", 23, sha="later")]
        found = announce.rebuilt_merges(prs, lambda sha: sha != "later",
                                        SINCE)
        self.assertEqual(found, [(21, "dusk")])

    def test_old_merges_are_left_alone(self):
        prs = [pr("dusk", 7, merged="2026-10-28T20:43:54Z")]
        self.assertEqual(announce.rebuilt_merges(prs, lambda s: True,
                                                 SINCE), [])

    def test_other_pull_requests_are_skipped(self):
        other = pr("dusk", 21)
        other["headRefName"] = "feat/look-format-6"
        no_issue = pr("noon", 23)
        no_issue["body"] = "Submitted by @anna."
        self.assertEqual(announce.rebuilt_merges([other, no_issue],
                                                 lambda s: True, SINCE), [])


class IsLive(unittest.TestCase):
    def test_new_look_counts_once_shown(self):
        self.assertTrue(announce.is_live("dusk", {"dusk": 1}, {"dusk": 1}))
        self.assertFalse(announce.is_live("dusk", {"dusk": 1}, {}))

    def test_update_counts_only_at_its_version(self):
        self.assertFalse(announce.is_live("noon", {"noon": 4}, {"noon": 3}))
        self.assertTrue(announce.is_live("noon", {"noon": 4}, {"noon": 4}))

    def test_look_missing_from_the_index_is_not_live(self):
        self.assertFalse(announce.is_live("gone", {}, {"gone": 1}))


class Idempotence(unittest.TestCase):
    """A rerun finds the marker it left and posts nothing more."""

    def setUp(self):
        self.posted = {}
        self.saved = announce.gh, announce.comments_of
        announce.gh = self.fake_gh
        announce.comments_of = lambda issue: [
            {"body": body, "author": {"login": "github-actions"}}
            for body in self.posted.get(issue, [])]

    def tearDown(self):
        announce.gh, announce.comments_of = self.saved

    def fake_gh(self, *args):
        if args[:2] == ("pr", "view"):
            return ('{"headRefName": "submission/dusk", "state": "MERGED",'
                    ' "body": "Closes #21\\n"}')
        if args[:2] == ("issue", "comment"):
            self.posted.setdefault(int(args[2]), []).append(args[-1])
            return ""
        raise AssertionError(args)

    def test_merged_comments_once(self):
        announce.merged(32)
        announce.merged(32)
        self.assertEqual(len(self.posted[21]), 1)
        self.assertIn(announce.MERGED_TEXT, self.posted[21][0])
        self.assertIn(announce.MARKERS["merged"], self.posted[21][0])


if __name__ == "__main__":
    unittest.main()
