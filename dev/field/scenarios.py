#!/usr/bin/python3
"""MDW offline / docking scenarios. usage: scenarios.py NAME   (see SCENARIOS at the bottom)"""
import json, os, sys, time
import rig, fx, scn

RESUME_BTN = (524, 349)          # "Resume warp" in the dock prompt, 1280x720 UI scale 1


def press_resume(sc, c, team, wait=1.0):
    """Clicks the resume button of the dock window. The window is centred and as tall as its text, which differs
    by dock and by language, so the button is looked for: first where it usually is, then on down the window.
    Every click before the hit lands on the window's text, which does nothing."""
    for y in (399, 379, 419, 359, 439, 349, 459) + tuple(range(473, 640, 14)):
        c.click(505, y); time.sleep(wait)
        st = sc.s.state(team)
        if st["resume_chosen"] or not st["docked"]:
            return True
    return False
IGNORE = ("mts-alert-anchor", "character")


def setup_team(sc, base="starter", techs=("warp-generator-1", "warp-platform-size-1"), player="alice"):
    c = sc.join(player)
    team = sc.claim(c)
    sc.s.lua(f'game.get_player("{player}").admin = true')
    if techs:
        sc.research(team, *techs)
    time.sleep(1.5)
    if base == "starter":
        sc.note("base-built", fx.base(sc.s, team))
    elif base == "fort":
        sc.note("base-built", fx.fort(sc.s, team))
    if base:
        sc.note("research-queued", sc.queue_red_research(team))
    return c, team


def real(census):
    """Team entities that a player built (drops MTS/MDW helper entities and bodies)."""
    out = {}
    for surf, names in census.items():
        for n, c in names.items():
            if n in IGNORE or n.startswith("dw-") or n.startswith("mts-"):
                continue
            out[n] = out.get(n, 0) + c
    return out


def cur(row):
    return row["probe"]["surfaces"].get(row["state"]["surface"], {})


def member(row, name="alice"):
    return row["probe"]["members"].get(name, {})


def inventory(sc, player="alice"):
    return sc.s.js(f'''local p = game.get_player("{player}")
        local out = {{connected = p.connected, surface = p.physical_surface.name, x = p.physical_position.x, y = p.physical_position.y, items = {{}}}}
        local body = p.character
        if not body then
            for _, su in pairs(game.surfaces) do
                for _, ch in pairs(su.find_entities_filtered{{type = "character"}}) do
                    if ch.associated_player == p then body = ch end
                end
            end
        end
        out.body = body and {{surface = body.surface.name, x = body.position.x, y = body.position.y, health = body.health}} or false
        if body then
            for _, inv in pairs({{defines.inventory.character_main, defines.inventory.character_guns, defines.inventory.character_ammo, defines.inventory.character_armor}}) do
                local i = body.get_inventory(inv)
                if i then for _, it in pairs(i.get_contents()) do out.items[it.name] = (out.items[it.name] or 0) + it.count end end
            end
        end
        return out''')


def offline_basics(sc, c, team):
    """The member leaves; what still runs in the first seconds, at normal speed."""
    time.sleep(6)
    on = sc.snap("online", team)
    c.stop()
    time.sleep(1.5)
    a = sc.snap("offline+0s", team)
    time.sleep(12)
    b = sc.snap("offline+12s", team)
    sc.check("team-counts-as-offline", a["state"]["online"] is False, f'is_team_online={a["state"]["online"]}')
    sc.check("offline-team-is-not-paused", b["state"]["paused"] is False, f'is_team_paused={b["state"]["paused"]}')
    ta, tb = a["state"]["timer"].get("warp"), b["state"]["timer"].get("warp")
    if ta is not None and a["state"]["timer"].get("active"):
        sc.check("warp-timer-keeps-running-offline", tb < ta, f"timer {ta}s -> {tb}s over 12 s offline")
    return on, a, b


def left_the_dock(sc, team, before, tag):
    """Checks after the base has left its dock. A dock under the offline rule holds the world the base left
    (before["held"]): Resume lands back on it and nothing of a warp happens. Any other dock stands for a warp."""
    after = sc.s.state(team)
    if before["held"]:
        sc.check(f"{tag}-lands-back-on-the-same-world", after["surface"] == before["held"] and after["number"] == before["number"],
                 f'left {before["held"]} at warp {before["number"]}, now on {after["surface"]} at warp {after["number"]}')
        t0, t1 = before["timer"]["warp"], after["timer"]["warp"]
        sc.check(f"{tag}-warp-timer-runs-on-from-where-it-stopped", t0 - 6 <= t1 <= t0, f"timer {t0}s when docked, {t1}s after landing (of {after['timer']['base']}s)")
        sc.check(f"{tag}-nothing-is-held-any-more", after["held"] is False, f'held={after["held"]}')
    else:
        sc.check(f"{tag}-warp-number-advances", after["number"] == before["number"] + 1, f'warp {before["number"]} -> {after["number"]}, now on {after["surface"]}')
        sc.check(f"{tag}-timer-reset-to-full", after["timer"]["warp"] >= after["timer"]["base"] - 15, f'timer {after["timer"]["warp"]}s of {after["timer"]["base"]}s')
    sc.check(f"{tag}-team-live-after-arrival", after["paused"] is False and after["online"] is True, f'paused={after["paused"]} online={after["online"]}')
    surfs = surfaces(sc)
    sc.check(f"{tag}-dock-surface-removed", not any(n.startswith(f"mdw-{team}-dock") for n in surfs), ", ".join(surfs))
    return after


def rejoin_and_resume(sc, team, player="alice", tag="rejoin"):
    c = sc.join(player)
    time.sleep(3)
    c.shot(os.path.join(scn.RESULTS, f"{sc.name}-{tag}-prompt.png"))
    before = sc.s.state(team)
    press_resume(sc, c, team)
    time.sleep(2.5)
    st = sc.s.state(team)
    sc.check(f"{tag}-resume-click-registers", st["resume_chosen"] is True or not st["docked"], f'resume_chosen={st["resume_chosen"]} dock timer={st["timer"].get("dock")}')
    t0 = time.time()
    sc.s.wait(lambda: not sc.s.state(team)["docked"], 60, what="the base to leave the dock")
    took = time.time() - t0 + 2.5
    time.sleep(2)
    c.shot(os.path.join(scn.RESULTS, f"{sc.name}-{tag}-arrived.png"))
    sc.check(f"{tag}-arrives-about-20s-after-resume", 14 <= took <= 32, f"{took:.0f} s from the click to arrival")
    return c, left_the_dock(sc, team, before, tag)


# ---------------------------------------------------------------------------------------------
def planet_offline(sc, base):
    """Everyone logs off on a planet with ~14 of 15 minutes left; the timer runs out; the base docks."""
    c, team = setup_team(sc, base)
    c0 = real(fx.census(sc.s, team))
    inv0 = inventory(sc)
    sc.note("built", c0)
    on, a, b = offline_basics(sc, c, team)
    sc.check("production-continues-offline", b["probe"]["gears"] > a["probe"]["gears"], f'gears made {a["probe"]["gears"]} -> {b["probe"]["gears"]} in 12 s offline')
    ra, rb = a["probe"]["research"], b["probe"]["research"]
    sc.check("research-continues-offline", bool(ra and rb and rb["progress"] > ra["progress"]), f"{ra} -> {rb}")
    start_tick, left = a["state"]["tick"], a["state"]["timer"]["warp"]
    total0 = sum(c0.values())
    first_loss = all_lost = None
    rows = []
    sc.s.lua("game.speed = 20")
    try:
        while True:
            r = sc.snap("offline", team, quiet=len(rows) % 4 != 0)
            rows.append(r)
            t = (r["state"]["tick"] - start_tick) / 60
            ents = cur(r).get("entities", 0)
            if r["state"]["docked"]:
                break
            if first_loss is None and ents < cur(a).get("entities", 0):
                first_loss = t
            if all_lost is None and ents <= 1:
                all_lost = t
            if t > left + 120:
                break
            time.sleep(1.5)
    finally:
        sc.s.lua("game.speed = 1")
    d = sc.snap("docked", team)
    st = d["state"]
    t_dock = (st["tick"] - start_tick) / 60
    sc.check("docks-when-timer-expires-offline", st["docked"] is True, f'docked={st["docked"]} after {t_dock:.0f} game seconds offline (timer had {left}s left), surface {st["surface"]}')
    sc.check("no-warp-to-a-new-planet-while-offline", st["number"] == a["state"]["number"], f'warp number stayed {st["number"]}')
    sc.check("dock-pauses-the-team", st["paused"] is True, f'is_team_paused={st["paused"]}')
    dk = cur(d)
    sc.check("dock-has-no-enemies", dk.get("enemies") == 0, f'{dk.get("enemies")} enemy entities on the dock')
    sc.note("enemies-on-planet-peak", max(cur(r).get("enemies", 0) for r in rows))
    sc.note("pollution-on-planet-peak", round(max(cur(r).get("pollution", 0) for r in rows)))
    sc.note("kills-by-team-while-offline", max(r["probe"]["kills"] for r in rows))
    c1 = real(fx.census(sc.s, team))
    lost = {n: c0[n] - c1.get(n, 0) for n in c0 if c0[n] - c1.get(n, 0) > 0}
    sc.note("survivors-on-dock", c1)
    sc.note("lost-before-dock", lost)
    sc.note("first-loss-game-seconds-after-logoff", first_loss)
    sc.note("everything-lost-game-seconds-after-logoff", all_lost)
    sc.check("base-survives-until-the-dock", sum(lost.values()) == 0, f"{sum(lost.values())} of {total0} buildings destroyed before docking: {lost}")
    sc.note("enemies-on-dock", enemies_on(sc, st["surface"]))
    pre = [r for r in rows if not r["state"]["docked"]][-1]
    sc.note("power-just-before-dock", {k: cur(pre).get(k) for k in ("accumulator", "steam-engine", "storage-tank")})
    return team, c0, d, rows


