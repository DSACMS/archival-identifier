"""Exercise GitHub activity inputs and the complete JSON-to-report pipeline."""

import json
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from github import GithubException

from scripts import main as action


@pytest.fixture(autouse=True)
def isolated_environment(monkeypatch):
    """Use fixed inputs and fail if a test tries to create a real GitHub client."""
    monkeypatch.setenv("ORG_NAME", "example-org")
    monkeypatch.setenv("GITHUB_AUTH_TOKEN", "test-token")
    monkeypatch.setenv("START_DATE", "2026-01-01")
    monkeypatch.setenv("END_DATE", "2026-03-31")
    monkeypatch.delenv("CRITICALITY_SCORE_THRESHOLD", raising=False)
    monkeypatch.setattr(
        action, "Github", Mock(side_effect=AssertionError("Mock GitHub in tests"))
    )


def github_repository(name, commits=(), forks=(), is_fork=False):
    """Provide only the GitHub attributes used by fork analysis."""
    repo = Mock(spec=["full_name", "fork", "get_commits", "get_forks"])
    repo.full_name = name
    repo.fork = is_fork
    repo.get_commits.return_value = [SimpleNamespace(sha=sha) for sha in commits]
    repo.get_forks.return_value = list(forks)
    return repo


@pytest.fixture
def github_client(monkeypatch):
    client = Mock(spec=["get_repo"])
    monkeypatch.setattr(action, "Github", Mock(return_value=client))
    return client


@pytest.mark.parametrize("is_fork", [False, True])
def test_repository_without_downstream_forks(github_client, is_fork):
    repo = github_repository("example-org/project", is_fork=is_fork)
    github_client.get_repo.return_value = repo

    result = action.analyze_fork_activity("project", "2026-01-01", "2026-03-31")

    assert result == (is_fork, 0, 0)
    github_client.get_repo.assert_called_once_with("example-org/project")
    repo.get_commits.assert_called_once_with(
        since=datetime(2026, 1, 1), until=datetime(2026, 3, 31)
    )


def test_only_forks_with_unique_commits_are_active(github_client):
    forks = [
        github_repository("downstream/synced", ["shared", "parent-only"]),
        github_repository("downstream/behind", ["shared"]),
        github_repository("downstream/ahead", ["shared", "new-1", "new-2"]),
        github_repository("downstream/diverged", ["different"]),
        github_repository("downstream/empty"),
    ]
    repo = github_repository(
        "example-org/project", ["shared", "parent-only"], forks, is_fork=True
    )
    github_client.get_repo.return_value = repo

    result = action.analyze_fork_activity("project", "2026-01-01", "2026-03-31")

    assert result == (True, 5, 2)
    for repository in [repo, *forks]:
        repository.get_commits.assert_called_once_with(
            since=datetime(2026, 1, 1), until=datetime(2026, 3, 31)
        )


def test_empty_parent_has_no_active_forks(github_client):
    fork = github_repository("downstream/project", ["new"])
    repo = github_repository("example-org/project", forks=[fork])
    repo.get_commits.side_effect = GithubException(409, {"message": "Empty"})
    github_client.get_repo.return_value = repo

    result = action.analyze_fork_activity("project", "2026-01-01", "2026-03-31")

    assert result == (False, 1, 0)
    fork.get_commits.assert_not_called()


def test_unexpected_parent_api_errors_propagate(github_client):
    repo = github_repository("example-org/project")
    error = GithubException(403, {"message": "Forbidden"})
    repo.get_commits.side_effect = error
    github_client.get_repo.return_value = repo

    with pytest.raises(GithubException) as exc:
        action.analyze_fork_activity("project", "2026-01-01", "2026-03-31")

    assert exc.value is error


@pytest.mark.parametrize("status", [404, 500])
def test_unavailable_fork_does_not_hide_other_active_forks(github_client, status):
    unavailable = github_repository("downstream/unavailable")
    unavailable.get_commits.side_effect = GithubException(status, {})
    active = github_repository("downstream/active", ["new"])
    github_client.get_repo.return_value = github_repository(
        "example-org/project", ["shared"], [unavailable, active]
    )

    result = action.analyze_fork_activity("project", "2026-01-01", "2026-03-31")

    assert result == (False, 2, 1)


def development_repository(name, **overrides):
    """Create one repository in the changelog action's JSON format."""
    return {
        "name": name,
        "archived": False,
        "issues": [],
        "pulls": [],
        "releases": [],
        "commits": [],
        **overrides,
    }


def write_action_inputs(tmp_path, monkeypatch, repositories, scores, contents):
    paths = []
    for filename, data in [
        ("data.json", {"repos": repositories}),
        ("criticality-score-results.json", scores),
        ("empty-repo-report.json", contents),
    ]:
        path = tmp_path / filename
        path.write_text(json.dumps(data), encoding="utf-8")
        paths.append(str(path))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(action.sys, "argv", ["scripts/main.py", *paths])


