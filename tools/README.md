# Tools

Everything the project uses besides the mod itself: the readers of the game's file formats, the scripts that took the measurements quoted in the technical documents, and the helpers of the build.

**No game data is here.** Every script reads files from your own copy of the game (PC archives, an Xbox 360 dump, a frame capture) and takes their paths as arguments. The format readers need Python 3.8 or newer and nothing else. The three scripts of `capture/` that work on pictures need numpy and Pillow; two build helpers name their own needs below.

The formats were worked out by reading the game's code and checking against its data. Where a field is only a guess, the script's own header says so. A reader that was checked on every file of its kind says that too, with the count.

## Readers of the game's formats

| Script | Format | What it does | Checked on |
|---|---|---|---|
| [dpserial.py](dpserial.py) | `DPSerial.001/.002/.003`, the PC archives; their index is inside `DP.exe` | list, inspect and extract resources (unpacks the `XZP1` wrapper) | the index of 18,340 records |
| [dsb.py](dsb.py) | `*.DSB`, the event scripts (`6BSD`, version 11) | header, events, commands with the known opcode names; search by opcode; compare two builds of a script; also a library that writes scripts | all 617 version 11 scripts are written back byte for byte |
| [dsc.py](dsc.py) with [dsb_ops.json](dsb_ops.json) | the same scripts as readable text | decompiles a script or a whole folder into `.dsc` text, compiles the text back, explains every command; see [docs/technical/12-event-scripts.md](../docs/technical/12-event-scripts.md) | all 617 scripts come back byte for byte |
| [mes.py](mes.py) | `MES_ALL.MES`, the game's text | print records by id, search text | the US file, 17,237 records |
| [prm.py](prm.py) | `*.PRM`, parameter tables (items, cars, timetables, ...) | print a table; the file describes its own fields | all 410 files |
| [xop.py](xop.py) | `*.XOP`, what stands where in an area | records with position, rotation, scale and attributes; the boxes that start script events | all 99 files; attributes only partly understood |
| [screenpea.py](screenpea.py) | `SCREEN.PEA`, the picture table by area, set and hour | bloom, exposure key, soft focus, contrast, chroma, depth of field, colour offset | the PC file and the console's `screen.pkg` (identical) |
| [dpsave.py](dpsave.py) with [dpsave_map.tsv](dpsave_map.tsv) | `dp.sav`, the save file | every mapped field of every record | see [docs/technical/10-save-format.md](../docs/technical/10-save-format.md) |
| [d3d9dis.py](d3d9dis.py) | Direct3D 9 shader bytecode inside `DP.exe` | assembly listing with constant names; lists the variants of a shader table | the composite's table; the same output on the Steam and GOG executables |
| [exemap.py](exemap.py) | `DP.exe` itself (1.01b, Steam): its code and its run-time type tables | a map of the executable written as tables of names, never the code: every function with its size and zone (the game's own code, the compiler's library, exception clean-up), the class it belongs to, the classes with their bases and tables of virtual methods, the singletons' pointers, hints (texts, imported calls, the mod's own places), and a symbol list that Ghidra's `ImportSymbolsScript` reads. `--names` and `--slots` merge names given by reading, `--mask` replaces words, `--cards` writes what a reader needs to name the rest, `--read` writes the functions' code as listings with the names put in. The result and its description: [docs/technical/15-executable-map.md](../docs/technical/15-executable-map.md). Needs the `capstone` module | one run over the Steam executable (about 15 s): 11,742 functions, 9,724 of them the game's; 99.98 % of the code bytes accounted for; 29.9 % of the game's functions tied to a class. With the names in `names.tsv` 72.5 % of them have a name that says what the function is: 16.7 % from the file's tables, the mod's table and this project's notes, 13.6 % from a plain and 42.2 % from a likely reading of the code by a language model (a blind trial on 40 functions with known names: 10 of 10 plain names and 17 of 21 likely ones fitted). All 215 code places of the mod's `sites.h` fall on an instruction of a found function. Of six faults put into the rules on purpose the built-in cross-check noticed two and the mod's own names a third: the inferred classes are leads, not facts. No name was checked by running the game. Not run on the GOG executable |
| [xpc.py](xpc.py) | `*.XPC`, texture packs (`XPC2`) | lists and extracts the DDS textures; `inventory` makes a table of every texture of the game with the hash the mod looks replacements up by; `hash` gives that hash for any file | 3,812 of the 3,819 packs (the other seven are an older `XPC1` kind the script does not read); the hash against textures the game was logged replacing |
| [xmd.py](xmd.py) | `*.XMD`, the 3D models (`XMD3`) | `info`; `obj` and `gltf` export the meshes (glTF with the skeleton and weights); `import` puts the shape of an edited OBJ back into the model; `smooth` makes four (or sixteen) triangles of every one and rounds the shape on a subdivision surface, keeping the original vertices, sharp edges, bones and weights; `check` rebuilds a model and compares the bytes; `validate` applies the rules by which the mod accepts a model. See [docs/technical/14-models.md](../docs/technical/14-models.md) | all 3,026 XMD3 models are rebuilt to the same bytes (7 older `XMD2` files are not read); a figure and a car exported and looked at; an edited figure imported and exported again; `smooth` run over all 3,026 models: 3,010 valid results, 12 turned down for a mesh over 65,534 vertices, 4 without a nearest level. In the game: the hero's model refined by `smooth` at two levels was loaded and drawn (2026-12-27, one screenshot and a log); a model changed through `import` has not run yet |
| [xnv.py](xnv.py) | `*.XNV`, the physics set-up beside a model (bodies, joints and links of coat tails, tie, hair, loose props) | prints the header, the records the game reads and the links in use; `--stats` counts every field over a folder; `set` writes a copy with changed values; `validate` applies the rules by which the mod accepts a file. See [docs/technical/14-models.md, section 12](../docs/technical/14-models.md#12-the-physics-file-xnv) | all 318 files of the game read and pass `validate`; a changed copy read back. **No changed file has run in the game yet** |
| [xly.py](xly.py) | `SMAP*.XLY`, the layouts of the pause map's floor plans, and the tables in `DP.exe` that give a floor its plan | `show`: the parts of a layout and where they lie on the plan; `floors`: every floor with a plan, its layout and its place in the world | the tables: 77 floors, the same from the Steam and the GOG executable; three plans composed and looked at |
| [mes_dump.cpp](mes_dump.cpp) | `MES_ALL.MES` | every record in the form of the mod's text files (uses the mod's own `src/mes.h`) | |

