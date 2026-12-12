# MTS Dimension Warp

Per-team Dimension Warp for Multi-Team Support. Every team builds on a platform that warps between dimensions on its own clock, racing to stabilize them.

> **Status:** early development. The per-team foundation is being built on top of Dimension Warp's mechanics.

## Built on Dimension Warp, by Anakhon

MTS Dimension Warp is a fork of **[Dimension Warp](https://mods.factorio.com/mod/dimension-warp), created by Anakhon (Guillaume).**

Everything that makes the warp *feel* the way it does is Anakhon's work, written from scratch: the platform that carries your whole base between worlds, the dimension techs, the harvesters, the art and sound, the relentless pace of Gleba. This fork does exactly one thing on top of that: it makes the experience **per-team**, so it can be played as a fair race on [Multi-Team Support](https://github.com/bits-orio/multi-team-support).

The game underneath this belongs to Anakhon. If you enjoy it, go play the **[original Dimension Warp](https://mods.factorio.com/mod/dimension-warp)**. Its mod page is the source of truth for the full detail of the warp gameplay (compatibilities, Rampant tuning, the dimension techs, planet behaviour), and all of it applies here.

## What this fork changes

Where Dimension Warp runs one shared warp for everyone, MTS Dimension Warp gives **each team its own**:

- **Its own warp world, on its own clock**, so teams warp independently and never in lockstep.
- **Fair by determinism.** Two teams that reach the same planet at the same warp number get the *identical* world, so no team wins or loses on the luck of the draw.
- **A finish line.** Research `stabilize-dimensions` to win. It's a ranked, **non-terminal** race: the first team to finish doesn't end anyone else's game.
- **Offline safety.** When a team's last member logs off, its base leaves for a safe docking bay after the team's manual warp time (at least a minute) and waits there, frozen. Its world waits too, and resuming lands the base back on it as it was left. Any member can instead keep the base on its world until the warp timer runs out (Team Settings, Dimension Warp); it docks then, and is never dropped into a hostile new world undefended.
- **A rest without logging off.** The Dock button in the warp panel sends the base to the same docking bay by team vote, with the members online. Its world waits, and Resume lands the base back on it.

It **requires** Multi-Team Support and integrates with it only through the public `mts-v1` API.

## Requirements

- **[Multi-Team Support](https://github.com/bits-orio/multi-team-support)** is required.
- Works **with or without** Space Age (some flavour, like the frozen docking-bay visual, is Space-Age-only).

## Lineage

This mod stands on a chain of work, with gratitude to every link:

1. **[Warptorio](https://mods.factorio.com/mod/warptorio)** by [Nonoce](https://mods.factorio.com/user/NONOCE), the original warping-platform idea.
2. **[Warptorio2](https://mods.factorio.com/mod/warptorio2)** by [PyroFire](https://mods.factorio.com/user/PyroFire), which expanded and refined it.
3. **[Dimension Warp](https://mods.factorio.com/mod/dimension-warp)** by Anakhon, a from-scratch take for Factorio 2.0 / Space Age and the direct basis for this fork.
4. **MTS Dimension Warp**: this per-team adaptation for Multi-Team Support.

## License

MTS Dimension Warp is licensed under the **MIT License**. See [LICENSE](LICENSE). That covers the code; bundled third-party assets keep their own licenses, listed under Credits.

It is a derivative work of Dimension Warp, which is **BSD 3-Clause** © 2025 Guillaume ("Anakhon"). The original BSD license is retained verbatim in [LICENSE.dimension-warp](LICENSE.dimension-warp), and the provenance is recorded in [NOTICE](NOTICE). The fork was made with Anakhon's knowledge and encouragement. It was raised with them before anything shipped, and welcomed.

## Credits & thanks

The contributions below come from Dimension Warp and remain the work of these people. Their art, code, and sounds live on in this fork.

### People and mods
* [Hurricane046](https://mods.factorio.com/user/Hurricane046) designed the Radio Station.
* [hgschmie](https://mods.factorio.com/user/hgschmie) / [miniloader-redux](https://mods.factorio.com/mod/miniloader-redux) supplied the loader graphics and part of the loader code.
* [wretlaw120](https://mods.factorio.com/user/wretlaw120) / [Beacon Rebalance](https://mods.factorio.com/mod/wret-beacon-rebalance-mod) supplied the beacon graphic used for the factory beacon.
* [Quezler](https://mods.factorio.com/user/Quezler) / [Warptorio2 warp harvester indoor drill placement](https://mods.factorio.com/mod/warptorio2-warp-harvester-indoor-drill-placement) solved placing drills in harvesters when not deployed.
* [Nonoce](https://mods.factorio.com/user/NONOCE) / [Warptorio](https://mods.factorio.com/mod/warptorio), the original mod.
* [PyroFire](https://mods.factorio.com/user/PyroFire) / [Warptorio2](https://mods.factorio.com/mod/warptorio2), which expanded and improved that first version.

### Translations
* Russian: [Shadow_Man](https://mods.factorio.com/user/Shadow_Man)

### Assets
* [01526 swoosh 2.wav by Robinhood76](https://freesound.org/s/92909/). License: Attribution NonCommercial 4.0 (warpdrive sound).
* [Woosh Noise 1.wav by potentjello](https://freesound.org/s/194081/). License: Creative Commons 0 (teleport sound).
* [Space icons created by smalllikeart, Flaticon](https://www.flaticon.com/free-icons/space) for the blackhole icon toggle.
* [Supply icons created by Freepik, Flaticon](https://www.flaticon.com/free-icons/supply) for the supplies icon.
