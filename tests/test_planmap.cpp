// The choice of a building's floor plan (src/planmap.h): made-up tables first, then, with the path of DP.exe (and of the GOG
// build's), the game's own tables: every floor they name must lead to a layout and at least one picture of its folder, and the
// two builds must agree.
#include "planmap.h"
#include <cstdio>
#include <cstring>
#include <string>
#include <vector>
using namespace ufx;

static int g_failed = 0;
#define CHECK(x) do { if (!(x)) { ++g_failed; printf("FAIL line %d: %s\n", __LINE__, #x); } } while (0)

static void MadeUp() {
    int32_t floors[kPlanAreas * 2] = {}, index[kPlanAreas], layout[4] = {0x985, 0x98E, 0x98F, 0x100};
    float place[12] = {-205.f, 240.f, 0.3939f, 329.f, -426.f, 0.4f, 642.f, -442.f, 0.4f, 0.f, 0.f, 0.4f};
    for (int& i : index) i = -1;
    floors[3 * 2] = 1, floors[3 * 2 + 1] = 1, index[3] = 0;
    floors[4 * 2] = 0, floors[4 * 2 + 1] = 2, index[4] = 1;
    floors[5 * 2] = 1, floors[5 * 2 + 1] = 1, index[5] = 3;  // a layout number outside the plans
    floors[6 * 2] = 1, floors[6 * 2 + 1] = 3, index[6] = 2;  // more floors than records
    const PlanTables t = {floors, index, layout, place, 4};
    PlanChoice c = {};
    CHECK(PlanChoose(t, 3, 1, &c) && c.layout == 0x985 && c.ox == -205.f && c.oz == 240.f && c.first == 1 && c.count == 1);
    CHECK(PlanChoose(t, 4, 0, &c) && c.layout == 0x98E && c.count == 2);
    CHECK(PlanChoose(t, 4, 1, &c) && c.layout == 0x98F && c.ox == 642.f);
    CHECK(!PlanChoose(t, 4, 2, &c) && !PlanChoose(t, 4, -1, &c));  // a floor the area does not have
    floors[0] = 1, floors[1] = 1, index[0] = 0;
    CHECK(!PlanChoose(t, 0, 1, &c));                               // the town, whatever the tables say
    CHECK(!PlanChoose(t, 7, 1, &c));                               // no plan
    CHECK(!PlanChoose(t, -1, 1, &c) && !PlanChoose(t, kPlanAreas, 1, &c) && !PlanChoose(t, 0x7FFFFFFF, 1, &c));
    CHECK(!PlanChoose(t, 5, 1, &c));
    CHECK(PlanChoose(t, 6, 1, &c) && !PlanChoose(t, 6, 2, &c) && !PlanChoose(t, 6, 3, &c));
    CHECK(!PlanChoose(t, 3, 0x7FFFFFFF, &c) && !PlanChoose(t, 3, -0x7FFFFFFF - 1, &c));
    place[2] = 0.f;
    CHECK(!PlanChoose(t, 3, 1, &c));
    place[2] = 0.3939f, place[0] = 1e9f;
    CHECK(!PlanChoose(t, 3, 1, &c));
    place[0] = 0.f / 1.f, place[1] = 0.f;
    place[1] = place[1] / place[1];  // not a number
    CHECK(!PlanChoose(t, 3, 1, &c));
    place[1] = 240.f, index[3] = 4;
    CHECK(!PlanChoose(t, 3, 1, &c));
    index[3] = 0, floors[3 * 2 + 1] = 1000;
    CHECK(!PlanChoose(t, 3, 1, &c));
}

