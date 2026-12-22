#!/usr/bin/env python3
"""Run interactive claude in a PTY until DONE handled, STOP requested, or deadline."""
# Usage: WORK_ROOT=<dir inside a trusted repo> python3 poc_run.py <scratch-dir> "<prompt>" <deadline-seconds>
# Prototype from the 2026-12-21 ticket session; see the ticket's "Prototype results".
import os, pty, re, select, sys, time, json, signal
d, prompt, deadline = sys.argv[1], sys.argv[2], float(sys.argv[3])
os.makedirs(d, exist_ok=True)
work = os.path.join(os.environ["WORK_ROOT"], os.path.basename(d)); os.makedirs(work, exist_ok=True)
settings = {"hooks": {"Stop": [{"hooks": [{"type": "command",
    "command": f"POC_DIR={d} WORK_ROOT={os.environ['WORK_ROOT']} python3 {os.path.join(os.path.dirname(os.path.abspath(__file__)), 'poc_stop_hook.py')}"}]}]}}
args = ["claude", "--model", "haiku", "--settings", json.dumps(settings),
        "--allowedTools", "Bash", "--", prompt]
os.environ["POC_DIR"] = d
pid, fd = pty.fork()
if pid == 0:
    os.chdir(work); os.execvp(args[0], args)
why = "eof"; start = time.time(); buf = b""; log = open(os.path.join(d, "pty.log"), "wb"); answered = set()
def events():
    f = os.path.join(d, "events.jsonl")
    return [json.loads(l) for l in open(f)] if os.path.exists(f) else []
while time.time() - start < deadline:
    r, _, _ = select.select([fd], [], [], 0.5)
    if r:
        try: chunk = os.read(fd, 65536)
        except OSError: break
        if not chunk: break
        log.write(chunk); buf = (buf + chunk)[-20000:]
        text = re.sub(rb"\x1b\[[0-9;?]*[A-Za-z]", b"", buf).decode("utf-8", "replace")
        for key in ("trust", "Yes, I accept", "Do you want to proceed"):
            if key in text and key not in answered:
                answered.add(key); time.sleep(0.5); os.write(fd, b"\r")
    ev = events()
    if ev and ev[-1]["verdict"] == "done": why = "done"; break
    if os.path.exists(os.path.join(d, "STOP_REQUESTED")): why = "stop-requested"; break
else:
    why = "deadline"
print(f"END {why} after {time.time()-start:.1f}s")
os.kill(pid, signal.SIGTERM); time.sleep(1)
try: os.kill(pid, signal.SIGKILL)
except ProcessLookupError: pass
for e in events(): print(json.dumps(e))
