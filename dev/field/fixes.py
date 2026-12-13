#!/usr/bin/python3
"""Scenarios for the offline rule and the dock freeze: what a base does once its team has logged off.
Run them with dev/run-field.sh (names at the bottom, in SCENARIOS)."""
import json, os, re, sys, time
import rig, fx, scn
from scenarios import (setup_team, real, inventory, rejoin_and_resume, enemies_on, dock_quick, press_resume,
                       join_team, toggle_settings, settings_open, cur, left_the_dock, surfaces, spectate)


def away(sc, team):
    """The team's away record (offline_dock.lua), or False."""
    return sc.s.js(f'return storage.teams["{team}"].away or false', "mdw")


def rule(sc, team):
    return sc.s.js(f'local ctx = storage.teams["{team}"] return {{rule = dw.offline.rule(ctx), delay = dw.offline.dock_delay(ctx)}}', "mdw")


LOCALE_KEYS = '''local keys = {}
    local function walk(t) if type(t) ~= "table" then return end
        if type(t[1]) == "string" and t[1] ~= "" then keys[#keys + 1] = t[1] end
        for i = 2, #t do walk(t[i]) end end'''


def prompt_keys(sc, player="alice"):
    """Locale keys the dock window's text is built from, or False when the window is not open."""
    return sc.s.js(f'''local f = game.get_player("{player}").gui.screen.dw_dock_prompt
        if not f then return false end
        {LOCALE_KEYS} walk(f.body.caption) return keys''', "mdw")


def prompt_faces(sc, player="alice"):
    """Locale keys of the dock window's title, button and status line."""
    return sc.s.js(f'''local f = game.get_player("{player}").gui.screen.dw_dock_prompt
        if not f then return false end
        local function key(c) return type(c) == "table" and c[1] or c end
        return {{title = key(f.titlebar.title.caption), button = key(f.dw_dock_resume.caption), status = key(f.status.caption)}}''', "mdw")


def label_text(sc, team):
    """The in-world timer label of the team's current surface, as its localised string."""
    return sc.s.js(f'''local ctx = storage.teams["{team}"]
        local id = (ctx.warp.timer_label_ids or {{}})[ctx.warp.current.surface.index]
        local o = id and rendering.get_object_by_id(id) return o and o.text or false''', "mdw")


def shown_name(sc, surface):
    return sc.s.js(f'local s = game.surfaces["{surface}"] return s and s.localised_name or false')


def wait_docked(sc, team, timeout=120):
    sc.s.wait(lambda: sc.s.state(team)["docked"], timeout, what="dock")
    time.sleep(0.5)
    return sc.s.state(team)


def resume_here(sc, c, team, tag="resume"):
    """An already connected member presses Resume; returns the state after the base has left the dock."""
    before = sc.s.state(team)
    sc.check(f"{tag}-click-registers", press_resume(sc, c, team), "the resume button was found and pressed")
    sc.s.wait(lambda: not sc.s.state(team)["docked"], 60, what="the base to leave the dock")
    time.sleep(2)
    return left_the_dock(sc, team, before, tag)


# ---------------------------------------------------------------------------------------------
def f_autodock(sc):
    """Default rule: the base docks a minute after the last member logs off, whatever the timer says."""
    c, team = setup_team(sc, "starter")
    c0 = real(fx.census(sc.s, team))
    r = rule(sc, team)
    sc.check("default-rule-is-dock-after-a-minute", r["rule"] == "dock" and r["delay"] == 60, json.dumps(r))
    spot = sc.s.js('''local p = game.get_player("alice") local s = p.physical_surface
        local pos = s.find_non_colliding_position("character", {6, 7}, 4, 0.5) p.teleport(pos) return {x = pos.x, y = pos.y}''')
    time.sleep(1.5)
    c.shot(os.path.join(scn.RESULTS, f"{sc.name}-online.png"))

    # a short absence docks nobody
    c.stop(); time.sleep(2)
    a1 = away(sc, team)
    sc.check("countdown-starts-at-logoff", bool(a1) and (a1.get("left") or 0) >= 55, json.dumps(a1))
    sc.note("label-while-counting", label_text(sc, team))
    time.sleep(20)
    c = sc.join("alice"); time.sleep(3)
    st, a2 = sc.s.state(team), away(sc, team)
    sc.check("short-absence-docks-nobody", st["docked"] is False and a2 is False, f'docked={st["docked"]} away={json.dumps(a2)}')

    # the real absence
    n0, t_leave, home = st["number"], sc.s.state(team)["tick"], st["surface"]
    c.stop(); time.sleep(1)
    st = wait_docked(sc, team)
    waited = (st["tick"] - t_leave) / 60
    sc.check("docks-about-a-minute-after-logoff", 57 <= waited <= 68, f"docked {waited:.1f} game seconds after the member left")
    sc.check("timer-had-not-run-out", st["timer"]["warp"] > 600, f'warp timer still at {st["timer"]["warp"]} s')
    sc.check("docking-is-not-a-warp", st["number"] == n0 and st["paused"] is True and st["held"] == home, f'warp number {st["number"]}, paused={st["paused"]}, world held: {st["held"]}')
    c1 = real(fx.census(sc.s, team))
    lost = {n: c0[n] - c1.get(n, 0) for n in c0 if c0[n] - c1.get(n, 0) > 0}
    sc.check("base-intact-on-the-dock", not lost, f"lost before docking: {lost}")
    a3 = away(sc, team)
    sc.check("away-record-says-offline-rule", bool(a3) and a3.get("reason") == "offline" and a3.get("lost") == 0, json.dumps(a3))
    sc.check("dock-has-a-readable-name", shown_name(sc, st["surface"]) == ["dw-gui.dock-surface-name"], json.dumps(shown_name(sc, st["surface"])))
    sc.note("label-docked", label_text(sc, team))

    # the return
    c = sc.join("alice"); time.sleep(3)
    keys = prompt_keys(sc)
    c.shot(os.path.join(scn.RESULTS, f"{sc.name}-prompt.png"))
    sc.check("dock-window-tells-what-happened", bool(keys) and {"dw-gui.dock-why-offline", "dw-gui.dock-lost-none"} <= set(keys), json.dumps(keys))
    sc.check("dock-window-says-it-is-a-pause-not-a-warp", bool(keys) and {"dw-gui.dock-held", "dw-gui.dock-safe-held"} <= set(keys), json.dumps(keys))
    sc.check("dock-window-says-where-the-rule-is-changed", bool(keys) and {"dw-gui.dock-rule-dock", "dw-gui.dock-rule-where"} <= set(keys), json.dumps(keys))
    faces = prompt_faces(sc)
    sc.check("title-and-button-name-the-world", bool(faces) and faces["title"] == "dw-gui.dock-title-held" and faces["button"] == "dw-gui.dock-resume-held", json.dumps(faces))
    inv = inventory(sc)
    sc.check("member-returns-to-the-spot-they-left", inv["surface"] == st["surface"] and abs(inv["x"] - spot["x"]) < 1.6 and abs(inv["y"] - spot["y"]) < 1.6,
             f'left at ({spot["x"]:.1f}, {spot["y"]:.1f}), back at ({inv["x"]:.1f}, {inv["y"]:.1f}) on {inv["surface"]}')
    resume_here(sc, c, team)
    sc.check("away-record-cleared-after-the-dock", away(sc, team) is False, json.dumps(away(sc, team)))
    g0 = sc.snap("arrived", team)["probe"]["gears"]
    time.sleep(15)
    g1 = sc.snap("arrived+15s", team)["probe"]["gears"]
    sc.check("production-restarts-after-resume", g1 > g0, f"gears {g0} -> {g1}")


def f_stay(sc):
    """The team picks the old rule: the base stays on its world until the warp timer runs out."""
    c, team = setup_team(sc, "starter")
    sc.s.lua(f'dw.offline.set_rule(storage.teams["{team}"], "stay")', "mdw")
    sc.check("rule-is-stay", rule(sc, team)["rule"] == "stay", json.dumps(rule(sc, team)))
    time.sleep(1.5)
    c.shot(os.path.join(scn.RESULTS, f"{sc.name}-online.png"))
    c.stop(); time.sleep(1)
    t0 = sc.s.state(team)["tick"]
    sc.ff(lambda st: st["tick"] - t0 >= 240 * 60 or st["docked"], speed=10, max_game_s=400, label="stay", team=team, snap_every=120)
    st, a = sc.s.state(team), away(sc, team)
    sc.check("stay-rule-does-not-dock-early", st["docked"] is False and bool(a) and a.get("left") is None,
             f'docked={st["docked"]} after {(st["tick"] - t0) / 60:.0f} game seconds offline, away={json.dumps(a)}')
    sc.s.lua(f'storage.teams["{team}"].timer.warp = 5', "mdw")
    st = wait_docked(sc, team, 40)
    a = away(sc, team)
    sc.check("docks-when-the-timer-runs-out", st["docked"] is True and a.get("reason") == "timer", json.dumps(a))
    c = sc.join("alice"); time.sleep(3)
    keys = prompt_keys(sc)
    c.shot(os.path.join(scn.RESULTS, f"{sc.name}-prompt.png"))
    sc.check("dock-window-says-timer", bool(keys) and "dw-gui.dock-why-timer" in keys, json.dumps(keys))


def f_pregen(sc):
    """No warp generator yet: logging off docks nobody, and the grace label names the clock that follows."""
    c, team = setup_team(sc, None, techs=("warp-platform-size-1",))
    time.sleep(2)
    text = label_text(sc, team)
    sc.check("grace-label-names-the-warp-clock", bool(text) and text[0] == "dw-gui.autowarp-unstable" and text[2] == "15:00", json.dumps(text))
    c.shot(os.path.join(scn.RESULTS, f"{sc.name}-label.png"))
    c.stop(); time.sleep(1)
    t0 = sc.s.state(team)["tick"]
    sc.ff(lambda st: st["tick"] - t0 >= 300 * 60 or st["docked"], speed=15, max_game_s=400, label="pregen", team=team, snap_every=150)
    st = sc.s.state(team)
    sc.check("team-without-generator-is-not-docked-early", st["docked"] is False and (st["timer"].get("evict") or 0) > 0,
             f'docked={st["docked"]}, grace left {st["timer"].get("evict")} s after 5 game minutes offline')

    # the grace runs out with the member online: the warp clock starts, nothing warps yet
    c = sc.join("alice"); time.sleep(3)
    sc.s.lua(f'storage.teams["{team}"].timer.evict = 64', "mdw")
    time.sleep(7)
    c.shot(os.path.join(scn.RESULTS, f"{sc.name}-grace-warning.png"))
    sc.s.lua(f'storage.teams["{team}"].timer.evict = 4', "mdw")
    sc.s.wait(lambda: sc.s.state(team)["timer"].get("active"), 20, what="the end of the grace")
    time.sleep(2)
    st2 = sc.s.state(team)
    sc.check("grace-end-starts-the-clock-and-warps-nobody", st2["number"] == 0 and st2["surface"] == st["surface"] and st2["timer"].get("evict") is None,
             f'warp number {st2["number"]}, still on {st2["surface"]}, evict={st2["timer"].get("evict")}')
    sc.check("first-warp-is-a-full-interval-away", st2["timer"]["base"] - 12 <= st2["timer"]["warp"] <= st2["timer"]["base"], f'warp timer {st2["timer"]["warp"]} s of {st2["timer"]["base"]} s')
    text = label_text(sc, team)
    sc.check("label-now-counts-down-to-the-warp", bool(text) and text[0] == "dw-gui.autowarp-countdown", json.dumps(text))
    ta = told(sc, team, "alice")
    sc.check("team-is-told-the-offline-rule-when-the-clock-starts", bool(ta) and ta["rule"] == "dock", json.dumps(ta))
    c.shot(os.path.join(scn.RESULTS, f"{sc.name}-clock-started.png"))
    sc.s.lua(f'storage.teams["{team}"].timer.warp = 3', "mdw")
    sc.s.wait(lambda: sc.s.state(team)["number"] == 1, 30, what="the first warp")
    sc.check("and-then-it-warps-as-any-team", sc.s.state(team)["number"] == 1, f'warp number {sc.s.state(team)["number"]}')


def f_stowaway(sc):
    """Biters stand on the platform when it docks: none reach the dock, and the dock window says so."""
    c, team = setup_team(sc, "starter")
    surf = sc.s.state(team)["surface"]
    sc.s.lua(f'for _, e in pairs(game.surfaces["{surf}"].find_entities_filtered{{name = "gun-turret", force = "{team}"}}) do e.destroy() end')
    time.sleep(1)
    c.stop(); time.sleep(1)
    sc.s.lua(f'storage.teams["{team}"].timer.warp = 3', "mdw")
    time.sleep(1.4)
    n = int(sc.s.lua(f"""local s = game.surfaces["{surf}"] local n = 0
        for _, pos in ipairs({{{{-3, -9}}, {{0, -9}}, {{3, -9}}, {{-9, 0}}, {{9, -6}}, {{0, 9.5}}}}) do
            local p = s.find_non_colliding_position("medium-biter", pos, 3, 0.5)
            if p and s.create_entity{{name = "medium-biter", position = p, force = "enemy"}} then n = n + 1 end
        end rcon.print(n)"""))
    st = wait_docked(sc, team, 30)
    en, a = enemies_on(sc, st["surface"]), away(sc, team)
    sc.check("dock-arrives-without-enemies", len(en) == 0, f"{len(en)} of the {n} biters on the platform reached the dock")
    sc.check("away-record-counts-them", bool(a) and 1 <= a.get("stowaways", 0) <= n, json.dumps(a))
    # one turns up later all the same: the sweep takes it
    sc.s.lua(f'game.surfaces["{st["surface"]}"].create_entity{{name = "small-biter", position = {{9, -5}}, force = "enemy"}}')
    time.sleep(8)
    sc.check("a-later-enemy-is-removed-too", len(enemies_on(sc, st["surface"])) == 0, f'{len(enemies_on(sc, st["surface"]))} enemies on the dock 8 s after one was placed')
    c = sc.join("alice"); time.sleep(3)
    keys = prompt_keys(sc)
    c.shot(os.path.join(scn.RESULTS, f"{sc.name}-prompt.png"))
    sc.check("dock-window-mentions-them", bool(keys) and "dw-gui.dock-stowaways" in keys, json.dumps(keys))
    after = resume_here(sc, c, team)
    near = [e for e in enemies_on(sc, after["surface"]) if abs(e["x"]) < 13 and abs(e["y"]) < 13]
    sc.check("no-biters-carried-to-the-next-world", len(near) == 0, f"{len(near)} enemies on the platform right after arriving")


def f_burner(sc):
    """Fuel burners stop on the dock and start again after Resume."""
    c, team = setup_team(sc, "starter")
    surf = sc.s.state(team)["surface"]
    sc.s.lua(f"""local s = game.surfaces["{surf}"]
        local f2 = s.create_entity{{name = "stone-furnace", position = {{-4, -3}}, force = "{team}"}}
        f2.insert{{name = "coal", count = 50}} f2.insert{{name = "iron-ore", count = 200}}
        s.create_entity{{name = "wooden-chest", position = {{-4.5, -5.5}}, force = "{team}"}}
        local bi = s.create_entity{{name = "burner-inserter", position = {{-4.5, -4.5}}, force = "{team}", direction = defines.direction.south}}
        bi.insert{{name = "coal", count = 5}}""")

    def counts(surface):
        return sc.s.js(f"""local s = game.surfaces["{surface}"] local o = {{plates = 0, ore = 0, frozen = 0}}
            for _, f in pairs(s.find_entities_filtered{{name = "stone-furnace", position = {{-4, -3}}, radius = 1}}) do
                o.plates = o.plates + f.get_output_inventory().get_item_count("iron-plate")
                o.ore = o.ore + f.get_inventory(defines.inventory.crafter_input).get_item_count("iron-ore")
                o.furnace_off = f.disabled_by_script
            end
            for _, ch in pairs(s.find_entities_filtered{{name = "wooden-chest"}}) do o.plates = o.plates + ch.get_item_count("iron-plate") end
            for _, e in pairs(s.find_entities_filtered{{name = "burner-inserter"}}) do o.inserter_off = e.disabled_by_script end
            return o""")
    d = dock_quick(sc, team, c, seconds=6)
    dock = d["state"]["surface"]
    a = counts(dock)
    sc.ff(lambda st: st["tick"] - d["state"]["tick"] >= 300 * 60, speed=20, max_game_s=400, label="docked", team=team, snap_every=200)
    b = counts(dock)
    sc.note("dock-start", a); sc.note("dock-after-5min", b)
    sc.check("burner-furnace-stops-on-the-dock", b["plates"] == a["plates"] and b["ore"] == a["ore"] and b["furnace_off"] is True,
             f'plates {a["plates"]} -> {b["plates"]}, ore {a["ore"]} -> {b["ore"]} in 5 game minutes docked')
    sc.check("burner-inserter-stops-on-the-dock", b["inserter_off"] is True, f'disabled_by_script={b["inserter_off"]}')
    c2, after = rejoin_and_resume(sc, team)
    time.sleep(20)
    e = counts(after["surface"])
    sc.note("20s-after-arrival", e)
    sc.check("burners-run-again-after-resume", e["plates"] > b["plates"] and e["furnace_off"] is False and e["inserter_off"] is False,
             f'plates {b["plates"]} -> {e["plates"]}, furnace off={e["furnace_off"]}, inserter off={e["inserter_off"]}')


def f_floor(sc):
    """Floors unlocked after Platform Radar get their spectate radar, and floors show under a readable name."""
    c, team = setup_team(sc, None)
    sc.research(team, "platform-radar")
    time.sleep(1)
    sc.research(team, "factory-platform", "mining-platform", "power-platform")
    time.sleep(2)
    floors = sc.s.js(f'''local ctx, o = storage.teams["{team}"], {{}}
        for _, role in ipairs({{"factory", "mining", "power"}}) do
            local s = ctx.platform[role].surface
            o[role] = s and {{name = s.name, shown = s.localised_name or false, radars = s.count_entities_filtered{{name = "mts-passive-radar"}}}} or false
        end return o''', "mdw")
    sc.note("floors", floors)
    for role, f in floors.items():
        sc.check(f"{role}-floor-has-its-radar", bool(f) and f["radars"] >= 1, json.dumps(f))
        sc.check(f"{role}-floor-has-a-readable-name", bool(f) and bool(f["shown"]), json.dumps(f and f["shown"]))


