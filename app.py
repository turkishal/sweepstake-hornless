import os, sqlite3, secrets, io, csv, time, random, json
from functools import wraps
from datetime import datetime
from flask import (Flask, g, request, redirect, url_for, render_template,
                   session, abort, Response, jsonify)

# ---- config (env-driven; never hardcode secrets in production) ----
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "changeme")
DB_PATH = os.environ.get("DB_PATH", "sweepstake.db")   # set to /data/sweepstake.db on Railway
FEE = 25                                               # entry fee, pounds
PRIZE_WIN_RATIO = 17 / 24                              # winner's share (~71%); £425/£175 at 24

DEFAULT_A = ["Argentina","France","Spain","England","Brazil","Portugal","Netherlands",
    "Belgium","Germany","Croatia","Morocco","United States","Uruguay","Colombia","Mexico",
    "Switzerland","Japan","Senegal","Denmark","Iran","South Korea","Ecuador","Australia","Serbia"]
DEFAULT_B = ["Canada","Qatar","Saudi Arabia","Egypt","Nigeria","Ghana","Ivory Coast","Cameroon",
    "Tunisia","Algeria","Costa Rica","Panama","Jamaica","Paraguay","Peru","Chile","Poland",
    "Austria","Turkey","Ukraine","Norway","Sweden","New Zealand","Uzbekistan"]
OLD_DEFAULT_SCORING = {"win":3,"draw":1,"goal":1,"cs":2,"R32":4,"R16":6,"QF":9,"SF":13,"Final":20}
DEFAULT_SCORING = {"win":3,"draw":1,"goal":1,"cs":2,"R32":2,"R16":3,"QF":5,"SF":7,"Final":10}
STAGES = ["group","R32","R16","QF","SF","Final"]
STAGE_LABEL = {"group":"Group","R32":"R32","R16":"R16","QF":"QF","SF":"SF","Final":"Final"}

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-" + secrets.token_hex(8))

# ---------- database ----------
def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
    return g.db

