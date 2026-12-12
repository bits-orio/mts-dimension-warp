-- scripts/rest_dock.lua
--
-- Docking on request: a team that wants a rest sends its base to the docking
-- bay without logging off. It is the pause the offline rule makes
-- (scripts/offline_dock.lua): the world is held as it is, the warp timer and
-- the pollution stop, and Resume lands the base back on the same spot. The
-- members stay online and wait in the bay.
--
-- The members vote with the Dock button of the warp panel, by the rule of a
-- manual warp: the host's share of the members online (dw-min-warp-voter).
-- Once the vote stands, the base leaves after the wait a manual warp would
-- take at that moment, so docking is never a quicker way to stop a fight than
-- warping away. A vote lasts until the base docks or warps; only the votes of
-- members who are online count.
--
-- Members on the world are taken along, also from off the platform: the world
-- that waits has its enemies switched off, and nobody is to walk it meanwhile.
--   ctx.rest = { players = {[player_index] = true}, left = seconds until the
--                base docks (while the vote stands) }

dw = dw or {}
dw.rest = {}

local function team_force(force_name)
    local force = game.forces[force_name]
    return force and force.valid and force or nil
end

--- True while this team's base could dock on request: whenever the offline
--- rule could dock it.
function dw.rest.available(force_name, ctx)
    return dw.offline.can_dock(force_name, ctx)
end

--- The votes of the members online, and the votes needed.
function dw.rest.tally(force_name, ctx)
    local votes, force = 0, team_force(force_name)
    local voted = ctx.rest and ctx.rest.players or {}
    for _, player in pairs(force and force.connected_players or {}) do
        if voted[player.index] then votes = votes + 1 end
    end
    return votes, ctx.votes.min_vote
end

function dw.rest.has_voted(player, ctx)
    return ctx.rest ~= nil and ctx.rest.players[player.index] == true
end

--- A member votes to dock. True when the vote is new.
function dw.rest.vote(player, force_name, ctx)
    if not dw.rest.available(force_name, ctx) or dw.rest.has_voted(player, ctx) then return false end
    ctx.rest = ctx.rest or {players = {}}
    ctx.rest.players[player.index] = true
    return true
end

--- Seconds until the base docks, or nil while the vote does not stand.
function dw.rest.countdown(ctx)
    return ctx.rest and ctx.rest.left
end

--- The base has docked or warped: the vote is over.
function dw.rest.clear(ctx)
    ctx.rest = nil
end

-- A member on the world but off the platform is put on it, to travel with it.
local function gather_members(force_name, ctx)
    local surface, force = ctx.warp.current.surface, team_force(force_name)
    local platform = dw.platforms.travel_area(ctx)
    for _, player in pairs(force and force.connected_players or {}) do
        local on_world = player.character and player.physical_surface == surface
        if on_world and not math2d.bounding_box.contains_point(platform, player.physical_position) then
            dw.safe_teleport(player, surface, {0, 0}, true)
        end
    end
end

-- The vote stands: count down the wait of a manual warp, then dock.
local function count_down(force_name, ctx, rest)
    if rest.left then
        rest.left = rest.left - 1
    else
        rest.left = math.max(1, ctx.timer.manual_warp or dw.warp.manual_warp_time(ctx))
        local force = team_force(force_name)
        if force then force.print({"dw-messages.rest-docking", dw.offline.clock(rest.left)}) end
    end
    if rest.left > 0 then return end
    dw.rest.clear(ctx)
    gather_members(force_name, ctx)
    dw.warp.dock_rest(force_name, ctx)
end

-- Once a second per team that has a vote open.
local function rest_tick(force_name, ctx)
    local rest = ctx.rest
    if not rest then return end
    if not dw.rest.available(force_name, ctx) then
        dw.rest.clear(ctx)
    else
        local votes, needed = dw.rest.tally(force_name, ctx)
        if votes >= needed then count_down(force_name, ctx, rest) else rest.left = nil end
    end
    dw.gui.update_manual_warp_button()
end

dw.register_team_tick(60, rest_tick)
