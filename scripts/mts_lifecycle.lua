-- scripts/mts_lifecycle.lua
--
-- Wires MTS Dimension Warp to the MTS team lifecycle via the mts-v1 remote
-- interface:
--   on_team_created        -> create the team's warp context (the bundle in
--                             storage.teams[force_name]).
--   on_team_surface_created -> adopt the team's FIRST surface as warp #0 and lay
--                             the dimension-space platform onto it (ADR-0004).
--   on_team_clock_started  -> arm the team's warp timer (no warp happens yet --
--                             the warp loop itself is a later slice).
--   on_team_released       -> tear the team's warp context down.
--
-- Subscription pattern (multiplayer-safe): the event ids come from
-- script.generate_event_name() inside MTS, so they are fetched with
-- remote.call("mts-v1","get_event_id",name). That call is illegal only in the
-- control.lua main chunk; it works in on_init, on_configuration_changed and
-- on_load. register() looks the ids up and attaches the handlers in all three,
-- every session, and never caches them: an id cached in storage goes stale when
-- the mod set changes (a Factorio update adds mods too), the server then
-- registers the old numbers and every joining client is refused for a script
-- event mismatch. (A deferred one-shot on_nth_tick would also make the handler
-- sets diverge between a long-running server and a fresh client.)

dw = dw or {}

local mts_lifecycle = {}

-- Warp #0 adoption lays the buildable warp-platform floor via
-- dw.update_warp_platform_size (in the handler below). The warp gate,
-- harvesters, stairs and the platform-growth tech are aux subsystems and are
-- NOT placed in v1; the platform stays at the default first-tier size.

------------------------------------------------------------
--- Handlers
------------------------------------------------------------
-- MTS payloads (verified against MTS remote_api.lua raise_* functions):
--   on_team_created         : { force_name, player_index }
--   on_team_surface_created : { surface_name, force_name }
--   on_team_clock_started   : { force_name, start_tick }
--   on_team_released        : { force_name }

