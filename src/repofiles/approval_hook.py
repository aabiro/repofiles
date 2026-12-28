"""Guarded gateway. Run with python3 -I and the trusted repofiles[arbiter] installation."""

from __future__ import annotations

import contextlib
import json
import signal
import sys
from pathlib import Path

PROGRAM = ""
RULES_SHA256 = ""
WHY = "Repofiles denied this call. Check the assigned rules, trusted Python and one-use approval listener. Silence never authorizes an action."


def expired(*_: object) -> None:
    raise TimeoutError


def main() -> int:
    # Only the separate feedback command runs after an edit. No input field can select this phase.
    before = PROGRAM != "copilot" or sys.argv[1:] != ["post"]
    try:
        expected = ["pre" if before else "post"] if PROGRAM == "copilot" else []
        if sys.argv[1:] != expected:
            raise ValueError
        if before and hasattr(signal, "alarm"):
            # Reply before a client can time out the hook and fall back to its default flow.
            signal.signal(signal.SIGALRM, expired)
            signal.alarm(135)
        from repofiles.agent_request import authorize

        authorize(PROGRAM, RULES_SHA256, Path(__file__), before)
        return 0
    except BaseException:  # Even an interrupted or unavailable verifier must refuse, without logging input.
        if PROGRAM == "copilot":
            if sys.stdout is None:
                return 2
            with contextlib.suppress(OSError, ValueError, AttributeError):
                print(json.dumps({"permissionDecision": "deny", "permissionDecisionReason": WHY}), flush=True)
                return 0
            return 2
        with contextlib.suppress(OSError, ValueError, AttributeError):
            print(WHY, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
