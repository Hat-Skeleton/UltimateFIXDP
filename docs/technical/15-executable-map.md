# 15. A map of the executable

This is a map of `DP.exe` 1.01b (Steam): which functions it has, which class each belongs to, and what is known about each. It is a set of tables of names and facts in [map/](map/). It holds none of the game's code. All addresses are those of the Steam executable; the GOG one has not been mapped.

The map is made by [tools/exemap.py](../../tools/exemap.py) from your own copy of the game in about 15 seconds. Two of its inputs live beside the tables: [map/names.tsv](map/names.tsv), the names given by reading (this project's notes, and the functions' own code), and [map/slots.tsv](map/slots.tsv).

## 1. What the map says

The executable has 3,592,067 bytes of code. 99.98 % of them are accounted for as instructions, jump tables or padding.

| Zone | Addresses | Functions |
|---|---|---|
| the game's own code | `0x401000` to `0x73A8DC` | 9,724 |
| the compiler's library and the import stubs | `0x73A8DC` to `0x7656A0` | 688 |
| exception clean-up pieces | from `0x7656A0` | 1,330 |

The file names 507 classes in its run-time type information; 503 of them have a table of virtual methods. 45 singletons were found with the global that points to each.

What is known about the game's 9,724 functions:

| What is known | Functions | Share | Share of the code bytes |
|---|---|---|---|
| a name that says what the function is | 7,047 | 72.5 % | 86.9 % |
| of them: from the file's own tables, the mod's table, this project's notes and the texts | 1,620 | 16.7 % | 31.6 % |
| of them: from a reading of the function's code, plain (`code`) | 1,319 | 13.6 % | 5.1 % |
| of them: from a reading of the function's code, likely (`code?`) | 4,108 | 42.2 % | 50.2 % |
| no telling name, but what its code does is said in words (`read:` and `shape:` in the hints) | 2,666 | 27.4 % | 13.0 % |
| neither | 11 | 0.1 % | 0.1 % |
| tied to a class (counted across the rows above) | 2,909 | 29.9 % | 25.3 % |

Three quarters of the names come from a reading of the code by a language model. Section 4 says how far that reading was checked; a `code?` name is a lead, and no name at all was checked in the running game.

## 2. The files

| File | What it holds |
|---|---|
| [map/functions.tsv](map/functions.tsv) | one row a function: `address`, `size` in bytes, `kind` (zone), `name`, `source` (how the name or class was got), `class`, `used_by` (the class of every caller, when there is one), `callers` (how many functions call it directly), `found` (how it was found), `hints` |
| [map/classes.tsv](map/classes.tsv) | one row a class: its bases, the addresses of its tables of virtual methods with the offset inside the object, the number of slots, the number of functions tied to it |
| [map/data.tsv](map/data.tsv) | named data: the tables of virtual methods, the singletons' pointers, the data addresses that `src/sites.h` names |
| [map/symbols.txt](map/symbols.txt) | `name address f` and `name address l` lines, the form Ghidra's `ImportSymbolsScript` reads |
| [map/summary.txt](map/summary.txt) | the counts and the checks of the run |
| [map/names.tsv](map/names.tsv) | input: names given to functions by reading, each with the kind of its basis and one line of basis; a row of the kind `read` gives no name, only what the code does |
| [map/reading-task.txt](map/reading-task.txt) | the task the reader of the code was given, word for word |
| [map/slots.tsv](map/slots.tsv) | input, written by hand: names of virtual method slots that hold for a family of classes |

## 3. How far to trust a row

The `source` column says where a name or a class came from. The kinds differ in how much they are worth.

| `source` | What it means | Trust |
|---|---|---|
| `mod` | `src/sites.h` names this address; the mod calls or patches it | as the mod itself |
| `notes` | named from what this project's documents and source comments say outright about the address | as those notes |
| `notes?` | the same, where the role follows from the notes but is not stated outright | a lead |
| `texts` | named after the texts the function holds (file names, formats) and the mod's patch places inside it | says what the function deals with, not what exactly it does |
| `code` | named by a reading of the function's own code (the listing that `--read` writes) by a language model, where the reader held the code to show it plainly | in the trial and the samples of section 4 every such name fitted; many are plain descriptions of small helpers |
| `code?` | the same, where the reader held another reading possible | a lead: in the trial 17 of 21 fitted |
| `slot` | a slot of virtual methods named for a whole family of classes in `slots.tsv` | a lead |
| `field` | named only after the save file field it reads or writes | the field is right, the role is unknown |
| `label` | the function holds a text of the form `Class::Method` | good |
| `vmethod`, `deldtor`, `dtor`, `ctor`, `getter` | the class is read from the file's own tables: a slot of a table of methods, a deleting destructor, the destructor it calls on the object, a function that writes the class's table into the object it was given, a function that makes a singleton | the class is a fact; `Class::vf12` tells where the function belongs, not what it does |
| `object` | called on a singleton of this class by at least half of its callers | inferred |
| `member` | called by methods of this class on their own object, or on a member of a known class, by at least half of its callers | inferred |
| `shared` | one body that unrelated classes share (the linker folds equal functions) | a fact |

