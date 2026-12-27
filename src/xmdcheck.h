// A model file (XMD3) looked over before the game gets it.
//
// The game's own loader (FUN_0070BD20) and its drawing code trust a model completely: the table of section offsets is added to the
// file's address as it stands, counts from the header size the buffers, a mesh's palette number and a palette's node numbers index
// arrays, and section 15 is taken for a ready pointer. The game's own 3026 models are consistent, so nothing ever checked them.
// A model that comes from a mod is somebody else's file: one wrong number in it would make the game read or write outside the
// file. So a mod's model reaches the game only when everything the game uses without looking is in range.
//
// The rules are the format's (docs/technical/14-models.md), and every one of them holds for each of the game's own models
// (tools/xmd.py `validate` is the same list in Python; both were run over all 3026 and over thousands of damaged copies and
// agree). What is not judged: what the model looks like, its texture set numbers (the game checks those itself, FUN_006B5660),
// vertex positions and normals (only the graphics card reads them).
//
// No allocation, no library call: the file is only read.
#pragma once
#include <stdint.h>

namespace ufx {
namespace xmdcheck {

inline uint16_t R16(const uint8_t* p) { return (uint16_t)(p[0] | (p[1] << 8)); }
inline uint32_t R32(const uint8_t* p) { return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24); }
// A 32-bit float that is a number (not infinite, not a NaN).
inline bool Finite(const uint8_t* p, int count) {
    for (int i = 0; i < count; ++i)
        if ((R32(p + i * 4) & 0x7F800000u) == 0x7F800000u) return false;
    return true;
}
inline bool Ends(const uint8_t* p, int n) {
    for (int i = 0; i < n; ++i)
        if (!p[i]) return true;
    return false;
}

constexpr uint32_t kHead = 0xB0, kNode = 0x90, kMesh = 0x50, kShape = 0x30, kGroup = 0x10, kPalette = 0x50, kName = 0x10;
constexpr uint32_t kPaletteMost = kPalette - 4;  // node numbers a palette record holds

}  // namespace xmdcheck

