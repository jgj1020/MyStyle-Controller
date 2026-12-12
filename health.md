# MyStyle Controller health

```json
{
  "checkpoint_key": "afd4fc4442a9cf3bdc411333b0c9d2ec05c000d092fb803ecc9821e0f9e01b56",
  "failure": {
    "at": "2026-12-12T18:19:14.885402+00:00",
    "run_url": "https://github.com/jgj1020/MyStyle-Controller/actions/runs/49009160257",
    "trigger": "workflow_dispatch",
    "clock_run_id": "49009148340",
    "clock_provenance": {
      "run_id": 49009148340,
      "url": "https://github.com/jgj1020/MyStyle-Controller/actions/runs/49009148340",
      "event": "schedule",
      "scheduled_verified": true
    },
    "status": "failed",
    "error_type": "PermissionError",
    "reason": "Unreviewed trusted scripts tree; stopped before executing source code"
  },
  "health": "failed",
  "health_scope": "worker execution; clock and publication verification are separate",
  "last_alert": {
    "at": "2026-12-12T12:30:54.046873+00:00",
    "controller_run": "https://github.com/jgj1020/MyStyle-Controller/actions/runs/48923679852",
    "reason": "Controller clock is stale beyond the configured threshold",
    "status": "watchdog-alert",
    "watchdog_run": "https://github.com/jgj1020/MyStyle-Controller/actions/runs/48974453706"
  },
  "last_alert_key": "48923679852:Controller clock is stale beyond the configured threshold",
  "last_event": "212fe58ac2e3d60e3884ce1e67c3917bf50f5a8929817d905b589966dd8bf9cc",
  "last_failure": "2026-12-12T18:19:14.885402+00:00",
  "last_observation": "2026-12-12T13:56:23.524542+00:00",
  "last_result": {
    "cached": [],
    "changed_refs": [
      "박경은"
    ],
    "checked": [
      "main",
      "박경은",
      "박윤우",
      "백수민",
      "변지현",
      "신선혜",
      "안지민",
      "이가흔",
      "장경준선배",
      "조예지"
    ],
    "mode": "full",
    "remote_write": false,
    "report_changed": true,
    "result_digest": "fd4aca2c3f198a08d34356912286ba52613fc31cfeb83774f6f875b42ea65c29",
    "slots": [
      "2026-12-12T18"
    ],
    "status": "scanned"
  },
  "mode": "read-only",
  "publication": {
    "status": "blocked-owner-or-secret",
    "verified": false
  },
  "scheduled_clock_proof": {
    "event": "schedule",
    "run_id": 48923664385,
    "scheduled_verified": true,
    "url": "https://github.com/jgj1020/MyStyle-Controller/actions/runs/48923664385"
  },
  "scheduled_clock_verified": true
}
```
