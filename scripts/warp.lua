--- warp between surface and timers are managed in this file
------------------------------------------------------------
-- v1 CORE port: the warp loop is now PER-TEAM. Every storage.warp/timer/votes
-- read+write is threaded through ctx (the storage.teams[force_name] bundle from
-- scripts/warp_ctx.lua), and the loop is driven by dw.register_team_tick so it
-- runs once per team each period. game.forces.player becomes game.forces[force_name].
--
-- P4 (aux subsystems) DONE: every aux helper this loop calls (dw.platforms.*,
-- dw.gate.*, dw.update_warp_platform_size, the warp gate + harvesters) is per-team
-- ctx too. No flat-global aux reads remain in the warp loop. The only flat
-- storage still init'd in control.lua's set_globals is dead/legacy state kept so
-- the inherited DW migration scripts (migrations/) don't nil-crash on old saves.
dw.warp = dw.warp or {}

local function calculate_manual_warp_time(ctx)
    local base_time = 10 --seconds
    local max_time = settings.global['dw-manual-warp-max-time'].value * 60
    local warp_zone = math.floor(ctx.warp.number * settings.global['dw-manual-warp-zone-multiplier'].value)

    return math.min(max_time, math.floor(base_time + warp_zone ^ 1.35))
end
dw.warp.manual_warp_time = calculate_manual_warp_time

local function get_allowed_planet(force_name, ctx)
    local force = game.forces[force_name]
    local allowed_planets = {}
    local total = 0
    -- ctx.warp.current.planet is the STRING planet name (always set). The
    -- surface's LuaPlanet (ctx.warp.current.surface.planet) is NIL for our nauvis
    -- warp surfaces -- create_team_surface only associate_surface's NON-nauvis
    -- planets -- so derive the current planet from the name, not surface.planet.
    local current_planet_name = ctx.warp.current.planet
    local current_planet = current_planet_name and game.planets[current_planet_name]
    local current_require_heat = current_planet and current_planet.valid
        and current_planet.prototype.entities_require_heating or false
    dw.diag("get_allowed_planet force=%s current_planet=%s require_heat=%s",
        force_name, tostring(current_planet_name), tostring(current_require_heat))
    for _, planet in pairs(game.planets) do
        -- remove nauvis, dimension surfaces from the list
        if not utils.ignore_planet(planet.name, ctx.victory) then
            if force.is_space_location_unlocked(planet.name) then
                if current_require_heat and planet.name == current_planet_name then
                    goto continue
                end
                table.insert(allowed_planets, planet.name)
                total = total + 1

                ::continue::
            end
        end
    end
    return total, allowed_planets
end


local function select_destination(force_name, ctx)
    -- Test override (set by the /mdw-warp admin command): force a one-shot exact
    -- destination, bypassing the unlocked-planet filter + randomness. Consumed
    -- here so it never leaks into a subsequent real auto-warp.
    if ctx.warp.test_destination then
        local forced = ctx.warp.test_destination
        ctx.warp.test_destination = nil
        dw.diag("select_destination[%s]: TEST override -> %s", force_name, tostring(forced))
        return forced
    end
    local total_dest, destinations = get_allowed_planet(force_name, ctx)
    -- No unlocked planets: warp to nauvis rather than indexing destinations with
    -- math.random(0), whose empty interval errors. A team with nothing unlocked
    -- simply falls back to nauvis.
    if total_dest == 0 then
        dw.diag("select_destination[%s]: no unlocked destinations -> nauvis", force_name)
        return "nauvis"
    end
    if ctx.warp.preferred_destination then
        -- The team's own copy of Nauvis (mts-nauvis-N): the bare base planet is
        -- held by the real nauvis surface, so a world created on it never gets
        -- its planet.
        if utils.base_planet(ctx.warp.preferred_destination) == "nauvis" then
            dw.diag("select_destination[%s]: preferred=%s (nauvis) (allowed=%d)", force_name, ctx.warp.preferred_destination, total_dest)
            return ctx.warp.preferred_destination
        end
        for _, dest in pairs(destinations) do
            if dest == ctx.warp.preferred_destination then
                local chosen = math.random() < 0.7 and dest or destinations[math.random(total_dest)]
                dw.diag("select_destination[%s]: preferred=%s -> %s (allowed=%d)",
                    force_name, ctx.warp.preferred_destination, chosen, total_dest)
                return chosen
            end
        end
    end
    local chosen = destinations[math.random(total_dest)]
    dw.diag("select_destination[%s]: random -> %s (allowed=%d)", force_name, tostring(chosen), total_dest)
    return chosen
end

-- Would a warp fired now leave the team where it is? True for a team standing on
-- Nauvis whose destination can only be Nauvis: it picked its own Nauvis, or has
-- nothing else unlocked (the two fixed answers of select_destination). This asks
-- without using anything up; select_destination spends the test override and a
-- random number.
local function parked_on_nauvis(force_name, ctx)
    if utils.base_planet(ctx.warp.current.planet) ~= "nauvis" then return false end
    if ctx.warp.test_destination then return utils.base_planet(ctx.warp.test_destination) == "nauvis" end
    if utils.base_planet(ctx.warp.preferred_destination or "") == "nauvis" then return true end
    return get_allowed_planet(force_name, ctx) == 0
