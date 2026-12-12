--- Manage the pollution and enemies behavior (per-team)
------------------------------------------------------------
-- Each team has its own surfaces and its own warp state machine
-- (storage.teams[force_name], see scripts/warp_ctx.lua). Pollution accrual and
-- forced attacks therefore run once per team against that team's ctx, driven by
-- dw.register_team_tick rather than a single global on_nth_tick handler.

--- A team MTS has paused (an admin pause, or a docked base) has no power to
--- defend itself: no pollution is pushed onto its world and no attack is forced,
--- and the pressure does not build up meanwhile. The warp clock stops the same way.
local function team_paused(force_name)
	local ok, paused = pcall(remote.call, "mts-v1", "is_team_paused", force_name)
	return ok and paused
end

------------------------------------------------------------
--- The platform's own pollution
------------------------------------------------------------
-- A team's pressure (ctx.pollution) starts at 1 on every world and grows with
-- each pulse by 0.75 * pressure ^ 0.25, warptorio's formula. Two things shape
-- what a world gets of it:
--   * a slow start: the growth itself is eased in over the first ten minutes,
--     next to nothing at first and full speed from minute ten on. A team that
--     lands, or has just armed its clock, gets quiet minutes to set up, and the
--     pressure stays about five minutes behind the plain formula for the rest
--     of the stay;
--   * half of the pressure is added as pollution, times the host's setting.
-- At the default setting that is about 25,000 pollution over a 15 minute stay
-- and 5,000 a minute at its end. The plain formula at full strength gave
-- 121,000 and 18,000, which wiped a starter base on its first world.
--
-- ctx.pollution_pulses counts the pulses since the pressure started over. A
-- docked or paused team takes no pulse, so a pause keeps both where they were.
-- A save from before the slow start has no count: it starts at 0, and a world
-- in progress gets the slow start once, from the update on.
local PULSE_TICKS = 180
local SLOW_START_PULSES = 10 * 60 * 60 / PULSE_TICKS   -- ten minutes
local PLATFORM_SHARE = 0.5

--- The share of its full speed the pressure grows at, by pulses since it
--- started over: eased from nothing to all of it (smoothstep).
local function growth_share(pulses)
	local t = math.min(1, pulses / SLOW_START_PULSES)
	return t * t * (3 - 2 * t)
end

--- One pulse of a team's pressure. Returns the pollution it adds to the world.
local function build_pressure(ctx)
	ctx.pollution_pulses = (ctx.pollution_pulses or 0) + 1
	local growth = (ctx.pollution ^ 0.25) * 0.75 * growth_share(ctx.pollution_pulses)
	-- the cap is about two days on one world away
	ctx.pollution = math.min(1000000, ctx.pollution + growth)
	return ctx.pollution * PLATFORM_SHARE * settings.global['dw-helper-pollution-multiplier'].value
end

--- A new world: the pressure starts over, and its slow start with it.
function dw.restart_pollution(ctx)
	ctx.pollution = 1
	ctx.pollution_pulses = 0
end

--- Remove pollution from a team's platform surfaces and add it, with the
--- team's own pressure, to the warp surface (to trigger bases & cie).
local function pollute(force_name, ctx)
	-- Pollution (and the enemy pressure it brings) holds off until the warp clock
	-- is armed (warp-generator-1). Early-game motivation comes from the TECH gate
	-- instead -- logistic-science-pack requires warp-generator-1 -- so the home
	-- planet never turns hostile before a team has established itself.
	if not ctx.timer.active or ctx.victory then return end

	-- No valid current surface (team mid-setup before warp #0 is adopted, or one
	-- whose surface was recycled/torn down -- e.g. after a disband+slot reuse):
	-- there is nothing to clear or pollute, so skip rather than crash on the
	-- ctx.warp.current.surface access below.
	local current = ctx.warp.current and ctx.warp.current.surface
	if not (current and current.valid) then return end

	-- A docked team is paused: its base is powerless and its current surface is
	-- the empty starfield dock. Pollution dumped here has nothing to consume it,
	-- so it just diffuses into virgin chunks and GENERATES them without bound --
	-- the dock chunk/save bloat. Inject nothing while docked, AND clear any cloud
	-- already on the dock so an existing (bloated) save self-heals: with the source
	-- gone, a zeroed dock stops spreading pollution into new chunks. Pollution
	-- pressure resumes naturally on warp-out.
	if ctx.warp.docked then
		local cur = ctx.warp.current and ctx.warp.current.surface
		if cur and cur.valid then cur.clear_pollution() end
		return
	end
	if team_paused(force_name) then return end

	local pollution = 0

	-- get platform pollution and clear it there
	pollution = pollution + (ctx.platform.factory.surface and ctx.platform.factory.surface.get_total_pollution() or 0)
	pollution = pollution + (ctx.platform.mining.surface and ctx.platform.mining.surface.get_total_pollution() or 0)
	pollution = pollution + (ctx.platform.power.surface and ctx.platform.power.surface.get_total_pollution() or 0)

	if ctx.platform.factory.surface then ctx.platform.factory.surface.clear_pollution() end
	if ctx.platform.mining.surface then ctx.platform.mining.surface.clear_pollution() end
	if ctx.platform.power.surface then ctx.platform.power.surface.clear_pollution() end

	pollution = pollution + build_pressure(ctx)
	ctx.warp.current.surface.pollute({-1, 0}, pollution, "radio-station")
