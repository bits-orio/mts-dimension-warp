-- scripts/offline_dock.lua
--
-- The offline rule: what a team's base does once its last member has logged off.
--   "dock" (the default)  once the whole team has been offline for as long as a
--                         manual warp takes it, and never under a minute, the
--                         base departs to the docking bay and its world is held
--                         (scripts/world_hold.lua). This is a pause, not a warp:
--                         resuming lands the base back on the same world.
--   "stay"                the base stays on its world until the warp timer runs
--                         out, and docks then: that dock stands for the warp,
--                         and resuming goes on to the next world. This was the
--                         only rule before.
-- Any member picks the rule in MTS's Team Settings (scripts/team_tab.lua).
--
-- The wait is the manual warp time so that logging off is never a quicker way
-- out of a fight than warping, and at least a minute so that a dropped
-- connection docks nobody. A team whose warp clock is not armed is left alone:
-- its world is not hostile yet, and it has no warp to compare the wait with.
--
-- The module also keeps the team's "away" record: when the team went offline,
-- what it lost meanwhile, and how its base came to be docked. The dock window
-- and the welcome-back line are built from it.
--   ctx.away = { since = tick, lost = buildings destroyed, left = seconds until
--                the base docks (while counting), docked = tick, reason,
--                stowaways = enemies removed from the dock on docking }
-- and who has been told the rule, and when:
--   ctx.rule_told[player_index] = { rule = that rule, tick = tick }

dw = dw or {}
dw.offline = {}

local RULES = {dock = true, stay = true}
local DEFAULT_RULE = "dock"
local MIN_DOCK_DELAY = 60   -- seconds

function dw.offline.rule(ctx)
    return RULES[ctx.offline_rule] and ctx.offline_rule or DEFAULT_RULE
end

function dw.offline.set_rule(ctx, rule)
    if not RULES[rule] then return false end
    ctx.offline_rule = rule
    return true
end

--- Seconds a team stays fully offline before its base docks.
function dw.offline.dock_delay(ctx)
    return math.max(MIN_DOCK_DELAY, dw.warp.manual_warp_time(ctx))
end

--- Seconds as "M:SS", for a wait or a countdown.
function dw.offline.clock(seconds)
    seconds = math.max(0, math.floor(seconds))
    return string.format("%d:%02d", math.floor(seconds / 60), seconds % 60)
end

--- A span of ticks in words: seconds, minutes, or hours and minutes.
function dw.offline.duration(ticks)
    local seconds = math.max(0, math.floor(ticks / 60))
    if seconds < 60 then return {"dw-gui.duration-s", seconds} end
    local minutes = math.floor(seconds / 60)
    if minutes < 60 then return {"dw-gui.duration-m", minutes} end
    return {"dw-gui.duration-hm", math.floor(minutes / 60), minutes % 60}
end

--- The team's rule in one chat line.
function dw.offline.rule_line(ctx)
    if dw.offline.rule(ctx) == "stay" then return {"dw-messages.offline-rule-stay"} end
    return {"dw-messages.offline-rule-dock", dw.offline.clock(dw.offline.dock_delay(ctx))}
end

--- The rule and where it is changed, for chat.
local function rule_reminder(ctx)
    return {"", dw.offline.rule_line(ctx), " ", {"dw-messages.offline-rule-where"}}
end

--- The same for the dock window, where a surprised member is looking.
local function rule_in_dock_window(ctx)
    local rule = dw.offline.rule(ctx) == "stay" and {"dw-gui.dock-rule-stay"}
        or {"dw-gui.dock-rule-dock", dw.offline.clock(dw.offline.dock_delay(ctx))}
    return {"", rule, " ", {"dw-gui.dock-rule-where"}}
end

------------------------------------------------------------
--- The away record
------------------------------------------------------------

--- The base has just docked: keep why and when for the dock window.
function dw.offline.note_docked(ctx, reason, stowaways)
    local away = ctx.away or {since = game.tick, lost = 0}
    away.docked, away.reason, away.stowaways, away.left = game.tick, reason, stowaways, nil
    ctx.away = away
