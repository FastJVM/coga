Review the canceled ticket `{slug}` before retiring it. Read its
cancellation reason in its `events.log`. If the cancellation predates
per-ticket logs, follow the `coga/tickets/discovery` recipe for reading the
retired shared `coga/log.md` from Git history. Inspect the original request,
current notes and any changes the ticket produced. Move lasting knowledge to
its canonical topic or file follow-ups for work that remains. Record the
disposition, then remove the source ticket with `coga delete {slug}` when
its retained work is accounted for. Do not commit: the session end publishes
everything under `coga/tasks/` and `coga/log/`, and a local commit on the
base is never pushed. List any other file you changed, such as a topic, in
the disposition for the owner to commit.