Xbox 360 side (the comparison is [docs/technical/09-xbox-360-comparison.md](../docs/technical/09-xbox-360-comparison.md), section 14):

| Script | Format | What it does | Checked on |
|---|---|---|---|
| [x360pkg.py](x360pkg.py) | the disc's `.pkg` files: rows of ordinary resources | says what a package holds; unpacks `XZP1` blobs; splits `event.pkg` into scripts; compares scripts and blobs with the PC version | `event.pkg` (655 of 656 scripts equal the PC ones), `effect.pkg`, `light.pkg` |
| [xenosdis.py](xenosdis.py) | `compiled.pkg`: the console's shaders as Xenos microcode | lists the 9 sets and 992 shaders with their constant names; disassembles | all 992 shaders decode; the composite's arithmetic was confirmed on a captured frame (`capture/composite_check.py`) |

The usual first steps on PC data:

```
python3 tools/dpserial.py --exe DP.exe --arch <folder with DPSerial.00x> extract-all out --ext DSB
python3 tools/dsb.py dump out/UPDATA/EVENT/COMMON/0_0003.DSB 0 6
python3 tools/dsb.py op out/UPDATA/EVENT 3a
python3 tools/mes.py MES_ALL.MES 0x34A4
python3 tools/prm.py out/UPDATA/PRM/CARSPEC.PRM
```

## Texture packs

