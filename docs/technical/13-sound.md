# 13. Sound: what plays, and who starts it

Read from `DP.exe` 1.01b and from the game's own tables on 2026-12-27. Nothing here was checked by ear in the running game. The layer below (XACT, X3DAudio, the 128 voices) is in [02](02-engine-analysis.md).

## 1. The tables

One function, `0x46C980`, takes all the sound tables from the archives (`UPDATA/PRM`, readable with `tools/prm.py`) and keeps them in the sound manager `CSound` (`[0x138A6E0]`, getter `0x4183D0`).

| Id | File | Records | CSound | What it holds |
|---|---|---|---|---|
| 3995 | BGM_LIST | 92 | +648C | names of the music: `bgm00`..`bgm41`, `bgm99`, `scnd01`..`scnd37` (sound of the scenes), `prod00`..`prod11` |
| 3A08 | SND_BGM | 92 | +6608 | music number -> name |
| 3A05 | SE_LIST | 1015 | +54AC | names of the effects, 16 bytes each; byte +D is a category: 2 and 6 change how it is played |
| 3A0B | SND_SE | 1031 | +6604 | **effect number** -> name, volume (percent), full-volume distance, how far it then fades (both 0 = 100) |
| 3A09 | SND_ENV | 59 | +660C | what an area sounds like: music, ambience, volume; found by area, kind and room |
| 39C7 | ENV_LIST | 10 | +6600 | the nine ambiences, as effect numbers |
| 3A0A | SND_REV | 226 | +6610 | echo of every room: preset 1..29 and strength |
| 3A0C | SND_TIM | 17 | +6614 | the hours at which a sound placed in an area may play |
| 39F6..39FB | OMVO_* | | +6704.. | voices: person by occasion, up to four variants, one of them at random |
| 3A1A..3A1F | XAM_VO_* | | +671C.. | motion -> occasion: which motion makes who cry out |
| 44B2..44B4 | SND_ADJUST_* | 38, 60, 38 | - | volume corrections of music, films, scenes |

The first letters of an effect's name say what it belongs to: `plse` York, `bgse` ambience, `gmse` and `beep` menus and prompts, `obse` things, `dese` detecting, `npse` residents, `rcse` and `shse` / `shvo` enemies, `bose` bosses, `stse` places in the story, `dgse` the dog, `omvo` short cries.

## 2. The functions

All are thiscall on `CSound`.

| Function | Address | Arguments |
|---|---|---|
| effect without a place | `0x46BB30` | number, flags |
| effect at a place | `0x46BB80` | number, point, flags |
| the same with everything | `0x46AD80` | number, point, volume, pitch, near, far, flags |
| voice by its number (the sound `VO_%05d`, some with several takes `VO_%05d_%d`) | `0x46AEB0`, `0x46BC10` | number, ... |
| number by a name | `0x469A40` | "plse000" |
| music | `0x46DEB0` | 1, number, fade, start, 0, volume |
| the area's own music | `0x46B580` | - (returns its number) |
| the area's music again | `0x46EDF0` | - |
| what is heard of an effect falls silent | `0x46ADF0` | number (-1 = every effect), fade in frames, a mask of voice flags (0 = any voice) |
| effect by a record, the script's way | `0x46AD30` | five arguments (`ret 14h`) |

An effect that is out of reach (farther than near + fade from the camera) is not started at all, and a point that is not a number is refused.

There are 549 calls of the three effect functions in the program. 504 of them give a number that is written in the code, 112 different effects. All the others come from data: motions, placed sounds, scripts.

## 3. Who starts a sound

