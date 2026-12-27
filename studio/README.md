# DPQuest Studio

A quest editor for UltimateFIXDP: blocks on a canvas, the links between them, a step's properties, and the running game
beside it. It saves `.dpquest` files (JSON, data only) and sends a quest to the game to run it.

Build, from this folder (the release zip carries the result as `UltimateFix\studio\DPQuestStudio.exe`):

```sh
CARGO_ENCODED_RUSTFLAGS="--remap-path-prefix=$HOME=/build$(printf '\037')--remap-path-prefix=$PWD=/studio" \
  cargo build --release --target x86_64-pc-windows-gnu
```

The two flags keep the folder names of the build machine out of the program: the compiler embeds the path of every source
file in its error locations, the libraries' under the home folder included. (The encoded form is used because a path may
hold a space.) `cargo test` checks the file formats.

The game side is the small HTTP interface of `src/modules/editor_server.cpp` on 127.0.0.1, ports 47800 to 47809; the
program looks for it by itself. A quest from the studio runs in the mod's quest slot 9.

The page "Game" shows the running game's picture (`src/game_view.rs`, `src/view.rs`): hold the right mouse button and fly with
WASD, E and Q; a click chooses a thing of the world (a character, a car, a house, a door, an item) or a place on the floor. The
chosen thing is framed with the shapes the game keeps for it (a character's collision capsule, anything else's visibility box),
can be dragged with the left button over the level it stands on, and has its place and heading as numbers below the picture,
with "Put it back". The places of the chosen quest step are drawn and dragged the same way. What the game does with a move and
what it does not (a building's collision stays, nothing is saved) is in `../docs/technical/06-multiplayer-and-quest-editor.md`.
The picture and the list come through shared memory on this computer (`../src/viewblock.h`); `tests/block.bin` is written by
`build/test_viewblock studio/tests/block.bin write`. Without the game, on a Mac or on Linux: `--view tests/block.bin`.

Steps a quest can hold (`kind`): `talk`, `line`, `reach`, `wait`, and the goals `fish` (`goal_item` 0 any fish, 1 any catch,
117 to 119 that fish), `darts` (points in one game), `have_item`, `have_money`, `drive` and `defeat`. `goal_count` is how many,
`take` 1 takes the item or the money away when the step is done. Any step without a character may have a `limit` in seconds: when
it runs out the quest goes to `next_no`, or fails when that is -1. The goals need UltimateFIXDP newer than 1.0.1; an older one
reads them as a talk.

`scene` plays up to 8 `shots`. A shot takes the camera the game shows at that moment (open the photo mode with F5, put the
camera, press the button), either as that very place or counted from York. Close the photo mode before the quest is run.