[texpack.py](texpack.py) builds a texture pack for the mod out of the game's own textures enlarged by a neural upscaler: it reads the packs with `xpc.py`, enlarges each different texture once, and writes `<hash>.dds` files with all their smaller levels, a `mod.ini` and a list of what it made into a folder that goes into `UltimateFix\mods`. `sheet` makes one before-and-after picture of chosen textures for judging a model by eye. The script's own header says what is done to each texture and why (transparency, tiling, tone, normal maps, the interface).

```
python3 tools/dpserial.py --exe DP.exe --arch <folder with DPSerial.00x> extract-all packs --ext XPC
python3 tools/xpc.py inventory packs textures.tsv
python3 tools/texpack.py sheet --packs packs --model model.onnx --out sheet.png --pick 7efc09de,dee7abaa
python3 tools/texpack.py build --packs packs --model model.onnx --out "HD-Field" --match BG/00/00/FIELD.XPC
```

It needs Pillow 11.2 or newer, numpy and onnxruntime, and a super-resolution model saved as ONNX (four times, input 1x3xHxW in 0..1); none comes with the mod. It was tried with Real-ESRGAN's two published models. Nothing of this has been seen in the game yet: the pictures were judged on the sheets only. A pack made this way consists of the game's pictures, so whether and how to share one is for whoever builds it to decide.

## The remaster: all textures and the characters' models (`remaster.py`, `remaster.bat`)

[remaster.py](remaster.py) does on a Windows PC with an NVIDIA card what `texpack.py` does for one group at a time, for the whole game and without unpacking it: it reads the textures straight from the archives of your own copy (`DP.exe`, `UPDATA\_FLINK\DPSerial.001..003`), enlarges each different texture once with a neural network on the card, and writes the results as mods into `UltimateFix\mods`. It also refines models with `xmd.py smooth` (no network makes models: this is a subdivision surface). [remaster.bat](remaster.bat) starts it with a Python environment of its own beside the script; with no arguments it shows a menu with a table of the parts, what is written already and what is left.

```
remaster.bat                               the menu
remaster.bat status                        the table of the parts only
remaster.bat trial                         the hero's first suit and a few other textures, a before-and-after picture
remaster.bat textures --parts cars         the textures of the parts named
remaster.bat models --parts hero,weapons   the models of the parts named
remaster.bat textures --hours 3            stops by itself after three hours; the same command carries on another day
```

