# Research notes

Code comments throughout `custom_components/` cite a research log —
"(RESEARCH.md, "Ticket 09")", "(RESEARCH.md's 2026-08-30 entry)",
"docs/getstate-transport-settings.md §11" — for the live-testing that settled
each finding: what the device's firmware actually does under the hood, which
endpoints lie about their status codes, which values were captured on real
hardware, and on what date.

That log is the upstream project's internal working notes and is not committed
to this repository — nor, for that matter, to the upstream public tree. Nothing
is lost to that absence: every citation site restates the finding it points at,
with the numbers and capture dates carried inline (for example,
`EversoloPlayback.is_playing`'s docstring holds the stuck-`playStatus` capture
of 2026-09-01, and `api.py`'s library endpoints carry their own byte-and-
latency measurements). The citations are provenance breadcrumbs, not required
reading — there is no file to go find.

When a comment's claim needs extending or re-testing against hardware, add the
new evidence to the comment itself, the way the existing ones do, rather than
opening a separate log this repository then has to carry.
