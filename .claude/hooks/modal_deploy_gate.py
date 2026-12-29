#!/usr/bin/env python3
"""PreToolUse(Bash): force a confirmation prompt on `modal deploy` and on pushes to `release`.

The Modal app is the production Telegram bot; deploys must never slip
through on auto-approved Bash permissions.
"""
import json
import re
import sys

data = json.load(sys.stdin)
cmd = (data.get("tool_input") or {}).get("command", "")
if "modal deploy" in cmd or re.search(r"release\.sh|git\b.*\bpush\b.*\brelease\b", cmd):
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "ask",
            "permissionDecisionReason": (
                "This deploys to the PRODUCTION Telegram bot. "
                "Confirm with the user before deploying."
            ),
        }
    }))
