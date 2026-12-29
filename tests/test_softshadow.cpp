// SoftShadows (src/softshadow.h) on the real shaders of DP.exe 1.01b: every sun shadow receiver (ps_3_0 whose constant table
// names g_vCascade and g_tDepth2) must be patched for both grids, and the result must be exactly the bytecode that
// tests/softshadow_check.py built from the description alone and ran in its interpreter against the game's shader (same
// length, same FNV-1a; the table below is that script's `--table` output). Without a DP.exe only the synthetic checks run.
#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <vector>
#include "softshadow.h"

static uint32_t Fnv(const uint32_t* w, int n) {
    uint32_t h = 0x811C9DC5u;
    for (int i = 0; i < n; ++i)
        for (int b = 0; b < 4; ++b) h = (h ^ ((w[i] >> (8 * b)) & 0xFF)) * 0x01000193u;
    return h;
}

struct Expect { uint32_t va; int grid; uint32_t words, fnv; };
static const Expect kExpect[48] = {
    {0x00A17B74u, 4, 1078u, 0x78AF8A4Cu},
    {0x00A17B74u, 6, 1888u, 0xD6DB8A52u},
    {0x00A1807Cu, 4, 1079u, 0x5276028Eu},
    {0x00A1807Cu, 6, 1889u, 0x76CC9BD4u},
    {0x00A18588u, 4, 1078u, 0x78AF8A4Cu},
    {0x00A18588u, 6, 1888u, 0xD6DB8A52u},
    {0x00A18A90u, 4, 1079u, 0x5276028Eu},
    {0x00A18A90u, 6, 1889u, 0x76CC9BD4u},
    {0x00A18F9Cu, 4, 1078u, 0x78AF8A4Cu},
    {0x00A18F9Cu, 6, 1888u, 0xD6DB8A52u},
    {0x00A194A4u, 4, 1079u, 0x5276028Eu},
    {0x00A194A4u, 6, 1889u, 0x76CC9BD4u},
    {0x00A1A8A4u, 4, 1150u, 0xA0A5E008u},
    {0x00A1A8A4u, 6, 1960u, 0x6AC2D316u},
    {0x00A1AE78u, 4, 1151u, 0xB93C6C1Au},
    {0x00A1AE78u, 6, 1961u, 0x2C8F8588u},
    {0x00A1B450u, 4, 1150u, 0xA0A5E008u},
    {0x00A1B450u, 6, 1960u, 0x6AC2D316u},
    {0x00A1BA24u, 4, 1151u, 0xB93C6C1Au},
    {0x00A1BA24u, 6, 1961u, 0x2C8F8588u},
    {0x00A1BFFCu, 4, 1150u, 0xA0A5E008u},
    {0x00A1BFFCu, 6, 1960u, 0x6AC2D316u},
    {0x00A1C5D0u, 4, 1151u, 0xB93C6C1Au},
    {0x00A1C5D0u, 6, 1961u, 0x2C8F8588u},
    {0x00A1E48Cu, 4, 1184u, 0x6BC9E6B9u},
    {0x00A1E48Cu, 6, 1994u, 0x34C3A62Fu},
    {0x00A1EB3Cu, 4, 1184u, 0xFB3D2AEFu},
    {0x00A1EB3Cu, 6, 1994u, 0xD86CDCD9u},
    {0x00A1F1ECu, 4, 1184u, 0x6BC9E6B9u},
    {0x00A1F1ECu, 6, 1994u, 0x34C3A62Fu},
    {0x00A1F89Cu, 4, 1184u, 0xFB3D2AEFu},
    {0x00A1F89Cu, 6, 1994u, 0xD86CDCD9u},
    {0x00A1FF4Cu, 4, 1184u, 0x6BC9E6B9u},
    {0x00A1FF4Cu, 6, 1994u, 0x34C3A62Fu},
    {0x00A205FCu, 4, 1184u, 0xFB3D2AEFu},
    {0x00A205FCu, 6, 1994u, 0xD86CDCD9u},
    {0x00A22590u, 4, 1256u, 0xD9DC9640u},
    {0x00A22590u, 6, 2066u, 0x48C32D3Eu},
    {0x00A22D0Cu, 4, 1256u, 0xAC58FE7Eu},
    {0x00A22D0Cu, 6, 2066u, 0x764EAC08u},
    {0x00A23488u, 4, 1256u, 0xD9DC9640u},
    {0x00A23488u, 6, 2066u, 0x48C32D3Eu},
    {0x00A23C04u, 4, 1256u, 0xAC58FE7Eu},
    {0x00A23C04u, 6, 2066u, 0x764EAC08u},
    {0x00A24380u, 4, 1256u, 0xD9DC9640u},
    {0x00A24380u, 6, 2066u, 0x48C32D3Eu},
    {0x00A24AFCu, 4, 1256u, 0xAC58FE7Eu},
    {0x00A24AFCu, 6, 2066u, 0x764EAC08u},
};

