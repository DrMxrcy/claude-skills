"""Slug capping (plan 69): slugify caps at 120 chars, cuts at word boundary."""
import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "skills/roadmap/scripts/roadmap.py"


@pytest.fixture
def core():
    """Import rmlib.core module."""
    import importlib.util
    path = SCRIPT.parent / "rmlib" / "core.py"
    spec = importlib.util.spec_from_file_location("rmlib_core", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_slug_cap_multiword_300_char_title(core):
    """300-char multi-word title ≤120 no trailing hyphen cut at word boundary."""
    title = "this is a very long title that should be capped " * 7  # 320+ chars
    slug = core.slugify(title)
    assert len(slug) <= 120, f"slug too long: {len(slug)} chars: {slug}"
    assert not slug.endswith("-"), f"slug ends with hyphen: {slug}"


def test_slug_cap_single_200_char_word(core):
    """Single 200-char word hard-cut to 120 chars."""
    title = "a" * 200
    slug = core.slugify(title)
    assert len(slug) == 120, f"single word not hard-cut to 120: {len(slug)} chars: {slug}"
    assert not slug.endswith("-"), f"slug ends with hyphen: {slug}"


def test_slug_unchanged_short_titles(core):
    """Short titles unchanged vs old formula."""
    test_cases = [
        "hello world",
        "feature request",
        "fix bug in parser",
        "add new dashboard view",
    ]
    for title in test_cases:
        slug = core.slugify(title)
        # Old formula: re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
        expected = "-".join(w for w in title.lower().split())
        assert slug == expected, f"short title altered: {title} -> {slug} (expected {expected})"


def test_roadmap_new_with_long_title_filename_under_255(roadmap, repo, monkeypatch):
    """roadmap.py new with 300-char title creates file whose basename < 255 bytes."""
    monkeypatch.chdir(repo)
    roadmap.init_project(repo, "P", claude_md=False)
    
    long_title = "this is a very long feature title that tests the slug cap " * 6  # 300+ chars
    assert roadmap.main(["new", "--type", "feature", "--title", long_title]) == 0
    
    # Find the created plan file
    plans_dir = repo / ".roadmap" / "plans"
    plan_files = list(plans_dir.glob("*.md"))
    assert len(plan_files) >= 1, "No plan file created"
    
    plan_file = plan_files[0]
    basename = plan_file.name
    # Check that basename (UTF-8 encoded) is under 255 bytes
    basename_bytes = basename.encode("utf-8")
    assert len(basename_bytes) < 255, f"plan basename too long: {len(basename_bytes)} bytes: {basename}"
