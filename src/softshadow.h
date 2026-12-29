// SoftShadows ([Experimental] SoftShadows=0|1|2): a wider filter for the sun shadow, as a token patch of the game's own
// shaders (used by src/d3d/trace.cpp).
// The sun shadow receivers (24 ps_3_0 shaders whose constant table names g_vCascade and g_tDepth2; src/farshadow.h tells how
// they read the three cascades) average four taps half a texel apart in the two near cascades and take one tap in the far
// one, so the edge of a shadow is about a texel wide. A copy of each shader gets, in front of the three nested branches that
// pick the cascade, a grid of N x N taps one texel apart for every cascade (N = 4 or 6), and each branch then takes the
// grid's average instead of the game's:
//   def c30, 0.5, 1.5, 2.5, 1/(N*N)      def c31, -0.5, -1.5, -2.5, 1      (inserted before the first def; never used by these)
//   rcp rA.x, c0.x                                        one texel (g_fTexsize, the size the mod's ShadowScale also writes)
//   for cascade k (coordinates v1, v2, v3; maps s4, s5, s6):
//     rcp rA.y, vK.w
//     mul rC.xyz, rA.y, vK                                when the coordinates carry their depth, or
//     mul rC.xy, rA.y, vK / rcp rA.w, vD.y / mul rC.z, rA.w, vD.x      when the depth comes apart as v4, v5, v6 (x / y)
//     mov rB.z, rC.z / mov rB.w, c31.w                    depth and w (1), as the game passes them
//     for each row { mad rB.y, <offset>, rA.x, rC.y; for each column { mad rB.x, <offset>, rA.x, rC.x;
//                    texldp rT, rB, sK; sum in rA.z } }
//     mul rR.<k>, rA.z, c30.w                             the average
//   ... and before the `else` of branch k: mov <the destination of the instruction before it>, rR.<k>
// The taps stay outside flow control, as the game's own are. A grid one texel apart has no holes whether the map is read
// with or without the card's own filtering. The game's taps stay in the shader (their results are simply not used).
// rA, rB, rC, rT, rR are the five temps above the highest the shader uses. A shader that differs in any point is kept as the
// game's. No Windows headers: tests/test_softshadow.cpp runs it on DP.exe against tests/softshadow_check.py, which builds
// the same bytecode from the description alone and runs both shaders in an interpreter.
#pragma once
#include <stdint.h>

