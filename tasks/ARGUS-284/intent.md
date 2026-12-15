# ARGUS-284 — Improve awareness of new features

## Problem

Each time the team ships a new Argus feature, its users must learn that the
feature exists and how to use it. Today the team announces a feature by email
only. Users miss the email, and Argus itself shows nothing about the feature:
no page lists what shipped, and no screen marks a new control or explains it
where the user meets it.

The team often records a demo of a feature. No place in Argus or next to the
announcement connects the demo to the news about the feature.

Argus can also be driven from an AI agent through the Argus CLI. Nothing in
the web interface tells a user that this is possible, how to set up the CLI
for an agent, or what to give the agent so it uses the CLI well.

## Who it affects

Every Argus web user: QA engineers, release owners and developers who read
runs, dashboards and views. They learn about a feature late or never, and
keep using the old way. The team that ships features repeats the same
explanation in chat and meetings.

## Evidence

Jira [ARGUS-284](https://scylladb.atlassian.net/browse/ARGUS-284):

> Each time the team ships a new Argus feature, the users must learn about
> it. Today the team announces features by email. The emails are usually not
> enough. Users miss them and do not learn that the feature exists.
>
> The team often records a demo of a feature. The team has no place that
> connects the demo to the news about the feature.

Acceptance criteria from the issue:

> A defined way to announce a new Argus feature to its users exists.
> The team uses this way for the next feature release.
> The announcement of a feature links to its demo recording when the team
> recorded one.
> A user who did not read the email can still find what is new in Argus.

Definition of Done from the issue:

> The team announced the next Argus feature release in the defined way.
> A description of the defined way is linked from the issue.

The navigation bar today links only to an external Docs page
(`APP_DOC_LINK`). The CLI is distributed through GitHub releases, and the web
interface never mentions it.

## What good looks like

- A user who skipped the email opens Argus and finds a list of what is new,
  each entry with its date, a short description and its demo recording when
  one exists.
- A user who reaches a new feature sees that it is new, and can open a short
  step-by-step explanation of it in place, with pictures or a video.
- Once a user has seen a feature's explanation, Argus stops marking it as new
  for that user, on any browser.
- A user who does not want these marks can turn them off in the profile.
- A user can find, from the navigation bar, how to drive Argus from an AI
  agent through the CLI, and can get the agent instructions in one step.
- The way to announce a feature is written down, and the team announces the
  next feature that way.

## Out of scope

- Replacing the email announcement. The email stays and links to the new
  list.
- Hosting demo recordings or screenshots in Argus. They stay where the team
  keeps them, and Argus links to them.
- An MCP server for Argus. Agents use the CLI.
- Usage tracking of who opened which explanation.
- Announcing features of the CLI alone or of the pytest reporter.