static void Names() {
    CHECK(PlanFileKind("UPDATA/BG/SMAP/06/00/SMAPF1.XLY", 40) == 1);
    CHECK(PlanFileKind("UPDATA/BG/SMAP/12/01/SMAPB1.XLY", 40) == 1);
    CHECK(PlanFileKind("UPDATA/BG/SMAP/06/00/SMAP00.XPC", 40) == 2);
    CHECK(PlanFileKind("UPDATA/BG/SMAP/09/01/SMAPF10.XLY", 40) == 1);
    CHECK(PlanFileKind("UPDATA/BG/SMAP/06/00/SMAP00.XPC", 31) == 0);       // no end in sight
    CHECK(PlanFileKind("UPDATA/BG/SMAP/06/00/SMAP00.XPCX", 40) == 0);
    CHECK(PlanFileKind("UPDATA/BG/SMAP/06/00/SMAP.XPC", 40) == 0);
    CHECK(PlanFileKind("UPDATA/BG/SMAP/06/00/SMAP00.DDS", 40) == 0);
    CHECK(PlanFileKind("UPDATA/BG/SMAP/06/00/../SMAP0.XPC", 40) == 0);
    CHECK(PlanFileKind("UPDATA/BG/SMAP/06/SMAP00.XPC", 40) == 0);
    CHECK(PlanFileKind("UPDATA/BG/SMAP/00/SMAP00_00_001.XPC", 40) == 0);  // a tile of the town
    CHECK(PlanFileKind("UPDATA/CHARA/06/00/SMAP00.XPC", 40) == 0);
    CHECK(PlanFileKind("UPDATA/BG/SMAP/06/00/smap00.xpc", 40) == 0);
    CHECK(PlanFileKind("", 40) == 0 && PlanFileKind("UPDATA/BG/SMAP/06/00", 40) == 0 && PlanFileKind("UPDATA/BG/SMAP/06/00/SMAPF1.XLY", 0) == 0);
    CHECK(PlanSameFolder("UPDATA/BG/SMAP/06/00/SMAPF1.XLY", "UPDATA/BG/SMAP/06/00/SMAP00.XPC"));
    CHECK(!PlanSameFolder("UPDATA/BG/SMAP/06/00/SMAPF1.XLY", "UPDATA/BG/SMAP/06/01/SMAP00.XPC"));
    CHECK(!PlanSameFolder("UPDATA/BG/SMAP/06/00/SMAPF1.XLY", "UPDATA/BG/SMAP/16/00/SMAP00.XPC"));
    CHECK(!PlanSameFolder("UPDATA", "UPDATA"));
}

// ---- the game's own tables ----

struct Exe {
    std::vector<unsigned char> b;
    uint32_t base = 0;
    struct Sec { uint32_t va, vsize, raw, rawSize; };
    std::vector<Sec> secs;
    bool Load(const char* path) {
        FILE* f = fopen(path, "rb");
        if (!f) return false;
        fseek(f, 0, SEEK_END);
        b.resize((size_t)ftell(f));
        fseek(f, 0, SEEK_SET);
        const bool ok = fread(b.data(), 1, b.size(), f) == b.size();
        fclose(f);
        if (!ok || b.size() < 0x400) return false;
        const uint32_t pe = U(0x3C);
        const int n = b[pe + 6] | (b[pe + 7] << 8), opt = b[pe + 20] | (b[pe + 21] << 8);
        base = U(pe + 52);
        for (int i = 0; i < n; ++i) {
            const uint32_t s = pe + 24 + (uint32_t)opt + 40u * (uint32_t)i;
            secs.push_back({base + U(s + 12), U(s + 8), U(s + 20), U(s + 16)});
        }
        return true;
    }
    uint32_t U(size_t o) const { return o + 4 <= b.size() ? (uint32_t)b[o] | ((uint32_t)b[o + 1] << 8) | ((uint32_t)b[o + 2] << 16) | ((uint32_t)b[o + 3] << 24) : 0; }
    const unsigned char* At(uint32_t va, size_t need) const {
        for (const Sec& s : secs)
            if (va >= s.va && va - s.va + need <= s.rawSize) return b.data() + s.raw + (va - s.va);
        return nullptr;
    }
    std::string Name(int id) const {
        const unsigned char* e = At(0x8D8D78u + (uint32_t)id * 0x20u, 0x20);
        uint32_t va = 0;
        if (e) memcpy(&va, e + 0x1C, 4);
        const unsigned char* n = va ? At(va, 40) : nullptr;
        return n ? std::string((const char*)n, strnlen((const char*)n, 40)) : std::string();
    }
};

