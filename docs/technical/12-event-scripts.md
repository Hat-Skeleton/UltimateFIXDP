# 12. The event scripts: the language, decompiled

Every scene, talk, side mission, destination and trap of the game is a script in a `*.DSB` file. This document describes the language of these scripts completely enough to read any of them as text, to build new ones, and to know what the native code does around them.

**How it was found.** By reading the handlers in `DP.exe` 1.01b and checking each layout against all 617 scripts of the PC version (8,919 events, 203,905 commands). Nothing in this document was measured in a running game unless it says so. "Confirmed" means: read in the code, and the lengths and argument counts agree with every use in the data.

No game script is in this repository. `tools/dsc.py` makes the text from your own copy of the game.

## Contents

1. [The decompiler and compiler](#1-the-decompiler-and-compiler)
2. [How a script runs](#2-how-a-script-runs)
3. [Branches, loops, calls](#3-branches-loops-calls)
4. [Skipping](#4-skipping)
5. [What the native code does around the scripts](#5-what-the-native-code-does-around-the-scripts)
6. [How a talk picks its event](#6-how-a-talk-picks-its-event)
7. [Side missions](#7-side-missions)
8. [Residents and other people](#8-residents-and-other-people)
9. [What is free for new quests](#9-what-is-free-for-new-quests)
10. [What the mod uses of this](#10-what-the-mod-uses-of-this)
11. [All commands](#11-all-commands)
12. [The sub-commands of 8F](#12-the-sub-commands-of-8f)
13. [Open questions](#13-open-questions)
14. [A cross-check of all scripts, and the slips it found](#14-a-cross-check-of-all-scripts-and-the-slips-it-found)

## 1. The decompiler and compiler

```
python3 tools/dsc.py d EVENT out --mes MES_ALL.MES    all scripts as text, with the English lines as comments
python3 tools/dsc.py c 0_0103.dsc 0_0103.DSB          one text back into a script
python3 tools/dsc.py check EVENT                      decompile, compile, compare byte by byte
python3 tools/dsc.py ops WaitFor                      what a command does
```

`check` gives back all 617 files byte for byte, and no command is left as raw bytes. The table of commands is `tools/dsb_ops.json`.

The container is described in [02, section 8](02-engine-analysis.md#8-events-and-scripts). One correction to what that document used to say: byte `+5` of a command's header is the **number of arguments** (constant for each command; every float counts as one, an event reference of four u16 as one), not an editor's group.

Actor ids: `7F01`..`7F31` the residents (`7F00 + id`), `7F64` the player, `7F65` the actor of this process, `7F68` the car, `7F7F` the partner, `FFFF` nobody. `7D00 + id` is a copy of a resident made by a fork (section 8).

Units: 10 units are 1 metre, angles are radians, times are frames of 1/60 s.

## 2. How a script runs

- A started event is a **process** (at most 32). It has one main thread and any number of forks (80 threads in the whole game).
- `Fork(actor) { ... }` runs a block as that actor's own thread, `ForkBlock { ... }` one without an actor (cameras). The main thread goes on at once; `WaitFor(all)` waits for the blocks.
- A second `Fork` for an actor that still has one runs the old block to its end first.
- **Variables:** 199 saved i32 (0..198). `FFFF` is the process's own result slot, written by a choice, an item count and most queries of command 8F; `FFFE`..`FFFC` are three more locals. Locals are shared by the event, everything it calls and its forks.
- **Flags:** 6,190 saved bits in 101 named groups (`PROJECT.DPB`). A script stores the sum "first flag of the group + number"; native code uses the pair.
- **The condition register** belongs to a thread. The test commands set it; `Call`, `Exit` and `JumpToLabel` read it: 0 always, 1 if true, 2 if false. A called event cannot change its caller's register.
- A number of frames of the form `1000000 + min*1000 + max` means a random number. No script of the game uses it.

## 3. Branches, loops, calls

There is no "else" and no jump forward. Each branch is an event of its own:

```
TestFlag(flag: ...);
Call(when: ifTrue,  dsb: 77, event: 9);
Call(when: ifFalse, dsb: 77, event: 0);
```

- `Call` is a subroutine: the same process continues after it. No arguments can be passed; use the locals.
- `Exit` with code 0 ends the whole chain of callers, with code 1 only this event.
- `Label` and `JumpToLabel(always)` make a loop; it needs a wait inside. A process has one label: a called event with a label of its own takes it away.
- `Call`, `Exit`, `Label`, `Wait` and `WaitFor` stand only in the event's body, never inside a fork.

## 4. Skipping

A skip does not cut a script off. Every wait becomes zero, motions and cameras jump to their ends, and all commands still run in order, until the next `WaitFor(allEndSkip)` or the end.

- Put `WaitFor(allEndSkip)` before everything the player must see or answer.
- The game's own frame for a change of state: `WaitFor(allEndSkip); SetSkippable(0); flags, items, sound; SetSkippable(1)`.
- Only the process that switched the event mode on can be skipped, and only when it is at least 10 frames old.

## 5. What the native code does around the scripts

**What is loaded.** The folders `COMMON`, `PACK`, `TALK` and `SUBEVENT` always (285 scripts), and the folder of the present zone. The table holds 384 scripts; in the worst zone about 35 places are free.

**When a zone is ready** (`0x446AF0`, phase 6):

1. the zone script's event 30000 `setup`, always;
2. then exactly one of: the event of a retry; the resume event of a loaded save; 30001 `enter`.

So after loading a save `setup` runs and `enter` normally does not. Event 30002 `exit` is never started: the only function that could has no caller with that number.

**What `setup` is for.** It fills five tables in `CEvent`, which are emptied when the zone is left:

| Command | Places | What fires it |
|---|---|---|
| 9A RegisterTrigger | 128 | the player acts on an object, a place or a person |
| 9B | 32 | a time of day |
| 9E | 196 | the caption of the action prompt |
| A8, B7 | 32 each | lines and conditions about a person or an object |

Each row has a mask of chapters and one flag with the value it must have. The first row that fits wins; rows over the limit are dropped without a word.

**Fixed triggers** (the zone's arrival event, getting in and out of a car, an attacked resident, a night's sleep, the pedestrians' lines) are calls of `RunEvent` with constant numbers; most lead to scripts 3, 13, 14 and to one arrival script for each zone (`0x43FBE0`, table `0x8A7328`).

## 6. How a talk picks its event

`0x440140`, for a resident, in this order:

1. never spoken to: the event `@first_talking` of that resident;
2. a side mission on offer (`0x43B3F0`, section 7);
3. the line that belongs to the resident's place in the timetable, or a random one;
4. a shopkeeper opens with "shop or information"; a waiting mission then hides behind "information".

Scripts are found by the **names** inside them (group, section, event name), not by numbers: `talk` + the resident + `s01`..`s07` with `f` for fine weather or `r` for rain; `subevent` + `sub-<resident>` + `@subevent_NN`.

## 7. Side missions

`SUBEVENT.PRM` has 57 rows: resident, hours, rain, mission number, days that must have passed, a condition about another mission, a place, and two ranges of chapters. `0x43B3F0` walks them and takes the first that fits. Three callers ask it: the talk, the icon over the head and on the map (`0x44E360`), and one mission with an animal. **One hook there covers all three.**

- "Taken" is flag `B00h + i`, "done" is `B32h + i`; scripts set them. Native code only stamps the chapter and counts the days.
- Scripts open and close rows with `SystemCommand` 29.
- "Expired" is only shown in the list: the offer simply stops fitting.
- There is no table of rewards: the script gives the item itself.
- The list has 50 entries, fixed in ten functions and in the save. A 51st is not possible.

The shape of the simplest mission: test "done" and "taken", call the branch; the common start (script 3, event 75); lines; `SetSkippable(0)`, set the flag, the jingle, the item, `SetSkippable(1)`; the common end (3, event 77).

## 8. Residents and other people

- The 49 residents are created in every zone; the timetables (`TB_*.PRM`) decide who is present and where. The table, the save and the registry are fixed at 50 rows.
- Pedestrians come from `MOB_GEN.PRM` and the map's nodes; at most 14 at once in the town.
- `Fork(7D00 + id)` creates a copy of resident `id` with no timetable, under a script's full control. The game's data has this once, in a developer's test. The code for it is complete, but it has not been tried in a running game.

## 9. What is free for new quests

- Script numbers from 698 (the mod's own script is 900).
- Text records `4427h`..`4E1Fh` (empty, 512 bytes each).
- Flags: groups 37, 38, 77 and 98 (64 each). No script and no native constant uses them, and they are zero in the five saves looked at. That map data does not use them is likely, not proven.
- A new script must not be named like a retail one: the first with the name wins.
- A new script must never use `C2`, `CD` or `C6`: they store a resume point. A save made there could not be continued without the mod.

## 10. What the mod uses of this

Since 1.0.1-test57 a quest step can use **the resident himself** (`Placed = 2`, in the editor "the resident, wherever they are in the game"):

- the hook on `0x43B3F0` answers for the resident the running step waits for, and lets the game answer for everybody else;
- so the game itself shows the icon over the head and on the map, starts the talk on the use key, turns the two to each other and closes the talk. Next to the icon the game writes the number of a side mission; since test60 the sign of a quest says "Quest" instead (test57 to test59: "No.122", which looked like a mission of the game);
- the answer comes back in two flags of group 37, which the mod clears at once, so that nothing of the quest stays in the save.

Since test58 (1.0.1) a quest can hold **a scene** (`src/scenebuild.h`). The mod keeps an empty room of 0x2000 bytes behind its own script 900; when the scene step begins it writes the commands there and runs the event that points to it. The order follows the game's own scenes:

1. JoinEvent for the character, SetEventMode 1, fade out, WaitFor 101;
2. per shot: a camera ForkBlocks (27) with the eye, the target and the field of view; a Fork (1C) with PlayMotion (22) if somebody moves; ShowMessage (80) if there is a line; Wait; WaitFor 0;
3. fade out, York and the character back to their standing motions, fade in, SetEventMode 0, End.

Since test61 the people of a scene behave as in the game's own scenes:

- the character is put where York has just walked (a place he stood on is clear of furniture), not blindly 8 units ahead of him: in the first scene seen in the game the guest stood in the hotel's counter. The two turn to each other (20) and York looks at the character (B2);
- who speaks is taken from the name the line begins with ("Emily: ..."). While the line is shown he moves: York and most residents the head (3B, motion 2579h or 26A8h over the neck), the women the game's scenes give it to the hands (25B7h, 25BCh from the waist up);
- the game opens a mouth by the voice, and a quest has none, so the mod moves it for as long as the line would take to say (`+5B4h` of the character).

The room is rewritten only while none of the mod's events runs.

Quests remain data. A script from a quest's author is not loaded: the mod supplies the script and fills in texts and choices.

With a shopkeeper (attribute `0x800000` of the resident's own talk event: Polly at the reception, the shops) the game does not begin a side mission's talk. It opens the shopkeeper's talk and keeps the mission for the answer "ask for information". Since test61 a quest's talk begins at once there too (the test at `0x44053B`); the game's own missions keep the game's way.

**Status.** Confirmed in the game by the tester (test58): the sign over the resident. The talk with a shopkeeper opened the shopkeeper's own talk there, hence the change above. A scene has been played to its end and the quest finished ("Done"). What test61 changed has not been run yet.

## 11. All commands

The numbers are hexadecimal. "Partly": the layout is certain, the meaning of some argument is not. The full text for a command, with every argument, is printed by `tools/dsc.py ops NAME`.

| Op | Name | Arguments | What it does | Status |
|---|---|---|---|---|
| 01 | End | none | Ends the current thread. | confirmed |
| 02 | SetFlag | flag flag, u8 value | The game layer calls CEvent::OnFlagSet 0x43D270 when value is non-zero (side quest bookkeeping, achievements), then the base writes the bit at CGame+0x8CDF8 (byte id>>3, bit id&7). | confirmed |
| 03 | ToggleFlag | flag flag | Inverts a flag. Does not call OnFlagSet. | confirmed |
| 04 | SetVar | var var, s32 value | Writes a variable at once. | confirmed |
| 05 | Once | flag flag | If the flag is already set, ends the current thread like End in a called event (request 3, cursor 0, without waiting for forks); otherwise calls OnFlagSet and sets it. | confirmed |
| 06 | TestFlag | flag flag | thread+0x70 = flag (0/1). | confirmed |
| 07 | TestFlagsAnd | flag flag1, u8 want1, flag flag2, u8 want2 | thread+0x70 = 1 when both flags have the wanted state, else 0. | confirmed |
| 08 | TestFlagsOr | flag flag1, u8 want1, flag flag2, u8 want2 | thread+0x70 = 1 when at least one of the two flags has the wanted state. | confirmed |
| 09 | CmpVar | var var, u16 op, s32 value | thread+0x70 = result (for 6..8 the raw bits, not 0/1). | confirmed |
| 0B | Call | cond when, u16 group, u16 dsb, u16 event | Calls another event as a subroutine: a new thread of kind 0 in the SAME process (same locals -1..-4, same actor 7F65, same skip state), the caller waits (bit 0x4000000) until it ends with End / Exit code 1 / Once; Exit code ... | confirmed |
| 0C | Exit | cond when, u16 code | Conditional end. | confirmed |
| 0D | JumpToLabel | cond when | Jumps back: kills all fork threads of the process and puts the main thread on the point remembered by the last Label (0E), or on the first command of the top-level event if there was none. | confirmed |
| 0E | Label | none | Remembers this very command as the loop start: process+0x20 = its header address, +0x24 = thread id. | confirmed |
| 0F | Wait | u32 frames | thread+0x50 += frames, wait bit 8. | confirmed |
| 10 | WaitButton | u32 mask, s32 timeout | Waits (bit 0x8000000) for a newly pressed button of the mask. | confirmed |
| 11 | WaitFor | u16 kind, actor actor | Sets wait bits of the thread; it goes on when all are gone. | confirmed |
| 12 | SetSkippable | u8 on | Sets / clears process+4 bit 2 (set by default for a new process). | confirmed |
| 13 | RenderValue | u32 frames, s16 mode, s16 index, s16 value | Overrides one picture setting. | confirmed |
| 14 | RenderColor | u32 frames, s16 mode, s16 index, s16 r, s16 g, s16 b | Same as 13 for a colour; alpha is set to 1. | confirmed |
| 18 | StartTimer | u16 group, u16 dsb, u16 event, u16 timerId, u32 flags, s32 interval, s16 count | Takes one of 8 timer slots (CEvCore+0x424+4+0x20*i, no slot = silently ignored). | confirmed |
| 19 | StopTimer | s16 timerId | Frees the timer slot. | confirmed |
| 1A | EventControl | u16 action, u16 group, u16 dsb, u16 event | Processes are found by the dsb and id of their top-level event (first match). | confirmed |
| 1C | Fork | actor actor, u16 ownActorMark | Starts the following block (header +4 flag / block length, ends with 01) as a parallel thread bound to the actor: thread+8 = object handle, +0x82 = id, +0x66 kind 1, +0x67 = 1. | confirmed |
| 1D | SetPos | s32 time, f32 posX, f32 posY, f32 posZ | Places the thread's object at a point: object+0x58. | confirmed |
| 1E | SetPosRel | s32 time, actor refActor, str16 bone, f32 ofsX, f32 ofsY, f32 ofsZ | As 1D, target = position of refActor (or of its bone) + offset turned by its matrix. | confirmed |
| 1F | Attach | u8 on, actor parent, str16 parentBone, f32 ofsX, f32 ofsY, f32 ofsZ, f32 rotX, f32 rotY, f32 rotZ, str16 ownBone | Hangs the thread's object on a bone of another object (0x6C2880); it then follows every frame until detached. | confirmed |
| 20 | TurnTo | s32 time, actor target, str16 bone, f32 ofsX, f32 ofsY, f32 ofsZ, f32 addAngle | Turns the thread's object (yaw only) towards a target. time 0 or skipping = at once; otherwise speed = angle / time, wait bit 0x100. | confirmed |
| 21 | SetRot | s32 time, actor addYawOf, f32 rotX, f32 rotY, f32 rotZ | Sets the rotation. | confirmed |
| 22 | PlayMotion | s32 wait, s16 motion, s16 startFrame, s16 blend, u8 blendMode | Plays a whole body motion (object vtable+0x50 -> 0x6C0480). | confirmed |
| 23 | WalkTo | actor target, str16 bone, f32 ofsX, f32 ofsY, f32 ofsZ, f32 stopDistance, u8 mode | Steers the thread's object to a point and waits (bit 0x400) until it is there (0x723110, 0x7242B0). | confirmed |
| 24 | ObjectCommand | s32 wait, s16 cmd, s16 a, s16 b, s16 c | Sends object event 0x19 {s32 time; s16 cmd,a,b,c; s32 skipping; s16 result} to the global handler 0x475810 and to the object's own handler (vtable+0x44; NPC 0x4D2ED1, character 0x483520, enemy 0x49F090). | confirmed |
| 25 | DeleteObject | s32 time | Deletes the thread's object: object event 0x16, then vtable+0x30 (0x6BAB20: +0xDC \|= 0x60, freed in the next update). | confirmed |
| 26 | Unused26 | none | No game handler and no base handler; no uses in the 617 files. | confirmed |
| 27 | ForkBlock | none | Starts the following block as a thread without an actor (kind 3), used for camera and other plain tracks. | confirmed |
| 28 | CameraSet | u32 frames, f32 eyeX, f32 eyeY, f32 eyeZ, f32 targetX, f32 targetY, f32 targetZ | Sets eye (CEvCamera+0x08 = CEvCore+0x530) and target (+0x18 = 0x540) and drops the actor attachments of both (32 kinds 1, 2). | confirmed |
| 29 | CameraShift | u32 frames, f32 dX, f32 dY, f32 dZ | Moves eye and target by the same world vector (parallel shift). | confirmed |
| 2A | CameraEye | u32 frames, f32 eyeX, f32 eyeY, f32 eyeZ | Like 28 for the eye only. | confirmed |
| 2B | CameraTarget | u32 frames, f32 targetX, f32 targetY, f32 targetZ | Like 28 for the target only. | confirmed |
| 2C | CameraFov | u32 frames, f32 fov | Field of view (CEvCamera+0x38 = CEvCore+0x560). | confirmed |
| 2D | CameraFocus | s32 frames, s16 blurNearEnd, s16 sharpNear, s16 sharpFar, s16 blurFar | Depth of field of the event camera: four distances written to CEvRender+0x1CC, from there to CRdPost+0x220. | confirmed |
| 2E | CameraRoll | u32 frames, f32 roll | Roll (CEvCamera+0x3C = CEvCore+0x564). | confirmed |
| 2F | CameraDolly | u32 frames, f32 distance | Moves eye and target together along the line of sight. | confirmed |
| 31 | CameraRail | s32 frames, s16 path | Runs the camera along a path stored in the stage: state at CEvent+0x2DBC, writes core+0x530 (eye), +0x540 (target), +0x564 every frame. | confirmed |
| 32 | CameraActor | u32 frames, u8 on, s16 kind, actor actor, str16 bone, s16 x, s16 y, s16 z | The world point is (bone or actor position) + offset turned by the ACTOR's orientation (not the bone's), 0x6C3100. | confirmed |
| 33 | WaitInFork | u32 frames | Exactly the handler of 0F. | confirmed |
| 34 | WaitMove | u16 kind | Only makes sense inside an actor fork (1C / 41). | confirmed |
| 38 | Comment | str16 text | A note; the game passes over it. | confirmed |
| 3A | TestButtons | u32 mask | thread+0x70 = 1 if (mask & result of the last 10 in this thread) != 0. | confirmed |
| 3B | PlayLayerMotion | s32 wait, s16 motion, s16 startFrame, s16 blend, str16 bone, s8 layer | Plays a motion on a part of the body over the whole body motion (object+0x280 + layer*0x1C, vtable+0x5C; removal vtable+0x64). | confirmed |
| 3C | MotionOption | u8 on, u16 kind, s16 a, s16 b, s16 c | Sets how the following 22/23 of the same thread behave. | confirmed |
| 3D | TestFlags3And | flag flag1, u8 want1, flag flag2, u8 want2, flag flag3, u8 want3 | thread+0x70 = 1 when all three flags have the wanted state. | confirmed |
| 3E | TestFlags3Or | flag flag1, u8 want1, flag flag2, u8 want2, flag flag3, u8 want3 | thread+0x70 = 1 when at least one of the three has the wanted state. | confirmed |
| 3F | CopyVar | var dst, var src | dst = src. | confirmed |
| 40 | VarOp | var var, u16 op, s32 value | var = var op value. | confirmed |
| 41 | ForkParallel | actor actor | Same block form as 1C but thread sub-kind 2: it neither ends nor is ended by other threads of the same actor, so it is used for a second track (face, layers, head, sounds) beside a 1C track that moves the body. | confirmed |
| 42 | FaceMotion | s32 wait, s16 face, s16 blend | Sets the facial expression of the character: 0x4101A0 writes object+0x508 = face, +0x500 / +0x50C = +-1/blend, the old one goes to +0x514, +0x5D0 \|= 0x20; +0x509 = 1 for the numbers 2,3,12-14,21,23,28,30-37,39-45,48 (0x40F000). | confirmed |
| 80 | ShowMessage | msg message, actor actor, u16 mode | Shows one message window and plays its voice (0x45B370). | confirmed |
| 81 | ShowMessageAt | msg message, f32 x, f32 y, f32 z | Shows the message and plays its voice from a fixed world position (0x46B050) instead of an actor. | confirmed |
| 82 | DrawScreenText | msg message, u32 flags, u16 number, u32 frames, s16 x, s16 y, u32 colour | NOT a choice: puts one line of text into one of 16 slots at CEvent+0x2E00 (0x18 bytes each); silently ignored when all are full. | confirmed |
| 83 | Choice | msg answer1, msg answer2, msg answer3, u16 cancelMode, u32 timeout | Opens the list of answers under the message already on screen and waits (thread bit 0x10). | confirmed |
| 84 | Item | u16 sub, s16 item, s16 count, s16 message | Give calls 0x5019B0; with message >= 0 it opens the item window (0x61DDB0) and waits for it (thread bit 0x40), and when skipping it first cancels the skip and retries. | confirmed |
| 85 | SetEventMode | u16 mode, u16 sub | Mode 1 stops the game clock, takes York's controls, weapon and HUD away, opens the scene camera from the current view, stops a car York is driving, and with sub 1 pairs York with the process actor. | confirmed |
| 87 | JoinEvent | actor actor, s16 idleMode | Marks an actor as a participant: object+0x1C \|= 0xC. | confirmed |
| 89 | UnusedStringActors | str16 text, actor actor1, actor actor2 | Reads its three arguments and does nothing: no field is written, no wait. | confirmed |
| 8A | SpawnEffect | str16 effect, actor newId, actor parent, u32 flags, f32 scale, str16 node, f32 posX, f32 posY, f32 posZ, f32 rotX, f32 rotY, f32 rotZ | Creates one particle effect from effect/<name>.XWP and returns at once. | confirmed |
| 8C | Bgm | s16 bgmId, u16 op, s16 fadeFrames, u32 startPosition, s16 volumePercent | Play: 0x46DEB0(1, id, fade, startPosition, 0, volume) and the id is remembered in CGame+0xCE5F0; if that music is already playing nothing changes. | confirmed |
| 8D | PlaySe | str16 se, u16 op, s16 fadeFrames, s16 volumePercent, s16 pitch, s16 minDistance, s16 maxDistance, actor source, f32 offsetX, f32 offsetY, f32 offsetZ, u32 flags | Play picks one of four calls: 2D 0x46AD30 (no source and zero vector), fixed 3D point 0x46AD80, attached to the object 0x46EDC0, tracked point 0x46EDA0. | confirmed |
| 8F | SystemCommand | s16 command, actor actor, s16 a, s16 b | Runs one of about 140 built-in functions. | confirmed |
| 90 | Fade | u32 frames, u16 mode, u32 colour | Fades the screen from (in) or to (out) a colour. | confirmed |
| 95 | SetPosRoute | s32 time, str16 routePoint, s16 place | As 1D with the position (not the direction) of a route point or stage place. time as in 1D. | confirmed |
| 96 | WalkToRoute | str16 routePoint, s16 place, f32 stopDistance | As 23 mode 0 with the goal of 95. | confirmed |
| 97 | NpcNamedMotion | s32 wait, s16 group, s16 index, s16 blend | Plays a motion chosen from the resident's table instead of a number. | confirmed |
| 98 | NpcWalkRoute | str16 routePoint, s16 walkMotion, u8 b1, s16 motion2, u8 b2 | Sends a resident (type 2) along the navigation network to a point and waits (bit 0x20000000, thread+0x9C \|= 1) until npc+0x6A0 & 0x80000 clears. npc+0xF80 = point, +0xF88 = motion, +0x6A0 \|= 0x180000, 0x10 when a motion is ... | confirmed |
| 99 | Unused99 | none | No handler: skipped. | confirmed |
| 9A | RegisterTrigger | u16 how, u8 consume, s16 place, actor actor, u32 chapters, flag flag, u8 flagState, u16 eventGroup, u16 eventScript, u16 eventId, u16 eventExtra | Adds a 0x20-byte record at CEvent+0xA0 (count +0x10A0, at most 128, more are dropped silently). | confirmed |
| 9B | RegisterClockEvent | u16 weather, u8 hour, u8 minute, u32 chapters, flag flag, u8 flagState, u16 eventGroup, u16 eventScript, u16 eventId, u16 eventExtra | An alarm clock, not an interaction point: record of 0x1C bytes at CEvent+0x10A4 (count +0x1424, at most 32). | confirmed |
| 9C | HoldItem | s16 item, actor object, u16 op, s16 slot | Puts a thing in the hand (or mouth, head) of the character or takes it away. 0: 0x414E50 creates, 0x412040 removes; 1: +0x1C \|= 0x200000 / 0x400000 and the data in +0x4E0.. wait for the cue of the motion (ignored when +0x1C ... | confirmed |
| 9D | SetPlaceState | s16 place, u16 state, u16 doorExtra | Switches a door or place on or off and stores it in the save (0x455720 / 0x455740). | confirmed |
| 9E | RegisterExamineText | s16 place, actor actor, msg message, u16 weather, flag flag, u8 flagState, u32 chapters | Record of 0x18 bytes at CEvent+0x17AC (count +0x2A0C, at most 196): the remark shown when York examines the place or object and no trigger took it (0x439C60). | confirmed |
| 9F | ChangeZone | s16 zone, s16 variant, s16 entry, s8 arrival | Requests loading of another zone (0x5DF190); the same zone and variant only moves York to the entry. | confirmed |
| A0 | RequireChapter | u32 chapters | Ends the whole event here if the current chapter is not in the mask. | confirmed |
| A1 | TestChapter | u32 chapters | Condition register (thread+0x70) = current chapter is in the mask. | confirmed |
| A2 | TestTime | s8 fromHour, s8 fromMinute, s8 toHour, s8 toMinute | Condition register = game clock is at or after 'from' and before 'to' (0x470500); 'from' later than 'to' wraps over midnight; equal = false. | confirmed |
| A3 | TestAnswer | s16 value | Condition register = (process+0x38 == value). process+0x38 (variable FFFF) is written by Choice, Item 4/5 and Gauge 3. | confirmed |
| A4 | FadeOutSound | u32 frames | Fades out music and running sounds (0x44E560). | confirmed |
| A5 | SetScenePivot | f32 x, f32 y, f32 z, f32 heading, actor actor, u8 relative | Stores the scene pivot and heading (EvCore+0xA48/+0xA58, matrix +0xA08; 0x70D740) that lets a scene be played at another place. | confirmed |
| A6 | ActorAction | u16 sub, u16 option, actor car, s16 weapon, s16 seatValue | Runs one of the built-in actions; the thread waits for the animated ones (thread bits 0x200/0x1000, sub-mask +0x9C). | confirmed |
| A7 | TestHasTalked | actor actor, u8 number | Condition register = the character's 'already known / talked' flag. | confirmed |
| A8 | RegisterKillEvent | u16 weather, actor actor, u32 chapters, flag flag, u8 flagState, u16 eventGroup, u16 eventScript, u16 eventId, u16 eventExtra | Record of 0x1C bytes at CEvent+0x1428 (count +0x17A8, at most 32). | partly |
| A9 | SetPartner | u16 clear, u8 idHigh, u8 idLow | Sets process+0x32, the actor meant by 7F7F in every later actor argument of this process. | confirmed |
| AA | Gauge | u16 gauge, u16 op, s16 value | Changes CGame+0xCEB88 (life, per hero), +0xCEBB8, +0xCEC3C, +0xCEBEC, or copies the value to process+0x38 (variable FFFF). | confirmed |
| AB | TurnToActor | u32 mode, actor target, str16 node, f32 offsetX, f32 offsetY, f32 offsetZ, f32 yawAdd | Turns the thread's actor (must be a character) towards the target; the wanted yaw is stored in thread+0x38. | confirmed |
| AC | SetDestination | s16 number, u8 on, u8 fromHour, u8 fromMinute, u8 toHour, u8 toMinute | Sets or clears the destination marker flag in the system flag group of the zone (town 0x48, zones 1-6 0x54-0x59, 8 0x5A, 9 0x5B, 10 0x5C, 11 0x64, 0x28-0x2A 0x5D-0x5F) and, when on, its opening hours (table from 0x453A70); ... | confirmed |
| AD | RestrictPlayer | u32 actions1, u32 actions2, u32 actions3 | Overwrites York's three masks of forbidden actions; 0,0,0 allows all. | confirmed |
| AE | SetWeather | u32 frames, s16 strength, u16 type | Changes the weather object (0x418460). | confirmed |
| AF | TestDestination | s16 number | Condition register = York is at this destination marker (player+0x88C == number). | confirmed |
| B0 | SetClock | s16 mode, s8 hour, s8 minute | Sets the game clock (0x470950 / 0x470590). | confirmed |
| B1 | SetChapter | s8 chapter, s8 step | Writes CGame+0x8C609 (chapter) and +0x8C608 (episode), resets weather and the characters' day plans (0x4526D0). | confirmed |
| B2 | LookAt | u8 on, actor target, f32 offsetX, f32 offsetY, f32 offsetZ, f32 speed, u32 flags | Head/eye tracking of the thread's actor (category 0xB player or 0xC NPC only). | confirmed |
| B3 | AddJointEvent | actor partner, str16 node, u16 evGroup, u16 evScript, u16 evEvent, u16 evArg, u32 flags | Only for a resident (CNpcNormal). | confirmed |
| B4 | LockDoors | s8 group, u16 op, msg lockedMsg | Sends object message 0x19 with 302 or 301 to each door of the group (table at CDoorManager[0xBE1EA8]+4) and writes the message id to CGame+0x8C5E8. | confirmed |
| B5 | PlaceAtNode | str16 node, u16 mode | MOVES the thread's actor, a resident (CNpcNormal) that already exists; it creates nobody. | confirmed |
| B6 | LoadLevel | s16 level, u16 op | Loads or unloads an additional piece of the current zone's map, UPDATA/BG/<zone>/<sub>/<lvl>/LEVELnnn.XMD/.XPC. | confirmed |
| B7 | AddActionPrompt | u16 kind, u16 region, actor actor, msg text, u16 data1, u16 data2, u16 weather, s16 flag, u8 flagValue, u32 chapters | Appends a 0x1C-byte record to the table CEvent+0x2A10 (at most 32, count CEvent+0x2D90; more are dropped silently). | confirmed |
| B8 | PlaceItem | u16 item, u16 attach, actor newId, actor reference, str16 node, actor owner, u32 flags, f32 posX, f32 posY, f32 posZ, f32 yaw | CREATES a prop: 0x457E70 builds an object of factory type 0x5A with the item's model and gives it newId. | confirmed |
| B9 | TestActorInRegion | s16 region, actor actor | Tests whether the actor stands inside the region and writes the result to the condition register thread+0x70. | confirmed |
| BA | TestPlayerNearNode | str16 node, actor actor, s16 distance | Tests whether the PLAYER is within the distance of the node and writes thread+0x70. | confirmed |
| BB | PlaceDishSet | s16 set, actor actor, u16 slot, u32 flags, f32 posX, f32 posY, f32 posZ, f32 yaw | CREATES (or removes) a laid table setting made of several item props, through 0x457FE0. | confirmed |
| BC | WaitActorAtNode | u16 op, actor actor, str16 node | Stores the actor and node in thread+0xB4/+0xB6 and waits (0x1000000, thread+0x9C \|= 0x10000) until the actor stands at the node. | confirmed |
| BD | StageLights | u16 op, u16 group, u32 frames, u16 value | Sends object message 0x19 with 106, 107 or 700 to every stage object (+0x28 == 2); the skipping state goes along as an argument so that the change is immediate then. | confirmed |
| BE | PlaceMeal | u8 on, s16 item, s16 dishSet, str16 node, u16 mode | CREATES or removes the food/dish props at the place of the thread's actor (seat found by 0x4ABA30). | confirmed |
| BF | PlaceVehicleAtPlayer | actor car, f32 yaw | MOVES an existing vehicle to the player's position with the given yaw (0x448FE0). | confirmed |
| C0 | ChangeLevelDirect | s16 zone, s16 sub, s16 entry | Calls 0x5DF2C0: writes zone, sub and entry, +0x10 = 4, +8 \|= 0x80 and starts a fade out. | confirmed |
| C1 | MotionSetOverride | u8 on, u16 set | Writes the thread's actor +0x58E = set, or 0xFF when off. | confirmed |
| C2 | SavePoint | s16 mode | Automatic save. The resume point is this event, or the target zone when the scan found ChangeZone and SetChapter ahead. | confirmed |
| C4 | PlaySound | s16 sound, u16 op, s16 fade, s16 volume, s16 pitch, s16 near, s16 far, actor actor, f32 x, f32 y, f32 z | Plays or stops one sound effect. | confirmed |
| C5 | LevelBatch | s16 phase | Brackets several B6 (load/unload level) commands: after 0 they are only collected (CEvent+4 bit 0x100, lists +0x3114 load, +0x3124 unload, 16 each); 1 unloads, loads all together and waits until loading is done. | confirmed |
| C6 | SetRetryPoint | none | Remembers this event as the place to restart after death (CEvent+0x308E/+0x3090, a copy of the game record, flags 0x2000000\|0x40000000). | confirmed |
| C7 | ClearRetryPoint | none | Ends what C6 began: the two flags are cleared, death again leads to the last save. | confirmed |
| C8 | Pursuer | u8 on, u16 playerPath, u16 pursuerPath | On: 0x4B5610 puts the player on his path and CREATES the pursuer object (object type 7) at the start of the pursuer's path, and sets CGame+0xCEB54 = 1. | confirmed |
| C9 | SetSceneShift | f32 x, f32 y, f32 z | Stores a shift (EvCore+0xA5C) and switches the camera transform on (EvCore+4 \|= 0x1000): camera eye and target become pivot + rotation(heading) * (p + shift - pivot), pivot from A5. | confirmed |
| CA | PlaceCar | s16 node | Moves the car CGame+0x9906C to the node (0x5F1840), brings the camera along if it is far, waits one frame. -1 calls 0x4DCAD0 for York. | confirmed |
| CB | RemoveTaskObjects | s16 mode | Destroys the seven helper objects whose handles are at 0xBDBEB8..0xBDBED0 and closes the message window. | confirmed |
| CC | ScreenFadeColor | u32 frames, u16 mode, u32 colour | Starts a screen fade to or from a colour and returns at once. | confirmed |
| CD | EpisodeCheckpoint | none | Records this event as the resume point (CGame+0xCED54/56, flag 0x1000000) and copies the game record to the checkpoint of the current part (0x452720); without a save window. | confirmed |

## 12. The sub-commands of 8F

`SystemCommand(command, actor, a, b)`. The numbers are decimal. The answer goes to the local result and to variable 121.

| No | Name | What it does |
|---|---|---|
| 0 | Nop0 | Has no case: does nothing, but variable FFFF still becomes 0. |
| 1 | GetEventArg | Returns the free 'a' argument the event was started with (process+0x34). |
| 2 | Nop2 | Has no case: does nothing, but variable FFFF still becomes 0. |
| 3 | Nop3 | Has no case: does nothing, but variable FFFF still becomes 0. |
| 4 | Nop4 | Has no case: does nothing, but variable FFFF still becomes 0. |
| 5 | GetWeatherPattern | Reads the pattern now in force, CWeather+0x1275 minus 1. |
| 6 | GetEpisode | Reads the story episode number CGame+0x8C609 (s8). |
| 7 | Nop7 | Has no case: does nothing, but variable FFFF still becomes 0. |
| 8 | GetHpPointer | Returns the ADDRESS of the current hero's HP float (0x4FE6A0), not its value. |
| 9 | Nop9 | Has no case: does nothing, but variable FFFF still becomes 0. |
| 10 | Nop10 | Has no case: does nothing, but variable FFFF still becomes 0. |
| 11 | GetSideOfPlayer | For an actor whose object class byte +0x28 is 1: direction sector of the player as seen from the actor (0x460BA0 / 0x45FE60). |
| 12 | Nop12 | Has no case: does nothing, but variable FFFF still becomes 0. |
| 13 | Random | rand() modulo (b - a) plus a. b == a divides by zero and crashes. |
| 14 | SetProcessActor | process+0x30 = actor. |
| 15 | GetDaysSinceTaken | CGame+0x8CA14[a]: number of midnights since side mission a was taken (counted in 0x43CA90 while flag 0x28/a is set). |
| 16 | ReturnToEntryPlace | CEvent+4 \|= 8: when the scene is left York is put back where he stood when it began (0x43D010). |
| 17 | GetPlaceKind | Kind of the current place. |
| 18 | SetTalkedFlagGroup | CGame+0x8CA10 = (s8)a. |
| 19 | GameClock | Bit 8 of CTimer+4; without it time of day does not advance (0x470B10). |
| 20 | Nop20 | Has no case: does nothing, but variable FFFF still becomes 0. |
| 21 | Nop21 | Has no case: does nothing, but variable FFFF still becomes 0. |
| 22 | HoldPlayerAndCamera | a != 0: 0x4FFB80 = CCamera+0x11C \|= 0x10, player state 1, player flag 0x800000. a = 0: 0x4FFBE0 undoes it, state 0. |
| 23 | GetCompanionSeat | NPC byte +0xD5F. |
| 24 | IsCarSuv | Tests +0x424 of the car (car-wash scenes choose the camera by it). |
| 25 | GetInteractionValue | player+0x88C: the value attached to what was just chosen or interacted with (item number for the item window, object value otherwise). |
| 26 | SetReserved_CDD74 | CGame+0xCDD74 = (float)a. |
| 27 | ShuffleList | Fills CEvent+0x3094[0..b-1] with 0..b-1 in random order. |
| 28 | GetShuffled | Reads one entry of the list made by 27. |
| 29 | SideTalkFlag | Finds the actor's first row in SUBEVENT.PRM (CEvent+0x2D94, rows of 0x30 bytes) and sets or clears flag group 0x4B, index row + b. |
| 30 | ChangePlayer | 0x44F360: player state 0, CGame+0x8CA13 = a, model and gauges of that hero (0x44E730). |
| 31 | GetEntranceNo | CGame+0x834FEC: number of the entrance used. |
| 32 | GetActorPosition | Writes the whole-number position of the actor into local variables: x in FFFE (process+0x3C), y in FFFD (+0x40), z in FFFC (+0x44). |
| 33 | SetCostume | Player: 0x44E730(a,b), delayed while he is busy. |
| 34 | PlayerHeadObject | Attaches (0x4FE410) or removes models 0x1335/0x1336 on the player's N_HEAD bone; handle player+0x858. |
| 35 | IsPlayerInCar | 0x431000: the player is parented to a vehicle. |
| 36 | ArrivedByCar | Tests player+0x890, which the destination/interaction message 0x72 fills (non-zero = on foot). |
| 37 | Flag8C5EC_1 | Bit value 1 of CGame+0x8C5EC. |
| 38 | ShowCrowd | Bit 0x10 of CGame+0x8C5EC. |
| 39 | GetPose | NPC +0x624. |
| 40 | Nop40 | Has no case: does nothing, but variable FFFF still becomes 0. |
| 41 | CountCards | How many different trading cards (items 236..299) the player owns. |
| 42 | TalkFacing | Process flag 0x10000000: during messages the process actor and the speaker turn to each other (0x43BF40). a = 0 also stops the running look-at helpers CEvent+0x3054/3058. |
| 43 | PlaceCrowd | Creates the NPCs of table resource 0x39EA (22 rows of 0x58) whose first byte equals a. |
| 44 | GetDistanceToPlayer | Distance from the actor to the player. |
| 45 | Nop45 | Has no case: does nothing, but variable FFFF still becomes 0. |
| 46 | Nop46 | Has no case: does nothing, but variable FFFF still becomes 0. |
| 47 | FreezePlayer | On (0x4FFC40): player state 2, player flag hi 0x10000, HUD off (DAT_008C29F8 = 0). |
| 48 | KeepCameraOnExit | CEvent+4 bit 0x80: on leaving the scene the game camera does not take over the angle and field of view of the scene camera. |
| 49 | Nop49 | Has no case: does nothing, but variable FFFF still becomes 0. |
| 50 | Flag8C5EC_8 | Bit value 8 of CGame+0x8C5EC. |
| 51 | SetFollowDistance | CGame+0xCDD78 = distance at which a waiting NPC goes on when York comes near. |
| 52 | KeepBgmOnExit | Bit 0x20 of CGame+0x8C5EC: the zone's own music is not restarted when the scene ends (0x46EDF0 is skipped) or after a load. |
| 53 | CoffeeRecordOnce | Record 13: notch (0x450460(13,0)), with the notification. |
| 54 | RingBell | CBell object [0x143750C]: +0x178 = number of strokes. |
| 55 | OtherRoleTime | 1: CGame+0x99074 = 1 and the play time is remembered (+0xCED78). 0: ends it and adds the difference to record 7. |
| 56 | FreezeItems | a = 0: marked items on the stage (classes 0x5A/0x6B, +0x434 bit 9) get +0xDC \|= 0x40. |
| 57 | KeepEventSoundsOnExit | Bit 0x40 of CGame+0x8C5EC: sounds started by the scene are not faded out over 60 units when it ends (0x46DE00 is skipped). |
| 58 | Nop58 | Has no case: does nothing, but variable FFFF still becomes 0. |
| 59 | EnemiesAllowed | CNpcMain+4 bit 0x100000 (set = no enemies). |
| 60 | PlacementLayer | 0x5E9F70: shows the stage objects whose layer mask holds bit a and hides the others. |
| 61 | Nop61 | Has no case: does nothing, but variable FFFF still becomes 0. |
| 62 | ShowCarsOfNpcs | Hides or shows every object of class 9 (car) whose owner is of class 4. |
| 63 | JacketForEmily | Puts item model 0x26C + suit variant (CGame+0x8C5E5) on actor 0x0C15, once. |
| 64 | TurnPlayerTo | 0x430F20: York turns to the actor and looks at him; the camera goes behind York (CCamera+0x11C \|= 4). |
| 65 | GetForecast | Number of the day's weather profile, for the TV forecast. |
| 66 | Nop66 | Has no case: does nothing, but variable FFFF still becomes 0. |
| 67 | FitCarPart | CGame+0x8C5E0 \|= 0x8000 / 0x10000 / 0x20000: permanent gearbox part. |
| 68 | BlockSkip | CEvent+4 bit 0x40000: the skip button does nothing (0x440780). |
| 69 | KeepPlayerFacing | a != 0: CEvent+4 \|= 0x40 and York turns to the actor. a = 0 clears the bit. |
| 70 | CoffeeRecordAdd | Record 13 += 1. |
| 71 | DestroyClass4_10 | 0x6C5DF0(4,10,0): removes the matching objects from the stage. |
| 72 | Nop72 | Has no case: does nothing, but variable FFFF still becomes 0. |
| 73 | ForecastRecord | Record 14: notch and + 1. |
| 74 | PlaceOwnedCars | 0x5EFC60: puts the player's cars at their places again. |
| 75 | SpawnCar | 0x5F1840: puts a car on a parking place. |
| 76 | StashInventory | Once (bit 0x2000 of CGame+0x8C5EC): moves York's pockets and magazines aside and empties them. |
| 77 | RestoreInventory | Returns what 76 put aside and adds what was gained. |
| 78 | RunClockTowerTask | Starts task 0x62D1C0 (0x62D500) and sets bit 0x400 of CGame+0x8C5EC. |
| 79 | CarNoDamage | car+0x1460. Crashes when there is no player's car (null pointer), so only in the car zones. |
| 80 | CarNoFuelUse | car+0x1464. Same warning as 79. |
| 81 | HasDinnerSet | NPC: 0x4BF120 looks for his row in the resource +0x63A. |
| 82 | GetCarType | car+0x474. |
| 83 | NoCrowd | Open world only. 1: removes the passers-by (0x4B17D0(2)) and sets bit 0x800 of CGame+0x8C5EC. 0: clears the bit. |
| 84 | Nop84 | Has no case: does nothing, but variable FFFF still becomes 0. |
| 85 | ScatterReward034 | Scatters 10 items 0x2DF round a fixed place (side mission 034). |
| 86 | FreezeHunger | Player flag hi 0x40000: the hunger gauge (CGame+0xCEC3C) does not rise. |
| 87 | KeepPlayerPosition | 1: York's position into CEvent+0x6C..74. 0: York is put back there. |
| 88 | ForceRoom | DAT_014377A0 = room number used for drawing. |
| 89 | SendOffGroup | NPCs 9, 0x29, 10 and 0x22: leaves on foot if his next zone is this one, otherwise vanishes (message 0x2A). |
| 90 | GetDoorTalkState | Talk flags of CEvent+4: bit 0x10000 = talk at the front door of a house, bit 0x20 = York stands on the other side of the door. |
| 91 | SideEventScene | CEvent+4 \|= 0x80000000: the next SetEventMode(1) opens a side-event scene (process flag 0x200000: the other NPCs nearby are hidden, the process actor stays). |
| 92 | DeletePlacedItems | Removes every item of class 0x5A that belongs to the placement table (challenge map). |
| 93 | EndIfSecondRun | If process flag 0x2000000 is set the event ends here (request 2). |
| 94 | PlayerObject85C | Player flag hi 0x800000, INVERTED. |
| 95 | WasCarChatRunning | CEvent+4 bit 0x400, set by SetEventMode(1) when it had to stop a car chat. |
| 96 | PrepareNickTalk | NPC 0x10 (fixed; the actor is not read): chooses his automatic-talk message into CEvent+0x52 and marks it heard. |
| 97 | SetRoom | CGame+0x834FE8 = a. |
| 98 | IsInTunnel | CWeather+4 & 0x3000. |
| 99 | SoundFlag10 | CSound+4 bit 0x10, INVERTED. |
| 100 | Nop100 | Has no case: does nothing, but variable FFFF still becomes 0. |
| 101 | Pursuer | 1: CNpcMain+4 \|= 0x20000 and the pursuer is created (0x4B6F20(-1)). 0: bits 0x20000 and 0x40000 cleared, he is removed (0x4B55D0). |
| 102 | CreateBoss1 | Creates object type 0x0B + a (constructors 0x6A4080, 0x6A40F0, then 0x68F910). |
| 103 | CreateBoss2 | Creates object type 0x10 + a (0x680110, 0x6862D0, 0x689C50). |
| 104 | CreateBoss3 | Creates object type 0x0D + a (0x68F910, 0x694C80, 0x69A430). |
| 200 | GameOver | Waits 5 frames, then opens the game over / continue screen (0x449320). |
| 201 | WhiteFadeNext | DAT_01473674 = 1: the next zone change ends in white; reset at 0x642640. |
| 202 | ReturnToTitle | DAT_013936F8 \|= 0x200, CEvent+0x2C = 1, loading screen on: the game goes back to the title. |
| 300 | OtherworldSky | Bit 0x200 of CGame+0x8C5EC: sky and light of the otherworld (0x4B08B0, 0x5CDE00). |
| 400 | StartFishing | Player state 0x4C at the fixed place (25877.4, 3055.75, -27692.5), yaw 3.054, kind 3. |
| 402 | CratePuzzle | 0x6374D0(a - 1) starts the stage; any other value: DAT_01472250 = 1. |
| 500 | FollowPerson1 | Follow mission: NPC 0x29 (result script 0x19D). a = 0: 0x433440 clears CEvent+0x3000..0x3014. a = 1: 0x42D080 starts, bit 0x800 of CEvent+4. a = 2: only CEvent+0x3000 = b. |
| 501 | FollowPerson2 | Follow mission: NPC 9 with his companion (result script 0x25F). a = 0: 0x433440 clears CEvent+0x3000..0x3014. a = 1: 0x42D080 starts, bit 0x800 of CEvent+4. a = 2: only CEvent+0x3000 = b. |
| 502 | FollowPerson3 | Follow mission: NPC 1 (result script 0x1E5, event 1). a = 0: 0x433440 clears CEvent+0x3000..0x3014. a = 1: 0x42D080 starts, bit 0x800 of CEvent+4. a = 2: only CEvent+0x3000 = b. |
| 503 | FollowPerson4 | Follow mission: actor 7F16. a = 0: 0x433440 clears CEvent+0x3000..0x3014. a = 1: 0x42D080 starts, bit 0x800 of CEvent+4. a = 2: only CEvent+0x3000 = b. |
| 504 | FollowPerson5 | Follow mission by car: NPC 0x10 (result script 0x13D, event 0x1F). a = 0: 0x433440 clears CEvent+0x3000..0x3014. a = 1: 0x42D080 starts, bit 0x800 of CEvent+4. a = 2: only CEvent+0x3000 = b. |
| 600 | ShaveBeard | Beard length back to zero (player+0x80C, CGame+0x8C5DC). |
| 601 | BeardGrows | CGame+0xCED65 = (a == 0). |
| 602 | BlockTimeSkips | Bit 0x20000 of CGame+0x8C5EC: cigarettes (items 0x56..0x58) cannot be used to pass time (0x64FA30) and the check of object 0x759 (0x50B580) changes. |
| 603 | EnemySpawnType | 0x4ACA20: CNpcMain+0x210C3 = a - 1 (0 for a below 1), spawn timer +0x38 = 7200, +4 &= ~0x400000. |
| 604 | StopPlayerCar | a = 0: brakes and engine stopped (car+0x20 &= ~0x38, +0x434 \|= 0x20000400, +0x12F0 = 0). |
| 605 | IsType90Active | Actor of class 0x90 with +0x45A not zero. |
| 606 | IsFoodItem | Tests the PREVIOUS value of variable FFFF: is it in 89..111? Must directly follow the command that gave the item number (2003 / 25). |
| 607 | NoStarvationDamage | Player flag lo 0x20000000: a full hunger gauge takes no HP (0x504510). |
| 608 | StopForkedBlock | Finds the first living forked block of this process (0x70F530, kind 3) and asks it to stop (request 6). |
| 609 | DropActorItems | Removes the items carried by the actor (class 0x5A, +0x434 bit 3, +0x4FE = owner). |
| 610 | PreloadForScene | Loading screen on and preparations for the next scene. |
| 611 | LoadingScreenOn | Loading picture until the next Fade (opcode 90). |
| 612 | RefreshNpcsOnExit | CEvent+0x44 \|= 0x800000: the next SetEventMode(0) re-places the NPCs (0x4B5430(8)) and waits a frame. |
| 613 | SetTimeLimitThread | CEvent+0x98 = id of this thread: marks the event as the running time limit. |
| 614 | SlideShow | Object type 0x3D (CMonolog), handle DAT_00BDBED0: the full-screen investigation summary. 1 creates it, 0 ends it, 2/3/4 set step bits 1/2/4 of +0x180. |
| 615 | EndImageLight | 1: creates an effect (0x6ED020) at (129.8, -122, 472.3), handle DAT_00BDBED4. 0: removes it. |
| 616 | FullMotionRate | DAT_009BBFD8 = 100 or 10: far figures are animated on every frame or at a reduced rate. |
| 617 | OtherworldLoadingPicture | Fade manager +0x1CE. |
| 618 | PlayerFlag638_400000 | player+0x638 bit 0x400000, tested in 0x503C60 before a button action is accepted. |
| 619 | SetCEvent30 | CEvent+0x30 = 1. |
| 1000 | PlaySceneDemo | 0x427A90(a,0,1,0): plays a pre-made scene (SCENE). |
| 1001 | PlayMovie | 0x428870(a,0,0,1,0): plays a video. |
| 1002 | PlayProfile | 0x4493B0(a,1): plays a profiling sequence. |
| 1003 | LongRoll | 0x602EB0: staff roll. |
| 2000 | OpenShop | Object type 0x34 (CShop) for the process actor, 0x633850. |
| 2001 | AutoTalk | 0x62DB70: ordinary talk with the process actor, message CEvent+0x52; runs @talk_start and @talk_end of his script. |
| 2002 | Nop2002 | Has no case: does nothing, but variable FFFF still becomes 0. |
| 2003 | ChooseItem | Item window (CShop with actor 0). |
| 2004 | CarHelp | Help window for driving (type 0x35, CHelp). |
| 2005 | ChessPuzzle | Type 0x37 (CChess). |
| 2006 | PasswordLock | Type 0x36 (CPassword). |
| 2007 | Nop2007 | Has no case: does nothing, but variable FFFF still becomes 0. |
| 2008 | EpisodeResult | Result screen of episode CGame+0x8C608 (0x5FABC0); closes the exclusion of 55; in a replayed episode it goes to the title afterwards. |
| 2009 | Nop2009 | Has no case: does nothing, but variable FFFF still becomes 0. |
| 2010 | IsRecapWanted | CGame+0x83500C bit 3. |
| 3000 | Nop3000 | Tests flag 0x2C/0 and throws the answer away. |
| 10000 | LightVector | DAT_014373E4..F0 = 0, 0, 0, (a ? 1 : 0). |
| 10001 | SendOutside | Indoors only: goes to the open world, to the entrance that belongs to the current zone (table for zones 0..24). |
| 10002 | GetTwinsPlace | CGame+0x8CA11, chosen by 10003. |
| 10003 | ChooseTwinsPlace | CGame+0x8CA11 = rand() & 1, then 0x4B3080. |
| 11000 | WorkFinished | If the condition register is true: starts event 0 of 0_0216 (D8) and record 8 + 1. |
| 11001 | GasStationTalk | Forced talk with Gina (7F19) or Jack (7F1A), one of the two at random (0x440140). |
| 11002 | WaitLoader | DAT_0146A86C = 1, then waits until all loading is finished. |
| 11003 | SwitchWorld | Changes between the normal world and the otherworld (bit 0x80 of CGame+0x8C5EC, NPCs, enemies, sound mode, plants) and waits for the loading. |
| 11004 | Nop11004 | Has no case: does nothing, but variable FFFF still becomes 0. |
| 11005 | MadCrowd | Loads 0x2CAE and creates 10 type-3 enemies, CNpcMain+4 \|= 0x10000000. |
| 11006 | RefreshNpcs | 0x4B5430(4): NPCs placed again by the timetable. |
| 11007 | DinnerEnd145 | If the condition register is true: starts event 0 of 0_0325 (0x145). |
| 11008 | PreloadNearPlayer | 0x42CC00: preloads the otherworld versions of what stands round York. |
| 11009 | OtherworldPlants | b = 1: loads resources 0x1E..0x20. |
| 11010 | FadeOutBgm | Stops the music over 60 units. |
| 11011 | DinnerEnd14 | If the condition register is true: starts event 6 of 0_0020 (0x14). |
| 11012 | PrepareForcedOtherworld | a = 3: creates NPC 0x1E (Brian) and lets him wait hidden. |
| 11013 | PreloadNpcMotions | 0x4325A0 (otherworld) or 0x432490 (normal); CEvent+0x44 \|= 0x4000; stops sound channels 1 and 2. |
| 11014 | SoundMode | Sound mode 7 or 8. |
| 11015 | IsThomasAtWork | (hour < 6 or > 20) and episode < 4 and flag 0x3B/0 clear. |
| 11016 | OpenSideMissionList | 0x6545B0(0) opens the list screen. |
| 11017 | ShowGauges | DAT_0147FF7C = (a != 0), DAT_0147FF80 = 120: the gauges stay on the screen while a script changes them. |

## 13. Open questions

- What native event reads the table of command A8 (`0x43B370`), and who calls the map areas' function `0x433550`: both are reached indirectly.
- Attribute `0x400000` of an event record (two events in all).
- Whether any map data reads flags of the four groups named in section 9.
- What a player sees when a save's resume event does not exist.

## 14. A cross-check of all scripts, and the slips it found

On 2026-12-27 a program read all 617 scripts as data (8,919 events, 203,905 commands, none left undecoded) and checked them against each other, against the text file, the parameter tables and the places in `DP.exe` that start an event by number. Everything here is static: **nothing of it was run in the game.** The program and its lists hold game data and are not in the repository; the corrections below are.

What was counted: 6,878 events can be reached from a native start, 2,041 cannot (906 of them the empty life-cycle events of a script). 1,117 flags are used, 17 are asked and never set, 404 set and never asked. 10,214 texts are used; one number has no text.

One correction to section 5: a call of `0x43C140` is often reached by several branches that push different numbers before one shared call. Counting branches, not calls, gives 30 more native starts (fishing, the storage puzzle, script 333). Without them three side missions looked broken; they are not.

### 14.1 Corrected by the mod (`[Experimental] ScriptFixes`, off by default)

Each is a slip where one copy of an event differs from its sisters. The mod changes a few bytes of the script in memory when the game loads it (`src/scriptfix.h`, the hook on the one call of the script loader `0x70DD40` at `0x408711`); the size of nothing changes. A script is touched only if its number, its size and the checksum of the whole file are the game's, so a script from a mod is left alone. `tests/test_scriptfix.cpp` checks the table, and against the game's own files when given them.

| Script, event | What is wrong | The correction | Read by hand |
|---|---|---|---|
| 76, event 19 | The end of side mission 2 exists in four copies, picked by how the resident is placed (standing, on a chair, on a sofa, in a car). After the line about a small gift three of them give trading card 240; the sofa copy has `SystemCommand(2009)` there, which the PC game has no code for (index 8 of the jump table at `0x446808` is the common exit). Nothing else in the scripts gives that card | the command becomes the sisters' `Item(give, 240, 1)`: 12 bytes at `2CDD` | the four copies, the jump table |
| 656, event 3 | Event 7 takes the three destination marks off the map, shows "Now, my priority is to get to the destination" and starts a timer of 600 frames for event 3, which is to put them back. Event 3 asks flags common[212..214], which no script sets; the area's start-up (14, event 30001) asks common2[8..10] for the same three calls | event 3 asks common2[8], [9], [10]: 2 bytes each | both events. That nothing sets the three flags is the program's finding: no script, and no native call with a constant number |
| 60, start-up | Nine pictures have a remark of their own and a common one for one chapter (mask 2048). Six leave that chapter out of the first remark's mask (134215679); three have "always", and since the game takes the first row that fits (`0x439C60`), the common remark never shows for them | the three masks become 134215679: 3 bytes each | the rows, the lookup |
| 114, 116, 126, 130, 131, 135 | The gesture event of an angry answer in a car is named `@talk_drive_angly`. The game builds the name from the word "angry" (`0x780DC8`), and ten other talks spell it so | one letter in each | the names in the scripts and in the executable |

Whether the sofa copy is ever chosen in a real game, and whether the card has another source in native code, is not known; if it has, the correction gives a second one.

**Timetable names (`[Experimental] RoutineNames`, off by default).** A row of a resident's timetable (`TB_*.PRM`, 108 tables) names an action; `0x4D0850` asks `0x43C040` for the event of that name in the resident's own script, and when there is none the resident is put into state 2 with no routine. 51 pairs of a resident and a name fail so. Thirteen names, in 34 rows, are typing slips of names the same scripts have and other rows use: `idirng`, `idlig`, `iding`, `idring`, `ilding` for `idling` (19 rows); `lunch.forrest` for `lunch.forest`; `leave .forrest`, `leave .diane` with a stray space; `deskwork.` with a stray full stop; `relaxr` for `relax.r`; `pillowtark` for `pillow.tark`; `care.for.lod` for `care.for.rod`; `shoping`. The mod stands at the one call (`0x4D08DC`): when the game's search returns -1 and the name is one of the thirteen, it asks once more with the name meant (`src/routinefix.h`). The search starts nothing until it has found the event, so the second question has no side effect. Each pair was checked against the tables and the scripts: the slip is the name of no event, the name meant is an event and is used by other rows. What the residents then do at those hours has not been seen in the game.

### 14.2 Found, not corrected

Reported by the program; only what the table says was looked at by hand.

| Where | What | Why it waits |
|---|---|---|
| Residents' timetables (`TB_*.PRM`) | besides the thirteen slips of 14.1: names that exist only for other residents (`sleep`, `meeting`, `work`, `relax`, `eating` ...), a placeholder `dummy` (99 rows), and two slips whose event no timetable ever names | what was meant is a guess |
| Talk gestures | `@talk_*_suprise` (4 events) and `@talk_drive_normal` (1): the game asks for `surprise`, `normal0`, `normal1` | the right name is longer: the event table would have to be rebuilt |
| 14, start-up | two places use text 14441, which does not exist; the two places beside them use 14440 | which text was meant is a guess |
| 328, event 0 | `Bgm(-1, play)` with a fade, where every other use of -1 is a stop: the music before is probably not faded out | what "play -1" does natively is not read |
| 41, 389, 12 start-ups | remarks that can never show because an unconditional row for the same thing stands before them | changing the order moves commands |
| 87, event 25 | holds the only trigger of one side mission's object and nothing calls it | either a native path was not found, or a call is missing: unsettled |

### 14.3 What the scripts hold and the game never asks for

The program's counts; the three numbers of the first two points were counted again by hand.

- **Shop keepers' reactions.** `0x62E8C0` builds `@shop_<posture>_<kind>` for six kinds and is called for two only (leaving and trying again). 70 events for "not enough money", "pockets full", "too many of this" and "the second one" have no caller; 57 of them have a line and a gesture, for 14 keepers.
- **A speed of time.** Sub-command 21 of 8F has no code. It is used 32 times: 50 on entering 21 interiors and at one chase, 100 on coming back to the open world. Its test event is named "time speed test", so it seems the authors meant the clock to run at half speed indoors; whether something else does that today was not looked at.
- **Events switched off by an `Exit` in their first line** (three), scenes with lines no live event shows (123 texts in 89 events), 173 routine events of residents that no timetable names, 369 events of test areas.
- **Notes of the authors**: 244 `Comment` commands and 831 events with a mark in the name (kept copy, old, provisional, unused, dates of 2009).

### 14.4 For the quest editor

- A `place` number of a remark or a trigger is a field of the area's object file (XOP, category 4); for other categories the same field is the actor number.
- `PlaySound` numbers below 30000 are voices by text number, not effect numbers.
- `HoldItem` numbers from 379 up are model numbers of `ITM_LIST`, not items.