end

--- The base has left the dock: the record has been read.
function dw.offline.forget(ctx)
    ctx.away = nil
end

local DOCK_REASON_KEYS = {offline = "dw-gui.dock-why-offline", timer = "dw-gui.dock-why-timer", rest = "dw-gui.dock-why-rest"}

-- What the dock is, said first and plainly: a pause on a world that waits, or
-- the stop before the next world.
local function dock_kind(ctx)
    if not dw.world_hold.world(ctx) then return nil end
    return {"dw-gui.dock-held", dw.world_hold.name(ctx), dw.offline.clock(ctx.timer.warp or 0)}
end

-- A team that docked by its own vote was never away: it has no losses to hear
-- of, only the enemies that stood on the platform.
local function dock_losses(ctx, away)
    local text = {""}
    if away.reason ~= "rest" then
        text[#text + 1] = away.lost > 0 and {"dw-gui.dock-lost", away.lost} or {"dw-gui.dock-lost-none"}
    end
    if (away.stowaways or 0) > 0 then
        local held = dw.world_hold.world(ctx) ~= nil
        if #text > 1 then text[#text + 1] = " " end
        text[#text + 1] = {held and "dw-gui.dock-stowaways-held" or "dw-gui.dock-stowaways", away.stowaways}
    end
    return #text > 1 and text or nil
end

--- The dock window's text: how the base came to be here, whether its world
--- waits, what was lost on the way, what to do now, and the rule behind it.
function dw.offline.summary(ctx)
    local away = ctx.away
    local held = dw.world_hold.world(ctx) ~= nil
    if not (away and away.docked) then
        return {"", {"dw-gui.dock-body"}, "\n\n", rule_in_dock_window(ctx)}
    end
    local parts = {
        {DOCK_REASON_KEYS[away.reason] or "dw-gui.dock-why-other",
            dw.offline.duration(game.tick - away.docked), dw.offline.duration(away.docked - away.since)},
        dock_kind(ctx),
        dock_losses(ctx, away),
        {held and "dw-gui.dock-safe-held" or "dw-gui.dock-safe"},
        rule_in_dock_window(ctx),
    }
    local text = {""}
    for index = 1, 5 do   -- parts has a hole when the dock is not a pause
        if parts[index] then
            if #text > 1 then text[#text + 1] = "\n\n" end
            text[#text + 1] = parts[index]
        end
    end
    return text
end

-- What the absence cost, up to the moment the base docked. Only buildings count
-- as a loss: robots and vehicles die in the ordinary run of a base. Every death
-- in the game comes through here, so it stays cheap.
local function count_loss(event)
    local entity = event.entity
    if not (entity and entity.valid) then return end
    local ctx = storage.teams and storage.teams[entity.force.name]
    local away = ctx and ctx.away
    if away and not away.docked and entity.prototype.is_building then away.lost = away.lost + 1 end
end

-- A member is back and the base never docked: say what the absence cost.
local function welcome_back(force_name, ctx)
    local away = ctx.away
    if not away then return end
    away.left = nil
    if ctx.warp.docked then return end   -- the dock window tells it
    ctx.away = nil
    local force = game.forces[force_name]
    if away.lost > 0 and force and force.valid then
        force.print({"dw-messages.away-losses", dw.offline.duration(game.tick - away.since), away.lost})
    end
end

------------------------------------------------------------
--- The countdown to the dock
------------------------------------------------------------

-- A base docks early only from a live world with an armed warp clock. A team
-- an admin has paused is frozen where it stands and must not be cloned, and a
-- team parked on its Nauvis does not warp at all, so it has no dock to go to.
local function can_dock(force_name, ctx)
    local warp = ctx.warp
    local surface = warp.current and warp.current.surface
    return ctx.timer.active and not ctx.victory and not warp.docked
        and warp.status == defines.warp.awaiting and surface and surface.valid
        and not remote.call("mts-v1", "is_team_paused", force_name)
        and not dw.warp.parked_on_nauvis(force_name, ctx)
end
dw.offline.can_dock = can_dock   -- the same holds for a dock the team asks for (scripts/rest_dock.lua)

local function count_down(force_name, ctx, away)
    if dw.offline.rule(ctx) ~= "dock" or not can_dock(force_name, ctx) then
        away.left = nil
        return
    end
    -- The first pass only starts the count, so the wait is the whole delay.
    away.left = away.left and away.left - 1 or dw.offline.dock_delay(ctx)
    if away.left > 0 then return end
    away.left = nil
    dw.warp.dock_offline(force_name, ctx)
end

-- Once a second per team. The wait is a length of time, so it is counted here;
-- the same pass notices the team going offline and coming back, whatever the
-- cause (a disconnect, a kick, a member leaving the team).
local function offline_tick(force_name, ctx)
    if dw.warp.team_online(force_name) then return welcome_back(force_name, ctx) end
    ctx.away = ctx.away or {since = game.tick, lost = 0}
    count_down(force_name, ctx, ctx.away)
end

------------------------------------------------------------
--- Telling the team
------------------------------------------------------------

local function has_armed_clock(ctx)
    return ctx.timer.active and not ctx.victory
end

-- The rule matters from the moment the warp clock is armed, and again once
-- things can spoil: a docked base stops, which a Gleba line has to plan for.
local function unlocks_gleba(technology)
    for _, effect in pairs(technology.prototype.effects) do
        if effect.type == "unlock-space-location" and utils.base_planet(effect.space_location) == "gleba" then
            return true
        end
    end
    return false
end

--- The rule in chat for the whole team, with where to change it; changed_by is
--- the member who has just changed it. The members online have been told now,
--- the others hear it when they next join.
function dw.offline.announce_rule(force, ctx, changed_by)
    if changed_by then
        force.print({"dw-messages.offline-rule-changed", changed_by.name, dw.offline.rule_line(ctx)})
    else
        force.print(rule_reminder(ctx))
    end
    ctx.rule_told = {}
    for _, player in pairs(game.connected_players) do
        if dw.effective_force(player) == force.name then
            ctx.rule_told[player.index] = {rule = dw.offline.rule(ctx), tick = game.tick}
        end
    end
end

local function on_research_finished(event)
    local technology = event.research
    local force = technology.force
    if not dw.has_warp_ctx(force.name) then return end
    local ctx = dw.warp_ctx(force.name)
    if technology.name == "warp-generator-1" then
        dw.offline.announce_rule(force, ctx)
    elseif unlocks_gleba(technology) then
        local key = dw.offline.rule(ctx) == "stay" and "dw-messages.gleba-offline-stay" or "dw-messages.gleba-offline-dock"
        force.print({key, dw.offline.clock(dw.offline.dock_delay(ctx))})
    end
end

-- Is this member the only one of the team online?
local function first_back(player, force_name)
    for _, other in pairs(game.connected_players) do
        if other.index ~= player.index and dw.effective_force(other) == force_name then return false end
    end
    return true
end

-- Each member is told the rule once, and again after it has changed: logging
-- off is when it matters, but a daily reminder is noise. The first one back to
-- a team that was all offline is always told: they are the one who finds what
-- the rule did, and any member can change it.
local function on_player_joined(event)
    local player = game.get_player(event.player_index)
    local force_name = player and dw.effective_force(player)
    if not (force_name and dw.has_warp_ctx(force_name)) then return end
    local ctx = dw.warp_ctx(force_name)
    if not has_armed_clock(ctx) then return end
    local rule = dw.offline.rule(ctx)
    ctx.rule_told = ctx.rule_told or {}
    local told = ctx.rule_told[player.index]
    if told and told.rule == rule and not first_back(player, force_name) then return end
    ctx.rule_told[player.index] = {rule = rule, tick = game.tick}
    player.print(rule_reminder(ctx))
end

dw.register_team_tick(60, offline_tick)
dw.register_event(defines.events.on_entity_died, count_loss)
dw.register_event(defines.events.on_research_finished, on_research_finished)
dw.register_event(defines.events.on_player_joined_game, on_player_joined)
