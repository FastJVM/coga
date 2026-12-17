Review the canceled ticket `{slug}` before retiring it. Read its cancellation
reason in its `events.log` and inspect its original request, current notes and any
changes it produced. Move lasting knowledge to its canonical topic or file
follow-ups for work that remains. Record the disposition, then remove the
source ticket with `coga delete {slug}` when its retained work is accounted
for. Do not commit: the session end publishes everything under `coga/tasks/`
and `coga/log/`, and a local commit on the base is never pushed. List any
other file you changed, such as a topic, in the disposition for the owner to
commit.
