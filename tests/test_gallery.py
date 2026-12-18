"""Tests for the gallery scripts. Run: python3 -m unittest discover tests"""

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import build_index  # noqa: E402
import lookcheck  # noqa: E402
import looksim  # noqa: E402
import looktags  # noqa: E402
import previews  # noqa: E402
import sync  # noqa: E402
import submission  # noqa: E402

LOOK = {
    "format": 3,
    "author": "Anna",
    "look": {
        "name": "Dusk",
        "style": {
            "kiwishelf.thickness": 40,
            "kiwishelf.liquid_glass": True,
            "kiwishelf.font_family": "Avenir Next",
            "border.sheen": -0.3,
            "border.corner_style": "rounded",
            "gap.global": {
                "inner": {"horizontal": 8, "vertical": 8},
                "outer": {"top": 8, "bottom": 8, "left": 8, "right": 8},
            },
        },
        "colors": {
            "kiwishelf.fill_color": "#1A1A2EA5",
            "border.focused_color": "#564AB6",
            "sticky.color": "",
        },
    },
}
META = {"tags": ["calm", "pastel"], "description": "A calm violet evening.",
        "submitted_by": "anna"}


def write_folder(root, ident, look=None, meta=None):
    folder = Path(root) / ident
    folder.mkdir(parents=True)
    (folder / "look.json").write_text(json.dumps(look or LOOK))
    (folder / "meta.json").write_text(json.dumps(meta or META))
    return folder


class LookcheckTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def errors(self, look=None, meta=None, ident="dusk"):
        return lookcheck.check_folder(
            write_folder(self.root, ident, look, meta))

    def broken(self, edit):
        look = copy.deepcopy(LOOK)
        edit(look)
        return self.errors(look)

    def test_valid_folder_passes(self):
        self.assertEqual(self.errors(), [])

    def test_unknown_style_key_is_refused(self):
        errs = self.broken(lambda l: l["look"]["style"].update(
            {"space_bar.visibility": "always"}))
        self.assertIn("style space_bar.visibility is not a look setting", errs)

    def test_lua_or_code_cannot_ride_in(self):
        errs = self.broken(lambda l: l.update({"init_lua": "os.execute()"}))
        self.assertIn("look.json has an unknown key: init_lua", errs)

    def test_wrong_value_types_are_refused(self):
        def edit(look):
            look["look"]["style"]["kiwishelf.liquid_glass"] = "yes"
            look["look"]["style"]["border.corner_style"] = "wavy"
            look["look"]["style"]["kiwishelf.thickness"] = 900
        errs = self.broken(edit)
        self.assertEqual(len(errs), 3, errs)

    def test_bad_colors_are_refused_but_automatic_may_be_empty(self):
        errs = self.broken(lambda l: l["look"]["colors"].update(
            {"border.focused_color": "", "kiwishelf.item_color": "red"}))
        self.assertEqual(len(errs), 2, errs)

    def test_format_3_keys_are_checked(self):
        def edit(look):
            look["look"]["style"].update({
                "kiwishelf.reading_contrast": 2.2,
                "kiwishelf.pocket_edge": "top",
                "kiwishelf.pocket_position": 82,
            })
        self.assertEqual(self.broken(edit), [])

    def test_format_3_values_are_refused_out_of_range(self):
        def wrong(look):
            look["look"]["style"].update({
                "kiwishelf.reading_contrast": 5,
                "kiwishelf.pocket_edge": "middle",
                "kiwishelf.pocket_position": 101,
            })
        self.assertEqual(len(self.broken(wrong)), 3)

    def test_retired_drag_colors_are_refused(self):
        drag = {"drag.ghost.fill_color": "#FFFFFF33"}
        errs = self.broken(lambda l: l["look"]["colors"].update(drag))
        self.assertIn("color drag.ghost.fill_color is not a look color",
                      errs)

    def test_newer_format_is_refused(self):
        errs = self.broken(lambda l: l.update({"format": 99}))
        self.assertTrue(any("newer" in e for e in errs), errs)

    def test_format_6_keys_are_checked(self):
        def edit(look):
            look["format"] = 6
            look["look"]["style"].update({
                "kiwishelf.handle_thickness": 4,
                "animations.on_reveal": True,
            })
            look["look"]["colors"]["kiwishelf.handle_color"] = "#0A84FF"
        self.assertEqual(self.broken(edit), [])

    def test_handle_color_may_be_automatic(self):
        def edit(look):
            look["format"] = 6
            look["look"]["colors"]["kiwishelf.handle_color"] = ""
        self.assertEqual(self.broken(edit), [])

    def test_handle_thickness_is_refused_out_of_range(self):
        def edit(look):
            look["format"] = 6
            look["look"]["style"]["kiwishelf.handle_thickness"] = 7
        self.assertIn("style kiwishelf.handle_thickness must be between "
                      "2 and 6", self.broken(edit))

    def test_retired_durations_pass_below_format_5(self):
        def edit(look):
            look["format"] = 4
            look["look"]["style"].update({
                "animations.duration": 300,
                "animations.reveal_duration": 0,
            })
        self.assertEqual(self.broken(edit), [])

    def test_retired_durations_are_refused_from_format_5(self):
        def edit(look):
            look["format"] = 5
            look["look"]["style"]["animations.duration"] = 300
        self.assertIn("style animations.duration is not a look setting",
                      self.broken(edit))

    def test_retired_duration_values_are_still_checked(self):
        def edit(look):
            look["look"]["style"]["animations.duration"] = 9000
        self.assertIn("style animations.duration must be between 0 and "
                      "5000", self.broken(edit))

    def test_a_look_carrying_its_wallpaper_is_refused(self):
        name = "a" * 64 + ".png"

        def edit(look):
            look["format"] = 6
            look["look"]["wallpaper"] = name
            look["wallpapers"] = {name: "iVBORw0KGgo="}
        errs = self.broken(edit)
        self.assertEqual(errs, [lookcheck.WALLPAPER_REFUSAL])

    def test_missing_author_is_refused(self):
        errs = self.broken(lambda l: l.pop("author"))
        self.assertIn("author must be a non-empty string", errs)

    def test_bundled_name_is_refused(self):
        def edit(look):
            look["look"]["name"] = "Tiler"
        look = copy.deepcopy(LOOK)
        edit(look)
        errs = self.errors(look, ident="tiler")
        self.assertTrue(any("bundled" in e for e in errs), errs)

    def test_6_3_0_bundled_names_are_refused(self):
        for name, ident in (("Kiwi 11", "kiwi-11"), ("KiwiOS 09", "kiwios-09")):
            look = copy.deepcopy(LOOK)
            look["look"]["name"] = name
            errs = self.errors(look, ident=ident)
            self.assertTrue(any("bundled" in e for e in errs), (name, errs))

    def test_folder_must_match_name(self):
        errs = self.errors(ident="something-else")
        self.assertTrue(any("'dusk'" in e for e in errs), errs)

    def test_links_and_markup_in_text_are_refused(self):
        meta = dict(META, description="<script>x</script>")
        self.assertIn("description must not contain links or markup",
                      self.errors(meta=meta))

    def test_tags_must_be_known(self):
        meta = dict(META, tags=["calm", "spicy"])
        self.assertIn("unknown tag: spicy", self.errors(meta=meta))

    def test_font_url_must_be_https(self):
        meta = dict(META, font_url="http://fonts.example/x")
        self.assertIn("font_url must be a single https:// link",
                      self.errors(meta=meta))

    def test_wallpaper_url_must_be_https(self):
        meta = dict(META, wallpaper="Fog", wallpaper_url="http://x.example")
        self.assertIn("wallpaper_url must be a single https:// link",
                      self.errors(meta=meta))

    def test_wallpaper_url_needs_a_name(self):
        meta = dict(META, wallpaper_url="https://x.example/fog")
        self.assertIn("wallpaper_url needs a wallpaper name",
                      self.errors(meta=meta))

    def test_wallpaper_name_takes_no_link(self):
        meta = dict(META, wallpaper="https://x.example/fog")
        self.assertIn("wallpaper must not contain links or markup",
                      self.errors(meta=meta))

    def test_wallpaper_name_and_link_pass(self):
        meta = dict(META, wallpaper="Fog Valley by Anna",
                    wallpaper_url="https://x.example/fog")
        self.assertEqual(self.errors(meta=meta), [])

    def test_extra_files_are_refused(self):
        folder = write_folder(self.root, "dusk")
        (folder / "init.lua").write_text("print(1)")
        self.assertIn("unexpected file: init.lua",
                      lookcheck.check_folder(folder))

    def test_non_png_screenshot_is_refused(self):
        folder = write_folder(self.root, "dusk")
        (folder / "screenshot.png").write_bytes(b"GIF89a....")
        self.assertIn("screenshot.png is not a PNG image",
                      lookcheck.check_folder(folder))

    def test_removed_based_on_is_allowed(self):
        self.assertEqual(
            self.broken(lambda l: l.update({"based_on": {"removed": True}})),
            [])

    def test_needs_fonts_lists_only_non_macos_fonts(self):
        self.assertEqual(lookcheck.needs_fonts(LOOK), [])
        look = copy.deepcopy(LOOK)
        look["look"]["style"]["kiwishelf.font_family"] = "Comic Neue"
        self.assertEqual(lookcheck.needs_fonts(look), ["Comic Neue"])

    def test_slug(self):
        self.assertEqual(lookcheck.slug("Black & White Tiler"),
                         "black-and-white-tiler")
        self.assertEqual(lookcheck.slug("Purple Dreams"), "purple-dreams")


