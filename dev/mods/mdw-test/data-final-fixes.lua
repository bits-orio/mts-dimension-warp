-- dev/mods/mdw-test/data-final-fixes.lua
--
-- Changes how Nauvis generates, in the final fixes and on Nauvis alone: what
-- Alien Biomes does when it swaps the ground tiles and adds its "hot" and
-- "cold" controls. This mod names no MTS or MDW dependency, so these fixes run
-- before MTS copies the planets for its team slots, as Alien Biomes' do.
data.raw.planet.nauvis.map_gen_settings.autoplace_controls["mdw-test-late-control"] = {}
