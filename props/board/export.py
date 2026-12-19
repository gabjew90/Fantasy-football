"""Export prop-leg cards as JSON for the visual board. Every card number comes from the
calculator (props.calc build_card / card.compute); the needed-rate curve is the calculator's own
solve_rate at more workloads. Per-game rates are plain history (that game's yards / workload).

Run from the release directory:  python export.py --out legs.json --leg "Bijan Robinson|rush_yds|over" ...
"""
import argparse, json, math, re, sys, time
sys.path.insert(0, ".")
from props.calc import __main__ as M, settings, player, calc, card
from props.calc.checks import DataError
import jobopen

STAT = {"rush_yds": "rush_yds", "receptions": "receptions", "rec_yds": "rec_yds", "pass_yds": "pass_yds"}
WORK = {"rush_yds": "carries", "receptions": "targets", "rec_yds": "targets", "pass_yds": "completions"}


def val(s):
    return None if s is None else {"value": s.value, "status": s.status}


def export(b, name, market, side, s, n_curve=28):
    got = M.build_card(b, name, market, side, season=2026)
    out = {"name": name, "market": market, "side": side, "ready": got["ready"], "line": got["line"],
           "source": got["source"], "md": got["md"], "opp": got.get("opp"), "stub": {k: str(v) for k, v in got["stub"].items()}}
    if not got["ready"]:
        return out
    pl, c = got["pl"], got["c"]
    bet, (one, many), rate_long, k = card.SHOW[market]
    model = player.model(pl, market, s["tuned"], s["fixed"])
    p = c["target_over"] if side == "over" else 1 - c["target_under"]
    chk = calc.solve_rate(model, c["line"], p, c["usual"]) if c["usual"] is not None else None
    if chk is not None and chk.value != c["solutions"][f"rate_needed_{side}"].value:     # same solver, same answer
        raise SystemExit(f"{name}: re-solved rate {chk} differs from the card's")
    sol = c["solutions"][f"needed_{side}"]
    games = []
    for _, r in pl.window.iterrows():
        w, y = int(r[WORK[market]]), float(r[STAT[market]])
        rate = (y / w * k) if w else None              # the card's own scale: k = 100 for a catch rate (#250)
        why = []
        if r.get("backup_qb", False):
            why.append(f"{r['qb_started']} started at QB" if isinstance(r.get("qb_started"), str) else "backup QB started")
        if r.get("fewer_snaps", False):
            why.append("far fewer snaps than usual")
        if r.get("lineup_mark", False) and not why:
            mm = re.search(r"came with (.+?) (playing|out)", got["md"])     # the card's own note names the teammate
            why.append(f"{mm.group(1)} {'played' if mm.group(2) == 'playing' else 'was out'}" if mm else "lineup change")
        games.append(dict(season=int(r["season"]), week=int(r["week"]), game=r["game_id"], work=w, stat=y, rate=rate,
                          cleared=(y > c["line"]) if side == "over" else (y < c["line"]), push=y == c["line"],
                          marked=bool(why), why="; ".join(why), snap_pct=None if r["snap_pct"] != r["snap_pct"] else float(r["snap_pct"])))
    ws = [g["work"] for g in games] + ([sol.value] if sol.status == "ok" else []) + ([c["usual"]] if c["usual"] else [])
    lo, hi = max(1.0, math.floor(min(ws) * 0.6)), math.ceil(max(ws) * 1.15) + 1
    curve = []
    for i in range(n_curve):
        w = lo + (hi - lo) * i / (n_curve - 1)
        r = calc.solve_rate(model, c["line"], p, w)
        curve.append(dict(w=round(w, 3), rate=None if r.value is None else r.value * k, status=calc.side_result(side, r.status)))
    rk = pl.rates[card.RATE_KEY[market]]
    shown = got["shown"]
    bar_shown = card.shown_work(sol.value) if sol.status == "ok" else None
    out.update(
        player=pl.name, team=pl.team, season=pl.season, week=pl.week, bet=bet, unit=[one, many], rate_unit=rate_long,
        reliability=card.TEST_STATUS.get(market), side_price=card.price(c, side),
        bar=val(sol), bar_shown=bar_shown, bar_side=calc.side_result(side, sol.status),
        season_count_n=(math.ceil(bar_shown - 1e-9) if side == "over" else math.floor(bar_shown + 1e-9)) if bar_shown is not None else None,
        usual=c["usual"], usual_games=c["usual_games"],
        rate_assumed=c["rate"] * k, rate_needed=None if c["solutions"][f"rate_needed_{side}"] is None else val(c["solutions"][f"rate_needed_{side}"]),
        rate_needed_shown=None, rate_season=None if rk.season is None else rk.season * k, rate_season_n=rk.season_n,
        rate_baseline=rk.baseline * k, opp_row=shown.get("opp_row"), grades=shown.get("grades"), game_lines=shown.get("game_lines"),
        games=games, curve=curve, k=k)
    try:                                 # history beside the card; an error is shown, never stops the board
        out["job_open_note"] = jobopen.report_note(b, pl.team, pl.season, pl.week)
        out["job_open"] = jobopen.job_open(b, pl.gsis_id, pl.team, pl.position, pl.season, pl.week, market,
                                           int(s["fixed"]["usual_games"]))
    except Exception as ex:  # noqa: BLE001
        out["job_open"] = {"error": f"{type(ex).__name__}: {str(ex)[:80]}"}
    if out["rate_needed"] and out["rate_needed"]["value"] is not None:
        out["rate_needed"]["value"] *= k
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--leg", action="append", required=True, help='"Name|market|side"')
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    s = settings.load()
    b, warn = M._bundle(2026, s["fixed"])
    legs = []
    for spec in a.leg:
        name, market, side = spec.split("|")
        t = time.time()
        try:
            legs.append(export(b, name, market, side, s))
        except (player.NotFound, DataError, SystemExit) as e:     # one bad leg never stops the board
            legs.append({"name": name, "market": market, "side": side, "ready": False, "source": str(e), "md": str(e)})
        print(spec, "ready" if legs[-1].get("ready") else "NOT READY: " + str(legs[-1].get("source"))[:120], f"{time.time() - t:.0f}s")
    json.dump({"warn": warn, "legs": legs, "generated": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())},
              open(a.out, "w"), default=lambda o: None if o != o else (o.item() if hasattr(o, "item") else str(o)))
