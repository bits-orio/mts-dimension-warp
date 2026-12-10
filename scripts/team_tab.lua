-- scripts/team_tab.lua
--
-- MDW's tab in MTS's Team Settings panel (mts-v1 register_team_tab). It holds
-- the team's offline rule (scripts/offline_dock.lua). Every member sees the
-- rule and any member changes it: a team whose leader is away for a week must
-- not be stuck with it. The team is told in chat who changed it.
--
-- MTS keeps the registration in its own storage, so setup() runs on on_init and
-- on_configuration_changed only. The on_team_tab_built handler is attached every
-- session by scripts/mts_lifecycle.lua, with the other MTS events.
--
-- storage.dw_team_tabs[player_index] is the tab frame MTS handed that player,
-- kept while it is open, so a change of the rule shows at once for every
-- member who is looking at it.

dw = dw or {}
dw.team_tab = {}

local TAB = "mts-dimension-warp"
local ROOT = "dw_team_tab"
local RULE_PREFIX = "dw_offline_rule_"   -- followed by the rule: dock, stay
local TEXT_WIDTH = 440

local function team_of(player)
    local force_name = player and dw.effective_force(player)
    if force_name and dw.has_warp_ctx(force_name) then return force_name, dw.warp_ctx(force_name) end
end

local function add_text(parent, caption, color)
    local label = parent.add{type = "label", caption = caption}
    label.style.single_line = false
    label.style.maximal_width = TEXT_WIDTH
    if color then label.style.font_color = color end
    return label
end

local function add_rule_choice(parent, rule, ctx)
    local wait = dw.offline.clock(dw.offline.dock_delay(ctx))
    parent.add{type = "radiobutton", name = RULE_PREFIX .. rule, state = dw.offline.rule(ctx) == rule,
        caption = {"dw-team-tab.rule-" .. rule, wait}}
    add_text(parent, {"dw-team-tab.rule-" .. rule .. "-note", wait}, {0.7, 0.7, 0.7}).style.left_padding = 28
end

local function build(player, element)
    element.clear()
    local force_name, ctx = team_of(player)
    if not ctx then return end
    local root = element.add{type = "flow", name = ROOT, direction = "vertical"}
    root.style.vertical_spacing = 6
    root.add{type = "label", caption = {"dw-team-tab.offline-title"}, style = "caption_label"}
    add_text(root, {"dw-team-tab.offline-intro"})
    add_rule_choice(root, "dock", ctx)
    add_rule_choice(root, "stay", ctx)
end

local function refresh_team(force_name)
    for index, element in pairs(storage.dw_team_tabs or {}) do
        local player = game.get_player(index)
        if not (player and element.valid) then
            storage.dw_team_tabs[index] = nil
        elseif dw.effective_force(player) == force_name then
            build(player, element)
        end
    end
end

local function on_rule_picked(event)
    local element = event.element
    if not (element and element.valid and element.name:sub(1, #RULE_PREFIX) == RULE_PREFIX) then return end
    local player = game.get_player(event.player_index)
    local force_name, ctx = team_of(player)
    if not ctx then return end
    local rule = element.name:sub(#RULE_PREFIX + 1)
    if dw.offline.rule(ctx) ~= rule and dw.offline.set_rule(ctx, rule) then
        dw.offline.announce_rule(game.forces[force_name], ctx, player)
        dw.gui.update(force_name)   -- the warp panel's "Offline:" line
    end
    -- Redrawn from the stored rule, so the two buttons never disagree.
    build(player, element.parent.parent)
    refresh_team(force_name)
end

function dw.team_tab.on_tab_built(event)
    if event.tab_name ~= TAB then return end
    local player = game.get_player(event.player_index)
    if not (player and event.element and event.element.valid) then return end
    storage.dw_team_tabs = storage.dw_team_tabs or {}
    storage.dw_team_tabs[player.index] = event.element
    build(player, event.element)
end

function dw.team_tab.setup()
    local iface = remote.interfaces["mts-v1"]
    if not (iface and iface.register_team_tab) then return end
    remote.call("mts-v1", "register_team_tab",
        {name = TAB, caption = {"dw-team-tab.caption"}, order = "m", mod = script.mod_name})
end

dw.register_event("on_init", dw.team_tab.setup)
dw.register_event("on_configuration_changed", dw.team_tab.setup)
dw.register_event(defines.events.on_gui_checked_state_changed, on_rule_picked)
