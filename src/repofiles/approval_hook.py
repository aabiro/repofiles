"""Guarded gateway. Run with python3 -I and the trusted repofiles[arbiter] installation."""

from __future__ import annotations

import json
import sys
from pathlib import Path

PROGRAM = ""
RULES_SHA256 = ""
WHY = "Repofiles denied this call. Check the assigned rules, trusted Python and one-use approval listener. Silence never authorizes an action."


def main() -> int:
    before = PROGRAM != "copilot" or sys.argv[1:] != ["post"]
    try:
        from repofiles.agent_request import authorize

        authorize(PROGRAM, RULES_SHA256, Path(__file__), before)
        return 0
    except BaseException:  # Even an interrupted or unavailable verifier must produce the client's refusal, without logging input.
        if PROGRAM == "copilot":
            print(json.dumps({"permissionDecision": "deny", "permissionDecisionReason": WHY} if before else {}))
            return 0
        print(WHY, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
