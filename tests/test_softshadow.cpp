// SoftShadows (src/softshadow.h) on the real shaders of DP.exe 1.01b: every sun shadow receiver (ps_3_0 whose constant table
// names g_vCascade and g_tDepth2) must be patched for both grids and all four widths, and the result must be exactly the bytecode that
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

struct Expect { uint32_t va; int grid, width; uint32_t words, fnv; };
static const Expect kExpect[192] = {
    {0x00A17B74u, 4, 0, 1078u, 0x78AF8A4Cu},
    {0x00A17B74u, 4, 1, 1415u, 0xDF2AF8DDu},
    {0x00A17B74u, 4, 2, 1415u, 0x076F2BAEu},
    {0x00A17B74u, 4, 3, 1415u, 0xDED2F0D0u},
    {0x00A17B74u, 6, 0, 1888u, 0xD6DB8A52u},
    {0x00A17B74u, 6, 1, 2225u, 0x20784957u},
    {0x00A17B74u, 6, 2, 2225u, 0xD0EC450Eu},
    {0x00A17B74u, 6, 3, 2225u, 0xCC0D568Eu},
    {0x00A1807Cu, 4, 0, 1079u, 0x5276028Eu},
    {0x00A1807Cu, 4, 1, 1416u, 0x68481B17u},
    {0x00A1807Cu, 4, 2, 1416u, 0x1BB84BE0u},
    {0x00A1807Cu, 4, 3, 1416u, 0xA3EF0D62u},
    {0x00A1807Cu, 6, 0, 1889u, 0x76CC9BD4u},
    {0x00A1807Cu, 6, 1, 2226u, 0x891A1DD9u},
    {0x00A1807Cu, 6, 2, 2226u, 0x66057E48u},
    {0x00A1807Cu, 6, 3, 2226u, 0x27B352C8u},
    {0x00A18588u, 4, 0, 1078u, 0x78AF8A4Cu},
    {0x00A18588u, 4, 1, 1415u, 0xDF2AF8DDu},
    {0x00A18588u, 4, 2, 1415u, 0x076F2BAEu},
    {0x00A18588u, 4, 3, 1415u, 0xDED2F0D0u},
    {0x00A18588u, 6, 0, 1888u, 0xD6DB8A52u},
    {0x00A18588u, 6, 1, 2225u, 0x20784957u},
    {0x00A18588u, 6, 2, 2225u, 0xD0EC450Eu},
    {0x00A18588u, 6, 3, 2225u, 0xCC0D568Eu},
    {0x00A18A90u, 4, 0, 1079u, 0x5276028Eu},
    {0x00A18A90u, 4, 1, 1416u, 0x68481B17u},
    {0x00A18A90u, 4, 2, 1416u, 0x1BB84BE0u},
    {0x00A18A90u, 4, 3, 1416u, 0xA3EF0D62u},
    {0x00A18A90u, 6, 0, 1889u, 0x76CC9BD4u},
    {0x00A18A90u, 6, 1, 2226u, 0x891A1DD9u},
    {0x00A18A90u, 6, 2, 2226u, 0x66057E48u},
    {0x00A18A90u, 6, 3, 2226u, 0x27B352C8u},
    {0x00A18F9Cu, 4, 0, 1078u, 0x78AF8A4Cu},
    {0x00A18F9Cu, 4, 1, 1415u, 0xDF2AF8DDu},
    {0x00A18F9Cu, 4, 2, 1415u, 0x076F2BAEu},
    {0x00A18F9Cu, 4, 3, 1415u, 0xDED2F0D0u},
    {0x00A18F9Cu, 6, 0, 1888u, 0xD6DB8A52u},
    {0x00A18F9Cu, 6, 1, 2225u, 0x20784957u},
    {0x00A18F9Cu, 6, 2, 2225u, 0xD0EC450Eu},
    {0x00A18F9Cu, 6, 3, 2225u, 0xCC0D568Eu},
    {0x00A194A4u, 4, 0, 1079u, 0x5276028Eu},
    {0x00A194A4u, 4, 1, 1416u, 0x68481B17u},
    {0x00A194A4u, 4, 2, 1416u, 0x1BB84BE0u},
    {0x00A194A4u, 4, 3, 1416u, 0xA3EF0D62u},
    {0x00A194A4u, 6, 0, 1889u, 0x76CC9BD4u},
    {0x00A194A4u, 6, 1, 2226u, 0x891A1DD9u},
    {0x00A194A4u, 6, 2, 2226u, 0x66057E48u},
    {0x00A194A4u, 6, 3, 2226u, 0x27B352C8u},
    {0x00A1A8A4u, 4, 0, 1150u, 0xA0A5E008u},
    {0x00A1A8A4u, 4, 1, 1487u, 0xB06F03E9u},
    {0x00A1A8A4u, 4, 2, 1487u, 0x8B68C7B6u},
    {0x00A1A8A4u, 4, 3, 1487u, 0xCCB9350Cu},
    {0x00A1A8A4u, 6, 0, 1960u, 0x6AC2D316u},
    {0x00A1A8A4u, 6, 1, 2297u, 0xF5D9BAFBu},
    {0x00A1A8A4u, 6, 2, 2297u, 0x07DF005Au},
    {0x00A1A8A4u, 6, 3, 2297u, 0x088A40DAu},
    {0x00A1AE78u, 4, 0, 1151u, 0xB93C6C1Au},
    {0x00A1AE78u, 4, 1, 1488u, 0x2491F1CBu},
    {0x00A1AE78u, 4, 2, 1488u, 0x2691DDE8u},
    {0x00A1AE78u, 4, 3, 1488u, 0xDD4971E6u},
    {0x00A1AE78u, 6, 0, 1961u, 0x2C8F8588u},
    {0x00A1AE78u, 6, 1, 2298u, 0x595E8E95u},
    {0x00A1AE78u, 6, 2, 2298u, 0x917FF28Cu},
    {0x00A1AE78u, 6, 3, 2298u, 0xE4D52A0Cu},
    {0x00A1B450u, 4, 0, 1150u, 0xA0A5E008u},
    {0x00A1B450u, 4, 1, 1487u, 0xB06F03E9u},
    {0x00A1B450u, 4, 2, 1487u, 0x8B68C7B6u},
    {0x00A1B450u, 4, 3, 1487u, 0xCCB9350Cu},
    {0x00A1B450u, 6, 0, 1960u, 0x6AC2D316u},
    {0x00A1B450u, 6, 1, 2297u, 0xF5D9BAFBu},
    {0x00A1B450u, 6, 2, 2297u, 0x07DF005Au},
    {0x00A1B450u, 6, 3, 2297u, 0x088A40DAu},
    {0x00A1BA24u, 4, 0, 1151u, 0xB93C6C1Au},
    {0x00A1BA24u, 4, 1, 1488u, 0x2491F1CBu},
    {0x00A1BA24u, 4, 2, 1488u, 0x2691DDE8u},
    {0x00A1BA24u, 4, 3, 1488u, 0xDD4971E6u},
    {0x00A1BA24u, 6, 0, 1961u, 0x2C8F8588u},
    {0x00A1BA24u, 6, 1, 2298u, 0x595E8E95u},
    {0x00A1BA24u, 6, 2, 2298u, 0x917FF28Cu},
    {0x00A1BA24u, 6, 3, 2298u, 0xE4D52A0Cu},
    {0x00A1BFFCu, 4, 0, 1150u, 0xA0A5E008u},
    {0x00A1BFFCu, 4, 1, 1487u, 0xB06F03E9u},
    {0x00A1BFFCu, 4, 2, 1487u, 0x8B68C7B6u},
    {0x00A1BFFCu, 4, 3, 1487u, 0xCCB9350Cu},
    {0x00A1BFFCu, 6, 0, 1960u, 0x6AC2D316u},
    {0x00A1BFFCu, 6, 1, 2297u, 0xF5D9BAFBu},
    {0x00A1BFFCu, 6, 2, 2297u, 0x07DF005Au},
    {0x00A1BFFCu, 6, 3, 2297u, 0x088A40DAu},
    {0x00A1C5D0u, 4, 0, 1151u, 0xB93C6C1Au},
    {0x00A1C5D0u, 4, 1, 1488u, 0x2491F1CBu},
    {0x00A1C5D0u, 4, 2, 1488u, 0x2691DDE8u},
    {0x00A1C5D0u, 4, 3, 1488u, 0xDD4971E6u},
    {0x00A1C5D0u, 6, 0, 1961u, 0x2C8F8588u},
    {0x00A1C5D0u, 6, 1, 2298u, 0x595E8E95u},
    {0x00A1C5D0u, 6, 2, 2298u, 0x917FF28Cu},
    {0x00A1C5D0u, 6, 3, 2298u, 0xE4D52A0Cu},
    {0x00A1E48Cu, 4, 0, 1184u, 0x6BC9E6B9u},
    {0x00A1E48Cu, 4, 1, 1521u, 0x70148BDCu},
    {0x00A1E48Cu, 4, 2, 1521u, 0x7BDD4B3Bu},
    {0x00A1E48Cu, 4, 3, 1521u, 0x8FAC31CDu},
    {0x00A1E48Cu, 6, 0, 1994u, 0x34C3A62Fu},
    {0x00A1E48Cu, 6, 1, 2331u, 0x25A8BF52u},
    {0x00A1E48Cu, 6, 2, 2331u, 0x820B424Fu},
    {0x00A1E48Cu, 6, 3, 2331u, 0xA91E52CFu},
    {0x00A1EB3Cu, 4, 0, 1184u, 0xFB3D2AEFu},
    {0x00A1EB3Cu, 4, 1, 1521u, 0x1021EBC2u},
    {0x00A1EB3Cu, 4, 2, 1521u, 0xA5A50F95u},
    {0x00A1EB3Cu, 4, 3, 1521u, 0x3AAA8A73u},
    {0x00A1EB3Cu, 6, 0, 1994u, 0xD86CDCD9u},
    {0x00A1EB3Cu, 6, 1, 2331u, 0x84208484u},
    {0x00A1EB3Cu, 6, 2, 2331u, 0x17CA25C1u},
    {0x00A1EB3Cu, 6, 3, 2331u, 0xDCFEBB41u},
    {0x00A1F1ECu, 4, 0, 1184u, 0x6BC9E6B9u},
    {0x00A1F1ECu, 4, 1, 1521u, 0x70148BDCu},
    {0x00A1F1ECu, 4, 2, 1521u, 0x7BDD4B3Bu},
    {0x00A1F1ECu, 4, 3, 1521u, 0x8FAC31CDu},
    {0x00A1F1ECu, 6, 0, 1994u, 0x34C3A62Fu},
    {0x00A1F1ECu, 6, 1, 2331u, 0x25A8BF52u},
    {0x00A1F1ECu, 6, 2, 2331u, 0x820B424Fu},
    {0x00A1F1ECu, 6, 3, 2331u, 0xA91E52CFu},
    {0x00A1F89Cu, 4, 0, 1184u, 0xFB3D2AEFu},
    {0x00A1F89Cu, 4, 1, 1521u, 0x1021EBC2u},
    {0x00A1F89Cu, 4, 2, 1521u, 0xA5A50F95u},
    {0x00A1F89Cu, 4, 3, 1521u, 0x3AAA8A73u},
    {0x00A1F89Cu, 6, 0, 1994u, 0xD86CDCD9u},
    {0x00A1F89Cu, 6, 1, 2331u, 0x84208484u},
    {0x00A1F89Cu, 6, 2, 2331u, 0x17CA25C1u},
    {0x00A1F89Cu, 6, 3, 2331u, 0xDCFEBB41u},
    {0x00A1FF4Cu, 4, 0, 1184u, 0x6BC9E6B9u},
    {0x00A1FF4Cu, 4, 1, 1521u, 0x70148BDCu},
    {0x00A1FF4Cu, 4, 2, 1521u, 0x7BDD4B3Bu},
    {0x00A1FF4Cu, 4, 3, 1521u, 0x8FAC31CDu},
    {0x00A1FF4Cu, 6, 0, 1994u, 0x34C3A62Fu},
    {0x00A1FF4Cu, 6, 1, 2331u, 0x25A8BF52u},
    {0x00A1FF4Cu, 6, 2, 2331u, 0x820B424Fu},
    {0x00A1FF4Cu, 6, 3, 2331u, 0xA91E52CFu},
    {0x00A205FCu, 4, 0, 1184u, 0xFB3D2AEFu},
    {0x00A205FCu, 4, 1, 1521u, 0x1021EBC2u},
    {0x00A205FCu, 4, 2, 1521u, 0xA5A50F95u},
    {0x00A205FCu, 4, 3, 1521u, 0x3AAA8A73u},
    {0x00A205FCu, 6, 0, 1994u, 0xD86CDCD9u},
    {0x00A205FCu, 6, 1, 2331u, 0x84208484u},
    {0x00A205FCu, 6, 2, 2331u, 0x17CA25C1u},
    {0x00A205FCu, 6, 3, 2331u, 0xDCFEBB41u},
    {0x00A22590u, 4, 0, 1256u, 0xD9DC9640u},
    {0x00A22590u, 4, 1, 1593u, 0x86EEBDA9u},
    {0x00A22590u, 4, 2, 1593u, 0x9BB5E4D2u},
    {0x00A22590u, 4, 3, 1593u, 0x237568E8u},
    {0x00A22590u, 6, 0, 2066u, 0x48C32D3Eu},
    {0x00A22590u, 6, 1, 2403u, 0x3F5CEA7Fu},
    {0x00A22590u, 6, 2, 2403u, 0x33EA5A8Au},
    {0x00A22590u, 6, 3, 2403u, 0x1943270Au},
    {0x00A22D0Cu, 4, 0, 1256u, 0xAC58FE7Eu},
    {0x00A22D0Cu, 4, 1, 1593u, 0xE636229Fu},
    {0x00A22D0Cu, 4, 2, 1593u, 0xF45CE324u},
    {0x00A22D0Cu, 4, 3, 1593u, 0x10FD317Eu},
    {0x00A22D0Cu, 6, 0, 2066u, 0x764EAC08u},
    {0x00A22D0Cu, 6, 1, 2403u, 0xAF502869u},
    {0x00A22D0Cu, 6, 2, 2403u, 0x1C207E64u},
    {0x00A22D0Cu, 6, 3, 2403u, 0x9589B5E4u},
    {0x00A23488u, 4, 0, 1256u, 0xD9DC9640u},
    {0x00A23488u, 4, 1, 1593u, 0x86EEBDA9u},
    {0x00A23488u, 4, 2, 1593u, 0x9BB5E4D2u},
    {0x00A23488u, 4, 3, 1593u, 0x237568E8u},
    {0x00A23488u, 6, 0, 2066u, 0x48C32D3Eu},
    {0x00A23488u, 6, 1, 2403u, 0x3F5CEA7Fu},
    {0x00A23488u, 6, 2, 2403u, 0x33EA5A8Au},
    {0x00A23488u, 6, 3, 2403u, 0x1943270Au},
    {0x00A23C04u, 4, 0, 1256u, 0xAC58FE7Eu},
    {0x00A23C04u, 4, 1, 1593u, 0xE636229Fu},
    {0x00A23C04u, 4, 2, 1593u, 0xF45CE324u},
    {0x00A23C04u, 4, 3, 1593u, 0x10FD317Eu},
    {0x00A23C04u, 6, 0, 2066u, 0x764EAC08u},
    {0x00A23C04u, 6, 1, 2403u, 0xAF502869u},
    {0x00A23C04u, 6, 2, 2403u, 0x1C207E64u},
    {0x00A23C04u, 6, 3, 2403u, 0x9589B5E4u},
    {0x00A24380u, 4, 0, 1256u, 0xD9DC9640u},
    {0x00A24380u, 4, 1, 1593u, 0x86EEBDA9u},
    {0x00A24380u, 4, 2, 1593u, 0x9BB5E4D2u},
    {0x00A24380u, 4, 3, 1593u, 0x237568E8u},
    {0x00A24380u, 6, 0, 2066u, 0x48C32D3Eu},
    {0x00A24380u, 6, 1, 2403u, 0x3F5CEA7Fu},
    {0x00A24380u, 6, 2, 2403u, 0x33EA5A8Au},
    {0x00A24380u, 6, 3, 2403u, 0x1943270Au},
    {0x00A24AFCu, 4, 0, 1256u, 0xAC58FE7Eu},
    {0x00A24AFCu, 4, 1, 1593u, 0xE636229Fu},
    {0x00A24AFCu, 4, 2, 1593u, 0xF45CE324u},
    {0x00A24AFCu, 4, 3, 1593u, 0x10FD317Eu},
    {0x00A24AFCu, 6, 0, 2066u, 0x764EAC08u},
    {0x00A24AFCu, 6, 1, 2403u, 0xAF502869u},
    {0x00A24AFCu, 6, 2, 2403u, 0x1C207E64u},
    {0x00A24AFCu, 6, 3, 2403u, 0x9589B5E4u},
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
    if (ufx::PatchSoftShadow(vs, 4, 0, out, &why) || ufx::PatchSoftShadow(ps, 4, 0, out, &why) || ufx::PatchSoftShadow(ps, 6, 2, out, &why)) { printf("FAIL: an unrelated shader was patched\n"); ++bad; }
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
        const int n = ufx::PatchSoftShadow(code.data(), e.grid, e.width, out, &why);
        if (n != (int)e.words || Fnv(out, n) != e.fnv) {
            printf("FAIL: %08X grid %d width %d gave %d words (%s), fnv %08X; expected %u, %08X\n", e.va, e.grid, e.width, n, why, n ? Fnv(out, n) : 0, e.words, e.fnv);
            ++bad;
            continue;
        }
        ++patched;
        if (e.grid != 4 || (e.width != 0 && e.width != 2)) continue;
        if (ufx::PatchSoftShadow(code.data(), 5, e.width, out, &why)) { printf("FAIL: %08X was patched for a grid of 5\n", e.va); ++bad; }
        if (ufx::PatchSoftShadow(code.data(), 4, 4, out, &why) || ufx::PatchSoftShadow(code.data(), 4, -1, out, &why)) { printf("FAIL: %08X was patched for an unknown width\n", e.va); ++bad; }
        // A damaged copy is kept as the game's.
        const int firstIf = FindOp(code, 0x29, 0), secondElse = FindOp(code, 0x2A, 1), firstMul = FindOp(code, 0x05, 0), dcl1 = FindOp(code, 0x1F, 1);
        const int dcl0 = FindOp(code, 0x1F, 0);  // v0, the pixel's distance: the patch itself does not look at it
        if (firstIf < 0 || secondElse < 0 || firstMul < 0 || dcl1 < 0 || dcl0 < 0 || (code[dcl0 + 2] & 0x700018FFu) != 0x10000000u) { printf("FAIL: %08X has not the instructions the test damages\n", e.va); ++bad; continue; }
        struct { const char* what; int at; uint32_t word; } damage[] = {
            {"reading c27", firstMul + 3, 0xA0E4001Bu},
            {"reading c28", firstMul + 3, 0xA0E4001Cu},
            {"reading c29", firstMul + 3, 0xA0E4001Du},
            {"reading c30", firstMul + 3, 0xA0E4001Eu},
            {"reading c31", firstMul + 3, 0xA0E4001Fu},
            {"with a fourth branch in place of an else", secondElse, 0x0000002Bu},
            {"whose second cascade ends in a write of two components", secondElse - 4 >= 0 ? secondElse : 0, 0},  // filled below
            {"whose v1 is not texture coordinate 1", dcl1 + 1, 0x80020005u},
            {"using temp register r27", firstMul + 1, 0x800F001Bu},
            {"using temp register r19", firstMul + 1, 0x800F0013u},
            {"that declares the pixel's place", dcl0 + 2, 0x90031000u},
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
            if (ufx::PatchSoftShadow(c.data(), 4, e.width, out, &why)) { printf("FAIL: %08X %s was patched\n", e.va, d.what); ++bad; }
        }
        {   // the highest temp that leaves room: r18 and the thirteen above it
            std::vector<uint32_t> c = code;
            c[firstMul + 1] = 0x800F0012u;
            if (!ufx::PatchSoftShadow(c.data(), 4, e.width, out, &why)) { printf("FAIL: %08X using temp register r18 was refused (%s)\n", e.va, why); ++bad; }
        }
        // Two cascades only: the innermost branch taken out (its ifc, its else and its endif; what stood in both arms stays).
        const int thirdIf = FindOp(code, 0x29, 2), thirdElse = FindOp(code, 0x2A, 2), firstEndif = FindOp(code, 0x2B, 0);
        if (thirdIf < 0 || thirdElse < thirdIf || firstEndif < thirdElse) { printf("FAIL: %08X has not three branches to take one out\n", e.va); ++bad; continue; }
        std::vector<uint32_t> two = code;
        two.erase(two.begin() + firstEndif);
        two.erase(two.begin() + thirdElse);
        two.erase(two.begin() + thirdIf, two.begin() + thirdIf + 3);
        if (ufx::PatchSoftShadow(two.data(), 4, e.width, out, &why)) { printf("FAIL: %08X with two cascades was patched\n", e.va); ++bad; }
    }
    printf("%s (%d of 192 copies as expected)\n", bad ? "SOFTSHADOW TEST FAILED" : "softshadow test passed", patched);
    return bad ? 1 : 0;
}