static std::vector<uint8_t> g_file;
struct Sec { uint32_t va, size, raw, rawSize; };
static std::vector<Sec> g_secs;

static uint32_t U32(size_t off) { uint32_t v; memcpy(&v, &g_file[off], 4); return v; }
static long OffsetOf(uint32_t va) {
    for (const Sec& s : g_secs)
        if (va >= 0x400000u + s.va && va < 0x400000u + s.va + s.rawSize) return (long)(va - 0x400000u - s.va + s.raw);
    return -1;
}
static std::vector<uint32_t> Words(long off) {
    std::vector<uint32_t> w(4096, 0x0000FFFFu);
    for (size_t i = 0; i < w.size() && off + 4 * i + 4 <= g_file.size(); ++i) w[i] = U32(off + 4 * i);
    return w;
}
// The index of the n-th instruction with this opcode (comments skipped), or -1.
static int FindOp(const std::vector<uint32_t>& c, uint32_t op, int nth) {
    for (size_t i = 1; i < c.size() && c[i] != 0x0000FFFFu;) {
        const uint32_t tok = c[i];
        if ((tok & 0xFFFF) == 0xFFFE) { i += 1 + ((tok >> 16) & 0x7FFF); continue; }
        if ((tok & 0xFFFF) == op && nth-- == 0) return (int)i;
        i += 1 + ((tok >> 24) & 0xF);
    }
    return -1;
}