class SimilarityTests(unittest.TestCase):
    def test_match_counts_only_the_originals_settings(self):
        candidate = copy.deepcopy(LOOK)
        candidate["look"]["style"]["kiwishelf.order"] = "apps_first"
        self.assertEqual(looksim.match(candidate, LOOK), 1.0)

    def test_match_drops_with_each_change(self):
        candidate = copy.deepcopy(LOOK)
        candidate["look"]["style"]["kiwishelf.thickness"] = 30
        candidate["look"]["colors"]["border.focused_color"] = "#000000"
        self.assertAlmostEqual(looksim.match(candidate, LOOK), 7 / 9)

    def test_color_case_does_not_count_as_a_change(self):
        candidate = copy.deepcopy(LOOK)
        candidate["look"]["colors"]["border.focused_color"] = "#564ab6"
        self.assertEqual(looksim.match(candidate, LOOK), 1.0)


class GalleryTestCase(unittest.TestCase):
    """Points every script at a scratch gallery."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.looks = self.root / "looks"
        self.looks.mkdir()
        self.saved = (submission.ROOT, submission.LOOKS, looksim.ROOT)
        submission.ROOT = self.root
        submission.LOOKS = self.looks
        looksim.ROOT = self.root

    def tearDown(self):
        submission.ROOT, submission.LOOKS, looksim.ROOT = self.saved
        self.tmp.cleanup()


def form(look, **extra):
    fields = {
        submission.F_LOOK: "```json\n" + json.dumps(look) + "\n```",
        submission.F_AUTHOR: "",
        submission.F_TAGS: "- [x] calm\n- [ ] warm\n- [x] pastel",
        submission.F_DESCRIPTION: "A calm violet evening.",
        submission.F_SCREENSHOT: "",
    }
    fields.update(extra)
    return fields


def no_fetch(text, target):
    return None


class SubmissionTests(GalleryTestCase):
    def exported(self):
        """What KiwiDesk's Export… writes since 4.1: the look and its
        format."""
        return {"format": 3, "look": copy.deepcopy(LOOK["look"])}

    def test_sections_parse_an_issue_form_body(self):
        body = "### Look file\n\n```json\n{}\n```\n\n### Font download link\n\n_No response_\n"
        fields = submission.sections(body)
        self.assertEqual(fields["Look file"], "```json\n{}\n```")
        self.assertEqual(fields["Font download link"], "")

    def test_bare_export_is_refused(self):
        bare = {"look": copy.deepcopy(LOOK["look"])}
        result = submission.submit(form(bare), "maya", no_fetch)
        self.assertFalse(result["ok"], result)
        self.assertIn("4.0 or older", result["message"])

    def test_export_is_added(self):
        result = submission.submit(form(self.exported()), "maya", no_fetch)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["action"], "add")
        look = json.loads((self.looks / "dusk" / "look.json").read_text())
        self.assertEqual(look["format"], 3)
        self.assertEqual(look["author"], "maya")
        meta = json.loads((self.looks / "dusk" / "meta.json").read_text())
        self.assertEqual(meta["tags"], ["calm", "pastel"])
        self.assertEqual(meta["submitted_by"], "maya")

    def test_wallpaper_fields_reach_meta(self):
        fields = form(self.exported(), **{
            submission.F_WALLPAPER: "Fog Valley by Anna",
            submission.F_WALLPAPER_URL: "https://x.example/fog",
        })
        result = submission.submit(fields, "maya", no_fetch)
        self.assertTrue(result["ok"], result)
        meta = json.loads((self.looks / "dusk" / "meta.json").read_text())
        self.assertEqual(meta["wallpaper"], "Fog Valley by Anna")
        self.assertEqual(meta["wallpaper_url"], "https://x.example/fog")

    def test_invalid_submission_reports_and_writes_nothing(self):
        bad = self.exported()
        bad["look"]["style"]["space_bar.visibility"] = "never"
        result = submission.submit(form(bad), "maya", no_fetch)
        self.assertFalse(result["ok"])
        self.assertIn("not a look setting", result["message"])
        self.assertEqual(list(self.looks.iterdir()), [])

    def test_same_account_updates_other_account_is_refused(self):
        submission.submit(form(self.exported()), "maya", no_fetch)
        again = submission.submit(form(self.exported()), "Maya", no_fetch)
        self.assertEqual(again["action"], "update")
        stranger = submission.submit(form(self.exported()), "otto", no_fetch)
        self.assertFalse(stranger["ok"])
        self.assertIn("already exists", stranger["message"])

    def test_based_on_a_gallery_id_links_the_original(self):
        submission.submit(form(self.exported()), "anna", no_fetch)
        mine = self.exported()
        mine["look"]["name"] = "Dusk Remix"
        result = submission.submit(
            form(mine, **{submission.F_BASED_ON: "dusk"}), "maya", no_fetch)
        self.assertTrue(result["ok"], result)
        look = json.loads((self.looks / "dusk-remix" / "look.json")
                          .read_text())
        self.assertEqual(look["based_on"],
                         {"name": "Dusk", "author": "anna", "id": "dusk"})
        self.assertIn("dusk: 100%", result["close"])

    def test_based_on_free_text_credits_by_name(self):
        based = submission.parse_based_on("Dusk by Anna")
        self.assertEqual(based, {"name": "Dusk", "author": "Anna"})

    def test_screenshot_error_is_reported(self):
        def fetch(text, target):
            return "the screenshot must be a PNG image"
        result = submission.submit(form(self.exported()), "maya", fetch)
        self.assertFalse(result["ok"])
        self.assertIn("PNG", result["message"])

    def test_remove_by_owner_and_drop_name(self):
        submission.submit(form(self.exported()), "anna", no_fetch)
        mine = self.exported()
        mine["look"]["name"] = "Dusk Remix"
        submission.submit(form(mine, **{submission.F_BASED_ON: "dusk"}),
                          "maya", no_fetch)
        stranger = submission.remove({submission.F_REMOVE_ID: "dusk"}, "otto")
        self.assertFalse(stranger["ok"])
        result = submission.remove(
            {submission.F_REMOVE_ID: "dusk",
             submission.F_REMOVE_NAME: "- [x] Also remove my name"},
            "anna")
        self.assertTrue(result["ok"], result)
        self.assertFalse((self.looks / "dusk").exists())
        remix = json.loads((self.looks / "dusk-remix" / "look.json")
                           .read_text())
        self.assertEqual(remix["based_on"], {"removed": True})


class IndexTests(GalleryTestCase):
    def test_index_lists_looks_and_reverse_credits(self):
        write_folder(self.looks, "dusk")
        remix = copy.deepcopy(LOOK)
        remix["look"]["name"] = "Dusk Remix"
        remix["based_on"] = {"name": "Dusk", "author": "Anna", "id": "dusk"}
        write_folder(self.looks, "dusk-remix", remix)
        index = build_index.build(self.looks)
        by_id = {look["id"]: look for look in index["looks"]}
        self.assertEqual(by_id["dusk"]["built_on"], ["dusk-remix"])
        self.assertEqual(by_id["dusk"]["needs_fonts"], [])
        self.assertIsNone(by_id["dusk"]["image"])
        self.assertEqual(build_index.render(index),
                         build_index.render(build_index.build(self.looks)))

    def test_index_carries_the_wallpaper(self):
        meta = dict(META, wallpaper="Fog Valley by Anna",
                    wallpaper_url="https://x.example/fog")
        write_folder(self.looks, "dusk", meta=meta)
        write_folder(self.looks, "dawn", dict(LOOK, look=dict(
            LOOK["look"], name="Dawn")))
        by_id = {look["id"]: look
                 for look in build_index.build(self.looks)["looks"]}
        self.assertEqual(by_id["dusk"]["wallpaper"], "Fog Valley by Anna")
        self.assertEqual(by_id["dusk"]["wallpaper_url"],
                         "https://x.example/fog")
        self.assertIsNone(by_id["dawn"]["wallpaper"])
        self.assertIsNone(by_id["dawn"]["wallpaper_url"])

    def test_index_refuses_an_invalid_folder(self):
        bad = copy.deepcopy(LOOK)
        bad.pop("author")
        write_folder(self.looks, "dusk", bad)
        with self.assertRaises(ValueError):
            build_index.build(self.looks)


class ReviewFixTests(GalleryTestCase):
    def exported(self, name="Dusk"):
        body = copy.deepcopy(LOOK["look"])
        body["name"] = name
        return {"format": 3, "look": body}

    def test_non_latin_name_gets_a_stable_id(self):
        ident = lookcheck.slug("夜")
        self.assertTrue(lookcheck.ID.match(ident), ident)
        self.assertEqual(ident, lookcheck.slug("夜"))
        result = submission.submit(form(self.exported("夜")), "maya", no_fetch)
        self.assertTrue(result["ok"], result)

    def test_bundled_name_is_refused_by_slug(self):
        result = submission.submit(form(self.exported("Glass!")), "maya",
                                   no_fetch)
        self.assertFalse(result["ok"])
        self.assertIn("bundled", result["message"])

    def test_echoed_text_lands_in_a_code_block(self):
        bad = self.exported()
        bad["look"]["style"]["@everyone `x`"] = 1
        result = submission.submit(form(bad), "maya", no_fetch)
        self.assertTrue(result["message"].startswith("```text\n"))
        self.assertEqual(result["message"].count("```"), 2)

    def test_account_number_beats_a_reclaimed_login(self):
        submission.submit(form(self.exported()), "anna", no_fetch, account=7)
        thief = submission.submit(form(self.exported()), "anna", no_fetch,
                                  account=8)
        self.assertFalse(thief["ok"])
        owner = submission.submit(form(self.exported()), "anna-renamed",
                                  no_fetch, account=7)
        self.assertEqual(owner["action"], "update")
        self.assertFalse(submission.remove(
            {submission.F_REMOVE_ID: "dusk"}, "anna", 8)["ok"])

    def test_failed_download_is_a_message_not_a_crash(self):
        text = ("https://github.com/user-attachments/assets/"
                "00000000-0000-0000-0000-000000000000")
        import urllib.request
        saved = urllib.request.urlopen

        def refuse(*args, **kwargs):
            raise OSError("offline")
        urllib.request.urlopen = refuse
        try:
            error = submission.download_screenshot(
                text, self.root / "shot.png")
        finally:
            urllib.request.urlopen = saved
        self.assertIn("couldn't be downloaded", error)

    def test_tiny_original_never_warns(self):
        tiny = {"format": 3, "look": {"name": "T", "style": {"border.width": 4},
                         "colors": {}}}
        self.assertEqual(looksim.match(tiny, tiny), 0.0)


class PendingTests(unittest.TestCase):
    """Two submissions waiting for review see each other."""

    def setUp(self):
        import subprocess
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.run = lambda *a, cwd=None: subprocess.run(
            ["git", *a], cwd=cwd, check=True, capture_output=True)
        self.run("init", "-q", "--bare", str(base / "origin.git"))
        self.repo = base / "repo"
        self.run("clone", "-q", str(base / "origin.git"), str(self.repo))
        for key, value in (("user.name", "t"), ("user.email", "t@t")):
            self.run("config", key, value, cwd=self.repo)
        (self.repo / "looks").mkdir()
        (self.repo / "looks" / ".gitkeep").write_text("")
        self.run("add", ".", cwd=self.repo)
        self.run("commit", "-qm", "init", cwd=self.repo)
        self.run("push", "-q", "origin", "HEAD:main", cwd=self.repo)
        self.run("checkout", "-qb", "submission/dusk", cwd=self.repo)
        write_folder(self.repo / "looks", "dusk")
        self.run("add", ".", cwd=self.repo)
        self.run("commit", "-qm", "dusk", cwd=self.repo)
        self.run("push", "-q", "origin", "submission/dusk", cwd=self.repo)
        self.run("checkout", "-q", "main", cwd=self.repo)
        self.saved = looksim.ROOT
        looksim.ROOT = self.repo

    def tearDown(self):
        looksim.ROOT = self.saved
        self.tmp.cleanup()

    def test_a_waiting_submission_is_compared(self):
        hits = looksim.close_matches(copy.deepcopy(LOOK), skip="dusk-again")
        self.assertEqual([(i, k) for i, _, k in hits],
                         [("dusk", looksim.PENDING)])

    def test_its_own_branch_is_skipped(self):
        self.assertEqual(looksim.close_matches(copy.deepcopy(LOOK),
                                               skip="dusk"), [])

    def test_a_merged_branch_counts_once_as_current(self):
        write_folder(self.repo / "looks", "dusk")
        hits = looksim.close_matches(copy.deepcopy(LOOK), skip="other")
        self.assertEqual([(i, k) for i, _, k in hits],
                         [("dusk", looksim.CURRENT)])


class TagTests(unittest.TestCase):
    def look(self, **style):
        look = copy.deepcopy(LOOK)
        look["look"]["style"].update(style)
        return look

    def test_auto_tags_read_the_file(self):
        self.assertEqual(looktags.auto_tags(LOOK), ["dark", "glass"])
        look = self.look(**{
            "kiwishelf.corner_roundness": 100,
            "kiwishelf.background_style": "boxed",
            "border.glow": True, "space_bar.edge": "left",
            "app_bar.edge": "bottom", "kiwishelf.thickness": 28,
            "gap.global": {"inner": {"horizontal": 0, "vertical": 0},
                           "outer": {"top": 0, "bottom": 0, "left": 0,
                                     "right": 0}}})
        self.assertEqual(
            looktags.auto_tags(look),
            ["dark", "glass", "boxed", "glow", "rounded", "vertical",
             "bottom", "slim", "gapless"])

    def test_light_square_monochrome(self):
        look = self.look(**{"border.corner_style": "square",
                            "kiwishelf.liquid_glass": False})
        look["look"]["colors"] = {"kiwishelf.fill_color": "#F0F0F0",
                                  "kiwishelf.item_color": "#111111",
                                  "sticky.color": ""}
        self.assertEqual(looktags.auto_tags(look),
                         ["light", "square", "monochrome"])
        self.assertGreater(looktags.contrast(look), 7)

    def test_schema_order_matches(self):
        self.assertEqual(lookcheck.SCHEMA["auto_tags"], looktags.ORDER)
        self.assertFalse(set(lookcheck.SCHEMA["auto_tags"])
                         & set(lookcheck.SCHEMA["tags"]))

    def test_an_auto_tag_cannot_be_ticked(self):
        errors = []
        lookcheck.check_meta(dict(META, tags=["dark"]), errors)
        self.assertIn("dark is set automatically; untick it", errors)

    def test_high_contrast_is_checked(self):
        with tempfile.TemporaryDirectory() as tmp:
            meta = dict(META, tags=["high-contrast"])
            folder = write_folder(tmp, "dusk", meta=meta)
            errors = lookcheck.check_folder(folder)
        self.assertTrue(any("7:1" in e for e in errors), errors)

    def test_keywords_and_inspired_by(self):
        errors = []
        lookcheck.check_meta(dict(META, keywords=["lavender", "Soft!"],
                                  inspired_by="monokai"), errors)
        self.assertEqual(len(errors), 2, errors)
        errors = []
        lookcheck.check_meta(dict(META, keywords=["lavender", "soft"],
                                  inspired_by="gruvbox"), errors)
        self.assertEqual(errors, [])


class SubmissionFieldTests(GalleryTestCase):
    def test_keywords_and_inspired_by_are_read(self):
        fields = form({"format": 3, "look": copy.deepcopy(LOOK["look"])}, **{
            submission.F_KEYWORDS: "Lavender, #soft  dreamy",
            submission.F_INSPIRED: "nord"})
        result = submission.submit(fields, "maya", no_fetch)
        self.assertTrue(result["ok"], result)
        meta = json.loads((self.looks / "dusk" / "meta.json").read_text())
        self.assertEqual(meta["keywords"], ["lavender", "soft", "dreamy"])
        self.assertEqual(meta["inspired_by"], "nord")

    def test_inspired_by_none_is_left_out(self):
        fields = form({"format": 3, "look": copy.deepcopy(LOOK["look"])}, **{
            submission.F_INSPIRED: "None"})
        submission.submit(fields, "maya", no_fetch)
        meta = json.loads((self.looks / "dusk" / "meta.json").read_text())
        self.assertNotIn("inspired_by", meta)


class SyncPlanTests(unittest.TestCase):
    def test_new_look_uploads(self):
        uploads, deletes, bases = sync.plan_assets({"dusk": "a"}, {}, {})
        self.assertEqual((uploads, deletes, bases), (["dusk"], [], {"dusk": 0}))

    def test_unchanged_look_keeps_its_asset(self):
        plan = sync.plan_assets(
            {"dusk": "a"}, {"dusk.json": {"id": 7, "downloads": 40}},
            {"dusk": {"asset_sha": "a", "downloads_base": 5}})
        self.assertEqual(plan, ([], [], {"dusk": 5}))

    def test_update_carries_the_count_forward(self):
        plan = sync.plan_assets(
            {"dusk": "b"}, {"dusk.json": {"id": 7, "downloads": 40}},
            {"dusk": {"asset_sha": "a", "downloads_base": 5}})
        self.assertEqual(plan, (["dusk"], [], {"dusk": 45}))

    def test_removed_look_loses_its_asset(self):
        plan = sync.plan_assets(
            {}, {"dusk.json": {"id": 7, "downloads": 40}}, {})
        self.assertEqual(plan, ([], [7], {}))

    def test_submitted_text_cannot_mention_link_or_format(self):
        body = sync.like_body("**Hi** #12 [x](evil.com)", "@team", "dusk")
        self.assertNotIn("@team", body)
        self.assertNotIn("#12", body)
        self.assertNotIn("](", body)
        self.assertNotIn("evil.com", body)
        self.assertIn("<!-- look:dusk -->", body)

    def test_likes_count_accounts_not_clicks(self):
        def r(content, login):
            return {"content": content,
                    "user": {"login": login} if login else None}
        reactions = [r("HEART", "anna"), r("THUMBS_UP", "anna"),
                     r("ROCKET", "Maya"), r("HEART", "maya"),
                     r("THUMBS_DOWN", "otto"), r("CONFUSED", "lena"),
                     r("HEART", None)]
        self.assertEqual(sync.count_likes(reactions), 2)

    def test_like_page_asks_for_a_heart(self):
        body = sync.like_body("Dusk", "Anna", "dusk")
        self.assertIn("❤️", body)
        self.assertIn("#dusk", body)


class FormLabelTests(unittest.TestCase):
    """submission.py reads the forms by label, so a renamed label in
    .github/ISSUE_TEMPLATE would silently empty that field."""

    def labels(self, name):
        path = (Path(__file__).resolve().parent.parent / ".github"
                / "ISSUE_TEMPLATE" / name)
        import re
        return set(re.findall(r"^      label: (.+)$", path.read_text(), re.M))

    def test_submit_form_carries_every_label_the_script_reads(self):
        wanted = {submission.F_LOOK, submission.F_AUTHOR,
                  submission.F_BASED_ON, submission.F_TAGS,
                  submission.F_DESCRIPTION, submission.F_FONT_URL,
                  submission.F_VERSION, submission.F_SCREENSHOT,
                  submission.F_KEYWORDS, submission.F_INSPIRED}
        self.assertLessEqual(wanted, self.labels("submit-look.yml"))

    def test_remove_form_carries_every_label_the_script_reads(self):
        wanted = {submission.F_REMOVE_ID, submission.F_REMOVE_NAME}
        self.assertLessEqual(wanted, self.labels("remove-look.yml"))

    def test_tag_options_are_the_schema_tags(self):
        path = (Path(__file__).resolve().parent.parent / ".github"
                / "ISSUE_TEMPLATE" / "submit-look.yml")
        text = path.read_text().split("id: tags", 1)[1].split("- type:", 1)[0]
        import re
        options = re.findall(r"- label: (.+)$", text, re.M)
        self.assertEqual(options, lookcheck.SCHEMA["tags"])



FAKE_KIWIDESK = """#!/bin/sh
[ "$1" = preview ] || exit 1
if [ $# -ne 3 ]; then echo "usage: kiwidesk preview <look.json> <out.png>" >&2; exit 1; fi
grep -q broken "$2" && { echo "error: not a look file" >&2; exit 1; }
printf '\\211PNG\\r\\n\\032\\n' > "$3"
"""


class PreviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.looks = self.root / "looks"
        self.binary = self.root / "kiwidesk"
        self.binary.write_text(FAKE_KIWIDESK)
        self.binary.chmod(0o755)

    def tearDown(self):
        self.tmp.cleanup()

    def test_a_kiwidesk_without_the_verb_is_not_supported(self):
        old = self.root / "old"
        old.write_text("#!/bin/sh\necho 'KiwiDesk: cannot connect' >&2\nexit 1\n")
        old.chmod(0o755)
        self.assertFalse(previews.supported(old))
        self.assertTrue(previews.supported(self.binary))

    def test_previews_are_drawn_and_indexed(self):
        write_folder(self.looks, "dusk")
        drawn, failed = previews.draw(self.binary, self.looks)
        self.assertEqual((drawn, failed), (["dusk"], []))
        self.assertEqual(lookcheck.check_folder(self.looks / "dusk"), [])
        image = build_index.image(self.looks / "dusk")
        self.assertEqual(image, {"kind": "preview",
                                 "path": "looks/dusk/preview.png"})

    def test_a_screenshot_replaces_the_preview(self):
        folder = write_folder(self.looks, "dusk")
        (folder / "preview.png").write_bytes(lookcheck.PNG_MAGIC)
        (folder / "screenshot.png").write_bytes(lookcheck.PNG_MAGIC)
        self.assertEqual(previews.draw(self.binary, self.looks), ([], []))
        self.assertFalse((folder / "preview.png").exists())
        self.assertEqual(build_index.image(folder)["kind"], "screenshot")

    def test_a_failed_draw_drops_the_old_preview(self):
        folder = write_folder(self.looks, "dusk")
        (folder / "preview.png").write_bytes(lookcheck.PNG_MAGIC)
        (folder / "look.json").write_text('{"broken": true}')
        drawn, failed = previews.draw(self.binary, self.looks)
        self.assertEqual([ident for ident, _ in failed], ["dusk"])
        self.assertFalse((folder / "preview.png").exists())
        self.assertIsNone(build_index.image(folder))

if __name__ == "__main__":
    unittest.main()