def remaining(sc, team):
    """Ticks until spoiling for the test items, wherever they are on the team's surfaces, and the spare time the
    stacks of a frozen base carry at that moment (scripts/dock_spoilage.lua): half a minute right after a top-up,
    less every tick since."""
    return sc.s.js(f"""local out = {{chest = {{}}, belt = {{}}, hand = {{}}, ground = {{}}, enemies = 0}}
        local hold = storage.teams["{team}"].warp.spoil_hold
        out.spare = hold and math.max(0, 1800 - (game.tick - hold.last)) or 0
        local function left(stack) return stack.spoil_tick - game.tick end
        for _, name in ipairs(remote.call("mts-v1", "list_team_surfaces", "{team}")) do
            local s = game.surfaces[name]
            out.enemies = out.enemies + s.count_entities_filtered{{force = "enemy"}}
            for _, ch in pairs(s.find_entities_filtered{{name = "steel-chest", position = {{2.5, -3.5}}, radius = 0.5}}) do
                local inv = ch.get_inventory(defines.inventory.chest)
                for i = 1, #inv do if inv[i].valid_for_read then out.chest[inv[i].name] = left(inv[i]) end end
            end
            for _, b in pairs(s.find_entities_filtered{{type = "transport-belt", force = "{team}"}}) do
                for l = 1, 2 do for _, it in pairs(b.get_transport_line(l).get_detailed_contents()) do out.belt[#out.belt + 1] = left(it.stack) end end
            end
            for _, ins in pairs(s.find_entities_filtered{{name = "burner-inserter", force = "{team}"}}) do
                if ins.held_stack.valid_for_read then out.hand[#out.hand + 1] = left(ins.held_stack) end
            end
            for _, g in pairs(s.find_entities_filtered{{type = "item-entity"}}) do
                if g.stack.valid_for_read and g.stack.spoil_tick > 0 then out.ground[#out.ground + 1] = left(g.stack) end
            end
        end return out""", "mdw")


def f_eggs(sc):
    """Space Age: eggs about to hatch, in a chest, on a belt, in an inserter's hand and on the ground. Nothing spoils in an hour docked."""
    c, team = setup_team(sc, "starter")
    surf = sc.s.state(team)["surface"]
    out = sc.s.lua(f"""local s = game.surfaces["{surf}"]
        local ch = s.create_entity{{name = "steel-chest", position = {{2.5, -3.5}}, force = "{team}"}}
        local inv = ch.get_inventory(defines.inventory.chest)
        for _, it in ipairs({{{{"pentapod-egg", 10}}, {{"biter-egg", 10}}, {{"bioflux", 50}}, {{"agricultural-science-pack", 50}}}}) do inv.insert{{name = it[1], count = it[2]}} end
        for i = 1, #inv do if inv[i].valid_for_read then inv[i].spoil_percent = 0.93 end end
        local n = 0
        for i = 0, 2 do
            local b = s.create_entity{{name = "transport-belt", position = {{-6.5 + i, 8.5}}, force = "{team}", direction = defines.direction.east}}
            if b and b.get_transport_line(1).insert_at_back({{name = "pentapod-egg", count = 1}}) then n = n + 1 end
        end
        for _, b in pairs(s.find_entities_filtered{{type = "transport-belt", force = "{team}"}}) do
            for l = 1, 2 do for _, it in pairs(b.get_transport_line(l).get_detailed_contents()) do it.stack.spoil_percent = 0.93 end end
        end
        local ins = s.create_entity{{name = "burner-inserter", position = {{-8.5, 5.5}}, force = "{team}"}}
        local held = ins.held_stack.set_stack{{name = "biter-egg", count = 1}}
        if ins.held_stack.valid_for_read then ins.held_stack.spoil_percent = 0.93 end
        s.create_entity{{name = "item-on-ground", position = {{7.5, 8.5}}, stack = {{name = "pentapod-egg", count = 1}}}}
        for _, g in pairs(s.find_entities_filtered{{type = "item-entity"}}) do g.stack.spoil_percent = 0.93 end
        rcon.print("belt eggs " .. n .. ", hand set " .. tostring(held) .. " holds " .. tostring(ins.held_stack.valid_for_read))""")
    sc.note("placed-at-93-percent-spoiled", out)
    time.sleep(1)
    cen0 = real(fx.census(sc.s, team))
    r0 = remaining(sc, team)
    sc.note("ticks-left-before-docking", r0)
    sc.check("fixture-has-eggs-in-chest-belt-ground", "pentapod-egg" in r0["chest"] and len(r0["belt"]) >= 1 and len(r0["ground"]) >= 1, json.dumps(r0))
    d = dock_quick(sc, team, c, seconds=6)
    t0 = d["state"]["tick"]
    seen = 0
    sc.s.lua("game.speed = 40")
    try:
        while True:
            st = sc.s.state(team)
            seen = max(seen, remaining(sc, team)["enemies"])
            if (st["tick"] - t0) / 60 > 3600:
                break
            time.sleep(1.5)
    finally:
        sc.s.lua("game.speed = 1")
    r1 = remaining(sc, team)
    cen1 = real(fx.census(sc.s, team))
    lost = {n: cen0[n] - cen1.get(n, 0) for n in cen0 if cen0[n] - cen1.get(n, 0) > 0}
    sc.check("nothing-hatches-in-an-hour-docked", seen == 0, f"most enemies seen on the team's surfaces at once: {seen}")
    sc.check("docked-base-undamaged", not lost, f"lost on the dock: {lost}")
    sc.check("eggs-are-all-still-there", {"pentapod-egg", "biter-egg", "bioflux"} <= set(r1["chest"]) and len(r1["belt"]) == len(r0["belt"]),
             f'chest {sorted(r1["chest"])}, belt {len(r1["belt"])}, hand {len(r1["hand"])}, ground {len(r1["ground"])}')

    held = all(r0["chest"][n] - 900 <= r1["chest"].get(n, -1) <= r0["chest"][n] + 1800 for n in r0["chest"] if r0["chest"][n] > 0)
    sc.check("items-are-no-closer-to-spoiling-after-an-hour", held, f'ticks left before docking {r0["chest"]}, after an hour docked {r1["chest"]}')

    # resume: the clock runs again from where it stopped
    c = sc.join("alice"); time.sleep(3)
    sc.check("resume-click-registers", press_resume(sc, c, team), "the Resume warp button was found and pressed")
    time.sleep(3)
    r2 = remaining(sc, team)
    sc.note("ticks-left-after-thaw", r2)
    ok = all(r0["chest"][n] - 1500 <= r2["chest"].get(n, -1) <= r0["chest"][n] for n in r0["chest"] if r0["chest"][n] > 0)
    sc.check("spoil-clock-resumes-where-it-stopped", ok and all(0 < x <= r0["belt"][0] for x in r2["belt"]),
             f'chest before {r0["chest"]} after {r2["chest"]}; belt {r2["belt"]}; hand {r2["hand"]}; ground {r2["ground"]}')
    sc.s.wait(lambda: not sc.s.state(team)["docked"], 60, what="warp out of the dock")
    time.sleep(2)
    sc.check("arrives-after-resume", sc.s.state(team)["paused"] is False, json.dumps(sc.s.state(team)["surface"]))


# ---------------------------------------------------------------------------------------------
# MDW's tab in MTS's Team Settings
TAB_AT, RULE_X = (167, 69), 30     # from the window's corner, 1280x720, UI scale 1


def tab_state(sc, player):
    """MDW's tab in the player's Team Settings: is it showing, and what its two choices look like."""
    return sc.s.js(f'''local f = game.get_player("{player}").gui.screen["sb_team_settings_frame"]
        if not f then return false end
        local pane = f.sb_team_tabs
        local content = pane["sb_team_tab_mts-dimension-warp"]
        local root = content and content.dw_team_tab
        local o = {{tabs = #pane.tabs, built = root ~= nil, showing = false}}
        if not root then return o end
        for i, t in ipairs(pane.tabs) do if t.content == content then o.showing = pane.selected_tab_index == i end end
        for _, rule in ipairs({{"dock", "stay"}}) do
            local b = root["dw_offline_rule_" .. rule]
            o[rule] = {{picked = b.state, enabled = b.enabled}}
        end
        return o''')


def open_tab(sc, c):
    at = toggle_settings(sc, c, True)
    c.click(at["x"] + TAB_AT[0], at["y"] + TAB_AT[1]); time.sleep(1.0)
    return tab_state(sc, c.player)


def pick_rule(sc, c, team, want):
    """Clicks the radio button of a rule in the open tab. The tab's texts wrap differently per window width and
    language, so the button is looked for down the tab: a click on text does nothing. Returns the rule afterwards."""
    at = settings_open(sc, c.player)
    for dy in range(150, 470, 16):
        if rule(sc, team)["rule"] == want:
            break
        c.click(at["x"] + RULE_X, at["y"] + dy); time.sleep(0.7)
    return rule(sc, team)["rule"]


def told(sc, team, player):
    """When the member was last told the team's rule in chat, and which rule: {rule, tick}, or False."""
    return sc.s.js(f'''local t = storage.teams["{team}"].rule_told local p = game.get_player("{player}")
        return t and t[p.index] or false''', "mdw")


def panel_rule(sc, player):
    """The locale key of the "Offline:" line in the player's warp panel."""
    return sc.s.js(f'''local flow = game.get_player("{player}").gui.left.mod_gui_frame_flow
        local l = flow and flow.dw_frame and flow.dw_frame.warp_frame.offline_rule
        return l and l.visible and l.caption[1] or false''')


def f_tab(sc):
    """The offline rule sits in MTS's Team Settings, under the mod's own tab. Any member picks it with a click,
    the others see it at once, and each member is reminded of it in chat when it matters."""
    alice, team = setup_team(sc, None)
    bob = sc.join("bob")
    got = join_team(sc, alice, bob)
    sc.check("second-member-joins", got == team, f"bob is on {got}")
    for c in (alice, bob):
        c.click(300, 110); time.sleep(0.4)          # the recruiting hint
    free = {"dock": {"picked": True, "enabled": True}, "stay": {"picked": False, "enabled": True}}
    a = open_tab(sc, alice)
    alice.shot(os.path.join(scn.RESULTS, f"{sc.name}-leader.png"))
    sc.check("mdw-has-its-tab-in-team-settings", bool(a) and a["built"] and a["showing"] is True and a["tabs"] == 2, json.dumps(a))
    sc.check("leader-can-choose", all(a.get(k) == v for k, v in free.items()), json.dumps(a))
    b = open_tab(sc, bob)
    bob.shot(os.path.join(scn.RESULTS, f"{sc.name}-member.png"))
    sc.check("any-member-can-choose", bool(b) and all(b.get(k) == v for k, v in free.items()), json.dumps(b))

    t0 = sc.s.state(team)["tick"]
    sc.check("member-click-sets-stay", pick_rule(sc, bob, team, "stay") == "stay", json.dumps(rule(sc, team)))
    a = tab_state(sc, "alice")
    sc.check("leader-window-follows-at-once", a["stay"]["picked"] is True and a["dock"]["picked"] is False, json.dumps(a))
    sc.check("warp-panel-shows-the-rule", panel_rule(sc, "alice") == "dw-gui.offline-rule-stay", json.dumps(panel_rule(sc, "alice")))
    ta, tb = told(sc, team, "alice"), told(sc, team, "bob")
    sc.check("team-is-told-who-changed-it", bool(ta) and bool(tb) and ta["rule"] == tb["rule"] == "stay" and ta["tick"] >= t0, f"alice {json.dumps(ta)}, bob {json.dumps(tb)}")
    time.sleep(1.5)
    bob.shot(os.path.join(scn.RESULTS, f"{sc.name}-member-stay.png"))

    # the rule that was clicked is the rule the base follows
    toggle_settings(sc, alice, False); toggle_settings(sc, bob, False)
    alice.stop(); bob.stop(); time.sleep(1)
    t0 = sc.s.state(team)["tick"]
    sc.ff(lambda st: st["tick"] - t0 >= 150 * 60 or st["docked"], speed=10, max_game_s=300, label="stay", team=team, snap_every=120)
    st = sc.s.state(team)
    sc.check("clicked-rule-is-followed", st["docked"] is False, f'docked={st["docked"]} after {(st["tick"] - t0) / 60:.0f} game seconds with everyone offline')

    # reminders: the first one back is always told; a later joiner who knows the rule is not
    t1 = sc.s.state(team)["tick"]
    alice = sc.join("alice"); time.sleep(3)
    ta = told(sc, team, "alice")
    sc.check("first-member-back-is-reminded", bool(ta) and ta["tick"] >= t1, f"alice was last told at tick {ta and ta['tick']}, came back after tick {t1}")
    alice.shot(os.path.join(scn.RESULTS, f"{sc.name}-reminder.png"))
    bob = sc.join("bob"); time.sleep(3)
    tb = told(sc, team, "bob")
    sc.check("a-later-joiner-who-knows-the-rule-is-not-told-again", bool(tb) and tb["tick"] < t1, f"bob was last told at tick {tb and tb['tick']}, joined after tick {t1}")
    bob.stop(); time.sleep(1)

    alice.click(300, 110); time.sleep(0.4)
    a = open_tab(sc, alice)
    sc.check("rule-is-remembered", a.get("stay") == {"picked": True, "enabled": True}, json.dumps(a))
    t2 = sc.s.state(team)["tick"]
    sc.check("click-sets-dock-again", pick_rule(sc, alice, team, "dock") == "dock" and panel_rule(sc, "alice") == "dw-gui.offline-rule-dock",
             f'{json.dumps(rule(sc, team))}, panel {panel_rule(sc, "alice")}')
    toggle_settings(sc, alice, False)
    bob = sc.join("bob"); time.sleep(3)
    tb = told(sc, team, "bob")
    sc.check("a-member-who-missed-the-change-is-told-on-joining", bool(tb) and tb["rule"] == "dock" and tb["tick"] >= t2, json.dumps(tb))
    alice.stop(); bob.stop(); time.sleep(1)
    st = wait_docked(sc, team)
    sc.check("and-is-followed-too", st["docked"] is True and away(sc, team).get("reason") == "offline", json.dumps(away(sc, team)))


# ---------------------------------------------------------------------------------------------
# Enemies: removed from a frozen dock, and only there
MARK = "wooden-chest"       # of the enemy force: a stand-in enemy that nothing shoots and that harms nothing
EGG_CHEST = (2.5, -3.5)


def mark_enemy(sc, surface, pos=(6, 0)):
    return sc.s.js(f'''local s = game.surfaces["{surface}"]
        local p = s.find_non_colliding_position("{MARK}", {{{pos[0]}, {pos[1]}}}, 4, 0.5)
        return p ~= nil and s.create_entity{{name = "{MARK}", position = p, force = "enemy"}} ~= nil''')


def marks(sc, surface):
    return sc.s.js(f'local s = game.surfaces["{surface}"] return s and s.count_entities_filtered{{name = "{MARK}", force = "enemy"}} or -1')


def kills(sc, team):
    return sc.s.js(f'''local f, n = game.forces["{team}"], 0
        for _, s in pairs(game.surfaces) do for _, c in pairs(f.get_kill_count_statistics(s).input_counts) do n = n + c end end return n''')


def hatch(sc, surface, team, watch=6.0):
    """A pentapod egg with half a second left, in a chest on the platform. Returns what became of it:
    whether a live enemy was seen, and whether the egg is gone."""
    sc.s.lua(f'''local s = game.surfaces["{surface}"]
        local ch = s.find_entities_filtered{{name = "steel-chest", position = {{{EGG_CHEST[0]}, {EGG_CHEST[1]}}}, radius = 0.5}}[1]
            or s.create_entity{{name = "steel-chest", position = {{{EGG_CHEST[0]}, {EGG_CHEST[1]}}}, force = "{team}"}}
        local inv = ch.get_inventory(defines.inventory.chest)
        inv.insert{{name = "pentapod-egg", count = 1}}
        for i = 1, #inv do if inv[i].valid_for_read and inv[i].name == "pentapod-egg" then inv[i].spoil_tick = game.tick + 30 end end''')
    seen, end = 0, time.time() + watch
    while time.time() < end:
        seen = max(seen, sc.s.js(f'local s = game.surfaces["{surface}"] return s.count_entities_filtered{{force = "enemy"}} - s.count_entities_filtered{{name = "{MARK}", force = "enemy"}}'))
        time.sleep(0.15)
    eggs = sc.s.js(f'''local n = 0
        for _, ch in pairs(game.surfaces["{surface}"].find_entities_filtered{{name = "steel-chest"}}) do n = n + ch.get_item_count("pentapod-egg") end return n''')
    return {"enemies_seen": seen, "eggs_left": eggs}


def frozen(sc, team):
    return sc.s.js(f'''local w = storage.teams["{team}"].warp
        return {{frozen = w.dock_frozen == true, burners = w.frozen_burners and #w.frozen_burners or -1, spoil_hold = w.spoil_hold ~= nil,
                 since_top_up = w.spoil_hold and (game.tick - w.spoil_hold.last) or -1}}''', "mdw")


def clear_of_top_up(sc, team):
    """Waits until the next spoil top-up is well away, so an egg set to hatch now is not topped up first."""
    sc.s.wait(lambda: 60 <= frozen(sc, team)["since_top_up"] <= 1500, 45, what="a gap between spoil top-ups")