end
dw.warp.parked_on_nauvis = parked_on_nauvis

local function prepare_warp_to_next_surface(force_name, ctx, target)
    dw.diag("prepare_warp[%s]: ENTER status=%s target=%s from=%s",
        force_name, tostring(ctx.warp.status), tostring(target), dw.diag_surface(ctx.warp.current.surface))
    -- Returns true iff the team actually ADVANCED (surface created + platform
    -- cloned). The dock-resume path (dock_timer) relies on this to know whether
    -- to tear down dock state or stay docked and retry -- so a transient MTS
    -- create failure can never strand a team off its dock with a lost destination.
    if ctx.warp.status ~= defines.warp.awaiting then return false end
    ctx.warp.status = defines.warp.preparing

    -- generate_surface advances ctx to the new surface (or rolls back on a failed
    -- MTS create). Only clone the platform + retire the old surface if it succeeded;
    -- on failure, drop back to awaiting so the team simply retries next expiry.
    if not dw.generate_surface(force_name, ctx, target) then
        dw.diag("prepare_warp[%s]: generate_surface=false -> rollback to awaiting", force_name)
        ctx.warp.status = defines.warp.awaiting
        return false
    end
    dw.diag("prepare_warp[%s]: generate_surface=true -> %s", force_name, dw.diag_surface(ctx.warp.current.surface))

    dw.diag("prepare_warp[%s]: status preparing -> warping", force_name)
    ctx.warp.status = defines.warp.warping
    dw.teleport_platform(force_name, ctx)

    -- Retire the previous surface now that the platform has been cloned onto the
    -- new one. CORE drives this directly (event-driven) rather than relying on a
    -- callback from the excluded aux teleport_platform -- see surface-generation.lua.
    dw.update_surfaces_properties(force_name, ctx)
    dw.diag("prepare_warp[%s]: DONE now on %s (warp_number=%d)",
        force_name, tostring(ctx.warp.current.name), ctx.warp.number)
    return true
end

local function reset_timer_vote(ctx)
    -- reset all timers / globals
    ctx.timer.warp = ctx.timer.base
    ctx.timer.manual_warp = calculate_manual_warp_time(ctx)
    ctx.warp.time = game.tick
    dw.forced_attack.restart(ctx)   -- the forced attacks keep time with the stay on a world

    -- reset warp votes, and a vote to dock: it was about the world just left
    ctx.votes.count = 0
    ctx.votes.players = {}
    dw.rest.clear(ctx)

end

------------------------------------------------------------
--- P2 docking bay (ADR-0006)
------------------------------------------------------------
-- Resume -> forced-warp-out timing. Constants for now (promote to settings if
-- the cadence needs tuning). Power returns instantly on resume; the ~60s window
-- (with an "imminent" ping at ~30s) caps the powered time so the dock is an
-- airlock, not a campsite.
local DOCK_FORCED_WARP_SECONDS = 20   -- resume -> forced warp-out window
local DOCK_IMMINENT_SECONDS    = 6    -- "warp imminent" ping, at this many seconds left

-- Is ANY member of this team online right now? Reads the mts-v1 liveness query,
-- which counts a member who is spectating another team.
local function team_online(force_name)
    local ok, online = pcall(remote.call, 'mts-v1', 'is_team_online', force_name)
    if not ok then return true end                -- fail-safe: API missing -> warp normally
    return online and true or false
end
dw.warp.team_online = team_online

-- The same question when a warp fires. ctx.warp.test_offline is a one-shot
-- override (set by /mdw-offlinewarp) so the depart-to-dock path is exercisable
-- by a single connected admin.
local function team_is_online(force_name, ctx)
    if ctx.warp.test_offline then
        ctx.warp.test_offline = nil               -- one-shot
        return false
    end
    return team_online(force_name)
end

-- A team that picked its own Nauvis as destination while standing on Nauvis
-- does not warp at all.
local function stays_on_nauvis(target, ctx)
    return utils.base_planet(target) == "nauvis" and utils.base_planet(ctx.warp.current.planet) == "nauvis"
end

-- Stow the mobile gate and recall both harvesters before the base leaves its
-- world: they stand on that world, which the warp retires, so anything left
-- deployed would be destroyed and leave ctx.harvesters pointing at dead entities.
-- Every departure runs this: the online warp, the dock departure and the dock's
-- forced warp-out. ctx.warp.current must still be the world being left.
-- Returns where each stood, {gate = position, left = position, right = position},
-- for a departure that comes back (unpack_deployables).
local function pack_deployables(force_name, ctx)
    local stood = {gate = dw.gate.mobile_gate_spot(ctx)}
    if ctx.warpgate.mobile_gate then
        ctx.warpgate.mobile_gate.destroy{raise_destroy=true}
    end
    stood.left = dw.platforms.recall_harvester(force_name, ctx, "left")
    stood.right = dw.platforms.recall_harvester(force_name, ctx, "right")
    return stood
