# Repository Classification Rules

These rules describe the current behavior in [main.py](../scripts/main.py).
They assign a status to each repository in the report; they do not
automatically archive it.

**Order matters:** an already archived repository is always Archived. For
other repositories, Empty or README-only is checked first, followed by the
release and activity rules for Active, then Stable, then the fork-specific
rules. Anything left over is Dormant.

## Archived

- The repository is already archived on GitHub.
- This status takes precedence over all other rules.

## Active

A repository that is not already archived or Empty/README-only is Active if
**any one** of these rules applies:

- It has at least one release in the reporting period.
- It meets **all** of these conditions:
  - It has high development activity during the reporting period.
  - Its criticality score is above the threshold.
  - It has at least one fork.
  - At least one of its forks is active, **or** it has an open issue or
    pull request.
- It is itself a fork, has at least two commits in the reporting period,
  and did not qualify as Stable.

The final rule is checked **after** Stable. For example, a fork with two
commits and an open issue is Stable, not Active, unless an earlier Active
rule applies.

## Stable

A repository that has not already been classified as Archived, Dormant for
being Empty/README-only, or Active under the release or activity rules is
Stable when **both** of these conditions are met:

- It has some development activity: at least one commit, merged pull
  request, closed unmerged pull request, or closed issue.
- It also has **at least one** of:
  - An open issue or pull request.
  - A criticality score above the threshold.
  - At least one fork. The fork does not need to be active.

A repository can have high development activity and still be Stable if it
does not meet all the conditions for the Active activity rule.

## Dormant Upstream

A repository is Dormant Upstream when **all** of these conditions are met:

- It is itself a fork of another repository.
- It did not qualify for Archived, Dormant for being Empty/README-only,
  Active under the release or activity rules, or Stable.
- It has no development activity, **or** it has fewer than two commits in
  the reporting period.

This rule assesses the repository being scanned; it does not check the
activity of the original repository it was forked from.

## Dormant

A repository is Dormant if either of these rules applies:

- It is not already archived and is Empty or README-only. This takes
  precedence over releases and development activity.
- It does not match any of the other rules. This fallback applies to
  repositories that are not themselves forks.

The fallback can include a repository with development activity. For
example, a repository with many commits but no forks, no open issues or
pull requests, and a criticality score at or below the threshold is Dormant
if it has no releases.

## Terms used in these rules

- **High development activity:** During the reporting period, the repository
  has at least two commits per calendar month covered, **or** at least one
  merged pull request, closed unmerged pull request, or closed issue per
  calendar month covered. Each metric is checked separately, using its total
  for the whole period. For example, a three-month period requires six
  commits, or three of any one of the other metrics; activity need not occur
  in every month.
- **Calendar months covered:** Both the starting and ending months count.
  For example, January 31 to February 1 covers two months.
- **Criticality threshold:** The default is `0.25` and can be configured.
  A score must be strictly above the threshold; a score equal to it does not
  qualify.
- **Active fork:** A fork with at least one commit in the reporting period
  whose SHA is not present in the scanned repository's commit set for that
  period. Having forks is different from being a fork.

For open issues, open pull requests, and commits, the counts exclude entries
authored by `dependabot[bot]` or `github-actions[bot]`. The counting logic
does not apply that exclusion to closed issues, merged or closed pull
requests, releases, or fork commits.