def f_frozen_only(sc):
    """Enemies are removed from a frozen dock and nowhere else. With the team online they are part of the game:
    on a live world, on a warp the team makes itself, and from the moment a member presses Resume."""
    alice, team = setup_team(sc, "starter")
    bob = sc.join("bob")
    other = sc.claim(bob)
    sc.research(other, "warp-generator-1")
    time.sleep(1)
    sc.s.lua(f'storage.teams["{other}"].timer.warp = 3000', "mdw")           # the other team stays where it is
    home, other_home = sc.s.state(team)["surface"], sc.s.state(other)["surface"]

    # 1. a live world, the member online
    sc.check("fixture-enemies-placed", mark_enemy(sc, home) and mark_enemy(sc, other_home), "one stand-in enemy on each team's platform")
    k0 = kills(sc, team)
    h = hatch(sc, home, team)
    time.sleep(6)
    k1 = kills(sc, team)
    sc.check("live-world-enemy-is-left-alone", marks(sc, home) == 1, f"{marks(sc, home)} of 1 still on the platform after 12 s")
    sc.check("live-world-hatchling-is-fought-not-removed", h["eggs_left"] == 0 and (k1 > k0 or h["enemies_seen"] > 0),
             f'egg hatched (eggs left {h["eggs_left"]}), enemies seen {h["enemies_seen"]}, kills by the team {k0} -> {k1}')

    # 2. a warp the team makes itself
    sc.s.lua(f'storage.teams["{team}"].timer.warp = 3', "mdw")
    sc.s.wait(lambda: sc.s.state(team)["number"] == 1, 40, what="the online warp")
    time.sleep(2)
    w1 = sc.s.state(team)["surface"]
    sc.check("enemy-on-the-platform-rides-an-online-warp", marks(sc, w1) == 1, f"{marks(sc, w1)} on the platform on {w1}, as before this change")

    # 3. the member logs off: nothing changes during the wait, the dock leaves them behind
    alice.stop(); time.sleep(30)
    st = sc.s.state(team)
    sc.check("enemy-stays-during-the-offline-wait", marks(sc, w1) == 1 and st["docked"] is False, f'{marks(sc, w1)} on the platform, docked={st["docked"]} 30 s after logoff')
    st = wait_docked(sc, team)
    dock, a = st["surface"], away(sc, team)
    sc.check("docking-leaves-enemies-behind", marks(sc, dock) == 0 and bool(a) and a.get("stowaways", 0) >= 1,
             f'{marks(sc, dock)} on the dock; the away record counts {a and a.get("stowaways")} left behind')
    sc.check("and-they-wait-on-the-world-the-base-left", st["held"] == w1 and marks(sc, w1) == 1, f'{marks(sc, w1)} of 1 still on {w1}, held={st["held"]}')

    # 4. frozen, nobody online
    mark_enemy(sc, dock); time.sleep(7)
    sc.check("frozen-dock-removes-a-later-enemy", marks(sc, dock) == 0, f"{marks(sc, dock)} on the dock 7 s after one was placed")
    clear_of_top_up(sc, team)
    k0 = kills(sc, team)
    h = hatch(sc, dock, team, watch=4)
    sc.check("frozen-dock-hatchling-is-gone-the-moment-it-hatches", h["eggs_left"] == 0 and h["enemies_seen"] == 0 and kills(sc, team) == k0,
             f'egg hatched (eggs left {h["eggs_left"]}), enemies seen {h["enemies_seen"]}, kills {k0} -> {kills(sc, team)}')

    # 5. a member is back but has not resumed: the base is still frozen
    alice = sc.join("alice"); time.sleep(3)
    mark_enemy(sc, dock); time.sleep(7)
    fz = frozen(sc, team)
    sc.check("back-but-not-resumed-is-still-frozen", marks(sc, dock) == 0 and fz["frozen"] is True, f"{marks(sc, dock)} on the dock, {json.dumps(fz)}")

    # 6. Resume: power is back, the team is there, enemies are theirs to fight
    sc.check("resume-click-registers", press_resume(sc, alice, team), "the Resume warp button was found and pressed")
    time.sleep(1.5)
    fz = frozen(sc, team)
    mark_enemy(sc, dock, pos=(-6, 6))
    k0 = kills(sc, team)
    h = hatch(sc, dock, team, watch=5)
    k1 = kills(sc, team)
    left = sc.s.state(team)
    sc.check("after-resume-the-freeze-is-lifted", fz["frozen"] is False and fz["burners"] == -1 and fz["spoil_hold"] is False, json.dumps(fz))
    sc.check("after-resume-enemy-is-left-alone", left["docked"] is True and marks(sc, dock) == 1,
             f'{marks(sc, dock)} of 1 on the dock with {left["timer"].get("dock")} s of the countdown left')
    sc.check("after-resume-hatchling-is-fought-not-removed", h["eggs_left"] == 0 and (k1 > k0 or h["enemies_seen"] > 0),
             f'egg hatched (eggs left {h["eggs_left"]}), enemies seen {h["enemies_seen"]}, kills {k0} -> {k1}')
    sc.s.wait(lambda: not sc.s.state(team)["docked"], 60, what="the base to leave the dock")
    time.sleep(2)
    w2 = sc.s.state(team)["surface"]
    sc.check("back-on-its-world-with-both", w2 == w1 and marks(sc, w2) == 2, f"{marks(sc, w2)} on the platform on {w2}: the one that waited there and the one that came with the base")
    sc.check("another-team-online-was-never-touched", marks(sc, other_home) == 1 and sc.s.state(other)["docked"] is False, f"{marks(sc, other_home)} of 1 on the other team's platform")


def f_captive(sc):
    """Space Age: a captive biter spawner in a docked base stays captive. Unfed and running, it turns into a wild nest after six minutes."""
    c, team = setup_team(sc, None)
    surf = sc.s.state(team)["surface"]
    made = sc.s.js(f'''local s = game.surfaces["{surf}"]
        local p = s.find_non_colliding_position("captive-biter-spawner", {{5.5, -5.5}}, 5, 0.5)
        local e = p and s.create_entity{{name = "captive-biter-spawner", position = p, force = "{team}", raise_built = true}}
        if not e then return false end
        e.insert{{name = "bioflux", count = 2}}
        return {{x = e.position.x, y = e.position.y, health = e.health}}''')
    sc.check("fixture-captive-spawner-on-the-platform", bool(made) and abs(made["x"]) <= 8.5 and abs(made["y"]) <= 8.5, json.dumps(made))

    def spawners():
        return sc.s.js(f'''local o = {{captive = 0, wild = 0, enemies = 0, health = -1, off = false}}
            for _, name in ipairs(remote.call("mts-v1", "list_team_surfaces", "{team}")) do
                local s = game.surfaces[name]
                o.enemies = o.enemies + s.count_entities_filtered{{force = "enemy"}}
                o.wild = o.wild + s.count_entities_filtered{{type = "unit-spawner"}}
                for _, e in pairs(s.find_entities_filtered{{name = "captive-biter-spawner", force = "{team}"}}) do
                    o.captive = o.captive + 1 o.health = e.health o.off = e.disabled_by_script
                end
            end return o''')
    d = dock_quick(sc, team, c, seconds=6)
    a = spawners()
    sc.ff(lambda st: st["tick"] - d["state"]["tick"] >= 20 * 3600, speed=20, max_game_s=1500, label="docked", team=team, snap_every=300)
    b = spawners()
    sc.note("on-docking", a); sc.note("after-20-minutes-docked", b)
    sc.check("captive-spawner-is-switched-off-with-the-base", a["captive"] == 1 and a["off"] is True, json.dumps(a))
    sc.check("still-captive-after-20-minutes-docked", b["captive"] == 1 and b["wild"] == 0 and b["enemies"] == 0 and b["health"] >= a["health"],
             f'captive {b["captive"]}, wild nests {b["wild"]}, enemies {b["enemies"]}, health {a["health"]} -> {b["health"]}')
    c2, after = rejoin_and_resume(sc, team)
    time.sleep(2)
    e = spawners()
    sc.check("captive-spawner-runs-again-after-resume", e["captive"] == 1 and e["off"] is False, json.dumps(e))


def f_restart_frozen(sc):
    """Space Age: the server restarts while a base is frozen in the dock. Still frozen afterwards: nothing spoils, burners stay off, Resume works."""
    c, team = setup_team(sc, "starter")
    surf = sc.s.state(team)["surface"]
    sc.s.lua(f'''local s = game.surfaces["{surf}"]
        local ch = s.create_entity{{name = "steel-chest", position = {{2.5, -3.5}}, force = "{team}"}}
        local inv = ch.get_inventory(defines.inventory.chest)
        for _, it in ipairs({{{{"pentapod-egg", 10}}, {{"biter-egg", 10}}, {{"bioflux", 50}}}}) do inv.insert{{name = it[1], count = it[2]}} end
        for i = 1, #inv do if inv[i].valid_for_read then inv[i].spoil_percent = 0.93 end end''')
    time.sleep(1)
    cen0, r0 = real(fx.census(sc.s, team)), remaining(sc, team)
    d = dock_quick(sc, team, c, seconds=6)
    f0 = frozen(sc, team)
    sc.check("frozen-on-docking", f0["frozen"] and f0["burners"] >= 1 and f0["spoil_hold"], json.dumps(f0))
    time.sleep(3)
    sc.s.server_stop()
    sc.s.server_start(sc.s.meta["save"])
    time.sleep(2)
    st, f1 = sc.s.state(team), frozen(sc, team)
    sc.check("still-docked-and-frozen-after-the-restart", st["docked"] and st["paused"] and f1["frozen"] and f1["burners"] == f0["burners"] and f1["spoil_hold"],
             f'docked={st["docked"]} paused={st["paused"]} {json.dumps(f1)}')
    t0 = st["tick"]
    sc.ff(lambda s2: s2["tick"] - t0 >= 600 * 60, speed=20, max_game_s=900, label="docked", team=team, snap_every=300)
    r1, cen1 = remaining(sc, team), real(fx.census(sc.s, team))
    held = all(r0["chest"][n] - 900 <= r1["chest"].get(n, -1) <= r0["chest"][n] + 1800 for n in r0["chest"])
    sc.check("nothing-spoils-in-ten-minutes-after-the-restart", held and r1["enemies"] == 0, f'ticks left before docking {r0["chest"]}, now {r1["chest"]}; enemies {r1["enemies"]}')
    sc.check("base-intact", cen1 == cen0, f"{sum(cen1.values())} of {sum(cen0.values())} buildings")
    c2, after = rejoin_and_resume(sc, team)
    time.sleep(3)
    f2, r2 = frozen(sc, team), remaining(sc, team)
    sc.check("freeze-lifted-after-resume", f2["frozen"] is False and f2["burners"] == -1 and f2["spoil_hold"] is False, json.dumps(f2))
    sc.check("spoil-clock-runs-again", all(0 < r2["chest"].get(n, -1) < r1["chest"][n] for n in r1["chest"]), f'{r1["chest"]} -> {r2["chest"]}')


EGG_CHEST_LUA = '''local s = game.surfaces["SURF"]
    local ch = s.create_entity{name = "steel-chest", position = {2.5, -3.5}, force = "TEAM"}
    local inv = ch.get_inventory(defines.inventory.chest)
    for _, it in ipairs({{"pentapod-egg", 10}, {"biter-egg", 10}, {"bioflux", 50}}) do inv.insert{name = it[1], count = it[2]} end
    for i = 1, #inv do if inv[i].valid_for_read then inv[i].spoil_percent = SPOILED end end'''


def egg_chest(sc, team, spoiled=0.93):
    """A chest of eggs and bioflux on the team's platform, part of the way to spoiling."""
    surf = sc.s.state(team)["surface"]
    sc.s.lua(EGG_CHEST_LUA.replace("SURF", surf).replace("TEAM", team).replace("SPOILED", str(spoiled)))


def held(at_dock, later):
    """True when no test item in the chest has lost or gained time since the base docked. A frozen stack carries
    up to half a minute of spare time, which runs down until the next top-up: each reading is taken without the
    spare time of its own moment, so it does not matter when between two top-ups it was made."""
    def own(reading, name):
        return reading["chest"].get(name, -10 ** 9) - reading["spare"]
    return all(abs(own(later, n) - own(at_dock, n)) <= 60 for n in at_dock["chest"])


def f_two_docked(sc):
    """Space Age: two teams docked at the same time are frozen each on its own. One resumes; the other stays frozen."""
    alice, t1 = setup_team(sc, "starter")
    bob = sc.join("bob")
    t2 = sc.claim(bob)
    sc.research(t2, "warp-generator-1", "warp-platform-size-1")
    time.sleep(1.5)
    sc.note("second-base", fx.base(sc.s, t2))
    names = [shown_name(sc, sc.s.state(t)["surface"]) for t in (t1, t2)]
    sc.check("both-first-worlds-show-the-same-planet-name", bool(names[0]) and names[0] == names[1], json.dumps(names))
    egg_chest(sc, t1); egg_chest(sc, t2)
    time.sleep(1)
    alice.stop(); time.sleep(7); bob.stop()
    s1, s2 = wait_docked(sc, t1), wait_docked(sc, t2)
    f1, f2 = frozen(sc, t1), frozen(sc, t2)
    a0, b0 = remaining(sc, t1), remaining(sc, t2)             # as they docked
    sc.check("both-teams-docked-and-frozen", s1["docked"] and s2["docked"] and f1["frozen"] and f2["frozen"] and f1["spoil_hold"] and f2["spoil_hold"],
             f"{t1}: {json.dumps(f1)}; {t2}: {json.dumps(f2)}")
    sc.check("each-on-its-own-dock", s1["surface"] != s2["surface"], f'{s1["surface"]} and {s2["surface"]}')
    t0 = sc.s.state(t1)["tick"]
    sc.ff(lambda st: st["tick"] - t0 >= 600 * 60, speed=20, max_game_s=900, label="both docked", team=t1, snap_every=300)
    a1, b1 = remaining(sc, t1), remaining(sc, t2)
    sc.check("nothing-spoils-on-either-in-ten-minutes", held(a0, a1) and held(b0, b1) and a1["enemies"] == 0 and b1["enemies"] == 0,
             f'{t1}: {a0["chest"]} -> {a1["chest"]}; {t2}: {b0["chest"]} -> {b1["chest"]}; enemies {a1["enemies"]} and {b1["enemies"]}')
    bob, after = rejoin_and_resume(sc, t2, player="bob", tag="second-team")
    time.sleep(2)
    f1, f2, s1 = frozen(sc, t1), frozen(sc, t2), sc.s.state(t1)
    sc.check("one-team-resumes-the-other-stays-frozen", f2["frozen"] is False and f1["frozen"] is True and s1["docked"] is True and s1["paused"] is True,
             f'{t2}: {json.dumps(f2)}; {t1}: docked={s1["docked"]} {json.dumps(f1)}')
    bob.stop(); time.sleep(1)
    t0 = sc.s.state(t1)["tick"]
    sc.ff(lambda st: st["tick"] - t0 >= 300 * 60, speed=20, max_game_s=600, label="one docked", team=t1, snap_every=300)
    a2 = remaining(sc, t1)
    sc.check("the-frozen-team-is-still-held-five-minutes-later", held(a0, a2) and a2["enemies"] == 0, f'{a0["chest"]} -> {a2["chest"]}; enemies {a2["enemies"]}')
    alice, after = rejoin_and_resume(sc, t1, tag="first-team")
    sc.check("and-resumes-too", frozen(sc, t1)["frozen"] is False, json.dumps(frozen(sc, t1)))


def f_upgrade(sc):
    """A save made with the released version, one base docked and one on its world with nobody online, is updated to this version."""
    alice, t1 = setup_team(sc, "starter")
    bob = sc.join("bob")
    t2 = sc.claim(bob)
    sc.research(t2, "warp-generator-1", "warp-platform-size-1")
    time.sleep(1.5)
    sc.note("second-base", fx.base(sc.s, t2))
    egg_chest(sc, t1, spoiled=0.5)
    old = sc.s.js('return {version = script.active_mods["mts-dimension-warp"], has_offline_rule = dw.offline ~= nil}', "mdw")
    sc.check("save-starts-on-the-released-version", old["has_offline_rule"] is False, json.dumps(old))
    cen1, cen2 = real(fx.census(sc.s, t1)), real(fx.census(sc.s, t2))
    r0 = remaining(sc, t1)
    bob.stop()
    d = dock_quick(sc, t1, alice, seconds=6)
    sc.s.lua(f'storage.teams["{t2}"].timer.warp = 800', "mdw")
    sc.check("released-version-docks-at-timer-zero", d["state"]["docked"] is True, f'docked on {d["state"]["surface"]}')
    sc.s.server_stop()

    sc.s.stage(dlc=sc.s.meta["dlc"])                    # the working tree
    info = os.path.join(sc.s.run, "mods", "mts-dimension-warp", "info.json")
    j = json.load(open(info))
    v = j["version"].split("."); v[-1] = str(int(v[-1]) + 1); j["version"] = ".".join(v)
    json.dump(j, open(info, "w"), indent=2)
    sc.note("mod-update", f'mts-dimension-warp {old["version"]} -> {j["version"]}')
    sc.s.server_start(sc.s.meta["save"])
    time.sleep(2)

    st, fz = sc.s.state(t1), frozen(sc, t1)
    sc.check("docked-base-is-frozen-the-new-way-on-update", st["docked"] and st["paused"] and fz["frozen"] and fz["burners"] >= 1 and fz["spoil_hold"],
             f'docked={st["docked"]} paused={st["paused"]} {json.dumps(fz)}')
    sc.check("every-team-gets-the-dock-rule", rule(sc, t1)["rule"] == "dock" and rule(sc, t2)["rule"] == "dock", f"{json.dumps(rule(sc, t1))} {json.dumps(rule(sc, t2))}")
    t_up = sc.s.state(t2)["tick"]
    st2 = wait_docked(sc, t2, 120)
    a2 = away(sc, t2)
    sc.check("offline-team-on-a-world-docks-a-minute-after-the-update", st2["docked"] and a2.get("reason") == "offline" and 50 <= (st2["tick"] - t_up) / 60 <= 75,
             f'docked {(st2["tick"] - t_up) / 60:.0f} game seconds after the server came back, {json.dumps(a2)}')
    sc.check("its-base-is-intact", real(fx.census(sc.s, t2)) == cen2, f"{sum(cen2.values())} buildings")
    t0 = sc.s.state(t1)["tick"]
    sc.ff(lambda s2: s2["tick"] - t0 >= 600 * 60, speed=20, max_game_s=900, label="docked", team=t1, snap_every=300)
    r1 = remaining(sc, t1)
    sc.check("nothing-spoils-or-hatches-after-the-update", r1["enemies"] == 0 and all(r1["chest"].get(n, -1) >= r0["chest"][n] - 1200 for n in r0["chest"]),
             f'ticks left before docking {r0["chest"]}, ten minutes after the update {r1["chest"]}; enemies {r1["enemies"]}')
    sc.check("docked-base-intact", real(fx.census(sc.s, t1)) == cen1, f"{sum(cen1.values())} buildings")

    alice = sc.join("alice"); time.sleep(3)
    keys = prompt_keys(sc)
    alice.shot(os.path.join(scn.RESULTS, f"{sc.name}-prompt.png"))
    sc.check("dock-window-of-an-old-dock-reads-right", bool(keys) and len(keys) >= 1, json.dumps(keys))
    after = resume_here(sc, alice, t1)
    fz = frozen(sc, t1)
    sc.check("freeze-lifted-after-resume", fz["frozen"] is False and fz["burners"] == -1 and fz["spoil_hold"] is False, json.dumps(fz))
    sc.check("an-old-dock-goes-on-to-the-next-world", after["number"] == 1 and real(fx.census(sc.s, t1)) == cen1, f'warp number {after["number"]}, {sum(cen1.values())} buildings')
    alice.stop(); time.sleep(1)
    bob, after2 = rejoin_and_resume(sc, t2, player="bob", tag="docked-after-the-update")
    sc.check("a-new-dock-comes-back-to-its-world", after2["number"] == 0 and real(fx.census(sc.s, t2)) == cen2, f'warp number {after2["number"]} on {after2["surface"]}, {sum(cen2.values())} buildings')