end

-- The base is back on the world it left for a pause: the harvesters and the
-- mobile gate go out again to where they stood. One that cannot stand there
-- now stays home.
local function unpack_deployables(force_name, ctx, stood)
    for _, side in pairs({"left", "right"}) do
        if stood[side] then
            local out = dw.platforms.redeploy_harvester(force_name, ctx, side, stood[side])
            dw.diag("unpack_deployables[%s]: %s harvester back out=%s", force_name, side, tostring(out))
        end
    end
    if stood.gate then
        local out = dw.gate.place_mobile_gate(force_name, ctx, stood.gate)
        dw.diag("unpack_deployables[%s]: mobile gate back out=%s", force_name, tostring(out))
    end
end

-- Park the platform on its on-demand safe dock surface (ADR-0006). Mirrors
-- prepare_warp_to_next_surface, but creates a dock surface and freezes the team
-- via MTS pause. reason is why it docks, for the dock window, and decides what
-- the dock is:
--   "timer" (the warp timer ran out with nobody online) or nil: a warp that
--       waits. The old world is retired and the real destination is DEFERRED
--       (ctx.warp.pending_destination) until the team resumes.
--   "offline" (the team's offline rule) or "rest" (the team's own vote,
--       scripts/rest_dock.lua): a pause. The old world is held
--       (scripts/world_hold.lua) and resuming lands the base back on it.
local PAUSES = {offline = true, rest = true}

-- A player of another team who was watching this base from afar has been
-- carried into the docking bay with it (teleport_platform moves the views
-- along). The bay is dark and still, and looks like being docked oneself:
-- they are told whose dock it is.
local function tell_watchers(force_name, ctx)
    local dock = ctx.warp.current.surface
    local ok, label = pcall(remote.call, 'mts-v1', 'get_team_label', force_name)
    for _, player in pairs(game.connected_players) do
        if player.surface_index == dock.index and dw.effective_force(player) ~= force_name then
            player.print({"dw-messages.watching-a-dock", ok and label or force_name})
        end
    end
end

local function depart_to_dock(force_name, ctx, target, reason)
    dw.diag("depart_to_dock[%s]: ENTER deferred_target=%s from=%s",
        force_name, tostring(target), dw.diag_surface(ctx.warp.current.surface))
    if ctx.warp.status ~= defines.warp.awaiting then return end
    ctx.warp.status = defines.warp.preparing
    ctx.warp.pending_destination = target

    -- Same pre-departure teardown as the online warp (warp_timer): return the
    -- mobile gate and recall any deployed harvesters onto the PERMANENT mining
    -- platform BEFORE we leave. The old warp surface they sit on is about to be
    -- cloned to the dock and then retired -- without this, docking offline would
    -- destroy a deployed harvester and leave ctx.harvesters[side] pointing at dead
    -- entities. ctx.warp.current is still the old world here (generate_dock_surface
    -- advances it below), so recall reads the correct surface.
    local stood = pack_deployables(force_name, ctx)

    if not dw.generate_dock_surface(force_name, ctx) then
        dw.diag("depart_to_dock[%s]: generate_dock_surface=false -> rollback", force_name)
        ctx.warp.status = defines.warp.awaiting
        ctx.warp.pending_destination = nil
        return
    end

    if PAUSES[reason] then dw.world_hold.keep(ctx, stood) end   -- before the clone: nobody is left behind on a held world
    ctx.warp.status = defines.warp.warping
    dw.teleport_platform(force_name, ctx)            -- clone the base: old world -> dock
    dw.update_surfaces_properties(force_name, ctx)   -- retire the old world unless held (resets status to awaiting)
    dw.update_warp_platform_size(force_name, ctx)    -- re-lay platform tiles on the dock

    -- #4: relink the warp-SIDE gate/stair handles invalidated by the dock clone
    -- (new unit_numbers). The 'warp-to-factory' route teleports FROM the top-floor
    -- radio station, which was just cloned -- without this the down-gates are dead
    -- and you can't walk your floors while docked. Every other Arrive path runs
    -- this; depart_to_dock omitted it. Before pause_team, so it acts on a live base.
    dw.platform_force_update_entities(force_name, ctx)
    -- The base stands on the dock and is linked up: hold the world it left.
    -- Before the pause, which would otherwise record the originals removed here.
    dw.world_hold.begin(force_name, ctx)

    ctx.warp.docked = true
    ctx.warp.resume_chosen = false
    ctx.timer.dock = nil
    ctx.warp.status = defines.warp.docked
    remote.call('mts-v1', 'pause_team', force_name)  -- freeze the parked base
    -- The pause cuts power only. Enemies that rode in, fuel burners and the
    -- spoil clock are dock_freeze's.
    local stowaways = dw.dock_freeze.apply(force_name, ctx)
    dw.offline.note_docked(ctx, reason, stowaways)
    tell_watchers(force_name, ctx)

    dw.diag("depart_to_dock[%s]: DOCKED on %s (deferred target=%s reason=%s held=%s) -- team paused, %d enemies left behind",
        force_name, dw.diag_surface(ctx.warp.current.surface), tostring(target), tostring(reason),
        tostring(dw.world_hold.world(ctx) ~= nil), stowaways)