// Every floor the tables of one set name; returns a text of all of them, for the comparison of the two builds.
static std::string Walk(const Exe& x, int set, int* floorsSeen) {
    const uint32_t floorsVa = set ? kPlanFloorsB : kPlanFloorsA, indexVa = set ? kPlanIndexB : kPlanIndexA, layoutVa = set ? kPlanLayoutB : kPlanLayoutA,
                   placeVa = set ? kPlanPlaceB : kPlanPlaceA;
    const int records = set ? kPlanRecordsB : kPlanRecordsA;
    const unsigned char *f = x.At(floorsVa, kPlanAreas * 8), *i = x.At(indexVa, kPlanAreas * 4), *l = x.At(layoutVa, (size_t)records * 4), *p = x.At(placeVa, (size_t)records * 12);
    CHECK(f && i && l && p);
    if (!f || !i || !l || !p) return "";
    std::vector<int32_t> floors(kPlanAreas * 2), index(kPlanAreas), layout((size_t)records);
    std::vector<float> place((size_t)records * 3);
    memcpy(floors.data(), f, floors.size() * 4);
    memcpy(index.data(), i, index.size() * 4);
    memcpy(layout.data(), l, layout.size() * 4);
    memcpy(place.data(), p, place.size() * 4);
    const PlanTables t = {floors.data(), index.data(), layout.data(), place.data(), records};
    std::string all;
    int used = 0;
    for (int area = 0; area < kPlanAreas; ++area) {
        if (index[(size_t)area] < 0) continue;
        const int first = floors[(size_t)area * 2], count = floors[(size_t)area * 2 + 1];
        CHECK(area > 0 && count >= 1 && count <= 16);
        for (int floor = first; floor < first + count; ++floor) {
            PlanChoice c = {};
            const bool ok = PlanChoose(t, area, floor, &c);
            CHECK(ok);
            if (!ok) {
                printf("  set %d area %d floor %d: no choice\n", set, area, floor);
                continue;
            }
            const std::string name = x.Name(c.layout);
            CHECK(PlanFileKind(name.c_str(), 40) == 1);
            int pictures = 0;
            for (int id = kPlanFirstId; id <= kPlanLastId; ++id) {
                const std::string other = x.Name(id);
                if (PlanFileKind(other.c_str(), 40) == 2 && PlanSameFolder(other.c_str(), name.c_str())) ++pictures;
            }
            CHECK(pictures >= 1 && pictures <= 4);
            if (pictures < 1) printf("  set %d area %d floor %d: %s has no picture beside it\n", set, area, floor, name.c_str());
            char line[160];
            snprintf(line, sizeof line, "%d %d %d %X %s %.4f %.4f %.6f %d\n", set, area, floor, c.layout, name.c_str(), c.ox, c.oz, c.scale, pictures);
            all += line;
            ++used;
            ++*floorsSeen;
        }
        CHECK(!PlanChoose(t, area, first - 1, nullptr) && !PlanChoose(t, area, first + count, nullptr));
    }
    CHECK(used == records);  // every record of the set belongs to a floor, none twice
    return all;
}

int main(int argc, char** argv) {
    MadeUp();
    Names();
    std::string first;
    for (int a = 1; a < argc; ++a) {
        if (!argv[a][0]) continue;
        Exe x;
        if (!x.Load(argv[a])) {
            printf("planmap: %s could not be read\n", argv[a]);
            ++g_failed;
            continue;
        }
        int floors = 0;
        const std::string all = Walk(x, 0, &floors) + Walk(x, 1, &floors);
        CHECK(floors == kPlanRecordsA + kPlanRecordsB);
        printf("planmap: %d floors with a plan in %s\n", floors, a == 1 ? "DP.exe" : "the GOG build");
        if (a == 1) first = all;
        else CHECK(all == first);
    }
    printf(g_failed ? "planmap: %d checks failed\n" : "planmap: all good\n", g_failed);
    return g_failed ? 1 : 0;
}