def f_admin_pause(sc):
    """A team an admin has paused stays where it stands: no offline dock while the pause holds. The wait starts when the pause is lifted."""
    alice, team = setup_team(sc, "starter")
    cen0 = real(fx.census(sc.s, team))
    bob = sc.join("bob")                       # a second admin, in the landing pen, on no team
    sc.s.lua('game.get_player("bob").admin = true')
    bob.click(*scn.WELCOME_CLOSE); time.sleep(0.6)
    alice.chat(f"/mts-pause {team}"); time.sleep(2)
    st = sc.s.state(team)
    sc.check("admin-pause-holds-the-team", st["paused"] is True and st["docked"] is False, f'paused={st["paused"]} docked={st["docked"]}')
    alice.stop(); time.sleep(1)
    t0 = sc.s.state(team)["tick"]
    time.sleep(150)
    st, a = sc.s.state(team), away(sc, team)
    sc.check("paused-team-is-not-docked", st["docked"] is False and st["paused"] is True and bool(a) and a.get("left") is None,
             f'docked={st["docked"]} after {(st["tick"] - t0) / 60:.0f} game seconds offline, away={json.dumps(a)}')
    bob.chat(f"/mts-resume {team}"); time.sleep(2)
    st = sc.s.state(team)
    sc.check("admin-lifts-the-pause", st["paused"] is False, f'paused={st["paused"]}')
    t1 = st["tick"]
    st = wait_docked(sc, team)
    waited = (st["tick"] - t1) / 60
    sc.check("the-wait-starts-when-the-pause-lifts", 50 <= waited <= 70 and away(sc, team).get("reason") == "offline", f"docked {waited:.0f} game seconds after the pause was lifted")
    sc.check("base-intact", real(fx.census(sc.s, team)) == cen0, f"{sum(cen0.values())} buildings")


def f_floor_items(sc):
    """Things lying on the platform that belong to nobody's force, a dropped item and the corpse of a member who died
    there, travel with it: on a warp, and to the dock and back, without being lost or doubled."""
    c, team = setup_team(sc, "starter")
    surf = sc.s.state(team)["surface"]
    sc.s.lua(f'''local s = game.surfaces["{surf}"]
        s.create_entity{{name = "item-on-ground", position = {{7.5, 8.5}}, stack = {{name = "iron-plate", count = 1}}}}
        local p = game.get_player("alice")
        p.insert{{name = "iron-gear-wheel", count = 77}}
        p.character.die()''')
    sc.s.wait(lambda: sc.s.js('return game.get_player("alice").character ~= nil'), 30, what="the member to respawn")
    time.sleep(1)

    def lying(surface):
        return sc.s.js(f'''local s = game.surfaces["{surface}"] local o = {{items = 0, corpses = 0, corpse_items = 0, corpse_force = false}}
            for _, e in pairs(s.find_entities_filtered{{type = "item-entity", area = {{{{-11, -11}}, {{11, 11}}}}}}) do o.items = o.items + 1 end
            for _, e in pairs(s.find_entities_filtered{{type = "character-corpse", area = {{{{-11, -11}}, {{11, 11}}}}}}) do
                o.corpses = o.corpses + 1 o.corpse_force = e.force.name
                local inv = e.get_inventory(defines.inventory.character_corpse)
                o.corpse_items = o.corpse_items + (inv and inv.get_item_count("iron-gear-wheel") or 0)
            end return o''')
    before = lying(surf)
    sc.note("before-the-warp", before)
    sc.check("fixture-item-and-corpse-on-the-platform", before["items"] >= 1 and before["corpses"] == 1 and before["corpse_items"] == 77, json.dumps(before))
    sc.s.lua(f'storage.teams["{team}"].timer.warp = 3', "mdw")
    sc.s.wait(lambda: sc.s.state(team)["number"] == 1, 40, what="the warp")
    time.sleep(2)
    after = lying(sc.s.state(team)["surface"])
    sc.note("after-the-warp", after)
    sc.check("dropped-item-survives-a-warp", after["items"] >= before["items"], f'{before["items"]} -> {after["items"]} items lying on the platform')
    sc.check("corpse-and-its-items-survive-a-warp", after["corpses"] == 1 and after["corpse_items"] == 77,
             f'corpses {before["corpses"]} -> {after["corpses"]}, gears in the corpse {before["corpse_items"]} -> {after["corpse_items"]}')
    world = sc.s.state(team)["surface"]
    c.stop(); time.sleep(1)
    st = wait_docked(sc, team)
    docked, left = lying(st["surface"]), lying(world)
    sc.check("they-go-to-the-dock-with-the-base", docked["items"] == after["items"] and docked["corpses"] == 1 and docked["corpse_items"] == 77, json.dumps(docked))
    sc.check("and-are-not-left-on-the-world-as-well", left["items"] == 0 and left["corpses"] == 0, json.dumps(left))
    c, back = rejoin_and_resume(sc, team)
    home = lying(back["surface"])
    sc.check("and-come-back-once", home["items"] == after["items"] and home["corpses"] == 1 and home["corpse_items"] == 77, json.dumps(home))


PERF_BASE = r"""
local s = game.surfaces[SURF]
s.request_to_generate_chunks({200, 0}, 4) s.force_generate_chunk_requests()
local tiles = {}
for x = 128, 271 do for y = -64, 63 do tiles[#tiles + 1] = {name = "refined-concrete", position = {x, y}} end end
for _, e in pairs(s.find_entities_filtered{area = {{126, -66}, {274, 66}}}) do if e.type ~= "character" then e.destroy() end end
s.set_tiles(tiles)
local n = {chests = 0, belts = 0, furnaces = 0, spoilable_stacks = 0}
for x = 0, 99 do for y = 0, 39 do
    local c = s.create_entity{name = "wooden-chest", position = {130.5 + x, -60.5 + y}, force = TEAM}
    n.chests = n.chests + 1
    if (x + y) % 3 == 0 then c.insert{name = "bioflux", count = 20} c.insert{name = "pentapod-egg", count = 5} n.spoilable_stacks = n.spoilable_stacks + 2
    else c.insert{name = "iron-plate", count = 50} end
end end
for x = 0, 99 do for y = 0, 39 do
    local b = s.create_entity{name = "transport-belt", position = {130.5 + x, -18.5 + y}, force = TEAM, direction = defines.direction.east}
    n.belts = n.belts + 1
    if x % 4 == 0 then b.get_transport_line(1).insert_at_back({name = "bioflux", count = 1}) n.spoilable_stacks = n.spoilable_stacks + 1 end
end end
for x = 0, 49 do for y = 0, 19 do
    local f = s.create_entity{name = "stone-furnace", position = {131 + x * 2, 25 + y * 2}, force = TEAM}
    f.insert{name = "coal", count = 5} n.furnaces = n.furnaces + 1
end end
return n
"""

PERF_RUN = r"""
local ctx = storage.teams[TEAM]
local function timed(what, fn, ...)
    local p = helpers.create_profiler()
    fn(...)
    p.stop()
    log({"", "FIELD_PERF " .. what .. " ", p})
end
timed("freeze", dw.dock_freeze.apply, TEAM, ctx)
ctx.warp.spoil_hold.last = game.tick - 1800
ctx.warp.spoil_hold.passes = 1
timed("top-up-known-holders", dw.dock_spoilage.top_up, TEAM, ctx)
ctx.warp.spoil_hold.last = game.tick - 1800
ctx.warp.spoil_hold.passes = 10
timed("top-up-full-rescan", dw.dock_spoilage.top_up, TEAM, ctx)
timed("enemy-sweep", function()
    for _, surface in pairs(dw.team_surfaces(ctx)) do for _, e in pairs(surface.find_entities_filtered{force = "enemy"}) do e.destroy() end end
end)
local frozen, held = #ctx.warp.frozen_burners, #ctx.warp.spoil_hold.holders
timed("thaw", dw.dock_freeze.lift, TEAM, ctx)
rcon.print(helpers.table_to_json({burners = frozen, holders = held}))
"""


def f_perf(sc):
    """What the dock freeze costs on a large base: 9,000 buildings, a third of the chests and a quarter of the belts holding things that spoil."""
    c, team = setup_team(sc, None)
    surf = sc.s.state(team)["surface"]
    built = sc.s.js(PERF_BASE.replace("SURF", f'"{surf}"').replace("TEAM", f'"{team}"'))
    sc.note("built", built)
    sc.check("fixture-9000-buildings", bool(built) and built["chests"] + built["belts"] + built["furnaces"] == 9000, json.dumps(built))
    time.sleep(2)
    mark = sc.s.log_len()
    out = sc.s.lua(PERF_RUN.replace("TEAM", f'"{team}"'), "mdw")
    sc.note("frozen", out)
    time.sleep(1)
    ms = {}
    for line in sc.s.log_lines("FIELD_PERF", mark):
        m = re.search(r"FIELD_PERF (\S+) Duration: ([\d.]+)ms\s*$", line)
        if m:
            ms[m.group(1)] = float(m.group(2))            # the later line of a name wins
    sc.note("milliseconds", ms)
    limits = {"freeze": 500, "top-up-known-holders": 300, "top-up-full-rescan": 500, "enemy-sweep": 50, "thaw": 500}
    for what, limit in limits.items():
        sc.check(f"{what}-is-cheap", what in ms and ms[what] <= limit, f"{ms.get(what)} ms (limit {limit} ms; one game tick is 16.7 ms)")
    after = frozen(sc, team)
    sc.check("thawed-clean", after["frozen"] is False and after["burners"] == -1 and after["spoil_hold"] is False, json.dumps(after))


# ---------------------------------------------------------------------------------------------
# A dock under the offline rule is a pause: the world waits, and Resume lands back on it
def world_state(sc, surface):
    """What makes a world what it is: its enemies (biters, nests and worms: how many, and how many are switched off),
    where they and the stand-in marks are (an order-free checksum of kind and place), its pollution, evolution and
    time of day."""
    return sc.s.js(f"""local s = game.surfaces["{surface}"] if not s then return false end
        local n, off, sum = 0, 0, 0
        for _, e in pairs(s.find_entities_filtered{{force = "enemy"}}) do
            local alive = e.type == "unit" or e.type == "unit-spawner" or e.type == "turret"
            if alive then
                n = n + 1
                if e.disabled_by_script then off = off + 1 end
            end
            if alive or e.name == "{MARK}" then
                sum = (sum + (math.floor(e.position.x * 10) * 7919 + math.floor(e.position.y * 10) * 104729 + #e.name * 31) % 1000003) % 2147483647
            end
        end
        local cells, total = 0, 0
        for chunk in s.get_chunks() do
            local p = s.get_pollution({{chunk.x * 32 + 16, chunk.y * 32 + 16}})
            if p > 0 then cells = cells + 1 total = total + p end
        end
        return {{enemies = n, off = off, where = sum, polluted_chunks = cells, pollution = total, evolution = game.forces.enemy.get_evolution_factor(s),
                 daytime = s.daytime, freeze_daytime = s.freeze_daytime, name = s.localised_name or false}}""")


def held_record(sc, team):
    """What the mod kept of the held world when the base left it."""
    return sc.s.js(f"""local h = storage.teams["{team}"].warp.held if not h then return false end
        local total = 0 for _, c in pairs(h.pollution or {{}}) do total = total + c[3] end
        return {{since = h.since, polluted_chunks = #(h.pollution or {{}}), pollution = total, evolution = h.evolution and h.evolution[""], daytime = h.daytime,
                 name = h.name or false, attack_in = h.attack_in or false}}""", "mdw")


def attack_due(sc, team):
    """The tick the team's next forced attack order is due."""
    return sc.s.js(f'return storage.teams["{team}"].warp.next_forced_attack or false', "mdw")


WORLD_FIXTURES = """local s = game.surfaces["SURF"]
    local made = {biters = 0, nests = 0, marks = 0}
    s.request_to_generate_chunks({100, 64}, 2) s.force_generate_chunk_requests()
    for i = 1, 12 do
        local p = s.find_non_colliding_position("medium-biter", {88 + (i % 4) * 2, 58 + math.floor(i / 4) * 2}, 8, 0.5)
        if p and s.create_entity{name = "medium-biter", position = p, force = "enemy"} then made.biters = made.biters + 1 end
    end
    for _, pos in ipairs({{110, 70}, {118, 60}}) do
        local p = s.find_non_colliding_position("biter-spawner", pos, 8, 1)
        if p and s.create_entity{name = "biter-spawner", position = p, force = "enemy"} then made.nests = made.nests + 1 end
    end
    for _, pos in ipairs({{-6, 6}, {7, -2}, {0, -8}}) do
        local p = s.find_non_colliding_position("MARK", pos, 4, 0.5)
        if p and s.create_entity{name = "MARK", position = p, force = "enemy"} then made.marks = made.marks + 1 end
    end
    local f = s.create_entity{name = "stone-furnace", position = {-30, 0}, force = "TEAM"}
    f.insert{name = "coal", count = 50} f.insert{name = "iron-ore", count = 100}
    local t = s.create_entity{name = "gun-turret", position = {-30, 6}, force = "TEAM"}
    t.insert{name = "firearm-magazine", count = 50}
    s.pollute({0, 0}, 4000) s.pollute({40, 40}, 2500) s.pollute({-40, -40}, 900)
    return made"""


def off_platform(sc, surface, team):
    """The furnace and the turret the team left standing off the platform."""
    return sc.s.js(f"""local s = game.surfaces["{surface}"]
        local f = s.find_entities_filtered{{name = "stone-furnace", force = "{team}", position = {{-30, 0}}, radius = 1}}[1]
        local t = s.find_entities_filtered{{name = "gun-turret", force = "{team}", position = {{-30, 6}}, radius = 1}}[1]
        return {{furnace_off = f and f.disabled_by_script, turret_off = t and t.disabled_by_script,
                 plates = f and f.get_output_inventory().get_item_count("iron-plate") or -1, ore = f and f.get_item_count("iron-ore") or -1}}""")


def watched(sc, surface, team):
    """Whether the team (and so its spectators) can see the platform's place on a surface, and the label there."""
    return sc.s.js(f"""local s, ctx = game.surfaces["{surface}"], storage.teams["{team}"]
        local id = (ctx.warp.timer_label_ids or {{}})[s.index]
        local label = id and rendering.get_object_by_id(id)
        return {{radars = s.count_entities_filtered{{name = {{"mts-passive-radar", "mts-passive-radar-gradual"}}, force = "{team}"}}, visible = game.forces["{team}"].is_chunk_visible(s, {{0, 0}}),
                 label = label and label.text[1] or false}}""", "mdw")


def on_platform(sc, surface, team):
    """How much of the team's base stands on the platform's place on a surface. Multi-Team Support's own markers
    there are not the base: its spectate radar, and the anchor of its "team paused" alert."""
    return len(left_on_platform(sc, surface, team))


def left_on_platform(sc, surface, team):
    names = sc.s.js(f'''local o = {{}}
        for _, e in pairs(game.surfaces["{surface}"].find_entities_filtered{{force = "{team}", area = {{{{-11, -11}}, {{11, 11}}}}}}) do o[#o + 1] = e.name end
        return o''')
    return [n for n in names if not n.startswith("mts-")]


def near(a, b, tolerance):
    return abs(a - b) <= tolerance