1. **Motions.** A motion carries events, and `0x461320` walks the (at most two) events of the current frame at `+24Ch` of a character:

   | Kind (+0E) | What happens |
   |---|---|
   | 05, 36 | the effect whose number the event holds (+10), then a visual effect at a bone |
   | 2F | the same, but every other time only |
   | 16, 17, 1A | the visual effect alone |
   | 02, 06..0B, 12 | a fixed effect: 148, 163, 165, 151, 159, 154, 162, 167 |
   | 11, 27 | the weapon in York's hand: sound 5 or 6 of its class (ITEM.PRM +70h, `0x46D020`) |
   | 29 | the voice that belongs to the motion |
   | 31 | one of eight effects from 185 on, by the model and by two flags of the game |

   So steps, blows and rustling are not timed by code: they sit in the motion file, and a new motion brings its own.
2. **Voices of movements** (`0x46D5E0`). The motion is looked up in XAM_VO of that kind of character, which gives the occasion; OMVO gives the variants for that person; one is drawn at random. For the dog the name is made as `dgse%03d`.
3. **Lines of dialogue.** ShowMessage plays the voice with the number of the text; the speaker's mouth follows its loudness.
4. **Placed sounds.** The area's object file has sound points. `0x46CD60` takes them when the area loads: up to 256, each with a radius, a volume, the rooms it is heard in and, if given, hours from and to. `0x46E4D0` starts and stops them by distance.
5. **Music and ambience of an area.** SND_ENV by area and room, looked up again when York changes rooms. At night and in rain another ambience can be taken (`0x46F110`, not fully read).
6. **Scripts.** Bgm (8C) for music, PlaySe (8D) for an effect by its **name**, and the command C4, whose label "PlaySound" misleads: for numbers below 30000 it plays a voice, not an effect. In all 617 scripts 31 different pieces of music are started and PlaySe is used 2537 times. A stopped script music gives the area its own back.
7. **Code**: menus, weapons, cars, doors, bosses.

## 4. Echo

Every room has a preset and a strength in SND_REV, and the game sets them each update (`0x7123B0`, `0x711FF0`). They are read by `0x7120A0`, the mixer of the console version (`CAudio`). The PC version plays through XACT, and no way from that mixer to XACT was found, so the echo is probably never heard on PC. Not proved: it needs a look at the running game.

## 5. Open

- Whether the echo is lost, and whether XACT's own reverb could be fed with the 29 presets.
- What the categories 2 and 6 and the last four bytes of SND_SE mean.
- `0x46F110` and `0x46E310`: the decompiler fails on both; only the beginning of the first was read.
- What each effect sounds like: there are names and numbers, no description. The pane "Sounds" of DPQuest Studio now plays them one by one in the game (section 6); nobody has listened through the list yet.

## 6. What the mod uses (after 1.0.1, test66 and test67)

A quest may start the game's own effects and music, by their numbers only: no file, no path, no name typed by anybody goes to the game. Status: built and checked by tests; **not heard in the game by anybody**.

Read again by disassembly before the calls were written:

| Function | What was confirmed |
|---|---|
| `0x4183D0` | no arguments, returns `[0x138A6E0]` and makes the manager when there is none. The mod does not call it: it reads the pointer and does nothing while it is empty |
| `0x46BB30` | thiscall (number, flags), `ret 8`; numbers above 406h are refused; the record is `[+6604h] + number * 12`; it goes on to `0x46AC40(record, 1.0, 0, 0, flags)`, which reads the SE_LIST record and the cue's handle at `+54B0h + index * 4` **without testing either**. The game's own callers pass flags 0 almost everywhere |
| `0x46BB80` | thiscall (number, point, flags), `ret 0Ch`. Not used |
| `0x46DEB0` | thiscall, six arguments, `ret 18h`: (1, number, fade, start, area flag, volume). It only writes a wish down; the same number again changes nothing; -1 stops. The script command Bgm (handler `0x438AA0`) calls it as `(1, number, 0, 0, 0, 1.0)` |
| `0x46EDF0` | thiscall, no arguments: the game's own "the area's music again". It finds York by the handle at `0x8A9BA4`; behind the wheel it takes the car's radio way (`0x46E9B0`), otherwise `0x46DEB0(1, 0x46B580(), 78h, 0, 1, 1.0)`. The script system calls it when a script's music is over. It expects York to exist |
| `0x469A40` | a name gives the **first** number of SND_SE whose cue has that name. Nine cues are shared by several numbers, and two records of SND_SE have no cue at all |
| script 8D, PlaySe (handler `0x42F530`) | the layout of its data, and the bytes 34 of the game's scripts use for a plain effect without a place (`gmse055`): the mod writes the same bytes with another name |

