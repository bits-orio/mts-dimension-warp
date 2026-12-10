-- scripts/dock_spoilage.lua
--
-- Stops the spoil clock of a docked base. Called by scripts/dock_freeze.lua.
--
-- The engine has no pause for spoiling, and it refuses a spoil tick later than
-- a fresh item's. So a frozen item is kept alive instead: on docking every
-- spoilable stack gets TOP_UP ticks added, and every TOP_UP ticks the time that
-- has passed is added again. A stack is then never closer to spoiling than it
-- was when the base docked. On resume the spare time comes off again and the
-- item carries on from where it stopped. Nothing is stored per item, so stacks
-- can be split, merged and carried about meanwhile.
--
-- A top-up visits the entities that held something spoilable at the last full
-- pass, plus every belt, since belts keep moving without power. The full pass
-- is repeated now and then for what belts and loaders have moved on.
--
-- Limits: an item that was nearly fresh loses up to TOP_UP ticks (it cannot be
-- topped up past fresh), and an item whose whole life is shorter than TOP_UP
-- still spoils.

dw = dw or {}
dw.dock_spoilage = {}

local TOP_UP_SECONDS = 30
local TOP_UP = TOP_UP_SECONDS * 60   -- ticks between top-ups, and the spare time a frozen stack carries
local RESCAN_EVERY = 10     -- a full pass on the first top-up after docking, then on every tenth

local BELT_TYPES = {
    ["transport-belt"] = true, ["underground-belt"] = true, ["splitter"] = true, ["lane-splitter"] = true,
    ["loader"] = true, ["loader-1x1"] = true, ["linked-belt"] = true,
}

-- Both tables are built on first use from the prototypes, which are the same
-- on every machine, so they are not saved.
local spoilable     -- item name -> true
local lives = {}    -- "item/quality" -> ticks a fresh one lasts

local function spoilable_items()
    if not spoilable then
        spoilable = {}
        for name, item in pairs(prototypes.item) do
            if item.get_spoil_ticks() > 0 then spoilable[name] = true end
        end
    end
    return spoilable
end

local function life_of(stack)
    local quality = stack.quality.name
    local key = stack.name .. "/" .. quality
    local ticks = lives[key]
    if not ticks then
        ticks = stack.prototype.get_spoil_ticks(quality)
        lives[key] = ticks
    end
    return ticks
end

--- True when the game has anything that spoils at all.
function dw.dock_spoilage.applies()
    return next(spoilable_items()) ~= nil
end

------------------------------------------------------------
--- One stack, one inventory, one entity
------------------------------------------------------------

-- Moves a stack's spoil tick by `shift` ticks, as far as the engine allows:
-- never past a fresh item's, and never into the past (which would spoil it).
-- Returns true for a stack that spoils.
local function shift_stack(stack, shift)
    if not (stack and stack.valid_for_read and stack.spoil_tick > 0) then return false end
    local now = game.tick
    local tick = math.min(stack.spoil_tick + shift, now + life_of(stack))
    if tick > now then stack.spoil_tick = tick end
    return true
end

-- Most inventories hold nothing that spoils: the contents are asked for once
-- before the slots are walked.
local function shift_inventory(inventory, shift)
    if not inventory or inventory.is_empty() then return false end
    local names = spoilable_items()
    for _, item in pairs(inventory.get_contents()) do
        if names[item.name] then
            for slot = 1, #inventory do shift_stack(inventory[slot], shift) end
            return true
        end
    end
    return false
end

local function shift_belt(entity, shift)
    for index = 1, entity.get_max_transport_line_index() do
        local line = entity.get_transport_line(index)
        if #line > 0 then
            for _, item in pairs(line.get_detailed_contents()) do shift_stack(item.stack, shift) end
        end
    end
end

-- Everywhere an entity can hold an item: its inventories, an inserter's hand,
-- the lanes of a belt, an item lying on the ground. Returns true when the
-- entity is worth visiting again: it holds something spoilable, or is a belt.
local function shift_entity(entity, shift)
    local holds = false
    for index = 1, entity.get_max_inventory_index() do
        if shift_inventory(entity.get_inventory(index), shift) then holds = true end
    end
    local kind = entity.type
    if kind == "inserter" then
        holds = shift_stack(entity.held_stack, shift) or holds
    elseif kind == "item-entity" then
        holds = shift_stack(entity.stack, shift) or holds
    elseif BELT_TYPES[kind] then
        shift_belt(entity, shift)
        holds = true
    end
    return holds
end

------------------------------------------------------------
--- The whole base
------------------------------------------------------------

-- Shifts everything the team owns on its dock and floors, and the items lying
-- on the ground there (they belong to no force). Returns the entities to visit
-- on the passes in between.
local function full_pass(force_name, ctx, shift)
    local holders = {}
    local function visit(entity)
        if shift_entity(entity, shift) then holders[#holders + 1] = entity end
    end
    for _, surface in pairs(dw.team_surfaces(ctx)) do
        for _, entity in pairs(surface.find_entities_filtered{force = force_name}) do visit(entity) end
        for _, entity in pairs(surface.find_entities_filtered{type = "item-entity"}) do visit(entity) end
    end
    return holders
end

local function holders_pass(holders, shift)
    for _, entity in pairs(holders) do
        if entity.valid then shift_entity(entity, shift) end
    end
end

-- The stacks a stowed mobile gate keeps in script inventories.
local function stowed_pass(ctx, shift)
    for _, held in pairs(ctx.warpgate and ctx.warpgate.mobile_chests or {}) do
        if type(held) ~= "table" and held.valid and held.object_name == "LuaInventory" then
            shift_inventory(held, shift)
        end
    end
end

--- The base has docked: every spoilable stack gets its spare time.
function dw.dock_spoilage.freeze(force_name, ctx)
    if ctx.warp.spoil_hold or not dw.dock_spoilage.applies() then return end
    ctx.warp.spoil_hold = {last = game.tick, passes = 0, holders = full_pass(force_name, ctx, TOP_UP)}
    stowed_pass(ctx, TOP_UP)
end

--- A member resumes: the spare time comes off, the clock runs again.
function dw.dock_spoilage.thaw(force_name, ctx)
    local hold = ctx.warp.spoil_hold
    if not hold then return end
    ctx.warp.spoil_hold = nil
    local spare = TOP_UP - (game.tick - hold.last)
    if spare <= 0 then return end
    holders_pass(hold.holders, -spare)
    stowed_pass(ctx, -spare)
end

--- Gives back the time that has passed since the last top-up.
function dw.dock_spoilage.top_up(force_name, ctx)
    local hold = ctx.warp.spoil_hold
    if not hold then return end
    local passed = game.tick - hold.last
    if passed <= 0 then return end
    hold.passes = hold.passes + 1
    if hold.passes % RESCAN_EVERY == 1 then
        hold.holders = full_pass(force_name, ctx, passed)
    else
        holders_pass(hold.holders, passed)
    end
    stowed_pass(ctx, passed)
    hold.last = game.tick
end

-- Each frozen team tops up on its own second of the half minute.
local function top_up_turn(force_name, ctx)
    if ctx.warp.spoil_hold and dw.team_turn(force_name, TOP_UP_SECONDS) then
        dw.dock_spoilage.top_up(force_name, ctx)
    end
end

dw.register_team_tick(60, top_up_turn)