- **Parts.** The work is divided into nine parts, each a mod of its own ("Remaster textures: cars", "Remaster models: cars"), so a part can be made on another day and switched on and off alone. Counted on the game's files with the default profile:

  | Part (`--parts`) | Textures | On the disk | Models |
  |---|---|---|---|
  | `player` (also `hero`) | 83 | 0.71 GB | 68 |
  | `characters` | 491 | 3.38 GB | 246 |
  | `weapons` | 95 | 0.07 GB | 73 |
  | `items` | 795 | 0.87 GB | 583 |
  | `cars` (`OBJECT/03_OCA`) | 215 | 0.36 GB | 63 |
  | `objects` (the folder `OBJECT` but the cars) | 2,888 | 1.26 GB | 850 |
  | `openworld` (the open world's own packs, `BG/00`) | 224 | 0.08 GB | not refined |
  | `places` (every other area, `BG/01` to `BG/99`) | 8,274 | 3.25 GB | not refined |
  | `effects` (only when named) | 108 | 0.02 GB | none |

  A texture that several parts share goes to the first of them in this order. Without `--parts`, `textures` takes every part but the effects and `models` takes the hero, the characters and the weapons.
- **The network** is 4x-PBRify_UpscalerV4 by Kim2091 (DAT2, licence CC0), loaded through spandrel on PyTorch. The tool downloads the `.safetensors` file from the author's release on GitHub and keeps it only when its size and SHA-256 are the ones written in the script; a `.pth` file is refused, since that form can hold code. PyTorch comes from pytorch.org (the CUDA 12.8 build, about 3 GB), the other libraries from PyPI.
- **What is enlarged.** Of the game's 15,775 different textures (3,819 packs) 13,065 are, the effects apart: the hero, the characters, weapons, items and cars four times, the objects and the world two times (`--profile balanced`, about 10.0 GB on the disk) or four times (`--profile max`, about 22.6 GB); no side grows over 4096. Left as the game has them: normal maps (by the name, and a few more by their content: the tool remembers those in `left.json` of its work folder, so a finished part reads as finished), the interface (with every texture it shares with the world), textures with a side that is not a power of two, cube maps, the few uncompressed ones, anything under 32 pixels.
- **Memory.** The game is a 32-bit program that keeps a copy of every texture in its own address space, and a texture four times larger takes sixteen times the memory. That is the reason for the two profiles and for a mod a part: the heaviest can be switched off alone.
- **Models.** The hero's at two levels (16 times the triangles), the others at one (4 times). The default three parts are 387 files, 2.5 million triangles made 20.1 million, 504 MB; the 63 cars are 0.2 million made 0.8 million. The mod takes at most 2048 game files from all mods together, so the tool stops at 1,900 models; all six parts would be 1,883.
- **Speed.** At its start the tool measures the card and picks how many pieces go through the network at a time; the table of parts then shows the time each still needs. The network computes in 32-bit numbers. `--fast` (the menu's line 6) tries two shorter ways on top of that, products in the card's shorter format and then 16-bit numbers, and keeps each only when it is at least 15 % faster and gives the same picture as the exact way on a trial piece (the values differ by under 0.6 of 255 on average and by 6 at the most); what each gave is printed. The times shown are corrected by what the last long run really took: on the card above a run of many small textures took 18 min 54 s against 16 min 21 s foretold from the trial piece alone.
- **A stopped run** (Ctrl+C, `--hours`) is carried on by starting the same command again. Mods written by the first version of the tool (two for textures, one for models) are moved into the mods by part at the next start.

What has run and what has not. Outside the game, on a processor instead of a card: the whole chain on small textures (the files carry the names the mod looks for, read back at the right sizes with all their levels; the same textures through `texpack.py` give the same bytes or differ by a rounding step), stopping and carrying on, the trial's picture, the 387 models of the default parts and the 63 cars (valid by the mod's rules; the hero's eleven are byte for byte the ones a mod already ran in the game with). The pieces a texture is cut into leave no seam: the step across a seam equals the step at the same place of an uncut picture. The division into parts, the time limit, the menu and the move from the first version's mods were run with a stand-in for the network (every texture just made four times larger). **The first run on a card** (2026-12-28, the project owner's PC: an RTX 5070 with 12 GB, Windows, Python 3.14, PyTorch 2.11 for CUDA 12.8): `remaster.bat` made its environment, installed the libraries, downloaded the network and passed the SHA-256 check; the tool picked pieces of 256, two at a time, and measured 0.11 megapixels a second with 2.1 GB of the card's memory in use. The trial's 34 textures took 7 min 42 s against 7 min 43 s foretold, and the table then gave 12 h 03 min for all nine parts in the balanced profile (32 min for the hero, 6 h 34 min for the places). `--fast` on the same card: the products in the card's shorter format gave 1.10 times the speed with the picture off by 1 of 255 at the most, which is under the 15 % asked for, so they were left out; 16-bit numbers gave 1.37 times the speed with the picture off by 0.33 of 255 on average and 5 at the most, and were taken: 0.15 megapixels a second, 1.7 GB of the card's memory. The hero's 83 textures, made the exact way, were then seen drawn in the game, close up, beside the hero's refined model. **Not run:** `--profile max`, the search for the game through Steam's registry (the tool lay in the game's folder), and any part but the hero's in the game: how much of the packs the game's memory holds at once is not known. Of the models only the hero's have been seen in the game.

[tests/test_remaster.py](../tests/test_remaster.py) (`make test-remaster`) checks the rules that need neither the game nor a card.

## Frame captures and measurements (`capture/`)

The console's picture was studied from RenderDoc captures of the Xbox 360 version running in an emulator. The `dump_*_rd.py` scripts run inside RenderDoc (Window, Python Shell, Run Script) and write a folder next to the capture; the others run anywhere on what was written.

| Script | What it does |
|---|---|
| [capture/dump_frame_rd.py](capture/dump_frame_rd.py) | a whole frame: every draw, the shaders, the textures as PNG |
| [capture/dump_post_rd.py](capture/dump_post_rd.py) | the post-processing passes with their constants and textures |
| [capture/dump_consts_rd.py](capture/dump_consts_rd.py), [dump_vsout_rd.py](capture/dump_vsout_rd.py), [dump_water_rd.py](capture/dump_water_rd.py) | constants and vertex outputs of chosen draws (the smoke), the river |
| [capture/rdc_sections.py](capture/rdc_sections.py), [rdc_lz4.c](capture/rdc_lz4.c) | read a `.rdc` without RenderDoc: list its sections, unpack the frame and find a constant buffer by four known floats |
| [capture/composite_check.py](capture/composite_check.py) | the console's composite formula evaluated on a frame's textures against the frame's final picture (the "median of 1.2 levels" of the documents) |
| [capture/blur_fit.py](capture/blur_fit.py) | which filter turns the console's sharp scene into its blurred copy |
| [capture/blur_sim.py](capture/blur_sim.py) | the arithmetic of the mod's ConsoleBlur pass on the console's own frame |

## Build helpers

| Script | What it does |
|---|---|
| [extract_lang.py](extract_lang.py) | collects the interface strings into `UltimateFix/lang/*.json`; `--check` is part of `make test` |
| [check_layout.py](check_layout.py) | every menu row must be placed in `src/ui/menu_layout.h`; part of `make test` |
| [gog_map.py](gog_map.py), [gog_apply.py](gog_apply.py), [gog_common.py](gog_common.py), `gog_map.json` | find every address the mod uses in the GOG executable and build the GOG copy of the code |
| [build_lab_dsb.py](build_lab_dsb.py) | builds the mod's own event script (number 900) into `src/lab_dsb.h`; without arguments it checks that the header is current (part of `make test`) |
| [make_glyph_atlas.py](make_glyph_atlas.py) | the gamepad button atlases from the Kenney Input Prompts pack (needs Pillow) |
| [gen_item_limits.py](gen_item_limits.py) | `src/item_limits.h` from the game's `ITEM.PRM` |
| [emu_resguard.py](emu_resguard.py) | runs the game's resource readers with and without the mod's guard in an x86 emulator (needs Unicorn) |
| [live_buffers_check.py](live_buffers_check.py) | the change of resolution and shadows in a running game, tried with the game's own code on a make-believe video card (needs Unicorn and `make menu-preview`) |
| [laa_patch.cpp](laa_patch.cpp), [ufx_play.cpp](ufx_play.cpp), [netbot.cpp](netbot.cpp), [textfix_check.cpp](textfix_check.cpp) | the large-address patcher, the launcher, a stand-in second player for multiplayer tests, a checker of text fix files |

## Credits

The Xenos microcode encoding in `xenosdis.py` was learnt from the Xenia emulator's description of it (`src/xenia/gpu/ucode.h`, BSD licence); no code of Xenia is included. RenderDoc is by Baldur Karlsson. Everything here is under the project's MIT licence.

## menu_preview/preview.py

Draws the F10 menu without the game: `make menu-preview` builds the mod's DLL with its symbols, the script runs the menu's real
32-bit code in unicorn, answers its Windows calls and paints its drawing calls with Pillow. It needs your own `DP.exe` and a folder
with `UltimateFix/fonts` and `UltimateFix/menu` (from `assets/`).

    python3 tools/menu_preview/preview.py DP.exe GAMEDIR OUTDIR script.txt

A script has one command a line: `lang en`, `back picture.jpg`, `open`, `key E`, `key CTRL F`, `pad RB`, `type ABC`, `mouse X Y`,
`click X Y`, `shot Name`, `text`. `SCALE=1.5` draws at 1920x1080. The before and after view and the game's own data are not there.
