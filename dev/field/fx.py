"""Fixtures and probes shared by the scenario scripts (sent as Lua over RCON)."""

# A small representative base on the 22 x 22 warp platform. Everything is
# created for the team by script, the way a player would have built it.
BASE = r"""
local s = game.surfaces[SURF]
local f = TEAM
for _, e in pairs(s.find_entities_filtered{area = {{-11, -11}, {11, 11}}, type = {"tree", "simple-entity", "cliff", "fish"}}) do e.destroy() end
for _, e in pairs(s.find_entities_filtered{area = {{-11, -11}, {11, 11}}, force = f}) do if e.type ~= "character" and not e.name:find("^dw%-") and not e.name:find("^mts%-") and e.name ~= "radio-station" then e.destroy() end end
local made = {}
local function mk(name, x, y, dir)
    local e = s.create_entity{name = name, position = {x, y}, force = f, direction = dir, raise_built = true}
    made[#made + 1] = name .. (e and "" or "!MISSING")
    return e
end
local tank = mk("storage-tank", -9, 7) tank.insert_fluid{name = "steam", amount = 25000, temperature = 165}
mk("steam-engine", -5, 8, defines.direction.east)
local tank2 = mk("storage-tank", 2, 7) tank2.insert_fluid{name = "steam", amount = 25000, temperature = 165}
mk("steam-engine", 6, 8, defines.direction.east)
mk("substation", 1, 1)
mk("solar-panel", -8.5, -6.5)
for i = 0, 1 do local a = mk("accumulator", 9, i * 2) if a then a.energy = 4000000 end end
local src = mk("steel-chest", -8.5, 3.5) src.insert{name = "iron-plate", count = 4000}
mk("inserter", -7.5, 3.5, defines.direction.west)
local asm = mk("assembling-machine-2", -5.5, 3.5) asm.set_recipe("iron-gear-wheel")
mk("inserter", -3.5, 3.5, defines.direction.west)
mk("steel-chest", -2.5, 3.5)
local lab = mk("lab", 4.5, 3.5) lab.insert{name = "automation-science-pack", count = 200}
local fur = mk("stone-furnace", -8, -3) fur.insert{name = "coal", count = 50} fur.insert{name = "iron-ore", count = 100}
local gt = mk("gun-turret", 9, -9) gt.insert{name = "firearm-magazine", count = 100}
local gt2 = mk("gun-turret", -9, -9) gt2.insert{name = "firearm-magazine", count = 100}
mk("laser-turret", 8, 5) mk("laser-turret", 6, -4)
rcon.print(table.concat(made, ","))
"""

# What the base is doing right now, summed over every surface the team owns.
PROBE = r"""
local f = game.forces[TEAM]
local out = {tick = game.tick, surfaces = {}, gears = 0, plates = 0, kills = 0}
for _, name in ipairs(remote.call("mts-v1", "list_team_surfaces", TEAM)) do
    local s = game.surfaces[name]
    if s and s.valid then
        local info = {entities = s.count_entities_filtered{force = TEAM}, enemies = s.count_entities_filtered{force = "enemy"},
            pollution = s.get_total_pollution(), solar_mult = s.solar_power_multiplier, daytime = s.daytime,
            peaceful = s.peaceful_mode, chunks = 0}
        for _ in s.get_chunks() do info.chunks = info.chunks + 1 end
        local st = f.get_item_production_statistics(s)
        out.gears = out.gears + st.get_input_count("iron-gear-wheel")
        out.plates = out.plates + st.get_input_count("iron-plate")
        local ks = f.get_kill_count_statistics(s)
        for _, n in pairs(ks.input_counts) do out.kills = out.kills + n end
        for _, e in pairs(s.find_entities_filtered{force = TEAM, type = {"accumulator", "lab", "assembling-machine", "ammo-turret", "electric-turret", "furnace", "radar", "generator", "solar-panel", "storage-tank"}}) do
            local k = e.name
            info[k] = info[k] or {n = 0, energy = 0, working = 0, health = 0, disabled = 0}
            local r = info[k]
            r.n = r.n + 1
            r.energy = r.energy + (e.energy or 0)
            r.health = r.health + e.health
            if e.status == defines.entity_status.working or e.status == defines.entity_status.normal then r.working = r.working + 1 end
            if e.disabled_by_script then r.disabled = r.disabled + 1 end
        end
        out.surfaces[name] = info
    end
end
local cur = f.current_research
out.research = cur and {name = cur.name, progress = f.research_progress} or false
local members = {}
for _, p in pairs(game.players) do
    local eff = remote.call("mts-v1", "get_effective_force", p.index)
    if eff == TEAM then
        members[p.name] = {connected = p.connected, surface = p.physical_surface.name, x = p.physical_position.x, y = p.physical_position.y,
            has_character = (p.character ~= nil), force = p.force.name}
    end
end
out.members = members
return out
"""


def base(sess, team="team-1", surface=None):
    surface = surface or sess.state(team)["surface"]
    return sess.lua(BASE.replace("SURF", f'"{surface}"').replace("TEAM", f'"{team}"'))


def probe(sess, team="team-1"):
    return sess.js(PROBE.replace("TEAM", f'"{team}"'))


# A well defended version of the base: a ring of gun turrets with piercing ammo.
FORT_EXTRA = r"""
local s = game.surfaces[SURF]
local n = 0
local function try(x, y)
    if s.can_place_entity{name = "gun-turret", position = {x, y}, force = TEAM} then
        local t = s.create_entity{name = "gun-turret", position = {x, y}, force = TEAM, raise_built = true}
        if t then t.insert{name = "piercing-rounds-magazine", count = 200} n = n + 1 end
    end
end
for i = -9, 9, 2 do try(i, -10) try(i, 10) try(-10, i) try(10, i) end
for i = -6, 6, 3 do try(i, -6) try(i, 6) end
rcon.print(n)
"""


def fort(sess, team="team-1", surface=None):
    surface = surface or sess.state(team)["surface"]
    out = base(sess, team, surface)
    n = sess.lua(FORT_EXTRA.replace("SURF", f'"{surface}"').replace("TEAM", f'"{team}"'))
    return out + f" +{n} gun turrets"


# Per-surface entity census for a team (names -> counts), all owned surfaces.
CENSUS = r"""
local out = {}
for _, name in ipairs(remote.call("mts-v1", "list_team_surfaces", TEAM)) do
    local s = game.surfaces[name]
    local c = {}
    for _, e in pairs(s.find_entities_filtered{force = TEAM}) do c[e.name] = (c[e.name] or 0) + 1 end
    out[name] = c
end
return out
"""


def census(sess, team="team-1"):
    return sess.js(CENSUS.replace("TEAM", f'"{team}"'))
