{
const D = window.TD_DATA;
const $ = (id) => document.getElementById(id);
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const pct = (p, d = 0) => (p * 100).toFixed(d) + "%";
const num = (v, d = 1) => v == null ? "–" : Number(v).toFixed(d);
// American odds <-> probability
const fair = (p) => p >= 0.5 ? "-" + Math.round(100 * p / (1 - p)) : "+" + Math.round(100 * (1 - p) / p);
const implied = (o) => o > 0 ? 100 / (o + 100) : -o / (-o + 100);
const decimal = (o) => o > 0 ? 1 + o / 100 : 1 + 100 / -o;
const parseOdds = (s) => { const v = parseFloat(String(s || "").replace(/[^\d+\-.]/g, "")); return Number.isFinite(v) && Math.abs(v) >= 100 ? v : null; };
const fmtOdds = (o) => (o > 0 ? "+" : "") + Math.round(o);
const ord = (n) => n + (["th", "st", "nd", "rd"][(n % 100 - 20) % 10] || ["th", "st", "nd", "rd"][n % 100] || "th");
const store = {
  get(k, d) { try { return JSON.parse(localStorage.getItem("tdps-" + k)) ?? d; } catch (e) { return d; } },
  set(k, v) { try { localStorage.setItem("tdps-" + k, JSON.stringify(v)); } catch (e) {} },
};
const P = D.players;
const name = (id) => P[id]?.name || id;
const team = (t) => D.teamNames[t] || t;
const gamesById = Object.fromEntries(D.games.map((g) => [g.id, g]));
const byWeek = {};
D.preds.forEach((r) => { (byWeek[r.w] = byWeek[r.w] || []).push(r); });
const weekInfo = Object.fromEntries(D.weeks.map((w) => [w.week, w]));
const lastPlayed = Math.max(0, ...D.weeks.filter((w) => w.status === "played").map((w) => w.week));
const resultsWeek = Math.max(0, ...D.weeks.filter((w) => w.status === "played" || w.partial).map((w) => w.week));
const state = { week: D.nextWeek || lastPlayed, pos: "ALL", game: "", edgeOnly: false, mktOnly: false, top: false, two: false, odds: {}, slip: [], slipOdds: "", book: store.get("book", "FanDuel") };
// Top plays: bets you'd actually make. A real chance (25%+; 20%+ until 2026-12-15), a FanDuel price at least 2 points under the model's chance,
// and no red flags: not on the injury report, not just back from an absence, and the other books don't sit far below the model
// (a 10+ point gap usually means news the model hasn't seen). Ranked by edge.
const TOP = { minChance: 0.25, minEdge: 0.02, maxModelOverMarket: 0.10 };
function topFlag(r) {
  const o = priceOf(r);
  if (o == null) return `no ${state.book} price`;
  if (r.p < TOP.minChance) return "under 25%";
  if (r.inj) return "on the injury report";
  if (r.ret) return "returning from absence";
  if (r.mk && r.mk.mkt != null && r.p - r.mk.mkt > TOP.maxModelOverMarket) return "books far below the model";
  if (r.p - implied(o) < TOP.minEdge) return "no edge";
  return null;
}
// Top plays rank by edge at the best price on offer, capped at 5 pts: 5-10 pt edges went 0-7, so the biggest
// disagreements (often news the model hasn't seen) shouldn't lead the list
const bestOdds = (r) => state.odds[r.id] != null ? priceOf(r) : Math.max(priceOf(r), r.mk?.best?.[0] ?? -1e9);
const rankScore = (r) => { const q = implied(bestOdds(r)); return Math.min(r.p - q, 0.05) / (1 - q); };
// By game: up to 4 best plays in one game, by the Top plays rules. Real Top plays come first; the rest are the closest misses
// (25%+ without the edge, then under 25%). Red flags stay out. These fillers are never logged to the Top plays record.
const GAME_PLAYS = 4;
function gamePlays(gid) {
  const tier = { "no edge": 1, "under 25%": 2 };
  const rows = (byWeek[state.week] || []).filter((r) => r.g === gid);
  const priced = rows.some((r) => priceOf(r) != null);
  if (!priced) return { priced, plays: rows.filter((r) => !r.inj && !r.ret).sort((a, b) => b.p - a.p).slice(0, GAME_PLAYS).map((r) => ({ r, flag: "no price" })) };
  // topFlag stops at the first miss, so an under-25% player still needs the red flags checked
  const red = (r) => r.inj || r.ret || (r.mk && r.mk.mkt != null && r.p - r.mk.mkt > TOP.maxModelOverMarket);
  const all = rows.filter((r) => priceOf(r) != null && !red(r)).map((r) => ({ r, flag: topFlag(r) }));
  const t = (x) => x.flag ? tier[x.flag] : 0;
  // under-25% fillers go by chance to score, so a longshot with a small gap doesn't jump a real scorer
  all.sort((a, b) => t(a) - t(b) || (t(a) === 2 ? b.r.p - a.r.p : rankScore(b.r) - rankScore(a.r)));
  // always 3; the 4th only if its price isn't badly short (5+ points worse than fair)
  return { priced, plays: all.slice(0, GAME_PLAYS).filter((x, i) => i < 3 || x.r.p - implied(priceOf(x.r)) > -0.05) };
}
function gamePlaysHTML(gid) {
  const { priced, plays } = gamePlays(gid);
  if (!plays.length) return "";
  const real = plays.filter((x) => !x.flag).length;
  const note = !priced ? `No ${esc(state.book)} prices yet, so these are the likeliest healthy scorers.` : real === plays.length ? "" :
    `${real ? "The others miss" : "None clears"} the Top plays bar (25%+ chance, 2+ points of edge)${real ? "" : "; these come closest"}. Not logged in the record.`;
  return `<div class="gplays"><h4>Top plays this game</h4>${plays.map(({ r, flag }) => { const o = priceOf(r), e = o == null ? null : (r.p - implied(o)) * 100;
    return `<div class="gplay" data-open="${esc(r.id)}"><span class="who"><b>${esc(name(r.id))}${flag || !priced ? "" : '<span class="boost">Top play</span>'}</b><small>${esc(P[r.id]?.pos)} ${esc(r.t)} · fair ${fair(r.p)}${flag === "under 25%" ? " · under 25%" : ""}</small></span><span class="num">${pct(r.p)}</span><span class="num">${o == null ? "–" : fmtOdds(o)}</span><span class="num ${e > 0 ? "pos-edge" : "neg-edge"}">${e == null ? "–" : (e > 0 ? "+" : "") + e.toFixed(1)}</span></div>`; }).join("").replace(/^/, `<div class="gplay ghead"><span></span><span class="num">Chance</span><span class="num">${esc(state.book)}</span><span class="num">Edge</span></div>`)}${note ? `<p class="note">${note}</p>` : ""}</div>`;
}
const isPlayed = () => weekInfo[state.week]?.status === "played";
function loadWeek() {
  Object.keys(simCache).forEach((k) => delete simCache[k]);
  state.odds = store.get(oddsKey(), {});
  const ids = new Set((byWeek[state.week] || []).map((r) => r.id));
  state.slip = store.get(`slip-${D.season}-${state.week}`, []).filter((id) => ids.has(id));
  state.slipOdds = ""; state.game = "";
}
const saveOdds = () => store.set(oddsKey(), state.odds);
const saveSlip = () => store.set(`slip-${D.season}-${state.week}`, state.slip);
const rowFor = (id) => (byWeek[state.week] || []).find((r) => r.id === id);
const kickoff = (g) => {
  const d = new Date(g.day + "T12:00:00");
  const day = d.toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" });
  if (!g.time) return day;
  let [h, m] = g.time.split(":").map(Number);
  const ap = h >= 12 ? "PM" : "AM"; h = h % 12 || 12;
  return `${day}, ${h}:${String(m).padStart(2, "0")} ${ap} ET`;
};
// weather: the condition that matters most for a game ("snow", "rain", "wind") and a short description
const wxCond = (w) => !w ? null : w[1] > 0 ? "snow" : w[0] > 0 ? "rain" : w[2] >= 15 ? "wind" : null;
const wxText = (g) => { const w = g.wx; if (!w) return ""; const bits = [];
  if (w.text) bits.push(w.text); else if (w.snow > 0) bits.push("Snow"); else if (w.rain > 0) bits.push("Rain");
  if (w.chance != null && w.chance > 0.2 && g.awayScore == null) bits.push(Math.round(w.chance * 100) + "% precip");
  if (w.wind != null) bits.push(Math.round(w.wind) + " mph wind"); if (w.temp != null) bits.push(Math.round(w.temp) + "°");
  return bits.join(", "); };
const injury = (r) => !r.inj ? "" : r.inj === "May return" ? `<span class="inj" title="Injured now; may be back by this week">IR?</span>` : `<span class="inj" title="${esc(r.inj)} on the injury report">${esc(r.inj[0])}</span>`;
const bar = (p, cut = 22) => { const w = Math.max(2, Math.min(100, p * 100 / 0.75)); const out = w < cut; return `<div class="bar"><i style="width:${w}%"></i><em class="${out ? "out" : ""}" style="${out ? `left:calc(${w}% + 6px)` : ""}">${pct(p)}</em></div>`; };
const result = (r) => r.td == null ? `<span class="sub">To play</span>` : r.td > 0 ? `<span class="hit">${r.td > 1 ? r.td + " TD" : "TD"}</span>` : `<span class="miss">No</span>`;
// grade: the model's chance, on the scale an anytime TD bettor thinks in
const GRADES = [[0.55, "A+", "a"], [0.45, "A", "a"], [0.38, "B+", "b"], [0.30, "B", "b"], [0.24, "C+", "c"], [0.18, "C", "c"], [0.12, "D", "d"], [0, "F", "f"]];
const gradeOf = (p) => GRADES.find(([t]) => p >= t);
// FanDuel price for a row: one you typed wins, otherwise the live price pulled from FanDuel (via The Odds API)
const bookPrice = (r) => !r ? null : state.book === "FanDuel" ? r.fd ?? null : r.mk?.books?.find(([b]) => b === state.book)?.[1] ?? null;
const priceOf = (r) => parseOdds(state.odds[r.id]) ?? bookPrice(r);
const isLive = (r) => state.odds[r.id] == null && bookPrice(r) != null;
const oddsKey = () => `odds-${D.season}-${state.week}${state.book === "FanDuel" ? "" : "-" + state.book}`;
// market read from every US book: is FanDuel longer than the rest (value), and which way prices have moved since first seen
const fdVsMkt = (r) => r.mk && r.mk.fd != null && r.mk.mkt != null && r.mk.n >= 3 ? r.mk.mkt - implied(r.mk.fd) : null;
const moveOf = (r) => { if (!r.mk || !r.mk.open) return null; const [fd0, m0] = r.mk.open;
  const now = r.mk.mkt ?? (r.mk.fd != null ? implied(r.mk.fd) : null), then = m0 ?? (fd0 != null ? implied(fd0) : null);
  return now == null || then == null ? null : now - then; };
function marketTags(r) {
  const gap = state.book === "FanDuel" ? fdVsMkt(r) : null, mv = moveOf(r), out = [];
  if (gap != null && gap >= 0.02) out.push(`<span class="boost" title="FanDuel's price is longer than the other books' median">FD beats market</span>`);
  if (mv != null && Math.abs(mv) >= 0.03) out.push(`<span class="${mv > 0 ? "steam" : "drift"}" title="Market chance ${mv > 0 ? "up" : "down"} ${Math.abs(mv * 100).toFixed(0)} pts since first seen">${mv > 0 ? "▲ money in" : "▼ drifting"}</span>`);
  return out.join("");
}
// Shop: the best price across every book and the edge at that price (audit Dec 2026)
const shopLine = (r) => { const b = r.mk?.best; if (!b) return ""; const e = r.p - implied(b[0]);
  return ` · <span class="${e > 0 ? "pos-edge" : ""}" title="Best price across ${r.mk.n || 1} books">Shop ${fmtOdds(b[0])} at ${esc(b[1])} · ${e > 0 ? "+" : ""}${(e * 100).toFixed(1)} edge</span>`; };
// stake from the bankroll box: quarter Kelly at your price, capped at 2% of bankroll
const bankroll = () => +store.get("bankroll", 0) || 0;
const stakeOf = (r) => { const o = priceOf(r), bk = bankroll(); if (o == null || !bk) return null; const b = decimal(o) - 1;
  const f = (r.p * (b + 1) - 1) / b; return f > 0 ? Math.max(1, Math.round(bk * Math.min(f / 4, 0.02))) : null; };
// one line of why: the two biggest positive drivers, in a few words
function whyLine(r) {
  const d = r.d || {}, pos = P[r.id]?.pos || "";
  const words = { usage: () => `${share(r.red)} of red-zone touches`, vegas: () => r.imp != null ? `team total ${r.imp.toFixed(1)}` : null,
    defense: () => r.oppTD != null ? `${esc(r.o)} allow ${num(r.oppTD, 1)} TD/g to ${pos}s` : null, offense: () => r.teamRz != null ? `${share(r.teamRz)} red-zone TD rate` : null,
    teammates: () => `teammate out (+${share(r.vac || 0)} of ${pos} chances)`, recentTDs: () => "recent TD form",
    weather: () => wxCond(r.wx), conditions: () => r.h ? "home game" : null, role: () => `${pos}s convert this usage well` };
  const top = Object.entries(d).filter(([k, v]) => v > 0.03 && words[k]).sort((a, b) => b[1] - a[1]).slice(0, 2).map(([k]) => words[k]()).filter(Boolean);
  return top.length ? `<span class="whyl">Why: ${top.join(", ")}</span>` : "";
}
function edgeCell(r) {
  const o = priceOf(r);
  if (o == null) return `<span class="num neg-edge">–</span>`;
  const e = r.p - implied(o);
  return `<span class="num edge ${e > 0 ? "pos-edge" : "neg-edge"}" title="Expected return per $1: ${(r.p * decimal(o) - 1).toFixed(2)}">${e > 0 ? "+" : ""}${(e * 100).toFixed(1)}</span>`;
}
function renderWeekOptions() {
  $("weekFilter").innerHTML = D.weeks.map((w) => `<option value="${w.week}" ${w.week === state.week ? "selected" : ""}>${w.week}${w.status === "next" ? " (next)" : w.status === "future" ? " (early look)" : ""}</option>`).join("");
  $("gameFilter").innerHTML = `<option value="">All games</option>` + D.games.filter((g) => g.week === state.week).map((g) => `<option value="${esc(g.id)}">${esc(g.away)} @ ${esc(g.home)}</option>`).join("");
}
function banner() {
  const w = weekInfo[state.week];
  const gs = D.games.filter((g) => g.week === state.week);
  if (!w) return "";
  if (w.status === "played") return `<p class="banner">Week ${state.week} is final. Chances are what the model said before kickoff, from a model trained only on games before that week. Its top 10 picks went ${w.topHits} for 10 (it expected ${(w.topPredicted * 10).toFixed(1)}).</p>`;
  if (w.status === "future") return `<p class="banner">Early look. Usage is as of the last game played${gs.some((g) => g.estimated) ? ", there is no Vegas line yet so team totals are estimated from this season's lines," : ""} and injuries aren't known yet. These will move.</p>`;
  return "";
}
function renderBoard() {
  const played = isPlayed();
  $("boardTitle").textContent = `Week ${state.week} touchdown board`;
  $("boardLede").textContent = played ? "What the model said before each game and who scored. Click a player for his full report." :
    "The model's chance each player scores a rushing, receiving or return touchdown. Click a player for his report and grade, type your sportsbook's anytime TD price to see the edge, and tap + to build a slip.";
  $("filters").querySelector("#edgeOnly").hidden = played;
  $("topPlays").hidden = played;
  $("topPlays").setAttribute("aria-pressed", state.top && !played);
  $("mktOnly").hidden = played || !(D.odds && D.odds.books > 1) || state.book !== "FanDuel";
  $("edgeOnly").textContent = D.odds && D.odds.matched ? "Best edges" : `Has ${state.book} price`;
  $("slip").hidden = played;
  document.querySelector("#view-board .layout").style.gridTemplateColumns = played ? "minmax(0,1fr)" : "";
  // search: any word matches a player's name, his team or opponent (abbreviation or nickname); several words narrow it
  const terms = (state.q || "").toLowerCase().split(/\s+/).filter(Boolean);
  const hay = (r) => `${P[r.id]?.name || ""} ${P[r.id]?.pos || ""} ${r.t} ${r.o} ${team(r.t)} ${team(r.o)}`.toLowerCase();
  let list = (byWeek[state.week] || []).filter((r) => (state.pos === "ALL" || P[r.id]?.pos === state.pos) && (!state.game || r.g === state.game) && terms.every((t) => hay(r).includes(t)));
  // ranked by Kelly score: edge / (1 - FanDuel's implied chance), so the same edge counts for more on a likelier scorer
  const kelly = (r) => { const q = implied(priceOf(r)); return (r.p - q) / (1 - q); };
  if (state.top && !played) list = list.filter((r) => !topFlag(r)).sort((a, b) => rankScore(b) - rankScore(a));
  if (state.mktOnly && !played) list = list.filter((r) => (fdVsMkt(r) ?? -1) >= 0.02).sort((a, b) => fdVsMkt(b) - fdVsMkt(a));
  if (state.edgeOnly && !played) list = list.filter((r) => priceOf(r) != null).sort((a, b) => (b.p - implied(priceOf(b))) - (a.p - implied(priceOf(a))));
  const twoP = (r) => simGame(r.g)?.players?.[r.id]?.two ?? 0;
  const edgeTxt = (p, o) => { const e = p - implied(o); return `<span class="${e > 0 ? "pos-edge" : ""}">${e > 0 ? "+" : ""}${(e * 100).toFixed(1)}</span>`; };
  const specials = (r) => { const sp = simGame(r.g)?.players?.[r.id]; if (!sp) return "";
    const two = `<b>2+ TD ${pct(sp.two, 1)} (${fair(sp.two)})</b>${r.mk?.fd2 != null ? ` FD ${fmtOdds(r.mk.fd2)} ${edgeTxt(sp.two, r.mk.fd2)}` : ""}${r.mk?.best2 && r.mk.best2[0] !== r.mk.fd2 ? ` · best ${fmtOdds(r.mk.best2[0])} ${esc(r.mk.best2[1])} ${edgeTxt(sp.two, r.mk.best2[0])}` : ""}`;
    const fst = `<b>1st TD ${pct(sp.first, 1)} (${fair(sp.first)})</b>${r.mk?.fd1 != null ? ` FD ${fmtOdds(r.mk.fd1)} ${edgeTxt(sp.first, r.mk.fd1)}` : ""}`;
    return `${two} · ${fst} · `; };
  if (state.two) list = list.slice().sort((a, b) => twoP(b) - twoP(a));
  list = list.slice(0, state.two ? 40 : 150);
  const head = `<div class="row head"><span></span><span>Player</span><span class="barcell">Chance to score</span><span class="num fair">Fair</span>${played ? `<span></span><span class="num">Result</span>` : `<span class="num">${esc(state.book)}</span><span class="num">Edge</span>`}</div>`;
  const rows = list.map((r) => {
    const p = P[r.id] || {}, inSlip = state.slip.includes(r.id);
    return `<div class="row" data-open="${esc(r.id)}">
      <span class="rank">${played ? `<span class="grade-chip">${gradeOf(r.p)[1]}</span>` : `<button class="add" aria-pressed="${inSlip}" aria-label="Add ${esc(p.name)} to slip" data-add="${esc(r.id)}">${inSlip ? "✓" : "+"}</button>`}</span>
      <span class="who"><b>${esc(p.name)}${injury(r)}${r.ret ? '<span class="inj" title="Returning from absence">RET</span>' : ""}${r.vac > 0.04 ? '<span class="boost" title="A teammate at his position is out">▲ teammate out</span>' : ""}${wxCond(r.wx) ? `<span class="wxb">${wxCond(r.wx)}</span>` : ""}${played ? "" : marketTags(r)}</b><small><span class="pos">${esc(p.pos)}</span>${state.two ? specials(r) : ""}${hitText(r.id, state.week)}${esc(r.t)} ${r.h ? "vs" : "@"} ${esc(r.o)} · ${r.stds | 0} TD in ${r.sg | 0} gms${!played && r.mk && r.mk.mkt != null ? ` · market ${fair(r.mk.mkt)}` : ""}${!played ? shopLine(r) : ""}${!played && stakeOf(r) ? ` · <b title="Quarter Kelly at your price, capped at 2% of bankroll">Stake $${stakeOf(r)}</b>` : ""}${!played ? whyLine(r) : ""}</small></span>
      <span class="barcell">${bar(r.p)}</span>
      <span class="num fair">${fair(r.p)}</span>
      ${played ? `<span></span><span class="res">${result(r)}</span>` :
        `<span class="odds"><input type="text" placeholder="+150" aria-label="${esc(state.book)} odds for ${esc(p.name)}" data-odds="${esc(r.id)}" value="${esc(state.odds[r.id] || (bookPrice(r) != null ? fmtOdds(bookPrice(r)) : ""))}" class="${isLive(r) ? "live" : ""}" title="${isLive(r) ? `Live ${esc(state.book)} price` : "Your price"}"></span>${edgeCell(r)}`}
    </div>`;
  }).join("");
  $("board").innerHTML = head + (rows || `<div class="empty">${state.q ? "No players match that search this week. Try a last name or team, or switch the week." : state.top ? "No plays clear the bar right now: a 25%+ chance, at least 2 points of edge over FanDuel and no red flags. Check back after the next price refresh, or turn off Top plays to see everyone." : state.edgeOnly ? "Type a FanDuel price next to a player to see him here." : "No players match."}</div>`);
  const od = D.odds;
  const topNote = state.top && !played ? `<p class="banner"><b>Top plays:</b> players with a 25%+ chance where the model beats ${esc(state.book)}'s price by 2+ points, ranked by edge at the best price across books (capped at 5 pts, since the biggest gaps are usually news the model hasn't seen), weighted so a likelier scorer ranks above a longshot with the same edge. Left out: anyone on the injury report, just back from an absence, or priced far lower by the other books than by the model (usually news the model hasn't caught).</p><p class="banner"><label>Bankroll $<input id="bankroll" inputmode="decimal" style="width:90px" value="${bankroll() || ""}" placeholder="1000"></label> <span class="sub">Stakes shown are quarter Kelly at your price, capped at 2% of bankroll.</span></p>` : "";
  const priced = (byWeek[state.week] || []).filter((r) => bookPrice(r) != null).length;
  const oddsNote = !played && od && od.fetched && !priced ? `<p class="banner">${esc(state.book)} prices for this week aren't posted yet; the next refresh pulls them. Type any price next to a player to see the edge now.</p>` :
    !played && od && od.fetched ? `<p class="banner">${esc(state.book)} prices (green) pulled ${esc(new Date(od.fetched).toLocaleString("en-US", { weekday: "short", hour: "numeric", minute: "2-digit" }))} for ${priced} players. Type over any price to use your own; clear it to go back to ${esc(state.book)}'s.</p>` : "";
  $("boardBanner").innerHTML = banner() + topNote + oddsNote;
}
// ---------- game simulator (5,000 games, settings fitted on 2016-25 in simulate.py) ----------
// a shared game factor (shootouts lift both offenses), each team's touchdown count (tighter than Poisson: limited drives),
// then each touchdown handed to a player by his model expected TDs after a per-game shake-up within his position group.
// Each player's weight is nudged twice so his simulated anytime chance equals the model's.
const SIMS = 5000;
const simCache = {};
const GROUP = { RB: 0, WR: 1, TE: 1, QB: 2 };
function rng(seed) { let a = seed >>> 0; return () => { a = (a + 0x6D2B79F5) >>> 0; let t = Math.imul(a ^ (a >>> 15), 1 | a); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; }
function normal(r) { let u = 0; while (u === 0) u = r(); return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * r()); }
function simRun(teams, S, seed) {
  const r = rng(seed), n = teams.reduce((a, t) => a + t.lam.length, 0);
  const tds = new Uint8Array(SIMS * n), first = new Int16Array(SIMS).fill(-1), teamN = [new Uint8Array(SIMS), new Uint8Array(SIMS)];
  for (let s = 0; s < SIMS; s++) {
    const g = Math.exp(normal(r) * S.gameSD - S.gameSD * S.gameSD / 2);
    let off = 0, firstPick = [-1, -1];
    for (let ti = 0; ti < 2; ti++) {
      const { lam, grp } = teams[ti], L = lam.reduce((a, b) => a + b, 0), mu = Math.max(L * g, 1e-6);
      const phi = Math.min(Math.max(S.a + S.b * L, 0.2), 1), trials = Math.max(Math.ceil(mu / Math.max(1 - phi, 0.05)), 1), pr = Math.min(mu / trials, 1);
      let N = 0; for (let k = 0; k < trials; k++) if (r() < pr) N++;
      teamN[ti][s] = N;
      if (N) {
        const w = lam.map((l, i) => { const sd = grp[i] === 0 ? (S.rbSD ?? S.playerSD) : S.playerSD; return l * Math.exp(normal(r) * sd - sd * sd / 2); });
        const groupTot = {}, groupW = {};
        lam.forEach((l, i) => { groupTot[grp[i]] = (groupTot[grp[i]] || 0) + l; groupW[grp[i]] = (groupW[grp[i]] || 0) + w[i]; });
        const ww = w.map((x, i) => x * groupTot[grp[i]] / Math.max(groupW[grp[i]], 1e-9)), tot = ww.reduce((a, b) => a + b, 0);
        for (let k = 0; k < N; k++) {
          let u = r() * tot, i = 0; while (i < ww.length - 1 && (u -= ww[i]) > 0) i++;
          tds[s * n + off + i]++;
          if (k === 0) firstPick[ti] = off + i;
        }
      }
      off += lam.length;
    }
    const na = teamN[0][s], nb = teamN[1][s];
    if (na + nb) first[s] = r() * (na + nb) < na ? firstPick[0] : firstPick[1];
  }
  return { tds, first, teamN, n };
}
function simGame(gid) {
  if (simCache[gid]) return simCache[gid];
  const S = D.sim; if (!S) return null;
  const g = gamesById[gid]; const rows = (byWeek[state.week] || []).filter((r) => r.g === gid);
  const teams = [g.away, g.home].map((t) => { const rs = rows.filter((r) => r.t === t); return { team: t, rows: rs, lam: rs.map((r) => r.x ?? -Math.log(1 - r.p)), grp: rs.map((r) => GROUP[P[r.id]?.pos] ?? 1) }; });
  if (!teams[0].rows.length || !teams[1].rows.length) return null;
  const target = teams.flatMap((t) => t.rows.map((r) => r.p));
  let res;
  for (let it = 0; it < 3; it++) {
    res = simRun(teams, S, 12345);
    if (it === 2) break;
    let j = 0;
    teams.forEach((t) => { t.lam = t.lam.map((l) => { let hit = 0; for (let s = 0; s < SIMS; s++) if (res.tds[s * res.n + j]) hit++; const sp = Math.min(Math.max(hit / SIMS, 1e-4), 0.999); const f = Math.log(1 - target[j]) / Math.log(1 - sp); j++; return l * Math.min(Math.max(f, 0.5), 2); }); });
  }
  const index = {}, out = { teams, res, index, players: {} };
  let j = 0;
  teams.forEach((t) => t.rows.forEach((r) => {
    let a = 0, fst = 0, two = 0;
    for (let s = 0; s < SIMS; s++) { if (res.tds[s * res.n + j]) a++; if (res.tds[s * res.n + j] > 1) two++; if (res.first[s] === j) fst++; }
    index[r.id] = j; out.players[r.id] = { any: a / SIMS, first: fst / SIMS, two: two / SIMS }; j++;
  }));
  out.dist = res.teamN.map((arr) => { const d = [0, 0, 0, 0, 0, 0]; arr.forEach((v) => d[Math.min(v, 5)]++); return d.map((c) => c / SIMS); });
  out.noTD = res.first.reduce((a, v) => a + (v === -1 ? 1 : 0), 0) / SIMS;
  return (simCache[gid] = out);
}
// chance every leg in one game scores, straight from the simulated games, times the measured correction for pairs the
// simulator still under- or over-links (e.g. a TE and WR on the same team)
function simJoint(gid, legs) {
  const sim = simGame(gid); if (!sim) return null;
  const idx = legs.map((r) => sim.index[r.id]); if (idx.some((i) => i == null)) return null;
  let hit = 0; for (let s = 0; s < SIMS; s++) if (idx.every((i) => sim.res.tds[s * sim.res.n + i])) hit++;
  let corr = 1; const PCx = D.sim.pairCorrection || {};
  for (let i = 0; i < legs.length; i++) for (let k = i + 1; k < legs.length; k++) {
    const key = `${legs[i].t === legs[k].t ? "same" : "opp"} ${[P[legs[i].id]?.pos, P[legs[k].id]?.pos].sort().join("-")}`;
    corr *= PCx[key] ?? 1;
  }
  return Math.min(hit / SIMS * corr, Math.min(...legs.map((r) => r.p)));
}
function renderSlip() {
  const legs = state.slip.map(rowFor).filter(Boolean);
  if (!legs.length) {
    $("slip").innerHTML = `<h3>My slip</h3><p class="note" style="margin-top:0">Tap + next to players to build an anytime TD parlay. The model's combined chance and fair price show here.</p>`;
    return;
  }
  // same-game legs: adjust by how often those two kinds of players actually score together (from the backtest)
  const PC = D.report.pairCorrelation || {};
  let corr = 1;
  for (let i = 0; i < legs.length; i++) for (let j = i + 1; j < legs.length; j++) {
    const a = legs[i], b = legs[j];
    if (a.g !== b.g) continue;
    const table = PC[a.t === b.t ? "same" : "opp"] || {};
    const pair = [P[a.id]?.pos, P[b.id]?.pos].sort().join("-");
    corr *= table[pair] ?? table.all ?? 1;
  }
  let combined = Math.min(legs.reduce((a, r) => a * r.p, 1) * corr, Math.min(...legs.map((r) => r.p)));
  // with the simulator: each game's legs together from 5,000 simulated games, different games multiplied
  let simmed = false;
  if (D.sim) {
    const byGame = {}; legs.forEach((r) => (byGame[r.g] = byGame[r.g] || []).push(r));
    const parts = Object.entries(byGame).map(([gid, ls]) => ls.length > 1 ? simJoint(gid, ls) : ls[0].p);
    if (parts.every((x) => x != null)) { const naive = legs.reduce((a, r) => a * r.p, 1); combined = parts.reduce((a, b) => a * b, 1); corr = combined / naive; simmed = true; }
  }
  const prices = legs.map(priceOf);
  const allPriced = prices.every((o) => o != null);
  const book = parseOdds(state.slipOdds) ?? (allPriced ? (prices.reduce((a, o) => a * decimal(o), 1) - 1) * 100 : null);
  const sameGame = new Set(legs.map((r) => r.g)).size < legs.length;
  let verdict = "";
  if (book != null) {
    const ev = combined * (1 + book / 100) - 1;
    verdict = `<div class="kv"><span>${esc(state.book)} ${parseOdds(state.slipOdds) != null ? "price" : "(legs multiplied)"}</span><b>${fmtOdds(book)}</b></div>
      <div class="kv"><span>Expected return per $1</span><b class="${ev > 0 ? "hit" : "miss"}">${ev > 0 ? "+" : ""}${ev.toFixed(2)}</b></div>`;
  }
  $("slip").innerHTML = `<h3>My slip · ${legs.length} leg${legs.length > 1 ? "s" : ""}</h3>
    <ul>${legs.map((r) => `<li><span>${esc(name(r.id))} <span class="sub">${pct(r.p)}</span></span><button data-remove="${esc(r.id)}" aria-label="Remove ${esc(name(r.id))}">×</button></li>`).join("")}</ul>
    <div class="big">${pct(combined, 1)}</div>
    <div class="kv"><span>Model chance all hit</span><b>${pct(combined, 1)}</b></div>
    <div class="kv"><span>Fair parlay price</span><b>${fair(combined)}</b></div>
    <label class="kv" for="slipOdds"><span>${esc(state.book)} parlay price</span><input id="slipOdds" type="text" placeholder="${allPriced ? "auto" : "+650"}" value="${esc(state.slipOdds)}" style="width:96px;text-align:right"></label>
    ${verdict}
    <p class="note">${sameGame && simmed ? `Same-game legs from ${SIMS.toLocaleString()} simulated games: ${corr < 1 ? "down" : "up"} ${Math.abs((corr - 1) * 100).toFixed(0)}% from their odds multiplied. Teammates take touchdowns from each other (two RBs on one team hit together about 12% less often), while players on opposite sides rise together in shootouts (about 10% more).` : sameGame ? `Same-game legs adjusted ${corr < 1 ? "down" : "up"} ${Math.abs((corr - 1) * 100).toFixed(0)}% from the backtest: teammates cannibalise each other's touchdowns (two RBs on one team hit together about 12% less often than their odds multiplied), while players on opposite sides of a game hit together about 10% more (shootouts).` : "Different games are treated as independent."}</p>
    <div class="logbet"><label>Stake $ <input id="slipStake" type="text" value="100"></label>
      <button class="chip" id="logSlip" ${book == null ? "disabled title=\"Enter the parlay price first\"" : ""}>Log this bet${book != null ? ` at ${fmtOdds(book)}` : ""}</button><span class="note" id="slipMsg" style="margin:0"></span></div>
    <button class="chip" id="clearSlip" style="margin-top:8px">Clear slip</button> <button class="chip" id="shareSlip">Share card</button>`;
  state.slipBook = book;
  state.slipChance = combined;
}
// games the user has expanded, so a re-render doesn't close them
const openGames = new Set();
function renderGames() {
  const played = isPlayed();
  $("gamesTitle").textContent = `Week ${state.week} by game`;
  const gs = D.games.filter((g) => g.week === state.week);
  $("games").innerHTML = gs.map((g) => {
    const sim = simGame(g.id);
    const col = (t, imp, score, ti) => {
      const ps = (byWeek[state.week] || []).filter((r) => r.g === g.id && r.t === t).slice(0, 6);
      const dist = sim ? sim.dist[ti] : null;
      const distTxt = dist ? `<div class="tdist" title="Touchdowns by this team's players in ${SIMS.toLocaleString()} simulated games">${dist.map((v, k) => `<span><em>${Math.round(v * 100)}%</em><i style="height:${Math.round(v / Math.max(...dist) * 34)}px"></i><b>${k === 5 ? "5+" : k}</b></span>`).join("")}</div>` : "";
      return `<div class="teamcol"><h4>${esc(team(t))} ${score != null ? `<span class="score">${score}</span>` : `<span>${imp == null ? "" : imp.toFixed(1) + (g.estimated ? " est." : "") + " implied pts"}</span>`}</h4>
        ${distTxt}
        ${ps.map((r) => `<div class="mini" data-open="${esc(r.id)}"><span class="who"><b style="font-weight:500">${esc(name(r.id))}${injury(r)}</b>${sim && sim.players[r.id] ? `<small class="simline">1st TD ${pct(sim.players[r.id].first)}${r.mk && r.mk.fd1 != null ? ` · FanDuel ${fmtOdds(r.mk.fd1)}` : ""}</small>` : ""}</span>${bar(r.p, 62)}<span class="num">${played ? result(r) : fair(r.p)}</span></div>`).join("") || `<p class="note">No players priced.</p>`}</div>`;
    };
    const meta = (g.awayScore != null ? "Final" : `${kickoff(g)}${g.total != null ? " · total " + g.total : ""}`) + (wxText(g) ? " · " + wxText(g) : g.roof && ["dome", "closed"].includes(g.roof) ? " · indoors" : "");
    return `<details class="panel game" data-game="${esc(g.id)}"${openGames.has(g.id) ? " open" : ""}><summary><h3>${esc(g.away)} @ ${esc(g.home)}${g.awayScore != null ? ` <span class="final">${g.awayScore}–${g.homeScore}</span>` : ""}</h3><span class="meta">${esc(meta)}</span></summary>
      ${played || g.awayScore != null ? "" : gamePlaysHTML(g.id)}${col(g.away, g.awayImplied, g.awayScore, 0)}${col(g.home, g.homeImplied, g.homeScore, 1)}
      ${sim ? `<p class="note">Bars: touchdowns by each team's skill players in ${SIMS.toLocaleString()} simulated games. No offensive TD at all in ${pct(sim.noTD)}.</p>` : ""}</details>`;
  }).join("") || `<p class="empty">No games this week.</p>`;
  $("games").querySelectorAll("details").forEach((d) => d.addEventListener("toggle", () => openGames[d.open ? "add" : "delete"](d.dataset.game)));
  $("gamesBanner").innerHTML = banner();
}
function renderResults() {
  const wk = isPlayed() || weekInfo[state.week]?.partial ? state.week : resultsWeek;
  if (!wk) { $("lastStats").innerHTML = `<p class="empty">No games this season yet.</p>`; return; }
  const list = byWeek[wk];
  const w = weekInfo[wk];
  $("lastTitle").textContent = w.partial ? `Week ${wk} results so far` : `Week ${wk} results`;
  $("weekHead").textContent = `Week ${wk}: top 25 and week by week`;
  $("lastStats").innerHTML = [
    w.partial ? [`${w.topHits} of ${w.topGraded}`, `top-10 picks scored so far (model expected ${(w.topPredicted * w.topGraded).toFixed(1)}); ${10 - w.topGraded} still to play`]
      : [`${w.topHits} of 10`, `top-10 picks scored (model expected ${(w.topPredicted * 10).toFixed(1)})`],
    [w.scorers, `players scored${w.partial ? " so far" : ""} (model expected ${w.predicted.toFixed(0)})`],
  ].map(([b, s]) => `<div class="panel stat"><b>${b}</b><span>${s}</span></div>`).join("");
  const CL = D.closing || {};
  const per100 = (price, scored) => scored ? (price > 0 ? price : 10000 / -price) : -100;
  $("lastTable").innerHTML = `<tr><th>Top 25 picks</th><th>Chance</th><th title="FanDuel's last price before kickoff">FD close</th><th>Scored</th><th title="Result of a $100 bet at that price">$100</th></tr>` + list.slice(0, 25).map((r) => {
    const c = CL[`${r.g}|${r.id}`], done = r.td != null;
    return `<tr data-open="${esc(r.id)}" style="cursor:pointer"><td>${esc(name(r.id))} <span class="sub">${esc(P[r.id]?.pos)} ${esc(r.t)}</span></td><td>${pct(r.p)}</td><td>${c != null ? fmtOdds(c) : "–"}</td><td>${result(r)}</td>
      <td class="${c != null && done ? (r.td > 0 ? "won" : "lostc") : ""}">${c != null && done ? money(per100(c, r.td > 0)) : "–"}</td></tr>`;
  }).join("");
  $("weeksTable").innerHTML = `<tr><th>Week</th><th>Top 10 hit</th><th>Expected</th><th>Scorers</th><th>Expected</th><th title="Lower is better; backtest average is about 0.477">Log loss</th></tr>` + D.weeks.filter((x) => x.status === "played" || x.partial).reverse().map((x) =>
    `<tr><td>Week ${x.week}${x.partial ? " <span class='sub'>so far</span>" : ""}</td><td>${x.topHits}${x.partial ? ` of ${x.topGraded}` : ""}</td><td>${(x.topPredicted * (x.partial ? x.topGraded : 10)).toFixed(1)}</td><td>${x.scorers}</td><td>${x.predicted.toFixed(0)}</td><td>${x.logLoss != null ? x.logLoss.toFixed(3) : "–"}</td></tr>`).join("");
}
function exportCSV() {
  const rows = (byWeek[state.week] || []).filter((r) => (state.pos === "ALL" || P[r.id]?.pos === state.pos) && (!state.game || r.g === state.game));
  const q = (v) => v == null ? "" : /[",\n]/.test(String(v)) ? `"${String(v).replace(/"/g, '""')}"` : String(v);
  const head = ["week", "player", "pos", "team", "opp", "home", "chance", "fair_odds", "expected_tds", "book", "book_price", "edge_pts", "best_price", "best_book", "best_edge_pts", "market_chance", "fd_first_td", "fd_2plus_td", "injury", "team_implied_pts"];
  const lines = rows.map((r) => { const o = priceOf(r), b = r.mk?.best;
    return [state.week, P[r.id]?.name, P[r.id]?.pos, r.t, r.o, r.h, r.p.toFixed(4), fair(r.p), r.x?.toFixed(3), state.book, o != null ? fmtOdds(o) : null,
      o != null ? ((r.p - implied(o)) * 100).toFixed(1) : null, b ? fmtOdds(b[0]) : null, b ? b[1] : null, b ? ((r.p - implied(b[0])) * 100).toFixed(1) : null,
      r.mk?.mkt != null ? r.mk.mkt.toFixed(4) : null, r.mk?.fd1 != null ? fmtOdds(r.mk.fd1) : null, r.mk?.fd2 != null ? fmtOdds(r.mk.fd2) : null, r.inj, r.imp].map(q).join(","); });
  const blob = new Blob([[head.join(","), ...lines].join("\n")], { type: "text/csv" });
  const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(blob), download: `td-powerscore-${D.season}-week-${state.week}.csv` });
  document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