def enemies_on(sc, surface):
    return sc.s.js(f'''local s = game.surfaces["{surface}"] local o = {{}}
        if s then for _, e in pairs(s.find_entities_filtered{{force = "enemy"}}) do
            o[#o + 1] = {{name = e.name, type = e.type, x = math.floor(e.position.x), y = math.floor(e.position.y)}} end end
        return o''')


def health_of(sc, player="alice"):
    return sc.s.js(f'local p = game.get_player("{player}") return {{health = p.character and p.character.health or -1, surface = p.physical_surface.name}}')


def a_starter(sc):
    team, c0, d, rows = planet_offline(sc, "starter")
    stow = enemies_on(sc, d["state"]["surface"])
    # the member returns and looks around for 25 s before pressing Resume
    c = sc.join("alice")
    time.sleep(2)
    c.shot(os.path.join(scn.RESULTS, f"{sc.name}-return.png"))
    hp = []
    for _ in range(12):
        hp.append(health_of(sc)["health"]); time.sleep(2)
    sc.note("returning-member-health-on-dock", hp)
    sc.check("dock-is-safe-for-the-returning-member", min(hp) >= 250 and not stow, f"{len(stow)} enemies came along to the dock; member health over 24 s on the dock: {hp}")
    inv = inventory(sc)
    sc.note("member-after-return", inv)
    c.stop()
    time.sleep(1)
    c, after = rejoin_and_resume(sc, team)
    time.sleep(3)
    sc.note("enemies-near-platform-after-arrival", len([e for e in enemies_on(sc, after["surface"]) if abs(e["x"]) < 14 and abs(e["y"]) < 14]))


def a_none(sc):
    """No defences at all: only the bare platform and the logged-off body."""
    c, team = setup_team(sc, None)
    inv0 = inventory(sc)
    on, a, b = offline_basics(sc, c, team)
    start = a["state"]["tick"]
    secs = sc.ff(lambda st: st["docked"], speed=20, max_game_s=1100, label="offline", team=team)
    d = sc.snap("docked", team)
    sc.check("docks-when-timer-expires-offline", d["state"]["docked"], f"after {secs:.0f} game seconds")
    sc.note("enemies-on-dock", enemies_on(sc, d["state"]["surface"]))
    c = sc.join("alice")
    time.sleep(3)
    inv1 = inventory(sc)
    sc.note("member-before-logoff", inv0)
    sc.note("member-after-return", inv1)
    sc.check("returning-member-keeps-inventory", inv1["items"] == inv0["items"] and bool(inv1["body"]), f'{inv1["items"]}')


def a_fort(sc):
    """A well defended base survives the wait, docks intact; then a long stay, the return and the resume."""
    team, c0, d, rows = planet_offline(sc, "fort")
    dk = cur(d)
    acc = dk.get("accumulator")
    eng = dk.get("steam-engine")
    sc.check("dock-cuts-power", bool(acc) and acc["energy"] == 0 and dk.get("solar_mult") == 0 and bool(eng) and eng["disabled"] == eng["n"],
             f'accumulators {acc}, steam engines {eng}, solar multiplier {dk.get("solar_mult")}')
    # one game hour docked, nobody online
    before = sc.snap("dock-stay-0", team)
    cen_b = real(fx.census(sc.s, team))
    sc.ff(lambda st: st["tick"] - before["state"]["tick"] >= 3600 * 60, speed=40, max_game_s=4000, label="dock-stay", team=team, snap_every=600)
    after = sc.snap("dock-stay-60min", team)
    cen_a = real(fx.census(sc.s, team))
    sc.check("dock-1h-still-docked-and-paused", after["state"]["docked"] and after["state"]["paused"], f'docked={after["state"]["docked"]} paused={after["state"]["paused"]}')
    sc.check("dock-1h-no-buildings-lost", cen_a == cen_b, f"{sum(cen_b.values())} -> {sum(cen_a.values())} buildings")
    sc.check("dock-1h-no-electric-production", after["probe"]["gears"] == before["probe"]["gears"], f'gears {before["probe"]["gears"]} -> {after["probe"]["gears"]}')
    rb, ra = before["probe"]["research"], after["probe"]["research"]
    sc.check("dock-1h-research-frozen", rb == ra, f"{rb} -> {ra}")
    sc.note("dock-1h-burner-furnace-plates", [before["probe"]["plates"], after["probe"]["plates"]])
    sc.check("dock-1h-no-enemies", cur(after).get("enemies") == 0, f'{cur(after).get("enemies")} enemies')
    sc.check("dock-1h-no-pollution", cur(after).get("pollution", 0) < 1, f'pollution {cur(after).get("pollution")}')
    sc.check("dock-1h-no-chunk-growth", cur(after).get("chunks") == cur(before).get("chunks"), f'chunks {cur(before).get("chunks")} -> {cur(after).get("chunks")}')
    sc.check("dock-1h-timer-does-not-run", after["state"]["timer"]["warp"] == before["state"]["timer"]["warp"], f'timer {before["state"]["timer"]["warp"]} -> {after["state"]["timer"]["warp"]}')
    c, st = rejoin_and_resume(sc, team)
    time.sleep(3)
    live = sc.snap("arrived", team)
    cen_l = real(fx.census(sc.s, team))
    sc.check("arrival-base-intact", cen_l == cen_a, f"{sum(cen_a.values())} -> {sum(cen_l.values())} buildings")
    acc = cur(live).get("accumulator")
    pre = [r for r in rows if not r["state"]["docked"]][-1]
    acc0 = cur(pre).get("accumulator") or {"energy": 0}
    eng = cur(live).get("steam-engine")
    sc.check("arrival-power-restored", bool(acc) and abs(acc["energy"] - acc0["energy"]) <= 0.25 * max(acc0["energy"], 1) + 200000 and cur(live).get("solar_mult") == 1 and bool(eng) and eng["disabled"] == 0,
             f'accumulator charge before dock {acc0["energy"]}, after arrival {acc and acc["energy"]}; steam engines switched off: {eng and eng["disabled"]}; solar multiplier {cur(live).get("solar_mult")}')
    sc.note("member-after-return", inventory(sc))
    time.sleep(10)
    live2 = sc.snap("arrived+10s", team)
    sc.check("arrival-production-restarts", live2["probe"]["gears"] > 0, f'gears on the new world: {live2["probe"]["gears"]}')


def dock_quick(sc, team, c, seconds=25):
    """The member leaves; the timer is cut to a few seconds so the dock comes at once (base untouched)."""
    c.stop()
    time.sleep(1)
    sc.s.lua(f'storage.teams["{team}"].timer.warp = {seconds}', "mdw")
    sc.s.wait(lambda: sc.s.state(team)["docked"], seconds + 40, what="dock")
    time.sleep(1)
    return sc.snap("docked", team)


def a_evict(sc):
    """A team that never researched the warp generator: its 30-minute grace runs out while it is offline. The warp
    clock starts by itself and nothing warps; the offline rule then docks the base a minute later, its world held."""
    c, team = setup_team(sc, None, techs=())
    st0 = sc.s.state(team)
    sc.note("timer-at-team-start", st0["timer"])
    on, a, b = offline_basics(sc, c, team)
    ea, eb = a["state"]["timer"].get("evict"), b["state"]["timer"].get("evict")
    sc.check("grace-keeps-running-offline", eb is not None and ea is not None and eb < ea, f"{ea}s -> {eb}s over 12 s offline")
    secs = sc.ff(lambda st: st["docked"] or st["number"] > 0, speed=30, max_game_s=2100, label="offline", team=team, snap_every=300)
    st = sc.snap("after-grace", team)["state"]
    sc.check("grace-end-starts-the-clock-instead-of-warping", st["number"] == 0 and st["timer"]["active"] is True and st["timer"].get("evict") is None,
             f'warp number {st["number"]}, timer.active={st["timer"]["active"]}, evict={st["timer"].get("evict")} after {secs:.0f} game seconds offline')
    base = st["timer"]["base"]
    sc.check("offline-team-docks-a-minute-later-its-world-held", st["docked"] and st["held"] == st0["surface"] and base - 68 <= st["timer"]["warp"] <= base - 56,
             f'docked={st["docked"]}, world held: {st["held"]}, warp timer stopped at {st["timer"]["warp"]} s of {base} s')
    c, st = rejoin_and_resume(sc, team)
    sc.note("timer-after-the-return", st["timer"])
    sc.check("first-warp-still-most-of-an-interval-away", st["number"] == 0 and st["timer"]["warp"] >= base - 80, f'warp number {st["number"]}, warp timer {st["timer"]["warp"]} s')


