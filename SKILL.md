---
name: earn-the-cut
description: Evidence gates and project schema for AI-generated short videos. Validates plan/generate/deliver evidence in a project JSON so agents do not ship "moving wallpaper." Standard library only; never calls a generation API.
---

# Earn the Cut skill

Use this skill when an agent produces or reviews a short-video project. The
skill enforces a `plan -> generate -> deliver` evidence workflow over a
project JSON (schema described in `README.md`, shipped as `templates/video-project.json`,
and illustrated in `examples/`).

## Core rules

1. **Ask when intake is incomplete.** Before any storyboard, confirm title,
   duration, aspect ratio, backend, audio policy, event, danger or turn, and
   ending change. Missing intake means stop and ask.
2. **No storyboard without an event plus danger or a turn.** `story.event`,
   `story.danger_or_turn`, and `story.ending_change` must all be real,
   non-placeholder strings. A pretty scene with nothing happening is rejected.
3. **Shot-by-shot table required.** `shots` must be a non-empty list; every
   shot needs id, duration, shot_size, action, camera, audio, and transition.
   IDs must be unique.
4. **A shot over 5 seconds needs a reason.** `long_take_reason` is required
   for any shot longer than 5 seconds.
5. **Images before video.** Approve `approvals.first_frame` (and
   `approvals.identity_reference` when `identity_lock` is true) with real
   references before generating.
6. **Use approved prompts unchanged.** Every shot prompt must have non-empty
   `prompt.text` with `prompt.approved: true` and `prompt.locked: true`. Do
   not edit locked prompts and regenerate without re-approval.
7. **Review generated output with checked frames and evidence.**
   `review.frames_checked` (positive integer), `review.verdict` exactly
   `pass`, and `review.defects` all resolved.
8. **Do not deliver unresolved defects.** Any `defects[].resolved: false`
   fails the deliver gate.
9. **Never bypass the CLI gates or present declarations as measurements.**
   Run one of these copyable commands (do not paste `plan|generate|deliver`
   as written — the pipe characters would be interpreted by the shell):

   ```shell
   python3 -m earn_the_cut check PROJECT.json --stage plan
   ```

   ```shell
   python3 -m earn_the_cut check PROJECT.json --stage generate
   ```

   ```shell
   python3 -m earn_the_cut check PROJECT.json --stage deliver
   ```

   A `delivery.ready: true` declaration is not evidence; media evidence comes
   from the gate's MP4 box-order check only when `delivery.path` is supplied.

## Backend notes

v0.1 focuses on AI-generated short videos (`backend: "ai-video"`).
`code-video` and `live-action` share the generic fields; their
backend-specific approvals are experimental adapter notes only and are not
enforced. Do not claim they are fully validated.