// Null when the model may be given to the game; otherwise what is wrong with it (for the log).
inline const char* XmdProblem(const uint8_t* d, uint32_t n) {
    using namespace xmdcheck;
    if (!d || n < kHead) return "shorter than a model's header";
    if (d[0] != 'X' || d[1] != 'M' || d[2] != 'D' || d[3] != '3') return "not an XMD3 model";
    if (R32(d + 4) != n) return "the size in the header is not the file's";

    const uint32_t nidx = R32(d + 8), nvert = R32(d + 0xC), ncv = R32(d + 0x14), nci = R32(d + 0x18), nca = R32(d + 0x1C);
    const uint32_t nmat = R16(d + 0x28), nnode = R16(d + 0x2A), nmesh = R16(d + 0x2C);
    const uint32_t vf = R16(d + 0x32), skin = d[0x34], nshape = d[0x37], ngroup = d[0x38], s0 = d[0x39], s1 = d[0x3A];
    const uint32_t npal = R16(d + 0x5A), npalAll = R32(d + 0x5C);
    const bool old = !(vf & 0x8000);  // two of the game's models are of an older kind: no palettes, bone bytes are node numbers

    if (skin > 3) return "more than three weights a vertex";
    if (d[0x35] > 5) return "an unknown body type";
    if (d[0x36] || d[0x3B] || R16(d + 0x30) || R16(d + 0x58) || R32(d + 0x60)) return "a reserved header field is not zero";
    if (!Finite(d + 0x3C, 7)) return "the model's box is not a number";
    if (nnode < 1 || nnode > 255) return "the number of nodes is out of range";
    if (nmesh < 1 || nmat < 1) return "no meshes or no texture sets";
    if (nidx > 0x7FFFFFFu || nvert > 0x7FFFFFFu || ncv > 0xFFFF || nci > 0x7FFFFFFu || nca > 0x7FFFFFFu) return "a count is out of range";

    // the vertex layouts the game has declarations for (FUN_006E5A70) and how it picks one (FUN_006DFF70, FUN_006E6CB0)
    if (skin == 0 ? s0 != 20 : (s0 != 20 && s0 != 24)) return "the first vertex stream has an unknown size";
    const uint32_t need1 = 12 + ((vf & 0x40) ? 4 : 0) + ((vf & 0x20) ? 4 : 0);
    if (s1 < need1 || s1 > 24) return "the second vertex stream has an unknown size";
    if (old ? npal != 0 : npal < 1) return "palettes do not fit the model's kind";

    uint32_t sec[19];
    for (int i = 0; i < 19; ++i) sec[i] = R32(d + 0x64 + i * 4);
    if (sec[3] || sec[4] || sec[13] || sec[14] || sec[15] || sec[16] || sec[18]) return "a section the game's models never have";
    if (sec[10] < kHead || sec[10] > n) return "the index section is not in the file";
    // Everything but the indices and vertices is copied as one block that ends where the indices begin.
    const struct { int i; uint64_t size; } kept[] = {
        {0, (uint64_t)nmat * kName}, {1, (uint64_t)nnode * kNode}, {2, (uint64_t)nmesh * kMesh}, {5, (uint64_t)nshape * kShape},
        {6, (uint64_t)ngroup * kGroup}, {7, (uint64_t)ncv * 12}, {8, (uint64_t)nci * 2}, {9, (uint64_t)nca * 2},
        {17, (uint64_t)npal * kPalette}};
    for (const auto& k : kept) {
        if (!k.size) {
            if (sec[k.i]) return "an empty section has an offset";
            continue;
        }
        if (sec[k.i] < kHead || (uint64_t)sec[k.i] + k.size > sec[10]) return "a section lies outside the block before the indices";
    }
    if ((uint64_t)sec[10] + (uint64_t)nidx * 2 > n) return "the indices run past the end of the file";
    if (sec[11] < sec[10] || (uint64_t)sec[11] + (uint64_t)nvert * s0 > n) return "the first vertex stream is not in the file";
    if (sec[12] < sec[11] || (uint64_t)sec[12] + (uint64_t)nvert * s1 > n) return "the second vertex stream is not in the file";

    for (uint32_t i = 0; i < nmat; ++i)
        if (!Ends(d + sec[0] + i * kName, (int)kName)) return "a texture set's name has no end";

    for (uint32_t i = 0; i < nnode; ++i) {
        const uint8_t* p = d + sec[1] + i * kNode;
        if (!Ends(p, 15)) return "a node's name has no end";
        if (p[15] != 0xFF && p[15] >= i) return "a node's parent does not come before it";
        if (!Finite(p + 0x10, 32)) return "a node's matrix is not a number";
    }

    // palettes: `first` is where the palette's matrices begin in the model instance's own array, sized by the header's total
    uint32_t run = 0;
    for (uint32_t k = 0; k < npal; ++k) {
        const uint8_t* p = d + sec[17] + k * kPalette;
        const uint32_t first = R16(p), cnt = R16(p + 2);
        if (first != run || cnt < 1 || cnt > kPaletteMost) return "a palette's range is wrong";
        for (uint32_t j = 0; j < cnt; ++j)
            if (p[4 + j] >= nnode) return "a palette names a node the model does not have";
        run += cnt;
    }
    if (run != npalAll) return "the palettes' total is not the header's";

    uint32_t wantI = 0, wantV = 0;
    const bool halfPos = skin && s0 == 20;
    for (uint32_t k = 0; k < nmesh; ++k) {
        const uint8_t* p = d + sec[2] + k * kMesh;
        if (!Ends(p, 14)) return "a mesh's name has no end";
        if (R16(p + 0x10) != 0xFFFF) return "a mesh field the game's models keep at -1 is not";
        const uint32_t node = R16(p + 0x12);
        if (node != 0xFFFF && node >= nnode) return "a mesh hangs on a node the model does not have";
        if (!Finite(p + 0x18, 7)) return "a mesh's box is not a number";
        const uint32_t ic = R32(p + 0x34), vc = R32(p + 0x38), fi = R32(p + 0x3C), fv = R32(p + 0x40), pal = p[0x44];
        if (ic < 3 || vc < 1 || vc > 0xFFFF) return "a mesh has too few indices or a wrong number of vertices";
        if (fi != wantI || fv != wantV || ic > nidx - wantI || vc > nvert - wantV) return "a mesh's index or vertex range is out of step";
        if (p[0x45] > 3) return "a mesh has more than three weights a vertex";
        if (p[0x46] > 1) return "a mesh field has a value the game's models never have";
        for (int j = 0x47; j < 0x50; ++j)
            if (p[j]) return "a reserved mesh field is not zero";
        if (old ? pal != 0 : pal >= npal) return "a mesh uses a palette the model does not have";
        const uint32_t bones = old ? nnode : R16(d + sec[17] + pal * kPalette + 2);
        const uint8_t* ix = d + sec[10] + (uint64_t)fi * 2;
        for (uint32_t j = 0; j < ic; ++j) {
            const uint32_t v = R16(ix + j * 2);
            if (v != 0xFFFF && v >= vc) return "an index points past its mesh's vertices";
        }
        const uint8_t* vx = d + sec[11] + (uint64_t)fv * s0;
        for (uint32_t j = 0; j < vc; ++j, vx += s0) {
            if (skin == 0) {
                if (vx[16] >= bones) return "a vertex is bound to a bone its palette does not have";
                continue;
            }
            const uint8_t* b = vx + (halfPos ? 12 : 16);
            for (int w = 0; w < 4; ++w)
                if (b[4 + w] && b[w] >= bones) return "a vertex is bound to a bone its palette does not have";
        }
        wantI += ic;
        wantV += vc;
    }
    if (wantI != nidx || wantV != nvert) return "the meshes do not cover all indices and vertices";

    for (uint32_t k = 0; k < nshape; ++k) {
        const uint8_t* p = d + sec[5] + k * kShape;
        if (!Finite(p, 9)) return "a physics shape is not a number";
        if (R32(p + 0x24) > 8 || p[0x28] >= nnode || p[0x29] > 2 || R16(p + 0x2A) || R32(p + 0x2C)) return "a physics shape is out of range";
    }

    // collision: groups of triangles over one pool of points and normals; five words a triangle, the fifth a normal's number
    if (nci % 3 || (uint64_t)(nci / 3) * 5 != nca) return "the collision counts do not fit each other";
    if ((ngroup == 0) != (nci == 0) || (nci && !ncv)) return "collision groups without triangles or triangles without groups";
    uint32_t tri = 0;
    for (uint32_t k = 0; k < ngroup; ++k) {
        const uint8_t* p = d + sec[6] + k * kGroup;
        const uint32_t cnt = R32(p + 4);
        if (R16(p) != 0xFFFF || R16(p + 2) != 0) return "a collision group's head is not as the game's models have it";
        if (cnt % 3 || cnt > nci - tri * 3 || R32(p + 8) != tri * 3 || R32(p + 0xC) != tri * 5) return "a collision group's range is wrong";
        tri += cnt / 3;
    }
    if (tri * 3 != nci) return "the collision groups do not cover all triangles";
    for (uint32_t j = 0; j < nci; ++j)
        if (R16(d + sec[8] + (uint64_t)j * 2) >= ncv) return "a collision triangle points past the points";
    for (uint32_t j = 0; j < nci / 3; ++j)
        if (R16(d + sec[9] + (uint64_t)j * 10 + 8) >= ncv) return "a collision triangle's normal is past the points";
    for (uint32_t j = 0; j < ncv; ++j)
        if (!Finite(d + sec[7] + (uint64_t)j * 12, 3)) return "a collision point is not a number";
    return nullptr;
}