def b_leave_mid_resume(sc):
    """Docked; the member returns, presses Resume, and disconnects during the 20 second countdown."""
    c, team = setup_team(sc, "starter")
    cen0 = real(fx.census(sc.s, team))
    dock_quick(sc, team, c)
    c = sc.join("alice")
    time.sleep(3)
    press_resume(sc, c, team)
    time.sleep(6)
    mid = sc.snap("resuming", team)
    sc.check("resume-thaws-power-during-countdown", mid["state"]["paused"] is False and mid["state"]["timer"].get("dock") is not None, f'paused={mid["state"]["paused"]} countdown={mid["state"]["timer"].get("dock")}')
    c.stop()
    time.sleep(3)
    r = sc.snap("left-mid-resume", team)
    st = r["state"]
    sc.check("leaving-mid-resume-stays-docked", st["docked"] is True and st["number"] == mid["state"]["number"], f'docked={st["docked"]} warp number={st["number"]}')
    sc.check("leaving-mid-resume-refreezes", st["paused"] is True and st["resume_chosen"] is False and st["timer"].get("dock") is None, f'paused={st["paused"]} resume_chosen={st["resume_chosen"]} countdown={st["timer"].get("dock")}')
    sc.ff(lambda s_: s_["tick"] - st["tick"] >= 900 * 60, speed=40, max_game_s=1000, label="docked-again", team=team, snap_every=300)
    r2 = sc.snap("15min-later", team)
    sc.check("refrozen-dock-holds-15min", r2["state"]["docked"] and r2["state"]["paused"] and real(fx.census(sc.s, team)) == cen0, f'docked={r2["state"]["docked"]} paused={r2["state"]["paused"]}')
    c, after = rejoin_and_resume(sc, team, tag="second-return")
    sc.check("base-intact-after-second-return", real(fx.census(sc.s, team)) == cen0, f"{sum(cen0.values())} buildings")


def b_restart_update(sc):
    """Docked; the server saves and restarts with a newer Multi-Team Support."""
    c, team = setup_team(sc, "starter")
    cen0 = real(fx.census(sc.s, team))
    d = dock_quick(sc, team, c)
    sc.s.server_stop()
    info = os.path.join(sc.s.run, "mods", "multi-team-support", "info.json")
    j = json.load(open(info))
    old = j["version"]
    v = old.split("."); v[-1] = str(int(v[-1]) + 1); j["version"] = ".".join(v)
    json.dump(j, open(info, "w"), indent=2)
    sc.note("mod-update", f'multi-team-support {old} -> {j["version"]}')
    sc.s.server_start(sc.s.meta["save"])
    time.sleep(2)
    r = sc.snap("after-restart", team)
    st = r["state"]
    sc.check("restart-still-docked", st["docked"] is True and st["surface"] == d["state"]["surface"], f'docked={st["docked"]} on {st["surface"]}')
    sc.check("restart-still-paused", st["paused"] is True, f'is_team_paused={st["paused"]}')
    acc = cur(r).get("accumulator")
    sc.check("restart-base-still-frozen", bool(acc) and acc["energy"] == 0 and cur(r).get("solar_mult") == 0, f'accumulators {acc} solar multiplier {cur(r).get("solar_mult")}')
    time.sleep(10)
    r2 = sc.snap("after-restart+10s", team)
    sc.check("restart-stays-frozen", r2["state"]["docked"] and r2["state"]["paused"], f'docked={r2["state"]["docked"]} paused={r2["state"]["paused"]}')
    c, after = rejoin_and_resume(sc, team)
    time.sleep(2)
    live = sc.snap("arrived", team)
    sc.check("base-intact-after-update", real(fx.census(sc.s, team)) == cen0, f"{sum(cen0.values())} buildings")
    acc = cur(live).get("accumulator")
    sc.check("power-restored-after-update", bool(acc) and acc["energy"] > 0, f"accumulators {acc}")


def surfaces(sc):
    return sc.s.js('local o = {} for _, s in pairs(game.surfaces) do o[#o + 1] = s.name end return o')


def c_disband_docked(sc):
    """A docked, fully offline team is disbanded (what an admin clean-up or MTS's inactivity reaper does)."""
    c, team = setup_team(sc, "starter")
    world = sc.s.state(team)["surface"]
    c.stop(); time.sleep(1)
    sc.s.wait(lambda: sc.s.state(team)["docked"], 120, what="the dock under the offline rule")
    time.sleep(1)
    st = sc.snap("docked", team)["state"]
    before = surfaces(sc)
    sc.check("docked-with-its-world-held", st["held"] == world and world in before and st["surface"] in before, f'on {st["surface"]}, held: {st["held"]}')
    sc.s.lua(f'remote.call("mts-v1", "disband_team", "{team}", {{quiet = true}})')
    time.sleep(3)
    after = surfaces(sc)
    sc.note("surfaces-before", before); sc.note("surfaces-after", after)
    sc.check("disband-removes-team-surfaces", not any(n.startswith("mdw-") for n in after), ", ".join(after))
    st = sc.s.state(team)
    sc.check("disband-drops-warp-state", st.get("missing") is True, json.dumps(st)[:200])
    paused = sc.s.lua(f'rcon.print(tostring(remote.call("mts-v1", "is_team_paused", "{team}")))')
    sc.check("disband-clears-pause", paused == "false", f"is_team_paused={paused}")
    # the same player comes back and starts over in the recycled slot
    c = sc.join("alice")
    time.sleep(2)
    c.shot(os.path.join(scn.RESULTS, f"{sc.name}-back-in-pen.png"))
    sc.check("disbanded-member-returns-to-the-pen", sc.force_of("alice") == "spectator", f'force={sc.force_of("alice")}')
    team2 = sc.claim(c)
    time.sleep(2)
    st2 = sc.s.state(team2)
    sc.note("new-team", team2)
    sc.check("new-team-in-recycled-slot-starts-clean", st2["docked"] is False and st2["paused"] is False and st2["number"] == 0 and st2["timer"]["active"] is False,
             f'{team2}: docked={st2["docked"]} paused={st2["paused"]} warp number={st2["number"]} timer={st2["timer"]}')
    c.shot(os.path.join(scn.RESULTS, f"{sc.name}-new-team.png"))
    time.sleep(5)
    st3 = sc.s.state(team2)
    sc.check("new-team-not-paused-after-5s", st3["paused"] is False and st3["docked"] is False, f'paused={st3["paused"]} docked={st3["docked"]}')


def a_online_idle(sc):
    """Control: the same starter base and the same wait, but the member stays connected and idle."""
    c, team = setup_team(sc, "starter")
    c0 = real(fx.census(sc.s, team))
    time.sleep(5)
    a = sc.snap("online", team)
    start, left = a["state"]["tick"], a["state"]["timer"]["warp"]
    sc.s.lua("game.speed = 3")
    rows, first_loss, all_lost = [], None, None
    try:
        while True:
            r = sc.snap("online-idle", team, quiet=len(rows) % 6 != 0)
            rows.append(r)
            t = (r["state"]["tick"] - start) / 60
            ents = cur(r).get("entities", 0)
            if r["state"]["number"] > 0 or r["state"]["docked"]:
                break
            if first_loss is None and ents < cur(a).get("entities", 0):
                first_loss = t
            if t > left + 120:
                break
            time.sleep(4)
    finally:
        sc.s.lua("game.speed = 1")
    time.sleep(2)
    d = sc.snap("after-timer", team)
    st = d["state"]
    sc.check("online-team-warps-normally", st["number"] == 1 and st["docked"] is False, f'warp number {st["number"]}, docked={st["docked"]}, now on {st["surface"]}')
    c1 = real(fx.census(sc.s, team))
    lost = {n: c0[n] - c1.get(n, 0) for n in c0 if c0[n] - c1.get(n, 0) > 0}
    sc.note("lost-while-online-and-idle", lost)
    sc.note("first-loss-game-seconds", first_loss)
    sc.note("enemies-on-planet-peak", max(cur(r).get("enemies", 0) for r in rows))
    sc.note("member", inventory(sc))
    sc.check("idle-online-base-survives-the-same-wait", sum(lost.values()) == 0, f"{sum(lost.values())} of {sum(c0.values())} buildings destroyed with the member online but idle: {lost}")
    sc.note("enemies-near-platform-after-warp", len([e for e in enemies_on(sc, st["surface"]) if abs(e["x"]) < 14 and abs(e["y"]) < 14]))


def warp_n(sc, team, n):
    """n normal warps with a member online (the timer is run out each time)."""
    for i in range(n):
        before = sc.s.state(team)["number"]
        sc.s.lua(f'storage.teams["{team}"].timer.warp = 1', "mdw")
        sc.s.wait(lambda: sc.s.state(team)["number"] > before, 20, what=f"warp {i + 1}")
        time.sleep(1.2)


