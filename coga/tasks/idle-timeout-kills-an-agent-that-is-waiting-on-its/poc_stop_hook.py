#!/usr/bin/env python3
"""Stop hook POC: log payload, then decide done / waiting / nudge / stop."""
import json, os, sys, time
d = os.environ["POC_DIR"]
p = json.load(sys.stdin)
bg = p.get("background_tasks") or []
nudges_f = os.path.join(d, "nudges")
n = int(open(nudges_f).read()) if os.path.exists(nudges_f) else 0
if os.path.exists(os.path.join(os.environ["WORK_ROOT"], os.path.basename(d), "DONE")):
    verdict = "done"
elif bg:
    verdict = "waiting"
elif n == 0:
    verdict = "nudge"
    open(nudges_f, "w").write("1")
else:
    verdict = "stop"
    open(os.path.join(d, "STOP_REQUESTED"), "w").write("1")
with open(os.path.join(d, "events.jsonl"), "a") as f:
    f.write(json.dumps({"t": round(time.time(), 1), "verdict": verdict,
        "stop_hook_active": p.get("stop_hook_active"),
        "background_tasks": bg, "keys": sorted(p),
        "last": (p.get("last_assistant_message") or "")[:200]}) + "\n")
if verdict == "nudge":
    print(json.dumps({"decision": "block", "reason":
        "You ended your turn without releasing the session. If the task is finished, run `touch DONE`. Otherwise keep working."}))
