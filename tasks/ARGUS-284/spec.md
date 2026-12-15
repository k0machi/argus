# ARGUS-284 — New feature awareness

## Overview

A feature manifest, a JSON file bundled with the frontend, lists each
announced feature with its date, summary, demo link and tutorial steps. A
What's new page renders the whole manifest, and a dot on its navbar link
marks features the user has not seen. A `FeatureHint` button next to a new
control opens a paged tutorial modal. Closing the modal records the feature
as learned in a new per-user table, so the hint and the dot go away on every
browser. A profile preference turns hints and the dot off. An "AI & CLI"
page explains how to drive Argus from an agent through the CLI and offers the
agent Skill two ways: `argus skill install` from the CLI, and a zip download.

## Constraints

- Screenshots and videos are external URLs. Nothing is committed under
  `public/`, and the build wipes `public/dist`.
- Every Vite entry is a separate bundle. The navbar island and a page bundle
  must not each fetch the learned state.
- CI runs no type checker over the frontend. Vite strips types, so a broken
  manifest entry only shows up in a test.
- `go:embed` reads only inside the `cli/` module. The release bundle ships
  `argus/`, `templates/` and `public/` from `git archive`, and nothing under
  `cli/`.
- The backend cannot read the frontend manifest, so it cannot check that a
  feature id exists.
- The database enforces nothing. Uniqueness of a learned feature comes from
  the primary key, and a repeated write is an upsert.

## Design

| Component | Role |
|---|---|
| Feature manifest | `features.json` in the frontend: the list of features. One entry per announcement; an id is never reused |
| Feature store | A module singleton that fetches the user's state once per page load; marks features learned, optimistically. Vite emits it in a chunk that both bundles import, and the browser evaluates a module once per page |
| FeatureHint | A "New" pill next to a control. Shown when tutorials are on, the feature is unlearned, and fewer than 60 days have passed since `released`. A click opens TutorialModal |
| TutorialModal | Paged steps inside the existing native-dialog ModalWindow: markdown text, one media item per step, Back / Next / Done, the demo link, and a "Don't mark new features" switch that turns the preference off. Any close marks the feature learned |
| What's new page | Every manifest entry, newest first, with an `#<id>` anchor for email links, a "Show tutorial" button and "Mark all as seen", which marks the features still unseen |
| Navbar dot | On the What's new link, shown when tutorials are on and any feature within its hint window is unlearned |
| Feature API | Reads the state and records learned features for the current user |
| Preferences | `show_tutorials` joins the existing RuntimeStore-backed preferences; a JSON write route is added next to the existing read route |
| AI & CLI page | A server-rendered page: there is no MCP server; install, authenticate, install the Skill, example prompts |
| Skill | `using-argus-cli/` in the CLI module, embedded in the binary and zipped by the backend from the same files in the bundle |

Hint and tutorial flow:

```mermaid
sequenceDiagram
    participant U as User
    participant P as Page bundles
    participant S as Feature store
    participant A as Feature API
    U->>P: open any page
    P->>S: state()
    S->>A: GET /api/v1/user/features (once, shared)
    A-->>S: show_tutorials, learned
    S-->>P: hint and dot visibility
    U->>P: click "New"
    P->>U: TutorialModal, step 1 of n
    U->>P: Done, Escape, close or click outside
    P->>S: markLearned([id])
    S-->>P: hide hint and dot now
    S->>A: POST /api/v1/user/features/learned
```

Hint visibility:

```mermaid
flowchart TD
    H[FeatureHint id] --> T{show_tutorials?}
    T -- no --> X[Hidden]
    T -- yes --> L{id learned?}
    L -- yes --> X
    L -- no --> W{today < released + 60 days?}
    W -- no --> X
    W -- yes --> V[Show New]
```

The What's new page ignores the preference and the window: it always lists
every entry. A tutorial opens only on a click, never by itself.

Skill delivery:

```mermaid
flowchart LR
    SRC[cli/internal/skill/using-argus-cli] -->|go:embed| CLI[argus skill install / print]
    SRC -->|git archive into the bundle| B[Backend]
    B -->|GET /ai/skill.zip| U[Browser download]
```

Failure behavior:

| Condition | Behavior |
|---|---|
| The state request fails | No hints and no dot; What's new still lists every entry |
| The learned POST fails | The hint stays hidden for this page load; it shows again on the next load |
| A media URL fails to load | The step shows its text and the alt text; Next still works |
| A feature id fails validation | The request validation error envelope, nothing written |
| The skill directory is missing from the bundle | The zip route raises `APIException`; the bundle build fails earlier on its own check |

## Contracts

### Outputs

The feature manifest, `frontend/Features/features.json`:

