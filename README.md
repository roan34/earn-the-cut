# Earn the Cut

Evidence gates for AI-generated short videos: a `plan` / `generate` / `deliver`
CLI plus an agent skill that helps prevent AI agents from producing videos that
are merely "moving wallpaper."

**No story, no shot. No evidence, no delivery.**

## The problem

AI video generation makes it easy to produce beautiful, motion-filled clips
that say nothing: no event, no danger or turn, no change between beginning and
end — moving wallpaper. Earn the Cut is an independent, dependency-free
checkpoint: a project JSON is validated against explicit evidence requirements
before an agent is allowed to consider a video planned, generated, or
delivered.

It is not a prompt collection, does not depend on any particular agent, model,
local skill, or generation platform, and never calls a generation API. v0.1
focuses on AI-generated short videos. Code video and live action share the
generic intake/story/shots fields with experimental adapter notes only; they
are not claimed to be fully validated.

## Quickstart

Run every command below from the repository root. No installation is needed:
`python3 -m earn_the_cut` imports the package from the current directory.
(Optional: `pip install .` provides the `earn-the-cut` console script.)

### 1. Scaffold a project

```
$ python3 -m earn_the_cut init my-video.json
created my-video.json
```

Edit `my-video.json` with your title, story, shots, approvals, review, and
delivery fields. Re-running `init` on the same path is refused unless
`--force` is given.

### 2. Check a passing project (plan + generate)

```
$ python3 -m earn_the_cut check examples/lighthouse-keeper/plan.json --stage plan
earn-the-cut 0.1.0 — gate: plan
project: examples/lighthouse-keeper/plan.json
result: PASS — 0 issue(s)

$ python3 -m earn_the_cut check examples/lighthouse-keeper/plan.json --stage generate
earn-the-cut 0.1.0 — gate: generate
project: examples/lighthouse-keeper/plan.json
result: PASS — 0 issue(s)
```

The lighthouse-keeper example is a complete short-video plan. It includes four
shots totaling 10 seconds, an event plus a danger-or-turn, first-shot opening
motion, approved first-frame and identity references, and approved locked shot
prompts. Its `assets/*` references are illustrative declarations (no real
assets ship in this repository); the gate checks they are non-placeholder
strings, not that the files exist.

### 3. Check a moving-wallpaper failure

```
$ python3 -m earn_the_cut check examples/moving-wallpaper/plan.json --stage plan
earn-the-cut 0.1.0 — gate: plan
project: examples/moving-wallpaper/plan.json
result: FAIL — 15 issue(s)
  [plan] intake.title: must be a non-placeholder string
  [plan] story.event: must be a non-placeholder string
  [plan] story.danger_or_turn: must be a non-placeholder string
  [plan] shots[0].long_take_reason: shots longer than 5 seconds need a non-placeholder long_take_reason
  [plan] shots[0].action: must be a non-placeholder string
  [plan] shots[0].camera: must be a non-placeholder string
  [plan] shots[0].audio: must be a non-placeholder string
  [plan] shots[0].opening_motion_or_conflict: the first shot must establish motion or conflict
  [plan] shots[1].id: duplicate shot id 'S01'
  [plan] shots[1].shot_size: must be a non-placeholder string
  [plan] shots[1].action: must be a non-placeholder string
  [plan] shots[1].camera: must be a non-placeholder string
  [plan] shots[1].audio: must be a non-placeholder string
  [plan] shots[1].transition: must be a non-placeholder string
  [plan] shots: total shot duration 12s does not match intake duration_seconds 10s (tolerance +/-0.5s)
```

All discoverable issues are listed, not just the first one, and every message
names the exact field to fix.

### 4. Machine-readable output

```
$ python3 -m earn_the_cut check examples/lighthouse-keeper/plan.json --stage generate --json
{
  "schema_version": 1,
  "tool": "earn-the-cut",
  "version": "0.1.0",
  "gate": "generate",
  "project": "examples/lighthouse-keeper/plan.json",
  "passed": true,
  "issue_count": 0,
  "issues": [],
  "notes": [],
  "media": null
}
```

Exit codes: `0` gate passed, `1` gate failed, `2` usage error, missing or
unreadable file, or invalid JSON.

### 5. Deliver (media-structure evidence)

The `deliver` gate adds review evidence (`frames_checked`, verdict `pass`,
resolved defects) and, when `delivery.path` is supplied, verifies MP4 box
structure with the standard library only: `moov` before `mdat` is faststart
evidence. It is not playback or codec validation.

MP4 identification requires the first top-level box to be a well-formed `ftyp`
with at least one recognized brand in the major brand or compatible-brands
list. Accepted brands: `mp41`, `mp42`, `isom`, `iso2`. QuickTime-only (`qt  `)
and unrecognized brands are rejected. Brand acceptance is separate from
box-order evidence (`moov_before_mdat`).

