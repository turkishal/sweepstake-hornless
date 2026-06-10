(function () {
  "use strict";
  var reduce = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;

  // ---------- hero kickoff countdown ----------
  var cd = document.getElementById("countdown");
  if (cd) {
    var kickoff = new Date(cd.dataset.kickoff).getTime();
    var val = document.getElementById("cd-val");
    function tick() {
      var ms = kickoff - Date.now();
      if (ms <= 0 || isNaN(ms)) { cd.hidden = true; return; }
      cd.hidden = false;
      var d = Math.floor(ms / 864e5), h = Math.floor(ms % 864e5 / 36e5),
          m = Math.floor(ms % 36e5 / 6e4), s = Math.floor(ms % 6e4 / 1e3);
      val.textContent = d > 0 ? d + "d " + h + "h " + m + "m"
                              : h + "h " + m + "m " + s + "s";
      setTimeout(tick, d > 0 ? 30000 : 1000);
    }
    tick();
  }

  // ---------- draw reveal (join page) ----------
  var reveal = document.getElementById("reveal");
  if (reveal) {
    var faceA = document.getElementById("faceA");
    var faceB = document.getElementById("faceB");
    var teamA = reveal.dataset.teamA, teamB = reveal.dataset.teamB;
    var reelA = safeParse(reveal.dataset.reelA), reelB = safeParse(reveal.dataset.reelB);

    if (reduce) {
      faceA.textContent = teamA; faceA.classList.add("landed");
      faceB.textContent = teamB; faceB.classList.add("landed");
    } else {
      spin(faceA, teamA, reelA, 22, function () {
        spin(faceB, teamB, reelB, 26, function () { confettiBurst(); });
      });
    }
  }
  function spin(el, finalName, list, ticks, done) {
    if (!list || !list.length) list = [finalName];
    var i = 0;
    var iv = setInterval(function () {
      el.textContent = list[Math.floor(Math.random() * list.length)];
      if (++i >= ticks) {
        clearInterval(iv);
        el.textContent = finalName;
        el.classList.add("landed");
        if (done) done();
      }
    }, 70);
  }
  function safeParse(s) { try { return JSON.parse(s); } catch (e) { return []; } }
  function confettiBurst() {
    var colors = ["#990F3D", "#0F5499", "#0D7680", "#F2B705"];
    for (var n = 0; n < 60; n++) {
      var c = document.createElement("div");
      c.className = "confetti";
      c.style.left = Math.random() * 100 + "vw";
      c.style.background = colors[n % colors.length];
      c.style.transform = "rotate(" + Math.random() * 360 + "deg)";
      document.body.appendChild(c);
      animateConfetti(c, 1200 + Math.random() * 1400);
    }
  }
  function animateConfetti(c, dur) {
    var start = performance.now(), drift = (Math.random() - 0.5) * 220;
    function frame(t) {
      var p = (t - start) / dur;
      if (p >= 1) { c.remove(); return; }
      c.style.top = (p * 100) + "vh";
      c.style.marginLeft = (drift * p) + "px";
      c.style.opacity = (1 - p);
      requestAnimationFrame(frame);
    }
    requestAnimationFrame(frame);
  }

  // ---------- leaderboard live refresh + find-me ----------
  var body = document.getElementById("board-body");
  if (body) {
    var findme = document.getElementById("findme");
    if (findme) findme.addEventListener("input", applyHighlight);

    refresh();
    setInterval(refresh, 45000);

    function refresh() {
      fetch("/api/leaderboard").then(function (r) { return r.json(); }).then(function (d) {
        render(d);
        var rc = document.getElementById("results-count");
        if (rc) rc.textContent = d.results;
        if (d.stage) {
          Array.prototype.forEach.call(document.querySelectorAll(".stagepip"), function (p) {
            p.classList.toggle("on", p.dataset.stage === d.stage || p.textContent === stageLabel(d.stage));
          });
        }
        var up = document.getElementById("updated");
        if (up) up.textContent = "Updated " + new Date().toLocaleTimeString();
      }).catch(function () {});
    }
    function render(d) {
      if (!d.rows || !d.rows.length) return;
      var html = "";
      d.rows.forEach(function (r, i) {
        var leader = (i === 0 && r.pts > 0);
        var paidTag = r.paid ? "<span class='tag paid'>Paid</span>"
                             : "<span class='tag unpaid'>Unpaid</span>";
        var prize = (i === 0 && r.pts > 0) ? " <span class='tag prize'>£" + d.prize_win + "</span>"
                  : (i === 1 && r.pts > 0) ? " <span class='tag prize'>£" + d.prize_second + "</span>" : "";
        var teams = (!d.reveal)
          ? "<span class='gp' title='Hidden until entries close'>\u2014</span>"
          : r.teams.map(function (t) {
          var tag = t.status === "champ" ? "<span class='tag champ'>Champions</span>"
                  : t.status === "out" ? "<span class='tag out'>Out</span>" : "";
          return esc(t.name) + " <span class='gp'>(" + t.pts + ")</span>" + tag;
        }).join("<br>");
        var mv = r.delta > 0 ? "<span class='mv up'>\u25B2" + r.delta + "</span>"
               : r.delta < 0 ? "<span class='mv dn'>\u25BC" + (-r.delta) + "</span>" : "";
        html += "<tr class='" + (leader ? "leader" : "") + "' data-name='" + esc(r.name.toLowerCase()) + "'>" +
          "<td class='pos'>" + (i + 1) + mv + "</td>" +
          "<td><b>" + esc(r.name) + "</b> " + paidTag + prize + "</td>" +
          "<td class='teamline'>" + teams + "</td>" +
          "<td class='num pts'>" + r.pts + "</td></tr>";
      });
      body.innerHTML = html;
      applyHighlight();
    }
    function applyHighlight() {
      var q = findme ? findme.value.trim().toLowerCase() : "";
      Array.prototype.forEach.call(body.querySelectorAll("tr"), function (tr) {
        var n = tr.getAttribute("data-name") || "";
        tr.classList.toggle("mehighlight", q.length > 0 && n.indexOf(q) !== -1);
      });
    }
    function stageLabel(s) {
      return { group: "Group", R32: "R32", R16: "R16", QF: "QF", SF: "SF", Final: "Final" }[s] || s;
    }
    function esc(s) {
      return String(s).replace(/[&<>"]/g, function (c) {
        return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
      });
    }
  }

  // ---------- admin: show knockout outcome only for knockout stages ----------
  var stage = document.getElementById("stage");
  if (stage) {
    var advWrap = document.getElementById("adv-wrap");
    var gf = document.getElementById("gf"), ga = document.getElementById("ga");
    var adv = document.getElementById("advanced");
    function sync() {
      var ko = stage.value !== "group";
      advWrap.style.display = ko ? "block" : "none";
      if (ko && adv) {
        var a = +gf.value || 0, b = +ga.value || 0;
        if (a > b) adv.value = "1"; else if (b > a) adv.value = "0";
      }
    }
    stage.addEventListener("change", sync);
    gf.addEventListener("input", sync);
    ga.addEventListener("input", sync);
    sync();
  }
})();