def a_fort_long(sc):
    """Mid game: warp 6, warp generator 3 (35 minute timer), well defended base, everyone logs off on arrival."""
    c = sc.join("alice")
    team = sc.claim(c)
    sc.research(team, "warp-generator-1", "warp-platform-size-1")
    time.sleep(1)
    warp_n(sc, team, 6)
    sc.research(team, "warp-generator-1-5", "warp-generator-2", "warp-generator-2-5", "warp-generator-3")
    sc.s.lua(f'local t = storage.teams["{team}"].timer t.warp = t.base', "mdw")
    time.sleep(1)
    st = sc.s.state(team)
    sc.note("state-before-logoff", {"warp_number": st["number"], "timer": st["timer"], "surface": st["surface"]})
    sc.note("evolution", sc.s.js(f'return game.forces.enemy.get_evolution_factor("{st["surface"]}")'))
    sc.note("base-built", fx.fort(sc.s, team))
    c0 = real(fx.census(sc.s, team))
    time.sleep(3)
    c.stop()
    time.sleep(1)
    a = sc.snap("offline+0s", team)
    start, left = a["state"]["tick"], a["state"]["timer"]["warp"]
    rows, first_loss, half_lost = [], None, None
    total0 = cur(a).get("entities", 0)
    sc.s.lua("game.speed = 30")
    try:
        while True:
            r = sc.snap("offline", team, quiet=len(rows) % 5 != 0)
            rows.append(r)
            t = (r["state"]["tick"] - start) / 60
            ents = cur(r).get("entities", 0)
            if r["state"]["docked"]:
                break
            if first_loss is None and ents < total0:
                first_loss = t
            if half_lost is None and ents < total0 / 2:
                half_lost = t
            if t > left + 180:
                break
            time.sleep(1.5)
    finally:
        sc.s.lua("game.speed = 1")
    d = sc.snap("docked", team)
    sc.check("docks-when-35min-timer-expires-offline", d["state"]["docked"], f'docked={d["state"]["docked"]} after {(d["state"]["tick"] - start) / 60:.0f} game seconds')
    c1 = real(fx.census(sc.s, team))
    lost = {n: c0[n] - c1.get(n, 0) for n in c0 if c0[n] - c1.get(n, 0) > 0}
    sc.note("lost-before-dock", lost)
    sc.note("survivors-on-dock", c1)
    sc.note("first-loss-game-seconds-after-logoff", first_loss)
    sc.note("half-lost-game-seconds-after-logoff", half_lost)
    sc.note("enemies-on-planet-peak", max(cur(r).get("enemies", 0) for r in rows))
    sc.note("kills-by-team-while-offline", max(r["probe"]["kills"] for r in rows))
    sc.note("enemies-on-dock", enemies_on(sc, d["state"]["surface"]))
    sc.check("fort-survives-35min-offline-at-warp-6", sum(lost.values()) == 0, f"{sum(lost.values())} of {sum(c0.values())} buildings destroyed before docking: {lost}")


def a_offplatform(sc):
    """A member logs off far from the platform carrying gear; the team docks; the member returns."""
    c, team = setup_team(sc, "starter")
    sc.s.lua('local p = game.get_player("alice") p.insert{name = "iron-gear-wheel", count = 77} p.insert{name = "submachine-gun", count = 1} p.insert{name = "heavy-armor", count = 1} p.teleport({45, 40})')
    time.sleep(1)
    inv0 = inventory(sc)
    d = dock_quick(sc, team, c)
    c = sc.join("alice")
    time.sleep(3)
    inv1 = inventory(sc)
    sc.note("member-before-logoff", inv0)
    sc.note("member-after-return", inv1)
    sc.check("member-who-logged-off-away-returns-on-the-platform", inv1["surface"] == d["state"]["surface"] and abs(inv1["x"]) < 11 and abs(inv1["y"]) < 11, f'logged off at ({inv0["x"]:.0f},{inv0["y"]:.0f}) on the planet; back at ({inv1["x"]:.0f},{inv1["y"]:.0f}) on {inv1["surface"]}')
    sc.check("member-who-logged-off-away-keeps-inventory", inv1["items"] == inv0["items"], f'{inv1["items"]}')


TEAM_SETTINGS = "sb_team_settings_frame"     # MTS's Team Settings window


def top_button_x(sc, player, name):
    """Screen x of one of MTS's top-left buttons: they are 60 px apart, and admins have one more."""
    i = sc.s.js(f'''local n = 0
        for _, ch in pairs(game.get_player("{player}").gui.top.children) do
            if ch.name == "{name}" then return n end
            if ch.type == "sprite-button" and ch.visible then n = n + 1 end
        end return -1''')
    if i < 0:
        raise RuntimeError(f"{player} has no {name} button")
    return 28 + 60 * i


def settings_open(sc, player):
    """Where the player's Team Settings window is, or False when it is closed."""
    return sc.s.js(f'''local f = game.get_player("{player}").gui.screen["{TEAM_SETTINGS}"]
        return f and {{x = f.location.x, y = f.location.y}} or false''')


def toggle_settings(sc, c, want):
    """Opens or closes Team Settings with its top-bar button; returns the window's place when open."""
    for _ in range(3):
        at = settings_open(sc, c.player)
        if bool(at) == want:
            return at
        c.click(top_button_x(sc, c.player, "sb_team_settings_btn"), 28); time.sleep(1.2)
    raise RuntimeError(f"Team Settings would not {'open' if want else 'close'} for {c.player}")


def join_team(sc, leader, joiner):
    """joiner (in the pen) asks to join the leader's team through the real GUI."""
    toggle_settings(sc, leader, True)
    leader.click(435, 581); time.sleep(1.5)      # Start recruiting
    joiner.click(*scn.WELCOME_CLOSE); time.sleep(0.8)
    joiner.click(313, 250); time.sleep(2)        # Request to join
    leader.click(593, 346); time.sleep(3)        # Accept
    toggle_settings(sc, leader, False)
    return sc.force_of(joiner.player)


def a_two(sc):
    """Two members. One stays online: a normal warp. Both offline: the dock. The second member returns alone."""
    alice, team = setup_team(sc, "starter")
    bob = sc.join("bob")
    got = join_team(sc, alice, bob)
    sc.check("second-member-joins-through-the-pen", got == team, f"bob is on {got}")
    cen0 = real(fx.census(sc.s, team))
    bob.stop()
    time.sleep(1)
    st = sc.s.state(team)
    sc.check("one-member-online-counts-as-online", st["online"] is True, f'is_team_online={st["online"]}')
    sc.s.lua(f'storage.teams["{team}"].timer.warp = 12', "mdw")
    sc.s.wait(lambda: sc.s.state(team)["number"] == 1 or sc.s.state(team)["docked"], 40, what="first expiry")
    time.sleep(1.5)
    st = sc.s.state(team)
    sc.check("one-member-online-warps-normally", st["number"] == 1 and st["docked"] is False, f'warp number {st["number"]} docked={st["docked"]} on {st["surface"]}')
    alice.stop()
    time.sleep(1)
    sc.s.lua(f'storage.teams["{team}"].timer.warp = 12', "mdw")
    sc.s.wait(lambda: sc.s.state(team)["docked"], 40, what="dock")
    time.sleep(1)
    st = sc.s.state(team)
    sc.check("both-offline-docks", st["docked"] is True and st["number"] == 1 and st["paused"] is True, f'docked={st["docked"]} warp number={st["number"]} paused={st["paused"]}')
    c, after = rejoin_and_resume(sc, team, player="bob", tag="second-member-returns")
    sc.check("base-intact-after-second-member-resumes", real(fx.census(sc.s, team)) == cen0, f"{sum(cen0.values())} buildings")
    time.sleep(8)
    live = sc.snap("arrived+8s", team)
    sc.check("production-restarts-after-resume", live["probe"]["gears"] > 0, f'gears made on the new world: {live["probe"]["gears"]}')
    a = sc.join("alice")
    time.sleep(3)
    inv = inventory(sc, "alice")
    sc.check("first-member-rejoins-on-the-new-world", inv["surface"] == after["surface"], f'alice is on {inv["surface"]} at ({inv["x"]:.0f},{inv["y"]:.0f})')


def spectate_first_surface_of_other_team(c):
    """Opens Teams, drags the panel up and presses the spectate button of the other team's first surface."""
    c.click(88, 28); time.sleep(1.2)
    c.click(300, 110); time.sleep(0.4)           # close the recruiting hint behind it
    c.focus(); c.move(150, 422); time.sleep(0.2)
    c._x("mousedown", 1); time.sleep(0.2)
    for y in (380, 300, 200, 120, 70):
        c.move(150, y); time.sleep(0.15)
    c._x("mouseup", 1); time.sleep(0.6)
    c.click(322, 415); time.sleep(2.5)


def view_of(sc, player):
    return sc.s.js(f'''local p = game.get_player("{player}")
        return {{force = p.force.name, controller = p.controller_type, view = p.surface.name, body = p.physical_surface.name, has_character = p.character ~= nil,
                 effective = remote.call("mts-v1", "get_effective_force", p.index)}}''')


def a_spectating(sc):
    """A member is watching another team (MTS spectate) when their own team's timer runs out."""
    alice, team1 = setup_team(sc, "starter")
    bob = sc.join("bob")
    team2 = sc.claim(bob)
    sc.research(team2, "warp-generator-1", "warp-platform-size-1")
    time.sleep(1)
    sc.s.lua('local p = game.get_player("bob") p.insert{name = "iron-gear-wheel", count = 77} p.insert{name = "submachine-gun", count = 1}')
    inv0 = inventory(sc, "bob")
    spectate_first_surface_of_other_team(bob)
    v = view_of(sc, "bob")
    bob.shot(os.path.join(scn.RESULTS, f"{sc.name}-spectating.png"))
    sc.check("spectate-starts", v["force"] == "spectator" and v["view"] != v["body"] and v["effective"] == team2, json.dumps(v))
    st = sc.s.state(team2)
    sc.check("spectating-member-counts-as-online", st["online"] is True, f'is_team_online({team2})={st["online"]}')
    sc.s.lua(f'storage.teams["{team2}"].timer.warp = 6', "mdw")
    sc.s.wait(lambda: sc.s.state(team2)["number"] == 1 or sc.s.state(team2)["docked"], 30, what="expiry")
    time.sleep(2)
    st = sc.s.state(team2)
    sc.check("team-warps-normally-while-member-spectates", st["number"] == 1 and st["docked"] is False, f'warp number {st["number"]} docked={st["docked"]}')
    v2 = view_of(sc, "bob")
    inv1 = inventory(sc, "bob")
    bob.shot(os.path.join(scn.RESULTS, f"{sc.name}-after-own-warp.png"))
    sc.note("spectator-after-own-team-warp", v2)
    sc.note("spectator-inventory-before", inv0["items"]); sc.note("spectator-inventory-after", inv1["items"])
    sc.check("spectating-member-keeps-character", v2["has_character"] is True, f'controller={v2["controller"]} (1 = character, 2 = god), has_character={v2["has_character"]}')
    sc.check("spectating-member-ends-on-own-platform", v2["body"] == st["surface"], f'body is on {v2["body"]}, the team is on {st["surface"]}')
    sc.check("spectating-member-keeps-inventory", inv1["items"] == inv0["items"], f'{inv1["items"]}')
    bob.stop(); time.sleep(1)
    bob = sc.join("bob"); time.sleep(3)
    v3 = view_of(sc, "bob")
    sc.note("spectator-after-reconnect", v3)
    sc.check("reconnect-gives-the-character-back", v3["has_character"] is True, f'controller={v3["controller"]} has_character={v3["has_character"]} on {v3["body"]}')
    bob.shot(os.path.join(scn.RESULTS, f"{sc.name}-after-reconnect.png"))


