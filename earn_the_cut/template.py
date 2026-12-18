"""Default project template used by ``init``.

The same content is shipped visibly at ``templates/video-project.json``; the
CLI embeds it as a constant so ``init`` works from any working directory
without depending on data files being installed alongside the package.

Approvals/locks start as false and creative fields carry placeholder text, so
the untouched scaffold does not grant clearance: a plan or generate check
against it must fail until a human fills in real evidence.
"""

DEFAULT_TEMPLATE = {
    "schema_version": 1,
    "intake": {
        "title": "Untitled video project",
        "duration_seconds": 10,
        "aspect_ratio": "9:16",
        "backend": "ai-video",
        "audio_policy": "ambient sound; no voiceover",
        "identity_lock": True,
    },
    "story": {
        "event": "TODO - describe the event",
        "danger_or_turn": "TODO - describe the danger or turn",
        "ending_change": "TODO - describe the ending change",
    },
    "shots": [
        {
            "id": "S01",
            "duration_seconds": 3.0,
            "shot_size": "wide",
            "action": "TODO - describe the action",
            "camera": "TODO - describe the camera",
            "audio": "TODO - describe the audio",
            "transition": "cut",
            "opening_motion_or_conflict": "TODO - describe the opening motion or conflict",
            "long_take_reason": "",
            "prompt": {"text": "TODO - write the shot prompt", "approved": False, "locked": False},
        },
        {
            "id": "S02",
            "duration_seconds": 3.0,
            "shot_size": "medium",
            "action": "TODO - describe the action",
            "camera": "TODO - describe the camera",
            "audio": "TODO - describe the audio",
            "transition": "cut",
            "opening_motion_or_conflict": "",
            "long_take_reason": "",
            "prompt": {"text": "TODO - write the shot prompt", "approved": False, "locked": False},
        },
        {
            "id": "S03",
            "duration_seconds": 4.0,
            "shot_size": "close-up",
            "action": "TODO - describe the action",
            "camera": "TODO - describe the camera",
            "audio": "TODO - describe the audio",
            "transition": "cut",
            "opening_motion_or_conflict": "",
            "long_take_reason": "",
            "prompt": {"text": "TODO - write the shot prompt", "approved": False, "locked": False},
        },
    ],
    "approvals": {
        "first_frame": {"approved": False, "reference": "assets/first-frame.png"},
        "identity_reference": {"approved": False, "reference": "assets/identity.png"},
    },
    "review": {"frames_checked": 0, "verdict": "pending", "defects": []},
    "delivery": {"ready": False, "format": "mp4", "path": ""},
}
