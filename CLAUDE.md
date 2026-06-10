# Hornless Stag — World Cup 2026 Sweepstake

Flask web app for a workplace World Cup sweepstake. Public live leaderboard everyone can see;
self-service entry with an instant random draw; admin-only results entry. This is the working
codebase — extend it, don't rebuild from scratch.

## Stack
- Python 3.11+, Flask, gunicorn. Server-rendered Jinja + light vanilla JS. No build step. Mobile-first.
- SQLite (stdlib `sqlite3`) at `DB_PATH` (default `sweepstake.db`; set `/data/sweepstake.db` on a
  Railway volume in production). Tables auto-create on startup.
- Deploy: Railway. Binds to `0.0.0.0:$PORT` via the Procfile.

## Brand
Hornless Stag: warm paper `#FFF1E5`, ink `#33302E`, claret `#990F3D`, oxford `#0F5499`,
teal `#0D7680`, hairline `#CCC1B7`. Georgia headlines, system sans UI, tabular figures. Restrained.

## Format (fixed)
- Double draw only: 48 nations split Section A (seeded 24) / Section B (24); each entrant gets one
  from each. No single-team mode.
- Max 24 entrants (48 teams). Pool exhaustion auto-closes entry; admin can also open/close.
- Entry fee **£25**. Pot = entrants × £25.
- Prizes: winner 17/24 of pot, runner-up the rest → **£425 / £175** at a full house of 24.
  `prize_split()` rounds the winner to the nearest £5; shown live on the leaderboard.

## Entry
- Collect **name + email + join code**. The name is what shows on the leaderboard (no separate handle).
- Email is unique (lowercased) — one entry per email. Name is unique too (friendly nudge to add an
  initial on clash). Email is never shown publicly; admin sees it.
- On submit: validate, draw one random unassigned team from each section, save, then play a
  reel-spin reveal landing on the two nations.

## Scoring (in `settings`, editable in admin)
group win 3, draw 1; goal (any stage) 1; clean sheet (any stage) 2; knockout advance bonus replaces
the win points: R32 2, R16 3, QF 5, SF 7, Final 10. Champion = won the Final; "Out" = any knockout
loss. Entrant pts = sum of both teams. Tie-break: pts, then goals scored, then earliest entry.

## Pages
- `/` landing: animated hero (nation ticker + rising headline + pulsing CTA), how-it-works, live
  pot/prizes, points table.
- `/join`: form + instant draw reveal. Honours `prefers-reduced-motion`.
- `/leaderboard`: ranked table, leader in claret, **each entrant's two countries** with live points
  and Out/Champions tags, **unpaid flagged**, live pot/prizes. Auto-refreshes via `/api/leaderboard`
  every 45s. "Find me" highlights a row by name. No emails shown.
- `/admin` (password): entrants (with Paid? toggle + delete-releases-teams), open/close entries,
  results entry (knockout outcome toggle for penalties), match log, scoring editor, join-code
  setting, team-list editor, CSV exports.

## Security
`ADMIN_PASSWORD`, `JOIN_CODE`, `SECRET_KEY` from env. Signed sessions; admin pages gated; inputs escaped.

## Files
`app.py` (all logic), `templates/`, `static/style.css`, `static/app.js`, `Procfile`,
`requirements.txt`. Default team seed is placeholder — confirm the real 48 in admin.
