# Hornless Stag Sweepstake — World Cup 2026

A small Flask web app for a workplace World Cup sweepstake. Public live leaderboard,
self-service entry with an instant two-team draw (one nation from each ranked section),
and an admin area for results entry. £25 a head.

## Run locally
```bash
python3 -m venv .venv && source .venv/bin/activate     # optional
pip install -r requirements.txt
export ADMIN_PASSWORD=pick-something
export JOIN_CODE=hornless2026
export SECRET_KEY=$(python3 -c "import secrets;print(secrets.token_hex(16))")
python app.py
```
Visit http://localhost:5000 — entry at `/join`, standings at `/leaderboard`, organiser at `/admin`.
A local `sweepstake.db` file is created automatically.

## Environment variables
| Var | Purpose | Notes |
|-----|---------|-------|
| `ADMIN_PASSWORD` | Organiser login | Set a real one. |
| `JOIN_CODE` | Code entrants type to join | Also editable in admin. Keeps the public URL private. |
| `SECRET_KEY` | Session signing | Long random string. |
| `DB_PATH` | SQLite location | **On Railway set to `/data/sweepstake.db`** (see below). |

## Deploy on Railway
1. Push this repo to GitHub.
2. railway.com → **New Project → Deploy from GitHub repo** → pick it. Railway auto-detects
   Python via `requirements.txt` and runs the `Procfile`.
3. **Add a Volume** (service → Variables/Settings → Volumes) mounted at **`/data`**, then set
   `DB_PATH=/data/sweepstake.db`. Without this the database is wiped on every redeploy.
4. Set the other env vars: `ADMIN_PASSWORD`, `JOIN_CODE`, `SECRET_KEY`.
5. Settings → Networking → **Generate Domain** for a public URL (or attach a custom domain).
6. Share the URL + join code with the desk.

Cost: Railway has no permanent free tier — a one-time $5 trial credit (30 days), then the
Hobby plan at $5/month, which comfortably covers an app this size.

## Notes
- Pre-seeded team list is **placeholder** — confirm the real 48 in Admin → Teams before kickoff.
- Payment isn't taken on-site; the admin **Paid?** toggle tracks it and the leaderboard flags unpaid.
- See `CLAUDE.md` for the full spec.
