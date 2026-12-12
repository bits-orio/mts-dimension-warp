-- dev/mods/mdw-test/control.lua
--
-- Checks for dev/run-tests.sh. The runner reads these lines from the log:
--   MDW_TEST PASS <name>      MDW_TEST FAIL <name>: <why>      MDW_TEST DONE
--
-- A warp world is made from the map settings of Neo Nauvis, or with Space Age
-- from the settings of the team's own copy of it (mts-neo-nauvis-<slot>). Both
-- must generate as Nauvis does once every mod has had its say. This mod's data
-- stage plays such a mod: it gives Nauvis one more autoplace control in the
-- final fixes. A planet that lacks the control still holds an earlier Nauvis:
-- with Alien Biomes that meant warp worlds with no trees, rocks or ground cover.
--
-- It also runs the mod's in-engine self-tests that need no team: the platform's
-- pollution and the card under the Bonuses window (scripts/selftest.lua, the
-- "mdw-selftest" remote interface), each reported as a check. The other
-- self-tests want a server with a claimed team and are run over RCON.
local MARK = "mdw-test-late-control"
local TEAM_COPY = "^mts%-neo%-nauvis%-%d+$"
local SELFTESTS = {"^pollute", "^bonus"}
local failures = 0

local function check(name, ok, why)
    if ok then
        log("MDW_TEST PASS " .. name)
        return
    end
    failures = failures + 1
    log("MDW_TEST FAIL " .. name .. ": " .. why)
end

local function generates_as_nauvis(planet)
    local controls = planet.prototype.map_gen_settings.autoplace_controls or {}
    return controls[MARK] ~= nil
end

local function check_planets()
    local copies, stale = 0, {}
    for name, planet in pairs(game.planets) do
        if name:match(TEAM_COPY) then
            copies = copies + 1
            if not generates_as_nauvis(planet) then stale[#stale + 1] = name end
        end
    end
    check("nauvis-has-the-late-change", generates_as_nauvis(game.planets["nauvis"]),
        "the test's own final fixes did not reach Nauvis")
    check("neo-nauvis-generates-as-nauvis", generates_as_nauvis(game.planets["neo-nauvis"]),
        "Neo Nauvis misses a change another mod made to Nauvis in its final fixes")
    check("team-copies-generate-as-nauvis", #stale == 0,
        #stale .. " of " .. copies .. " team copies of Neo Nauvis miss it, the first is " .. tostring(stale[1]))
    log("MDW_TEST NOTE " .. copies .. " team copies of Neo Nauvis checked")
end

-- The report has one line per self-test: "[PASS] name   detail".
local function run_selftests()
    if not remote.interfaces["mdw-selftest"] then
        check("selftest-interface", false, "the mdw-selftest remote interface is missing")
        return
    end
    for _, only in ipairs(SELFTESTS) do
        local report = remote.call("mdw-selftest", "run", only)
        for verdict, name, detail in report:gmatch("%[(%u+)%]%s+(%S+)%s*([^\n]*)") do
            check("selftest-" .. name, verdict == "PASS", detail)
        end
    end
end

script.on_event(defines.events.on_tick, function()
    if storage.checked then return end
    storage.checked = true
    check_planets()
    run_selftests()
    log("MDW_TEST DONE")
    pcall(function() script.finish_test(failures == 0) end)
end)
