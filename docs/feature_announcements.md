# Announcing a feature

Argus announces a new feature in three places at once, all driven by one entry
in `frontend/Features/features.json`:

- the **What's new** page (`/whats-new`), which lists every entry, newest
  first, for a user who missed the email;
- a red dot on the **What's new** navbar link while the user has an unseen
  feature;
- a **New** button next to the feature itself, which opens its step-by-step
  tutorial.

A user who closes the tutorial, or presses **Mark all as seen**, has learned
the feature. Argus stores that per user, so the dot and the button go away on
every browser. The button and the dot stop 60 days after the release date. A
user can turn them off in the profile, under Preferences. The What's new page
always lists everything.

## Steps

1. **Record the demo** where the team keeps recordings, and get a link that
   plays without a sign-in for everyone who uses Argus. Take screenshots and
   host them the same way. Argus stores no media.
2. **Add an entry** at the top of `frontend/Features/features.json`:

   ```json
   {
       "id": "release-chat-auto",
       "title": "Let the release chat run tests on its own",
       "released": "2027-01-15",
       "summary": "Markdown. One or two sentences: what the user can do now.",
       "demo": { "url": "https://…", "label": "Demo recording" },
       "steps": [
           {
               "title": "Open the chat",
               "text": "Markdown. One short paragraph per step.",
               "media": { "kind": "image", "url": "https://…/step-1.png", "alt": "The chat button on a release page" }
           }
       ]
   }
   ```

   - `id` is a lowercase slug, unique and never reused: users' learned
     state is stored under it.
   - `released` is the day the feature reaches production, as `YYYY-MM-DD`.
   - `demo` is optional. Leave it out until a recording exists, then add it.
   - `media` is optional per step. `kind` is `image` (a picture URL),
     `video` (a direct video file URL) or `embed` (a player URL, such as a
     Google Drive `/preview` link or a YouTube `/embed/` link). Every URL is
     https. `alt` describes the picture or the clip.
3. **Place the New button** next to the control the feature adds:
   - in a Svelte component, `<FeatureHint feature="<id>" />` from
     `frontend/Features/FeatureHint.svelte`;
   - in a Jinja template, `<span data-feature-hint="<id>"></span>`.

   A feature with no single control, such as a new page, can rely on the
   What's new page and the dot.
4. **Run** `yarn test`. `frontend/Features/manifest.test.ts` checks the ids,
   the dates, the URLs and the steps.
5. **Send the email** after the release, as before, and link the entry:
   `https://argus.scylladb.com/whats-new#<id>`.