end
dw.warp.depart_to_dock = depart_to_dock

-- The offline rule's departure (scripts/offline_dock.lua): the whole team has
-- been offline long enough, so the base docks now instead of waiting for its
-- warp timer. This is a pause: no destination is picked, because the base
-- comes back to the world it leaves.
function dw.warp.dock_offline(force_name, ctx)
    dw.diag("dock_offline[%s]: team offline -> DEPART TO DOCK, world held", force_name)
    depart_to_dock(force_name, ctx, nil, "offline")
end

-- The team's own request (scripts/rest_dock.lua): the same pause, with its
-- members online and along for the ride.
function dw.warp.dock_rest(force_name, ctx)
    dw.diag("dock_rest[%s]: team voted to dock -> DEPART TO DOCK, world held", force_name)
    depart_to_dock(force_name, ctx, nil, "rest")
end

-- Relink the warp-SIDE stair/gate handles after an Arrive: the platform clone
-- gives those entities new unit_numbers, so the dimension<->surface stairs and
-- the warp gate must be re-found (the dimension side lives on un-cloned surfaces
-- and persists). Shared by the online warp loop and the dock resume warp-out so
-- both preserve aux infrastructure across a jump.
-- The floors are not re-laid here: they are laid when created and when research
-- grows them, and a warp never touches them. Re-laying them on every warp only
-- repaired explosion damage (cosmetic) and wiped any concrete players had laid.
local function post_arrive_reinit(force_name, ctx)
    dw.platform_force_update_entities(force_name, ctx)

    -- generate_surface records whether the new world was tied to a heating
    -- planet; tell the team what freezes there on every such arrival.
    local current = ctx.warp.current
    if current.freezes then
        local base = utils.base_planet(current.planet)
        game.forces[force_name].print({"dw-messages.heating-planet-arrival",
            base, {"space-location-name." .. base}})
    end
end

-- Play a warp cue (alarm / warpdrive) for the WARPING TEAM's members only, never
-- globally -- one team's warp must not blare for every player on the server.
-- Spectator-aware: dw.effective_force resolves a member spectating another team to
-- their real team, so they still hear their own base's cue, and a player spectating
-- THIS team from another force does not.
local function play_team_sound(force_name, sound)
    for _, p in pairs(game.connected_players) do
        if p.valid and dw.effective_force(p) == force_name then
            p.play_sound(sound)
        end
    end
end

-- The grace of a team that has NOT armed its warp clock (never researched
-- warp-generator-1), so that it cannot farm the home planet forever. The team is
-- told as the end comes near. When the grace runs out the warp clock starts by
-- itself, a full interval before its first warp, and warp_timer's active
-- branch owns warping from then on.
local GRACE_WARNINGS = {[300] = true, [60] = true}   -- seconds left

local function count_grace(force_name, ctx)
    local force = game.forces[force_name]
    if ctx.timer.evict > 0 then ctx.timer.evict = ctx.timer.evict - 1 end
    if GRACE_WARNINGS[ctx.timer.evict] and force and force.valid then
        force.print({"dw-messages.grace-ending", dw.offline.clock(ctx.timer.evict), dw.offline.clock(ctx.timer.base)})
    end
    if ctx.timer.evict > 0 then return end
    ctx.timer.active = true
    ctx.timer.evict = nil
    ctx.timer.warp = ctx.timer.base
    ctx.timer.manual_warp = ctx.timer.manual_warp or calculate_manual_warp_time(ctx)
    if force and force.valid then
        force.print({"dw-messages.dimension-destabilized", dw.offline.clock(ctx.timer.base)})
        dw.offline.announce_rule(force, ctx)   -- the clock is armed: the offline rule matters from now on
    end
    dw.gui.update_manual_warp_button()
    dw.diag("warp_timer[%s]: grace over -> warp clock started (%ds to the first warp)", force_name, ctx.timer.base)
end