def f_same_world(sc):
    """Docking under the offline rule is a pause, not a way off a world. The world the base leaves waits as it was:
    its enemies where they stood, its pollution, evolution and time of day, the warp timer and the time on the planet.
    A server restart and an hour in the dock change nothing. Resume lands the base back on it."""
    c, team = setup_team(sc, "fort", techs=("warp-generator-1", "warp-platform-size-1", "platform-radar"))
    sc.s.lua(f'storage.teams["{team}"].timer.warp = 3', "mdw")
    sc.s.wait(lambda: sc.s.state(team)["number"] == 1, 40, what="the warp to a hostile world")
    time.sleep(2)
    world = sc.s.state(team)["surface"]
    made = sc.s.js(WORLD_FIXTURES.replace("SURF", world).replace("TEAM", team).replace("MARK", MARK))
    sc.check("fixture-enemies-nests-and-pollution", bool(made) and made["biters"] >= 8 and made["nests"] == 2 and made["marks"] == 3, json.dumps(made))
    sc.s.lua(f'storage.teams["{team}"].pollution = 600', "mdw")          # some of the pressure a long stay builds up
    sc.s.lua('local p = game.get_player("alice") p.insert{name = "iron-gear-wheel", count = 77} p.teleport({-34, 3})')
    time.sleep(8)
    cen0, inv0 = real(fx.census(sc.s, team)), inventory(sc)
    c.shot(os.path.join(scn.RESULTS, f"{sc.name}-before.png"))
    c.stop(); time.sleep(1)
    st = wait_docked(sc, team)
    w1, kept, off1 = world_state(sc, world), held_record(sc, team), off_platform(sc, world, team)
    sc.note("world-as-it-was-left", kept); sc.note("world-while-held", w1)

    sc.check("docking-is-a-pause-the-world-is-kept", st["held"] == world and st["number"] == 1 and bool(w1), f'on {st["surface"]}, held: {st["held"]}, warp number {st["number"]}')
    sc.check("base-stands-on-the-dock-only", on_platform(sc, world, team) == 0 and real(fx.census(sc.s, team)) == cen0,
             f'{on_platform(sc, world, team)} of the team\'s entities left on the platform\'s place; {sum(cen0.values())} buildings on the dock')
    sc.check("every-enemy-is-switched-off-where-it-stood", w1["enemies"] >= made["biters"] + made["nests"] and w1["off"] == w1["enemies"], f'{w1["off"]} of {w1["enemies"]} switched off')
    sc.check("enemies-on-the-platform-wait-there", marks(sc, world) == 3 and marks(sc, st["surface"]) == 0, f'{marks(sc, world)} of 3 on the world, {marks(sc, st["surface"])} on the dock')
    sc.check("pollution-is-taken-off-the-map-and-kept", w1["pollution"] == 0 and bool(kept) and kept["pollution"] > 5000 and kept["polluted_chunks"] >= 3,
             f'{w1["pollution"]:.0f} on the map; kept {kept and round(kept["pollution"])} over {kept and kept["polluted_chunks"]} chunks')
    sc.check("what-the-team-left-off-the-platform-is-switched-off", off1["furnace_off"] is True and off1["turret_off"] is True, json.dumps(off1))
    sc.check("the-world-shows-as-on-hold", bool(w1["name"]) and w1["name"][0] == "dw-gui.world-held-name" and w1["freeze_daytime"] is True, json.dumps(w1["name"]))
    seen = watched(sc, world, team)
    sc.check("and-can-be-watched-while-it-waits", seen["radars"] == 1 and seen["visible"] is True and seen["label"] == "dw-gui.world-held", json.dumps(seen))

    sc.s.server_stop()
    sc.s.server_start(sc.s.meta["save"])
    time.sleep(2)
    t0 = sc.s.state(team)["tick"]
    sc.ff(lambda s2: s2["tick"] - t0 >= 3600 * 60, speed=40, max_game_s=4000, label="held", team=team, snap_every=900)
    st2, w2, off2 = sc.s.state(team), world_state(sc, world), off_platform(sc, world, team)
    sc.check("a-restart-and-an-hour-later-nothing-has-moved", st2["held"] == world and w2["enemies"] == w1["enemies"] and w2["where"] == w1["where"] and w2["off"] == w2["enemies"],
             f'{w2["enemies"]} enemies (was {w1["enemies"]}), places checksum {w2["where"]} (was {w1["where"]}), {w2["off"]} switched off')
    sc.check("no-pollution-no-free-production-meanwhile", w2["pollution"] == 0 and off2["plates"] == off1["plates"] and off2["ore"] == off1["ore"],
             f'pollution {w2["pollution"]:.0f}; furnace off the platform: {off1["plates"]} -> {off2["plates"]} plates')
    sc.check("warp-timer-stood-still", st2["timer"]["warp"] == st["timer"]["warp"] and st2["pollution"] == st["pollution"],
             f'warp timer {st["timer"]["warp"]} -> {st2["timer"]["warp"]} s, pressure {st["pollution"]:.1f} -> {st2["pollution"]:.1f}')

    c = sc.join("alice"); time.sleep(3)
    keys, faces, me = prompt_keys(sc), prompt_faces(sc), inventory(sc)
    c.shot(os.path.join(scn.RESULTS, f"{sc.name}-prompt.png"))
    sc.check("dock-window-says-pause-not-warp", bool(keys) and {"dw-gui.dock-held", "dw-gui.dock-stowaways-held", "dw-gui.dock-safe-held", "dw-gui.dock-rule-dock"} <= set(keys)
             and faces["title"] == "dw-gui.dock-title-held" and faces["button"] == "dw-gui.dock-resume-held", f"{json.dumps(keys)} {json.dumps(faces)}")
    # (a member who is offline has no body in the world: it comes back with them, where they logged off)
    sc.check("member-who-logged-off-outside-joins-the-base-in-the-dock-unharmed", me["surface"] == st["surface"] and abs(me["x"]) < 11 and abs(me["y"]) < 11
             and me["items"] == inv0["items"] and bool(me["body"]) and me["body"]["health"] >= inv0["body"]["health"],
             f'logged off at ({inv0["x"]:.0f}, {inv0["y"]:.0f}) on {inv0["surface"]}; back on {me["surface"]} at ({me["x"]:.0f}, {me["y"]:.0f}) with {me["items"].get("iron-gear-wheel")} gears')
    before = sc.s.state(team)
    sc.check("resume-click-registers", press_resume(sc, c, team), "the resume button was found and pressed")
    time.sleep(4)
    faces, text = prompt_faces(sc), label_text(sc, team)
    c.shot(os.path.join(scn.RESULTS, f"{sc.name}-landing.png"))
    sc.check("countdown-says-landing-not-warp", bool(faces) and faces["status"] == "dw-gui.dock-status-landing" and bool(text) and text[0] == "dw-gui.autowarp-landing",
             f"{json.dumps(faces)} label {json.dumps(text)}")
    sc.s.wait(lambda: not sc.s.state(team)["docked"], 60, what="the landing")
    w3, off3 = world_state(sc, world), off_platform(sc, world, team)
    time.sleep(2)
    after = left_the_dock(sc, team, before, "return")
    c.shot(os.path.join(scn.RESULTS, f"{sc.name}-landed.png"))
    sc.note("world-right-after-landing", w3)
    # Read a second or two after the landing: the cloud has begun to spread again, and the planet's pressure may
    # have added one or two pulses to it (and with them a little evolution). f_perf_hold compares within one tick.
    pulse = 2 * st["pollution"] + 100
    sc.check("the-pollution-is-back", kept["pollution"] * 0.97 <= w3["pollution"] <= kept["pollution"] * 1.03 + pulse and near(w3["polluted_chunks"], kept["polluted_chunks"], 12),
             f'{w3["pollution"]:.0f} over {w3["polluted_chunks"]} chunks; left with {kept["pollution"]:.0f} over {kept["polluted_chunks"]}')
    sc.check("evolution-and-time-of-day-are-as-they-were", kept["evolution"] <= w3["evolution"] <= kept["evolution"] + 0.001 and near(w3["daytime"], kept["daytime"], 0.02) and w3["freeze_daytime"] is False,
             f'evolution {kept["evolution"]:.5f} -> {w3["evolution"]:.5f}, time of day {kept["daytime"]:.3f} -> {w3["daytime"]:.3f}')
    sc.check("the-enemies-are-there-and-awake", w3["off"] == 0 and w3["enemies"] >= w1["enemies"] - 6 and marks(sc, world) == 3,
             f'{w3["enemies"]} enemies (were {w1["enemies"]}), {w3["off"]} still switched off, {marks(sc, world)} of 3 on the platform')
    on_planet = lambda s2: (s2["tick"] - s2["world_time"]) / 60
    sc.check("time-on-the-planet-and-the-pressure-carry-on", near(on_planet(after), on_planet(st), 12) and st["pollution"] <= after["pollution"] <= st["pollution"] * 1.05 + 5,
             f'{on_planet(st):.0f} s on the planet when docked, {on_planet(after):.0f} s after landing; pressure {st["pollution"]:.1f} -> {after["pollution"]:.1f}')
    seen = watched(sc, world, team)
    sc.check("one-spectate-radar-again-and-the-timer-label", seen["radars"] == 1 and seen["label"] == "dw-gui.autowarp-countdown", json.dumps(seen))
    landed_at = kept["since"] + (after["world_time"] - st["world_time"])            # the time on the planet was moved on by the pause
    early = attack_due(sc, team) - landed_at - kept["attack_in"]
    sc.check("next-forced-attack-is-due-as-long-after-landing-as-it-was-at-docking", early in (0, 7200),
             f'{kept["attack_in"] / 60:.0f} s were left at docking; due {(attack_due(sc, team) - landed_at) / 60:.0f} s after landing')
    sc.check("base-and-its-outside-machines-run-again", real(fx.census(sc.s, team)) == cen0 and off3["furnace_off"] is False and off3["turret_off"] is False and bool(w3["name"]) and w3["name"][0] != "dw-gui.world-held-name",
             f'{sum(cen0.values())} buildings; {json.dumps(off3)}; shown as {json.dumps(w3["name"])}')


def f_dock_twice(sc):
    """A base can dock and come back to one world any number of times; only a warp ends that world. Here it docks
    twice, then the team warps by a vote: the world it was held on is gone, and nothing is left behind."""
    c, team = setup_team(sc, "starter")
    world, cen0 = sc.s.state(team)["surface"], real(fx.census(sc.s, team))
    for i in (1, 2):
        c.stop(); time.sleep(1)
        st = wait_docked(sc, team)
        sc.check(f"dock-{i}-holds-the-world", st["held"] == world and st["number"] == 0, f'on {st["surface"]}, held: {st["held"]}')
        c, after = rejoin_and_resume(sc, team, tag=f"return-{i}")
        sc.check(f"return-{i}-base-intact", real(fx.census(sc.s, team)) == cen0, f"{sum(cen0.values())} buildings")
        time.sleep(3)
    sc.s.lua(f'local t = storage.teams["{team}"] t.votes.count = t.votes.min_vote t.timer.manual_warp = 4', "mdw")      # a manual warp, voted through
    sc.s.wait(lambda: sc.s.state(team)["number"] == 1, 40, what="the manual warp")
    time.sleep(3)
    st, left = sc.s.state(team), surfaces(sc)
    sc.check("a-manual-warp-goes-on-to-the-next-world", st["number"] == 1 and st["surface"] != world and st["timer"]["warp"] >= st["timer"]["base"] - 15,
             f'warp number {st["number"]} on {st["surface"]}, timer {st["timer"]["warp"]} s')
    sc.check("and-ends-the-old-world", world not in left and not any("dock" in n for n in left), ", ".join(left))
    sc.check("base-intact-after-the-warp", real(fx.census(sc.s, team)) == cen0, f"{sum(cen0.values())} buildings")


def f_hold_planets(sc):
    """Space Age: the same pause on each planet. The base docks from Vulcanus, Fulgora, Gleba and Aquilo and lands
    back on each, with the planet's own enemies where they stood. (The wait before the dock is tested elsewhere:
    here the base is docked the moment the member has left.)"""
    c, team = setup_team(sc, "starter")
    cen0 = real(fx.census(sc.s, team))
    for planet in ("vulcanus", "fulgora", "gleba", "aquilo"):
        n = sc.s.state(team)["number"]
        sc.s.lua(f'local t = storage.teams["{team}"] t.warp.test_destination = "{planet}" t.timer.warp = 3', "mdw")
        sc.s.wait(lambda: sc.s.state(team)["number"] == n + 1, 60, what=f"the warp to {planet}")
        time.sleep(4)
        st = sc.s.state(team)
        world = st["surface"]
        if not sc.check(f"{planet}-reached", planet in world and st["docked"] is False, f"on {world}"):
            continue
        c.stop(); time.sleep(1.5)
        sc.s.lua(f'dw.warp.dock_offline("{team}", storage.teams["{team}"])', "mdw")
        time.sleep(1)
        d, w1 = sc.s.state(team), world_state(sc, world)
        time.sleep(10)
        w2 = world_state(sc, world)
        sc.check(f"{planet}-is-held", d["docked"] and d["held"] == world and w1["off"] == w1["enemies"] and w2["where"] == w1["where"] and w2["enemies"] == w1["enemies"],
                 f'held: {d["held"]}; {w1["enemies"]} enemies, {w1["off"]} switched off; places checksum {w1["where"]} -> {w2["where"]} over 10 s')
        c, after = rejoin_and_resume(sc, team, tag=planet)
        time.sleep(2)
        w3 = world_state(sc, world)
        sc.check(f"{planet}-runs-again", bool(w3) and w3["off"] == 0 and w3["freeze_daytime"] is False, f'{w3 and w3["enemies"]} enemies, {w3 and w3["off"]} still switched off')
    lost = {k: cen0[k] - real(fx.census(sc.s, team)).get(k, 0) for k in cen0}
    sc.note("buildings-lost-over-four-planets", {k: v for k, v in lost.items() if v})


ROUTES = """local ctx = storage.teams["TEAM"] local out = {}
    for name, r in pairs(ctx.teleporter) do
        if r.active and r.from and r.from.valid and r.to and r.to.valid then
            out[#out + 1] = {route = name, from = r.from.surface.name, to = r.to.surface.name}
        end
    end
    return out"""


def routes(sc, team):
    """The team's working doors between its surfaces: which surface each leads from and to."""
    return sc.s.js(ROUTES.replace("TEAM", team), "mdw")


def f_way_up(sc):
    """While a base is docked, the way up from the floors leads to the base in the dock. Nothing leads to the world
    on hold: no door, and none of the team's buildings stand on the platform's place. A member who logged off on the
    factory floor returns there, walks up through the door, and stands in the dock, with the base still frozen."""
    c, team = setup_team(sc, "starter", techs=("warp-generator-1", "warp-platform-size-1", "platform-radar", "factory-platform", "mining-platform", "power-platform"))
    time.sleep(2)
    world, floor = sc.s.state(team)["surface"], f"mdw-{team}-factory"
    r0 = routes(sc, team)
    sc.check("fixture-the-floor-has-its-door-up-to-the-platform", any(r["from"] == floor and r["to"] == world for r in r0), json.dumps(r0)[:400])
    spot = sc.s.js(f"""local gate = storage.teams["{team}"].teleporter["factory-to-warp"].from
        local p, s = game.get_player("alice"), gate.surface
        local pos = s.find_non_colliding_position("character", {{gate.position.x, gate.position.y + 4}}, 3, 0.5)
        p.teleport(pos, s)
        return {{x = pos.x, y = pos.y, door_x = gate.position.x, door_y = gate.position.y, surface = p.physical_surface.name}}""", "mdw")
    sc.note("member-logs-off-on-the-factory-floor", spot)
    time.sleep(1.5)
    c.stop(); time.sleep(1)
    st = wait_docked(sc, team)
    dock, r1 = st["surface"], routes(sc, team)
    to_world = [r for r in r1 if world in (r["from"], r["to"])]
    sc.check("no-door-leads-to-the-world-on-hold", st["held"] == world and bool(r1) and not to_world, f'{len(r1)} working doors: {json.dumps(r1)[:400]}')
    sc.check("the-door-up-from-the-floor-now-leads-to-the-dock", any(r["from"] == floor and r["to"] == dock for r in r1), json.dumps([r for r in r1 if r["from"] == floor]))
    sc.check("none-of-the-base-stands-on-the-world", not left_on_platform(sc, world, team), f"the team's buildings on the platform's place on {world}: {left_on_platform(sc, world, team) or 'none'}")

    c = sc.join("alice"); time.sleep(3)
    me = inventory(sc)
    sc.check("member-returns-on-the-floor-they-left", me["surface"] == floor, f'on {me["surface"]} at ({me["x"]:.1f}, {me["y"]:.1f})')
    c.shot(os.path.join(scn.RESULTS, f"{sc.name}-on-the-floor.png"))
    c.keydown("w")                                   # walk north, into the door
    try:
        sc.s.wait(lambda: inventory(sc)["surface"] != floor, 15, every=0.3, what="the door to take the member up")
    except TimeoutError:
        pass
    c.keyup("w")
    time.sleep(1.5)
    me, st2, fz, w = inventory(sc), sc.s.state(team), frozen(sc, team), world_state(sc, world)
    c.shot(os.path.join(scn.RESULTS, f"{sc.name}-walked-up.png"))
    sc.check("walking-up-lands-in-the-dock-not-on-the-world", me["surface"] == dock, f'now on {me["surface"]} at ({me["x"]:.1f}, {me["y"]:.1f})')
    sc.check("the-base-is-still-frozen-with-a-member-in-it", st2["docked"] and st2["paused"] and fz["frozen"] and st2["resume_chosen"] is False, f'docked={st2["docked"]} paused={st2["paused"]} {json.dumps(fz)}')
    sc.check("and-the-world-is-still-on-hold", st2["held"] == world and w["off"] == w["enemies"] and w["freeze_daytime"] is True, f'{w["off"]} of {w["enemies"]} enemies switched off')


# (Sent as one line: no Lua comments in it. A member's body is never held, so the count of running entities skips it.)
PERF_WORLD = r"""
local s = game.surfaces[SURF]
s.request_to_generate_chunks({0, 0}, 16) s.force_generate_chunk_requests()
local made = {enemies = 0, team = 0}
for x = -480, 480, 16 do for y = -480, 480, 16 do
    if (math.abs(x) > 40 or math.abs(y) > 40) and s.can_place_entity{name = "small-biter", position = {x, y}} then
        local e = s.create_entity{name = "small-biter", position = {x, y}, force = "enemy"}
        if e then e.disabled_by_script = true made.enemies = made.enemies + 1 end
    end
    s.set_pollution({x, y}, 40 + (x + y) % 30)
end end
for i = 0, 499 do
    local e = s.create_entity{name = "stone-furnace", position = {60 + (i % 50) * 2, -40 + math.floor(i / 50) * 2}, force = TEAM}
    if e then made.team = made.team + 1 end
end
for _, e in pairs(s.find_entities_filtered{force = "enemy"}) do if e.is_updatable then e.disabled_by_script = false end end
local chunks = 0 for _ in s.get_chunks() do chunks = chunks + 1 end
made.chunks = chunks made.natural_enemies = s.count_entities_filtered{force = "enemy"} - made.enemies
local ctx = storage.teams[TEAM]
local function timed(what, fn, ...)
    local p = helpers.create_profiler()
    fn(...)
    p.stop()
    log({"", "FIELD_PERF " .. what .. " ", p})
end
local function world()
    local on = 0
    for _, e in pairs(s.find_entities_filtered{force = {"enemy", TEAM}}) do
        if e.is_updatable and not e.disabled_by_script and e.type ~= "character" then on = on + 1 end
    end
    return {pollution = s.get_total_pollution(), here = s.get_pollution({208, -96}), evolution = game.forces.enemy.get_evolution_factor(s), daytime = s.daytime, running = on,
        attack_in = dw.forced_attack.ticks_left(ctx)}
end
game.forces.enemy.set_evolution_factor(0.4321, s)
made.before = world()
ctx.warp.previous = ctx.warp.current
dw.world_hold.keep(ctx)
timed("hold-the-world", dw.world_hold.begin, TEAM, ctx)
local held = ctx.warp.held
made.held_cells = #(held.pollution or {})
made.held = world()
timed("release-the-world", dw.world_hold.finish, TEAM, ctx, held)
ctx.warp.held = nil ctx.warp.previous = nil
made.after = world()
return made
"""


