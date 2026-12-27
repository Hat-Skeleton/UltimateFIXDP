// The floor plan of a building, chosen as the game's own pause map chooses it (DP.exe 1.01b: the draw from 0065C446h, the loader
// from 00651E2Dh). Indoors that map shows no tiles of the town: it lays out pieces of one picture by a small layout file, one per
// floor, and a record per floor says where the layout's origin lies in the world and how many world units a pixel of the plan is:
//
//     pixel of the plan = ((x - originX) / scale, (z - originZ) / scale)        no turn, +x to the right, +z down
//
// Two sets of tables, picked by the second field of the area (CGame+834FE4h: 0 = set A, 1 = set B); the area is CGame+834FE0h
// (0 = the town, which has no plan), the floor CGame+834FF4h. All of them lie in the game's data, at the same addresses in the
// Steam and the GOG build:
//
//     floors     A 008C5730h, B 008C5898h   per area {int firstFloor, int count}
//     index      A 008C5A00h, B 008C5CD0h   per area: the first record, -1 = no plan
//     layout     A 008C5AB8h, B 008C5D88h   per record: the number of the layout file in the game's resource index
//     place      A 008C5B40h, B 008C5E38h   per record {float originX, float originZ, float scale}
//
// The record of floor f is index[area] + (f - firstFloor). The game tests only the area (below 2Dh); here every number is narrowed,
// because the answer goes to another program. Nothing but numbers is taken from outside, and the only files ever read for a plan
// are the game's own layouts and pictures of UPDATA/BG/SMAP (PlanFileKind).
#pragma once
#include <stdint.h>

namespace ufx {

constexpr int kPlanAreas = 0x2D, kPlanRecordsA = 33, kPlanRecordsB = 44;
constexpr int kPlanFirstId = 0x97A, kPlanLastId = 0xA2C;  // the resources of UPDATA/BG/SMAP/01.. in the game's index
constexpr uint32_t kPlanFloorsA = 0x8C5730, kPlanIndexA = 0x8C5A00, kPlanLayoutA = 0x8C5AB8, kPlanPlaceA = 0x8C5B40;
constexpr uint32_t kPlanFloorsB = 0x8C5898, kPlanIndexB = 0x8C5CD0, kPlanLayoutB = 0x8C5D88, kPlanPlaceB = 0x8C5E38;

struct PlanTables {
    const int32_t* floors;  // kPlanAreas pairs
    const int32_t* index;   // kPlanAreas
    const int32_t* layout;  // records
    const float* place;     // records x 3
    int records;
};
struct PlanChoice {
    int layout;
    float ox, oz, scale;
    int first, count;  // the floors this area has plans for
};

inline bool PlanChoose(const PlanTables& t, int area, int floor, PlanChoice* out) {
    if (area < 1 || area >= kPlanAreas || t.records < 1) return false;
    const int first = t.floors[area * 2], count = t.floors[area * 2 + 1], at = t.index[area];
    if (at < 0 || count < 1 || count > 16 || first < -8 || first > 16) return false;
    if (floor < first || floor >= first + count) return false;
    const int k = at + (floor - first);
    if (k >= t.records) return false;
    const int id = t.layout[k];
    const float ox = t.place[k * 3], oz = t.place[k * 3 + 1], scale = t.place[k * 3 + 2];
    if (id < kPlanFirstId || id > kPlanLastId) return false;
    if (!(ox > -100000.f && ox < 100000.f) || !(oz > -100000.f && oz < 100000.f) || !(scale > 0.01f && scale < 20.f)) return false;
    *out = {id, ox, oz, scale, first, count};
    return true;
}

// What a name of the game's resource index is, for a plan: 1 = a layout ("UPDATA/BG/SMAP/06/00/SMAPF1.XLY"), 2 = a picture
// ("UPDATA/BG/SMAP/06/00/SMAP00.XPC"), 0 = neither. `name` need not end within `max` bytes.
inline int PlanFileKind(const char* name, int max) {
    static const char kHead[] = "UPDATA/BG/SMAP/";
    int i = 0;
    for (; kHead[i]; ++i)
        if (i >= max || name[i] != kHead[i]) return 0;
    for (int part = 0; part < 2; ++part) {  // the area and the set: two digits each
        if (i + 3 > max) return 0;
        if (name[i] < '0' || name[i] > '9' || name[i + 1] < '0' || name[i + 1] > '9' || name[i + 2] != '/') return 0;
        i += 3;
    }
    if (i + 4 > max || name[i] != 'S' || name[i + 1] != 'M' || name[i + 2] != 'A' || name[i + 3] != 'P') return 0;
    i += 4;
    int more = 0;
    for (; i < max && ((name[i] >= 'A' && name[i] <= 'Z') || (name[i] >= '0' && name[i] <= '9')); ++i) ++more;
    if (more < 1 || more > 6 || i + 5 > max || name[i] != '.' || name[i + 1] != 'X' || name[i + 4] != 0) return 0;
    if (name[i + 2] == 'L' && name[i + 3] == 'Y') return 1;
    if (name[i + 2] == 'P' && name[i + 3] == 'C') return 2;
    return 0;
}

// Two names of the kind above lie in one folder (the same up to the last slash).
inline bool PlanSameFolder(const char* a, const char* b) {
    constexpr int kFolder = 21;  // "UPDATA/BG/SMAP/06/00/"
    for (int i = 0; i < kFolder; ++i)
        if (!a[i] || a[i] != b[i]) return false;
    return true;
}

}  // namespace ufx
