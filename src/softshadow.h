// SoftShadows ([Experimental] SoftShadows=0|1|2, SoftShadowWidth=0..3): a wider filter for the sun shadow, as a token patch
// of the game's own shaders (used by src/d3d/trace.cpp).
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
//
// That is width 0, and its edge is N texels of the map as it is: with maps of 4096 about a quarter of the game's own unit
// near the camera, hardly wider than the game's. Width 1, 2, 3 make the edge 6, 12, 24 texels of a map of 1024 wide whatever
// the map's size (a third of that in the middle cascade, a tenth in the far one, whose maps cover that much more ground;
// where a step comes out under a real texel the card's filtering between texels makes the edge, as in the game):
//   def c29, <step near>, <mid>, <far>, 1e-30     def c28, 0.06711056, 0.00583715, 52.9829189, 2*pi
//   def c27, -pi, 17, 41, 0.004                   dcl vPos.xy (before the first dcl)
//   n = frc(c28.z * frc(vPos.x * c28.x + vPos.y * c28.y))        a number that differs from pixel to pixel
//   rROT = (cos, sin, -sin, cos) of n * 2pi - pi;  rJ.yz = frc(n * (17, 41)) - 0.5
//   for cascade k, after rC:
//     rUU.xy = rROT.xy * c29.<k>;  rVV.xy = rROT.zw * c29.<k>     the grid's two directions, turned by the pixel's angle
//     dsx rDX.xyz, rC;  dsy rDY.xyz, rC                   how the place in the map and the depth change to the next pixels
//     rH.xy = rDY.yx * rDX.z - rDX.yx * rDY.z;  rH.z = rDX.x * rDY.y - rDX.y * rDY.x   (the area)
//     rH.w = rH.z / (rH.z^2 + c29.w);  rH.xy *= rH.w      the surface's slope in the map: (d depth / d x, -d depth / d y)
//     rUU.z = clamp(rH.x * rUU.x - rH.y * rUU.y, -c27.w, c27.w), the same for rVV       the depth a step adds
//     rC.xyz += rUU * rJ.y + rVV * rJ.z                   the grid shifted by a part of a step, along the surface
//     for each row { mad rROW.xyz, rVV, <offset>, rC; for each column { mad rB.xyz, rUU, <offset>, rROW; texldp ...; sum } }
// The steps of such a grid are several texels, so it has holes; turned and shifted differently in every pixel they show as
// fine grain and not as stripes. And every tap is taken at the depth the pixel's own surface has at the tap's place (the
// slope comes from the neighbouring pixels of the same triangle): with the pixel's own depth for all of them a lit slope
// would shadow itself as soon as the grid is wider than the bias the game draws its maps with. The wide copy of a 6 x 6
// grid is 509 to 554 instruction slots: mostly past the 512 every ps_3_0 device must take, within the 32768 the cards
// report; the caller falls back to width 0 when the device refuses it.
// The thirteen temps above the highest the shader uses are taken. A shader that differs in any point is kept as the
// game's. No Windows headers: tests/test_softshadow.cpp runs it on DP.exe against tests/softshadow_check.py, which builds
// the same bytecode from the description alone and runs both shaders in an interpreter.
#pragma once
#include <stdint.h>