```
$ mkdir -p .earn-the-cut-scratch/out && python3 - <<'PY'
import json, shutil, struct
from pathlib import Path

work = Path(".earn-the-cut-scratch")

def box(btype, body=b""):
    return struct.pack(">I", 8 + len(body)) + btype + body

# Start from the coherent lighthouse example (passes plan + generate) and add
# a box-structure media fixture at its declared delivery path. Box structure
# only -- NOT a playable video; used for box-order evidence.
shutil.copy("examples/lighthouse-keeper/plan.json", work / "project.json")
media = work / "out" / "final.mp4"
media.write_bytes(
    box(b"ftyp", b"isom" + struct.pack(">I", 0)) + box(b"moov", b"") + box(b"mdat", b"")
)
PY
$ python3 -m earn_the_cut check .earn-the-cut-scratch/project.json --stage deliver
earn-the-cut 0.1.0 — gate: deliver
project: .earn-the-cut-scratch/project.json
result: PASS — 0 issue(s)
media:
  supplied: True  exists: True  non_empty: True  verified: True
  moov_before_mdat: True
$ rm -rf .earn-the-cut-scratch
```

The MP4 fixture above tests box order only and is not a playable video; no
example in this repository fakes a playable video. The `approvals`,
`review`, and `delivery.path` values in the lighthouse example are
illustrative declarations pointing at `assets/` and `out/` locations that are
not real assets or measurements in this repository.

## The three gates

**plan** — structure, intake (title, positive finite duration, `W:H` aspect
ratio, allowed backend, non-placeholder audio policy, boolean identity_lock),
story (event, danger or turn, ending change), and shots (non-empty list,
unique non-placeholder ids, positive finite durations, complete shot fields,
first-shot opening motion or conflict, `long_take_reason` for shots over 5
seconds, total shot duration within `max(0.5s, 2%)` of the target).

**generate** — everything in plan, plus for `ai-video`: an approved
`first_frame` reference, an approved `identity_reference` when
`identity_lock` is true, and every shot carrying an `approved` and `locked`
prompt with non-placeholder text. For `code-video` and `live-action` the
backend-specific approvals are experimental in v0.1 and are not enforced; a
pass is not production-readiness evidence for those backends.

**deliver** — everything in generate, plus review evidence (positive integer
`frames_checked`, verdict exactly `pass`, defects list with resolved states —
any unresolved defect fails) and a delivery declaration (`delivery.ready: true`,
non-placeholder `delivery.format`). When `delivery.path` is supplied, the file
must exist, be non-empty, and parse as MP4 boxes with `moov` before `mdat`;
paths are resolved relative to the project JSON file's directory. MP4
identification requires a well-formed `ftyp` as the first top-level box with a
recognized brand (`mp41`, `mp42`, `isom`, `iso2`) in the major brand or
compatible-brands list; QuickTime-only and unrecognized brands are rejected.
An omitted path or a blank string leaves media unverified. An explicit
`null`, any other non-string value, or an unparseable or non-MP4 file fails
the gate. Declarations are distinguished from
file-structure evidence in the output.

## Workflow

1. Intake: fill title, duration, aspect ratio, backend, audio policy,
   identity_lock.
2. Story: define the event, the danger or turn, and the ending change. No
   event plus danger/turn — no storyboard.
3. Shots: shot-by-shot table; shots over 5 seconds need a reason; first shot
   establishes motion or conflict; total duration matches the target.
4. Approvals before generation: first frame (and identity reference when
   locked) approved with real references; prompts approved and locked.
5. Generate using approved prompts unchanged.
6. Review: check frames, record verdict and defects.
7. Deliver only with zero unresolved defects and a delivery declaration;
   verify media structure when a path is supplied.

## Schema summary

Top-level keys: `schema_version` (1), `intake`, `story`, `shots`,
`approvals`, `review`, `delivery`. Allowed backends: `ai-video`,
`code-video`, `live-action`. Empty/whitespace strings and placeholder values
such as `TODO`/`TBD` fail every gate. Boolean values are not accepted where a
number is expected.

Placeholder detection is start-anchored on the stripped value: `"TODO"` fails,
`"TODO - add conflict"` fails, `"[TBD] add scene"` fails, `"[TBD]"` fails,
but `"Today's todo: fix the lamp"` passes because the placeholder token does
not start the string.

Media inspection limits: the `ftyp` box body is read up to 1 MiB for both
in-memory and streaming file inspection. Files with an `ftyp` box larger than
1 MiB are rejected with a clear diagnostic.

## Limitations and maturity

v0.1. AI-generated short videos first; other backends are experimental
adapter notes only. The CLI checks explicit evidence and completeness — it
cannot judge artistic quality, and a gate pass is not a measurement of
effectiveness or a proof of production readiness. MP4 box order is not
playback or codec validation; no ffprobe or generation API is used. No
platforms, platform parameters, user counts, or compatibility claims are
made.

## Installation and use as a Markdown skill

From the repository root, `python3 -m earn_the_cut` works without
installation. Optionally `pip install .` installs the `earn-the-cut`
console script. Python 3.10+; no runtime dependencies.

`SKILL.md` is the agent-instructions Markdown skill: it encodes the intake,
storyboard, shot, approval, review, and delivery rules above and points at
this CLI for verification. It makes no claims about any generation platform.

## Examples

- `examples/lighthouse-keeper/plan.json`: original 10-second short-video plan that
  passes plan and generate.
- `examples/moving-wallpaper/plan.json`: typical failure (empty title,
  missing event and turn, placeholder values, long shot without reason, weak
  opening, duplicate shot id, duration mismatch).
- `templates/video-project.json`: the same template `init` writes.