end

--- Force enemies in a given radius to attack everything on a team's warp surface.
local function force_enemy_attack(force_name, ctx)
	if dw.rampant.active then return end -- rampant already manages this.
	local force_attack_wave = settings.global['dw-helper-enemy-force-attack'].value
	if not ctx.timer.active then return end
	if ctx.warp.number < force_attack_wave then return end
	if team_paused(force_name) then return end
	local time_passed = (game.tick - ctx.warp.time) / 3600
	if time_passed <= 10 then return end --- at least 10min on planet
	local current = ctx.warp.current and ctx.warp.current.surface
	if not (current and current.valid) then return end
	current.set_multi_command{
		command = {
			type = defines.command.attack_area,
			destination = {0, 0},
			radius = math.floor(ctx.platform.warp.size / 2),
			distraction = defines.distraction.by_enemy
		},
		unit_count = 500,
		unit_search_distance = math.min(5000, 3000 * ((time_passed - 10) / 30))
	}
	ctx.warp.last_forced_attack = game.tick   -- when the last order went out
end

--- Calculate and set the new evolution value when warping depending on warp number,
--- scoped to THIS team's warp surface only (called from warp.lua's
--- prepare_warp_to_next_surface, which passes (force_name, ctx)).
local function set_warp_evolution_factor(force_name, ctx)
	-- ctx.warp.number / 5 only makes sure we have an increase before the exponent starts.
	-- warp 100 = 0.25, 150 = 0.414, 200 = 0.656, 243+ = 1
	local biter_evolution = math.min(100, 1.5 ^ (ctx.warp.number / 25) + ctx.warp.number / 5) / 100

	-- warp 100 = 0.23, 150 = 0.358, 200 = 0.505, 250 = 0.689, 300 = 0.94, 310+ = 1
	local pentapod_evolution = math.min(100, 1.8 ^ (ctx.warp.number / 50) + ctx.warp.number / 5) / 100

	if utils.base_planet(ctx.warp.current.planet) ~= "gleba" then
		game.forces.enemy.set_evolution_factor(biter_evolution, ctx.warp.current.surface)
	else
		game.forces.enemy.set_evolution_factor(pentapod_evolution, ctx.warp.current.surface)
	end
end
dw.set_warp_evolution_factor = set_warp_evolution_factor

------------------------------------------------------------
--- When the forced attacks come
------------------------------------------------------------
-- A forced attack order comes every two minutes of a team's own time on its
-- planet. The first is due on the server's next two-minute mark after the team
-- arrives, as it always was; from then on the team keeps its own beat
-- (ctx.warp.next_forced_attack, the tick the next order is due). A base that
-- waits in the docking bay takes its beat along: scripts/world_hold.lua reads
-- how long was left when the base docked and gives the same time back when it
-- lands. On the server's own beat a team could come back to an order up to two
-- minutes sooner than it had been due.
local ATTACK_PERIOD = 2 * 60 * 60   -- ticks

dw.forced_attack = {}

local function due_tick(ctx)
    if not ctx.warp.next_forced_attack then
        ctx.warp.next_forced_attack = (math.floor(game.tick / ATTACK_PERIOD) + 1) * ATTACK_PERIOD
    end
    return ctx.warp.next_forced_attack
end

--- Ticks until the team's next forced attack order.
function dw.forced_attack.ticks_left(ctx)
    return math.max(0, due_tick(ctx) - game.tick)
end

--- The next order is due this many ticks from now.
function dw.forced_attack.set_ticks_left(ctx, ticks)
    ctx.warp.next_forced_attack = game.tick + ticks
end

--- A new world: the beat starts again from the server's next mark.
function dw.forced_attack.restart(ctx)
    ctx.warp.next_forced_attack = nil
end

-- Once a second per team. A docked base is skipped without its beat moving on.
local function forced_attack_turn(force_name, ctx)
    if ctx.warp.docked or game.tick < due_tick(ctx) then return end
    local next_due = ctx.warp.next_forced_attack + ATTACK_PERIOD
    -- never a burst of orders to catch up on marks that were missed
    ctx.warp.next_forced_attack = next_due > game.tick and next_due or game.tick + ATTACK_PERIOD
    force_enemy_attack(force_name, ctx)
end

-- Exposed for the selftest harness (scripts/selftest.lua).
dw.pollute = pollute

dw.register_team_tick(PULSE_TICKS, pollute)
dw.register_team_tick(60, forced_attack_turn)