def open_leave_dialog(sc, c):
    """Types /mts-leave until MTS's confirm dialog is open."""
    def screen():
        return sc.s.js(f'local o = {{}} for _, ch in pairs(game.get_player("{c.player}").gui.screen.children) do o[#o + 1] = ch.name end return o') or []
    for _ in range(4):
        c.chat("/mts-leave"); time.sleep(1.5)
        names = screen()
        if any("confirm" in n for n in names):
            return True
        c.key("Escape"); time.sleep(0.5)
    sc.note("screen-children", names)
    return False


def c_leave_planet(sc):
    """The only member leaves the team (/mts-leave) while the base is on a planet."""
    c, team = setup_team(sc, "starter")
    time.sleep(3)
    before = surfaces(sc)
    sc.check("leave-dialog-opens", open_leave_dialog(sc, c), "/mts-leave shows the confirmation dialog")
    c.shot(os.path.join(scn.RESULTS, f"{sc.name}-dialog.png"))
    c.click(742, 409); time.sleep(3)
    after = surfaces(sc)
    sc.note("surfaces-before", before); sc.note("surfaces-after", after)
    sc.check("leaving-removes-the-team-and-its-base", not any(n.startswith("mdw-") for n in after), ", ".join(after))
    sc.check("leaving-drops-warp-state", sc.s.state(team).get("missing") is True, "")
    sc.check("leaver-is-back-in-the-pen", sc.force_of("alice") == "spectator", f'force={sc.force_of("alice")}')
    c.shot(os.path.join(scn.RESULTS, f"{sc.name}-after.png"))
    team2 = sc.claim(c)
    time.sleep(3)
    st = sc.s.state(team2)
    sc.check("new-team-starts-clean", st["docked"] is False and st["paused"] is False and st["number"] == 0 and st["timer"]["active"] is False, f"{team2}: {json.dumps(st['timer'])}")


def c_leave_docked(sc):
    """Docked; the only member returns and leaves the team from the dock."""
    c, team = setup_team(sc, "starter")
    dock_quick(sc, team, c)
    c = sc.join("alice")
    time.sleep(3)
    before = surfaces(sc)
    sc.check("leave-dialog-opens", open_leave_dialog(sc, c), "/mts-leave shows the confirmation dialog")
    c.shot(os.path.join(scn.RESULTS, f"{sc.name}-dialog.png"))
    c.click(742, 409); time.sleep(3)
    after = surfaces(sc)
    sc.note("surfaces-before", before); sc.note("surfaces-after", after)
    sc.check("leaving-from-the-dock-removes-everything", not any(n.startswith("mdw-") for n in after), ", ".join(after))
    paused = sc.s.lua(f'rcon.print(tostring(remote.call("mts-v1", "is_team_paused", "{team}")))')
    sc.check("pause-cleared", paused == "false", f"is_team_paused={paused}")
    c.shot(os.path.join(scn.RESULTS, f"{sc.name}-after.png"))
    team2 = sc.claim(c)
    time.sleep(4)
    st = sc.s.state(team2)
    sc.check("new-team-starts-clean", st["docked"] is False and st["paused"] is False and st["number"] == 0 and st["timer"]["active"] is False, f"{team2}: paused={st['paused']} docked={st['docked']} {json.dumps(st['timer'])}")
    c.shot(os.path.join(scn.RESULTS, f"{sc.name}-new-team.png"))
    time.sleep(6)
    st = sc.s.state(team2)
    sc.check("new-team-has-no-leftover-dock-prompt-state", st["docked"] is False and st["resume_chosen"] is False, f"docked={st['docked']}")


FLOOR = r"""
local s = game.surfaces[SURF]
local made = {}
local function mk(name, x, y, dir)
    local e = s.create_entity{name = name, position = {x, y}, force = TEAM, direction = dir, raise_built = true}
    made[#made + 1] = name .. (e and "" or "!MISSING")
    return e
end
local pole = mk("medium-electric-pole", 0.5, -4.5) mk("medium-electric-pole", -2.5, 0.5)
local gate = s.find_entities_filtered{name = "dw-hidden-gate-pole", position = {0, -6}, radius = 1}[1]
local wired = gate and pole.get_wire_connector(defines.wire_connector_id.pole_copper, true).connect_to(gate.get_wire_connector(defines.wire_connector_id.pole_copper, true), false, defines.wire_origin.player)
local src = mk("steel-chest", -6.5, 3.5) src.insert{name = "iron-plate", count = 4000}
mk("inserter", -5.5, 3.5, defines.direction.west)
local asm = mk("assembling-machine-2", -3.5, 3.5) asm.set_recipe("iron-gear-wheel")
mk("inserter", -1.5, 3.5, defines.direction.west)
mk("steel-chest", -0.5, 3.5)
rcon.print(table.concat(made, ",") .. " wired-to-gate=" .. tostring(wired))
"""


def cables(sc, team):
    """Gears made on the factory floor (per-surface production statistics)."""
    return sc.s.js(f'return game.forces["{team}"].get_item_production_statistics("mdw-{team}-factory").get_input_count("iron-gear-wheel")')


def d_floors(sc):
    """A factory floor: does it keep producing while the team is offline, and while docked?"""
    c, team = setup_team(sc, None, techs=("warp-generator-1", "warp-platform-size-1", "factory-platform", "mining-platform", "power-platform"))
    time.sleep(2)
    sc.note("base-built", fx.base(sc.s, team))
    floor = f"mdw-{team}-factory"
    sc.note("floor-built", sc.s.lua(FLOOR.replace("SURF", f'"{floor}"').replace("TEAM", f'"{team}"')))
    time.sleep(8)
    n0 = cables(sc, team)
    time.sleep(8)
    n1 = cables(sc, team)
    sc.check("floor-produces-while-online", n1 > n0, f"floor gears {n0} -> {n1} in 8 s")
    c.stop(); time.sleep(1)
    a = cables(sc, team); time.sleep(10); b = cables(sc, team)
    sc.check("floor-keeps-producing-offline", b > a, f"floor gears {a} -> {b} in 10 s with nobody online")
    sc.s.lua(f'storage.teams["{team}"].timer.warp = 10', "mdw")
    sc.s.wait(lambda: sc.s.state(team)["docked"], 40, what="dock")
    time.sleep(2)
    d = sc.snap("docked", team)
    a = cables(sc, team)
    sc.ff(lambda st: st["tick"] - d["state"]["tick"] >= 600 * 60, speed=30, max_game_s=700, label="docked", team=team, snap_every=300)
    b = cables(sc, team)
    sc.check("floor-stops-while-docked", b == a, f"floor gears {a} -> {b} over 10 game minutes docked")
    fl = d["probe"]["surfaces"].get(floor, {})
    sc.note("floor-at-dock", {k: fl.get(k) for k in ("entities", "enemies", "solar_mult", "assembling-machine-2")})
    sc.check("floors-stay-with-the-team-while-docked", fl.get("entities", 0) > 0, f'{fl.get("entities")} team entities on {floor}')
    c, after = rejoin_and_resume(sc, team)
    time.sleep(3)
    a = cables(sc, team); time.sleep(10); b = cables(sc, team)
    sc.check("floor-produces-again-after-resume", b > a, f"floor gears {a} -> {b} in 10 s after arriving")