// ---- The physics set-up that lies beside a model (XNV): bodies, joints and links of the coat tails, tie, hair and loose props.
//
// The game (FUN_00713E60, FUN_00713FA0) places the three tables by the count in the header and takes a record by the number of
// the model's node, with no look at the file's size; the numbers go to PhysX as they are. Each of the game's 318 files is 64280
// bytes with 220 records a table, so a mod's file has to be exactly that, and the numbers the game can read have to be numbers:
// a NaN in a density or a spring poisons the whole physics scene. The rules hold for all 318 of the game's files
// (tools/xnv.py `validate` is the same list). What is not judged: whether the cloth behaves well.
namespace xnvcheck {
constexpr uint32_t kSize = 64280, kHead = 0x28, kCount = 220, kBody = 0x34, kJoint = 0x78, kLinksRead = 200;
constexpr uint32_t kBodies = kHead, kJoints = kBodies + kCount * kBody, kLinks = kJoints + kCount * kJoint;
constexpr uint32_t kMillion = 0x49742400u, kBillion = 0x4E6E6B28u;  // 1e6 and 1e9 as float bits
// A float from 0 to `most` (bits of a positive float): a NaN, an infinity and a negative number all fail.
inline bool Positive(const uint8_t* p, uint32_t most) {
    const uint32_t v = xmdcheck::R32(p);
    return v <= most || v == 0x80000000u;
}
// `count` floats no larger in size than `most`.
inline bool Sized(const uint8_t* p, int count, uint32_t most) {
    for (int i = 0; i < count; ++i)
        if ((xmdcheck::R32(p + i * 4) & 0x7FFFFFFFu) > most) return false;
    return true;
}
}  // namespace xnvcheck

// Null when the file may be given to the game; otherwise what is wrong with it (for the log).
inline const char* XnvProblem(const uint8_t* d, uint32_t n) {
    using namespace xnvcheck;
    using xmdcheck::R32;
    if (!d || n != kSize) return "not the size of the game's physics files";
    if (R32(d + 0x20) != kCount) return "the record count is not the game's";
    if (!Positive(d + 0x1C, kMillion)) return "the inertia scale in the header is not a sane number";
    for (uint32_t i = 0; i < kCount; ++i) {
        const uint8_t* b = d + kBodies + i * kBody;
        if (!Positive(b + 0x28, kMillion)) return "a body's density is not a sane number";
        if ((R32(b + 0x20) & 0x10000u) && !Positive(b + 0x1C, kMillion)) return "a body's inertia scale is not a sane number";
        const uint8_t* j = d + kJoints + i * kJoint;
        const uint32_t type = R32(j + 0x20);
        if (type < 8 || type > 11) return "a joint of a type the game's files do not use";
        if (!Sized(j + 0x38, 11, kBillion) || !Sized(j + 0x74, 1, kBillion)) return "a joint's value is not a sane number";
    }
    for (uint32_t i = 0; i < kLinksRead; ++i) {
        const uint8_t* l = d + kLinks + i * kJoint;
        if (!R32(l + 0x70)) continue;  // a link the game skips
        const uint32_t type = R32(l + 0x20);
        if (type < 8 || type > 11) return "a link of a type the game's files do not use";
        if (!Sized(l + 0x30, 13, kBillion) || !Sized(l + 0x74, 1, kBillion)) return "a link's value is not a sane number";
    }
    return nullptr;
}

}  // namespace ufx