@pytest.mark.parametrize("end_date", ["2026-03-31", "", None])
def test_main_generates_all_classifications_from_action_inputs(
    tmp_path, monkeypatch, github_client, end_date
):
    class FixedDateTime(datetime):
        """Make omitted end dates deterministic."""

        @classmethod
        def now(cls, tz=None):
            return cls(2026, 3, 31, 12, tzinfo=tz)

    monkeypatch.setattr(action, "datetime", FixedDateTime)
    if end_date is None:
        monkeypatch.delenv("END_DATE")
    else:
        monkeypatch.setenv("END_DATE", end_date)

    human_commit = {"author": "maintainer"}
    bots = ["dependabot[bot]", "github-actions[bot]"]
    repositories = [
        development_repository("released", releases=[{"tag_name": "v1.0"}]),
        development_repository("active", commits=[human_commit] * 6),
        development_repository("active-fork", commits=[human_commit] * 2),
        development_repository("stable", commits=[human_commit] * 2),
        development_repository("dormant-upstream", commits=[human_commit]),
        development_repository("dormant"),
        development_repository("archived", archived=True, releases=[{}]),
        development_repository("empty", releases=[{}]),
        development_repository("readme-only", releases=[{}]),
        development_repository(
            "bot-only",
            commits=[{"author": bot} for bot in bots],
            issues=[{"state": "open", "author": bot} for bot in bots],
            pulls=[{"state": "open", "author": bot} for bot in bots],
        ),
        development_repository(
            "community",
            commits=[human_commit, *({"author": bot} for bot in bots)],
            issues=[
                {"state": "open", "author": "contributor"},
                {"state": "closed", "author": "contributor"},
                *({"state": "open", "author": bot} for bot in bots),
            ],
            pulls=[
                {"state": "open", "author": "contributor"},
                {"state": "closed", "merged": True, "author": "contributor"},
                {"state": "closed", "merged": False, "author": "contributor"},
                *({"state": "open", "author": bot} for bot in bots),
            ],
        ),
    ]
    github_repositories = {}
    for repo in repositories:
        name = repo["name"]
        forks = []
        if name in {"active", "stable", "bot-only"}:
            forks = [github_repository(f"downstream/{name}", ["unique"])]
        github_repositories[f"example-org/{name}"] = github_repository(
            f"example-org/{name}",
            ["shared"],
            forks,
            is_fork=name in {"active-fork", "dormant-upstream"},
        )
    github_client.get_repo.side_effect = github_repositories.__getitem__
    write_action_inputs(
        tmp_path,
        monkeypatch,
        repositories,
        {"active": 0.5, "stable": 0.5, "bot-only": 0.5},
        {
            "empty": ["example-org/archived", "example-org/empty"],
            "readmeOnly": ["example-org/readme-only"],
        },
    )

    action.main()

    report = (tmp_path / "archival_candidates_report.md").read_text(
        encoding="utf-8"
    )
    assert report.startswith(
        "---\ntitle: Archival Candidates Report\nlabels: archival, automated\n---\n"
    )
    assert "# example-org Repository Archival Candidates Report" in report
    assert "## Results: 2026-01-01 to 2026-03-31" in report
    rows = [line for line in report.splitlines() if line.startswith("| ")]
    assert rows == [
        "| Repository | Open Issues | Closed Issues | Open PRs | Merged PRs | "
        "Closed PRs | Releases | Commits | Criticality Score | Forks | "
        "Active Forks | Is Empty/README-Only | Status |",
        "| released | 0 | 0 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | Has Content | Active |",
        "| active | 0 | 0 | 0 | 0 | 0 | 0 | 6 | 0.5 | 1 | 1 | Has Content | Active |",
        "| active-fork | 0 | 0 | 0 | 0 | 0 | 0 | 2 | 0 | 0 | 0 | Has Content | Active |",
        "| stable | 0 | 0 | 0 | 0 | 0 | 0 | 2 | 0.5 | 1 | 1 | Has Content | Stable |",
        "| dormant-upstream | 0 | 0 | 0 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | "
        "Has Content | Dormant Upstream |",
        "| dormant | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | Has Content | Dormant |",
        "| archived | 0 | 0 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | Empty | Archived |",
        "| empty | 0 | 0 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | Empty | Dormant |",
        "| readme-only | 0 | 0 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | README-only | Dormant |",
        "| bot-only | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0.5 | 1 | 1 | Has Content | Dormant |",
        "| community | 1 | 1 | 1 | 1 | 1 | 0 | 1 | 0 | 0 | 0 | Has Content | Stable |",
    ]
    assert github_client.get_repo.call_count == len(repositories)
    for repo in github_repositories.values():
        repo.get_commits.assert_called_once_with(
            since=datetime(2026, 1, 1), until=datetime(2026, 3, 31)
        )


def test_main_writes_a_report_for_an_empty_organization(tmp_path, monkeypatch):
    write_action_inputs(tmp_path, monkeypatch, [], {}, {})

    action.main()

    report = (tmp_path / "archival_candidates_report.md").read_text(
        encoding="utf-8"
    )
    assert "## Results: 2026-01-01 to 2026-03-31" in report
    assert "| Repository |" in report
    assert len([line for line in report.splitlines() if line.startswith("|")]) == 2