def d_victory(sc):
    """A team that has stabilized (won) and then goes offline."""
    c = sc.join("alice")
    team = sc.claim(c)
    sc.research(team, "warp-generator-1", "warp-platform-size-1")
    time.sleep(1)
    warp_n(sc, team, 6)
    sc.note("base-built", fx.fort(sc.s, team))
    c0 = real(fx.census(sc.s, team))
    sc.research(team, "stabilize-dimensions")
    time.sleep(2)
    st = sc.s.state(team)
    sc.check("victory-recorded", st["victory"] is True, f'victory={st["victory"]} timer={st["timer"]}')
    c.shot(os.path.join(scn.RESULTS, f"{sc.name}-victory.png"))
    c.stop(); time.sleep(1)
    a = sc.snap("offline+0s", team)
    start = a["state"]["tick"]
    rows = []
    sc.s.lua("game.speed = 30")
    try:
        while True:
            r = sc.snap("offline", team, quiet=len(rows) % 5 != 0)
            rows.append(r)
            if (r["state"]["tick"] - start) / 60 >= 3600 or r["state"]["docked"]:
                break
            time.sleep(1.5)
    finally:
        sc.s.lua("game.speed = 1")
    d = sc.snap("after-60min", team)
    st = d["state"]
    sc.check("won-team-never-docks-or-warps-offline", st["docked"] is False and st["number"] == a["state"]["number"], f'docked={st["docked"]} warp number {a["state"]["number"]} -> {st["number"]} after 60 game minutes offline')
    c1 = real(fx.census(sc.s, team))
    lost = {n: c0[n] - c1.get(n, 0) for n in c0 if c0[n] - c1.get(n, 0) > 0}
    sc.note("lost-in-60min-offline-after-winning", lost)
    sc.note("kills-by-team", [rows[0]["probe"]["kills"], max(r["probe"]["kills"] for r in rows)])
    sc.note("pollution-on-surface", [round(cur(rows[0]).get("pollution", 0)), round(max(cur(r).get("pollution", 0) for r in rows))])
    sc.note("enemies-on-surface", [cur(rows[0]).get("enemies"), max(cur(r).get("enemies", 0) for r in rows)])
    sc.note("production-continues", [rows[0]["probe"]["gears"], rows[-1]["probe"]["gears"]])
    sc.check("won-team-base-intact-after-60min-offline", sum(lost.values()) == 0, f"{sum(lost.values())} of {sum(c0.values())} buildings destroyed: {lost}")


def e_autopause(sc):
    """Server with auto-pause (Factorio's default for dedicated servers): the last player on the whole server leaves."""
    c, team = setup_team(sc, "starter")
    time.sleep(3)
    c.stop(); time.sleep(2)
    a = sc.s.state(team); time.sleep(15); b = sc.s.state(team)
    sc.check("empty-server-with-auto-pause-stops-everything", b["tick"] - a["tick"] <= 3 and b["timer"]["warp"] == a["timer"]["warp"],
             f'game tick {a["tick"]} -> {b["tick"]}, warp timer {a["timer"]["warp"]} -> {b["timer"]["warp"]} over 15 real seconds with nobody connected (each probe command itself advances one tick)')
    c = sc.join("alice"); time.sleep(4)
    d = sc.s.state(team)
    sc.check("game-runs-again-when-someone-joins", d["tick"] > b["tick"], f'tick {b["tick"]} -> {d["tick"]}')


def sa_offline(sc):
    """Space Age: starter base, everyone logs off; then the return."""
    team, c0, d, rows = planet_offline(sc, "starter")
    c, after = rejoin_and_resume(sc, team)
    sc.note("arrived-on", {"surface": after["surface"], "planet": after["planet"]})


def sa_spoil(sc):
    """Space Age: spoilable items and eggs on a docked (frozen) base."""
    c, team = setup_team(sc, "starter")
    surf = sc.s.state(team)["surface"]
    out = sc.s.lua(f"""local s = game.surfaces["{surf}"]
        local ch = s.create_entity{{name = "steel-chest", position = {{2.5, -3.5}}, force = "{team}"}}
        local inv = ch.get_inventory(defines.inventory.chest)
        inv.insert{{name = "pentapod-egg", count = 10}} inv.insert{{name = "biter-egg", count = 10}}
        inv.insert{{name = "bioflux", count = 50}} inv.insert{{name = "agricultural-science-pack", count = 50}}
        local o = {{}}
        for i = 1, #inv do local st = inv[i] if st.valid_for_read then st.spoil_percent = 0.93 o[#o + 1] = st.name .. " x" .. st.count end end
        rcon.print(table.concat(o, ", "))""")
    sc.note("spoilables-placed", out)

    def chest():
        return sc.s.js(f"""local out = {{}}
            for _, name in ipairs(remote.call("mts-v1", "list_team_surfaces", "{team}")) do
                local s = game.surfaces[name]
                for _, ch in pairs(s.find_entities_filtered{{name = "steel-chest", position = {{2.5, -3.5}}}}) do
                    for _, it in pairs(ch.get_inventory(defines.inventory.chest).get_contents()) do out[it.name] = (out[it.name] or 0) + it.count end
                end
            end
            return out""")
    before = chest()
    d = dock_quick(sc, team, c, seconds=8)
    cen0 = real(fx.census(sc.s, team))
    at_dock = chest()
    sc.note("chest-before", before); sc.note("chest-at-dock", at_dock)
    sc.ff(lambda st: st["tick"] - d["state"]["tick"] >= 1500 * 60, speed=30, max_game_s=1700, label="docked", team=team, snap_every=300)
    later = sc.snap("docked+25min", team)
    after = chest()
    cen1 = real(fx.census(sc.s, team))
    en = enemies_on(sc, later["state"]["surface"])
    sc.note("chest-after-25min-docked", after)
    sc.note("enemies-on-dock-after-25min", en)
    lost = {n: cen0[n] - cen1.get(n, 0) for n in cen0 if cen0[n] - cen1.get(n, 0) > 0}
    sc.note("lost-on-dock", lost)
    sc.check("spoilage-pauses-while-docked", after == at_dock, f"chest at dock {at_dock} -> after 25 game minutes docked {after}")
    sc.check("nothing-hatches-on-the-dock", len(en) == 0, f"{len(en)} enemies on the dock: {sorted(set(e['name'] for e in en))}")
    sc.check("frozen-base-undamaged-after-25min", sum(lost.values()) == 0, f"{lost}")


def a_stowaway(sc):
    """Biters are standing on the platform at the moment it docks (base defended by laser turrets only)."""
    c, team = setup_team(sc, "starter")
    surf = sc.s.state(team)["surface"]
    sc.s.lua(f'for _, e in pairs(game.surfaces["{surf}"].find_entities_filtered{{name = "gun-turret", force = "{team}"}}) do e.destroy() end')
    sc.s.lua('local p = game.get_player("alice") p.insert{name = "submachine-gun", count = 1} p.insert{name = "piercing-rounds-magazine", count = 50}')
    time.sleep(2)
    cen0 = real(fx.census(sc.s, team))
    c.stop(); time.sleep(1)
    sc.s.lua(f'storage.teams["{team}"].timer.warp = 3', "mdw")
    time.sleep(1.4)
    n = sc.s.lua(f"""local s = game.surfaces["{surf}"] local n = 0
        for _, pos in ipairs({{{{-3, -9}}, {{0, -9}}, {{3, -9}}, {{-9, 0}}, {{9, -6}}, {{0, 9.5}}}}) do
            local p = s.find_non_colliding_position("medium-biter", pos, 3, 0.5)
            if p and s.create_entity{{name = "medium-biter", position = p, force = "enemy"}} then n = n + 1 end
        end rcon.print(n)""")
    sc.note("biters-placed-on-platform", n)
    sc.s.wait(lambda: sc.s.state(team)["docked"], 30, what="dock")
    time.sleep(0.5)
    d = sc.snap("docked", team)
    dock = d["state"]["surface"]
    en = enemies_on(sc, dock)
    sc.note("enemies-on-dock-at-docking", en)
    sc.note("dock-peaceful-mode", sc.s.js(f'return game.surfaces["{dock}"].peaceful_mode'))
    sc.check("dock-arrives-without-enemies", len(en) == 0, f"{len(en)} of {n} biters that stood on the platform were carried to the dock")
    cen_d = real(fx.census(sc.s, team))
    sc.ff(lambda st: st["tick"] - d["state"]["tick"] >= 1200 * 60, speed=30, max_game_s=1400, label="docked", team=team, snap_every=300)
    cen_l = real(fx.census(sc.s, team))
    en2 = enemies_on(sc, dock)
    lost = {k: cen_d[k] - cen_l.get(k, 0) for k in cen_d if cen_d[k] - cen_l.get(k, 0) > 0}
    sc.note("enemies-on-dock-after-20min", len(en2))
    sc.check("frozen-base-not-attacked-on-dock-20min", sum(lost.values()) == 0, f"lost while docked: {lost}; {len(en2)} enemies still on the dock")
    c = sc.join("alice"); time.sleep(2)
    c.shot(os.path.join(scn.RESULTS, f"{sc.name}-return.png"))
    hp = []
    for _ in range(15):
        hp.append(health_of(sc)["health"]); time.sleep(2)
    sc.note("returning-member-health-on-dock-30s", hp)
    sc.check("returning-member-not-attacked-on-dock", min(hp) >= 250, f"health over 30 s on the dock: {hp}")
    press_resume(sc, c, team)
    hp2, losses_during = [], None
    t0 = time.time()
    while time.time() - t0 < 45:
        st = sc.s.state(team)
        hp2.append(health_of(sc)["health"])
        if not st["docked"]:
            break
        time.sleep(2)
    cen_r = real(fx.census(sc.s, team))
    lost_r = {k: cen_l[k] - cen_r.get(k, 0) for k in cen_l if cen_l[k] - cen_r.get(k, 0) > 0}
    sc.note("member-health-during-resume-countdown", hp2)
    sc.note("lost-during-resume-countdown", lost_r)
    time.sleep(3)
    st = sc.s.state(team)
    near = [e for e in enemies_on(sc, st["surface"]) if abs(e["x"]) < 13 and abs(e["y"]) < 13]
    sc.note("enemies-on-platform-after-arrival", near)
    c.shot(os.path.join(scn.RESULTS, f"{sc.name}-arrived.png"))
    sc.check("no-biters-carried-to-the-next-world", len(near) == 0, f"{len(near)} enemies on the platform right after arriving on {st['surface']}")
    time.sleep(20)
    sc.note("member-health-20s-after-arrival", health_of(sc))


