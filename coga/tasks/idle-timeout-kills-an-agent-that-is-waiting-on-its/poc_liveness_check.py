"""Liveness-check prototype (ticket session 2026-12-22).
Usage: python3 poc_liveness_check.py <workdir inside a trusted repo> '<agent argv as JSON>' <quiet-seconds> <deadline-seconds>
After `quiet` seconds of PTY silence, type Esc + liveness question + Enter.
Reports the longest output gap, whether the agent answered, and whether work resumed (DONE file)."""
import json, os, pty, re, select, sys, time, struct, fcntl, termios
work, argv_json, quiet, total = sys.argv[1], sys.argv[2], float(sys.argv[3]), float(sys.argv[4])
argv = json.loads(argv_json)
Q = b"Coga liveness check: are you still working or waiting on something? Reply with the word pong spelled backwards on its own line, then carry on with your task."
pid, fd = pty.fork()
if pid == 0:
    os.chdir(work); os.execvp(argv[0], argv)
fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", 40, 120, 0, 0))
def clean(b): return re.sub(r"\x1b\[[0-9;?<>=]*[A-Za-z~]|\x1b\][^\x07]*(\x07|\x1b\\)|\x1b.", "", b.decode("utf-8", "replace"))
buf = b""; start = time.time(); last = start; maxgap = (0, 0); asked = None; mark = 0; answered = None; trusted = False; ev = []
while time.time() - start < total:
    r, _, _ = select.select([fd], [], [], 0.2)
    now = time.time()
    if r:
        try: c = os.read(fd, 65536)
        except OSError: ev.append(f"[{now-start:.1f}s] pty closed"); break
        if not c: break
        gap = now - last
        if gap > maxgap[0]: maxgap = (gap, last - start)
        last = now; buf += c
        if not trusted and re.search(r"trust", clean(c), re.I): trusted = True; time.sleep(0.7); os.write(fd, b"\r"); ev.append(f"[{now-start:.1f}s] answered trust prompt")
    if asked is None and now - last >= quiet and now - start > 5:
        asked = now; mark = len(buf); ev.append(f"[{now-start:.1f}s] silent {now-last:.1f}s -> Esc, question, Enter")
        os.write(fd, b"\x1b"); time.sleep(3.0); os.write(fd, Q); time.sleep(1.5); os.write(fd, b"\r")
    if asked and answered is None and not globals().get("re2") and now - asked > 8:
        globals()["re2"] = 1; os.write(fd, b"\r"); ev.append(f"[{now-start:.1f}s] no answer yet -> second Enter")
    if asked and answered is None and "gnop" in re.sub(r"\s", "", clean(buf[mark:])): answered = now; ev.append(f"[{now-start:.1f}s] agent answered (gnop)")
    if os.path.exists(os.path.join(work, "DONE")): ev.append(f"[{now-start:.1f}s] DONE file appeared"); time.sleep(1); break
for e in ev: print(e)
print(f"longest output gap before check: {maxgap[0]:.1f}s (starting at {maxgap[1]:.1f}s)")
print("files:", sorted(os.listdir(work)))
open(os.path.join(os.path.dirname(work), os.path.basename(work) + ".screen.txt"), "w").write(clean(buf))
os.kill(pid, 15); time.sleep(1)
try: os.kill(pid, 9)
except ProcessLookupError: pass
