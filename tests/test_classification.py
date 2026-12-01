"""Regression tests for repository classifications and reporting periods."""

import pytest

from scripts.main import calculate_months_in_range, define_status_determination


@pytest.fixture(autouse=True)
def default_threshold(monkeypatch):
    """Keep the caller's environment from changing classification results."""
    monkeypatch.delenv("CRITICALITY_SCORE_THRESHOLD", raising=False)


@pytest.mark.parametrize("contents", ["Has Content", "Empty", "README-only"])
def test_archived_takes_precedence_over_activity_and_contents(contents):
    stats = {
        "archived": True,
        "is_empty_or_readme_only": contents,
        "release_count": 1,
        "commit_count": 10,
        "criticality_score": 0.9,
        "forks_count": 2,
        "active_forks_count": 1,
        "is_fork": True,
    }

    assert define_status_determination(stats) == "Archived"


@pytest.mark.parametrize("contents", ["Empty", "README-only"])
def test_empty_repositories_are_dormant_even_with_activity(contents):
    stats = {
        "is_empty_or_readme_only": contents,
        "release_count": 1,
        "commit_count": 10,
        "criticality_score": 0.9,
        "forks_count": 2,
        "active_forks_count": 1,
        "is_fork": True,
    }

    assert define_status_determination(stats) == "Dormant"


@pytest.mark.parametrize("is_fork", [False, True])
def test_a_release_is_active_without_other_activity_or_adoption(is_fork):
    stats = {"release_count": 1, "is_fork": is_fork}

    assert define_status_determination(stats, months_in_range=12) == "Active"


@pytest.mark.parametrize(
    "metric,per_month",
    [
        ("commit_count", 2),
        ("pr_merged_count", 1),
        ("issues_closed_count", 1),
        ("pr_closed_count", 1),
    ],
)
@pytest.mark.parametrize("months", [1, 3, 12])
@pytest.mark.parametrize("offset", [-1, 0])
def test_high_activity_threshold_scales_with_reporting_period(
    metric, per_month, months, offset
):
    count = per_month * months + offset
    stats = {
        metric: count,
        "criticality_score": 0.5,
        "forks_count": 1,
        "active_forks_count": 1,
    }
    expected = "Active" if offset == 0 else "Stable"
    if count == 0:
        expected = "Dormant"

    assert define_status_determination(stats, months) == expected


@pytest.mark.parametrize(
    "engagement",
    ["active_forks_count", "pr_open_count", "issues_open_count"],
)
def test_active_accepts_active_forks_or_community_engagement(engagement):
    stats = {
        "commit_count": 2,
        "criticality_score": 0.5,
        "forks_count": 1,
        engagement: 1,
    }

    assert define_status_determination(stats) == "Active"


@pytest.mark.parametrize(
    "adoption",
    [
        {"issues_open_count": 1},
        {"forks_count": 1},
    ],
    ids=["engagement-without-forks", "forks-without-engagement"],
)
def test_high_activity_and_criticality_alone_do_not_make_a_repo_active(adoption):
    stats = {"commit_count": 2, "criticality_score": 0.5, **adoption}

    assert define_status_determination(stats) == "Stable"


@pytest.mark.parametrize(
    "metric",
    ["commit_count", "pr_merged_count", "issues_closed_count", "pr_closed_count"],
)
@pytest.mark.parametrize(
    "support",
    [
        {"pr_open_count": 1},
        {"issues_open_count": 1},
        {"criticality_score": 0.5},
        {"forks_count": 1},
    ],
    ids=["open-pr", "open-issue", "criticality", "downstream"],
)
def test_stable_accepts_each_activity_and_support_signal(metric, support):
    assert define_status_determination({metric: 1, **support}, 3) == "Stable"


@pytest.mark.parametrize("is_fork", [False, True])
def test_support_without_maintainer_activity_is_dormant(is_fork):
    stats = {
        "is_fork": is_fork,
        "criticality_score": 0.9,
        "forks_count": 2,
        "active_forks_count": 1,
        "issues_open_count": 1,
        "pr_open_count": 1,
    }
    expected = "Dormant Upstream" if is_fork else "Dormant"

    assert define_status_determination(stats) == expected


@pytest.mark.parametrize("threshold", [None, "0.75"], ids=["default", "custom"])
@pytest.mark.parametrize("delta", [-0.001, 0, 0.001], ids=["below", "at", "above"])
@pytest.mark.parametrize("has_downstream", [False, True])
def test_criticality_must_strictly_exceed_threshold(
    monkeypatch, threshold, delta, has_downstream
):
    if threshold is not None:
        monkeypatch.setenv("CRITICALITY_SCORE_THRESHOLD", threshold)
    score = float(threshold or "0.25") + delta
    stats = {"commit_count": 2, "criticality_score": score}
    if has_downstream:
        stats.update(forks_count=1, active_forks_count=1)
        expected = "Active" if delta > 0 else "Stable"
    else:
        expected = "Stable" if delta > 0 else "Dormant"

    assert define_status_determination(stats) == expected


@pytest.mark.parametrize(
    "activity,expected",
    [
        ({}, "Dormant Upstream"),
        ({"commit_count": 1}, "Dormant Upstream"),
        ({"pr_merged_count": 1}, "Dormant Upstream"),
        ({"commit_count": 2}, "Active"),
        ({"commit_count": 3}, "Active"),
    ],
)
@pytest.mark.parametrize("months", [1, 6])
def test_fork_fallback_requires_two_commits(activity, expected, months):
    stats = {"is_fork": True, **activity}

    assert define_status_determination(stats, months) == expected


@pytest.mark.parametrize("commits", [1, 2])
def test_stable_takes_precedence_over_fork_fallback(commits):
    stats = {"is_fork": True, "commit_count": commits, "issues_open_count": 1}

    assert define_status_determination(stats) == "Stable"


@pytest.mark.parametrize(
    "stats",
    [{}, {"commit_count": 10}, {"pr_merged_count": 3}, {"issues_open_count": 1}],
    ids=["missing-stats", "commits-only", "merged-prs-only", "open-issues-only"],
)
def test_unsupported_activity_falls_back_to_dormant(stats):
    assert define_status_determination(stats) == "Dormant"


@pytest.mark.parametrize(
    "start,end,expected",
    [
        ("2026-01-15", "2026-01-15", 1),
        ("2026-01-01", "2026-01-31", 1),
        ("2026-01-31", "2026-02-01", 2),
        ("2025-12-31", "2026-01-01", 2),
        ("2024-02-29", "2024-03-01", 2),
        ("2024-11-15", "2026-02-01", 16),
    ],
)
def test_reporting_period_counts_calendar_months_inclusively(start, end, expected):
    assert calculate_months_in_range(start, end) == expected


def test_reversed_reporting_period_is_rejected():
    with pytest.raises(ValueError, match="END_DATE must be on or after START_DATE"):
        calculate_months_in_range("2026-02-01", "2026-01-31")


@pytest.mark.parametrize(
    "start,end",
    [
        ("not-a-date", "2026-03-01"),
        ("2026-01-01", "not-a-date"),
        ("2026-02-29", "2026-03-01"),
    ],
)
def test_invalid_reporting_dates_are_rejected(start, end):
    with pytest.raises(ValueError):
        calculate_months_in_range(start, end)