def d_burner(sc):
    """On the dock: what still works without electricity (burner furnace, burner inserter, gun turret)."""
    c, team = setup_team(sc, "starter")
    surf = sc.s.state(team)["surface"]
    sc.s.lua(f"""local s = game.surfaces["{surf}"]
        local f2 = s.create_entity{{name = "stone-furnace", position = {{-4, -3}}, force = "{team}"}}
        f2.insert{{name = "coal", count = 50}} f2.insert{{name = "iron-ore", count = 200}}
        local ch = s.create_entity{{name = "wooden-chest", position = {{-4.5, -5.5}}, force = "{team}"}}
        local bi = s.create_entity{{name = "burner-inserter", position = {{-4.5, -4.5}}, force = "{team}", direction = defines.direction.south}}
        bi.insert{{name = "coal", count = 5}}""")
    d = dock_quick(sc, team, c, seconds=6)
    dock = d["state"]["surface"]

    def counts():
        return sc.s.js(f"""local s = game.surfaces["{dock}"] local o = {{plates = 0, chest_plates = 0, ore = 0}}
            for _, f in pairs(s.find_entities_filtered{{name = "stone-furnace"}}) do
                o.plates = o.plates + f.get_output_inventory().get_item_count("iron-plate")
                o.ore = o.ore + f.get_inventory(defines.inventory.crafter_input).get_item_count("iron-ore")
            end
            for _, ch in pairs(s.find_entities_filtered{{name = "wooden-chest"}}) do o.chest_plates = o.chest_plates + ch.get_item_count("iron-plate") end
            local asm = s.find_entities_filtered{{name = "assembling-machine-2"}}[1]
            o.asm_status = asm and asm.status or -1
            o.gears = 0
            for _, ch in pairs(s.find_entities_filtered{{name = "steel-chest"}}) do o.gears = o.gears + ch.get_item_count("iron-gear-wheel") end
            return o""")
    a = counts()
    sc.ff(lambda st: st["tick"] - d["state"]["tick"] >= 300 * 60, speed=20, max_game_s=400, label="docked", team=team, snap_every=200)
    b = counts()
    sc.note("dock-start", a); sc.note("dock-after-5min", b)
    sc.check("burner-furnace-keeps-smelting-on-the-dock", b["plates"] + b["chest_plates"] > a["plates"] + a["chest_plates"], f'iron plates {a["plates"] + a["chest_plates"]} -> {b["plates"] + b["chest_plates"]} in 5 game minutes docked (ore left {b["ore"]})')
    sc.check("burner-inserter-keeps-moving-on-the-dock", b["chest_plates"] > a["chest_plates"], f'plates moved into the chest by the burner inserter: {a["chest_plates"]} -> {b["chest_plates"]}')
    sc.check("electric-assembler-stops-on-the-dock", b["gears"] == a["gears"], f'gears in the output chest {a["gears"]} -> {b["gears"]}')
    # a biter appears next to the base: who shoots?
    k0 = sc.s.js(f'local n = 0 for _, c in pairs(game.forces["{team}"].get_kill_count_statistics("{dock}").input_counts) do n = n + c end return n')
    sc.s.lua(f'game.surfaces["{dock}"].create_entity{{name = "small-biter", position = {{9, -5}}, force = "enemy"}} game.surfaces["{dock}"].create_entity{{name = "small-biter", position = {{9, 7}}, force = "enemy"}}')
    time.sleep(6)
    k1 = sc.s.js(f'local n = 0 for _, c in pairs(game.forces["{team}"].get_kill_count_statistics("{dock}").input_counts) do n = n + c end return n')
    left = enemies_on(sc, dock)
    sc.note("biters-left-after-6s", left)
    sc.check("gun-turret-still-shoots-on-the-dock", k1 > k0, f"kills on the dock {k0} -> {k1}; biters left: {len(left)}")
    lasers = sc.s.js(f'local o = {{}} for _, e in pairs(game.surfaces["{dock}"].find_entities_filtered{{name = "laser-turret"}}) do o[#o + 1] = {{energy = e.energy, status = e.status}} end return o')
    sc.note("laser-turrets-on-dock", lasers)


def d_victory_attack(sc, control=False):
    """After winning: are idle biters near the base still ordered to attack it (the forced attack wave)?"""
    if control:
        sc.s.lua('settings.global["dw-helper-enemy-force-attack"] = {value = 999}')
        sc.note("control", "forced attack wave disabled through its own setting (dw-helper-enemy-force-attack = 999)")
    c = sc.join("alice")
    team = sc.claim(c)
    sc.research(team, "warp-generator-1", "warp-platform-size-1")
    time.sleep(1)
    warp_n(sc, team, 6)
    sc.note("base-built", fx.fort(sc.s, team))
    sc.research(team, "stabilize-dimensions")
    time.sleep(2)
    st = sc.s.state(team)
    surf = st["surface"]
    sc.check("victory-recorded", st["victory"] is True, f'victory={st["victory"]}')
    c.stop(); time.sleep(1)
    t0 = sc.s.state(team)["tick"]
    sc.ff(lambda s_: s_["tick"] - t0 >= 660 * 60, speed=30, max_game_s=800, label="waiting-11min", team=team, snap_every=300)
    n = sc.s.lua(f"""local s = game.surfaces["{surf}"] local n = 0
        for i = 1, 30 do
            local p = s.find_non_colliding_position("small-biter", {{95 + (i % 6) * 2, (i % 5) * 2 - 4}}, 8, 1)
            if p and s.create_entity{{name = "small-biter", position = p, force = "enemy"}} then n = n + 1 end
        end rcon.print(n)""")
    sc.note("idle-biters-placed-95-tiles-away", n)
    before = sc.snap("biters-placed", team)
    t1 = sc.s.state(team)["tick"]
    sc.ff(lambda s_: s_["tick"] - t1 >= 300 * 60, speed=20, max_game_s=400, label="after-placing", team=team, snap_every=100)
    after = sc.snap("5min-later", team)
    en = enemies_on(sc, surf)
    near = [e for e in en if abs(e["x"]) < 40 and abs(e["y"]) < 40]
    sc.note("kills-by-team", [before["probe"]["kills"], after["probe"]["kills"]])
    sc.note("biters-left", len(en)); sc.note("biters-within-40-tiles", len(near))
    attacked = after["probe"]["kills"] > before["probe"]["kills"] or len(near) > 0
    sc.check("won-team-is-left-alone-by-idle-biters", not attacked,
             f'{n} idle biters placed 95 tiles away with no pollution: 5 game minutes later the turrets had killed {after["probe"]["kills"] - before["probe"]["kills"]} and {len(near)} more were within 40 tiles')


def sa_eggs(sc, eggs=True, base="starter"):
    """Space Age: a docked (frozen) base holding eggs that are about to spoil. Fine-grained timeline."""
    c, team = setup_team(sc, base)
    surf = sc.s.state(team)["surface"]
    items = '{"pentapod-egg", 10}, {"biter-egg", 10}, {"bioflux", 50}, {"agricultural-science-pack", 50}' if eggs else '{"bioflux", 50}, {"agricultural-science-pack", 50}'
    out = sc.s.lua(f"""local s = game.surfaces["{surf}"]
        local ch = s.create_entity{{name = "steel-chest", position = {{2.5, -3.5}}, force = "{team}"}}
        local inv = ch.get_inventory(defines.inventory.chest)
        for _, it in ipairs({{{items}}}) do inv.insert{{name = it[1], count = it[2]}} end
        local o = {{}}
        for i = 1, #inv do local st = inv[i] if st.valid_for_read then st.spoil_percent = 0.93 o[#o + 1] = st.name .. " x" .. st.count end end
        rcon.print(table.concat(o, ", "))""")
    sc.note("placed-in-a-chest-at-93-percent-spoiled", out)

    def chest():
        return sc.s.js(f"""local out = {{}}
            for _, name in ipairs(remote.call("mts-v1", "list_team_surfaces", "{team}")) do
                for _, ch in pairs(game.surfaces[name].find_entities_filtered{{name = "steel-chest", position = {{2.5, -3.5}}, radius = 0.5}}) do
                    for _, it in pairs(ch.get_inventory(defines.inventory.chest).get_contents()) do out[it.name] = (out[it.name] or 0) + it.count end
                end
            end
            return out""") or {}
    d = dock_quick(sc, team, c, seconds=8)
    dock = d["state"]["surface"]
    cen0 = real(fx.census(sc.s, team))
    total0 = sum(cen0.values())
    sc.note("chest-at-dock", chest())
    sc.note("docked-with-buildings", total0)
    t0 = d["state"]["tick"]
    rows = []
    sc.s.lua("game.speed = 6")
    try:
        while True:
            st = sc.s.state(team)
            t = (st["tick"] - t0) / 60
            en = enemies_on(sc, dock) or []
            cen = real(fx.census(sc.s, team))
            names = {}
            for e in en:
                names[e["name"]] = names.get(e["name"], 0) + 1
            rows.append({"t": round(t), "buildings": sum(cen.values()), "enemies": names, "chest": chest()})
            if len(rows) % 3 == 1:
                print(f'  docked+{t:5.0f}s buildings={rows[-1]["buildings"]} enemies={names} chest={rows[-1]["chest"]}', flush=True)
            if t > 900:
                break
            time.sleep(2.5)
    finally:
        sc.s.lua("game.speed = 1")
    hatch = next((r["t"] for r in rows if r["enemies"]), None)
    first_loss = next((r["t"] for r in rows if r["buildings"] < total0), None)
    low = min(r["buildings"] for r in rows)
    peak = {}
    for r in rows:
        for n, k in r["enemies"].items():
            peak[n] = max(peak.get(n, 0), k)
    cen1 = real(fx.census(sc.s, team))
    lost = {n: cen0[n] - cen1.get(n, 0) for n in cen0 if cen0[n] - cen1.get(n, 0) > 0}
    sc.note("timeline", rows[::4])
    sc.note("first-enemy-on-dock-seconds-after-docking", hatch)
    sc.note("enemy-peak-on-dock", peak)
    sc.note("first-building-lost-seconds-after-docking", first_loss)
    sc.note("chest-after-15min-docked", chest())
    sc.note("lost-on-dock", lost)
    sc.check("nothing-hatches-on-the-dock", hatch is None, f"enemies seen on the dock from {hatch} s after docking; peak {peak}")
    sc.check("frozen-base-undamaged-after-15min-docked", sum(lost.values()) == 0, f"{sum(lost.values())} of {total0} buildings destroyed on the dock: {lost}")