local function on_team_created(event)
    local force_name = event.force_name
    if not force_name then return end
    -- Initialize the per-team bundle. Warp #0 adoption and the timer arm on the
    -- on_team_surface_created / on_team_clock_started events below.
    dw.create_warp_ctx(force_name)

    -- Pre-grant the 'neo-nauvis' technology. Its ONLY research_trigger is
    -- build-entity "warp-gate", which has no recipe/item in MDW (the lab-intro
    -- that placed the gate is disabled), so it is otherwise UN-researchable --
    -- and it gates the entire warp chain (warp-generator-1 and warp-platform-
    -- size-1 both prerequisite it). The team already spawns ON neo-nauvis (warp
    -- #0 adoption), so its unlock-space-location effect is moot. Granting it here
    -- makes warp-generator-1 researchable. Safe against MTS team setup: MTS's
    -- claim_team_slot runs force.reset() BEFORE it raises on_team_created, so
    -- this grant is not wiped. It fires on_research_finished with by_script=true,
    -- which MTS's tech-records + bridge now skip, so it isn't announced.
    local force = game.forces[force_name]
    local neo = force and force.valid and force.technologies["neo-nauvis"]
    if neo and not neo.researched then
        neo.researched = true
        dw.diag("on_team_created: force=%s pre-granted neo-nauvis tech (warp-chain unlock)", force_name)
    end

    dw.diag("on_team_created: force=%s ctx made", force_name)
end

-- Adopt a team's FIRST surface as warp #0. MTS owns surface birth (ADR-0004);
-- this event fires for EVERY surface the team gains, including MDW's own later
-- warp surfaces -- so the guard is: only adopt when the team's warp.current is
-- still empty. Once warp #0 is set, later surface-created events are ignored.
local function on_team_surface_created(event)
    local force_name, surface_name = event.force_name, event.surface_name
    if not force_name or not surface_name then return end
    dw.diag("on_team_surface_created: force=%s surface_name=%s", force_name, tostring(surface_name))
    if not dw.has_warp_ctx(force_name) then return end -- not an MDW-tracked team

    local ctx = dw.warp_ctx(force_name)
    if ctx.warp.current.surface then
        dw.diag("on_team_surface_created: force=%s already adopted warp #0 (current=%s) -- skipping",
            force_name, tostring(ctx.warp.current.name))
        return -- already adopted warp #0
    end

    local surface = game.surfaces[surface_name]
    if not surface or not surface.valid then return end

    -- warp.current shape mirrors generate_surface(): {name, planet, surface,
    -- surface_index}. planet is a STRING name (surface.planet is the LuaPlanet).
    ctx.warp.current = {
        name          = surface.name,
        -- Always a non-nil string: consumers (gui space-location label, seed)
        -- concatenate it. A non-planet home surface defaults to nauvis.
        planet        = surface.planet and surface.planet.name or "nauvis",
        surface       = surface,
        surface_index = surface.index,
    }
    ctx.warp.number = 0
    -- The home shows under its planet's name, as every later warp world does
    -- (generate_surface), not as 'mdw-team-1-w0'. MTS names it when it creates
    -- it; an older MTS leaves that to us.
    dw.name_home_surface(surface, ctx.warp.current.planet)

    dw.diag("on_team_surface_created: force=%s ADOPT warp #0 surface=%s planet=%s platform.warp.size=%s",
        force_name, dw.diag_surface(surface), tostring(ctx.warp.current.planet), tostring(ctx.platform.warp.size))

    -- Skip the disabled single-team lab intro: the team starts ON its dimension
    -- home, not on a nauvis lab that has to explode first.
    ctx.nauvis_lab_exploded = true

    -- Route this surface's engine events back to the owning team in O(1).
    dw.set_surface_owner(surface.index, force_name)

    -- Lay the buildable warp-platform floor -- the SAME tiles a real warp lays
    -- (update_warp_platform_size), NOT "dimension-space" (which is void, nothing
    -- to build on). It force-generates the chunks first so the floor isn't
    -- overwritten by terrain gen. The warp gate + platform-growth tech are still
    -- aux (deferred).
    dw.update_warp_platform_size(force_name, ctx)
    dw.diag("on_team_surface_created: force=%s laid platform floor on %s -- tile(0,0)=%s",
        force_name, dw.diag_surface(surface), surface.get_tile(0, 0).name)

    -- One-time onboarding hint to the owning team only (force.print, so other
    -- teams don't see it). Fires exactly once per team: this whole block runs
    -- only on the warp #0 adoption, guarded above by the empty-warp.current check.
    local force = game.forces[force_name]
    if force and force.valid then
        force.print("Welcome to your warp platform. Build on it -- it travels "
            .. "with you when you warp; anything off it is left behind. "
            .. "Research stabilize-dimensions to win.")
    end
end

-- Seed the team's warp-timer SHAPE when MTS starts its clock, but leave it
-- INACTIVE. Under the restored DW research gate, the timer only goes live when
-- the team researches warp-generator-1 (warp.lua warp_generator_research); until
-- then ctx.timer.active stays false, so there is no warp button and no auto-warp
-- countdown. We still seed warp/manual_warp here so the loop and the gate have
-- correct values to count from the instant it arms.
local function on_team_clock_started(event)
    local force_name = event.force_name
    if not force_name then return end
    if not dw.has_warp_ctx(force_name) then return end

    local ctx = dw.warp_ctx(force_name)
    -- NOTE: ctx.timer.active is intentionally NOT armed here (it defaults false).
    -- Researching warp-generator-1 arms it -- see scripts/warp.lua.
    ctx.timer.warp = ctx.timer.base
    ctx.timer.manual_warp = dw.warp.manual_warp_time(ctx)

    -- The team clock has begun: if the team has not already armed its warp clock
    -- (warp-generator-1), start the long grace so it cannot farm the home planet
    -- forever (lever 2; the warp clock starts by itself when it runs out).
    if not ctx.timer.active then
        ctx.timer.evict = dw.EVICT_GRACE_SECONDS
        -- Said at the start, and again as the end comes near (warp.lua): the
        -- clock that starts by itself must not come as a surprise.
        local force = game.forces[force_name]
        if force and force.valid then
            force.print({"dw-messages.grace-start", dw.offline.clock(ctx.timer.evict), dw.offline.clock(ctx.timer.base)})
        end
    end
    dw.diag("on_team_clock_started: force=%s seeded timer.warp=%ss manual_warp=%ss evict=%ss",
        force_name, tostring(ctx.timer.warp), tostring(ctx.timer.manual_warp), tostring(ctx.timer.evict))
end

local function on_team_released(event)
    local force_name = event.force_name
    if not force_name then return end
    dw.diag("on_team_released: force=%s tearing down warp ctx", force_name)
    -- Explicitly retire the PERMANENT dimension surfaces (factory/mining/power).
    -- Unlike the rolling warp surfaces, their non-variant 'mdw-<force>-<role>'
    -- names are NOT caught by MTS's cleanup_force_surfaces prefix sweep, and the
    -- map_force_to_planets[base] slot can collide with a warp surface on the same
    -- base planet -- so MTS would leak them. Retire here, BEFORE destroy_warp_ctx
    -- drops the handles.
    if dw.has_warp_ctx(force_name) then
        local ctx = dw.warp_ctx(force_name)
        for _, role in ipairs({"factory", "mining", "power"}) do
            local s = ctx.platform[role].surface
            if s and s.valid then
                dw.diag("on_team_released: force=%s retiring %s surface %s", force_name, role, s.name)
                pcall(remote.call, "mts-v1", "retire_team_surface", force_name, s.name)
            end
        end
    end
    -- Drop the bundle and forget the team's surface-index mappings. MTS has
    -- already deleted the rolling warp surfaces themselves.
    dw.destroy_warp_ctx(force_name)
end

------------------------------------------------------------
--- Registration (on_init, on_configuration_changed and on_load)
------------------------------------------------------------
local HANDLERS = {
    on_team_created         = on_team_created,
    on_team_surface_created = on_team_surface_created,
    on_team_clock_started   = on_team_clock_started,
    on_team_released        = on_team_released,
    -- scripts/team_tab.lua loads after this file, so it is looked up when called
    on_team_tab_built       = function(event) dw.team_tab.on_tab_built(event) end,
}

-- Look each id up from MTS and attach its handler, in every session. The ids
-- are the ones MTS generated this session, identical on every peer, so the
-- handler set always matches between a server and a joining client.
function mts_lifecycle.register()
    local iface = remote.interfaces["mts-v1"]
    if not (iface and iface.get_event_id) then return end
    for name, handler in pairs(HANDLERS) do
        local id = remote.call("mts-v1", "get_event_id", name)
        if id then script.on_event(id, handler) end
    end
end

------------------------------------------------------------
--- Setup (on_init / on_configuration_changed)
------------------------------------------------------------
-- Register, then re-assert surface ownership. storage.mts_event_ids is the
-- cache earlier versions kept: dropped, since a cached id goes stale whenever
-- the mod set changes and on_load then registered the old numbers.
function mts_lifecycle.setup()
    storage.mts_event_ids = nil
    mts_lifecycle.register()
    mts_lifecycle.reassert_surface_owners()
end

-- Re-stamp MTS ownership for every surface we still own.
--
-- MTS resolves surface ownership (visibility, spectator, radar, labels, the
-- Teams GUI) from its own registry, which its planet_map.build() rebuilds from
-- scratch on every on_configuration_changed -- historically dropping ownership of
-- our ephemeral mdw-* worlds on each mod update. Our surface_index_to_force map
-- lives in OUR storage and is never touched by MTS, so it is the durable source
-- of truth. We run this from setup() (on_init / on_configuration_changed, after
-- MTS's own build() has run) to re-assert ownership through the public mts-v1
-- create_team_surface API. For a surface that already exists, MTS just re-stamps
-- the owner and returns -- nothing is created -- so this is idempotent and also
-- heals saves orphaned by the historical wipe.
function mts_lifecycle.reassert_surface_owners()
    local iface = remote.interfaces["mts-v1"]
    if not (iface and iface.create_team_surface) then return 0 end
    local owners = storage.surface_index_to_force
    if not owners then return 0 end
    local n = 0
    for index, force_name in pairs(owners) do
        local surface = game.surfaces[index]
        if surface and surface.valid and game.forces[force_name] then
            -- name-only spec: the surface exists, so MTS re-stamps and returns.
            pcall(remote.call, "mts-v1", "create_team_surface", force_name, { name = surface.name })
            n = n + 1
        end
    end
    dw.diag("reassert_surface_owners re-stamped %d surface(s) after config/init", n)
    return n
end
-- Expose for the /mdw-heal console command (manual repair without a config change).
dw.reassert_surface_owners = mts_lifecycle.reassert_surface_owners

return mts_lifecycle