def f_perf_hold(sc):
    """What holding a world costs when the base docks and when it lands: a world of 1,500 chunks with 2,900 enemies,
    500 of the team's machines off the platform and pollution on 960 chunks."""
    c, team = setup_team(sc, None)
    surf = sc.s.state(team)["surface"]
    mark = sc.s.log_len()
    made = sc.s.js(PERF_WORLD.replace("SURF", f'"{surf}"').replace("TEAM", f'"{team}"'), "mdw")
    sc.note("world", made)
    sc.check("fixture-large-world", bool(made) and made["enemies"] >= 2500 and made["team"] == 500 and made["chunks"] >= 1400 and made["held_cells"] >= 900, json.dumps(made))
    b, h, a = made["before"], made["held"], made["after"]
    sc.check("held-everything-is-switched-off-and-the-cloud-is-gone", h["running"] == 0 and h["pollution"] == 0 and b["running"] >= 3400, json.dumps(h))
    sc.check("released-in-the-same-tick-the-world-is-exactly-as-it-was", a["running"] == b["running"] and abs(a["pollution"] - b["pollution"]) < 0.01 and a["here"] == b["here"]
             and a["evolution"] == b["evolution"] and a["daytime"] == b["daytime"] and a["attack_in"] == b["attack_in"] and b["pollution"] > 45000, f"before {json.dumps(b)}; after {json.dumps(a)}")
    time.sleep(1)
    ms = {}
    for line in sc.s.log_lines("FIELD_PERF", mark):
        m = re.search(r"FIELD_PERF (\S+) Duration: ([\d.]+)ms\s*$", line)
        if m:
            ms[m.group(1)] = float(m.group(2))
    sc.note("milliseconds", ms)
    for what in ("hold-the-world", "release-the-world"):
        sc.check(f"{what}-is-cheap", what in ms and ms[what] <= 500, f"{ms.get(what)} ms, once per dock (limit 500 ms; one game tick is 16.7 ms)")


# ---------------------------------------------------------------------------------------------
# The texts in Polish and Russian
LOCALE_SECTIONS = ("dw-messages", "dw-team-tab", "dw-gui")
KEPT_IN_ENGLISH = {"caption"}          # the tab's name, "Dimension Warp": a name, as "Team Settings" is
TR_HANDLER = """script.on_event(defines.events.on_string_translated, function(e)
    log("FIELD_TR " .. helpers.table_to_json({id = e.id, ok = e.translated, text = e.result})) end)"""


def locale_keys(lang):
    """The texts of the three sections as {(section, key): text} from the mod's locale file of a language."""
    out, sec = {}, None
    for line in open(os.path.join(rig.REPO, "locale", lang, "locale.cfg"), encoding="utf-8"):
        line = line.rstrip("\n")
        m = re.match(r"^\[(.+)\]$", line)
        if m:
            sec = m.group(1)
        elif "=" in line and not line.startswith((";", "#")) and sec in LOCALE_SECTIONS:
            k, v = line.split("=", 1)
            out[(sec, k)] = v
    return out


def translation_requests(en):
    """One request per text, and one per sample count for a text with plural forms: [(section, key, params)]."""
    out = []
    for (sec, key), text in en.items():
        counted = sorted({int(n) for n in re.findall(r"__plural_for_parameter__(\d+)__", text)})
        if not counted:
            out.append((sec, key, ["1:00", "2:00", "3:00"]))
        for count in (1, 2, 5, 12, 22, 101) if counted else ():
            out.append((sec, key, [str(count) if i + 1 in counted else "X" for i in range(3)]))
    return out


def translate(sc, player, requests):
    """Asks the player's own game for each text, the way the game shows it to them. Returns the answers in order."""
    mark = sc.s.log_len()
    sc.s.lua(TR_HANDLER)
    ids = []
    for i in range(0, len(requests), 20):
        batch = ", ".join('{"%s.%s", %s}' % (sec, key, ", ".join(f'"{p}"' for p in params)) for sec, key, params in requests[i:i + 20])
        ids += sc.s.js(f'return game.get_player("{player}").request_translations({{{batch}}})')
    got = {}
    end = time.time() + 30
    while len(got) < len(ids) and time.time() < end:
        time.sleep(1)
        for line in sc.s.log_lines(r"FIELD_TR \{", mark):           # not the echo of the command that set the handler
            row = json.loads(re.search(r"FIELD_TR (\{.*\})\s*$", line).group(1))
            got[row["id"]] = row
    sc.s.lua("script.on_event(defines.events.on_string_translated, nil)")
    return [got.get(i) for i in ids]


def f_locale(sc, lang):
    """Every text of the offline rule, the dock and the grace period exists in the language and comes out whole:
    no English left, no unfilled placeholder, plural forms that the game accepts. Asked of a real client in that
    language. The dock window is photographed in it."""
    en, own = locale_keys("en"), locale_keys(lang)
    missing = [k for _, k in en if (_, k) not in own]
    sc.check("every-text-has-a-translation", not missing, f"{len(own)} of {len(en)} texts; missing: {missing[:8]}")
    c, team = setup_team(sc, "starter")
    c.stop(); time.sleep(1)
    wait_docked(sc, team)
    c = sc.join("alice", locale=lang); time.sleep(4)
    c.shot(os.path.join(scn.RESULTS, f"{sc.name}-prompt.png"))
    requests = translation_requests(en)
    answers, bad, same = translate(sc, "alice", requests), [], []
    for (sec, key, params), row in zip(requests, answers):
        text = row and row["text"]
        if not (row and row["ok"] and text and "__" not in text and "Unknown key" not in text):
            bad.append(f"{key} {params}: {json.dumps(row, ensure_ascii=False)[:160]}")
        elif (sec, key) in own and own[(sec, key)] == en[(sec, key)] and re.search(r"[A-Za-z]{4}", en[(sec, key)]) and key not in KEPT_IN_ENGLISH:
            same.append(key)
    sc.note("texts-asked", len(requests)); sc.note("samples", [a and a["text"] for a in answers[:3]])
    sc.check("every-text-comes-out-whole", len(answers) == len(requests) and not bad, f"{len(requests) - len(bad)} of {len(requests)} whole; first problems: {bad[:4]}")
    sc.check("none-is-left-in-english", not same, f"identical to English: {sorted(set(same))[:8]}")
    after = resume_here(sc, c, team)
    time.sleep(2)
    c.shot(os.path.join(scn.RESULTS, f"{sc.name}-landed.png"))


# ---------------------------------------------------------------------------------------------
# A pause never brings a forced attack forward
def last_order(sc, team):
    """The tick the mod last ordered the biters around the team's platform to attack, or False."""
    return sc.s.js(f'return storage.teams["{team}"].warp.last_forced_attack or false', "mdw")


def f_attack_beat(sc):
    """The mod orders the biters around a platform to attack it every two minutes, once a team has been ten minutes on
    a planet. A pause must not bring that order forward. Here an order is due 100 s after the member logs off; the base
    docks after 60 s with 40 s left, and stays docked ten minutes. After the landing the order goes out 40 s later, not
    sooner, and the one after it two minutes on."""
    c, team = setup_team(sc, None)
    sc.s.lua('settings.global["dw-helper-enemy-force-attack"] = {value = 1}', "mdw")      # forced attacks from the first warp on; only the mod may set it
    sc.check("fixture-forced-attacks-from-warp-1", sc.s.js('return settings.global["dw-helper-enemy-force-attack"].value') == 1, "the setting took")
    sc.s.lua(f'storage.teams["{team}"].timer.warp = 3', "mdw")
    sc.s.wait(lambda: sc.s.state(team)["number"] == 1, 40, what="the first warp")
    time.sleep(2)
    sc.s.lua(f'local ctx = storage.teams["{team}"] ctx.warp.time = game.tick - 12 * 3600 dw.forced_attack.set_ticks_left(ctx, 100 * 60)', "mdw")
    sc.check("fixture-12-minutes-on-the-planet-no-order-yet", last_order(sc, team) is False, f"last order: {last_order(sc, team)}")
    c.stop(); time.sleep(1)
    st = wait_docked(sc, team)
    kept, due_docked = held_record(sc, team), attack_due(sc, team)
    sc.check("docked-with-about-40s-left-to-the-order", bool(kept) and 30 * 60 <= kept["attack_in"] <= 42 * 60, f'{kept and kept["attack_in"] / 60:.0f} s left when the base docked')
    sc.check("no-order-during-the-wait", last_order(sc, team) is False, f"last order: {last_order(sc, team)}")
    t0 = sc.s.state(team)["tick"]
    sc.ff(lambda s2: s2["tick"] - t0 >= 600 * 60, speed=20, max_game_s=900, label="docked", team=team, snap_every=300)
    sc.check("no-order-while-docked-for-ten-minutes", last_order(sc, team) is False and attack_due(sc, team) == due_docked, "no order went out and the team's beat did not move on")
    c, after = rejoin_and_resume(sc, team)
    landed_at = kept["since"] + (after["world_time"] - st["world_time"])
    due = attack_due(sc, team)
    sc.check("the-order-is-due-40s-after-landing-as-it-was", due - landed_at == kept["attack_in"], f'{kept["attack_in"] / 60:.1f} s were left; due {(due - landed_at) / 60:.1f} s after landing')
    sc.s.wait(lambda: sc.s.state(team)["tick"] >= due - 6 * 60, 60, what="the last seconds before the order")
    sc.check("nothing-is-ordered-before-it-is-due", last_order(sc, team) is False, f"6 s before it is due, last order: {last_order(sc, team)}")
    sc.s.wait(lambda: sc.s.state(team)["tick"] >= due + 4 * 60, 60, what="the order")
    sent = last_order(sc, team)
    sc.check("then-the-order-goes-out-on-time", sent is not False and due <= sent <= due + 60, f"due at tick {due}, sent at tick {sent}")
    sc.check("and-the-next-one-is-two-minutes-on", attack_due(sc, team) == due + 7200, f"next due {(attack_due(sc, team) - due) / 60:.0f} s after this one")


# ---------------------------------------------------------------------------------------------
# What docking and landing cost the server
PLATFORM_FILL = r"""
local ctx, s = storage.teams[TEAM], game.surfaces[SURF]
ctx.platform.warp.size = SIZE
dw.update_warp_platform_size(TEAM, ctx)
local half, n = SIZE / 2 - 2, 0
local function put(name, x, y, dir)
    if s.can_place_entity{name = name, position = {x, y}, direction = dir, force = TEAM} then
        local e = s.create_entity{name = name, position = {x, y}, direction = dir, force = TEAM}
        if e then n = n + 1 end
        return e
    end
end
for cx = -half, half - 4, 4 do for cy = -half, half - 4, 4 do
    local a = put("assembling-machine-2", cx + 1.5, cy + 1.5) if a then a.set_recipe("iron-gear-wheel") end
    put("inserter", cx + 3.5, cy + 0.5, defines.direction.west)
    local c = put("iron-chest", cx + 3.5, cy + 1.5) if c then c.insert{name = "iron-plate", count = 200} end
    put("small-electric-pole", cx + 3.5, cy + 2.5)
    for i = 0, 3 do
        local b = put("transport-belt", cx + i + 0.5, cy + 3.5, defines.direction.east)
        if b then b.get_transport_line(1).insert_at_back({name = "iron-plate", count = 1}) end
    end
end end
local chunks = 0 for _ in s.get_chunks() do chunks = chunks + 1 end
return {placed = n, on_platform = s.count_entities_filtered{force = TEAM, area = {{-SIZE / 2, -SIZE / 2}, {SIZE / 2, SIZE / 2}}}, chunks = chunks}
"""

FLOOR_FILL = r"""
local f = storage.teams[TEAM].platform.factory.surface
local n = 0
for x = 0, 59 do for y = 0, 49 do
    local name = (x % 10 == 0) and "stone-furnace" or "iron-chest"
    local e = f.create_entity{name = name, position = {200.5 + x * 2, 0.5 + y * 2}, force = TEAM}
    if e then n = n + 1 if name == "stone-furnace" then e.insert{name = "coal", count = 5} else e.insert{name = "iron-plate", count = 50} end end
end end
return n
"""

TIMED = r"""
local ctx = storage.teams[TEAM]
local undo = {}
local function watch(tbl, key, label)
    local f = tbl[key]
    tbl[key] = function(...)
        local p = helpers.create_profiler()
        local r = table.pack(f(...))
        p.stop()
        log({"", "FIELD_PERF " .. label .. "@SIZE ", p})
        return table.unpack(r, 1, r.n)
    end
    undo[#undo + 1] = function() tbl[key] = f end
end
watch(dw, "generate_surface", "part-new-world") watch(dw, "generate_dock_surface", "part-new-dock") watch(dw, "teleport_platform", "part-copy-platform-STEP")
watch(dw.dock_freeze, "apply", "part-freeze-base") watch(dw.world_hold, "begin", "part-hold-world") watch(dw.world_hold, "finish", "part-release-world")
local p = helpers.create_profiler()
ACTION
p.stop()
log({"", "FIELD_PERF STEP@SIZE ", p})
for _, f in pairs(undo) do f() end
rcon.print(helpers.table_to_json({number = ctx.warp.number, docked = ctx.warp.docked, surface = ctx.warp.current.name}))
"""

ACTIONS = [      # the four moves, each as the game makes it
    ("normal-warp", "ctx.timer.warp = 0 dw.warp.warp_timer(TEAM, ctx)"),
    ("dock", "dw.warp.dock_offline(TEAM, ctx)"),
    ("resume", "ctx.warp.resume_chosen = true dw.warp.dock_timer(TEAM, ctx)"),
    ("landing", "ctx.timer.dock = 1 dw.warp.dock_timer(TEAM, ctx)"),
]


def f_perf_dock(sc):
    """What a dock and a landing cost the server, next to a normal warp, on platforms of three sizes filled with
    machines, chests and loaded belts, and with 3,000 buildings on the factory floor below. Each move is one game tick:
    the time it takes is how long every player on the server waits in that tick."""
    c, team = setup_team(sc, None, techs=("warp-generator-1", "warp-platform-size-1", "platform-radar", "factory-platform", "mining-platform", "power-platform"))
    time.sleep(2)
    q = lambda v: f'"{v}"'
    sc.note("factory-floor-buildings", sc.s.js(FLOOR_FILL.replace("TEAM", q(team)), "mdw"))
    table = {}
    for size in (22, 64, 106):
        surf = sc.s.state(team)["surface"]
        filled = sc.s.js(PLATFORM_FILL.replace("TEAM", q(team)).replace("SURF", q(surf)).replace("SIZE", str(size)), "mdw")
        sc.note(f"platform-{size}", filled)
        time.sleep(2)
        mark, row = sc.s.log_len(), {"buildings": filled["on_platform"]}
        for step, action in ACTIONS:
            out = json.loads(sc.s.lua(TIMED.replace("ACTION", action).replace("STEP", step).replace("TEAM", q(team)).replace("SIZE", str(size)), "mdw"))
            row[step + "-state"] = out
            time.sleep(2.5)
        for line in sc.s.log_lines("FIELD_PERF", mark):
            m = re.search(r"FIELD_PERF (\S+)@%d Duration: ([\d.]+)ms\s*$" % size, line)
            if m:
                row[m.group(1)] = row.get(m.group(1), 0) + float(m.group(2)) if m.group(1).startswith("part-") else float(m.group(2))
        table[size] = row
        sc.note(f"milliseconds-{size}", {k: v for k, v in row.items() if not k.endswith("-state")})
        ok = row.get("dock-state", {}).get("docked") is True and row.get("landing-state", {}).get("docked") is False and all(k in row for k, _ in ACTIONS)
        sc.check(f"size-{size}-all-four-moves-ran", ok, json.dumps({k: v for k, v in row.items() if k.endswith("-state")})[:300])
    big = table.get(106, {})
    sc.check("a-dock-costs-no-more-than-two-normal-warps", bool(big) and big.get("dock", 1e9) <= 2 * big.get("normal-warp", 0) + 50,
             f'largest platform, {big.get("buildings")} buildings: normal warp {big.get("normal-warp")} ms, dock {big.get("dock")} ms, landing {big.get("landing")} ms')
    sc.check("a-landing-costs-no-more-than-two-normal-warps", bool(big) and big.get("landing", 1e9) <= 2 * big.get("normal-warp", 0) + 50,
             f'landing {big.get("landing")} ms against a normal warp of {big.get("normal-warp")} ms')


def pressure(sc, team):
    """The platform's own pollution pressure and the pulses since it started over (scripts/enemies.lua)."""
    return sc.s.js(f'local t = storage.teams["{team}"] return {{value = t.pollution, pulses = t.pollution_pulses or false}}', "mdw")


SEVEN_MINUTES_IN = "t.pollution = 50 t.pollution_pulses = 140"