def spectate(sc, player, target_team):
    """Starts MTS spectating through the handler its Teams-panel button calls."""
    out = sc.s.lua(f"""local teams
        for k, v in pairs(package.loaded) do if type(k) == "string" and k:find("gui/teams%.lua$") and type(v) == "table" then teams = v end end
        if not (teams and teams.spectate_from_tags) then rcon.print("no-handler") return end
        local surf
        for _, n in ipairs(remote.call("mts-v1", "list_team_surfaces", "{target_team}")) do if not n:find("factory") and not n:find("mining") and not n:find("power") then surf = n end end
        teams.spectate_from_tags(game.get_player("{player}"), {{sb_spectate = true, sb_target_force = "{target_team}", sb_surface = surf}})
        rcon.print("spectating " .. tostring(surf))""", "mts")
    time.sleep(1.5)
    return out


def a_spectating_team(sc):
    """Two members: one is at home, the other is spectating a rival team when their own team warps."""
    alice, team1 = setup_team(sc, "starter")
    bob = sc.join("bob")
    got = join_team(sc, alice, bob)
    carol = sc.join("carol")
    team2 = sc.claim(carol)
    sc.s.lua('local p = game.get_player("bob") p.insert{name = "iron-gear-wheel", count = 77} p.insert{name = "submachine-gun", count = 1}')
    time.sleep(1)
    inv0 = inventory(sc, "bob")
    sc.note("spectate", spectate(sc, "bob", team2))
    v = view_of(sc, "bob")
    sc.check("spectate-starts", v["force"] == "spectator" and v["view"] != v["body"] and v["effective"] == team1, json.dumps(v))
    sc.s.lua(f'storage.teams["{team1}"].timer.warp = 6', "mdw")
    sc.s.wait(lambda: sc.s.state(team1)["number"] == 1, 30, what="warp")
    time.sleep(2)
    st = sc.s.state(team1)
    v2, inv1, a_inv = view_of(sc, "bob"), inventory(sc, "bob"), inventory(sc, "alice")
    bob.shot(os.path.join(scn.RESULTS, f"{sc.name}-spectator-after-warp.png"))
    sc.note("spectator-after-own-team-warp", v2)
    sc.note("spectator-inventory-before", inv0["items"]); sc.note("spectator-inventory-after", inv1["items"])
    sc.check("member-at-home-travels-normally", a_inv["surface"] == st["surface"] and bool(a_inv["body"]), f'alice on {a_inv["surface"]}')
    sc.check("spectating-member-keeps-character", v2["has_character"] is True, f'controller={v2["controller"]} (1 = character, 2 = god), has_character={v2["has_character"]}')
    sc.check("spectating-member-ends-on-own-platform", v2["body"] == st["surface"], f'body is on {v2["body"]}, the team is on {st["surface"]}')
    sc.check("spectating-member-keeps-inventory", inv1["items"] == inv0["items"], f'{inv1["items"]}')


def a_spectating_dock(sc):
    """Docked team, two members back online; one spectates a rival team while the other presses Resume."""
    alice, team1 = setup_team(sc, "starter")
    bob = sc.join("bob")
    join_team(sc, alice, bob)
    carol = sc.join("carol")
    team2 = sc.claim(carol)
    alice.stop(); bob.stop(); time.sleep(1)
    sc.s.lua(f'storage.teams["{team1}"].timer.warp = 8', "mdw")
    sc.s.wait(lambda: sc.s.state(team1)["docked"], 40, what="dock")
    alice = sc.join("alice"); bob = sc.join("bob"); time.sleep(3)
    sc.s.lua('local p = game.get_player("bob") p.insert{name = "iron-gear-wheel", count = 77} p.insert{name = "submachine-gun", count = 1}')
    inv0 = inventory(sc, "bob")
    sc.note("spectate", spectate(sc, "bob", team2))
    v = view_of(sc, "bob")
    sc.check("spectate-starts-from-the-dock", v["force"] == "spectator" and v["view"] != v["body"], json.dumps(v))
    press_resume(sc, alice, team1)
    sc.s.wait(lambda: not sc.s.state(team1)["docked"], 60, what="warp out")
    time.sleep(2)
    st = sc.s.state(team1)
    v2, inv1 = view_of(sc, "bob"), inventory(sc, "bob")
    bob.shot(os.path.join(scn.RESULTS, f"{sc.name}-spectator-after-warp-out.png"))
    sc.note("spectator-after-dock-warp-out", v2)
    sc.note("spectator-inventory-before", inv0["items"]); sc.note("spectator-inventory-after", inv1["items"])
    sc.check("spectating-member-keeps-character", v2["has_character"] is True, f'controller={v2["controller"]} (1 = character, 2 = god), has_character={v2["has_character"]}')
    sc.check("spectating-member-ends-on-own-platform", v2["body"] == st["surface"], f'body is on {v2["body"]}, the team is on {st["surface"]}')
    sc.check("spectating-member-keeps-inventory", inv1["items"] == inv0["items"], f'{inv1["items"]}')


SCENARIOS = {
    "a_spectating_team": (a_spectating_team, dict(title="Teammate at home, one member spectating a rival when the team warps")),
    "a_spectating_dock": (a_spectating_dock, dict(title="One member spectating a rival when a teammate resumes from the dock")),
    "sa_eggs": (sa_eggs, dict(probe=True, title="Space Age: eggs about to spoil on a docked starter base", dlc=True)),
    "sa_eggs_fort": (lambda sc: sa_eggs(sc, base="fort"), dict(probe=True, title="Space Age: same eggs, base ringed with gun turrets", dlc=True)),
    "sa_spoil_control": (lambda sc: sa_eggs(sc, eggs=False), dict(probe=True, title="Space Age control: spoilables without eggs on a docked base", dlc=True)),
    "d_victory_attack": (d_victory_attack, dict(probe=True, title="After winning: forced attack waves")),
    "d_victory_attack_control": (lambda sc: d_victory_attack(sc, control=True), dict(probe=True, title="Control: same, with the forced attack wave setting off")),
    "d_burner": (d_burner, dict(probe=True, title="Docked: what works without electricity")),
    "a_stowaway": (a_stowaway, dict(title="Biters on the platform when it docks")),
    "sa_offline": (sa_offline, dict(title="Space Age: starter base, everyone logs off", dlc=True)),
    "sa_spoil": (sa_spoil, dict(probe=True, title="Space Age: spoilables and eggs on a docked base", dlc=True)),
    "a_online_idle": (a_online_idle, dict(probe=True, title="Control: same starter base, member stays online but idle")),
    "a_fort_long": (a_fort_long, dict(title="Warp 6, 35 minute timer, defended base, everyone logs off on arrival")),
    "a_offplatform": (a_offplatform, dict(title="Logging off away from the platform with gear")),
    "a_two": (a_two, dict(title="Two members: one online, both offline, the second returns")),
    "a_spectating": (a_spectating, dict(title="Own team warps while the member spectates another team")),
    "c_leave_planet": (c_leave_planet, dict(title="The only member leaves the team on a planet")),
    "c_leave_docked": (c_leave_docked, dict(title="The only member leaves the team from the dock")),
    "d_floors": (d_floors, dict(title="Factory floor production offline and docked")),
    "d_victory": (d_victory, dict(title="A team that has won, offline for an hour")),
    "e_autopause": (e_autopause, dict(title="Empty server with auto-pause", auto_pause=True)),
    "a_starter": (a_starter, dict(title="Starter base, everyone logs off with 14 minutes left")),
    "a_none": (a_none, dict(title="Bare platform, everyone logs off")),
    "a_fort": (a_fort, dict(title="Well defended base: offline wait, dock, one hour docked, return")),
    "a_evict": (a_evict, dict(title="No warp generator: the 30 minute grace runs out offline")),
    "b_leave_mid_resume": (b_leave_mid_resume, dict(title="Leaving during the 20 second resume countdown")),
    "b_restart_update": (b_restart_update, dict(title="Server restart and mod update while docked")),
    "c_disband_docked": (c_disband_docked, dict(title="A docked offline team is disbanded; the slot is reused")),
}

if __name__ == "__main__":
    import run
    sys.exit(run.main(sys.argv[1:]))
