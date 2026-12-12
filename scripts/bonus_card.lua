-- Bonuses card
------------------------------------------------------------
-- The game's Bonuses window lists only the engine's own modifiers. What this
-- mod's research gives by script (time on each world, platform sizes) has no
-- entry there, so this card hangs under that window and lists it for the
-- player's own team. It is rebuilt when the window opens, and for members who
-- have it open when their team finishes a research.

dw.bonus_card = dw.bonus_card or {}

local CARD = "dw_bonus_card"
local ICON_SIZE = 32
local TIME_ICON = "technology/warp-generator-1"
local PLATFORM_ICON = "technology/warp-platform-size-1"

-- The dimension platforms, in the order the team unlocks them.
local DIMENSIONS = {
    {role = "factory", planet = "produstia"},
    {role = "mining",  planet = "smeltus"},
    {role = "power",   planet = "electria"},
}

local function team_ctx(player)
    local force_name = player.force.name
    if not force_name:find("^team%-") then return nil end
    if not dw.has_warp_ctx(force_name) then return nil end
    return dw.warp_ctx(force_name)
end

-- The time between warps, and how much of it the generator levels after the
-- first added. Nothing before the generator runs, or once the timer is gone.
local function time_lines(ctx)
    local base = ctx.timer.base
    if not ctx.timer.active or not base or base <= 0 then return {} end
    local minutes = base / 60
    local lines = {{"dw-gui.bonus-time", minutes}}
    local researched = minutes - dw.warp.FIRST_GENERATOR_MINUTES
    if researched > 0 then lines[#lines + 1] = {"dw-gui.bonus-time-research", researched} end
    return lines
end

-- Smeltus is a rectangle, the other platforms are squares.
local function extent(size)
    if type(size) == "table" then return size.x, size.y end
    return size, size
end

local function platform_line(name, size)
    local x, y = extent(size)
    return {"dw-gui.bonus-platform", name, x, y}
end

-- The warp platform once research has grown it, and each dimension platform
-- the team has unlocked.
local function platform_lines(ctx)
    local platform = ctx.platform
    local lines = {}
    if platform.warp.size > dw.platform_size.warp[1] then
        lines[#lines + 1] = platform_line({"dw-gui.bonus-warp-platform"}, platform.warp.size)
    end
    for _, dimension in ipairs(DIMENSIONS) do
        local size = platform[dimension.role].size
        if extent(size) > 0 then
            lines[#lines + 1] = platform_line({"space-location-name." .. dimension.planet}, size)
        end
    end
    return lines
end

--- The cards a team's research has earned: a list of {icon, lines}, empty
--- for a team with nothing to show yet.
function dw.bonus_card.cards(ctx)
    local cards = {}
    for _, card in ipairs({
        {icon = TIME_ICON, lines = time_lines(ctx)},
        {icon = PLATFORM_ICON, lines = platform_lines(ctx)},
    }) do
        if #card.lines > 0 then cards[#cards + 1] = card end
    end
    return cards
end

local function add_card(row, card)
    local frame = row.add{type = "frame", style = "bonus_card_frame", direction = "vertical"}
    local icon = frame.add{type = "sprite", sprite = card.icon, resize_to_sprite = false}
    icon.style.size = ICON_SIZE
    icon.style.stretch_image_to_widget_size = true
    local lines = frame.add{type = "flow", name = "lines", direction = "vertical"}
    lines.style.vertical_spacing = 0
    for _, line in ipairs(card.lines) do
        lines.add{type = "label", caption = line}
    end
end

--- Rebuilds the player's card from their team's state; no card for a player
--- without a team, or a team with nothing to show.
function dw.bonus_card.refresh(player)
    local old = player.gui.relative[CARD]
    if old then old.destroy() end
    local ctx = team_ctx(player)
    local cards = ctx and dw.bonus_card.cards(ctx) or {}
    if #cards == 0 then return end
    -- Titled with the mod's name, as its Team Settings tab is.
    local frame = player.gui.relative.add{
        type = "frame", name = CARD, caption = {"dw-team-tab.caption"},
        anchor = {gui = defines.relative_gui_type.bonus_gui, position = defines.relative_gui_position.bottom},
    }
    local inner = frame.add{type = "frame", name = "cards", style = "inside_deep_frame", direction = "horizontal"}
    for _, card in ipairs(cards) do add_card(inner, card) end
end

local function on_gui_opened(event)
    if event.gui_type ~= defines.gui_type.bonus then return end
    dw.bonus_card.refresh(game.get_player(event.player_index))
end

-- Registered after the modules that apply a research, so the card reads the
-- new values.
local function on_research_finished(event)
    for _, player in pairs(event.research.force.connected_players) do
        if player.opened_gui_type == defines.gui_type.bonus then dw.bonus_card.refresh(player) end
    end
end

dw.register_event(defines.events.on_gui_opened, on_gui_opened)
dw.register_event(defines.events.on_research_finished, on_research_finished)
