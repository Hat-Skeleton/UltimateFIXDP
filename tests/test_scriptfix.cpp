// The corrections of the game's scripts (src/scriptfix.h): the table is sound, the function changes a script only when it is
// exactly the one a correction was made for, and nothing outside the places named.
//
//     test_scriptfix [FOLDER]     FOLDER: the game's own scripts (UPDATA/EVENT as tools/dpserial.py extracts it), not in the
//                                 repository; with it the table is checked against the real files as well
#include "clothstep.h"
#include "routinefix.h"
#include "scriptfix.h"
#include <cstdio>
#include <cstring>
#include <fstream>
#include <string>
#include <vector>
using namespace ufx;

static int g_failed = 0;
#define CHECK(x) do { if (!(x)) { ++g_failed; printf("FAIL line %d: %s\n", __LINE__, #x); } } while (0)

typedef std::vector<uint8_t> Bytes;
static void P32(Bytes& b, size_t o, uint32_t v) { for (int i = 0; i < 4; ++i) b.at(o + i) = (uint8_t)(v >> (8 * i)); }

// A made-up script: the header the function reads, one section with the script's number, and filler.
static Bytes MadeUp(uint32_t number, uint32_t size) {
    Bytes b(size);
    for (uint32_t i = 0; i < size; ++i) b[i] = (uint8_t)(i * 7 + 3);
    memcpy(b.data(), "6BSD", 4);
    P32(b, 8, 11), P32(b, 0x10, size), P32(b, 0x14, 0x80), P32(b, 0x20, 1), P32(b, 0x80, number);
    return b;
}
// The function on an exact-size heap copy (the address sanitizer then sees any step outside).
static int Run(Bytes& b, uint32_t room, int groups, int* script, const ScriptOrigin* o, int no, const ScriptFix* f, int nf) {
    uint8_t* d = new uint8_t[b.size() ? b.size() : 1];
    if (!b.empty()) memcpy(d, b.data(), b.size());
    const int r = ApplyScriptFixesWith(d, room, groups, script, o, no, f, nf);
    if (!b.empty()) memcpy(b.data(), d, b.size());
    delete[] d;
    return r;
}