def f_pressure(sc):
    """The platform's pollution pressure and its slow start: a pause keeps both where they were, a warp starts them
    over, and so does the landing from a dock that stands for a warp."""
    c, team = setup_team(sc, "starter")
    sc.s.lua(f'local t = storage.teams["{team}"] {SEVEN_MINUTES_IN}', "mdw")
    time.sleep(7)
    p0 = pressure(sc, team)
    sc.check("pressure-builds-on-a-world", 141 <= p0["pulses"] <= 145 and p0["value"] > 50, json.dumps(p0))

    # a pause: the dock under the offline rule, and back to the same world
    c.stop(); time.sleep(1.5)
    sc.s.lua(f'dw.warp.dock_offline("{team}", storage.teams["{team}"])', "mdw")
    time.sleep(1)
    world, p1 = sc.s.state(team), pressure(sc, team)
    time.sleep(12)
    p2 = pressure(sc, team)
    sc.check("a-docked-base-builds-no-pressure", world["docked"] is True and p2 == p1, f"{json.dumps(p1)} -> {json.dumps(p2)} over 12 s in the dock")
    c, _ = rejoin_and_resume(sc, team, tag="pause")
    st, p3 = sc.s.state(team), pressure(sc, team)
    sc.check("a-pause-keeps-the-pressure", st["number"] == world["number"] and p1["pulses"] <= p3["pulses"] <= p1["pulses"] + 6 and p3["value"] >= p1["value"],
             f"docked with {json.dumps(p1)}, back on warp {st['number']} with {json.dumps(p3)}")

    # a warp: a new world, and the pressure with its slow start begins again
    sc.s.lua(f'storage.teams["{team}"].timer.warp = 3', "mdw")
    sc.s.wait(lambda: sc.s.state(team)["number"] == world["number"] + 1, 60, what="the warp")
    time.sleep(2)
    p4 = pressure(sc, team)
    sc.check("a-warp-starts-the-pressure-over", p4["pulses"] <= 3 and p4["value"] < 1.1, json.dumps(p4))

    # a dock that stands for a warp: the timer runs out with nobody online, and Resume lands on the next world
    sc.s.lua(f'local t = storage.teams["{team}"] {SEVEN_MINUTES_IN} dw.offline.set_rule(t, "stay")', "mdw")
    c.stop(); time.sleep(1.5)
    sc.s.lua(f'storage.teams["{team}"].timer.warp = 4', "mdw")
    wait_docked(sc, team, 40)
    p5 = pressure(sc, team)
    c, _ = rejoin_and_resume(sc, team, tag="timer-dock")
    st, p6 = sc.s.state(team), pressure(sc, team)
    sc.check("a-dock-that-stands-for-a-warp-starts-it-over", st["number"] == world["number"] + 2 and p6["pulses"] <= 4 and p6["value"] < 1.1,
             f"docked with {json.dumps(p5)}, landed on warp {st['number']} with {json.dumps(p6)}")


def rest(sc, team):
    """The team's vote to dock on request (scripts/rest_dock.lua)."""
    return sc.s.js(f'''local t = storage.teams["{team}"] local votes, needed = dw.rest.tally("{team}", t)
        return {{open = t.rest ~= nil, votes = votes, needed = needed, left = t.rest and t.rest.left or false,
                 available = dw.rest.available("{team}", t)}}''', "mdw")


def press_dock(sc, c, team):
    """Clicks the Dock button of the warp panel; returns the height it was found at, or None. The button is the
    last thing in the panel, right under the Warp button, and the panel's height depends on the rows a player
    shows: so it is looked for from below, where a miss lands on the ground and does nothing."""
    for y in range(420, 150, -10):
        c.click(60, y); time.sleep(0.7)
        if rest(sc, team)["votes"] >= 1:
            return y
    return None


def vote_to_dock(sc, team, player):
    """A member's vote, cast the way the button casts it."""
    return sc.s.lua(f'''local p = game.get_player("{player}")
        local ok = dw.rest.vote(p, "{team}", storage.teams["{team}"]) dw.gui.update_manual_warp_button() rcon.print(tostring(ok))''', "mdw")


def f_rest(sc):
    """Docking on request: the members vote with the Dock button, the base docks after the wait of a manual warp, its
    world is held, the members stay online in the bay, and Resume lands the base back on the same world."""
    c, team = setup_team(sc, "starter")
    sc.s.lua('dw.gui.get_warp_frame(game.get_player("alice")).visible = true', "mdw")
    time.sleep(1.5)
    r0 = rest(sc, team)
    sc.check("dock-on-request-is-offered-once-the-clock-is-armed", r0["available"] is True and r0["open"] is False, json.dumps(r0))
    c.shot(os.path.join(scn.RESULTS, f"{sc.name}-panel.png"))

    # one member, standing off the platform: the vote stands at once
    sc.s.lua('game.get_player("alice").teleport({45, 40})')
    time.sleep(1)
    world, t0 = sc.s.state(team), sc.s.state(team)["tick"]
    found = press_dock(sc, c, team)
    sc.check("the-dock-button-casts-the-vote", found is not None, f"button found at y={found}")
    time.sleep(1.2)
    r1 = rest(sc, team)
    sc.check("the-wait-is-that-of-a-manual-warp", r1["votes"] == 1 and r1["needed"] == 1 and r1["left"] and 5 <= r1["left"] <= world["timer"]["manual_warp"],
             f'{json.dumps(r1)}; a manual warp would take {world["timer"]["manual_warp"]} s')
    c.shot(os.path.join(scn.RESULTS, f"{sc.name}-voted.png"))
    st = wait_docked(sc, team, 40)
    waited = (st["tick"] - t0) / 60
    sc.check("docks-after-that-wait", world["timer"]["manual_warp"] - 2 <= waited <= world["timer"]["manual_warp"] + 22, f"docked {waited:.1f} game seconds after the first click")
    sc.check("docking-on-request-is-a-pause", st["number"] == world["number"] and st["held"] == world["surface"] and st["paused"] is True and st["online"] is True,
             f'warp number {st["number"]}, held: {st["held"]}, paused={st["paused"]}, online={st["online"]}')
    a, me = away(sc, team), inventory(sc)
    sc.check("away-record-says-rest", bool(a) and a.get("reason") == "rest", json.dumps(a))
    sc.check("a-member-off-the-platform-comes-along", me["surface"] == st["surface"] and abs(me["x"]) < 13 and abs(me["y"]) < 13,
             f'was at (45, 40) on {world["surface"]}, now at ({me["x"]:.0f}, {me["y"]:.0f}) on {me["surface"]}')
    r2 = rest(sc, team)
    sc.check("the-vote-is-over-once-docked", r2["open"] is False and r2["available"] is False, json.dumps(r2))
    time.sleep(2)
    keys = prompt_keys(sc)
    c.shot(os.path.join(scn.RESULTS, f"{sc.name}-docked.png"))
    sc.check("dock-window-says-the-team-chose-it", bool(keys) and {"dw-gui.dock-why-rest", "dw-gui.dock-held", "dw-gui.dock-safe-held"} <= set(keys)
             and "dw-gui.dock-lost-none" not in keys, json.dumps(keys))
    timer0 = sc.s.state(team)["timer"]["warp"]
    time.sleep(6)
    sc.check("the-warp-timer-stands-still-in-the-dock", sc.s.state(team)["timer"]["warp"] == timer0, f'{timer0} s -> {sc.s.state(team)["timer"]["warp"]} s over 6 s')
    resume_here(sc, c, team, tag="rest")
    r3 = rest(sc, team)
    sc.check("dock-on-request-is-offered-again-after-landing", r3["available"] is True and r3["open"] is False, json.dumps(r3))

    # two members: one vote is not enough, and both wait in the bay
    bob = sc.join("bob")
    join_team(sc, c, bob)
    time.sleep(2.5)
    vote_to_dock(sc, team, "alice")
    time.sleep(13)
    r4, st4 = rest(sc, team), sc.s.state(team)
    sc.check("one-vote-of-two-docks-nobody", r4["votes"] == 1 and r4["needed"] == 2 and r4["left"] is False and st4["docked"] is False, f'{json.dumps(r4)}, docked={st4["docked"]}')
    vote_to_dock(sc, team, "bob")
    st5 = wait_docked(sc, team, 40)
    where = sc.s.js('local out = {} for _, n in ipairs({"alice", "bob"}) do out[n] = game.get_player(n).physical_surface.name end return out')
    sc.check("both-members-wait-in-the-bay", st5["online"] is True and where == {"alice": st5["surface"], "bob": st5["surface"]}, json.dumps(where))
    resume_here(sc, c, team, tag="rest-two")


# ---------------------------------------------------------------------------------------------
# What research gives by script is listed under the game's Bonuses window
BONUSES_BUTTON = (1131, 75)     # second in the row of buttons over the minimap, in the rig's window at its interface scale


def bonus_card(sc, player="alice"):
    """The card under the game's Bonuses window (scripts/bonus_card.lua) as the player has it:
    {open, card, lines}, each line as "key name-or-number number number"."""
    return sc.s.js(f'''local p = game.get_player("{player}") local card = p.gui.relative.dw_bonus_card local lines = {{}}
        for _, c in ipairs(card and card.cards.children or {{}}) do
            for _, e in ipairs(c.lines.children) do
                local cap = e.caption
                local name = type(cap[2]) == "table" and cap[2][1] or cap[2]
                lines[#lines + 1] = table.concat({{cap[1], tostring(name), tostring(cap[3]), tostring(cap[4])}}, " ")
            end
        end
        return {{open = p.opened_gui_type == defines.gui_type.bonus, card = card ~= nil, lines = lines}}''')


def f_bonus(sc):
    """The time on each world and the platform sizes a team has researched are listed on a card under the game's
    Bonuses window, which has no entry of its own for them. Opened with the game's button in a real client; the
    card follows a research that finishes while the window is open."""
    c, team = setup_team(sc, None)                      # warp generator 1 and warp platform size 1
    sc.research(team, "physical-projectile-damage-1")   # the game keeps its window locked until a bonus of its own
    time.sleep(1)
    sc.check("no-card-before-the-window-opens", bonus_card(sc)["card"] is False, json.dumps(bonus_card(sc)))
    c.click(*BONUSES_BUTTON); time.sleep(1.5)
    b1 = bonus_card(sc)
    sc.check("the-bonuses-window-opens", b1["open"] is True, json.dumps(b1))
    sc.check("the-card-lists-the-time-and-the-platform", b1["lines"] == [
        "dw-gui.bonus-time 15 nil nil", "dw-gui.bonus-platform dw-gui.bonus-warp-platform 22 22"], json.dumps(b1["lines"]))
    c.shot(os.path.join(scn.RESULTS, f"{sc.name}-first.png"))

    sc.research(team, "warp-generator-1-5", "warp-generator-2", "factory-platform")
    time.sleep(1.5)
    b2 = bonus_card(sc)
    sc.check("the-open-card-follows-a-research", b2["open"] is True and b2["lines"] == [
        "dw-gui.bonus-time 25 nil nil", "dw-gui.bonus-time-research 10 nil nil",
        "dw-gui.bonus-platform dw-gui.bonus-warp-platform 22 22",
        "dw-gui.bonus-platform space-location-name.produstia 20 20"], json.dumps(b2))
    sc.check("the-card-agrees-with-the-warp-timer", sc.s.state(team)["timer"]["base"] == 25 * 60, f'timer base {sc.s.state(team)["timer"]["base"]} s')
    c.shot(os.path.join(scn.RESULTS, f"{sc.name}-researched.png"))


# ---------------------------------------------------------------------------------------------
# Harvesters and the mobile gate: what the deploy item is for, and what stands on a world through a pause
HARVESTER_TECHS = ("warp-generator-1", "warp-platform-size-1", "factory-platform", "mining-platform", "mining-platform-upgrade-1",
                   "electrified-ground", "dimension-harvester-left-1", "dimension-harvester-right-1")
SPOTS = {"left": (-40, 0), "right": (40, 0)}     # on the world, a harvester's width clear of the platform
GATE_SPOT = (0, 40.5)                            # where the game puts a mobile gate built at (0, 40)
CLEAR_GROUND = """local s = game.surfaces["SURF"]
    s.request_to_generate_chunks({X, Y}, 2) s.force_generate_chunk_requests()
    for _, e in pairs(s.find_entities_filtered{area = {{X - 11, Y - 11}, {X + 11, Y + 11}}}) do
        if e.valid and e.type ~= "character" and e.type ~= "resource" then e.destroy() end
    end
    local tiles = {}
    for x = X - 11, X + 10 do for y = Y - 11, Y + 10 do tiles[#tiles + 1] = {name = "dirt-1", position = {x, y}} end end
    s.set_tiles(tiles)"""


def clear_ground(sc, surface, spot):
    """Open ground around a spot on a world, so that a placement there depends on the mod alone."""
    sc.s.lua(CLEAR_GROUND.replace("SURF", surface).replace("X", str(spot[0])).replace("Y", str(spot[1])))


def load_harvester(sc, team, side):
    """A chest with seven plates in the harvester's zone on the mining floor: what travels with it."""
    return sc.s.js(f"""local ctx, home = storage.teams["{team}"], dw.harvesters.{side}.center
        local chest = ctx.platform.mining.surface.create_entity{{name = "wooden-chest", position = {{home[1] + 3.5, home[2] + 3.5}}, force = "{team}"}}
        chest.insert{{name = "iron-plate", count = 7}} return chest.valid""", "mdw")


def harvesters(sc, team):
    """Each side: whether it is out, where its gate on the world stands, where its load is and how much of it, whether
    the mod's handle of the gate at home is a live entity, and whether the way between the two gates is linked."""
    return sc.s.js(f"""local ctx, out = storage.teams["{team}"], {{}}
        for _, side in ipairs({{"left", "right"}}) do
            local h, home = ctx.harvesters[side], dw.harvesters[side].center
            local is_out = h.deployed and h.mobile ~= nil and h.mobile.valid
            local surface = is_out and ctx.warp.current.surface or ctx.platform.mining.surface
            local centre = is_out and h.mobile.position or {{x = home[1], y = home[2]}}
            local chest = surface.find_entities_filtered{{name = "wooden-chest", force = "{team}", position = {{centre.x + 3.5, centre.y + 3.5}}, radius = 0.6}}[1]
            local way = ctx.teleporter["harvester-" .. side .. "-to-surface"]
            out[side] = {{out = h.deployed or false, at = is_out and {{h.mobile.position.x, h.mobile.position.y}} or false, surface = surface.name,
                plates = chest and chest.get_item_count("iron-plate") or -1, gate_handle = h.gate ~= nil and h.gate.valid,
                linked = way ~= nil and way.from ~= nil and way.to ~= nil and way.from.valid and way.to.valid}}
        end
        return out""", "mdw")


def deploy_items(sc, team, side, player="alice"):
    """How many of the side's deploy item the player carries, cursor included."""
    return sc.s.js(f'return game.get_player("{player}").get_item_count(storage.teams["{team}"].harvesters.{side}.mobile_name)', "mdw")


def stand(sc, surface, x, y, player="alice"):
    sc.s.lua(f'game.get_player("{player}").teleport({{{x}, {y}}}, game.surfaces["{surface}"])')
    time.sleep(0.5)


def build_from_cursor(sc, world, item, spot, player="alice"):
    """The player stands by a spot on the world and puts an item they carry down on it, from the cursor."""
    stand(sc, world, spot[0], spot[1] + 8, player)
    return sc.s.js(f"""local p = game.get_player("{player}")
        local stack = p.get_main_inventory().find_item_stack("{item}")
        if not stack then return "the player carries no {item}" end
        p.cursor_stack.swap_stack(stack)
        local ok = p.can_build_from_cursor{{position = {{{spot[0]}, {spot[1]}}}}}
        if ok then p.build_from_cursor{{position = {{{spot[0]}, {spot[1]}}}}} end
        if p.cursor_stack.valid_for_read then p.clear_cursor() end
        return ok""")


def deploy(sc, team, side, world, player="alice"):
    item = sc.s.js(f'return storage.teams["{team}"].harvesters.{side}.mobile_name', "mdw")
    return build_from_cursor(sc, world, item, SPOTS[side], player)


def mine(sc, team, side, where, player="alice"):
    """The player mines a harvester's gate as a right click does: the one at home on the mining floor, standing by
    it ("home"), or the one out on the world ("world")."""
    if where == "home":
        at = sc.s.js(f'local c = dw.harvesters.{side}.center return {{storage.teams["{team}"].platform.mining.surface.name, c[1], c[2] + 4}}', "mdw")
        stand(sc, at[0], at[1], at[2], player)
    return sc.s.js(f"""local p, ctx = game.get_player("{player}"), storage.teams["{team}"]
        local gate = ctx.harvesters.{side}.mobile
        if "{where}" == "home" then gate = ctx.platform.mining.surface.find_entity(dw.harvesters.{side}.name, dw.harvesters.{side}.center) end
        if not (gate and gate.valid) then return "no gate there" end
        return p.mine_entity(gate, true)""", "mdw")


def mobile_gate(sc, team):
    """The team's mobile gate: set up or not, where, how many chests, loaders and pipes stand by it, and whether the
    way from the warp gate leads to it."""
    return sc.s.js(f"""local ctx = storage.teams["{team}"] local gate, spot = ctx.warpgate.mobile_gate, dw.gate.mobile_gate_spot(ctx)
        local parts = 0
        if spot then
            for _, e in pairs(gate.surface.find_entities_filtered{{force = "{team}", area = {{{{spot.x - 5, spot.y - 0.5}}, {{spot.x + 5, spot.y + 1.5}}}}}}) do
                if e ~= gate and e.type ~= "character" and e.type ~= "electric-pole" then parts = parts + 1 end
            end
        end
        local way = ctx.teleporter["warp-gate-to-surface"]
        return {{set_up = spot ~= nil, at = spot and {{spot.x, spot.y}} or false, surface = (gate ~= nil and gate.valid) and gate.surface.name or false,
                 parts = parts, linked = way ~= nil and way.from ~= nil and way.to ~= nil and way.from.valid and way.to.valid and way.to == gate}}""", "mdw")


