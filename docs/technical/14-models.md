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
12. [Open questions](#12-open-questions)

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

Physics shapes (section 5) are simple solids tied to nodes; what the game does with each kind is not read. 30h bytes: centre, rotation as three angles, half size, then u32 kind 0..8 at +24h, the node the shape follows at +28h, a byte 0..2 at +29h.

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

What this does not do yet: new meshes, nodes or texture sets; weights painted in the editor (they come from the nearest original vertex, which is right for a reshaped figure and wrong for a limb moved far away); a new collision (`obj --collision` only writes it out); the strips it builds are 16 to 20 percent longer than the game's own.

`tests/test_xmd.py` runs the tool on a made-up model (the game's own are not in the repository): rebuild to the same bytes in every vertex layout, export and import with no change, an edited OBJ.

## 11. What the mod checks before the game sees a model

Since the game checks nothing ([9](#9-how-the-game-loads-and-draws-a-model)), a damaged or crafted model would make it read and write outside the file's memory. A mod's model is therefore looked over first (`src/xmdcheck.h`, called from the file loader in `src/modules/game_files.cpp`): if a rule fails, the log says which (`game files: the model … is not used: …`) and the game loads its own file.

The rules: the size in the header is the file's; counts in range; at most three weights; the stride of each stream is one the layouts give; every section in use lies inside the file, the kept ones inside the block before the indices; sections the game's models never have are absent (section 15 above all); names end; a node's parent comes before it; matrices and boxes are numbers; the palettes' running totals and counts are right and name existing nodes; each mesh has its palette, a node that exists, at least 3 indices, 1 to 65535 vertices, and the meshes cover the indices and vertices with no gap; every index is below its mesh's vertex count or FFFFh; every weighted bone byte is inside the mesh's palette; physics shapes name existing nodes; collision counts fit each other, the groups cover the triangles, every index and normal number is inside the vectors.

Every rule holds for all 3026 of the game's models. The same list exists in Python (`tools/xmd.py validate`); the two were run over the game's models and over 6000 damaged copies and gave the same verdict each time, the C++ one under the address sanitizer with no read outside the file. `tests/test_xmdcheck.cpp` has one damage for each rule.

Not judged: what the model looks like; the texture set numbers (the game checks those itself); positions and normals (only the graphics card reads them). Other kinds of files from mods are not looked over in this way yet.

## 12. Open questions

- `*.XNV`, the file beside 318 models: not read. It looks like a snapshot of memory with pointers to be fixed up.
- XMD2, the seven old files: not read. No place in the code that asks for them was found; the mod does not accept a replacement for them.
- Header +2Eh; the vertex flag bits other than 20h, 40h and 8000h; mesh flags 4000h, 8000h and the three highest; mesh +46h; the fifth slot of a texture set.
- The kinds 0..8 of a physics shape and its byte at +29h: counted, not named.
- The bits of the 64-bit collision attribute.
- Whether the game takes a model with more vertices or other strips than its own without trouble: nothing in the code read depends on the original counts, but **no changed model has run in the game yet**.