int main(int argc, char** argv) {
    const int nOrg = (int)(sizeof kScriptOrigins / sizeof kScriptOrigins[0]), nFix = (int)(sizeof kScriptFixes / sizeof kScriptFixes[0]);
    // 1. the real table is sound
    for (int i = 0; i < nFix; ++i) {
        const ScriptFix& f = kScriptFixes[i];
        CHECK(f.len >= 1 && f.len <= sizeof f.was);
        CHECK(memcmp(f.was, f.now, f.len) != 0);
        CHECK(f.group != 0 && (f.group & kScriptFixGroups) == f.group && (f.group & (f.group - 1)) == 0);
        const ScriptOrigin* org = nullptr;
        for (int k = 0; k < nOrg; ++k)
            if (kScriptOrigins[k].script == f.script) org = &kScriptOrigins[k];
        CHECK(org != nullptr);
        if (org) CHECK(f.offset >= 0x84 && f.offset + f.len <= org->size);
        for (int k = 0; k < i; ++k) {  // no two corrections touch the same bytes
            const ScriptFix& g = kScriptFixes[k];
            CHECK(g.script != f.script || g.offset + g.len <= f.offset || f.offset + f.len <= g.offset);
        }
    }
    for (int i = 0; i < nOrg; ++i)
        for (int k = 0; k < i; ++k) CHECK(kScriptOrigins[i].script != kScriptOrigins[k].script);

    // 2. the function on a made-up script with a table of its own
    const Bytes good = MadeUp(321, 0x400);
    const ScriptOrigin org[] = {{321, 0x400, scriptfix::Fnv(good.data(), 0x400)}};
    ScriptFix fix[] = {
        {321, 1, 3, 0x100, {good[0x100], good[0x101], good[0x102]}, {1, 2, 3}},
        {321, 2, 2, 0x3FE, {good[0x3FE], good[0x3FF]}, {9, 8}},  // the last two bytes of the file
        {555, 1, 1, 0x100, {good[0x100]}, {0x55}},               // another script's
    };
    int script = 0;
    {
        Bytes b = good;
        CHECK(Run(b, 0x400, 3, &script, org, 1, fix, 3) == 2 && script == 321);
        Bytes want = good;
        want[0x100] = 1, want[0x101] = 2, want[0x102] = 3, want[0x3FE] = 9, want[0x3FF] = 8;
        CHECK(b == want);
        CHECK(Run(b, 0x400, 3, &script, org, 1, fix, 3) == kSfDiffers);  // a second time: no longer the original
        CHECK(b == want);
    }
    {   // one group only
        Bytes b = good;
        CHECK(Run(b, 0x400, 2, &script, org, 1, fix, 3) == 1);
        CHECK(b[0x100] == good[0x100] && b[0x3FE] == 9);
    }
    {   // one byte of the file is different (a mod's script): nothing is changed
        Bytes b = good;
        b[0x200] ^= 1;
        const Bytes before = b;
        CHECK(Run(b, 0x400, 3, &script, org, 1, fix, 3) == kSfDiffers && script == 321);
        CHECK(b == before);
    }
    {   // another script, another format, another version, too little room, no address
        Bytes b = MadeUp(322, 0x400);
        Bytes before = b;
        CHECK(Run(b, 0x400, 3, &script, org, 1, fix, 3) == kSfNotOurs && script == -1 && b == before);
        b = good, b[0] = 'X', before = b;
        CHECK(Run(b, 0x400, 3, &script, org, 1, fix, 3) == kSfNotOurs && b == before);
        b = good, P32(b, 8, 10), before = b;
        CHECK(Run(b, 0x400, 3, &script, org, 1, fix, 3) == kSfNotOurs && b == before);
        b = good;
        CHECK(Run(b, 0x3FF, 3, &script, org, 1, fix, 3) == kSfNotOurs && b == good);
        CHECK(ApplyScriptFixesWith(nullptr, 0x400, 3, &script, org, 1, fix, 3) == kSfNotOurs);
    }
    {   // header fields that point outside: every value of the size and of the section offset, on short buffers
        for (uint32_t n : {0u, 4u, 0x20u, 0x83u, 0x84u, 0x90u}) {
            Bytes b(n, 0);
            if (n >= 4) memcpy(b.data(), "6BSD", 4);
            if (n >= 0x24) P32(b, 8, 11), P32(b, 0x20, 1);
            for (uint32_t size : {0u, 0x84u, 0x90u, 0x400u, 0xFFFFFFFFu})
                for (uint32_t sec : {0u, 0x80u, 0x8Cu, 0x8Du, 0x90u, 0xFFFFFFFCu, 0xFFFFFFFFu}) {
                    if (n >= 0x24) P32(b, 0x10, size), P32(b, 0x14, sec);
                    (void)Run(b, n, 3, &script, org, 1, fix, 3);
                }
        }
    }
    {   // a correction whose old bytes are not there is skipped even when the checksum agrees (a wrong table changes nothing)
        ScriptFix wrong[] = {{321, 1, 2, 0x100, {(uint8_t)(good[0x100] + 1), good[0x101]}, {7, 7}}};
        Bytes b = good;
        CHECK(Run(b, 0x400, 3, &script, org, 1, wrong, 1) == 0 && b == good);
        ScriptFix outside[] = {{321, 1, 2, 0x3FF, {good[0x3FF], 0}, {7, 7}}};
        CHECK(Run(b, 0x400, 3, &script, org, 1, outside, 1) == 0 && b == good);
    }

    // The cloth step: what the game sets at each frame rate, and what the rule makes of it.
    {
        float s = -1.f;
        unsigned k = 0;
        const float f30 = 1.f / 30.f, f60 = 1.f / 60.f;
        auto near = [](float a, float b) { return a > b * 0.999f && a < b * 1.001f; };
        CHECK(!ClothStep(f30, 1, 2.0f, &s, &k));                                   // free play at 30: the game is right
        CHECK(ClothStep(f30, 1, 1.0f, &s, &k) && near(s, f60) && k == 1);          // free play at 60
        CHECK(ClothStep(f30, 1, 0.5f, &s, &k) && near(s, 1.f / 120.f) && k == 1);  // at 120
        CHECK(ClothStep(f30, 1, 0.1f, &s, &k) && near(s, kClothShortestStep) && k == 1);  // at 600: the shortest step
        CHECK(!ClothStep(f30, 1, 4.0f, &s, &k));                                   // at 15: slower than real, as in the game
        CHECK(!ClothStep(f60, 1, 1.0f, &s, &k));                                   // a scene at 60
        CHECK(!ClothStep(f60, 2, 2.0f, &s, &k) && !ClothStep(f60, 4, 4.0f, &s, &k) && !ClothStep(f60, 4, 6.0f, &s, &k));
        CHECK(ClothStep(f60, 1, 60.f / 144.f, &s, &k) && near(s, 1.f / 144.f) && k == 1);  // a scene at 144
        CHECK(ClothStep(f60, 2, 1.0f, &s, &k) && near(s, f60) && k == 1);          // two steps set, the frame was one long
        CHECK(ClothStep(f60, 2, 1.5f, &s, &k) && near(s, 1.f / 80.f) && k == 2);   // two steps set at 40: two halves of the frame
        CHECK(ClothStep(f60, 4, 2.5f, &s, &k) && near(s, 2.5f / 180.f) && k == 3);
        CHECK(!ClothStep(f30, 1, 1.98f, &s, &k) && !ClothStep(f60, 1, 0.985f, &s, &k));  // a frame a hundredth shorter than the step: no flicker of the timing
        CHECK(!ClothStep(0.001f, 1, 0.03f, &s, &k));                               // a step already under the shortest: not made longer
        // whatever comes in: no longer step and no more steps than the game's, less time than the game's, the frame's own
        // length unless the shortest step forbids it
        for (float step : {f60, f30, 0.02f, 0.004f})
            for (unsigned n = 1; n <= 4; ++n)
                for (float dt = 0.02f; dt < 8.f; dt *= 1.07f) {
                    s = -1.f, k = 0;
                    if (!ClothStep(step, n, dt, &s, &k)) {
                        CHECK(step * (float)n <= dt / 60.f * 1.02f || step <= kClothShortestStep * 1.001f);
                        continue;
                    }
                    const float least = step < kClothShortestStep ? step : kClothShortestStep;
                    CHECK(k >= 1 && k <= n && s <= step && s >= least && s * (float)k < step * (float)n);
                    CHECK(near(s * (float)k, dt / 60.f) || (k == 1 && s == kClothShortestStep) || s == step);
                }
        // what is not a timing of the game, a pause, not a number: left alone
        const float nan = __builtin_nanf(""), inf = __builtin_inff();
        CHECK(!ClothStep(0.05f, 20, 1.0f, &s, &k) && !ClothStep(f30, 0, 1.0f, &s, &k) && !ClothStep(f30, 5, 1.0f, &s, &k) && !ClothStep(0.f, 1, 1.0f, &s, &k));
        CHECK(!ClothStep(-f30, 1, 1.0f, &s, &k) && !ClothStep(f30, 1, 0.f, &s, &k) && !ClothStep(f30, 1, -1.f, &s, &k) && !ClothStep(f30, 1, 60.f, &s, &k));
        CHECK(!ClothStep(nan, 1, 1.0f, &s, &k) && !ClothStep(f30, 1, nan, &s, &k) && !ClothStep(inf, 1, 1.0f, &s, &k) && !ClothStep(f30, 1, inf, &s, &k));
        CHECK(!ClothStep(0.036f, 1, 1.0f, &s, &k));  // a longer step than the game ever sets
    }

    // The timetable names: a slip gives the name meant, anything else nothing; a name is read to its end and no further.
    {
        CHECK(RoutineNameMeant(nullptr) == nullptr);
        CHECK(RoutineNameMeant("") == nullptr && RoutineNameMeant("idling") == nullptr && RoutineNameMeant("idirn") == nullptr);
        CHECK(RoutineNameMeant("idirngs") == nullptr && RoutineNameMeant("Idirng") == nullptr);
        const char* m = RoutineNameMeant("idirng");
        CHECK(m && !strcmp(m, "idling"));
        m = RoutineNameMeant("leave .forrest");
        CHECK(m && !strcmp(m, "leave.forrest"));
        const int n = (int)(sizeof kRoutineNames / sizeof kRoutineNames[0]);
        for (int i = 0; i < n; ++i) {
            const RoutineName& r = kRoutineNames[i];
            CHECK(strlen(r.slip) >= 1 && strlen(r.slip) < 32 && strlen(r.meant) >= 1 && strlen(r.meant) < 32);
            CHECK(strcmp(r.slip, r.meant) != 0);
            CHECK(!strchr(r.slip, '_') && !strchr(r.meant, '_'));  // the game cuts a name at an underscore
            CHECK(RoutineNameMeant(r.meant) == nullptr);           // a name meant is not itself a slip: no chains
            for (int k = 0; k < i; ++k) CHECK(strcmp(kRoutineNames[k].slip, r.slip) != 0);
            // an exact-size copy with no end after it: the function must stop at the name's end
            const size_t len = strlen(r.slip) + 1;
            char* exact = new char[len];
            memcpy(exact, r.slip, len);
            CHECK(RoutineNameMeant(exact) == r.meant);
            delete[] exact;
        }
        char full[32];
        memset(full, 'a', sizeof full);  // a field filled to the last character
        CHECK(RoutineNameMeant(full) == nullptr);
    }

    // 3. with the game's scripts: the real table fits the real files
    if (argc > 1) {
        const char* where[] = {"SUBEVENT/0_0076.DSB", "COMMON/0_0656.DSB", "04/0_0060.DSB", "TALK/0_0114.DSB", "TALK/0_0116.DSB",
                               "TALK/0_0126.DSB", "TALK/0_0130.DSB", "TALK/0_0131.DSB", "TALK/0_0135.DSB"};
        const int number[] = {76, 656, 60, 114, 116, 126, 130, 131, 135};
        CHECK(nOrg == 9);  // a new script in the table needs its file named here
        for (int i = 0; i < 9; ++i) {
            std::ifstream in(std::string(argv[1]) + "/" + where[i], std::ios::binary);
            Bytes b((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
            CHECK(!b.empty());
            if (b.empty()) continue;
            const Bytes before = b;
            int want = 0;
            for (int k = 0; k < nFix; ++k) want += kScriptFixes[k].script == number[i];
            const int r = Run(b, (uint32_t)b.size(), kScriptFixGroups, &script, kScriptOrigins, nOrg, kScriptFixes, nFix);
            if (r != want) printf("script %d: %d places changed, %d wanted\n", number[i], r, want);
            CHECK(r == want && script == number[i]);
            size_t differ = 0;
            for (size_t k = 0; k < b.size(); ++k) differ += b[k] != before[k];
            size_t meant = 0;
            for (int k = 0; k < nFix; ++k)
                if (kScriptFixes[k].script == number[i])
                    for (int j = 0; j < kScriptFixes[k].len; ++j) meant += kScriptFixes[k].was[j] != kScriptFixes[k].now[j];
            CHECK(differ == meant);
        }
        printf("test_scriptfix: the table fits the game's nine scripts\n");
    }
    printf("test_scriptfix: %d checks failed\n", g_failed);
    return g_failed ? 1 : 0;
}
