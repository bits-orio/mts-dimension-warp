"""Scenario scaffolding on top of rig.py: one Scn is one server session with a result file."""
import json, os, signal, sys, time, traceback
import rig, fx

RESULTS = os.path.join(rig.RUNS, "results")
os.makedirs(RESULTS, exist_ok=True)
WELCOME_CLOSE, PEN_BUTTON = (846, 53), (185, 139)      # 1280x720, UI scale 1


class Scn:
    def __init__(self, name, dlc=False, seed=1, title="", auto_pause=False, probe=False, rev=None):
        self.name, self.title, self.checks, self.obs, self.t0 = name, title, [], {}, time.time()
        self.s = rig.Session(name)
        if os.path.exists(self.s.run):
            import shutil; shutil.rmtree(self.s.run)
        self.s = rig.Session(name)
        self.s.stage(dlc=dlc, rev=rev)      # rev: start on a committed version of the mod instead of the working tree
        self.s.create(seed)
        self.s.server_start(auto_pause=auto_pause)
        self.tl = open(os.path.join(RESULTS, name + "-timeline.jsonl"), "w")
        print(f"== {name}: {title}", flush=True)

    # ---- players -----------------------------------------------------------
    def join(self, player, **kw):
        return self.s.client(player).start(**kw)

    def force_of(self, player):
        return self.s.lua(f'local p = game.get_player("{player}") rcon.print(p and p.force.name or "none")')

    def claim(self, c):
        c.click(*WELCOME_CLOSE); time.sleep(0.6)
        for _ in range(3):
            c.click(*PEN_BUTTON)
            try:
                self.s.wait(lambda: self.force_of(c.player).startswith("team-"), 12, what="claim")
                break
            except TimeoutError:
                pass
        team = self.force_of(c.player)
        if not team.startswith("team-"):
            raise RuntimeError(f"{c.player} never claimed a team")
        self.s.wait(lambda: self.s.state(team).get("surface"), 30, what="home surface")
        time.sleep(1)
        return team

    def research(self, team, *techs):
        names = ", ".join(f'"{t}"' for t in techs)
        self.s.lua(f'local f = game.forces["{team}"] for _, t in ipairs({{{names}}}) do f.technologies[t].researched = true end')

    def queue_red_research(self, team):
        return self.s.lua(f'''local f = game.forces["{team}"] local pick
            for n, t in pairs(f.technologies) do
              if t.enabled and not t.researched and #t.research_unit_ingredients == 1 and t.research_unit_ingredients[1].name == "automation-science-pack" then
                local ok = true for _, p in pairs(t.prerequisites) do if not p.researched then ok = false end end
                if ok and t.research_unit_count >= 100 then pick = n break end end end
            if pick then f.add_research(pick) end rcon.print(tostring(pick))''')

    # ---- time --------------------------------------------------------------
    def snap(self, label, team="team-1", quiet=False):
        st, p = self.s.state(team), fx.probe(self.s, team)
        cur = p["surfaces"].get(st.get("surface") or "", {})
        row = {"label": label, "wall": round(time.time() - self.t0, 1), "tick": st.get("tick"), "state": st, "probe": p}
        self.tl.write(json.dumps(row) + "\n"); self.tl.flush()
        if not quiet:
            t = st.get("timer") or {}
            print(f'  {label:16s} tick={st.get("tick")} warp={t.get("warp")} evict={t.get("evict")} dock={t.get("dock")} docked={st.get("docked")} paused={st.get("paused")} '
                  f'online={st.get("online")} surf={st.get("surface")} ents={cur.get("entities")} enemies={cur.get("enemies")} poll={round(cur.get("pollution", 0))} '
                  f'gears={p["gears"]} plates={p["plates"]} kills={p["kills"]} res={p["research"] and round(p["research"]["progress"], 4)}', flush=True)
        return row

    def ff(self, until, speed=20, max_game_s=3600, every=1.0, label="ff", team="team-1", snap_every=30):
        """Fast-forwards (no clients should be connected) until until(state) is true. Returns game seconds passed."""
        start = self.s.state(team)["tick"]
        self.s.lua(f"game.speed = {speed}")
        last = start
        try:
            while True:
                st = self.s.state(team)
                if st["tick"] - last >= snap_every * 60:
                    self.snap(label, team); last = st["tick"]
                if until(st):
                    break
                if st["tick"] - start > max_game_s * 60:
                    raise TimeoutError(f"{label}: not reached in {max_game_s} game seconds")
                time.sleep(every)
        finally:
            self.s.lua("game.speed = 1")
        return (self.s.state(team)["tick"] - start) / 60

    # ---- results -----------------------------------------------------------
    def check(self, key, ok, detail=""):
        self.checks.append({"key": key, "ok": bool(ok), "detail": str(detail)})
        print(f'  {"PASS" if ok else "FAIL"} {key}: {detail}', flush=True)
        return ok

    def note(self, key, value):
        self.obs[key] = value
        print(f"  OBS  {key}: {json.dumps(value)[:600]}", flush=True)

    def errors(self):
        pat = r"Error|error while|stack traceback|non-recoverable|desync|not identical|handler .* failed|switched off"
        out = [l for l in self.s.log_lines(pat) if "_TEST " not in l and "Got EOF on stdin" not in l]
        for p, m in self.s.meta["clients"].items():
            n = m.get("launches", 0)
            for i in range(1, n + 1):
                f = os.path.join(self.s.run, "client-" + p, f"client-{i}.log")
                if os.path.exists(f):
                    out += [f"[{p}#{i}] " + l.rstrip() for l in open(f, errors="replace") if __import__("re").search(pat, l)]
        return out

    def finish(self, error=None):
        errs = []
        try:
            errs = self.errors()
        except Exception as e:
            errs = ["could not read logs: " + str(e)]
        self.check("no-script-or-engine-errors", not errs, "; ".join(errs[:4]) or "server and client logs are clean")
        res = {"name": self.name, "title": self.title, "checks": self.checks, "obs": self.obs, "error": error,
               "seconds": round(time.time() - self.t0), "rev": self.s.meta.get("rev"), "dlc": self.s.meta.get("dlc")}
        json.dump(res, open(os.path.join(RESULTS, self.name + ".json"), "w"), indent=1)
        try:
            self.s.down()
        except Exception as e:
            print("  cleanup problem:", e)
        fails = [c["key"] for c in self.checks if not c["ok"]]
        print(f'== {self.name} done in {res["seconds"]}s: {len(self.checks) - len(fails)} pass, {len(fails)} fail {fails} {("ERROR " + error) if error else ""}', flush=True)
        return not fails and not error


class Stopped(Exception):
    """The runner was told to stop (SIGTERM, Ctrl+C): clean up and leave."""


def _stop(*_):
    raise Stopped("stopped by a signal")


def run(name, fn, **kw):
    """One scenario from start to cleanup. True when every check passed and nothing died."""
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    sc = None
    try:
        sc = Scn(name, **kw)
        fn(sc)
        return sc.finish()
    except Exception:
        err = traceback.format_exc()
        print(err, flush=True)
        signal.signal(signal.SIGTERM, signal.SIG_IGN)       # the cleanup below must finish
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        if sc:
            sc.finish(error=err.strip().splitlines()[-1])
        else:
            rig.Session(name).down()
        return False
