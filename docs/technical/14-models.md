# 14. The 3D models: the XMD3 format, and how to change a model

Read from the loader and the drawing code of `DP.exe` 1.01b on 2026-12-27 and checked on every model of the PC version: `tools/xmd.py check` parses each of the 3026 XMD3 files and builds it again to the same bytes. A model changed with the tool has **not been loaded by the game yet**: what is below about the file is measured, what is below about the game taking a changed file is read from its code.

1. [Where the models are](#1-where-the-models-are)
2. [The file](#2-the-file)
3. [Nodes](#3-nodes)
4. [Meshes](#4-meshes)
5. [Indices](#5-indices)
6. [Vertices](#6-vertices)
7. [Palettes and weights](#7-palettes-and-weights)
8. [Collision and physics shapes](#8-collision-and-physics-shapes)
9. [How the game loads and draws a model](#9-how-the-game-loads-and-draws-a-model)
10. [Changing a model](#10-changing-a-model)
11. [What the mod checks before the game sees a model](#11-what-the-mod-checks-before-the-game-sees-a-model)
12. [The physics file (XNV)](#12-the-physics-file-xnv)
13. [The step of the cloth physics, and `ClothTiming`](#13-the-step-of-the-cloth-physics-and-clothtiming)
14. [Open questions](#14-open-questions)

## 1. Where the models are

The PC archives (`DPSerial.001`..`003`, read by `tools/dpserial.py`) hold 3033 files `*.XMD`: 3026 in the format XMD3 and 7 of an older one, XMD2, in `UPDATA/ZZZ`; the game's code names none of those seven by its number, and its loader reads only the XMD3 layout. Every model is wrapped in the archive's own packing (XZP1), which `dpserial.py extract` removes.

| Folder | Models | What |
|---|---|---|
| `UPDATA/BG` | 1110 | areas: ground, buildings, rooms, 495 trees, clouds |
| `UPDATA/CHARA/01_PL` | 68 | the player's figures (`CPL0111` is York in his first suit), each suit a model |
| `UPDATA/CHARA/02_NM`, `03_NF`, `04_NC` | 46, 56, 9 | men, women, children |
| `UPDATA/CHARA/05_EN` | 25 | enemies |
| `UPDATA/CHARA/06_MB` | 20 | more figures of men, women and children (`CMC`, `CMF` …) |
| `UPDATA/CHARA/07_AN` | 17 | animals |
| `UPDATA/CHARA/08_IT` | 583 | things held, picked up, eaten |
| `UPDATA/CHARA/09_WP` | 73 | weapons |
| `UPDATA/CHARA_FIELD` | 73 | a second set of people's figures under the same names |
| `UPDATA/OBJECT/01_OGE` | 478 | things of the areas |
| `UPDATA/OBJECT/02_OBL` | 81 | buildings |
| `UPDATA/OBJECT/03_OCA` | 63 | cars |
| `UPDATA/OBJECT/04_OTR`, `05_OFE`, `06_ODR` | 33, 192, 66 | trees, street furniture (benches and the like), doors |
| `UPDATA/MENU`, `SCENE`, `EFFECT`, `LIGHT` | 12, 10, 9, 1 | menu things, scene-only models, effect shapes, the lamp's cone |

A model has no textures inside. Its meshes name **texture sets by number** in the pack the model is drawn with: its own `*.XPC` of the same name, or the area's shared pack. An XPC set has five slots (colour, `_N` normal, `_S` specular, `_E` environment, one more). 318 models have a file `*.XNV` beside them (not read here, see [12](#12-open-questions)); the motions are separate files (`*.XAM`).

Units: a person is about 17 units tall. The game is left-handed: X to the right, Y up, Z forward.

## 2. The file

Little-endian. A header of B0h bytes, then the sections, each at the offset the header gives (counted from the start of the file).

| Offset | Type | What |
|---|---|---|
| +00 | char[4] | `XMD3` |
| +04 | u32 | size of the file |
| +08 | u32 | indices in all |
| +0C | u32 | vertices in all |
| +10 | u32 | a triangle count nothing in the game reads: the sum of (indices of a mesh − 2), in 47 files the sum of (indices − 2) / 3 |
| +14 | u32 | collision vectors (points and normals together) |
| +18 | u32 | collision indices (three a triangle) |
| +1C | u32 | collision attribute words (five a triangle) |
| +28 | u16 | texture set names |
| +2A | u16 | nodes (1..255) |
| +2C | u16 | meshes |
| +2E | u16 | 0 or 8000h, meaning unknown |
| +32 | u16 | vertex flags: 20h a colour in every vertex, 40h a second texture coordinate, 8000h the newer kind of file (with palettes); other bits are set in some files and their meaning is unknown |
| +34 | u8 | most weights a vertex has: 0 a rigid model, 1..3 a skinned one |
| +35 | u8 | body type 0..5; by the files: 1 men and the player, 2 and 3 women, 4 children, 5 the biggest enemies |
| +37 | u8 | physics shapes |
| +38 | u8 | collision groups |
| +39 | u8 | bytes of a vertex in stream 0 |
| +3A | u8 | bytes of a vertex in stream 1 |
| +3C | float[7] | the model's box: centre, half size, radius |
| +5A | u16 | palettes |
| +5C | u32 | palette entries in all |
| +64 | u32[19] | the offsets of the sections |

The sections in use, in the order they lie in the file:

| No. | What | Record |
|---|---|---|
| 0 | names of the texture sets the model uses, in alphabetical order | 16 bytes |
| 1 | nodes | 90h |
| 2 | meshes | 50h |
| 5 | physics shapes | 30h |
| 6 | collision groups | 10h |
| 7 | collision vectors | 12 |
| 8 | collision indices | u16 |
| 9 | collision attributes | 5 × u16 a triangle |
| 17 | palettes | 50h |
| 10 | indices | u16 |
| 11 | vertex stream 0 | +39h bytes |
| 12 | vertex stream 1 | +3Ah bytes |

Every section starts on a 16-byte boundary but stream 0, which follows the indices at once. An empty section has offset 0. Sections 3, 4, 13, 14, 16 and 18 are 0 in every file. Section 15 is 0 in every file too, and must be: the game takes that field for a ready pointer.

Two models (both copies of `CNM0512`) are of an older kind: vertex flags without 8000h, no palettes (a bone byte is a node number), four more bytes in stream 1 and no alignment before it. The tool reads and rebuilds them as well.

The header's box is the box around the meshes' boxes in about three models of four; in the rest it is a little larger (figures with cloth and chains).

## 3. Nodes

The skeleton and every other named place of the model. 90h bytes:

| Offset | Type | What |
|---|---|---|
| +00 | char[15] | name |
| +0F | u8 | parent, FFh for none; a parent always comes before its children |
| +10 | float[16] | the node's matrix in its parent, 4x4, row vectors (the move is in the fourth row) |
| +50 | float[16] | the inverse of the node's matrix in the model (the bind pose) |

The second matrix is the inverse of the product of the first ones along the chain of parents: so it is for 51702 nodes of the game's models; 273 differ by more than rounding and 3 cannot be inverted. In a skinned model (header +34h not 0) the loader multiplies the inverse matrices by 0.01: the weights are percent (see [7](#7-palettes-and-weights)).

## 4. Meshes

A mesh is one draw call: a run of indices, a run of vertices, a texture set and the way to blend. 50h bytes:

| Offset | Type | What |
|---|---|---|
| +00 | char[14] | name |
| +0E | u16 | number of the texture set in the pack the model is drawn with, FFFFh for none (the game checks it against the pack, `0x6B5660`) |
| +10 | s16 | −1 in every file |
| +12 | s16 | the node a rigid mesh hangs on, −1 for none |
| +14 | u32 | flags, below |
| +18 | float[7] | box of the mesh's vertices as stored: centre, half size, radius (the length of the half size) |
| +34 | u32 | indices |
| +38 | u32 | vertices (1..65535) |
| +3C | u32 | first index |
| +40 | u32 | first vertex |
| +44 | u8 | palette |
| +45 | u8 | weights a vertex of this mesh has, 1..3 |
| +46 | u8 | 0; 1 in three files |

The meshes take the indices and the vertices one after another with no gaps: each begins where the one before ended.

Flags:

| Bits | What |
|---|---|
| 0..3 | blending: 0 alpha test (reference F0h), no blending; 1, 5, 6 opaque; 2, 7 alpha blending; 3, 8 additive; 4 subtractive |
| 800h | does not write depth |
| 3000h | level of detail 0..3 (0 the finest). The levels of a model are **separate meshes** in one file; the mesh names carry the same number (`_1xx_`, `_2xx_` …) |
| 20000000h | two-sided |
| 10h, 40h, 100h, 200h, 20000h | by the names of the meshes that have them: skinned, normal map, specular map, environment map, a face |
| 10000000h, 40000000h, 80000000h | go with `NSR`, `NMRG`, `NOMR` in mesh names; what they change is not read |
| 4000h, 8000h | in area models; not read |

## 5. Indices

16-bit, **triangle strips**. FFFFh in the file ends a strip and begins the next. Triangle k of a strip is (s[k], s[k+1], s[k+2]), with the last two swapped when k is odd; a triangle's front is the side from which, in the file's coordinates, cross(b − a, c − a) points along the normal.

An index counts from the mesh's first vertex. The loader (`0x6B0AE0`) replaces each FFFFh by repeated indices (degenerate triangles), keeping the winding, since the game draws a mesh as one strip:

`DrawIndexedPrimitive(TRIANGLESTRIP, base vertex = first vertex, 0, vertices, first index, indices − 2)`.

## 6. Vertices

Two streams. The first holds what moves with the bones, the second what the lighting needs.

Stream 0, by the kind of model:

| Kind | When | Layout | Bytes |
|---|---|---|---|
| A | +34h is 0 (rigid) | float3 position, half2 texture coordinate, 4 bytes: the bone, then zeros | 20 |
| B | skinned, +39h is 24 | float3 position, half2 texture coordinate, 4 bone bytes, 4 weight bytes | 24 |
| C | skinned otherwise | half4 position (w is 0), half2 texture coordinate, 4 bone bytes, 4 weight bytes | 20 |

Stream 1: half3 normal, half3 tangent (the direction in which the first texture coordinate grows), then a half2 second texture coordinate if the vertex flags have 40h, then a colour (D3DCOLOR; grey with alpha 255 in the game's models) if they have 20h: 12, 16 or 20 bytes.

"half" is the 16-bit float. The positions are in the model's own space, in the bind pose. Texture V counts from the top.

The declaration tables are built in `0x6E5A70`; which of them a model gets is decided in `0x6DFF70` (kind) and `0x6E6CB0` (the two flag bits).

## 7. Palettes and weights

A bone byte of a vertex is not a node number. It is a place in the **palette** of the vertex's mesh, and the palette gives the node: a model can so have up to 255 nodes while one mesh uses at most 76 of them.

Palette, 50h bytes: u16 first (the running total of the entries of the palettes before it), u16 count (1..76), then the node numbers, the rest filled with FFh.

Weights are **percent**, 0..100, and add up to 100 (two files reach 356 in a few vertices). A bone byte whose weight is 0 can hold anything. A rigid model (kind A) has one bone byte and no weights.

## 8. Collision and physics shapes

A model can carry the triangles the world collides with (area models, buildings, big things):

- **Vectors** (section 7): 12 bytes, three floats. Points and triangle normals lie in one pool.
- **Indices** (section 8): three u16 a triangle, into the vectors.
- **Attributes** (section 9): five u16 a triangle. The first four are one 64-bit attribute of the surface, the fifth is the number of the triangle's normal among the vectors.
- **Groups** (section 6): 10h bytes: s16 −1, u16 0, u32 indices, u32 first index, u32 first attribute word. The groups cover all triangles one after another.

Physics shapes (section 5) are simple solids tied to nodes. From them the game builds the PhysX bodies of the loose parts of a figure or a thing (coat tails, tie, hair, a breakable prop): one body for each node that has shapes, up to 32 shapes a body, kind 0 a box, 1 a sphere, 2 a capsule (`FUN_00713FA0`); how the bodies are joined and how heavy they are comes from the file beside the model ([12](#12-the-physics-file-xnv)). 30h bytes: centre, rotation as three angles, half size, then u32 kind 0..8 at +24h, the node the shape follows at +28h, a byte 0..2 at +29h.

## 9. How the game loads and draws a model

The loader is `0x70BD20`. It keeps everything before section 10 as one block of memory, copied as it is, and turns the 19 offsets into pointers by adding the block's address; the indices and both vertex streams go into Direct3D buffers. Nothing is checked: a count sizes a buffer, a mesh's palette number and a palette's node numbers index arrays. The game's own files are consistent, so it never mattered.

A mod's file with the name of a game file replaces it ([04, section 7.4](04-fixes-input-world-gameplay.md#74-game-files-by-name)); for a model that means a file `NAME.XMD`, **unpacked** (beginning with `XMD3`, as `tools/xmd.py` writes it), in the mod's folder.

## 10. Changing a model

```
python3 tools/dpserial.py --exe DP.exe --arch GAME_FOLDER extract OCA20111.XMD
python3 tools/xmd.py info OCA20111.XMD
python3 tools/xmd.py obj OCA20111.XMD car.obj --lod 0
    (Blender: File > Import > Wavefront; change the shape; File > Export > Wavefront, with normals and UVs, object names kept)
python3 tools/xmd.py import OCA20111.XMD car_edited.obj out/OCA20111.XMD
python3 tools/xmd.py validate out/OCA20111.XMD
```

and `out/OCA20111.XMD` goes into `UltimateFix\mods\<your mod>\`.

- `obj` writes one object a mesh, named `m<index>_<mesh name>`. `import` replaces the geometry of exactly the meshes whose objects it finds; a mesh left out of the OBJ stays as it was. Without `--lod` all levels of detail are written, lying on top of each other; a change to the finest level does not change the coarser ones, which the game shows from a distance.
- Taken from the OBJ: positions, texture coordinates, normals (worked out from the triangles if the file has none), triangles. The number of vertices and triangles may change; a mesh holds at most 65535 vertices.
- Worked out: tangents, the strips, the boxes of the meshes and of the model, all counts and offsets.
- Kept from the original: the bone and the weights of a vertex (a new vertex takes them from the nearest vertex of the same mesh in the original; among several at one place, from the one with the nearest texture coordinate and normal), vertex colours and second texture coordinates by the same rule, texture sets, flags, nodes, palettes, collision, physics shapes.
- `gltf` writes the meshes with the skeleton and the weights (glTF 2.0) for looking at a figure with its bones. It is an export only.
- The OBJ and glTF files are right-handed: Z is negated and the winding turned, which is what Blender expects.

**More triangles without an editor: `smooth`.**

```
python3 tools/xmd.py smooth CPL0111.XMD out/CPL0111.XMD [--levels N] [--lod N] [--only TEXT] [--flat] [--halves]
```

Every triangle of the nearest level of detail becomes four, cut at the middles of its edges. The vertices of all chosen meshes that lie at one point are taken as one place, and the places with their triangles as the control mesh of one Loop subdivision surface; a middle then leaves its straight edge by as much as that smooth surface rises over its own chord between the edge's two ends. Outlines get rounder; every original vertex stays where it was, so the figure keeps its shape, its seams and its texture layout. `--levels 2` does it twice (sixteen triangles for one).

What stays sharp:

- an edge where the model's own normals say so (the two triangles on it use normals more than 30 degrees apart at one end), an edge where the surface folds by more than 60 degrees (a cuff, the end of a sleeve: the normals there are often soft although the shape is not), and an edge where the surface ends. A line of such edges is rounded along itself only (a ring of twelve points becomes a rounder ring in its own plane);
- a point where such a line turns by more than 60 degrees, or where three or more sharp edges meet: it is a corner, and the edges between two corners stay straight;
- with `--only`, every place that a mesh left alone also uses, and every edge between two such places: the two meshes stay closed.

Three limits on a middle, each added after what the hero's model showed: it does not slide along its own edge (its texture coordinates and weights are those of the edge's middle, a slide would smear the texture); it leaves the edge by a fifth of the edge's length at most (a quarter circle needs 0.207; without the limit a short edge between long ones was thrown about); and it is pulled back, by halves, wherever a new triangle would lean more than 78 degrees away from the triangle it was cut from (thin triangles between two lines that are rounded differently turn over: a made-up flange in the tests shows it, and on the hero's model the rule holds back 447 points in two levels).

A new vertex gets the mean of its two ends for texture coordinates, normal, tangent and colour, and the two ends' bones with their weights joined (the heaviest the mesh has room for, made to add up to 100), so it bends with the figure like the edge it lies on.

Two simpler schemes were tried first and are not in the tool. Moving a middle onto the curve that the normals at the two ends describe (the edge curve of a PN triangle) rounds only along the normals: the rim of the hero's ear, whose points carry normals that look sideways, kept its angular outline even after two levels. The surface that passes exactly through every original vertex (the control mesh corrected until it does) rounds more, and waves between unevenly spaced points: the sleeves came out rippled.

Positions. A skinned model of kind C keeps positions as 16-bit numbers: at the height of a figure's head (16 to 32 units) they lie on a grid of 1/64 of a unit, which is more than the refinement moves a point (a median of 0.004 units on the hero's model), and the new points near the eyes came out as steps. So `smooth` first rewrites such a model with 32-bit positions (kind B: `+39h` becomes 24 and the first stream four bytes a vertex longer). The game picks the vertex declaration by that byte alone (`0x6DFF70`), and six of its own figures of the same body type are of kind B. `--halves` keeps kind C.

On the hero's first suit: 13,431 triangles become 53,724 and the file grows from 0.57 to 1.63 MB (two levels: 214,896 triangles, 5.4 MB); of the 22,488 new points of one level 20,104 leave their edge, by a median of 0.004 units and 0.098 at most, 431 of them (1.9 %) at the limit. Run over all 3026 models of the game, one level: 3010 results pass the mod's check and are rebuilt to the same bytes; 12 (trees and one area) are turned down by the tool because a mesh would pass 65534 vertices, 4 have no mesh of the nearest level. The run also found what a made-up test had not: vertices that no triangle uses, and triangles with no area (two corners at one point) whose third edge belongs to nothing else. **In the game:** On 2026-12-27 the game (Steam, 1.0.3) loaded the hero's model refined at two levels from a mod (log line `game files: UPDATA/CHARA/01_PL/CPL011/CPL0111.XMD from ... (5405600 bytes)`) and drew it: a screenshot of the head in profile shows the rounded ear, no fault visible. In the open world the log gives 111 to 142 frames a second with the 3D scene at 7680x4320 on that machine, 1.7 to 2.0 million triangles a frame; the same place without the mod was not measured. Motion, the coat's physics and scenes have not been looked at. What it cannot do: add detail that the model does not have (it rounds, it does not sculpt), and the textures stay as they are.

What this does not do yet: new meshes, nodes or texture sets; weights painted in the editor (they come from the nearest original vertex, which is right for a reshaped figure and wrong for a limb moved far away); a new collision (`obj --collision` only writes it out); the strips it builds are 16 to 20 percent longer than the game's own.

`tests/test_xmd.py` runs the tool on a made-up model (the game's own are not in the repository): rebuild to the same bytes in every vertex layout, export and import with no change, an edited OBJ.

## 11. What the mod checks before the game sees a model

Since the game checks nothing ([9](#9-how-the-game-loads-and-draws-a-model)), a damaged or crafted model would make it read and write outside the file's memory. A mod's model is therefore looked over first (`src/xmdcheck.h`, called from the file loader in `src/modules/game_files.cpp`): if a rule fails, the log says which (`game files: the model … is not used: …`) and the game loads its own file.

The rules: the size in the header is the file's; counts in range; at most three weights; the stride of each stream is one the layouts give; every section in use lies inside the file, the kept ones inside the block before the indices; sections the game's models never have are absent (section 15 above all); names end; a node's parent comes before it; matrices and boxes are numbers; the palettes' running totals and counts are right and name existing nodes; each mesh has its palette, a node that exists, at least 3 indices, 1 to 65535 vertices, and the meshes cover the indices and vertices with no gap; every index is below its mesh's vertex count or FFFFh; every weighted bone byte is inside the mesh's palette; physics shapes name existing nodes; collision counts fit each other, the groups cover the triangles, every index and normal number is inside the vectors.

Every rule holds for all 3026 of the game's models. The same list exists in Python (`tools/xmd.py validate`); the two were run over the game's models and over 6000 damaged copies and gave the same verdict each time, the C++ one under the address sanitizer with no read outside the file. `tests/test_xmdcheck.cpp` has one damage for each rule.

Not judged: what the model looks like; the texture set numbers (the game checks those itself); positions and normals (only the graphics card reads them). The physics file beside a model is looked over too ([12.5](#125-changing-a-file-and-what-the-mod-checks)). Other kinds of files from mods are not looked over in this way yet.

## 12. The physics file (XNV)

Read from the code of `DP.exe` 1.01b and counted over the game's 318 files on 2026-12-27 (`tools/xnv.py --stats`). **Nothing of this section was run in the game.** PhysX is version 2.8.1; its structures are named by the type names the game's own code carries (`NxSphericalJointDesc`, `NxRevoluteJointDesc`, `NxDistanceJointDesc`, `NxD6JointDesc`, `NxActorDesc`, `NxBodyDesc`), the names of the fields inside them are taken from the library's headers by memory and fit by type and order only.

An XNV lies beside a model and says how the model's physics bodies behave: weight, what they collide with, the joints that hold them, extra links between them. The shapes of the bodies are in the model (section 5, [8](#8-collision-and-physics-shapes)); the XNV has no geometry.

### 12.1 The file

Always 64280 bytes (FB18h): a header of 28h bytes and three tables of 220 records.

| offset | size | content |
|---|---|---|
| 0000h | 28h | header |
| 0028h | 220 × 34h | table 1: a body record for each model node |
| 2CD8h | 220 × 78h | table 2: a joint record for each model node |
| 93F8h | 220 × 78h | table 3: links between any two bodies |

The game places the tables by the count in the header (table 2 = table 1 + count × 34h, table 3 = table 2 + count × 78h; `FUN_00713E60`) and never looks at the file's size.

**A record's place in tables 1 and 2 is the number of the model's node.** The game takes the node number from a physics shape of the model (shape byte +28h) and multiplies. The names written in the records are never read. Only nodes with a physics shape get a body, so only their records are read: 10362 body records of 70000 in the game's files.

Header:

| off | type | content |
|---|---|---|
| +00 | char[16] | model name. Read only to tell three models apart (`CNM1611.XMD`, `CNF0711.XMD`, `CNM1311.XMD`: their bodies are built far away from the world's origin) |
| +10 | f32 | 1.5 in all files; not read |
| +14, +16 | u16, u16 | not read |
| +18 | u32 | 0 or a number that looks like a left-over pointer; not read |
| +1C | f32 | inertia scale for bodies without one of their own; below 1.0 the game takes 1.0 |
| +20 | u32 | records a table: 220 |
| +24 | u32 | 220; not read |

### 12.2 Bodies and joints

Table 1, a body (34h), read in `FUN_00713FA0`:

| off | type | content |
|---|---|---|
| +00 | char[20] | the node name the record was written for (not read); `NONORD` marks a free slot |
| +14 | s32 | −1; not read |
| +18 | u32 | a number of the authoring tool (200 for nearly all cloth bodies); not read |
| +1C | f32 | the body's own inertia scale, used when flag 10000h is set: the body's inertia tensor is multiplied by it |
| +20 | u32 | flags: 8h no gravity (mostly hair); 80h continuous collision for a box body; 10000h own inertia scale; 20000h copied into the body's flag word, reader not found; 2000h set in many records, never tested |
| +28 | f32 | density (`NxActorDesc.density`): 10, 1, 2 mostly; 0.01 to 150 in the records read |
| +2C | u32 | collide mask: which classes of bodies this one meets (below) |
| +24, +30 | u32 | 0; not read |

Collision classes. Every body gets a class from the **model's** node name (`FUN_0071B2A0`): a name beginning `N_` or `NT_` is a bone (20000h) with a part bit: HEAD 40000h, BODY 80000h (BODY1 4000h, BODY3 8000h), ARM 100000h, HAND 200000h, LEG 400000h, FOOT 800000h, HIP 1000000h, HAIR 2000000h, L1 4000000h, L2 8000000h, R1 10000000h, R2 20000000h, NECK 40000000h, other bones 10000h; any other name gets 4h. Two bodies collide when the class of one meets the collide mask of the other. A jacket tail has the mask D080000h: body, hip and the two parts of the left leg; the tie 1080000h: body and hip; bones have 0.

Not in the file: the material; damping and solver settings (linear damping 0, angular 0.05, 4 solver iterations for every body); which bodies the animation drives. That last goes by the node name: a body whose node name has `N_` or `NT_` in its first four characters is moved with its bone, the others are left to the physics.

Table 2, a joint (78h): for every body, the joint to the body of the nearest ancestor node that has one. Limits are in degrees.

| off | type | name in `tools/xnv.py` | used by type | content |
|---|---|---|---|---|
| +00 | char[32] | name | | not read |
| +20 | u32 | type | | 8 spherical, 9 revolute (a hinge), 10 a locked joint that can break, 11 distance. The code also knows 0, 1, 2, 4 to 7; no record the game reads uses them |
| +28 | u32 | id | | kept as a 16-bit number in the joint; reader not found |
| +30, +34 | f32 | max_distance, min_distance | 11, table 3 only | longest and shortest distance |
| +38 | f32 | twist_damper | 8 | damper of the twist spring |
| +3C, +40 | f32 | twist_low, twist_high | 8 | twist limits |
| +44 | f32 | swing | 8 | swing limit |
| +48 | f32 | swing_spring | 8, 9, 11 | type 8: swing spring × 10; types 9 and 11: the joint's spring as written |
| +4C | f32 | twist_spring | 8 | twist spring × 50 |
| +50, +54 | f32 | hinge_low, hinge_high | 9 | the hinge's limits |
| +58 | f32 | joint_spring | 8 | joint spring × 50 |
| +5C | f32 | swing_damper | 8, 11 | type 8: swing damper × 12; type 11: the spring's damper |
| +60 | f32 | spring_target | 10, 11 | type 11: the spring's rest length; type 10: what breaks the joint (force = value / 10, torque = value × 10) |
| +64, +68 | s32 | node_a, node_b | table 3 only | the two bodies, by node number |
| +70 | u32 | enabled | table 3 only | a link is used when this is not 0 |
| +74 | f32 | projection | 8, 9, 11 | types 8 and 9: the distance at which the joint is pulled back together; type 11 in table 2: the longest distance |
| +24, +2C, +6C | | | | not read |

A spring that is 0 is off. The multipliers of type 8 are constants in the code (`FUN_006F10B0`), and **the hero gets other ones**: for the player's figure (unless the parent body is the tie) the swing spring is × 80, the joint spring × 25, the twist damper × 15, the swing damper × 20.5. So the same record gives the hero's coat a swing spring eight times as stiff as anybody else's.

Table 3, a link: the same record. The game walks the first 200 slots and takes those with +70 not 0; the two bodies are named by node number at +64 and +68, a link whose node has no body is skipped. 2443 links in 145 files, of type 11 (1881) or 8 (562): in the hero's first suit each jacket tail is tied to its neighbour by a distance link.

### 12.3 Which file a model gets

A model does not find its XNV by itself; the code that sets the model names it:

- things, by the third column of `ITM_LIST.SRL` (72 of 791 rows name one);
- characters, by name: the model's name with `.XNV`;
- the hero's suits, by three tables of 41 rows in the program (model, texture pack, XNV): rows 0 to 9 pair `CPL011x.XMD` with `CPL011x.XNV`, rows 10 to 19 `CPL021x.XMD` with `CPL011x.XNV`, rows 20 to 29 `CPL013x.XMD` with `CPL013x.XNV`, the rest their own;
- residents' changes of clothes, from a table that was not read;
- a few fixed ids in the code of single objects.

Without an XNV no bodies are built at all (`FUN_00713E60` does nothing with no file).

### 12.4 Files that do not fit their model

Because the game goes by the node number alone, a file written for another node order gives bodies the wrong records. `tools/xnv.py --stats` compares every file with the model of the same name: in 44 of the 318 files at least one node with a physics shape sits under a record that carries another node's name. The plainest case is the ten identical files `CPL0131.XNV` to `CPL013A.XNV`: the model has physics shapes on 22 jacket nodes, 6 tie nodes and 12 hair nodes, the file has no record for any of them, so these 40 bodies read records written for bones (density 10, limits of ±180 degrees, springs of 50000, no damper, no links), where the first suit gives its jacket density 1 or 2, limits of ±60 and 90 degrees, springs of 2 to 400 and a damper. This is a reading of the files; what it looks like in the game was not checked.

### 12.5 Changing a file, and what the mod checks

`tools/xnv.py`:

- `xnv.py FILE.XNV` prints the header, the records the game reads and the links in use (with the model beside the file it marks the nodes that have shapes); `--named` and `--all` print more; `--stats DIR` counts every field over a folder.
- `xnv.py set IN.XNV OUT.XNV body.PR_JK011.density=1 joint.13.swing_spring=4` writes a changed copy. A record is named by its number (for bodies and joints: the model node's number) or by the name written in it.
- `xnv.py validate FILE-or-DIR` applies the mod's rules.

The changed file goes into a mod under the game's own path and name, like a model ([10](#10-changing-a-model)). **No changed XNV has run in the game yet.**

The game trusts the file as it trusts a model, so a mod's XNV is looked over first (`XnvProblem` in `src/xmdcheck.h`): the size is 64280 bytes and the count 220; the header's inertia scale, every density and every inertia scale in use is a number from 0 to a million; every joint, and every link in use, is of type 8 to 11 and its values are numbers no larger than a billion. A file that fails is not given to the game (`game files: the physics file … is not used: …`), the game's own is loaded. All 318 of the game's files pass (they do hold numbers that are not numbers, but only in places the game does not read). The same list is in `xnv.py validate`; the two gave the same verdict on 600 damaged copies. `tests/test_xmdcheck.cpp` has a damage for each rule.

## 13. The step of the cloth physics, and `ClothTiming`

Read from the code; what follows about speeds is arithmetic on it, **not a measurement in the game**.

Each figure simulates in a PhysX scene of its own kind: the hero in scene 10, residents in 1 to 18, enemies in a few of them in turn; scene 0 is the world (cars, props). Once a frame, for every scene:

1. `FUN_006EAE20(scene, steps, number)` calls `NxScene::setTiming(longest step, most steps, method)`. In scenes and events every scene gets steps of 1/60 s, as many as the frame was long (1 up to a frame of 1.5 sixtieths, then 2, 3, at most 4). **In free play scenes 1 to 19 get one step of 1/30 s**, whatever the frame rate; scene 0 keeps 1/60 s.
2. `FUN_0040B850` calls `simulate` with the frame time, but the game's frame time is in sixtieths of a second and is passed as seconds, capped at 1/15: a frame time in sixtieths is about 1, so PhysX is always told that 1/15 s went by. How far a scene goes is therefore decided by the step and the step count alone.

So in free play a figure's cloth goes through 1/30 s for every frame shown: real time at 30 frames a second, twice as fast as the figure that drags it at 60, four times at 120. In scenes it is right at 60 and below, too fast above. The bodies that follow the animation are moved by the whole distance their bone went since the last frame, so the faster the frame rate, the smaller the pull the cloth sees in each of its (too long) steps: coat tails that settle too fast and swing too little.

`[Experimental] ClothTiming=1` (menu: "Clothes physics in real time", off by default, needs a restart). The mod stands at the two calls of `FUN_006EAE20`; after the game has set a scene's timing it asks the scene what it got, and for scenes 1 to 19, when the steps would carry the scene further than the frame lasted, sets the frame's own length instead, in as few equal steps as keep each no longer than the game's (`src/clothstep.h`). A step is never longer than the game's and never shorter than 1/240 s; at 30 frames a second nothing changes; scene 0, and with it the cars, is not touched. The log says `cloth timing: scene N: the game set … the frame lasted …` for the first eight changes. The rule is tested on the host (`tests/test_scriptfix.cpp`); **how the cloth looks with it has not been seen in the game**, and steps of changing length may make it less calm than fixed ones.

## 14. Open questions

- XMD2, the seven old files: not read. No place in the code that asks for them was found; the mod does not accept a replacement for them.
- Header +2Eh; the vertex flag bits other than 20h, 40h and 8000h; mesh flags 4000h, 8000h and the three highest; mesh +46h; the fifth slot of a texture set.
- The kinds 3..8 of a physics shape and its byte at +29h: counted, not named.
- In the physics file: who reads the body flag 20000h and a joint's 16-bit number; what the bits 1h, 8h, 20h and 40h of a body's collide mask meet; the table of the residents' changes of clothes (resource 39F0h); how PhysX treats the rest of the 1/15 s it is told each frame.
- Ten of the hero's suits (`CPL0131.XNV` to `CPL013A.XNV`) carry no records for the jacket and the tie ([12.4](#124-files-that-do-not-fit-their-model)): what that looks like in the game was not checked.
- The bits of the 64-bit collision attribute.
- Whether the game takes every model with more vertices or other strips than its own without trouble: nothing in the code read depends on the original counts, and one changed model has run (the hero's, sixteen times the triangles, 32-bit positions, new strips: [section 10](#10-changing-a-model)). A model changed through OBJ `import`, a rigid model and a level have not.