How the mod uses them (`src/modules/game_sound.cpp`, `src/questsound.h`):

- **A step's effect**: `0x46BB30(number, 0)` on the game's thread when the step begins. Before the call: the number is 0..1030, its cue is 0..1014, the SE_LIST record can be read and the cue's handle is not empty (the two things the game does not test), and the function's first bytes are the expected ones.
- **A shot's effect** in a scene: the scene is a script, so the game's own command PlaySe is written into it, with the name the game's table gives the number. Because of the name it is the first number of that cue that plays, which is the same sound.
- **A step's music**: asked as Bgm does. The game gives an area its own music back after scenes and when the area changes, so in free play the quest's piece is asked again about every 15 updates of the player; the call changes nothing while that piece plays.
- **The end**: when the quest ends, fails or is stopped, `0x46EDF0` is called once, at the next update of the player. Music is not started again when a quest is resumed in the middle: only a step that names a piece starts it.
- **Listening**: the Studio's pane sends `do=sound`, `do=music` or `do=musicback` to the editor interface on this computer; the number is narrowed there and the call is made by the game's thread.

### Stopping an effect (test67)

The first player's report on test66: "the sound works, but it does not stop properly". An effect that never ends by itself (an engine, a siren, a hum) went on for ever, and the Studio had nothing to stop it with.

The game's own way is `0x46ADF0`, thiscall, `(number, fade, mask)`, `ret 0Ch`, read by disassembly:

- the number is narrowed by the function itself (0 to 406h; a negative one means "every effect") and turned into its cue through SND_SE;
- it walks the voices that sound (`0x71FF00`), takes those whose cue is that one (`0x720C10`) and, when the mask is not 0, whose flags meet the mask (`0x720BC0`), and stops each with `0x7201F0(voice, fade)`: with a fade the voice is turned down over that many frames (`0x720080`) and marked with 4000h, with 0 it takes another branch, which was not read further;
- nine places of the game call it. `0x46094A` calls it as `(number, 0, 0)`. The script command PlaySe stops a named effect with the mask 400h, a flag the voices it started carry; `0x46DE8D` stops every effect of a scene with `(-1, 3Ch, 400h)`.

The voices the mod starts with `0x46BB30(number, 0)` carry no such flag, so the mod calls `(number, 6, 0)`. It stops **every** voice of that cue, also one the game itself started with the same sound; for a listening tool and for the end of a quest that is accepted.

Where it is used (`src/modules/game_sound.cpp`):

- **One effect at a time while listening.** The effect the Studio listened to last is remembered. A new `do=sound` stops it first (also when it is the same one again, so a looping sound does not pile up), and `do=soundstop` stops it.
- **The Studio is gone.** The Studio marks its state request (`/api/state?studio=1`, about once a second). When something it put on is still on and no such request came for 6 seconds, the effect is stopped and the area gets its own music back: closing the Studio does not leave a siren in the game.
- **The end of a quest.** The effects its steps started are remembered (`QuestEffects` in `src/questsound.h`, 8 of them; with more the oldest gives its place). The game has no "is this number still heard", so the rule is by time: after the quest ends, fails or is stopped, each effect is stopped once it has sounded for 10 seconds, long enough for a sound that ends by itself. Tested in `tests/test_dpquest.cpp`, the clock's wrap-around included.

Status: built and tested without the game; the function was read, **not yet tried in the game**.

Left alone: effects at a place in the world (`0x46BB80`), volume and pitch, voices, ambience, the echo.
