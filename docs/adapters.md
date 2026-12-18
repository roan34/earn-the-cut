# Adapter boundaries

Earn the Cut is backend-agnostic: it validates evidence in a project
JSON, never calls a generation API, and does not belong to any platform.

## ai-video (v0.1 focus)

This is the only fully modeled backend in v0.1. The plan gate checks intake,
story, and shots; the generate gate additionally requires an approved
first-frame reference, an approved identity reference when `identity_lock` is
true, and every shot to carry an approved, locked prompt. The deliver gate
adds review evidence and MP4 box-order inspection when a `delivery.path` is
supplied.

## code-video (experimental)

Code video shares the generic fields (intake, story, shots, approvals,
review, delivery). Backend-specific production approvals — rendered frames
from code, deterministic output checks, source provenance — are adapter
concerns and are not modeled or enforced in v0.1. An adapter must add them
itself and mark them experimental. A generic gate pass is not production
readiness evidence for code video.

## live-action (experimental)

Live action shares the generic fields. Adapter-specific evidence — camera
reports, continuity notes, plate and rush verification, talent/model releases
— is not modeled or enforced in v0.1. An adapter must add it and mark it
experimental. A generic gate pass is not production readiness evidence for
live action.

## What every adapter must add

1. Backend-specific approval evidence beyond the generic `approvals` block.
2. Acceptance criteria for its `review.defects` and `delivery` declaration.
3. A label in its documentation stating the adapter is experimental in v0.1.

## What no adapter may claim

No verified platforms, no platform parameters, no compatibility, no user
counts, and no effectiveness data. Declarations are not measurements, and a
gate pass is not a judgment of artistic quality.
