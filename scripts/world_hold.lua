-- scripts/world_hold.lua
--
-- A base that docks under the offline rule has not warped. The world it left
-- waits for it ("held"), and Resume lands the base back on that world, on the
-- same spot, with the warp timer where it stopped. Docking early is a pause and
-- never a way off a world: a team comes back to the pressure it logged off
-- under. Only a warp ends a world: the warp timer running out, or a manual warp.
--
-- The engine cannot pause one surface, so the world is held by hand:
--   * every enemy, and whatever the team left standing off the platform, is
--     switched off (disabled_by_script) and switched on again on the return;
--   * the pollution cloud is taken off the map and put back as it was;
--   * evolution and the time of day are put back to what they were.
-- A team that has the Platform Radar research keeps a spectate radar on the
-- held world, where the platform's own stood: the world can be watched while it
-- waits, by the other teams' spectators and by a member who looks before
-- pressing Resume.
-- The team's own clocks need no help: the warp timer and the pollution
-- pressure (ctx.pollution) do not run for a docked team. The time spent on the
-- planet (ctx.warp.time) is a tick, so it is moved on by the length of the stay,
-- and the time left to the next forced attack (scripts/enemies.lua) is given
-- back as it was: an attack never comes sooner because of a pause.
--
--   ctx.warp.held = { world = <the ctx.warp.current table of the held world>,
--                     since = tick, name = the name it showed before,
--                     attack_in = ticks that were left to the next forced attack,
--                     pollution = {{x, y, amount}, ...}, evolution = {part = factor},
--                     daytime, freeze_daytime, left_off = {entities},
--                     deployed = where the mobile gate and the harvesters stood,
--                                {gate, left, right = position}: scripts/warp.lua
--                                brings them home for the dock and sends them
--                                back out after the landing }
--
-- None of this may stop a base from docking or from coming back: a failure in
-- here is logged and the move carries on.

dw = dw or {}
dw.world_hold = {}

-- LuaForce get_/set_evolution_factor<part>. The total is last, so that putting
-- the parts back cannot change it.
local EVOLUTION_PARTS = {"_by_time", "_by_pollution", "_by_killing_spawners", ""}

--- The world waiting for a docked team (shaped like ctx.warp.current), or nil.
function dw.world_hold.world(ctx)
    local held = ctx.warp.held
    local world = held and held.world
    if world and world.surface and world.surface.valid then return world end
end

--- Is this surface a world that waits for the team?
function dw.world_hold.is_world(ctx, surface_index)
    local world = dw.world_hold.world(ctx)
    return world ~= nil and world.surface_index == surface_index
end

--- What the held world is called, for the texts about it: its name from before
--- the hold, else its planet's.
function dw.world_hold.name(ctx)
    local held = ctx.warp.held
    local world = held and held.world
    if not world then return "" end
    local planet = game.planets[world.planet]
    return held.name or (planet and planet.prototype.localised_name) or world.name
end

------------------------------------------------------------
--- What is held
------------------------------------------------------------

-- Everything that travelled is a copy on the dock by now. The originals go, or
-- the base would be on the world twice when it lands. Enemies stay: the ones
-- that stood on the platform wait where they stood.
local function clear_footprint(surface, ctx)
    local size = ctx.platform.warp.size
    local area = math2d.bounding_box.create_from_centre({0, 0}, size, size)
    for _, entity in pairs(surface.find_entities_filtered{area = area, force = "enemy", invert = true}) do
        -- a member's body was moved, not copied: one still here was never on the platform
        local body = entity.type == "character" and (entity.player or entity.associated_player)
        if not body then entity.destroy() end
    end
end