local function warp_timer(force_name, ctx)
    -- Skip a team MTS has paused: no warp clock, no ticking, no warp.
    if remote.call('mts-v1', 'is_team_paused', force_name) then
        -- Log once when we first hit a skip-worthy state; clear the flag when the team
        -- unpauses (below) so a future pause re-logs. Avoids per-second spam when
        -- warp=0 and the team stays paused indefinitely.
        local skip_ready = ctx.timer.active and ((not ctx.victory and ctx.timer.warp and ctx.timer.warp <= 0)
            or (ctx.timer.manual_warp and ctx.timer.manual_warp <= 0))
        if skip_ready and not ctx.timer.skip_logged then
            ctx.timer.skip_logged = true
            dw.diag("warp_timer[%s]: SKIP warp -- team paused (warp=%s manual=%s votes=%d/%d)",
                force_name, tostring(ctx.timer.warp), tostring(ctx.timer.manual_warp),
                ctx.votes.count, ctx.votes.min_vote)
        end
        return
    end
    ctx.timer.skip_logged = nil  -- team unpaused; re-arm the one-shot log

    -- A docked team is driven by dock_timer, not the normal warp loop -- even
    -- after resume thaws power (unpauses), the dock countdown owns the warp.
    if ctx.warp.docked then return end

    if not ctx.nauvis_lab_exploded then return end

    -- Keep THIS team's manual-warp vote threshold current (#1): a fraction of its
    -- connected members, min 1. The legacy flat storage.votes threshold was never
    -- propagated to ctx.votes.min_vote (it stayed 1), so a multiplayer team could
    -- commit a warp on a single click. Recompute per-team from live membership.
    do
        local f = game.forces[force_name]
        local members = (f and f.valid) and #f.connected_players or 0
        ctx.votes.min_vote = math.max(1, math.ceil(members * settings.global['dw-min-warp-voter'].value))
    end

    if ctx.timer.active then
        if ctx.timer.warp >= 0 then
            ctx.timer.warp = ctx.timer.warp - 1
        end

        if ctx.votes.count >= ctx.votes.min_vote then
            ctx.timer.manual_warp = ctx.timer.manual_warp - 1
        else
            ctx.timer.manual_warp = math.max(10, ctx.timer.manual_warp - 1)
        end

        if (ctx.timer.warp < 60 and ctx.timer.warp > 0) or ctx.timer.manual_warp < 10 then
            if game.tick % (3 * 60) == 0 then
                play_team_sound(force_name, {path = "dw-alarm"})
            end
        end

        if (not ctx.victory and ctx.timer.warp <= 0) or ctx.timer.manual_warp <= 0 then
            local manual = ctx.timer.manual_warp <= 0
            dw.diag("warp_timer[%s]: TRIGGER warp_number=%d warp=%d manual_warp=%d manual=%s votes=%d/%d",
                force_name, ctx.warp.number, ctx.timer.warp, ctx.timer.manual_warp,
                tostring(manual), ctx.votes.count, ctx.votes.min_vote)

            local target = select_destination(force_name, ctx)
            if stays_on_nauvis(target, ctx) then
                dw.diag("warp_timer[%s]: STAY on nauvis (target=nauvis, already on nauvis)", force_name)
                game.forces[force_name].print({"dw-messages.stay-on-nauvis"})
                reset_timer_vote(ctx)
                dw.gui.update_manual_warp_button()
            elseif not team_is_online(force_name, ctx) then
                -- Nobody online: park in the safe dock instead of dropping the
                -- base on a hostile, undefended world (ADR-0006). The real
                -- destination is deferred to ctx.warp.pending_destination.
                dw.diag("warp_timer[%s]: nobody online -> DEPART TO DOCK (deferred=%s)", force_name, tostring(target))
                depart_to_dock(force_name, ctx, target, "timer")
            else
                -- return the warp gate and the harvesters BEFORE prepare_warp
                -- retires the old warp surface they sit on
                pack_deployables(force_name, ctx)

                -- generate new surface and teleport. If no new world was made (MTS
                -- refused the surface), the team has not moved: skip the arrival
                -- steps, keep the timer expired, and the next check tries again.
                if prepare_warp_to_next_surface(force_name, ctx, target) then
                    -- play sound (for the warping team only)
                    play_team_sound(force_name, {path = "dw-warpdrive"})
                    if ctx.warp.message then game.print({ctx.warp.message}) end
                    ctx.warp.message = nil

                    reset_timer_vote(ctx)

                    -- reset evolution based on warp number (per-team surface)
                    dw.set_warp_evolution_factor(force_name, ctx)
                    dw.restart_pollution(ctx)
                    dw.gui.update_manual_warp_button()

                    -- once everything's done, force recreate the tiles in platforms (because some explosions may break some.)
                    dw.update_warp_platform_size(force_name, ctx)
                    post_arrive_reinit(force_name, ctx)
                else
                    dw.diag("warp_timer[%s]: no new world for %s, the team stays and retries", force_name, tostring(target))
                end
            end
        end
    elseif ctx.timer.evict then
        count_grace(force_name, ctx)
    end

    --- each seconds, we update the GUI
    dw.gui.update(force_name)
end
dw.warp.warp_timer = warp_timer