int main(int argc, char** argv) {
    int bad = 0;
    static uint32_t out[ufx::kSoftShadowMaxWords];
    const char* why = "";
    // A vertex shader, an empty pixel shader and an unknown grid are refused.
    const uint32_t vs[2] = {0xFFFE0300u, 0x0000FFFFu}, ps[2] = {0xFFFF0300u, 0x0000FFFFu};
    if (ufx::PatchSoftShadow(vs, 4, out, &why) || ufx::PatchSoftShadow(ps, 4, out, &why)) { printf("FAIL: an unrelated shader was patched\n"); ++bad; }
    FILE* f = argc > 1 && argv[1][0] ? fopen(argv[1], "rb") : nullptr;
    if (!f) {
        printf("%s\n", bad ? "SOFTSHADOW TEST FAILED" : "softshadow: no DP.exe given, only the synthetic checks ran");
        return bad ? 1 : 0;
    }
    fseek(f, 0, SEEK_END);
    g_file.resize((size_t)ftell(f));
    fseek(f, 0, SEEK_SET);
    if (fread(g_file.data(), 1, g_file.size(), f) != g_file.size()) { fclose(f); printf("cannot read %s\n", argv[1]); return 1; }
    fclose(f);
    const uint32_t pe = U32(0x3C);
    const uint16_t ns = (uint16_t)(U32(pe + 6) & 0xFFFF), opt = (uint16_t)(U32(pe + 20) & 0xFFFF);
    for (int i = 0; i < ns; ++i) {
        const size_t o = pe + 24 + opt + i * 40;
        g_secs.push_back({U32(o + 12), U32(o + 8), U32(o + 20), U32(o + 16)});
    }
    int patched = 0;
    for (const Expect& e : kExpect) {
        const long off = OffsetOf(e.va);
        if (off < 0) { printf("FAIL: %08X is not in the file\n", e.va); ++bad; continue; }
        std::vector<uint32_t> code = Words(off);
        const int n = ufx::PatchSoftShadow(code.data(), e.grid, out, &why);
        if (n != (int)e.words || Fnv(out, n) != e.fnv) {
            printf("FAIL: %08X grid %d gave %d words (%s), fnv %08X; expected %u, %08X\n", e.va, e.grid, n, why, n ? Fnv(out, n) : 0, e.words, e.fnv);
            ++bad;
            continue;
        }
        ++patched;
        if (e.grid != 4) continue;
        if (ufx::PatchSoftShadow(code.data(), 5, out, &why)) { printf("FAIL: %08X was patched for a grid of 5\n", e.va); ++bad; }
        // A damaged copy is kept as the game's.
        const int firstIf = FindOp(code, 0x29, 0), secondElse = FindOp(code, 0x2A, 1), firstMul = FindOp(code, 0x05, 0), dcl1 = FindOp(code, 0x1F, 1);
        if (firstIf < 0 || secondElse < 0 || firstMul < 0 || dcl1 < 0) { printf("FAIL: %08X has not the instructions the test damages\n", e.va); ++bad; continue; }
        struct { const char* what; int at; uint32_t word; } damage[] = {
            {"reading c30", firstMul + 3, 0xA0E4001Eu},
            {"reading c31", firstMul + 3, 0xA0E4001Fu},
            {"with a fourth branch in place of an else", secondElse, 0x0000002Bu},
            {"whose second cascade ends in a write of two components", secondElse - 4 >= 0 ? secondElse : 0, 0},  // filled below
            {"whose v1 is not texture coordinate 1", dcl1 + 1, 0x80020005u},
            {"using temp register r27", firstMul + 1, 0x800F001Bu},
        };
        for (auto& d : damage) {
            std::vector<uint32_t> c = code;
            if (d.word == 0) {  // the instruction before the second else: its destination gets a second component
                int prev = -1;
                for (size_t i = 1; (int)i < secondElse;) {
                    const uint32_t tok = c[i];
                    if ((tok & 0xFFFF) == 0xFFFE) { i += 1 + ((tok >> 16) & 0x7FFF); continue; }
                    prev = (int)i;
                    i += 1 + ((tok >> 24) & 0xF);
                }
                c[prev + 1] |= 0x00030000u;
            } else {
                c[d.at] = d.word;
            }
            if (ufx::PatchSoftShadow(c.data(), 4, out, &why)) { printf("FAIL: %08X %s was patched\n", e.va, d.what); ++bad; }
        }
        // Two cascades only: the innermost branch taken out (its ifc, its else and its endif; what stood in both arms stays).
        const int thirdIf = FindOp(code, 0x29, 2), thirdElse = FindOp(code, 0x2A, 2), firstEndif = FindOp(code, 0x2B, 0);
        if (thirdIf < 0 || thirdElse < thirdIf || firstEndif < thirdElse) { printf("FAIL: %08X has not three branches to take one out\n", e.va); ++bad; continue; }
        std::vector<uint32_t> two = code;
        two.erase(two.begin() + firstEndif);
        two.erase(two.begin() + thirdElse);
        two.erase(two.begin() + thirdIf, two.begin() + thirdIf + 3);
        if (ufx::PatchSoftShadow(two.data(), 4, out, &why)) { printf("FAIL: %08X with two cascades was patched\n", e.va); ++bad; }
    }
    printf("%s (%d of 48 copies as expected)\n", bad ? "SOFTSHADOW TEST FAILED" : "softshadow test passed", patched);
    return bad ? 1 : 0;
}
