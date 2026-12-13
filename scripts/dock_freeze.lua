-- scripts/dock_freeze.lua
--
-- What docking adds to MTS's pause. The pause cuts electric power and nothing
-- else, so three things carried on in a docked base: the biters that rode in on
-- the platform (harmless on the dock, deadly on the next world), machines that
-- burn fuel, and spoilage. With Space Age, eggs hatched on the dock and took
-- apart a base that had no power to defend itself.
--
-- A docked base is meant to wait untouched. So, on docking, this module
--   * removes every enemy from the dock and the floors, and removes any that
--     turn up while the base is frozen,
--   * switches off the team's fuel-burning machines,
--   * stops the spoil clock (scripts/dock_spoilage.lua).
-- All of it ends when a member resumes, before the base warps out.
--
-- "Frozen" (ctx.warp.dock_frozen) is the whole of the rule for enemies: from
-- docking until a member presses Resume. A base on a live world, and a docked
-- base that has been resumed, has its power and its team: enemies there are
-- part of the game and are never touched, also not the ones that ride along
-- on a warp the team makes itself. The rule covers the dock and the floors,
-- where the base is: the world a base docked from under the offline rule is
-- held with its enemies on it (scripts/world_hold.lua), and they wait there.
--
-- None of this may stop a base from docking or resuming: a failure in here is
-- logged and the warp carries on.

dw = dw or {}
dw.dock_freeze = {}

local SWEEP_SECONDS = 5

-- How far from the middle of the dock or of a floor an enemy is looked for.
-- A base stands well inside: the widest floor reaches 76 tiles from its middle
-- and a harvester's zone 130, and around that is void, which nothing walks on.
-- Reading every chunk of a floor (over 2,000, nearly all void) made the sweep
-- of ten docked teams a hitch every second for everybody on the server.
local REACH = 192
local BASE_AREA = {{-REACH, -REACH}, {REACH, REACH}}

-- Fuel burners that are not machines of the base: they move, or MTS's pause
-- already has them.
local NOT_A_BURNER_MACHINE = {
    ["car"] = true, ["locomotive"] = true, ["spider-vehicle"] = true, ["character"] = true,
    ["burner-generator"] = true, ["reactor"] = true,
}

------------------------------------------------------------
--- Enemies
------------------------------------------------------------

--- Removes every enemy standing on the team's dock and floors; returns how many.
local function clear_enemies(ctx)
    local removed = 0
    for _, surface in pairs(dw.team_surfaces(ctx)) do
        for _, enemy in pairs(surface.find_entities_filtered{area = BASE_AREA, force = "enemy"}) do
            enemy.destroy()
            removed = removed + 1
        end
    end
    return removed
end

-- An item that spoils into an enemy (an egg) reports it here in the tick it
-- hatches, because data-final-fixes.lua marks those triggers. On a frozen
-- team's surface the hatchling is gone before it can act.
local function on_trigger_created_entity(event)
    local entity = event.entity
    if not (entity and entity.valid and entity.force.name == "enemy") then return end
    local owner = dw.surface_owner(entity.surface_index)
    local ctx = owner and storage.teams and storage.teams[owner]
    if not (ctx and ctx.warp.dock_frozen) then return end
    -- the world a docked base comes back to keeps its enemies (world_hold.lua)
    if not dw.world_hold.is_world(ctx, entity.surface_index) then entity.destroy() end
end

-- The catch-all for whatever turns hostile without an event of its own. Each
-- frozen team is swept on its own second.
local function sweep(force_name, ctx)
    if ctx.warp.dock_frozen and dw.team_turn(force_name, SWEEP_SECONDS) then clear_enemies(ctx) end
end

------------------------------------------------------------
--- Fuel burners
------------------------------------------------------------

-- The list is on the ctx before the first machine is switched off, so that a
-- failure part of the way through still leaves every one of them on record.
local function freeze_burners(force_name, ctx)
    if ctx.warp.frozen_burners then return end
    local frozen = {}
    ctx.warp.frozen_burners = frozen
    for _, surface in pairs(dw.team_surfaces(ctx)) do
        for _, entity in pairs(surface.find_entities_filtered{force = force_name}) do
            if entity.burner and not NOT_A_BURNER_MACHINE[entity.type]
                and entity.is_updatable and not entity.disabled_by_script then
                entity.disabled_by_script = true
                frozen[#frozen + 1] = entity
            end
        end
    end
end

local function thaw_burners(ctx)
    local frozen = ctx.warp.frozen_burners
    ctx.warp.frozen_burners = nil
    for _, entity in pairs(frozen or {}) do
        if entity.valid then entity.disabled_by_script = false end
    end
end

------------------------------------------------------------
--- Freeze and thaw
------------------------------------------------------------

local function guarded(what, force_name, fn, ...)
    local ok, result = pcall(fn, ...)
    if ok then return result end
    log("dock freeze: " .. what .. " failed for " .. force_name .. ": " .. tostring(result))
end

--- The team has docked, or its interrupted resume was called off: clear the
--- enemies and stop what the pause leaves running. Returns the number of
--- enemies removed. Each step stands alone, and each is skipped on a base it
--- has already frozen, so this is safe to call again.
function dw.dock_freeze.apply(force_name, ctx)
    ctx.warp.dock_frozen = true
    local removed = guarded("clearing enemies", force_name, clear_enemies, ctx) or 0
    guarded("stopping fuel burners", force_name, freeze_burners, force_name, ctx)
    guarded("stopping the spoil clock", force_name, dw.dock_spoilage.freeze, force_name, ctx)
    return removed
end

--- A member resumes: enemies are the team's to fight again, and fuel burners
--- and the spoil clock run. Safe to call on a base that is not frozen.
function dw.dock_freeze.lift(force_name, ctx)
    ctx.warp.dock_frozen = nil
    guarded("starting fuel burners", force_name, thaw_burners, ctx)
    guarded("starting the spoil clock", force_name, dw.dock_spoilage.thaw, force_name, ctx)
end

-- A base that an earlier version docked is frozen the new way on the update.
local function freeze_docked_teams()
    for force_name, ctx in pairs(storage.teams or {}) do
        if ctx.warp and ctx.warp.docked and not ctx.warp.resume_chosen then
            dw.dock_freeze.apply(force_name, ctx)
        end
    end
end

dw.register_team_tick(60, sweep)
dw.register_event(defines.events.on_trigger_created_entity, on_trigger_created_entity)
dw.register_event("on_configuration_changed", freeze_docked_teams)