function renderReport() {
  const R = D.report;
  const m = R.model, base = R.baselines;
  const bestBase = Math.min(...Object.values(base));
  $("reportStats").innerHTML = [
    [m.logLoss.toFixed(3), `log loss over ${m.rows.toLocaleString()} player games, ${R.testSeasons[0]}–${R.testSeasons[1]} (lower is better)`],
    [((1 - m.logLoss / bestBase) * 100).toFixed(1) + "%", `better than the best simple baseline (${bestBase.toFixed(3)})`],
    [pct(R.topPicks.actual), `of each week's top-10 picks scored (model said ${pct(R.topPicks.predicted)})`],
  ].map(([b, s]) => `<div class="panel stat"><b>${b}</b><span>${s}</span></div>`).join("");
  $("calib").innerHTML = R.calibration.filter((c) => c.n >= 100).map((c) =>
    `<div class="cal"><span>${esc(c.range)}</span><div class="track"><i style="width:${c.predicted * 100 / 0.7}%"></i><s style="left:${c.actual * 100 / 0.7}%"></s></div><span class="num">${pct(c.actual)} of ${c.n.toLocaleString()}</span></div>`).join("");
  const kinds = { glm: "Poisson", gbm: "Boosted trees", logistic: "Logistic", blend: "Logistic + boosted trees" };
  $("versions").innerHTML = `<tr><th>Version tested</th><th>Recency (games)</th><th>Log loss</th></tr>` +
    R.versions.slice().sort((a, b) => a.logLoss - b.logLoss).map((v) =>
      `<tr><td>${kinds[v.kind]}${v.kind === R.chosen.kind && v.halflife === R.chosen.halflife ? " <span class=\"hit\">used</span>" : ""}</td><td>${v.halflife}</td><td>${v.logLoss.toFixed(4)}</td></tr>`).join("") +
    Object.entries(base).map(([k, v]) => `<tr><td>${esc(k)}</td><td>–</td><td>${v.toFixed(4)}</td></tr>`).join("");
  renderTransparency(R);
  renderProof();
}
function renderProof() {
  const P2 = D.proof || {}, S = P2.seasons || [], M = P2.market || [];
  const lo = Math.min(...S.map((x) => x.model), ...S.map((x) => x.base)) - 0.01, hi = Math.max(...S.map((x) => x.base)) + 0.005;
  const w = (v) => Math.max(2, (v - lo) / (hi - lo) * 100);
  $("proofSeasons").innerHTML = S.length ? `<div class="legend"><span><i></i>Model</span><span><s></s>Position-average baseline</span></div>` + S.map((x) =>
    `<div class="cal"><span>${x.season}</span><div class="track"><i style="width:${w(x.model)}%"></i><s style="left:${w(x.base)}%"></s></div><span class="num">${x.model.toFixed(3)} vs ${x.base.toFixed(3)}</span></div>`).join("") +
    `<table style="margin-top:10px"><tr><th>Season</th><th>Player games</th><th>Predicted scorers</th><th>Actual</th><th>Top 10 a week: said</th><th>Scored</th></tr>${S.map((x) =>
      `<tr><td>${x.season}</td><td>${x.rows.toLocaleString()}</td><td>${pct(x.predicted, 1)}</td><td>${pct(x.actual, 1)}</td><td>${pct(x.topPred)}</td><td>${pct(x.topHit)}</td></tr>`).join("")}</table>` : `<p class="note">Not available.</p>`;
  $("proofMarket").innerHTML = M.length ? `<table><tr><th>Model chance</th><th>Prices</th><th>Model said</th><th>Books said</th><th>Scored</th></tr>${M.map((x) =>
    `<tr><td>${esc(x.range)}</td><td>${x.n}</td><td>${pct(x.model, 1)}</td><td>${pct(x.book, 1)}</td><td>${pct(x.actual, 1)}</td></tr>`).join("")}</table><p class="note">${M.reduce((a, x) => a + x.n, 0)} graded prices so far. Under a few hundred, any gap here is mostly noise.</p>` : `<p class="note">Fills in once archived prices are graded.</p>`;
}
function renderTransparency(R) {
  const T = D.transparency || {}, F = T.fresh || {};
  const ago = (t) => { if (!t) return "unknown"; const h = (Date.now() - Date.parse(String(t).replace(" UTC", "Z").replace(" ", "T"))) / 36e5; return isNaN(h) ? esc(t) : h < 1 ? `${Math.max(1, Math.round(h * 60))} min ago` : h < 48 ? `${Math.round(h)} h ago` : `${Math.round(h / 24)} days ago`; };
  $("fresh").innerHTML = `<p><span class="${F.healthy === false ? "lostc" : "hit"}">${F.healthy === false ? "Problem" : "All checks OK"}</span>${(F.problems || []).length ? ": " + F.problems.map(esc).join("; ") : ""}</p>
    <table><tr><td>Site rebuilt</td><td>${ago(D.updated)}</td></tr><tr><td>Injury report (ESPN)</td><td>${ago(F.injuries)}</td></tr>
    <tr><td>Sportsbook prices</td><td>${ago(F.odds)}</td></tr><tr><td>Weather forecast</td><td>${ago(F.weather)}</td></tr>
    <tr><td>Defense rankings and stats</td><td>${ago(D.updated)}${F.defenseThrough ? ` <span class="sub">includes games through ${esc(F.defenseThrough)}</span>` : ""}</td></tr></table>
    <p class="note">Defense stats are recalculated every hour, but new games only count once nflverse posts their play-by-play, usually within a day of the game.</p>`;
  const names = { usage: "Usage (touches, targets, red zone)", vegas: "Vegas line", role: "Position and role", recentTDs: "Recent TDs", weather: "Weather",
    teammates: "Teammates out", defense: "Opposing defense", offense: "Team offense", conditions: "Home / dome" };
  const Dv = T.drivers || {}, top = Math.max(...Object.values(Dv), 0.01);
  $("driverBars").innerHTML = Object.entries(Dv).map(([k, v]) => `<div class="cal"><span>${esc(names[k] || k)}</span><div class="track"><i style="width:${v * 100 / top}%"></i></div><span class="num">${pct(v)}</span></div>`).join("") || `<p class="note">Not available.</p>`;
  const o = D.track?.overall, M = T.market;
  const rows = [];
  if (o && o.bets) {
    rows.push(`<tr><td>Top plays graded</td><td>${o.bets} (${o.won}–${o.lost})</td></tr>`,
      `<tr><td>Beat FanDuel's closing price</td><td>${pct(o.beatClose / o.bets)} <span class="sub">target 55%+</span></td></tr>`,
      `<tr><td>Average closing-line value</td><td>${(o.clv * 100).toFixed(1)} pts</td></tr>`,
      o.bets >= MIN_PROFIT_BETS ? `<tr><td>ROI at $${D.track.stake} a bet</td><td class="${o.roi < 0 ? "lostc" : ""}">${(o.roi * 100).toFixed(1)}% <span class="sub">break-even 0%</span></td></tr>` : `<tr><td>ROI at $${D.track.stake} a bet</td><td>shows at ${MIN_PROFIT_BETS} plays</td></tr>`,
      `<tr><td>Wins vs model's expected</td><td>${o.won} vs ${o.expected.toFixed(1)}</td></tr>`);
  }
  if (M) rows.push(`<tr><td>Log loss: model vs no-vig market</td><td>${M.model.toFixed(3)} vs ${M.market.toFixed(3)} <span class="sub">${M.rows} prices, ${M.weeks} wk${M.weeks > 1 ? "s" : ""}</span></td></tr>`,
    `<tr><td>Model + market averaged</td><td>${M.blend.toFixed(3)}</td></tr>`);
  $("vsMarket").innerHTML = rows.length ? `<table>${rows.join("")}</table><p class="note">What this measures: the closing line is the sharpest public price there is. A model that lands level with it is pricing touchdowns as well as the books do, and averaging the two beats either one. That's the point of this site: a calibrated fair price for every player, and where to find a better one. Wins and ROI swing a lot over small samples; under about 100 graded plays, treat them as early.</p>`
    : `<p class="note">Fills in as Top plays are graded. Model-vs-market accuracy starts once the first archived week (week 13) is final.</p>`;
  $("changes").innerHTML = `<tr><th>Date</th><th>Idea</th><th>Result (log loss)</th><th>Decision</th></tr>` + (T.changes || []).map((c) =>
    `<tr><td>${esc(c.date)}</td><td>${esc(c.idea)}</td><td>${esc(c.result)}</td><td class="${/^shipped/i.test(c.decision) ? "hit" : ""}">${esc(c.decision)}</td></tr>`).join("");
}
// ---------- player report ----------
// teammates at the same position who are out this week and had a real role (0.15+ expected TDs a game lately)
function outTeammates(r) {
  const ids = (D.missing || {})[r.g + "|" + r.t] || [];
  const pos = P[r.id]?.pos;
  return ids.filter((id) => P[id] && P[id].pos === pos).filter((id) => { const l = P[id].log.slice(-3); return l.length && l.reduce((a, x) => a + x[8], 0) / l.length >= 0.15; }).map((id) => P[id].name);
}
const pctile = (list, v) => list.length ? list.filter((x) => x < v).length / list.length : 0.5;
const share = (v) => v == null ? "–" : pct(v);
function percentileRank(r, key, peers) { return pctile(peers.map((x) => x[key] ?? 0), r[key] ?? 0); }
function reasons(r, peers, week) {
  const p = P[r.id], pos = p.pos, d = r.d || {};
  const g = gamesById[r.g] || {};
  const weekRows = byWeek[week];
  const teamImps = [...new Map(weekRows.map((x) => [x.t, x.imp])).values()].filter((v) => v != null);
  const impRank = teamImps.filter((v) => v > r.imp).length + 1;
  const oppAllowed = [...new Map(weekRows.filter((x) => P[x.id]?.pos === pos).map((x) => [x.o, x.oppTD])).values()].filter((v) => v != null);
  const oppRank = oppAllowed.filter((v) => v > r.oppTD).length + 1;
  const priorLog = p.log.filter((l) => l[0] < week);
  const xSum = priorLog.reduce((a, l) => a + l[8], 0), tSum = priorLog.reduce((a, l) => a + l[9], 0);
  const redP = percentileRank(r, "red", peers), goalP = percentileRank(r, "goal", peers), xP = percentileRank(r, "xtd", peers);
  const items = [];
  const say = (key, text) => items.push({ key, v: d[key] ?? 0, text });
  say("usage", `${xP >= 0.5 ? "Strong" : "Limited"} scoring role: ${share(r.red)} of the ${team(r.t)}' red-zone touches and targets (${ord(Math.round(redP * 100))} percentile among ${pos}s this week), ${share(r.goal)} of their inside-the-5 work${r.ez >= 0.15 ? ` and ${num(r.ez, 1)} end-zone targets a game` : ""}, on ${share(r.snap)} of snaps. That's worth ${num(r.xtd, 2)} expected touchdowns a game.`);
  if (priorLog.length) {
    const hot = tSum > xSum * 1.3 + 0.5, cold = tSum < xSum * 0.7 - 0.5;
    say("recentTDs", `${tSum} touchdown${tSum === 1 ? "" : "s"} in ${priorLog.length} game${priorLog.length === 1 ? "" : "s"} this season from ${xSum.toFixed(1)} expected.${hot ? " He's scoring above his opportunities, so expect some cooling." : cold ? " He's scored less than his opportunities say, so he's due." : " That's in line with his opportunities."}`);
  }
  if (r.imp != null) say("vegas", `${g.estimated ? "Projected" : "Vegas expects"} ${team(r.t)} to score ${r.imp.toFixed(1)} points, ${ord(impRank)} most of the ${teamImps.length} teams this week.${g.estimated ? " No line yet, so this is estimated." : ""}`);
  if (r.oppTD != null) say("defense", `${team(r.o)} allow ${num(r.oppTD, 2)} touchdowns a game to ${pos}s (${ord(oppRank)} most of ${oppAllowed.length} opponents this week) and turn away ${share(1 - (r.oppRz ?? 0.55))} of red-zone trips.`);
  if (r.teamRz != null) say("offense", `${team(r.t)} reach the red zone ${num(r.teamTrips, 1)} times a game and score touchdowns on ${share(r.teamRz)} of those trips.`);
  const gone = outTeammates(r);
  if (r.vac > 0.02 || gone.length) say("teammates", gone.length ? `${gone.join(", ")} ${gone.length > 1 ? "are" : "is"} out. That frees up ${share(r.vac || 0)} of the ${team(r.t)}' ${pos} scoring chances, and historically the players left behind absorb most of it.` : `Teammates are out, freeing up ${share(r.vac)} of the ${pos} scoring chances.`);
  const cond = wxCond(r.wx);
  if (cond) {
    const W = D.report.weatherEffects?.[cond] || {};
    const w = r.wx, desc = cond === "snow" ? "Snow" : cond === "rain" ? "Rain" : "Strong wind";
    const chg = (p) => W[p] ? `${p}s ${W[p].change < 0 ? "−" : "+"}${Math.abs(Math.round(W[p].change * 100))}%` : null;
    const pctTxt = !W.games ? "" : cond === "rain" ?
      ` In ${W.games} rain games since 2012, receiving touchdowns fell (${[chg("WR"), chg("TE")].filter(Boolean).join(", ")} per game) while RB rushing touchdowns didn't change at all. Backs only lose their receiving TDs, so the model trims pass-catchers and leaves pure runners alone.` :
      cond === "snow" ? ` In ${W.games} snow games since 2012, offenses leaned on the run: ${[chg("RB"), chg("QB"), chg("WR"), chg("TE")].filter(Boolean).join(", ")} touchdowns per game. Small sample.` :
      ` In ${W.games} games with 15+ mph wind since 2012, passing scores dipped (${[chg("WR"), chg("TE")].filter(Boolean).join(", ")} per game); the model trims receivers, not runners.`;
    say("weather", `${desc} ${g.awayScore != null ? "at the game" : "in the forecast"}: ${wxText(g) || `${Math.round(w[2])} mph wind, ${Math.round(w[3])}°`}.${pctTxt}`);
  }
  if (Math.abs(d.conditions || 0) > 0.05) say("conditions", `${r.h ? "Home" : "Road"} game${g.roof && ["dome", "closed"].includes(g.roof) ? " indoors" : ""}.`);
  if (Math.abs(d.role || 0) > 0.15) say("role", `${pos}s ${d.role > 0 ? "score more often" : "score less often"} than the average player with the same usage.`);
  items.sort((a, b) => Math.abs(b.v) - Math.abs(a.v));
  const out = items.filter((it, i) => i < 5 || it.key === "usage" || it.key === "teammates").map((it) => ({ ...it, cls: Math.abs(it.v) < 0.04 ? "flat" : it.v > 0 ? "up" : "down" }));
  if (r.ret) out.unshift({ cls: "flat", text: `Returning: he hasn't played in his team's last few games, so his numbers are from before he left. Check his status and role before betting.` });
  if (r.inj === "May return") out.unshift({ cls: "flat", text: "Injured right now (out or on IR). He's shown in case he's back by this week; check his status closer to the game." });
  else if (r.inj) out.unshift({ cls: "down", text: `Listed ${r.inj} on the injury report.${r.injn ? ` ${r.injn}` : ""} The chance assumes he plays; if he's limited, his share drops.` });
  return out;
}
const ADV = [
  ["ryoe", "Rush yards over expected / att", (v) => (v > 0 ? "+" : "") + num(v, 2), "Next Gen Stats"],
  ["box8", "Carries vs 8+ in the box", share, "Next Gen Stats"],
  ["yacAtt", "Yards after contact / att", (v) => num(v, 2), "Pro Football Reference"],
  ["btRate", "Broken tackles / carry", share, "Pro Football Reference"],
  ["sep", "Average separation (yds)", (v) => num(v, 2), "Next Gen Stats"],
  ["catch", "Catch rate", share, "Next Gen Stats"],
  ["yacoe", "YAC over expected", (v) => (v > 0 ? "+" : "") + num(v, 2), "Next Gen Stats"],
  ["adot", "Average depth of target", (v) => num(v, 1), "Next Gen Stats"],
  ["airShare", "Share of team air yards", share, "Next Gen Stats"],
];
function openReport(id) {
  const r = rowFor(id);
  const p = P[id];
  if (!r || !p) return;
  const week = state.week;
  const peers = byWeek[week].filter((x) => P[x.id]?.pos === p.pos);
  const posRank = peers.filter((x) => x.p > r.p).length + 1;
  const [, letter, cls] = gradeOf(r.p);
  const g = gamesById[r.g] || {};
  const o = priceOf(r);
  const valueLine = o != null ? (() => { const e = r.p - implied(o); const ev = r.p * decimal(o) - 1;
    return `<div class="kv"><span>${esc(state.book)} ${fmtOdds(o)} implies</span><b>${pct(implied(o))}</b></div><div class="kv"><span>Edge · return per $1</span><b class="${e > 0 ? "hit" : "miss"}">${e > 0 ? "+" : ""}${(e * 100).toFixed(1)} pts · ${ev > 0 ? "+" : ""}${ev.toFixed(2)}</b></div>`; })()
    : (isPlayed() ? "" : `<div class="kv"><span>${esc(state.book)} price</span><b class="sub">type it on the board</b></div>`);
  const why = reasons(r, peers, week);
  const metric = (label, key, fmt, note) => { const v = r[key]; const q = percentileRank(r, key, peers);
    return `<div class="metric"><span>${label}</span><b>${v == null ? "–" : fmt(v)}</b><div class="pct"><i style="width:${Math.round(q * 100)}%"></i></div><small>${ord(Math.round(q * 100))} percentile of ${peers.length} ${p.pos}s this week${note ? " · " + note : ""}</small></div>`; };
  const usage = [
    ["Snap share", "snap", share], ["Red-zone share", "red", share], ["Goal-line share (inside 5)", "goal", share],
    ["Goal-line carries / game", "gc", (v) => num(v, 2)], ["Goal-line targets / game", "gt", (v) => num(v, 2)],
    ["End-zone targets / game", "ez", (v) => num(v, 2)], ["Target share", "tgt", share], ["Carry share", "car", share],
    ["Expected TDs / game (xTD)", "xtd", (v) => num(v, 2)], ["Actual TDs / game", "rtd", (v) => num(v, 2)],
  ].map(([l, k, f]) => metric(l, k, f)).join("");
  const advPeers = Object.values(P).filter((x) => x.pos === p.pos);
  const adv = ADV.filter(([k]) => p.adv?.[k] != null).map(([k, l, f, src]) => {
    const vals = advPeers.map((x) => x.adv?.[k]).filter((v) => v != null);
    const q = pctile(vals, p.adv[k]);
    return `<div class="metric"><span>${l}</span><b>${f(p.adv[k])}</b><div class="pct"><i style="width:${Math.round(q * 100)}%"></i></div><small>${ord(Math.round(q * 100))} percentile of ${vals.length} ${p.pos}s · ${src}</small></div>`;
  }).join("");
  const log = p.log;
  const tot = log.reduce((a, l) => l.map((v, i) => i >= 3 ? (a[i] || 0) + v : a[i]), []);
  const logTable = log.length ? `<div class="panel scroll"><table><tr><th>Wk</th><th>Opp</th><th>Snap</th><th>Car</th><th>Tgt</th><th>RZ</th><th>In 5</th><th>EZ tgt</th><th>xTD</th><th>TD</th></tr>
    ${log.map((l) => `<tr${l[0] === week ? ' style="background:var(--surface-2)"' : ""}><td>${l[0]}</td><td>${esc(l[1])}</td><td>${l[2] == null ? "–" : pct(l[2])}</td><td>${l[3]}</td><td>${l[4]}</td><td>${l[5]}</td><td>${l[6]}</td><td>${l[7]}</td><td>${num(l[8], 2)}</td><td class="${l[9] ? "hit" : "miss"}">${l[9]}</td></tr>`).join("")}
    <tr><td><b>Total</b></td><td></td><td></td><td>${tot[3]}</td><td>${tot[4]}</td><td>${tot[5]}</td><td>${tot[6]}</td><td>${tot[7]}</td><td>${num(tot[8], 1)}</td><td><b>${tot[9]}</b></td></tr></table></div>` : `<p class="note">No games this season yet.</p>`;
  $("report").innerHTML = `
    <div class="rep-head"><div><h2 id="repName">${esc(p.name)}</h2><span class="sub">${esc(p.pos)} · ${esc(team(r.t))} ${r.h ? "vs" : "@"} ${esc(team(r.o))} · Week ${week}${g.day ? " · " + esc(kickoff(g)) : ""}</span></div></div>
    <button class="chip" data-share="${esc(r.id)}" style="margin-bottom:10px">Share pick card</button>
    <div class="panel gradebox">
      <div class="grade g-${cls}" aria-label="Grade ${letter}">${letter}</div>
      <div class="kv"><span>Chance to score</span><b>${pct(r.p, 1)}</b></div>
      <div class="kv"><span>Fair price</span><b>${fair(r.p)}</b></div>
      <div class="kv"><span>Rank among ${p.pos}s</span><b>${ord(posRank)} of ${peers.length}</b></div>
      <div class="kv"><span>Expected TDs this game</span><b>${num(r.x, 2)}</b></div>
      ${valueLine ? `<div style="grid-column:1/-1">${valueLine}</div>` : ""}
      ${r.td != null ? `<div class="kv" style="grid-column:1/-1"><span>Result</span><b>${result(r)}</b></div>` : ""}
    </div>
    ${isPlayed() ? "" : `<div class="panel why"><h3 style="margin:0">Log a bet</h3><div class="logbet">
      <label>Odds <input id="betOdds" type="text" value="${priceOf(r) != null ? fmtOdds(priceOf(r)) : ""}" placeholder="+150"></label>
      <label>Stake $ <input id="betStake" type="text" value="100"></label>
      <button class="chip" data-logsingle="${esc(r.id)}">Log anytime TD bet</button><span class="note" id="betDone" style="margin:0"></span></div></div>`}
    ${hitPanel(r, id, week)}
    ${trendPanel(id, week)}
    ${simPanel(r)}
    ${pairPanel(r)}
    ${marketPanel(r)}
    <div class="panel why"><h3 style="margin:0">Why ${letter}</h3><ul>${why.map((w) => `<li class="${w.cls}">${esc(w.text)}</li>`).join("")}</ul>
      <p class="note">▲ pushes his chance up, ▼ pulls it down, compared with an average player-game. Ordered by how much each one moves the model. Grade scale: A+ 55%+, A 45%+, B+ 38%+, B 30%+, C+ 24%+, C 18%+, D 12%+, F under 12%.</p></div>
    <h3>Opportunity (recent games, weighted)</h3>
    <div class="panel mgrid">${usage}</div>
    ${adv ? `<h3>Advanced stats (${D.season} season, context only)</h3><p class="note" style="margin-top:0">Efficiency numbers barely predict touchdowns beyond opportunity, so the model doesn't use them. They're here to explain how he's playing.</p><div class="panel mgrid">${adv}</div>` : ""}
    <h3>Game log</h3>${logTable}
    <p class="note">RZ: carries and targets inside the 20. In 5: inside the 5. EZ tgt: passes thrown into the end zone. xTD: touchdowns an average player scores from those touches.</p>`;
  $("drawer").hidden = false;
  document.body.style.overflow = "hidden";
  document.querySelector(".sheet").scrollTop = 0;
  document.querySelector(".sheet").focus();
}
// ---------- hit rates and role trends (this season's game log, only games before the week shown) ----------
// log columns: week, opponent, snap share, carries, targets, red-zone, inside-5, end-zone targets, xTD, TDs
const logBefore = (id, week) => (P[id]?.log || []).filter((l) => l[0] < week);
const scored = (ls) => `${ls.filter((l) => l[9] > 0).length} of ${ls.length}`;
function hitText(id, week) { const l = logBefore(id, week).slice(-5); return l.length ? `scored ${scored(l)} · ` : ""; }
function hitPanel(r, id, week) {
  const log = logBefore(id, week);
  if (!log.length) return "";
  const line = (k, ls) => ls.length ? `<div class="kv"><span>${k}</span><b>${scored(ls)} (${pct(ls.filter((l) => l[9] > 0).length / ls.length)})</b></div>` : "";
  const atHome = (l) => { const g = D.games.find((x) => x.week === l[0] && (x.home === l[1] || x.away === l[1])); return g ? g.away === l[1] : null; };
  // similar defenses: the same third (soft, middle, tough) in touchdowns allowed to his position
  const pos = P[id].pos, rows = (D.defense || []).filter((d) => d[pos] != null).sort((a, b) => b[pos] - a[pos]);
  const third = (t) => { const i = rows.findIndex((d) => d.team === t); return i < 0 ? null : Math.floor(i * 3 / rows.length); };
  const mine = third(r.o);
  return `<div class="panel why"><h3 style="margin:0">Hit rate (games with a touchdown)</h3>
    ${line("Last 5 games", log.slice(-5))}${log.length > 5 ? line("Last 10 games", log.slice(-10)) : ""}${line("This season", log)}
    ${vsLine(id, r.o, log)}
    ${line(r.h ? "At home" : "On the road", log.filter((l) => atHome(l) === !!r.h))}
    ${mine == null ? "" : line(`Against ${["soft", "middle", "tough"][mine]} defenses vs ${pos}s, like ${esc(r.o)}`, log.filter((l) => third(l[1]) === mine))}</div>`;
}
function vsLine(id, opp, log) {
  const now = log.filter((l) => l[1] === opp), [g0, h0] = P[id].vs?.[opp] || [0, 0];
  const games = g0 + now.length, hits = h0 + now.filter((l) => l[9] > 0).length;
  return games ? `<div class="kv"><span>Career vs ${esc(opp)} (since 2012)</span><b>${hits} of ${games} (${pct(hits / games)})</b></div>` : "";
}
function trendPanel(id, week) {
  const log = logBefore(id, week).slice(-8);
  if (log.length < 2) return "";
  const avg = (a) => a.reduce((x, y) => x + y, 0) / a.length;
  const row = (label, i, fmt, step) => {
    const v = log.map((l) => l[i] ?? 0), n = Math.min(3, v.length - 1), now = avg(v.slice(-n)), then = avg(v.slice(0, -n)), max = Math.max(...v, 1e-9), d = now - then;
    return `<div class="trend"><span>${label}<br><small class="sub">last ${n}: ${fmt(now)} · before: ${fmt(then)}</small></span><span class="spark">${v.map((x, k) => `<i style="height:${Math.round(x / max * 100)}%" title="Week ${log[k][0]}: ${fmt(x)}"></i>`).join("")}</span><b class="${d >= step ? "hit" : "miss"}">${d >= step ? "▲ up" : d <= -step ? "▼ down" : "steady"}</b></div>`;
  };
  const count = (v) => (Math.round(v * 10) / 10).toString();
  return `<div class="panel why"><h3 style="margin:0">Role trend</h3>${row("Snap share", 2, (v) => pct(v), 0.07)}${row("Red-zone touches and targets", 5, count, 0.5)}${row("Inside the 5", 6, count, 0.4)}</div>`;
}
// same-game partners: who scores with him more often than their separate odds would say
function pairPanel(r) {
  if (isPlayed() || !simGame(r.g)) return "";
  const list = (byWeek[state.week] || []).filter((x) => x.g === r.g && x.id !== r.id && x.p >= 0.2)
    .map((x) => { const both = simJoint(r.g, [r, x]); return { x, both, lift: both / (r.p * x.p) }; })
    .filter((a) => a.both > 0).sort((a, b) => b.lift - a.lift).slice(0, 3);
  if (!list.length) return "";
  return `<div class="panel why"><h3 style="margin:0">Pairs well with</h3>${list.map(({ x, both, lift }) =>
    `<div class="kv"><span>${esc(name(x.id))} <span class="sub">${esc(x.t)}</span></span><b>${pct(both, 1)} both (${fair(both)}) · <span class="${lift > 1 ? "hit" : "miss"}">${lift >= 1 ? "+" : "−"}${Math.abs((lift - 1) * 100).toFixed(0)}%</span></b></div>`).join("")}
    <p class="note" style="margin-top:8px">Percent is how much more (or less) often both score than their separate chances multiplied. It isn't an edge by itself: compare the fair price with your book's same-game parlay price.</p></div>`;
}
function simPanel(r) {
  const sim = simGame(r.g); if (!sim || !sim.players[r.id]) return "";
  const me = sim.players[r.id], ti = sim.teams[0].team === r.t ? 0 : 1, dist = sim.dist[ti];
  const atLeast = (k) => dist.slice(k).reduce((a, b) => a + b, 0);
  return `<div class="panel why"><h3 style="margin:0">${SIMS.toLocaleString()} simulated games</h3>
    <div class="kv"><span>Scores (anytime)</span><b>${pct(me.any, 1)} (${fair(me.any)})</b></div>
    <div class="kv"><span>2+ touchdowns</span><b>${pct(me.two, 1)} (${fair(me.two)})</b></div>
    ${r.mk && r.mk.fd2 != null ? `<div class="kv"><span>FanDuel 2+ TDs</span><b>${fmtOdds(r.mk.fd2)} (${pct(implied(r.mk.fd2), 1)}) · edge <span class="${me.two - implied(r.mk.fd2) > 0 ? "hit" : "miss"}">${me.two - implied(r.mk.fd2) > 0 ? "+" : ""}${((me.two - implied(r.mk.fd2)) * 100).toFixed(1)}</span></b></div>` : ""}
    ${r.mk && r.mk.best2 && r.mk.best2[0] !== r.mk.fd2 ? `<div class="kv"><span>Best 2+ TD price</span><b>${fmtOdds(r.mk.best2[0])} at ${esc(r.mk.best2[1])}</b></div>` : ""}
    <div class="kv"><span>First touchdown of the game</span><b>${pct(me.first, 1)} (${fair(me.first)})</b></div>
    ${r.mk && r.mk.fd1 != null ? `<div class="kv"><span>FanDuel first TD</span><b>${fmtOdds(r.mk.fd1)} (${pct(implied(r.mk.fd1), 1)}) · edge <span class="${me.first - implied(r.mk.fd1) > 0 ? "hit" : "miss"}">${me.first - implied(r.mk.fd1) > 0 ? "+" : ""}${((me.first - implied(r.mk.fd1)) * 100).toFixed(1)}</span></b></div>` : ""}
    <div class="kv"><span>${esc(team(r.t))} skill players score 3+ TDs</span><b>${pct(atLeast(3))}</b></div>
    <p class="note" style="margin-top:8px">Each game is played ${SIMS.toLocaleString()} times: a shared game script (shootout or slog), each team's touchdown count, and every touchdown handed to a player by his role. First touchdown leaves out defensive and special-teams scores, which FanDuel counts, so the model's first-TD chance runs a bit high and its edges a bit generous.</p></div>`;
}
function marketPanel(r) {
  const m = r.mk;
  if (!m || isPlayed()) return "";
  const gap = fdVsMkt(r), mv = moveOf(r);
  const line = (k, v) => `<div class="kv"><span>${k}</span><b>${v}</b></div>`;
  const openTxt = m.open ? new Date(m.openAt).toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" }) : "";
  let read = "";
  if (gap != null) read = gap >= 0.02 ? `FanDuel is ${(gap * 100).toFixed(1)} pts longer than the other books: the better price is at FanDuel.` :
    gap <= -0.02 ? `FanDuel is ${(-gap * 100).toFixed(1)} pts shorter than the other books${m.best && m.best[1] !== "FanDuel" ? `; ${esc(m.best[1])} has ${fmtOdds(m.best[0])}` : ""}.` : "FanDuel is in line with the other books.";
  if (mv != null && Math.abs(mv) >= 0.03) read += ` Since ${openTxt} the market has ${mv > 0 ? "shortened" : "drifted"} ${Math.abs(mv * 100).toFixed(0)} pts${mv > 0 ? ": money has come in on him" : ""}.`;
  return `<div class="panel why"><h3 style="margin:0">Market</h3>
    ${line("Model", `${pct(r.p, 1)} (${fair(r.p)})`)}
    ${m.mkt != null ? line(`Other books (median of ${m.n - (m.fd != null ? 1 : 0)})`, `${pct(m.mkt, 1)} (${fair(m.mkt)})`) : ""}
    ${m.fd != null ? line("FanDuel", `${fmtOdds(m.fd)} (${pct(implied(m.fd), 1)})`) : ""}
    ${m.best ? line("Best price", `${fmtOdds(m.best[0])} at ${esc(m.best[1])}`) : ""}
    ${m.open ? line(`Since ${openTxt}`, `FanDuel ${m.open[0] != null ? fmtOdds(m.open[0]) : "–"} → ${m.fd != null ? fmtOdds(m.fd) : "–"}`) : ""}
    ${read ? `<p class="note" style="margin-top:8px">${read} Book prices include their margin, so the market chance runs a few points high.</p>` : ""}
    ${m.books?.length ? `<div class="scroll"><table><tr><th>Sportsbook</th><th>Price</th><th>Implies</th></tr>${m.books.map(([b, o]) => `<tr class="${o === m.books[0][1] ? "bestbook" : ""}"><td>${esc(b)}${o === m.books[0][1] ? " · best" : ""}</td><td>${fmtOdds(o)}</td><td>${pct(implied(o), 1)}</td></tr>`).join("")}</table></div>` : ""}
    ${m.hist?.length > 1 ? `<h3>Line movement</h3><div class="scroll"><table><tr><th>Pulled</th><th>FanDuel</th><th>Other books</th></tr>${m.hist.map(([t, fd, mk]) => `<tr><td>${esc(new Date(t).toLocaleString("en-US", { weekday: "short", hour: "numeric", minute: "2-digit" }))}</td><td>${fd == null ? "–" : fmtOdds(fd)}</td><td>${mk == null ? "–" : fair(mk)}</td></tr>`).join("")}</table></div>` : ""}</div>`;
}
// ---------- Top plays record ($100 a bet, logged and graded by the hourly run) ----------
const MIN_PROFIT_BETS = 100; // profit and ROI swing too much on small samples, so they appear once this many plays are graded
const earlyBox = (n, what) => ["Too early", `profit and ROI show once ${MIN_PROFIT_BETS} ${what} are graded (${n} so far). Wins and closing-price value above are the early signal.`];
const money = (v) => (v < 0 ? "−$" : "+$") + Math.abs(v).toLocaleString("en-US", { maximumFractionDigits: 0 });
function renderTrack() {
  const T = D.track;
  if (!T) { $("trackStats").innerHTML = ""; $("trackTable").innerHTML = ""; return; }
  const o = T.overall;
  $("trackStats").innerHTML = o.bets ? [
    o.bets >= MIN_PROFIT_BETS ? [money(o.profit), `profit on ${o.bets} graded plays at $${T.stake} each (ROI ${(o.roi * 100).toFixed(1)}%)`] : earlyBox(o.bets, "plays"),
    [`${o.won}–${o.lost}`, `won–lost (model expected ${o.expected.toFixed(1)} wins)`],
    [`${o.beatClose} of ${o.bets}`, `beat FanDuel's closing price (avg ${o.clv > 0 ? "+" : ""}${(o.clv * 100).toFixed(1)} pts)`],
  ].map(([b, t]) => `<div class="panel stat"><b class="${typeof b === "string" && b.startsWith("−") ? "lostc" : ""}">${b}</b><span>${t}</span></div>`).join("") :
    `<p class="note">No graded plays yet. Plays are logged from today's prices and graded after their games, so the first results show after this week's games.</p>`;
  const X = T.top10, xo = X && X.overall;
  $("top10Stats").innerHTML = xo && xo.bets ? [
    [`${xo.won}–${xo.bets - xo.won}`, `top-10 picks scored–missed (model expected ${xo.expected.toFixed(1)})`],
    [xo.roi != null ? `${xo.roi > 0 ? "+" : xo.roi < 0 ? "−" : ""}${Math.abs(xo.roi * 100).toFixed(1)}%` : "–", `ROI: $${xo.priced * T.stake} risked, $${Math.round(xo.priced * T.stake + xo.profit).toLocaleString("en-US")} returned (${money(xo.profit)}) at $${T.stake} a pick. Small sample so far.`],
  ].map(([b, t]) => `<div class="panel stat"><b class="${typeof b === "string" && b.startsWith("−") ? "lostc" : ""}">${b}</b><span>${t}</span></div>`).join("") : `<p class="note">Fills in as this week's games finish.</p>`;
  $("top10Table").innerHTML = xo && xo.bets ? `<tr><th>Week</th><th>Graded</th><th>Scored</th><th>Expected</th><th>Priced</th><th>ROI</th><th>Profit</th></tr>` + Object.entries(X.weeks).filter(([, w]) => w.graded).reverse().map(([k, w]) =>
    `<tr><td>${k}</td><td>${w.graded} of ${w.picked}</td><td>${w.won}</td><td>${w.expected.toFixed(1)}</td><td>${w.priced}</td><td class="${w.profit < 0 ? "lostc" : "won"}">${w.roi != null ? (w.roi * 100).toFixed(0) + "%" : "–"}</td><td>${money(w.profit)}</td></tr>`).join("") : "";
  const split = (title, list) => list.length ? `<tr><th>${title}</th><th>Record</th><th>ROI</th><th>Profit</th><th>CLV</th></tr>` + list.map((s) =>
    `<tr><td>${esc(s.label)}</td><td>${s.won}–${s.lost}</td><td class="${s.profit < 0 ? "lostc" : "won"}">${(s.roi * 100).toFixed(0)}%</td><td>${money(s.profit)}</td><td>${s.clv > 0 ? "+" : ""}${(s.clv * 100).toFixed(1)}</td></tr>`).join("") : "";
  $("splitTable").innerHTML = split("Week", Object.entries(T.weeks || {}).filter(([, w]) => w.bets).sort((a, b) => b[0] - a[0]).map(([k, w]) => ({ label: `Week ${k}`, ...w }))) +
    split("Position", T.byPos || []) + split("Edge when logged", T.byEdge || []) +
    (T.paper?.bets ? split("Paper, not bet (20–25% chance, since Dec 15)", [{ label: `${T.paper.bets} graded · beat close ${T.paper.beatClose}`, ...T.paper }]) : "") || `<tr><td class="note">Fills in once plays are graded.</td></tr>`;
  const rows = T.plays.slice().reverse();
  $("trackTable").innerHTML = `<tr><th>Play</th><th>Wk</th><th>Chance</th><th>Bet at</th><th>Close</th><th>Result</th><th>$100</th></tr>` + (rows.map((p) =>
    `<tr><td>${esc(p.name)} <span class="sub">${esc(p.pos)} ${esc(p.team)} vs ${esc(p.opp)}</span></td><td>${p.week}</td><td>${pct(p.prob)}</td><td>${fmtOdds(p.price)}</td><td>${p.close != null ? fmtOdds(p.close) : "–"}</td>
     <td class="${p.result === "won" ? "won" : p.result === "lost" ? "lostc" : "pending"}"${p.result ? "" : ` title="Graded once player stats are posted, usually within a day of the game"`}>${p.result ? p.result[0].toUpperCase() + p.result.slice(1) : "Pending"}</td><td class="${(p.profit || 0) > 0 ? "won" : (p.profit || 0) < 0 ? "lostc" : ""}">${p.profit != null ? money(p.profit) : "–"}</td></tr>`).join("") || `<tr><td colspan="7" class="note">No plays logged yet.</td></tr>`) + `<tr><td colspan="7" class="note">Pending plays grade once player stats are posted, usually within a day of the game.</td></tr>`;
}
// ---------- My bets (saved in this browser) ----------
const loadBets = () => store.get("bets", []);
const saveBets = (b) => store.set("bets", b);
const decOf = (o) => (o > 0 ? 1 + o / 100 : 1 + 100 / -o);
function legStatus(l) {
  // won / lost / void (didn't play) / pending, from this season's results
  const rows = byWeek[l.w] || []; const g = gamesById[l.g];
  const r = rows.find((x) => x.id === l.id && x.g === l.g);
  if (!g || g.awayScore == null) return "pending";
  // the final score posts before player stats do: with no stats for the game yet, wait instead of calling it void
  if (!rows.some((x) => x.g === l.g && x.td != null)) return "pending";
  if (!r || r.td == null) return "void";
  return r.td > 0 ? "won" : "lost";
}
function gradeBet(b) {
  const st = b.legs.map(legStatus);
  if (st.includes("lost")) return { status: "lost", profit: -b.stake };
  if (st.includes("pending")) return { status: "pending", profit: 0 };
  const live = b.legs.filter((_, i) => st[i] === "won");
  if (!live.length) return { status: "void", profit: 0 };
  // void legs come out of a parlay: divide out their price when it was logged with the leg
  let dec = decOf(b.odds);
  b.legs.forEach((l, i) => { if (st[i] === "void" && l.price != null && b.legs.length > 1) dec /= decOf(l.price); });
  return { status: "won", profit: Math.round(b.stake * (dec - 1) * 100) / 100 };
}
function addBet(legs, odds, stake) {
  const b = loadBets();
  b.push({ id: Date.now().toString(36), at: new Date().toISOString(), season: D.season, week: state.week, odds, stake, legs });
  saveBets(b); renderBets();
}
function renderBets() {
  const bets = loadBets().map((b) => ({ ...b, ...gradeBet(b) }));
  const done = bets.filter((b) => b.status === "won" || b.status === "lost");
  const staked = done.reduce((a, b) => a + b.stake, 0), prof = done.reduce((a, b) => a + b.profit, 0);
  $("betStats").innerHTML = bets.length ? [
    [money(prof), `profit on ${done.length} settled bet${done.length === 1 ? "" : "s"} ($${staked.toLocaleString()} staked${staked ? `, ROI ${(prof / staked * 100).toFixed(1)}%` : ""})`],
    [`${done.filter((b) => b.status === "won").length}–${done.filter((b) => b.status === "lost").length}`, "won–lost"],
    [bets.filter((b) => b.status === "pending").length, "pending"],
  ].map(([v, t]) => `<div class="panel stat"><b class="${typeof v === "string" && v.startsWith("−") ? "lostc" : ""}">${v}</b><span>${t}</span></div>`).join("") : `<p class="note">No bets logged yet. Open a player's report or build a slip and tap Log.</p>`;
  $("betTable").innerHTML = `<tr><th>Bet</th><th>Wk</th><th>Odds</th><th>Stake</th><th>Result</th><th>Profit</th><th></th></tr>` + bets.slice().reverse().map((b) =>
    `<tr><td>${b.legs.map((l) => esc(l.name)).join(" + ")}${b.legs.length > 1 ? ` <span class="sub">${b.legs.length}-leg parlay</span>` : ""}</td><td>${b.week}</td><td>${fmtOdds(b.odds)}</td><td>$${b.stake}</td>
     <td class="${b.status === "won" ? "won" : b.status === "lost" ? "lostc" : "pending"}">${b.status[0].toUpperCase() + b.status.slice(1)}</td><td>${b.status === "won" || b.status === "lost" ? money(b.profit) : "–"}</td>
     <td><button class="chip" data-delbet="${esc(b.id)}" aria-label="Delete bet" style="min-height:28px;padding:2px 10px">×</button></td></tr>`).join("");
  $("betBackup").value = JSON.stringify(loadBets());
}
// ---------- Ask: an expert assistant on Google's free Gemini tier, with this week's numbers as its only source ----------
const GEMINI = "https://generativelanguage.googleapis.com/v1beta";
const askState = { history: [] };
const geminiKey = () => store.get("geminiKey", "");
async function geminiModels(key) {
  // Google's always-current free-tier aliases first; then other plain flash models this key lists. Newer names can be
  // paid-only or retired for new users, so askSend falls through this list on a 404 or 429 and remembers what worked.
  const saved = store.get("geminiModel", "");
  let listed = [];
  try {
    const r = await fetch(`${GEMINI}/models?key=${encodeURIComponent(key)}&pageSize=200`);
    if (r.status === 400 || r.status === 403) throw new Error("That key wasn't accepted. Check it and save it again.");
    listed = ((await r.json()).models || []).filter((m) => (m.supportedGenerationMethods || []).includes("generateContent")).map((m) => m.name);
  } catch (err) { if (/key wasn't/.test(err.message)) throw err; }
  const prefer = ["models/gemini-flash-latest", "models/gemini-flash-lite-latest"];
  const others = listed.filter((n) => /flash/.test(n) && !/image|tts|audio|live|omni|preview|exp|embed/.test(n) && !prefer.includes(n));
  return [...new Set([saved, ...prefer.filter((n) => !listed.length || listed.includes(n)), ...others])].filter(Boolean);
}
function askContext(question) {
  // compact snapshot of the selected week: every priced player plus anyone named in the question
  const rows = (byWeek[state.week] || []);
  const q = question.toLowerCase();
  const named = rows.filter((r) => { const n = (P[r.id]?.name || "").toLowerCase(); const last = n.split(" ").slice(-1)[0]; return n && (q.includes(n) || (last.length > 3 && q.includes(last))); });
  const pool = [...new Set([...rows.slice(0, 70), ...named])];
  const players = pool.map((r) => {
    const o = priceOf(r), sim = simGame(r.g)?.players?.[r.id];
    const k = o != null ? (r.p - implied(o)) / (1 - implied(o)) : null;
    return { name: P[r.id]?.name, pos: P[r.id]?.pos, team: r.t, opp: r.o, home: !!r.h, chance: +(r.p * 100).toFixed(1), fair: fair(r.p),
      fanduel: o != null ? fmtOdds(o) : null, edgePts: o != null ? +((r.p - implied(o)) * 100).toFixed(1) : null, kelly: k != null ? +(k * 100).toFixed(1) : null,
      market: r.mk?.mkt != null ? +(r.mk.mkt * 100).toFixed(1) : null, best: r.mk?.best ? `${fmtOdds(r.mk.best[0])} ${r.mk.best[1]}` : null,
      firstTD: sim ? +(sim.first * 100).toFixed(1) : null, fanduelFirstTD: r.mk?.fd1 != null ? fmtOdds(r.mk.fd1) : null,
      topPlay: !isPlayed() && !topFlag(r), injury: r.inj || null, injuryNote: r.injn || null, returning: !!r.ret, teammateOut: (r.vac || 0) > 0.04, weather: wxCond(r.wx),
      redZoneShare: r.red != null ? +(r.red * 100).toFixed(0) : null, goalLineShare: r.goal != null ? +(r.goal * 100).toFixed(0) : null,
      snapShare: r.snap != null ? +(r.snap * 100).toFixed(0) : null, xTDperGame: r.xtd != null ? +r.xtd.toFixed(2) : null,
      seasonTDs: r.stds | 0, games: r.sg | 0, teamImpliedPts: r.imp != null ? +r.imp.toFixed(1) : null, result: r.td != null ? r.td : undefined };
  });
  const games = D.games.filter((g) => g.week === state.week).map((g) => ({ game: `${g.away} @ ${g.home}`, kickoff: kickoff(g), spread: g.spread, total: g.total, weather: wxText(g) || null }));
  const slip = state.slip.map((id) => P[id]?.name);
  return { sportsbook: state.book, season: D.season, week: state.week, weekStatus: weekInfo[state.week]?.status, pricesPulled: D.odds?.fetched || null, games, players, mySlip: slip };
}
const ASK_SYSTEM = `You are an expert NFL anytime touchdown handicapper inside the NFL TD PowerScore app. Use ONLY the JSON data provided; it is this week's model output. Never invent stats, injuries or prices; if something isn't in the data, say you don't have it.
The user bets at the sportsbook named in the data (field sportsbook); the fanduel field holds that book's price. How to read the data: chance = the model's probability he scores a TD (rushing, receiving, return). fanduel = FanDuel American odds; edgePts = model chance minus FanDuel's implied chance in percentage points; kelly = edge / (1 - implied), the app's ranking that weights edge by how likely he is to score; market = median chance across other sportsbooks (includes book margin, so it runs a few points high); topPlay = passes the app's filters (25%+ chance, 2+ pts edge, no injury tag, not just back, books not 10+ pts below the model). A model chance far above the market often means news the model hasn't seen. firstTD = chance of scoring the game's first TD from 5,000 simulations (runs a bit high: defensive and special-teams TDs aren't included). Same-team players cannibalize each other's TDs (two RBs on one team hit together about 12% less often than multiplied odds); opponents in the same game rise together in shootouts.
Style: direct and practical, like a sharp friend. Lead with the answer, then 2-4 short reasons with the numbers. Compare players side by side when asked. For parlays, prefer legs with positive edge, avoid stacking same-team RBs, and give the combined model chance and fair odds. Keep answers under 180 words unless asked for more. No markdown tables; short lines are fine. Never promise wins; this is not betting advice, and mention bankroll discipline only if the user asks about stake size.`;
function askRender() {
  if (!/github\.io$/.test(location.hostname) && location.protocol !== "file:") {
    // the pinned Claude copy can't reach outside services, so the assistant lives in the live app only
    $("askSetup").hidden = true; $("askForm").hidden = true; $("askChips").hidden = true;
    $("askLog").innerHTML = `<p class="note">The assistant works in the live app: <a href="https://anthonygombos7-stack.github.io/NFL-TD-Model/#ask" style="color:var(--turf)">open it here</a>.</p>`;
    return;
  }
  $("askLog").innerHTML = askState.history.map((m) => `<div class="msg ${m.role === "user" ? "me" : "ai"}">${esc(m.text)}</div>`).join("") || `<p class="note">Ask anything about this week's players.</p>`;
  $("askSetup").hidden = !!geminiKey();
}
async function askSend(question) {
  question = question.trim(); if (!question) return;
  const key = geminiKey(); if (!key) { $("askSetup").hidden = false; $("askKeyMsg").textContent = "Add your free key first."; return; }
  askState.history.push({ role: "user", text: question }, { role: "model", text: "Thinking…" });
  askRender(); $("askInput").value = ""; $("askSend").disabled = true;
  $("askLog").scrollTop = $("askLog").scrollHeight;
  try {
    const models = await geminiModels(key);
    const turns = askState.history.slice(0, -1).slice(-8);
    const contents = turns.map((m, i) => ({ role: m.role, parts: [{ text: i === turns.length - 1 ? `Data (JSON):\n${JSON.stringify(askContext(question))}\n\nQuestion: ${m.text}` : m.text }] }));
    let r, j = {}, limited = false;
    for (const model of models) {
      r = await fetch(`${GEMINI}/${model}:generateContent?key=${encodeURIComponent(key)}`, { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ systemInstruction: { parts: [{ text: ASK_SYSTEM }] }, contents, generationConfig: { temperature: 0.4, maxOutputTokens: 8192 } }) });
      j = await r.json().catch(() => ({}));
      if (r.ok) { store.set("geminiModel", model); break; }
      if (r.status === 429) limited = true;
      if (r.status !== 404 && r.status !== 429 && r.status !== 400) break;
      if (store.get("geminiModel", "") === model) store.set("geminiModel", "");
    }
    if (!r || !r.ok) throw new Error(limited ? "Free-tier limit reached for now. Try again in a minute (or tomorrow if it's the daily limit)." : (j.error?.message || `Gemini error ${r ? r.status : ""}`));
    // Gemini thinks before answering and that thinking shares the output budget, hence the large limit above
    let text = (j.candidates?.[0]?.content?.parts || []).filter((p) => !p.thought).map((p) => p.text || "").join("").trim() || "No answer came back. Try rephrasing.";
    if (j.candidates?.[0]?.finishReason === "MAX_TOKENS") text += "\n\n(Answer cut short. Ask for a shorter version or fewer players.)";
    askState.history[askState.history.length - 1].text = text.replace(/\*\*(.+?)\*\*/g, "$1").replace(/^#+\s*/gm, "");
  } catch (err) {
    askState.history[askState.history.length - 1].text = "⚠ " + (err.message || "Something went wrong.");
  }
  $("askSend").disabled = false; askRender();
  // keep the newest answer in view, starting from its top
  const last = $("askLog").lastElementChild; if (last) $("askLog").scrollTop = last.offsetTop - $("askLog").offsetTop - 8;
}
// ---------- Defense rankings: rank 1 = softest (most allowed), 32 = toughest ----------
const DEF_COLS = {
  all: [["pts", "Pts/g", 1], ["RB", "RB TDs/g", 2], ["WR", "WR TDs/g", 2], ["TE", "TE TDs/g", 2], ["QB", "QB TDs/g", 2], ["rzRate", "RZ TD%", "%"], ["form", "Last 4 TDs/g", 1]],
  RB: [["RB", "RB TDs/g", 2], ["xRB", "RB xTD/g", 2], ["rushEPA", "Rush EPA/play", 3], ["rzRate", "RZ TD%", "%"]],
  WR: [["WR", "WR TDs/g", 2], ["xWR", "WR xTD/g", 2], ["passEPA", "Pass EPA/play", 3], ["rzRate", "RZ TD%", "%"]],
  TE: [["TE", "TE TDs/g", 2], ["xTE", "TE xTD/g", 2], ["passEPA", "Pass EPA/play", 3], ["rzRate", "RZ TD%", "%"]],
  QB: [["QB", "QB TDs/g", 2], ["xQB", "QB xTD/g", 2], ["rushEPA", "Rush EPA/play", 3], ["rzRate", "RZ TD%", "%"]],
  run: [["rushEPA", "Rush EPA/play", 3], ["RB", "RB TDs/g", 2], ["xRB", "RB xTD/g", 2], ["rzTrips", "RZ trips/g", 1]],
  pass: [["passEPA", "Pass EPA/play", 3], ["WR", "WR TDs/g", 2], ["TE", "TE TDs/g", 2], ["rzTrips", "RZ trips/g", 1]],
};
const defState = { view: "all", sort: null };
function renderDefense() {
  const rows = D.defense || []; if (!rows.length) { $("defTable").innerHTML = `<tr><td class="note">No games played yet.</td></tr>`; return; }
  const cols = DEF_COLS[defState.view]; const sortKey = defState.sort && cols.some((c) => c[0] === defState.sort) ? defState.sort : cols[0][0];
  const rank = {}; cols.forEach(([k]) => { const order = rows.filter((r) => r[k] != null).slice().sort((a, b) => b[k] - a[k]); rank[k] = Object.fromEntries(order.map((r, i) => [r.team, i + 1])); });
  const fmt = (v, d) => v == null ? "–" : d === "%" ? pct(v) : v.toFixed(d);
  const opp = {}; D.games.filter((g) => g.week === (D.nextWeek || state.week)).forEach((g) => { opp[g.home] = g.away; opp[g.away] = g.home; });
  const sorted = rows.slice().sort((a, b) => (rank[sortKey][a.team] ?? 99) - (rank[sortKey][b.team] ?? 99));
  $("defTable").innerHTML = `<tr><th>Defense</th>${cols.map(([k, label]) => `<th data-defsort="${k}" ${k === sortKey ? 'aria-sort="ascending"' : ""}>${label}</th>`).join("")}<th>Faces next</th></tr>` +
    sorted.map((r) => `<tr><td>${esc(team(r.team))}</td>${cols.map(([k, , d]) => `<td>${fmt(r[k], d)}<span class="rk">${rank[k][r.team] ?? ""}</span></td>`).join("")}<td>${esc(opp[r.team] || "bye")}</td></tr>`).join("");
}
// ---------- alerts: what changed since you last looked, plus notifications while the app is open ----------
function alertSnapshot(data) {
  const rows = {};
  data.preds.filter((r) => r.w === data.nextWeek).forEach((r) => {
    // alerts follow the sportsbook you picked
    const book = store.get("book", "FanDuel");
    const fd = book === "FanDuel" ? r.fd ?? null : r.mk?.books?.find(([b]) => b === book)?.[1] ?? null;
    const top = fd != null && r.p >= TOP.minChance && !r.inj && !r.ret && !(r.mk?.mkt != null && r.p - r.mk.mkt > TOP.maxModelOverMarket) && r.p - implied(fd) >= TOP.minEdge;
    rows[r.id] = [fd, r.inj || "", top ? 1 : 0, r.p, data.players[r.id]?.name || r.id];
  });
  return { season: data.season, week: data.nextWeek, updated: data.updated, rows };
}
function alertDiff(old, now) {
  if (!old || old.week !== now.week || old.season !== now.season) return [];
  const out = [], watch = new Set(store.get(`slip-${now.season}-${now.week}`, []));
  Object.entries(now.rows).forEach(([id, [fd, inj, top, , who]]) => {
    const was = old.rows[id]; if (!was) return;
    if (top && !was[2]) out.push(`New top play: ${who} at ${fmtOdds(fd)}`);
    if ((top || was[2] || watch.has(id)) && fd != null && was[0] != null && Math.abs(implied(fd) - implied(was[0])) >= 0.03) out.push(`${who} moved from ${fmtOdds(was[0])} to ${fmtOdds(fd)}`);
    if (inj !== was[1] && inj && (was[3] >= 0.2 || watch.has(id))) out.push(`${who} is now listed ${inj}`);
  });
  Object.entries(old.rows).forEach(([id, was]) => { if (!now.rows[id] && (was[3] >= 0.2 || watch.has(id))) out.push(`${was[4]} is off the board (likely ruled out)`); });
  return out;
}
function setupAlerts() {
  let seen = alertSnapshot(D);
  const news = alertDiff(store.get(`alertSeen-${state.book}`, null), seen);
  store.set(`alertSeen-${state.book}`, seen);
  const canNotify = "Notification" in window;
  const draw = () => {
    const on = canNotify && Notification.permission === "granted" && store.get("notify", false);
    $("alerts").innerHTML = (news.length ? `<div class="banner"><b>Since your last visit</b><br>${news.slice(0, 8).map(esc).join("<br>")}${news.length > 8 ? `<br>and ${news.length - 8} more` : ""}</div>` : "") +
      (canNotify ? `<p class="note" style="margin:0 0 10px"><button class="chip" id="notifyBtn" aria-pressed="${on}">${on ? "Alerts on" : "Turn on alerts"}</button> <span>Get notified of new Top plays, price moves and injuries. Works while this tab is open.</span></p>` : "");
  };
  draw();
  $("alerts").addEventListener("click", async (e) => {
    if (e.target.id !== "notifyBtn") return;
    if (store.get("notify", false)) store.set("notify", false);
    else store.set("notify", (await Notification.requestPermission()) === "granted");
    draw();
  });
  setInterval(async () => {
    if (!canNotify || !store.get("notify", false)) return;
    try {
      const s = await (await fetch(`data.js?t=${Date.now()}`)).text();
      const now = alertSnapshot(JSON.parse(s.slice(s.indexOf("{"), s.lastIndexOf("}") + 1)));
      if (now.updated === seen.updated) return;
      const fresh = alertDiff(seen, now);
      seen = now;
      if (!fresh.length) return;
      news.unshift(...fresh); draw();
      new Notification("NFL TD PowerScore", { body: fresh.slice(0, 4).join("\n") });
    } catch (e) { /* offline, or a browser that only allows notifications from a service worker: the banner still updates */ }
  }, 10 * 60 * 1000);
}
// ---------- shareable pick card: drawn on a canvas, shared with the phone's share sheet or downloaded ----------
function shareCard(title, rows, big, bigLabel) {
  const c = document.createElement("canvas"), W = 1080, H = 620 + rows.length * 110;
  c.width = W; c.height = H;
  const x = c.getContext("2d");
  const text = (t, px, py, size, color, weight = 600, align = "left") => { x.font = `${weight} ${size}px system-ui, sans-serif`; x.fillStyle = color; x.textAlign = align; x.fillText(t, px, py, W - 140); };
  x.fillStyle = "#101614"; x.fillRect(0, 0, W, H); x.fillStyle = "#2f7d4f"; x.fillRect(0, 0, W, 16);
  text("NFL TD PowerScore", 70, 110, 52, "#ffffff", 800);
  text(`${D.season} · Week ${state.week} · ${title}`, 70, 165, 32, "#9fb0a8", 500);
  rows.forEach(([who, sub, right], i) => { const y = 270 + i * 110; text(who, 70, y, 46, "#ffffff", 700); text(sub, 70, y + 40, 28, "#9fb0a8", 500); text(right, W - 70, y + 14, 46, "#7fd6a1", 800, "right"); });
  text(big, 70, H - 210, 130, "#7fd6a1", 800); text(bigLabel, 70, H - 150, 32, "#ffffff", 600);
  text("Model estimate, not betting advice. 21+. Gambling problem? Call 1-800-GAMBLER.", 70, H - 55, 28, "#9fb0a8", 500);
  c.toBlob(async (blob) => {
    const file = new File([blob], "td-pick.png", { type: "image/png" });
    try { if (navigator.canShare?.({ files: [file] })) { await navigator.share({ files: [file] }); return; } }
    catch (e) { if (e.name === "AbortError") return; }
    const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = file.name; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  });
}
const cardRow = (r) => [name(r.id), `${P[r.id]?.pos} · ${r.t} ${r.h ? "vs" : "@"} ${r.o}${priceOf(r) != null ? ` · ${state.book} ${fmtOdds(priceOf(r))}` : ""}`, pct(r.p)];
document.addEventListener("click", (e) => {
  const one = e.target.closest("[data-share]");
  if (one) { const r = rowFor(one.dataset.share); if (r) shareCard("Anytime TD", [cardRow(r)], pct(r.p), `chance to score · fair price ${fair(r.p)}`); }
  if (e.target.id === "shareSlip") { const legs = state.slip.map(rowFor).filter(Boolean); if (legs.length && state.slipChance != null) shareCard(`${legs.length}-leg slip`, legs.map(cardRow), pct(state.slipChance, 1), `model chance all hit · fair price ${fair(state.slipChance)}`); }
});
function closeReport() { $("drawer").hidden = true; document.body.style.overflow = ""; }
// ---------- wiring ----------
function renderAll() { renderBoard(); renderSlip(); renderGames(); renderResults(); renderTrack(); renderBets(); renderDefense(); }
function show(view) {
  document.querySelectorAll("#tabs button").forEach((b) => b.setAttribute("aria-selected", b.dataset.view === view));
  ["board", "games", "props", "last", "bets", "defense", "ask", "report"].forEach((v) => { $("view-" + v).hidden = v !== view; });
  document.querySelector(`#tabs [data-view="${view}"]`)?.scrollIntoView({ block: "nearest", inline: "nearest" });
  if (location.hash !== "#" + view) history.replaceState(null, "", "#" + view);
}
function boot() {
  $("sub").textContent = `Fair touchdown odds and the best price across six sportsbooks · ${D.season} season`;
  $("foot").innerHTML = `Data from <a href="https://github.com/nflverse" style="color:inherit">nflverse</a>: play-by-play, schedules, Vegas lines, rosters, injury reports, snap counts, Next Gen Stats and Pro Football Reference advanced stats. Updated ${esc(D.updated)}.<br><b>21+ only.</b> For information and entertainment; not betting advice, and no result is guaranteed. Bet only what you can afford to lose. Gambling problem? Call <a href="tel:18004262537" style="color:inherit"><b>1-800-GAMBLER</b></a>. <a href="legal.html#terms" style="color:inherit">Terms</a> · <a href="legal.html#privacy" style="color:inherit">Privacy</a> · <a href="legal.html#refunds" style="color:inherit">Refunds</a> · <a href="legal.html#responsible" style="color:inherit">Responsible gambling</a><br>© 2026 Anthony Gombos. All rights reserved. The model, code and data on this site may not be copied, redistributed or resold without permission.`;
  loadWeek(); renderWeekOptions(); renderAll(); renderReport(); setupAlerts();
  $("weekFilter").addEventListener("change", (e) => { state.week = +e.target.value; loadWeek(); renderWeekOptions(); renderAll(); });
  $("tabs").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) show(b.dataset.view); });
  $("filters").addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b) return;
    // the three sorted views are one-at-a-time
    const views = ["top", "edgeOnly", "mktOnly", "two"];
    if (views.includes(b.id === "topPlays" ? "top" : b.id === "twoTD" ? "two" : b.id)) {
      const key = b.id === "topPlays" ? "top" : b.id === "twoTD" ? "two" : b.id, on = !state[key];
      views.forEach((v) => { state[v] = false; const el = $(v === "top" ? "topPlays" : v === "two" ? "twoTD" : v); if (el) el.setAttribute("aria-pressed", "false"); });
      state[key] = on; b.setAttribute("aria-pressed", on);
    }
    else if (b.dataset.pos) { state.pos = b.dataset.pos; document.querySelectorAll("[data-pos]").forEach((c) => c.setAttribute("aria-pressed", c === b)); }
    renderBoard();
  });
  const books = [...new Set(["FanDuel", state.book, ...D.preds.flatMap((r) => (r.mk?.books || []).map(([b]) => b))])];
  $("bookFilter").innerHTML = books.map((b) => `<option ${b === state.book ? "selected" : ""}>${esc(b)}</option>`).join("");
  $("bookFilter").addEventListener("change", (e) => { state.book = e.target.value; store.set("book", state.book); state.mktOnly = false; $("mktOnly").setAttribute("aria-pressed", "false"); loadWeek(); renderWeekOptions(); renderAll(); });
  $("gameFilter").addEventListener("change", (e) => { state.game = e.target.value; renderBoard(); });
  $("search").addEventListener("input", (e) => { state.q = e.target.value; renderBoard(); });
  $("csvBtn").addEventListener("click", (e) => { e.stopPropagation(); exportCSV(); });
  $("boardBanner").addEventListener("change", (e) => { if (e.target.id === "bankroll") { store.set("bankroll", Math.max(0, parseFloat(e.target.value) || 0)); renderBoard(); } });
  $("board").addEventListener("change", (e) => {
    const id = e.target.dataset.odds; if (!id) return;
    const o = parseOdds(e.target.value);
    if (o == null) delete state.odds[id]; else state.odds[id] = fmtOdds(o);
    saveOdds(); renderBoard(); renderSlip(); renderGames();
  });
  const toggle = (id) => { state.slip = state.slip.includes(id) ? state.slip.filter((x) => x !== id) : [...state.slip, id]; saveSlip(); renderBoard(); renderSlip(); };
  document.addEventListener("click", (e) => {
    const add = e.target.closest("[data-add]");
    if (add) { toggle(add.dataset.add); return; }
    if (e.target.closest("input, select, label")) return;
    const open = e.target.closest("[data-open]");
    if (open) { openReport(open.dataset.open); return; }
    if (e.target.closest("[data-close]")) closeReport();
  });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("drawer").hidden) closeReport(); });
  // defense tab
  $("defFilters").addEventListener("click", (e) => { const b = e.target.closest("[data-def]"); if (!b) return; defState.view = b.dataset.def; defState.sort = null; document.querySelectorAll("[data-def]").forEach((c) => c.setAttribute("aria-pressed", c === b)); renderDefense(); });
  $("defTable").addEventListener("click", (e) => { const th = e.target.closest("[data-defsort]"); if (th) { defState.sort = th.dataset.defsort; renderDefense(); } });
  // assistant
  askRender();
  $("askForm").addEventListener("submit", (e) => { e.preventDefault(); askSend($("askInput").value); });
  $("askChips").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) askSend(b.textContent); });
  $("askSaveKey").addEventListener("click", () => { const k = $("askKey").value.trim(); if (!k) return; store.set("geminiKey", k); store.set("geminiModel", ""); $("askKey").value = ""; $("askKeyMsg").textContent = "Saved on this device."; askRender(); });
  $("askForget").addEventListener("click", () => { store.set("geminiKey", ""); store.set("geminiModel", ""); askRender(); });
  // logging bets
  document.addEventListener("click", (e) => {
    const single = e.target.closest("[data-logsingle]");
    if (single) {
      const r = rowFor(single.dataset.logsingle), o = parseOdds($("betOdds").value), st = parseFloat($("betStake").value);
      if (!r || o == null || !(st > 0)) { $("betDone").textContent = "Enter the odds and a stake."; return; }
      addBet([{ id: r.id, g: r.g, w: state.week, name: name(r.id), price: o }], o, st);
      $("betDone").textContent = "Logged. See My bets.";
      return;
    }
    if (e.target.id === "logSlip") {
      const legs = state.slip.map(rowFor).filter(Boolean), st = parseFloat($("slipStake").value);
      if (!legs.length || state.slipBook == null || !(st > 0)) { $("slipMsg").textContent = "Enter the parlay price and a stake."; return; }
      addBet(legs.map((r) => ({ id: r.id, g: r.g, w: state.week, name: name(r.id), price: priceOf(r) })), Math.round(state.slipBook), st);
      $("slipMsg").textContent = "Logged. See My bets.";
      return;
    }
    const del = e.target.closest("[data-delbet]");
    if (del) { saveBets(loadBets().filter((b) => b.id !== del.dataset.delbet)); renderBets(); return; }
    if (e.target.id === "betCopy") { $("betBackup").select(); navigator.clipboard?.writeText($("betBackup").value).then(() => ($("betMsg").textContent = "Copied."), () => ($("betMsg").textContent = "Select the text and copy it.")); }
    if (e.target.id === "betRestore") {
      try { const b = JSON.parse($("betBackup").value); if (!Array.isArray(b)) throw 0; const have = new Set(loadBets().map((x) => x.id)); saveBets([...loadBets(), ...b.filter((x) => !have.has(x.id))]); renderBets(); $("betMsg").textContent = "Restored."; }
      catch (err) { $("betMsg").textContent = "That text isn't a backup."; }
    }
  });
  $("slip").addEventListener("click", (e) => {
    const r = e.target.closest("[data-remove]"); if (r) toggle(r.dataset.remove);
    if (e.target.id === "clearSlip") { state.slip = []; state.slipOdds = ""; saveSlip(); renderBoard(); renderSlip(); }
  });
  $("slip").addEventListener("change", (e) => { if (e.target.id === "slipOdds") { const o = parseOdds(e.target.value); state.slipOdds = o == null ? "" : fmtOdds(o); renderSlip(); } });
  const start = location.hash.slice(1);
  show(["board", "games", "props", "last", "bets", "defense", "ask", "report"].includes(start) ? start : "board");
  window.addEventListener("hashchange", () => { const v = location.hash.slice(1); if (["board", "games", "props", "last", "bets", "defense", "ask", "report"].includes(v)) show(v); });
}
boot();
}