`object` and `member` mean "works on an object of this class or of one of its bases". They can be wrong.

When a function tied to a class gets a name by reading, the `source` column shows the kind of the name; how the class was got stays in the hints as `class by: vmethod (was CNpc::vf87)`.

Two kinds of hint say in words what a function's code does without naming it: `shape:` for functions of one to three instructions (written by the tool: "does nothing", "returns the field +14h of its object"), and `read:` for functions where the reader of the code could tell only the mechanics.

A class named `Single_ADDRESS` is a singleton whose class has no name in the file; the address is the global that points to it.

## 4. How it was checked

- **Finding the functions.** All 215 code places of `src/sites.h`, which the mod patches in the running game, fall on an instruction of a found function. Five decoding clashes were left, four of them in the hand-written routines of the compiler's library.
- **Classes from the file's tables.** The call rules were tried on the 135 functions that both the tables and the calls describe: all 135 agree.
- **Inferred classes.** They were compared by eye with about fifty places the mod knows (the renderer, the text drawer, sound, the car, scripts, doors). One fault was found this way and its cause removed: the first call of a deleting destructor is the destructor only when it is made on the object itself.
- **The checks themselves.** Six faults were put into the rules on purpose. The cross-check above noticed two of them and the mod's own names a third. Three went unnoticed, so the inferred classes are leads, not facts.
- **Names from the notes.** 758 functions that this project's documents and sources mention were named by reading those mentions; 75 got no name because the notes say nothing of their role. A random sample of 26 names was compared with the notes they came from, and all 26 fit.

- **Names from the code.** The tool wrote the code of every function still without a telling name as a listing with the known names, texts and numbers put in (`--read`); functions longer than 200 instructions as their first 50 instructions and an outline of the calls, texts and numbers. A language model read the listings in 63 parts and gave each function a name, a confidence and one line of basis ([map/reading-task.txt](map/reading-task.txt)). Two rounds: first the 3,014 functions about which something was already known, then, with the first round's names put in, the 4,594 about which nothing was.
  - Before the rounds, a blind trial: 40 functions already named from the notes, their names hidden. Of the 10 names the reader called plain, all 10 mean the same as the known name or fit it. Of the 21 it called likely, 17 do and 4 name another role. For 9 it gave only the mechanics.
  - After the rounds, 22 `code` names and 13 `code?` names were compared with their listings by hand. All 22 fit. In the 13 the mechanics fit, and in 3 of them the noun of the name is a guess the code does not show.
  - Every answer was checked by a script: each function of a part answered once, the name well-formed, no too general name without a class. 62 functions the tool learned to name itself in the meantime (deleting destructors) kept the tool's name.
  - What this does not cover: the second round read listings that carried first-round names, so a wrong name there can lead to another; and a name tells what the code does, which is not always what the authors meant by it.

Not done: no name here was checked by running the game, and the GOG executable was not mapped.

## 5. Names that give the story away

The published tables replace five words (names of people of the story inside class names and file names) by `SpoilerA` to `SpoilerD`; 158 rows of the function table are touched. A run of the tool on your own executable without `--mask` gives the real names.

## 6. Making the map again and adding to it

```
python3 tools/exemap.py DP.exe --out docs/technical/map --sites src/sites.h \
    --names docs/technical/map/names.tsv --slots docs/technical/map/slots.tsv
```

The tool needs the `capstone` Python module. `--mask FILE` replaces words in everything written (two columns: word, replacement). `--cards FILE` writes, for every function still without a telling name, what a reader needs to name it: its texts, the imported calls, the classes it calls and is called by. `--read FILE` writes the code of those functions as listings with the names put in (`--read-list FILE` picks the functions by address, `--read-max N` sets the length from which a function is written as an outline).

To add a name, add a row to `names.tsv`: the function's address, the name without the class, the kind of basis (`notes`, `notes?`, `texts`, `field`, `code` or `code?`) and one line that says where the name comes from. A later row for the same address replaces an earlier one. A row of the kind `read` with `-` for the name adds only its line to the hints. A function tied to a class gets the class put before the name. To name a slot for a whole family of classes, add a row to `slots.tsv`: the root class, the slot number, the name, the basis.

## 7. A few things the map made plain

- A singleton is the class template `CSingleton<T>`, derived from `T`, made on the first call of a 115-byte getter that every user calls: `CGame` at `0x40A320` (1,272 callers), `CRdData` at `0x4051F0`, `CEvCore` at `0x408960`, `CPhysicsCore` at `0x40E470`. The allocator they use is `0x404390`.
- The object lookup `0x6C5FD0` ignores the object it is called on and asks the table at `0x1481358` through `0x6C7780`.
- The game's own functions sit on 16-byte bounds; the library's do not. This is how the zones are told apart.
- `operator delete` is `0x74E82B` (the last call of the deleting destructors; 300 are found); the C++ frame handler is `0x74E9E9`.
- zlib 1.2.1 is built in: `inflate` at `0x7307C0`, its fast loop at `0x738E80`.