@app.teardown_appcontext
def close_db(_=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()

def init_db():
    db = sqlite3.connect(DB_PATH); db.row_factory = sqlite3.Row; cur = db.cursor()
    cur.executescript("""
    CREATE TABLE IF NOT EXISTS entrants(
      id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, email TEXT NOT NULL UNIQUE,
      team_a TEXT, team_b TEXT, paid INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS teams(name TEXT NOT NULL, section TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS matches(
      id INTEGER PRIMARY KEY AUTOINCREMENT, team TEXT NOT NULL, stage TEXT NOT NULL,
      gf INTEGER NOT NULL, ga INTEGER NOT NULL, advanced INTEGER, created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
    """)
    if cur.execute("SELECT COUNT(*) c FROM teams").fetchone()["c"] == 0:
        for t in DEFAULT_A: cur.execute("INSERT INTO teams(name,section) VALUES(?,'A')", (t,))
        for t in DEFAULT_B: cur.execute("INSERT INTO teams(name,section) VALUES(?,'B')", (t,))
    def seed(k, v):
        if cur.execute("SELECT 1 FROM settings WHERE key=?", (k,)).fetchone() is None:
            cur.execute("INSERT INTO settings(key,value) VALUES(?,?)", (k, str(v)))
    for k, v in DEFAULT_SCORING.items(): seed("score_" + k, v)
    for k, old in OLD_DEFAULT_SCORING.items():
        row = cur.execute("SELECT value FROM settings WHERE key=?", ("score_" + k,)).fetchone()
        if row and row["value"] == str(old):
            cur.execute("UPDATE settings SET value=? WHERE key=?", (str(DEFAULT_SCORING[k]), "score_" + k))
    seed("join_code", os.environ.get("JOIN_CODE", "hornlessstag"))
    seed("entries_open", "1")
    db.commit(); db.close()

# ---------- settings / teams ----------
def get_setting(key, default=None):
    row = get_db().execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default

def set_setting(key, value):
    db = get_db()
    db.execute("INSERT INTO settings(key,value) VALUES(?,?) "
               "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, str(value)))
    db.commit()

def get_scoring():
    return {k: int(get_setting("score_" + k, DEFAULT_SCORING[k])) for k in DEFAULT_SCORING}

def get_teams():
    rows = get_db().execute("SELECT name,section FROM teams").fetchall()
    return ([r["name"] for r in rows if r["section"] == "A"],
            [r["name"] for r in rows if r["section"] == "B"])

# ---------- scoring engine ----------
def get_matches():
    return get_db().execute("SELECT * FROM matches ORDER BY id").fetchall()

def match_points(m, sc=None):
    sc = sc or get_scoring()
    pts = m["gf"] * sc["goal"]
    if m["ga"] == 0: pts += sc["cs"]
    if m["stage"] == "group":
        if m["gf"] > m["ga"]: pts += sc["win"]
        elif m["gf"] == m["ga"]: pts += sc["draw"]
    elif m["advanced"]:
        pts += sc.get(m["stage"], 0)
    return pts

def team_points(team, matches, sc):
    return sum(match_points(m, sc) for m in matches if m["team"] == team)

def team_status(team, matches):
    champ = out = False
    for m in matches:
        if m["team"] != team or m["stage"] == "group": continue
        if not m["advanced"]: out = True
        if m["stage"] == "Final" and m["advanced"]: champ = True
    return "champ" if champ else ("out" if out else "in")

def team_goals(team, matches):
    return sum(m["gf"] for m in matches if m["team"] == team)

def prize_split(pot):
    win = round(pot * PRIZE_WIN_RATIO / 5) * 5
    if win > pot: win = pot
    return win, pot - win

def current_stage():
    order = {s: i for i, s in enumerate(STAGES)}
    best = 0
    for m in get_matches():
        best = max(best, order.get(m["stage"], 0))
    return STAGES[best]

def rank_deltas(rows):
    """Annotate rows with movement vs the snapshot taken before the latest result."""
    try:
        last = json.loads(get_setting("last_ranks", "{}"))
    except Exception:
        last = {}
    for i, r in enumerate(rows):
        prev = last.get(r["name"])
        r["delta"] = (prev - (i + 1)) if isinstance(prev, int) else 0
    return rows

def snapshot_ranks():
    set_setting("last_ranks",
                json.dumps({r["name"]: i + 1 for i, r in enumerate(standings())}))

# ---------- entrants / standings / draw ----------
def get_entrants():
    return get_db().execute("SELECT * FROM entrants ORDER BY id").fetchall()

def standings(reveal=True):
    matches, sc, rows = get_matches(), get_scoring(), []
    for e in get_entrants():
        teams, total, goals = [], 0, 0
        for tname in (e["team_a"], e["team_b"]):
            if not tname: continue
            tp = team_points(tname, matches, sc)
            teams.append({"name": tname, "pts": tp, "status": team_status(tname, matches)})
            total += tp; goals += team_goals(tname, matches)
        rows.append({"name": e["name"], "paid": bool(e["paid"]),
                     "teams": teams if reveal else [],
                     "pts": total, "goals": goals, "created": e["created_at"]})
    rows.sort(key=lambda r: (-r["pts"], -r["goals"], r["created"]))
    return rows

def assigned_teams():
    s = set()
    for e in get_entrants():
        if e["team_a"]: s.add(e["team_a"])
        if e["team_b"]: s.add(e["team_b"])
    return s

def availability():
    A, B = get_teams(); used = assigned_teams()
    return len([t for t in A if t not in used]), len([t for t in B if t not in used])

def entries_open():
    a, b = availability()
    return get_setting("entries_open", "1") == "1" and a > 0 and b > 0

def draw_pair():
    A, B = get_teams(); used = assigned_teams()
    availA = [t for t in A if t not in used]
    availB = [t for t in B if t not in used]
    if not availA or not availB: return None
    return random.choice(availA), random.choice(availB)

# ---------- auth ----------
def require_admin(f):
    @wraps(f)
    def w(*a, **k):
        if not session.get("admin"):
            return redirect(url_for("admin_login", next=request.path))
        return f(*a, **k)
    return w

@app.context_processor
def inject_globals():
    n = get_db().execute("SELECT COUNT(*) c FROM entrants").fetchone()["c"]
    pot = n * FEE; win, second = prize_split(pot)
    return dict(FEE=FEE, ENTRIES_OPEN=entries_open(), ENTRANT_COUNT=n, MAX_PLAYERS=24,
                POT=pot, PRIZE_WIN=win, PRIZE_SECOND=second)

# ---------- public routes ----------
@app.route("/")
def index():
    A, B = get_teams()
    return render_template("index.html", scoring=get_scoring(), all_teams=A + B)

@app.route("/join", methods=["GET", "POST"])
def join():
    if request.method == "POST":
        name = (request.form.get("name") or "").strip()
        email = (request.form.get("email") or "").strip().lower()
        code = (request.form.get("join_code") or "").strip()
        errors = []
        if not entries_open(): errors.append("Entries are closed.")
        if code.lower() != get_setting("join_code", "").lower():
            errors.append("That join code isn't right.")
        if not name: errors.append("Add your name.")
        if "@" not in email or "." not in email.split("@")[-1]:
            errors.append("Add a valid email address.")
        db = get_db()
        if not errors:
            if db.execute("SELECT 1 FROM entrants WHERE email=?", (email,)).fetchone():
                errors.append("That email's already entered — find yourself on the leaderboard.")
            if db.execute("SELECT 1 FROM entrants WHERE lower(name)=?", (name.lower(),)).fetchone():
                errors.append("Someone's already entered under that name — add a surname or initial.")
        if errors:
            return render_template("join.html", errors=errors, name=name, email=email)
        pair = draw_pair()
        if not pair:
            return render_template("join.html", errors=["The team pool is full — entries are closed."])
        ta, tb = pair
        db.execute("INSERT INTO entrants(name,email,team_a,team_b,paid,created_at) "
                   "VALUES(?,?,?,?,0,?)", (name, email, ta, tb, datetime.utcnow().isoformat()))
        db.commit()
        A, B = get_teams()
        return render_template("join.html", revealed=True, name=name, team_a=ta, team_b=tb,
                               reel_a=A, reel_b=B)
    return render_template("join.html")

@app.route("/leaderboard")
def leaderboard():
    return render_template("leaderboard.html", rows=rank_deltas(standings()),
                           reveal=True, results_count=len(get_matches()),
                           stage=current_stage(), stages=STAGES, stage_label=STAGE_LABEL)

@app.route("/api/leaderboard")
def api_leaderboard():
    n = get_db().execute("SELECT COUNT(*) c FROM entrants").fetchone()["c"]
    win, second = prize_split(n * FEE)
    return jsonify({"pot": n * FEE, "prize_win": win, "prize_second": second,
                    "reveal": True, "results": len(get_matches()),
                    "stage": current_stage(),
                    "rows": rank_deltas(standings())})

@app.route("/myteams", methods=["POST"])
def myteams():
    email = (request.form.get("email") or "").strip().lower()
    row = get_db().execute("SELECT name,team_a,team_b FROM entrants WHERE email=?",
                           (email,)).fetchone()
    if row:
        return render_template("join.html",
                               mine={"name": row["name"], "team_a": row["team_a"],
                                     "team_b": row["team_b"]})
    return render_template("join.html", mine_error="No entry found for that email.")

# ---------- admin ----------
@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        if request.form.get("password", "") == ADMIN_PASSWORD:
            session["admin"] = True
            return redirect(request.args.get("next") or url_for("admin"))
        time.sleep(1.0)
        return render_template("admin_login.html", error="Wrong password.")
    return render_template("admin_login.html")

@app.route("/admin/logout")
def admin_logout():
    session.pop("admin", None); return redirect(url_for("index"))

@app.route("/admin")
@require_admin
def admin():
    db = get_db()
    A, B = get_teams()
    a_avail, b_avail = availability()
    return render_template("admin.html",
        entrants=db.execute("SELECT * FROM entrants ORDER BY id").fetchall(),
        matches=db.execute("SELECT * FROM matches ORDER BY id DESC").fetchall(),
        teamsA=A, teamsB=B, all_teams=A + B, scoring=get_scoring(),
        stages=STAGES, stage_label=STAGE_LABEL, match_points=match_points,
        join_code=get_setting("join_code", ""),
        entries_open_flag=get_setting("entries_open", "1") == "1",
        a_avail=a_avail, b_avail=b_avail)

@app.route("/admin/entrant/<int:eid>/paid", methods=["POST"])
@require_admin
def admin_paid(eid):
    db = get_db()
    row = db.execute("SELECT paid FROM entrants WHERE id=?", (eid,)).fetchone()
    if row:
        db.execute("UPDATE entrants SET paid=? WHERE id=?", (0 if row["paid"] else 1, eid))
        db.commit()
    return redirect(url_for("admin"))

@app.route("/admin/entrant/<int:eid>/delete", methods=["POST"])
@require_admin
def admin_delete_entrant(eid):
    db = get_db(); db.execute("DELETE FROM entrants WHERE id=?", (eid,)); db.commit()
    return redirect(url_for("admin"))

@app.route("/admin/entries", methods=["POST"])
@require_admin
def admin_entries():
    set_setting("entries_open", "1" if request.form.get("open") == "1" else "0")
    return redirect(url_for("admin"))

@app.route("/admin/match/add", methods=["POST"])
@require_admin
def admin_add_match():
    snapshot_ranks()  # capture standings before this result, for movement arrows
    stage = request.form.get("stage", "group")
    advanced = None
    if stage != "group":
        advanced = 1 if request.form.get("advanced") == "1" else 0
    db = get_db()
    db.execute("INSERT INTO matches(team,stage,gf,ga,advanced,created_at) VALUES(?,?,?,?,?,?)",
               (request.form.get("team"), stage,
                max(0, int(request.form.get("gf") or 0)),
                max(0, int(request.form.get("ga") or 0)),
                advanced, datetime.utcnow().isoformat()))
    db.commit()
    return redirect(url_for("admin"))

@app.route("/admin/match/<int:mid>/delete", methods=["POST"])
@require_admin
def admin_delete_match(mid):
    db = get_db(); db.execute("DELETE FROM matches WHERE id=?", (mid,)); db.commit()
    return redirect(url_for("admin"))

@app.route("/admin/scoring", methods=["POST"])
@require_admin
def admin_scoring():
    for k in DEFAULT_SCORING:
        v = request.form.get("score_" + k)
        if v not in (None, ""): set_setting("score_" + k, int(v))
    return redirect(url_for("admin"))

@app.route("/admin/settings", methods=["POST"])
@require_admin
def admin_settings():
    jc = request.form.get("join_code")
    if jc is not None: set_setting("join_code", jc.strip())
    return redirect(url_for("admin"))

@app.route("/admin/teams", methods=["POST"])
@require_admin
def admin_teams():
    A = [l.strip() for l in (request.form.get("teamsA") or "").splitlines() if l.strip()]
    B = [l.strip() for l in (request.form.get("teamsB") or "").splitlines() if l.strip()]
    db = get_db(); db.execute("DELETE FROM teams")
    for t in A: db.execute("INSERT INTO teams(name,section) VALUES(?,'A')", (t,))
    for t in B: db.execute("INSERT INTO teams(name,section) VALUES(?,'B')", (t,))
    db.commit()
    return redirect(url_for("admin"))

@app.route("/admin/export/<what>.csv")
@require_admin
def admin_export(what):
    out = io.StringIO(); w = csv.writer(out)
    if what == "entrants":
        w.writerow(["name", "email", "team_a", "team_b", "paid", "created_at"])
        for e in get_entrants():
            w.writerow([e["name"], e["email"], e["team_a"], e["team_b"],
                        "yes" if e["paid"] else "no", e["created_at"]])
    elif what == "standings":
        w.writerow(["rank", "name", "paid", "team_a", "team_b", "points", "goals"])
        for i, r in enumerate(standings(), 1):
            tn = [t["name"] for t in r["teams"]] + ["", ""]
            w.writerow([i, r["name"], "yes" if r["paid"] else "no", tn[0], tn[1], r["pts"], r["goals"]])
    else:
        abort(404)
    return Response(out.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename={what}.csv"})

init_db()

if __name__ == "__main__":
    debug = os.environ.get("FLASK_DEBUG", "0") == "1"
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=debug)