-- Re-freeze a dock whose resume was interrupted by everyone leaving (#3c). Keep
-- the SAME dock surface (re-docking decision): reset the resume choice + countdown,
-- restore the cold stasis look (undoing the wake-from-stasis thaw), and re-pause so
-- the parked base is frozen again. A returning member simply gets the resume prompt
-- once more. pcall-guarded -- a visual or pause hiccup must not strand the loop.
function dw.refreeze_dock(force_name, ctx)
    ctx.warp.resume_chosen = false
    ctx.timer.dock = nil
    dw.cancel_dock_wake(force_name)   -- stop any in-flight wake before re-chilling
    local dock = ctx.warp.current and ctx.warp.current.surface
    pcall(dw.apply_dock_stasis, dock, ctx)
    -- Re-pause now to avoid a powered window with nobody aboard (the
    -- `not resume_chosen` self-heal below also covers this on the next tick).
    local ok, paused = pcall(remote.call, 'mts-v1', 'is_team_paused', force_name)
    if ok and not paused then pcall(remote.call, 'mts-v1', 'pause_team', force_name) end
    dw.dock_freeze.apply(force_name, ctx)
end

-- P2 dock resume countdown. Drives a DOCKED team (warp_timer skips them). Idle
-- until a member chooses resume (ctx.warp.resume_chosen -- set by the GUI button
-- or /mdw-resume); then it thaws power instantly (unpause_team), waits the
-- airlock window (with an "imminent" ping near its end), and moves the base out
-- of the dock: back onto its held world (a dock under the offline rule), or on
-- to ctx.warp.pending_destination (a dock that stands for a warp). Either way
-- the dock is retired.
-- MTS keeps a team frozen until every holder of its pause lets go, so an admin's
-- /mts-pause outlives MDW's resume. A frozen base must never be warped out: MTS's
-- restore data (accumulator charge, pole wires) is keyed by entity and would not
-- follow the clone. Hold the dock until the team thaws; tell the team once.
local function held_by_another_pause(force_name, ctx, force)
    local ok, paused = pcall(remote.call, 'mts-v1', 'is_team_paused', force_name)
    if not (ok and paused) then
        ctx.warp.hold_notified = nil
        return false
    end
    if not ctx.warp.hold_notified and force and force.valid then
        force.print({"dw-messages.dock-held-paused"})
        ctx.warp.hold_notified = true
    end
    return true
end

-- A member has chosen Resume: power returns at once, the team's online members
-- are gathered on the dock, and the countdown out of it starts.
local function begin_resume(force_name, ctx, force)
    remote.call('mts-v1', 'unpause_team', force_name)
    if held_by_another_pause(force_name, ctx, force) then return end
    dw.dock_freeze.lift(force_name, ctx)   -- burners and the spoil clock run again
    local dock = ctx.warp.current and ctx.warp.current.surface
    if dock and dock.valid then
        -- A member who reconnected elsewhere (e.g. the landing pen) would be left
        -- behind when the base leaves. Spectator-aware: a member spectating
        -- another team is on the 'spectator' force; dw.effective_force gives
        -- their real team.
        for _, p in pairs(game.connected_players) do
            if p.valid and dw.effective_force(p) == force_name
                and (not p.character or p.character.surface ~= dock) then
                dw.safe_teleport(p, dock, {0, 0}, true)
            end
        end
        -- Thaw from stasis: dock_wake.lua darkens the cold "frozen" evening sky to
        -- the black default night and fades the cold wash, over the resume window.
        dw.start_dock_wake(force_name, ctx, dock, game.tick)
    else
        dw.diag("dock_timer[%s]: RESUME but dock surface invalid -- no thaw", force_name)
    end
    ctx.timer.dock = DOCK_FORCED_WARP_SECONDS
    if force and force.valid then
        if dw.world_hold.world(ctx) then
            force.print({"dw-messages.dock-resume-landing", DOCK_FORCED_WARP_SECONDS,
                dw.world_hold.name(ctx), dw.offline.clock(ctx.timer.warp or 0)})
        else
            force.print({"dw-messages.dock-resume-print", DOCK_FORCED_WARP_SECONDS})
        end
    end
    dw.diag("dock_timer[%s]: RESUME -> thawed (unpause), countdown=%ds", force_name, DOCK_FORCED_WARP_SECONDS)
end

-- Out of a dock whose world waits (scripts/world_hold.lua): the base lands back
-- on the world it left. Nothing of a warp happens: the warp number, the warp
-- timer, the votes, evolution and the pollution pressure stay as they were.
local function land_on_held_world(force_name, ctx)
    local held, world = ctx.warp.held, dw.world_hold.world(ctx)
    if not world then return false end
    dw.world_hold.finish(force_name, ctx, held)
    ctx.warp.previous = ctx.warp.current   -- the dock: retired once the base is off it
    ctx.warp.current = world
    ctx.warp.held = nil
    ctx.warp.status = defines.warp.warping
    dw.teleport_platform(force_name, ctx, true)
    dw.update_surfaces_properties(force_name, ctx)
    return true
end

-- Out of a dock that stands for a warp: on to the deferred destination, the
-- real Arrive, which advances the warp number. A dock whose held world is gone
-- (it should never be) leaves this way too, to a destination picked now.
local function warp_out_of_dock(force_name, ctx)
    local target = ctx.warp.pending_destination or select_destination(force_name, ctx)
    dw.diag("dock_timer[%s]: FORCED WARP out of dock -> %s", force_name, tostring(target))
    if not prepare_warp_to_next_surface(force_name, ctx, target) then return false end
    reset_timer_vote(ctx)
    dw.set_warp_evolution_factor(force_name, ctx)
    dw.restart_pollution(ctx)
    return true
end

-- The countdown is over: the base leaves the dock, back to its held world or on
-- to the next one. The dock state is kept until the move has CONFIRMED:
-- create_team_surface can fail transiently, and tearing down first would
-- strand the team unpaused on a leaked dock with its destination lost.
local function leave_dock(force_name, ctx, force)
    ctx.warp.status = defines.warp.awaiting   -- prepare_warp runs from this state only
    -- anything deployed on the dock while resuming stands on the surface the
    -- move retires, as on any other departure
    pack_deployables(force_name, ctx)
    local stood = ctx.warp.held and ctx.warp.held.deployed
    local world_name = dw.world_hold.name(ctx)
    local landed = land_on_held_world(force_name, ctx)
    if not landed and not warp_out_of_dock(force_name, ctx) then
        dw.diag("dock_timer[%s]: warp-out FAILED -> stay docked, retry in 5s", force_name)
        ctx.warp.status = defines.warp.docked
        ctx.timer.dock = 5
        return
    end
    -- The dock became 'previous' and was retired.
    ctx.warp.docked = false
    ctx.warp.resume_chosen = false
    ctx.warp.pending_destination = nil
    ctx.warp.dock_surface_name = nil
    ctx.warp.dock_surface_index = nil
    ctx.warp.held = nil
    ctx.timer.dock = nil
    dw.cancel_dock_wake(force_name)   -- dock retired; drop any wake state
    dw.offline.forget(ctx)            -- the "while you were away" record ends with the dock

    play_team_sound(force_name, {path = "dw-warpdrive"})
    dw.gui.update_manual_warp_button()
    -- Same re-init as the online warp: re-tile the platform and relink the
    -- warp-side stairs/gate so aux infra survives the dock exit.
    dw.update_warp_platform_size(force_name, ctx)
    post_arrive_reinit(force_name, ctx)
    -- Last, with the base linked up again. Guarded: the base has landed, and
    -- nothing here may undo that.
    if landed and stood then
        local ok, err = pcall(unpack_deployables, force_name, ctx, stood)
        if not ok then log("leave_dock: putting the deployables back failed for " .. force_name .. ": " .. tostring(err)) end
    end
    if landed and force and force.valid then
        force.print({"dw-messages.dock-landed", world_name, dw.offline.clock(ctx.timer.warp or 0)})
    end
end

local function dock_timer(force_name, ctx)
    if not ctx.warp.docked then return end
    local force = game.forces[force_name]

    -- Not yet resuming: hold the airlock frozen. SELF-HEAL -- if a docked team was
    -- thawed OUT OF BAND (MTS on_configuration_changed auto-resume, an admin
    -- /mts-resume), re-freeze it so a parked base never sits powered-but-warp-
    -- frozen with no clock and no way to leave. The 'docked => paused' invariant
    -- holds without depending on MTS knowing about docking.
    if not ctx.warp.resume_chosen then
        local ok, paused = pcall(remote.call, 'mts-v1', 'is_team_paused', force_name)
        if ok and not paused then
            remote.call('mts-v1', 'pause_team', force_name)
            dw.diag("dock_timer[%s]: re-froze out-of-band-thawed dock", force_name)
        end
        return
    end

    -- Re-dock guard (#3c): resume is in progress but every member has now left
    -- (disconnected, or warped away as a spectator that then left). Re-FREEZE the
    -- SAME dock rather than moving an empty base out or leaving it powered. A
    -- returning member gets the resume prompt again. Spectator-aware: is_team_online
    -- counts a member spectating another team, so this won't fire spuriously.
    local ok_online, online = pcall(remote.call, 'mts-v1', 'is_team_online', force_name)
    if ok_online and not online then
        dw.refreeze_dock(force_name, ctx)
        dw.diag("dock_timer[%s]: members left mid-resume -> re-froze existing dock", force_name)
        return
    end

    -- First tick after resume: thaw (instant power) + arm the countdown.
    if ctx.timer.dock == nil then return begin_resume(force_name, ctx, force) end

    if held_by_another_pause(force_name, ctx, force) then return end
    ctx.timer.dock = ctx.timer.dock - 1
    if ctx.timer.dock == DOCK_IMMINENT_SECONDS and force and force.valid then
        if dw.world_hold.world(ctx) then
            force.print({"dw-messages.dock-landing-imminent", dw.world_hold.name(ctx)})
        else
            force.print({"dw-messages.dock-imminent"})
        end
    end
    if ctx.timer.dock <= 0 then leave_dock(force_name, ctx, force) end
end
dw.warp.dock_timer = dock_timer


local function update_warp_vote_threshold()
    local new_vote_threshold = math.max(1, math.ceil(storage.votes.players_count * settings.global['dw-min-warp-voter'].value))
    --- reset warp votes if the threshold changed
    if storage.votes.min_vote ~= new_vote_threshold then
        storage.votes.min_vote = new_vote_threshold
        storage.votes.count = 0
        storage.votes.players = {}
        dw.gui.update_manual_warp_button()
    end
end

-- Per-team research gate (restores DW's warp-generator progression). DW gated
-- ALL warping behind researching warp-generator-1 (it armed storage.timer.active)
-- and grew the auto-warp interval with warp-generator-2..6. MTS team forces
-- research independently, so resolve event.research.force -> that team's ctx and
-- mutate ONLY ctx.timer.* -- never the flat globals. Until a team researches
-- warp-generator-1 it stays "dark": no warp button, no auto-warp countdown (the
-- warp loop is wrapped in `if ctx.timer.active`), exactly DW's "build the
-- generator first" onboarding.
-- Auto-warp interval (minutes) per warp-generator tech. The full + .5 levels form
-- one mandatory ladder (15..70 in 5-min steps; prereqs enforce the order in the
-- prototypes). The interval is still computed MONOTONICALLY here -- only ever
-- lengthens -- as defence in depth, so an out-of-order force/editor grant can
-- never shorten a team's timer.
local WARP_GENERATOR_MINUTES = {
    ["warp-generator-1"]   = 15,
    ["warp-generator-1-5"] = 20,
    ["warp-generator-2"]   = 25,
    ["warp-generator-2-5"] = 30,
    ["warp-generator-3"]   = 35,
    ["warp-generator-3-5"] = 40,
    ["warp-generator-4"]   = 45,
    ["warp-generator-4-5"] = 50,
    ["warp-generator-5"]   = 55,
    ["warp-generator-5-5"] = 60,
    ["warp-generator-6"]   = 65,
    ["warp-generator-6-5"] = 70,
}
dw.warp.FIRST_GENERATOR_MINUTES = WARP_GENERATOR_MINUTES["warp-generator-1"]

local function warp_generator_research(event)
    local tech = event.research
    local force = tech.force
    -- Only team forces have a warp ctx; ignore player/spectator/enemy/neutral.
    if not force.name:find("^team%-") then return end
    if not dw.has_warp_ctx(force.name) then return end
    local ctx = dw.warp_ctx(force.name)

    if tech.name == "warp-generator-1" then
        -- THE GATE: this team's warp timer comes online. force.print (NOT
        -- game.print) so one team's progress isn't broadcast to every team.
        ctx.timer.active = true
        ctx.timer.evict = nil        -- the real clock supersedes the eviction backstop
        ctx.timer.manual_warp = calculate_manual_warp_time(ctx)
        force.print({"dw-messages.warp-generator-1"})
        dw.diag("warp-generator-1 researched: force=%s -> warp timer ARMED", force.name)
    end

    local mins = WARP_GENERATOR_MINUTES[tech.name]
    if mins then
        local new_base = mins * 60
        -- Monotonic: never shorten the interval, so skipping or out-of-order
        -- research of the optional .5 steps is always safe.
        if not ctx.timer.base or new_base > ctx.timer.base then
            ctx.timer.base = new_base
        end
        -- Load-bearing seed: if warp-generator-1 is researched BEFORE
        -- on_team_clock_started fires (a staged-start team), this is the only
        -- thing making ctx.timer.warp non-nil when active flips true, so
        -- warp_timer's `ctx.timer.warp >= 0` never compares nil.
        if not ctx.timer.warp then
            ctx.timer.warp = ctx.timer.base
        end
        dw.gui.update_manual_warp_button()
        dw.diag("warp-generator %s researched: force=%s -> timer.base=%ds",
            tech.name, force.name, ctx.timer.base)
    end
    if tech.name == "warp-preferred-planet" then
        ctx.gui.planet_selector_enabled = true
    end
end


local function update_warp_vote_join(event)
    storage.votes.players_count = storage.votes.players_count + 1
    update_warp_vote_threshold()
end


local function update_warp_vote_leave(event)
    storage.votes.players_count = storage.votes.players_count - 1
    update_warp_vote_threshold()
end


-- Per-team warp loop: register_team_tick fans this out once per team each
-- second, calling warp_timer(force_name, ctx). Replaces the upstream global
-- on_nth_tick_60 singleton.
dw.register_team_tick(60, warp_timer)
dw.register_team_tick(60, dock_timer)
dw.register_event(defines.events.on_research_finished, warp_generator_research)
dw.register_event(defines.events.on_player_joined_game, update_warp_vote_join)
dw.register_event(defines.events.on_player_left_game, update_warp_vote_leave)
dw.register_event(defines.events.on_player_kicked, update_warp_vote_leave)