namespace ufx {

constexpr int kSoftShadowMaxWords = 4096;

inline uint32_t SoftRegType(uint32_t t) { return ((t >> 28) & 7) | ((t >> 8) & 0x18); }

// Builds the patched copy into out (kSoftShadowMaxWords). grid is 4 or 6. Returns its length in DWORDs, or 0 with *why set
// when the shader is not what the patch expects (it is then kept as the game's).
inline int PatchSoftShadow(const uint32_t* code, int grid, uint32_t* out, const char** why) {
    *why = "not ps_3_0";
    if (!code || code[0] != 0xFFFF0300u) return 0;
    *why = "an unknown grid";
    if (grid != 4 && grid != 6) return 0;
    int firstDef = -1, end = -1, depth = 0, maxTemp = -1, nIf = 0, nElse = 0, nEndif = 0, prev = -1, prevOp = 0;
    int ifAt[3] = {0, 0, 0}, elseAt[3] = {0, 0, 0};
    uint32_t dest[3] = {0, 0, 0};
    bool cUsed = false, shape = true;
    uint32_t vMask[16], vUse[16];
    for (int i = 0; i < 16; ++i) vMask[i] = 0, vUse[i] = 0xFFFFFFFFu;
    for (int i = 1; i < 3000;) {
        const uint32_t tok = code[i];
        if (tok == 0x0000FFFFu) { end = i; break; }
        if ((tok & 0xFFFF) == 0xFFFE) { i += 1 + (int)((tok >> 16) & 0x7FFF); continue; }  // comment (the constant table)
        const uint32_t op = tok & 0xFFFF;
        const int len = (int)((tok >> 24) & 0xF);
        const uint32_t* p = code + i + 1;
        if (op == 0x51 || op == 0x30 || op == 0x2F) {  // def, defi, defb
            if (firstDef < 0) firstDef = i;
            if (len && SoftRegType(p[0]) == 2 && ((p[0] & 0x7FF) == 30 || (p[0] & 0x7FF) == 31)) cUsed = true;
        } else if (op == 0x1F) {  // dcl: usage token, then the register
            if (len >= 2 && SoftRegType(p[1]) == 1 && (p[1] & 0x7FF) < 16) {
                vMask[p[1] & 0x7FF] = (p[1] >> 16) & 0xF;
                vUse[p[1] & 0x7FF] = (p[0] & 0xF) | (((p[0] >> 16) & 0xF) << 8);  // usage, and its index in the second byte
            }
        } else {
            for (int k = 0; k < len; ++k) {
                const uint32_t t = p[k];
                if (!(t & 0x80000000u)) continue;
                if (SoftRegType(t) == 0 && (int)(t & 0x7FF) > maxTemp) maxTemp = (int)(t & 0x7FF);
                if (SoftRegType(t) == 2 && ((t & 0x7FF) == 30 || (t & 0x7FF) == 31)) cUsed = true;
            }
            if (op == 0x29) {  // ifc
                if (nIf < 3 && depth == nIf) ifAt[nIf] = i; else shape = false;
                ++nIf; ++depth;
            } else if (op == 0x2A) {  // else: the instruction before it wrote the branch's result
                if (nElse < 3 && depth == nElse + 1 && prev > 0) {
                    elseAt[nElse] = i;
                    const uint32_t d = code[prev + 1];
                    const uint32_t m = (d >> 16) & 0xF;
                    if (prevOp == 0x29 || prevOp == 0x2A || prevOp == 0x2B || prevOp == 0x41 || SoftRegType(d) != 0 || !m || (m & (m - 1))) shape = false;
                    dest[nElse] = d;
                } else shape = false;
                ++nElse;
            } else if (op == 0x2B) {
                --depth; ++nEndif;
            } else if (op == 0x28 || op == 0x26 || op == 0x1B || op == 0x27 || op == 0x1D) shape = false;  // if, rep, loop
            prev = i; prevOp = (int)op;
        }
        i += 1 + len;
    }
    *why = "no end token";
    if (end < 0) return 0;
    *why = "the three cascades are not three nested branches";
    if (!shape || nIf != 3 || nElse != 3 || nEndif != 3 || depth != 0) return 0;
    *why = "c30 or c31 is in use";
    if (cUsed || firstDef < 0) return 0;
    *why = "no free temp registers";
    if (maxTemp < 0 || maxTemp + 5 > 31) return 0;
    *why = "v1..v3 are not texture coordinates 1..3";
    for (uint32_t v = 1; v <= 3; ++v) if (vUse[v] != (5u | (v << 8))) return 0;
    *why = "an unknown layout of the shadow coordinates";
    bool apart;  // the depth comes apart, in v4..v6
    if (vMask[1] == 0xF && vMask[2] == 0xF && vMask[3] == 0xF) apart = false;
    else if (vMask[1] == 0xB && vMask[2] == 0xB && vMask[3] == 0xB && vMask[4] == 3 && vMask[5] == 3 && vMask[6] == 3 &&
             vUse[4] == (5u | (4u << 8)) && vUse[5] == (5u | (5u << 8)) && vUse[6] == (5u | (6u << 8))) apart = true;
    else return 0;
    const int taps = grid * grid;
    *why = "too long";
    if (end + 1 + 12 + 3 + 3 * (30 + grid * 5 + taps * 13 + 4) + 9 > kSoftShadowMaxWords) return 0;

    const uint32_t A = (uint32_t)maxTemp + 1, B = A + 1, C = A + 2, T = A + 3, R = A + 4;
    auto dst = [](uint32_t r, uint32_t mask) { return 0x80000000u | (mask << 16) | r; };
    auto src = [](uint32_t r, uint32_t swz) { return 0x80000000u | (swz << 16) | r; };
    auto cst = [](uint32_t idx, uint32_t swz) { return 0xA0000000u | (swz << 16) | idx; };
    auto inp = [](uint32_t idx, uint32_t swz) { return 0x90000000u | (swz << 16) | idx; };
    auto rep = [](uint32_t c) { return c * 0x55u; };  // the swizzle that repeats one component
    constexpr uint32_t kMov = 0x02000001u, kAdd = 0x03000002u, kMad = 0x04000004u, kMul = 0x03000005u, kRcp = 0x02000006u;
    constexpr uint32_t kTexldp = 0x03010042u, kDef = 0x05000051u;
    // 0.5, 1.5, 2.5 and 1/16 or 1/36; -0.5, -1.5, -2.5 and 1
    const uint32_t inv = grid == 4 ? 0x3D800000u : 0x3CE38E39u;
    const uint32_t defs[12] = {kDef, 0xA00F001Eu, 0x3F000000u, 0x3FC00000u, 0x40200000u, inv,
                               kDef, 0xA00F001Fu, 0xBF000000u, 0xBFC00000u, 0xC0200000u, 0x3F800000u};
    // the offsets of a row or column, from the most negative: (register, component)
    uint32_t offReg[6], offComp[6];
    const int half = grid / 2;
    for (int n = 0; n < half; ++n) {
        offReg[n] = 31; offComp[n] = (uint32_t)(half - 1 - n);
        offReg[half + n] = 30; offComp[half + n] = (uint32_t)n;
    }
    int n = 0;
    auto put = [&](uint32_t w) { out[n++] = w; };
    for (int i = 0; i < firstDef; ++i) put(code[i]);
    for (int k = 0; k < 12; ++k) put(defs[k]);
    for (int i = firstDef; i < ifAt[0]; ++i) put(code[i]);
    put(kRcp); put(dst(A, 1)); put(cst(0, 0x00));  // rcp rA.x, c0.x
    for (uint32_t k = 0; k < 3; ++k) {
        const uint32_t v = k + 1, d = k + 4;
        put(kRcp); put(dst(A, 2)); put(inp(v, rep(3)));  // rcp rA.y, vK.w
        if (!apart) {
            put(kMul); put(dst(C, 7)); put(src(A, rep(1))); put(inp(v, 0xE4));  // mul rC.xyz, rA.y, vK
        } else {
            put(kMul); put(dst(C, 3)); put(src(A, rep(1))); put(inp(v, 0xE4));  // mul rC.xy, rA.y, vK
            put(kRcp); put(dst(A, 8)); put(inp(d, rep(1)));                     // rcp rA.w, vD.y
            put(kMul); put(dst(C, 4)); put(src(A, rep(3))); put(inp(d, rep(0)));  // mul rC.z, rA.w, vD.x
        }
        put(kMov); put(dst(B, 4)); put(src(C, rep(2)));   // mov rB.z, rC.z
        put(kMov); put(dst(B, 8)); put(cst(31, rep(3)));  // mov rB.w, c31.w
        bool first = true;
        for (int y = 0; y < grid; ++y) {
            put(kMad); put(dst(B, 2)); put(cst(offReg[y], rep(offComp[y]))); put(src(A, rep(0))); put(src(C, rep(1)));
            for (int x = 0; x < grid; ++x) {
                put(kMad); put(dst(B, 1)); put(cst(offReg[x], rep(offComp[x]))); put(src(A, rep(0))); put(src(C, rep(0)));
                put(kTexldp); put(dst(T, 0xF)); put(src(B, 0xE4)); put(0xA0E40804u + k);  // texldp rT, rB, s4 + k
                if (first) {
                    put(kMov); put(dst(A, 4)); put(src(T, rep(0)));
                } else {
                    put(kAdd); put(dst(A, 4)); put(src(A, rep(2))); put(src(T, rep(0)));
                }
                first = false;
            }
        }
        put(kMul); put(dst(R, 1u << k)); put(src(A, rep(2))); put(cst(30, rep(3)));  // mul rR.<k>, rA.z, c30.w
    }
    int at = ifAt[0];
    for (uint32_t k = 0; k < 3; ++k) {
        for (int i = at; i < elseAt[k]; ++i) put(code[i]);
        put(kMov); put(dest[k]); put(src(R, rep(k)));
        at = elseAt[k];
    }
    for (int i = at; i <= end; ++i) put(code[i]);
    *why = "";
    return n;
}

}  // namespace ufx