```ts
interface FeatureManifest { features: Feature[] }
interface Feature {
    id: string;              // ^[a-z0-9][a-z0-9-]{0,63}$, unique, never reused
    title: string;
    released: string;        // YYYY-MM-DD
    summary: string;         // markdown
    demo?: { url: string; label: string };      // https
    steps: TutorialStep[];   // at least one
}
interface TutorialStep {
    title: string;
    text: string;            // markdown, rendered through DOMPurify
    media?: { kind: "image" | "video" | "embed"; url: string; alt: string };  // https
}
```

`image` renders as `<img>`, `video` as `<video controls>` for a direct file
URL, and `embed` as an `<iframe>` for a player URL (Drive preview, YouTube
embed).

The hint placement contract. A Svelte caller renders
`<FeatureHint feature="<id>" />`. Jinja markup holds
`<span data-feature-hint="<id>"></span>`, and the global bundle mounts the
hint into it.

The table:

```sql
CREATE TABLE user_learned_feature_v1 (
    user_id uuid,
    feature_id text,
    learned_at timestamp,
    PRIMARY KEY (user_id, feature_id)
);
```

Feature API, under `/api/v1`, for the session user or a token:

```
GET  /user/features
  -> {"status": "ok", "response": {"show_tutorials": true,
       "learned": [{"feature_id": "ai-cli-page", "learned_at": "2026-12-22T10:00:00Z"}]}}

POST /user/features/learned   {"feature_ids": ["ai-cli-page"]}     # 1..100 ids
  -> {"status": "ok", "response": {"learned": ["ai-cli-page"]}}

POST /user/preferences        {"key": "show_tutorials", "value": false}
  -> {"status": "ok", "response": {"event_summaries": true, "show_tutorials": false}}
```

An invalid id, or an empty or oversized list, fails request validation, and
an unknown preference key raises `DataValidationError`. Both answer
`{"status": "error", ...}` and write nothing. The existing
`GET /user/preferences` gains the `show_tutorials` key.

Pages:

```
GET /whats-new        main.whats_new     What's new page
GET /ai               main.ai_cli        AI & CLI page
GET /ai/skill.zip     main.ai_skill_zip  application/zip,
                      Content-Disposition: attachment; filename="using-argus-cli.zip"
                      the archive holds using-argus-cli/SKILL.md and its references/
```

The profile form `POST /profile/update/preferences` gains a
`show_tutorials` checkbox field.

CLI:

```
argus skill install [--dir <path>] [--force]
    writes using-argus-cli/ under --dir (default ~/.claude/skills);
    refuses an existing directory without --force; prints the written path
argus skill print
    writes SKILL.md to stdout
```

## Risks

| Risk | Response |
|---|---|
| The nginx vhost in qatools sets a CSP that blocks external images, video or iframes | Check the vhost before the PR; Argus itself sets no CSP |
| An `embed` URL from an untrusted host | Only maintainers edit the manifest; the test requires https |
| Hints pile up on a page as the manifest grows | The 60-day window retires a hint; What's new keeps the history |
| The skill drifts from the CLI commands | It ships inside the CLI module and is reviewed with CLI changes; `argus skill install` matches the installed CLI's version |
| A new user sees every hint released in the last 60 days | Accepted: those features are new to them too, and one close retires each |

## Deferred work

- The existing `skills/managing-argus-release-plans` moves into the CLI
  embed. The embed takes a directory per skill, so it can hold more than one.
- A Claude Code plugin marketplace entry for the repository.
- Counting hint clicks.

## Decisions

- One manifest drives the hints, the tutorials and the What's new page, so an
  announcement is one entry. (spec)
- Media are external URLs; demos stay where the team records them. (spec)
- The Skill ships both through the CLI and as a zip from the page. (spec)
- The work ships as one pull request. (spec)
- The preference turns off hints and the dot, not the What's new page, so a
  user who opts out can still find what shipped. (spec)
- A hint retires 60 days after its release date. (spec)
- Any close of the tutorial marks the feature learned; the user saw it once,
  and What's new reopens it. (spec)
- The first manifest entry announces the AI & CLI page, which meets the
  Definition of Done for the next feature. (spec)
- `docs/feature_announcements.md` holds the defined way, and the issue links
  to it. (spec)
- The bundles share the store through the chunk Vite emits for it, not
  through a `window` property: the built output imports one chunk from both
  entries. (build)
- The first New button sits next to the AI & CLI navbar link, in Jinja
  markup, so the release exercises the placeholder path. (build)
- From 1500px the navbar keeps each label on one line and wraps the row
  instead of overflowing; the two new links had made every label wrap
  under its icon. Narrower screens keep the stacked labels. (build)