namespace ufx {

constexpr int kSoftShadowMaxWords = 4096;

inline uint32_t SoftRegType(uint32_t t) { return ((t >> 28) & 7) | ((t >> 8) & 0x18); }

constexpr int kSoftShadowTemps = 13;  // temp registers the patch takes above the shader's own

// Builds the patched copy into out (kSoftShadowMaxWords). grid is 4 or 6, width 0..3. Returns its length in DWORDs, or 0
// with *why set when the shader is not what the patch expects (it is then kept as the game's).
inline int PatchSoftShadow(const uint32_t* code, int grid, int width, uint32_t* out, const char** why) {
    *why = "not ps_3_0";
    if (!code || code[0] != 0xFFFF0300u) return 0;
    *why = "an unknown grid";
    if (grid != 4 && grid != 6) return 0;
    *why = "an unknown width";
    if (width < 0 || width > 3) return 0;
    int firstDef = -1, firstDcl = -1, end = -1, depth = 0, maxTemp = -1, nIf = 0, nElse = 0, nEndif = 0, prev = -1, prevOp = 0;
    int ifAt[3] = {0, 0, 0}, elseAt[3] = {0, 0, 0};
    uint32_t dest[3] = {0, 0, 0};
    bool cUsed = false, shape = true, placeRead = false;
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
            if (len && SoftRegType(p[0]) == 2 && (p[0] & 0x7FF) >= 27 && (p[0] & 0x7FF) <= 31) cUsed = true;
        } else if (op == 0x1F) {  // dcl: usage token, then the register
            if (firstDcl < 0) firstDcl = i;
            if (len >= 2 && SoftRegType(p[1]) == 17) placeRead = true;  // vPos or vFace
            if (len >= 2 && SoftRegType(p[1]) == 1 && (p[1] & 0x7FF) < 16) {
                vMask[p[1] & 0x7FF] = (p[1] >> 16) & 0xF;
                vUse[p[1] & 0x7FF] = (p[0] & 0xF) | (((p[0] >> 16) & 0xF) << 8);  // usage, and its index in the second byte
            }
        } else {
            for (int k = 0; k < len; ++k) {
                const uint32_t t = p[k];
                if (!(t & 0x80000000u)) continue;
                if (SoftRegType(t) == 0 && (int)(t & 0x7FF) > maxTemp) maxTemp = (int)(t & 0x7FF);
                if (SoftRegType(t) == 2 && (t & 0x7FF) >= 27 && (t & 0x7FF) <= 31) cUsed = true;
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
    *why = "c27..c31 are in use";
    if (cUsed || firstDef < 0 || firstDcl < firstDef) return 0;
    *why = "the shader reads the pixel's place already";
    if (placeRead) return 0;
    *why = "no free temp registers";
    if (maxTemp < 0 || maxTemp + kSoftShadowTemps > 31) return 0;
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
    if (end + 1 + 12 + 18 + 3 + 50 + 3 * (30 + 100 + grid * 5 + taps * 13 + 4) + 9 > kSoftShadowMaxWords) return 0;

    const uint32_t A = (uint32_t)maxTemp + 1, B = A + 1, C = A + 2, T = A + 3, R = A + 4;
    const uint32_t ROT = A + 5, J = A + 6, UU = A + 7, VV = A + 8, ROW = A + 9, DX = A + 10, DY = A + 11, H = A + 12;
    auto dst = [](uint32_t r, uint32_t mask) { return 0x80000000u | (mask << 16) | r; };
    auto src = [](uint32_t r, uint32_t swz) { return 0x80000000u | (swz << 16) | r; };
    auto cst = [](uint32_t idx, uint32_t swz) { return 0xA0000000u | (swz << 16) | idx; };
    auto inp = [](uint32_t idx, uint32_t swz) { return 0x90000000u | (swz << 16) | idx; };
    auto rep = [](uint32_t c) { return c * 0x55u; };  // the swizzle that repeats one component
    constexpr uint32_t kMov = 0x02000001u, kAdd = 0x03000002u, kMad = 0x04000004u, kMul = 0x03000005u, kRcp = 0x02000006u;
    constexpr uint32_t kTexldp = 0x03010042u, kDef = 0x05000051u;
    constexpr uint32_t kMin = 0x0300000Au, kMax = 0x0300000Bu, kFrc = 0x02000013u, kSincos = 0x02000025u, kDcl = 0x0200001Fu;
    constexpr uint32_t kDsx = 0x0200005Bu, kDsy = 0x0200005Cu;
    constexpr uint32_t kNeg = 0x01000000u;        // the source modifier "minus"
    constexpr uint32_t kPlaceXy = 0x90041000u;    // vPos.xyxx as a source, as the game's own shaders write it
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
    auto bits = [](float f) { uint32_t u; __builtin_memcpy(&u, &f, 4); return u; };
    for (int i = 0; i < firstDef; ++i) put(code[i]);
    for (int k = 0; k < 12; ++k) put(defs[k]);
    if (width) {
        // the step of the grid for the three cascades, in the map's own coordinates: (6, 12 or 24) / grid / 1024, a third and a
        // tenth of it, as 32-bit numbers (written out, so that the DLL's arithmetic has no say in them); 1e-30 keeps a division
        // by a zero area finite
        static const uint32_t kStep[6][3] = {
        {0x3AC00000u, 0x3A000000u, 0x3919999Au},  // grid 4, width 1: 0.00146484, 0.000488281, 0.000146484
        {0x3B400000u, 0x3A800000u, 0x3999999Au},  // grid 4, width 2: 0.00292969, 0.000976562, 0.000292969
        {0x3BC00000u, 0x3B000000u, 0x3A19999Au},  // grid 4, width 3: 0.00585938, 0.00195312, 0.000585938
        {0x3A800000u, 0x39AAAAABu, 0x38CCCCCDu},  // grid 6, width 1: 0.000976562, 0.000325521, 9.76563e-05
        {0x3B000000u, 0x3A2AAAABu, 0x394CCCCDu},  // grid 6, width 2: 0.00195312, 0.000651042, 0.000195313
        {0x3B800000u, 0x3AAAAAABu, 0x39CCCCCDu},  // grid 6, width 3: 0.00390625, 0.00130208, 0.000390625
        };
        const uint32_t* const st = kStep[(grid == 6 ? 3 : 0) + width - 1];
        put(kDef); put(0xA00F001Du); put(st[0]); put(st[1]); put(st[2]); put(bits(1e-30f));
        put(kDef); put(0xA00F001Cu); put(bits(0.06711056f)); put(bits(0.00583715f)); put(bits(52.9829189f)); put(bits(6.2831853f));
        put(kDef); put(0xA00F001Bu); put(bits(-3.1415927f)); put(bits(17.0f)); put(bits(41.0f)); put(bits(0.004f));
        for (int i = firstDef; i < firstDcl; ++i) put(code[i]);
        put(kDcl); put(0x80000000u); put(0x90031000u);  // dcl vPos.xy
        for (int i = firstDcl; i < ifAt[0]; ++i) put(code[i]);
    } else {
        for (int i = firstDef; i < ifAt[0]; ++i) put(code[i]);
    }
    if (!width) { put(kRcp); put(dst(A, 1)); put(cst(0, 0x00)); }  // rcp rA.x, c0.x
    if (width) {
        // a number that differs from pixel to pixel (interleaved gradient noise of the screen place); an angle and a shift from it
        put(kMul); put(dst(J, 3)); put(kPlaceXy); put(cst(28, 0xE4));
        put(kAdd); put(dst(J, 1)); put(src(J, rep(0))); put(src(J, rep(1)));
        put(kFrc); put(dst(J, 1)); put(src(J, rep(0)));
        put(kMul); put(dst(J, 1)); put(src(J, rep(0))); put(cst(28, rep(2)));
        put(kFrc); put(dst(J, 1)); put(src(J, rep(0)));
        put(kMad); put(dst(J, 8)); put(src(J, rep(0))); put(cst(28, rep(3))); put(cst(27, rep(0)));  // the angle, -pi..pi
        put(kSincos); put(dst(ROT, 3)); put(src(J, rep(3)));                                            // cos, sin
        put(kMov); put(dst(ROT, 4)); put(src(ROT, rep(1)) | kNeg);                                      // -sin
        put(kMov); put(dst(ROT, 8)); put(src(ROT, rep(0)));                                             // cos
        put(kMul); put(dst(J, 6)); put(src(J, rep(0))); put(cst(27, 0xE4));                             // y = n * 17, z = n * 41
        put(kFrc); put(dst(J, 6)); put(src(J, 0xE4));
        put(kAdd); put(dst(J, 6)); put(src(J, 0xE4)); put(cst(31, rep(0)));                             // the shift, -0.5..0.5 of a step
    }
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
        if (!width) { put(kMov); put(dst(B, 4)); put(src(C, rep(2))); }  // mov rB.z, rC.z
        put(kMov); put(dst(B, 8)); put(cst(31, rep(3)));  // mov rB.w, c31.w
        bool first = true;
        if (width) {
            put(kMul); put(dst(UU, 3)); put(src(ROT, 0xE4)); put(cst(29, rep(k)));  // the grid's two directions, a step long
            put(kMul); put(dst(VV, 3)); put(src(ROT, 0xEE)); put(cst(29, rep(k)));
            // the slope of the pixel's own surface in the map, from how its place there and its depth change from this pixel
            // to its neighbours on the screen
            put(kDsx); put(dst(DX, 7)); put(src(C, 0xE4));
            put(kDsy); put(dst(DY, 7)); put(src(C, 0xE4));
            put(kMul); put(dst(H, 3)); put(src(DX, 0xE1)); put(src(DY, rep(2)));
            put(kMad); put(dst(H, 3)); put(src(DY, 0xE1)); put(src(DX, rep(2))); put(src(H, 0xE4) | kNeg);
            put(kMul); put(dst(H, 4)); put(src(DX, rep(0))); put(src(DY, rep(1)));
            put(kMad); put(dst(H, 4)); put(src(DX, rep(1)) | kNeg); put(src(DY, rep(0))); put(src(H, rep(2)));  // the area
            put(kMul); put(dst(H, 8)); put(src(H, rep(2))); put(src(H, rep(2)));
            put(kAdd); put(dst(H, 8)); put(src(H, rep(3))); put(cst(29, rep(3)));
            put(kRcp); put(dst(H, 8)); put(src(H, rep(3)));
            put(kMul); put(dst(H, 8)); put(src(H, rep(3))); put(src(H, rep(2)));   // 1 / area, finite at zero
            put(kMul); put(dst(H, 3)); put(src(H, 0xE4)); put(src(H, rep(3)));     // (slope along x, minus slope along y)
            for (int e = 0; e < 2; ++e) {                                          // the depth a step along each direction adds
                const uint32_t reg = e ? VV : UU;
                put(kMul); put(dst(reg, 4)); put(src(H, rep(0))); put(src(reg, rep(0)));
                put(kMad); put(dst(reg, 4)); put(src(H, rep(1)) | kNeg); put(src(reg, rep(1))); put(src(reg, rep(2)));
                put(kMax); put(dst(reg, 4)); put(src(reg, rep(2))); put(cst(27, rep(3)) | kNeg);
                put(kMin); put(dst(reg, 4)); put(src(reg, rep(2))); put(cst(27, rep(3)));
            }
            put(kMad); put(dst(C, 7)); put(src(UU, 0xE4)); put(src(J, rep(1))); put(src(C, 0xE4));  // the shift, along the surface
            put(kMad); put(dst(C, 7)); put(src(VV, 0xE4)); put(src(J, rep(2))); put(src(C, 0xE4));
        }
        for (int y = 0; y < grid; ++y) {
            if (width) {
                put(kMad); put(dst(ROW, 7)); put(src(VV, 0xE4)); put(cst(offReg[y], rep(offComp[y]))); put(src(C, 0xE4));
            } else {
                put(kMad); put(dst(B, 2)); put(cst(offReg[y], rep(offComp[y]))); put(src(A, rep(0))); put(src(C, rep(1)));
            }
            for (int x = 0; x < grid; ++x) {
                if (width) {
                    put(kMad); put(dst(B, 7)); put(src(UU, 0xE4)); put(cst(offReg[x], rep(offComp[x]))); put(src(ROW, 0xE4));
                } else {
                    put(kMad); put(dst(B, 1)); put(cst(offReg[x], rep(offComp[x]))); put(src(A, rep(0))); put(src(C, rep(0)));
                }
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
