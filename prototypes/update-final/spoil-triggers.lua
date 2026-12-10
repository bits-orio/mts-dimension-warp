-- An item that spoils into an entity (Space Age's eggs) does so through a
-- trigger. Every entity such a trigger creates is marked here, so that the game
-- raises on_trigger_created_entity for it: scripts/dock_freeze.lua removes a
-- hatchling from a docked base in the tick it appears. Nothing else changes.

-- Trigger fields take either one table or an array of them.
local function each(one_or_list, visit)
    if not one_or_list then return end
    if one_or_list[1] then
        for _, one in pairs(one_or_list) do visit(one) end
    else
        visit(one_or_list)
    end
end

local mark_trigger

local function mark_effect(effect)
    if effect.type == "create-entity" then
        effect.trigger_created_entity = true
        mark_trigger(effect.non_colliding_fail_result)
    elseif effect.type == "nested-result" then
        mark_trigger(effect.action)
    end
end

local function mark_delivery(delivery)
    each(delivery.source_effects, mark_effect)
    each(delivery.target_effects, mark_effect)
end

mark_trigger = function(trigger)
    each(trigger, function(item) each(item.action_delivery, mark_delivery) end)
end

for type_name in pairs(defines.prototypes.item) do
    for _, item in pairs(data.raw[type_name] or {}) do
        if item.spoil_to_trigger_result then mark_trigger(item.spoil_to_trigger_result.trigger) end
    end
end