def f_harvester_item(sc):
    """Mining a harvester's gate at home on the mining floor calls a deployed harvester back, and hands over nothing
    then: the deploy item comes from that gate when the harvester is home, for taking it out. Picking the harvester
    up on the world hands the item back."""
    c, team = setup_team(sc, None, techs=HARVESTER_TECHS)
    world = sc.s.state(team)["surface"]
    clear_ground(sc, world, SPOTS["left"])
    load_harvester(sc, team, "left")
    sc.check("no-deploy-item-to-start-with", deploy_items(sc, team, "left") == 0, f'{deploy_items(sc, team, "left")} carried')

    took = mine(sc, team, "left", "home")
    h = harvesters(sc, team)["left"]
    sc.check("the-gate-of-a-harvester-at-home-hands-over-the-deploy-item", took is True and deploy_items(sc, team, "left") == 1,
             f'mined={took}, {deploy_items(sc, team, "left")} carried')
    sc.check("the-gate-at-home-stands-again-after-mining", h["gate_handle"] is True and h["out"] is False, json.dumps(h))

    placed = deploy(sc, team, "left", world)
    time.sleep(0.5)
    h = harvesters(sc, team)["left"]
    sc.check("the-item-sends-the-harvester-out", placed is True and h["out"] is True and h["at"] == list(SPOTS["left"]) and h["plates"] == 7
             and h["linked"] is True and deploy_items(sc, team, "left") == 0, f'placed={placed}, {json.dumps(h)}, {deploy_items(sc, team, "left")} carried')

    called = mine(sc, team, "left", "home")
    time.sleep(0.5)
    h = harvesters(sc, team)["left"]
    sc.check("mining-the-gate-at-home-calls-the-harvester-back", called is True and h["out"] is False and h["plates"] == 7, f"mined={called}, {json.dumps(h)}")
    sc.check("calling-it-back-hands-over-no-item", deploy_items(sc, team, "left") == 0, f'{deploy_items(sc, team, "left")} carried')

    again = mine(sc, team, "left", "home")
    sc.check("the-next-click-on-the-gate-hands-the-item-over", again is True and deploy_items(sc, team, "left") == 1, f'mined={again}, {deploy_items(sc, team, "left")} carried')

    placed = deploy(sc, team, "left", world)
    time.sleep(0.5)
    picked = mine(sc, team, "left", "world")
    time.sleep(0.5)
    h = harvesters(sc, team)["left"]
    sc.check("picking-it-up-on-the-world-hands-the-item-back", placed is True and picked is True and h["out"] is False and h["plates"] == 7
             and deploy_items(sc, team, "left") == 1, f'placed={placed}, mined={picked}, {json.dumps(h)}, {deploy_items(sc, team, "left")} carried')


def f_harvester_dock(sc):
    """A base that pauses in the docking bay comes back to its world as it left it. Both harvesters and the mobile
    gate go home for the dock; after the landing they stand where they stood, with their load. A warp is no pause:
    after it they are home, as ever."""
    c, team = setup_team(sc, None, techs=HARVESTER_TECHS + ("dw-warp-gate-1",))
    world = sc.s.state(team)["surface"]
    for spot in list(SPOTS.values()) + [GATE_SPOT]:
        clear_ground(sc, world, spot)
    gate_item = sc.s.js(f'return storage.teams["{team}"].warpgate.mobile_type', "mdw")
    sc.s.lua(f"""local p, ctx = game.get_player("alice"), storage.teams["{team}"]
        p.insert{{name = ctx.harvesters.left.mobile_name, count = 1}} p.insert{{name = ctx.harvesters.right.mobile_name, count = 1}}
        p.insert{{name = ctx.warpgate.mobile_type, count = 1}}""", "mdw")
    out = {}
    for side in SPOTS:
        load_harvester(sc, team, side)
        out[side] = deploy(sc, team, side, world)
    out["gate"] = build_from_cursor(sc, world, gate_item, GATE_SPOT)
    time.sleep(1)
    h1, g1 = harvesters(sc, team), mobile_gate(sc, team)
    sc.check("both-harvesters-stand-on-the-world-with-their-load", all(out[s] is True and h1[s]["out"] is True and h1[s]["at"] == list(SPOTS[s])
             and h1[s]["surface"] == world and h1[s]["plates"] == 7 and h1[s]["linked"] is True for s in SPOTS), f"placed={json.dumps(out)}, {json.dumps(h1)}")
    sc.check("the-mobile-gate-is-set-up-on-the-world", out["gate"] is True and g1["set_up"] is True and g1["at"] == list(GATE_SPOT) and g1["surface"] == world
             and g1["parts"] >= 3 and g1["linked"] is True, json.dumps(g1))

    stand(sc, world, 0, 0)
    before = sc.s.state(team)
    vote_to_dock(sc, team, "alice")
    st = wait_docked(sc, team, 60)
    h2, g2 = harvesters(sc, team), mobile_gate(sc, team)
    kept = sc.s.js(f'local d = storage.teams["{team}"].warp.held.deployed return d and {{left = d.left or false, right = d.right or false, gate = d.gate or false}} or false', "mdw")
    sc.check("the-dock-is-a-pause-with-its-world-held", st["held"] == world and st["number"] == before["number"], f'held={st["held"]}, warp {st["number"]}')
    sc.check("docked-the-harvesters-are-home-with-their-load", all(h2[s]["out"] is False and h2[s]["surface"] != world and h2[s]["plates"] == 7 for s in SPOTS), json.dumps(h2))
    sc.check("docked-the-mobile-gate-is-stowed", g2["set_up"] is False, json.dumps(g2))
    sc.check("the-pause-keeps-where-each-stood", bool(kept) and all(kept[k] and [kept[k]["x"], kept[k]["y"]] == list(spot)
             for k, spot in list(SPOTS.items()) + [("gate", GATE_SPOT)]), json.dumps(kept))

    resume_here(sc, c, team, tag="pause")
    time.sleep(1)
    h3, g3 = harvesters(sc, team), mobile_gate(sc, team)
    sc.check("landed-the-harvesters-stand-where-they-stood-with-their-load", h3 == h1, f"before the dock {json.dumps(h1)}, after the landing {json.dumps(h3)}")
    sc.check("landed-the-mobile-gate-stands-where-it-stood", g3 == g1, f"before the dock {json.dumps(g1)}, after the landing {json.dumps(g3)}")
    stand(sc, world, SPOTS["left"][0], SPOTS["left"][1] + 9)
    time.sleep(1)
    c.shot(os.path.join(scn.RESULTS, f"{sc.name}-landed.png"))

    stand(sc, world, 0, 0)
    sc.s.lua(f'storage.teams["{team}"].timer.warp = 3', "mdw")
    sc.s.wait(lambda: sc.s.state(team)["number"] > before["number"], 60, what="the warp")
    time.sleep(2)
    h4, g4 = harvesters(sc, team), mobile_gate(sc, team)
    sc.check("after-a-warp-the-harvesters-are-home", all(h4[s]["out"] is False and h4[s]["plates"] == 7 for s in SPOTS), json.dumps(h4))
    sc.check("after-a-warp-the-mobile-gate-waits-by-the-warp-gate", g4["set_up"] is False and g4["surface"] == sc.s.state(team)["surface"], json.dumps(g4))


# ---- what an arrival asks of every machine on the server ------------------------------------------------------

def arrival(sc, team):
    """The world the team stands on: how many of its chunks are generated, the hidden radars at the platform's
    middle, and how far the team's chart reaches (chunk positions)."""
    return sc.s.js(f'''local ctx = storage.teams["{team}"] local s = ctx.warp.current.surface local force = game.forces["{team}"]
        local generated = 0
        for chunk in s.get_chunks() do if s.is_chunk_generated(chunk) then generated = generated + 1 end end
        local names = {{}}
        for _, r in pairs(s.find_entities_filtered{{name = {{"mts-passive-radar", "mts-passive-radar-gradual"}}, position = {{0, 0}}, radius = 2}}) do names[#names + 1] = r.name end
        local factory = ctx.platform.factory.surface
        local below = {{}}
        if factory and factory.valid then
            for _, r in pairs(factory.find_entities_filtered{{name = {{"mts-passive-radar", "mts-passive-radar-gradual"}}}}) do below[#below + 1] = r.name end
        end
        return {{surface = s.name, generated = generated, radars = names, factory_radars = below, tick = game.tick,
                 near = force.is_chunk_charted(s, {{2, -2}}), corner = force.is_chunk_charted(s, {{8, 8}}),
                 far_side = force.is_chunk_charted(s, {{-8, 7}}), beyond = force.is_chunk_charted(s, {{11, 11}})}}''', "mdw")


def f_arrival(sc):
    """A warp is worked out by the server and by every player's machine, whoever's team it is. On arrival only the
    chunks under the platform are generated at once, and the top floor's spectate radar reveals its ring over the
    first minutes, not in one go: the team still gets the same 17 by 17 chunks charted."""
    c, team = setup_team(sc, "starter")
    sc.research(team, "platform-radar", "factory-platform")
    time.sleep(2)
    a0 = arrival(sc, team)
    sc.note("home-world", a0)
    sc.check("the-top-floor-has-the-gradual-radar", a0["radars"] == ["mts-passive-radar-gradual"], json.dumps(a0))
    sc.check("the-factory-floor-keeps-the-plain-one", a0["factory_radars"] == ["mts-passive-radar"], json.dumps(a0))
    sc.s.lua(f'storage.teams["{team}"].timer.warp = 4', "mdw")
    sc.s.wait(lambda: sc.s.state(team)["number"] == 1, 30, every=0.2, what="the warp")
    a1 = arrival(sc, team)
    st = sc.s.state(team)
    sc.note("on-arrival", a1)
    sc.check("the-new-world-has-one-gradual-radar", a1["surface"] == st["surface"] and a1["radars"] == ["mts-passive-radar-gradual"], json.dumps(a1))
    sc.check("few-chunks-are-generated-on-arrival", a1["generated"] <= 120,
             f'{a1["generated"]} chunks generated when the base had just landed (the plain radar asked for 289 at once)')
    t0, a2 = time.time(), a1
    while time.time() - t0 < 200 and not (a2["corner"] and a2["far_side"]):
        time.sleep(5)
        a2 = arrival(sc, team)
    took = (a2["tick"] - a1["tick"]) / 60
    sc.note("ring-charted", dict(a2, seconds=round(took)))
    c.shot(os.path.join(scn.RESULTS, f"{sc.name}-ring-charted.png"))
    sc.check("the-whole-ring-is-charted-in-the-first-minutes", a2["corner"] is True and a2["far_side"] is True and a2["near"] is True,
             f'after {took:.0f} s: {json.dumps(a2)}')
    sc.check("and-it-took-its-time", took >= 20, f"the ring's far corners were charted {took:.0f} s after landing")
    sc.check("the-chart-stops-at-the-ring", a2["beyond"] is False, json.dumps(a2))
    sc.check("a-ring-of-chunks-and-what-the-member-sees-no-more", 289 <= a2["generated"] <= 420, f'{a2["generated"]} chunks generated')


# ---- a watcher from another team, when the watched team docks -------------------------------------------------

def watcher(sc, player, own_team):
    """How things stand for a player who may be watching another team: where the body and the view are, whose
    team MTS counts them in, whether MDW shows them its dock window, and whether their own team is docked."""
    return sc.s.js(f'''local p = game.get_player("{player}")
        local own = storage.teams["{own_team}"]
        return {{force = p.force.name, controller = p.controller_type, view = p.surface.name, body = p.physical_surface.name,
                 has_character = p.character ~= nil, effective = remote.call("mts-v1", "get_effective_force", p.index),
                 dock_window = p.gui.screen.dw_dock_prompt ~= nil, own_docked = own.warp.docked or false,
                 own_world = own.warp.current.name, own_paused = remote.call("mts-v1", "is_team_paused", "{own_team}"),
                 own_timer = own.timer.warp, own_active = own.timer.active}}''', "mdw")


def stop_spectating(sc, player):
    """Ends MTS spectating the way its own exit does."""
    out = sc.s.lua(f"""local ops
        for k, v in pairs(package.loaded) do if type(k) == "string" and k:find("spectator/ops%.lua$") and type(v) == "table" then ops = v end end
        if not (ops and ops.exit) then rcon.print("no-handler") return end
        ops.exit(game.get_player("{player}"))
        rcon.print("exited")""", "mts")
    time.sleep(1.5)
    return out


def f_watch_dock(sc):
    """A member watches another team from afar (MTS spectate) when that team's warp timer runs out with none of
    its own members online, so its base docks. The watcher's own team and base must be left as they were, and
    the watcher must get home."""
    alice, team1 = setup_team(sc, "starter")
    carol = sc.join("carol")
    team2 = sc.claim(carol)
    sc.research(team2, "warp-generator-1", "warp-platform-size-1")
    time.sleep(1)
    w0 = watcher(sc, "alice", team1)
    sc.note("spectate", spectate(sc, "alice", team2))
    w1 = watcher(sc, "alice", team1)
    sc.note("watching", w1)
    sc.check("the-watcher-sees-the-other-team", w1["force"] == "spectator" and w1["view"] != w1["body"] and w1["effective"] == team1, json.dumps(w1))
    carol.stop()
    time.sleep(2)
    sc.s.lua(f'storage.teams["{team2}"].timer.warp = 6', "mdw")
    d = wait_docked(sc, team2, 60)
    time.sleep(3)
    w2 = watcher(sc, "alice", team1)
    alice.shot(os.path.join(scn.RESULTS, f"{sc.name}-watching-the-dock.png"))
    sc.note("the-watched-team-docked", {k: d[k] for k in ("surface", "docked", "number", "paused")})
    sc.note("watcher-after-the-dock", w2)
    sc.check("the-watchers-team-is-not-docked", w2["own_docked"] is False and w2["own_paused"] is False, json.dumps(w2))
    sc.check("the-watchers-base-stays-on-its-world", w2["own_world"] == w0["own_world"] and w2["body"] == w0["body"], json.dumps(w2))
    sc.check("the-watcher-gets-no-dock-window", w2["dock_window"] is False, json.dumps(w2))
    sc.check("the-watcher-is-still-counted-in-their-own-team", w2["effective"] == team1, json.dumps(w2))
    time.sleep(8)
    w3 = watcher(sc, "alice", team1)
    sc.note("watcher-ten-seconds-later", w3)
    sc.check("nothing-changes-for-the-watcher-in-the-seconds-after", w3["own_docked"] is False and w3["dock_window"] is False and w3["own_paused"] is False, json.dumps(w3))
    sc.note("stop", stop_spectating(sc, "alice"))
    w4 = watcher(sc, "alice", team1)
    alice.shot(os.path.join(scn.RESULTS, f"{sc.name}-home-again.png"))
    sc.note("watcher-home-again", w4)
    sc.check("the-watcher-is-home-on-their-own-force", w4["force"] == team1 and w4["view"] == w4["body"] == w0["body"] and w4["has_character"] is True, json.dumps(w4))
    sc.check("their-team-runs-on-as-before", w4["own_docked"] is False and w4["own_paused"] is False and w4["own_active"] is True, json.dumps(w4))



SCENARIOS = {
    "f_autodock":(f_autodock, dict(title="Default rule: dock a minute after the last member logs off")),
    "f_stay": (f_stay, dict(title="Rule 'stay': on the world until the timer runs out")),
    "f_pregen": (f_pregen, dict(title="No warp generator: not docked early; the grace ends by starting the clock")),
    "f_stowaway": (f_stowaway, dict(title="Biters on the platform do not reach the dock")),
    "f_burner": (f_burner, dict(title="Fuel burners stop on the dock")),
    "f_floor": (f_floor, dict(title="Floors: spectate radar and readable names")),
    "f_eggs": (f_eggs, dict(title="Space Age: nothing spoils while docked", dlc=True)),
    "f_autodock_sa": (f_autodock, dict(title="Space Age: dock a minute after the last member logs off", dlc=True)),
    "f_tab": (f_tab, dict(title="Team Settings tab: any member picks the rule; reminders in chat")),
    "f_frozen_only": (f_frozen_only, dict(title="Enemies are removed from a frozen dock and nowhere else", dlc=True)),
    "f_captive": (f_captive, dict(title="Space Age: a captive spawner stays captive in the dock", dlc=True)),
    "f_restart_frozen": (f_restart_frozen, dict(title="Space Age: server restart while frozen in the dock", dlc=True)),
    "f_perf": (f_perf, dict(title="Cost of the dock freeze on 9,000 buildings", dlc=True)),
    "f_floor_items": (f_floor_items, dict(title="A dropped item and a corpse travel with the platform")),
    "f_admin_pause": (f_admin_pause, dict(title="An admin-paused team is not docked until the pause lifts")),
    "f_two_docked": (f_two_docked, dict(title="Space Age: two teams docked at once, frozen each on its own", dlc=True)),
    "f_upgrade": (f_upgrade, dict(title="Space Age: a 0.9.1 save is updated, one base docked and one on its world", dlc=True, rev="v0.9.1")),
    "f_same_world": (f_same_world, dict(title="A dock under the offline rule is a pause: the same world, as it was left")),
    "f_dock_twice": (f_dock_twice, dict(title="Dock and return twice on one world; a manual warp ends it")),
    "f_hold_planets": (f_hold_planets, dict(title="Space Age: dock and return on Vulcanus, Fulgora, Gleba and Aquilo", dlc=True)),
    "f_perf_hold": (f_perf_hold, dict(title="Cost of holding a large world")),
    "f_way_up": (f_way_up, dict(title="While docked, the way up from a floor leads to the dock, never to the held world")),
    "f_attack_beat": (f_attack_beat, dict(title="A pause never brings a forced attack forward")),
    "f_rest": (f_rest, dict(title="Docking on request: vote, wait, pause with the members online, land back")),
    "f_pressure": (f_pressure, dict(title="Pollution pressure: a pause keeps it, a warp starts it over")),
    "f_arrival": (f_arrival, dict(title="An arrival generates the platform's chunks at once and the radar's ring over the first minutes")),
    "f_watch_dock": (f_watch_dock, dict(title="Watching another team from afar when its warp turns into a dock")),
    "f_bonus": (f_bonus, dict(title="Research that works by script is listed under the game's Bonuses window")),
    "f_harvester_item": (f_harvester_item, dict(title="Calling a harvester home from the mining floor hands over no deploy item")),
    "f_harvester_dock": (f_harvester_dock, dict(title="A pause puts both harvesters and the mobile gate back where they stood")),
    "f_perf_dock": (f_perf_dock, dict(title="Cost of a dock and a landing next to a normal warp, three platform sizes")),
    "f_locale_pl": (lambda sc: f_locale(sc, "pl"), dict(title="The new texts in Polish, asked of a Polish client")),
    "f_locale_ru": (lambda sc: f_locale(sc, "ru"), dict(title="The new texts in Russian, asked of a Russian client")),
}

if __name__ == "__main__":
    import run
    sys.exit(run.main(sys.argv[1:]))