local function take_pollution(surface)
    local cells = {}
    for chunk in surface.get_chunks() do
        local x, y = chunk.x * 32 + 16, chunk.y * 32 + 16
        local amount = surface.get_pollution({x, y})
        if amount > 0 then cells[#cells + 1] = {x, y, amount} end
    end
    surface.clear_pollution()
    return cells
end

-- set_pollution leaves the statistics and evolution alone, unlike pollute.
local function put_pollution(surface, cells)
    surface.clear_pollution()
    for _, cell in pairs(cells or {}) do surface.set_pollution({cell[1], cell[2]}, cell[3]) end
end

local function take_evolution(surface)
    local enemy, factors = game.forces.enemy, {}
    for _, part in pairs(EVOLUTION_PARTS) do factors[part] = enemy["get_evolution_factor" .. part](surface) end
    return factors
end

local function put_evolution(surface, factors)
    local enemy = game.forces.enemy
    for _, part in pairs(EVOLUTION_PARTS) do
        if factors and factors[part] then enemy["set_evolution_factor" .. part](factors[part], surface) end
    end
end

local function held_entities(surface, force_name)
    return surface.find_entities_filtered{force = {"enemy", force_name}}
end

-- Enemies, and the team's machines and turrets off the platform: a turret left
-- running would shoot at enemies that cannot move, a burner drill would mine
-- all night. What something else had already switched off is remembered, so
-- that the return does not switch it on.
local function stop_entities(surface, force_name, held)
    held.left_off = {}
    for _, entity in pairs(held_entities(surface, force_name)) do
        if entity.is_updatable and entity.type ~= "character" then
            if entity.disabled_by_script then
                held.left_off[#held.left_off + 1] = entity
            else
                entity.disabled_by_script = true
            end
        end
    end
end

local function start_entities(surface, force_name, held)
    for _, entity in pairs(held_entities(surface, force_name)) do
        if entity.is_updatable and entity.type ~= "character" then entity.disabled_by_script = false end
    end
    for _, entity in pairs(held.left_off or {}) do
        if entity.valid then entity.disabled_by_script = true end
    end
end

-- The platform took its spectate radar along. One in its place keeps the held
-- world in view; it goes again before the platform lands with its own. It is
-- the top floor's kind (the gradual one); a world held since before that kind
-- existed still has the plain one.
local HOLD_RADARS = {"mts-passive-radar-gradual", "mts-passive-radar"}

local function place_radar(force_name, surface)
    if dw.team_has_platform_radar(force_name) then dw.ensure_top_radar(force_name, surface) end
end

local function remove_radar(force_name, surface)
    local names = {}
    for _, name in pairs(HOLD_RADARS) do
        if prototypes.entity[name] then names[#names + 1] = name end
    end
    if not names[1] then return end
    for _, radar in pairs(surface.find_entities_filtered{name = names, force = force_name, position = {0, 0}, radius = 2}) do
        radar.destroy()
    end
end

-- The world shows as on hold in MTS's Teams list and on its label. MTS takes
-- the name through create_team_surface, which only re-stamps a surface that
-- exists; an MTS that does not take names reads surface.localised_name.
local function show_name(force_name, surface, name)
    if not name then return end
    surface.localised_name = name
    pcall(remote.call, "mts-v1", "create_team_surface", force_name, {name = surface.name, localised_name = name})
end

------------------------------------------------------------
--- Begin and end
------------------------------------------------------------

local function guarded(what, force_name, fn, ...)
    local ok, result = pcall(fn, ...)
    if ok then return result end
    log("world hold: " .. what .. " failed for " .. force_name .. ": " .. tostring(result))
end

--- The base is about to dock under the offline rule: the world it is leaving
--- (ctx.warp.previous at this point) is kept instead of retired. deployed is
--- where its mobile gate and harvesters stood on it.
function dw.world_hold.keep(ctx, deployed)
    ctx.warp.held = {world = ctx.warp.previous, since = game.tick, deployed = deployed}
end

--- The platform is on the dock: hold the world as it is now.
function dw.world_hold.begin(force_name, ctx)
    local held, world = ctx.warp.held, dw.world_hold.world(ctx)
    if not world then return end
    local surface = world.surface
    guarded("clearing the platform's place", force_name, clear_footprint, surface, ctx)
    held.pollution = guarded("taking the pollution", force_name, take_pollution, surface)
    held.evolution = guarded("reading evolution", force_name, take_evolution, surface)
    held.daytime, held.freeze_daytime = surface.daytime, surface.freeze_daytime
    surface.freeze_daytime = true
    held.attack_in = dw.forced_attack.ticks_left(ctx)
    guarded("stopping the world", force_name, stop_entities, surface, force_name, held)
    guarded("placing the radar", force_name, place_radar, force_name, surface)   -- after the stop: it stays on
    held.name = surface.localised_name
    guarded("naming the world", force_name, show_name, force_name, surface,
        held.name and {"dw-gui.world-held-name", held.name})
    dw.diag("world_hold.begin[%s]: %s held (%d polluted chunks)", force_name, world.name, #(held.pollution or {}))
end

--- The platform is about to land on its world again: let the world run, as it
--- was. This comes before the landing, while only what was held stands on the
--- world: the base brings its own switched-off entities (the radio console),
--- and those are not this module's to switch on.
function dw.world_hold.finish(force_name, ctx, held)
    local world = held.world
    local surface = world.surface
    if not (surface and surface.valid) then return end
    guarded("putting the pollution back", force_name, put_pollution, surface, held.pollution)
    guarded("putting evolution back", force_name, put_evolution, surface, held.evolution)
    if held.daytime then surface.daytime = held.daytime end
    surface.freeze_daytime = held.freeze_daytime or false
    guarded("starting the world", force_name, start_entities, surface, force_name, held)
    guarded("removing the radar", force_name, remove_radar, force_name, surface)
    guarded("naming the world", force_name, show_name, force_name, surface, held.name)
    ctx.warp.time = ctx.warp.time + (game.tick - held.since)
    if held.attack_in then dw.forced_attack.set_ticks_left(ctx, held.attack_in) end
    dw.diag("world_hold.finish[%s]: %s runs again after %d ticks", force_name, world.name, game.tick - held.since)
end
