---
name: git/recurring-publish
description: Retry a failed runner publication from its local recovery ticket.
---

Run `coga sync <recovery-ticket>` in the checkout that reported the failure.
The frozen exit script reads the base, remote and selected paths from the
ticket's publication.json, publishes them and removes the local recovery ticket.
