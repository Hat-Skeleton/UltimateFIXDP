// The things of the game's world for DPQuest Studio: what stands near the camera, with the shapes the game itself keeps for it,
// and moving one of them where the Studio says.
//
// The list (DP.exe 1.01b). The object manager (pointer at 00BD7670h) keeps every object in one chain: the first is at
// manager+10h+54h, the next at object+54h, 0 ends it. The heads of its 256 groups are links of the same chain and lie inside the
// manager; +DCh bit 80000000h marks what the game's own walks skip (FUN_0041B5E0), 60h what is being deleted. Of an object: handle
// +3Ch, category +2Ch, subtype +2Eh, type +30h, place +58h, heading +7Ch (+6Ch its second copy), model +160h, and the box of its
// visibility test: centre +E0h, half extents +F4h (FUN_006BA970 hands them to the test against the camera's planes).
//
// Collision. York and the other characters are not rigid bodies: a character controller of the physics library is swept through
// the world for them (docs/technical/02, "The player's collision shapes"). The controllers are 128 pointers from +67CD8h of the
// physics object (pointer at 00BDA0C8h); York's capsule has the slot number at +950h and his box at +94Ch, every other character
// (types 2 to 8) a capsule at +6D4h, negative when it has none (FUN_00480010). The library's methods, by reading them: +0Ch
// getPosition (three doubles), +34h getType (0 box, 1 capsule), +38h getRadius, +40h getHeight. The box has no method for its size
// that was read: its half extents are the numbers of York's set-up code (3.2 x 2.0 x 3.2 at 005083DEh..), the place is read live.
//
// Moving. York: the quest runner's teleport, which needs his own update: in a scene on the engine he is not moved. A car (type
// 53h): FUN_00541760, the game's own placing (scripts use it), which also asks the car to drop its physics and lie down on the
// ground; not while York drives it (see DrivenNow and the notes in Put). Another character: place and heading
// written, and its controller put there too (FUN_006F9CE0), keeping where the controller was against the feet. Anything else: place
// and heading written, then the two calls the car's placing ends with, which make the matrix and the model's pose anew
// (FUN_006BABF0(1, 0), FUN_006C1430(0)). The collision meshes of buildings are another object of the physics library and stay
// where they were. Whatever is moved is remembered with its first place, so it can go back.
#include "../base.h"
#include "../viewblock.h"

namespace ufx {
bool NpcNameOf(u32 object, char* out, int capacity);  // npc_map.cpp
namespace {

constexpr u32 kObjMgrPtrVa = 0xBD7670, kPhysicsPtrVa = 0xBDA0C8, kLookupFn = 0x6C5FD0, kCarMoveFn = 0x541760, kCtrlPutFn = 0x6F9CE0,
              kMatrixFn = 0x6BABF0, kPoseFn = 0x6C1430;
constexpr u32 kPlayerHandleVa = 0x8A9BA4;  // the handle the game itself finds York by (FUN_0054F000, FUN_0046EDF0)
constexpr u32 kChainOff = 0x10 + 0x54, kHeadsEnd = 0x10 + 0x160 * 258, kControllersOff = 0x67CD8;  // 257 heads of 160h bytes
constexpr u8 kLookupBytes[8] = {0x55, 0x8B, 0xEC, 0x51, 0x89, 0x4D, 0xFC, 0x8B}, kCarMoveBytes[8] = {0x8B, 0x44, 0x24, 0x04, 0x56, 0x8B, 0xF1, 0x81},
             kCtrlPutBytes[8] = {0x55, 0x8B, 0xEC, 0x83, 0xEC, 0x1C, 0x89, 0x4D}, kMatrixBytes[8] = {0x55, 0x8B, 0xEC, 0x81, 0xEC, 0x88, 0x00, 0x00},
             kPoseBytes[8] = {0x55, 0x8B, 0xEC, 0x81, 0xEC, 0x8C, 0x00, 0x00};
constexpr float kReach = 2500.f;  // from the camera

typedef void*(__attribute__((thiscall)) * LookupFn)(void* mgr, u32 handle);
typedef void(__attribute__((thiscall)) * CarMoveFn)(void* car, const float* pos, const float* rot);
typedef void(__attribute__((thiscall)) * CtrlPutFn)(void* physics, int slot, const float* place);
typedef void(__attribute__((thiscall)) * MatrixFn)(void* object, int build, int second);
typedef void(__attribute__((thiscall)) * PoseFn)(void* object, int second);
typedef const double*(__attribute__((thiscall)) * CtrlPlaceFn)(void* controller);
typedef int(__attribute__((thiscall)) * CtrlTypeFn)(void* controller);
typedef float(__attribute__((thiscall)) * CtrlSizeFn)(void* controller);
typedef const float*(__attribute__((thiscall)) * CtrlExtentsFn)(void* controller);  // a box: the same slot as a capsule's radius

// Memory that can be read, asked from Windows once per region: the objects lie in a few large ones.
struct Region { u32 from, to; } g_regions[8];
int g_regionNext = 0;
bool Readable(u32 p, u32 size) {
    if (p < 0x10000 || p + size < p) return false;
    for (const Region& r : g_regions)
        if (p >= r.from && p + size <= r.to) return true;
    MEMORY_BASIC_INFORMATION mbi;
    if (!VirtualQuery((const void*)(uintptr_t)p, &mbi, sizeof(mbi))) return false;
    if (mbi.State != MEM_COMMIT || (mbi.Protect & (PAGE_NOACCESS | PAGE_GUARD))) return false;
    const u32 from = (u32)(uintptr_t)mbi.BaseAddress, to = from + (u32)mbi.RegionSize;
    if (to < from || p + size > to) return false;
    g_regions[g_regionNext] = {from, to};
    g_regionNext = (g_regionNext + 1) % 8;
    return true;
}
void ForgetRegions() {  // memory given back to Windows since must not be trusted for ever
    for (Region& r : g_regions) r = {0, 0};
}
// A function of a library that is loaded: the address lies in the image of a module and may be run.
bool Runs(u32 fn) {
    static u32 known[8];
    for (u32 k : known)
        if (k == fn && fn) return true;
    MEMORY_BASIC_INFORMATION mbi;
    if (fn < 0x10000 || !VirtualQuery((const void*)(uintptr_t)fn, &mbi, sizeof(mbi))) return false;
    if (mbi.State != MEM_COMMIT || mbi.Type != MEM_IMAGE || !(mbi.Protect & (PAGE_EXECUTE | PAGE_EXECUTE_READ | PAGE_EXECUTE_READWRITE | PAGE_EXECUTE_WRITECOPY)))
        return false;
    static int next = 0;
    known[next] = fn;
    next = (next + 1) % 8;
    return true;
}

u32 U(u32 a) { return *(volatile const u32*)(uintptr_t)a; }
float F(u32 a) { return *(volatile const float*)(uintptr_t)a; }
float Abs(float v) { return v < 0 ? -v : v; }
bool Finite3(const float* v) { return Abs(v[0]) < 1e6f && Abs(v[1]) < 1e6f && Abs(v[2]) < 1e6f; }  // not a number fails too

struct Checks {
    bool done, lookup, car, ctrlPut, pose;
} g_checks;
void Check() {
    if (g_checks.done) return;
    g_checks.done = true;
    g_checks.lookup = BytesMatch(kLookupFn, kLookupBytes, 8);
    g_checks.car = BytesMatch(kCarMoveFn, kCarMoveBytes, 8);
    g_checks.ctrlPut = BytesMatch(kCtrlPutFn, kCtrlPutBytes, 8);
    g_checks.pose = BytesMatch(kMatrixFn, kMatrixBytes, 8) && BytesMatch(kPoseFn, kPoseBytes, 8);
    Log("studio: objects: handle lookup %d, car placing %d, controller placing %d, pose rebuild %d (0 = that code differs from DP.exe 1.01b and is left alone)",
        g_checks.lookup, g_checks.car, g_checks.ctrlPut, g_checks.pose);
}

u32 Manager() {
    const u32 mgr = U(kObjMgrPtrVa);
    return Readable(mgr, kChainOff + 4) ? mgr : 0;
}
bool Alive(u32 p, u32 span) {
    if ((p & 3) || !Readable(p, span)) return false;
    const u32 vt = U(p);
    return vt >= 0x0076E000u && vt < 0x00885000u && !(U(p + 0xDC) & 0x80000060u);  // .rdata of DP.exe 1.01b
}
// The object of a handle, or 0: the game's own lookup, which knows a handle whose object is gone.
u32 Object(u32 handle) {
    const u32 mgr = Manager();
    if (!mgr || !g_checks.lookup || !handle) return 0;
    const u32 p = (u32)(uintptr_t)((LookupFn)(uintptr_t)kLookupFn)((void*)(uintptr_t)mgr, handle);
    return p && Alive(p, 0x168) && U(p + 0x3C) == handle ? p : 0;
}
u32 Kind(u32 p) { return U(p + 0x30) & 0xFF; }  // the bits above are draw flags
constexpr u32 kCarSpan = 0x12F4;  // up to the state bytes +12F0h, +12F1h
u32 Span(u32 kind) { return kind == 1 ? 0x960 : kind >= 2 && kind <= 8 ? 0x6D8 : kind == 0x53 ? kCarSpan : 0x168; }

// York drives this car now. Bit 8000h of +434h alone does not say it: the game raises it when he sits down (004DCF2Fh) and takes
// it off only where a car is handed to a computer driver, so every car he has driven keeps it for good. Hence his own state too:
// 87h and 88h are "behind the wheel".
bool DrivenNow(u32 car) {
    u32 state = 0;
    return (U(car + 0x434) & 0x8000u) && PlayerStateNow(&state) && (state == 0x87 || state == 0x88);
}

// ---- the controllers ----

u32 Controller(int slot) {
    const u32 physics = U(kPhysicsPtrVa);
    if (slot < 0 || slot > 127 || !Readable(physics, 4) || !Readable(physics + kControllersOff, 128 * 4)) return 0;
    const u32 c = U(physics + kControllersOff + (u32)slot * 4);
    if (!Readable(c, 4) || !Readable(U(c), 0x44)) return 0;
    const u32 vt = U(c);
    // a box controller's table ends at +3Ch (numbers follow it in the library), so +40h is asked for only where a capsule is read
    return Runs(U(vt + 0x0C)) && Runs(U(vt + 0x34)) && Runs(U(vt + 0x38)) ? c : 0;
}
// Type (0 box, 1 capsule) and centre of the controller in a slot; false when there is none or its numbers make no sense.
bool ControllerAt(int slot, const float from[3], int* type, float centre[3]) {
    const u32 c = Controller(slot);
    if (!c) return false;
    const u32 vt = U(c);
    *type = ((CtrlTypeFn)(uintptr_t)U(vt + 0x34))((void*)(uintptr_t)c);
    const double* at = ((CtrlPlaceFn)(uintptr_t)U(vt + 0x0C))((void*)(uintptr_t)c);
    if ((*type != 0 && *type != 1) || !Readable((u32)(uintptr_t)at, 24)) return false;
    for (int i = 0; i < 3; ++i) centre[i] = (float)at[i];
    // the game parks a controller it does not want 10000 units up: that is not where the character's collision is
    return Finite3(centre) && Abs(centre[0] - from[0]) < 60.f && Abs(centre[1] - from[1]) < 60.f && Abs(centre[2] - from[2]) < 60.f;
}
bool Capsule(int slot, const float feet[3], float out[5]) {
    int type = 0;
    if (!ControllerAt(slot, feet, &type, out) || type != 1) return false;
    const u32 c = Controller(slot), vt = U(c);
    if (!Runs(U(vt + 0x40))) return false;
    out[3] = ((CtrlSizeFn)(uintptr_t)U(vt + 0x38))((void*)(uintptr_t)c);
    out[4] = ((CtrlSizeFn)(uintptr_t)U(vt + 0x40))((void*)(uintptr_t)c);
    return out[3] > 0.05f && out[3] < 60.f && out[4] >= 0.f && out[4] < 200.f;
}

// ---- what was moved ----

struct Moved {
    u32 handle, object;
    float at[3], yaw;
};
constexpr int kMovedMax = 128;
Moved g_moved[kMovedMax];
int g_movedCount = 0;
Moved* MovedOf(u32 handle) {
    for (int i = 0; i < g_movedCount; ++i)
        if (g_moved[i].handle == handle) return &g_moved[i];
    return nullptr;
}
void Forget(Moved* m) { *m = g_moved[--g_movedCount]; }

// A car that was placed, looked at again half a second later: what the game's update made of the request.
struct CarWatch {
    u32 handle, object;
    int frames;
} g_carWatch;

u32 Put(u32 p, const float at[3], float yaw, bool dragging) {
    const u32 kind = Kind(p);
    if (kind == 9) return kEditedFixed;  // a car of the traffic follows its road
    if (kind == 1) {
        if (!PlayerObjectNow()) return kEditedFixed;  // a scene on the engine: his update, which carries the move out, does not run
        const float place[4] = {at[0], at[1], at[2], yaw};
        CheatYorkTo(place);
        return kEditedOk;
    }
    volatile float* pos = (volatile float*)(uintptr_t)(p + 0x58);
    if (kind == 0x53) {
        if (!g_checks.car || !Readable(p, kCarSpan)) return kEditedFixed;
        if (DrivenNow(p)) return kEditedDriven;
        volatile u32* flags = (volatile u32*)(uintptr_t)(p + 0x434);
        volatile u8* state = (volatile u8*)(uintptr_t)(p + 0x12F0);
        static int said = 0;
        const bool tell = !dragging && said < 40;
        if (tell) Log("studio: car %08X before: flags %08X, state %u, body %08X, boxes %08X", U(p + 0x3C), *flags, *state, U(p + 0x26C), U(p + 0x264));
        const float to[4] = {at[0], at[1], at[2], 1.f}, rot[4] = {F(p + 0x78), yaw, F(p + 0x80), F(p + 0x84)};
        ((CarMoveFn)(uintptr_t)kCarMoveFn)((void*)(uintptr_t)p, to, rot);
        // The call raises 20000000h: at its next update (FUN_005502C0) a car WITH a physics body drops it (FUN_00718F00) and lies
        // down on the ground. A car without a body only loses the bit and gets the state byte +12F0h = 0 there; it is spared the
        // bit while it is dragged, and the byte is written here: with bit 8000h left from an old drive and the byte at 1 the
        // game would go on running the player's after-step (FUN_005577D0) for it.
        if (!U(p + 0x26C)) {
            *state = 0;
            if (dragging) *flags &= ~0x20000000u;
        }
        // The car's fixed collision boxes (+264h) do not follow: FUN_0054F000 builds them only when there are none. So, once the
        // car is let go, the game is asked for what it does when York gets out (004DCF50h raises the same bit): with 10000000h
        // and without 800000h the update frees the car's physics, boxes included, and builds the boxes where the car stands
        // (00550385h..005503CEh). Its own update does it, not this call.
        if (!dragging && !(*flags & 0x800000u)) *flags |= 0x10000000u;
        if (tell) {
            ++said;
            Log("studio: car %08X asked: flags %08X, state %u, body %08X, boxes %08X", U(p + 0x3C), *flags, *state, U(p + 0x26C), U(p + 0x264));
            g_carWatch = {U(p + 0x3C), p, 30};
        }
        return kEditedOk;
    }
    if (kind >= 2 && kind <= 8) {
        if (!Readable(p, 0x6D8)) return kEditedGone;
        const int slot = (int)U(p + 0x6D4);
        const float feet[3] = {pos[0], pos[1], pos[2]};
        float centre[3];
        int type = 0;
        const bool has = g_checks.ctrlPut && ControllerAt(slot, feet, &type, centre);
        pos[0] = at[0], pos[1] = at[1], pos[2] = at[2];
        *(volatile float*)(uintptr_t)(p + 0x7C) = yaw;
        *(volatile float*)(uintptr_t)(p + 0x6C) = yaw;
        if (has) {
            const float to[4] = {at[0] + centre[0] - feet[0], at[1] + centre[1] - feet[1], at[2] + centre[2] - feet[2], 1.f};
            ((CtrlPutFn)(uintptr_t)kCtrlPutFn)((void*)(uintptr_t)U(kPhysicsPtrVa), slot, to);
        }
        return kEditedOk;
    }
    if (!g_checks.pose) return kEditedFixed;
    pos[0] = at[0], pos[1] = at[1], pos[2] = at[2];
    *(volatile float*)(uintptr_t)(p + 0x7C) = yaw;
    *(volatile float*)(uintptr_t)(p + 0x6C) = yaw;
    ((MatrixFn)(uintptr_t)kMatrixFn)((void*)(uintptr_t)p, 1, 0);
    ((PoseFn)(uintptr_t)kPoseFn)((void*)(uintptr_t)p, 0);
    return kEditedOk;
}

u32 Apply(const ViewEdit& e) {
    static int said = 0;
    if (e.op == kEditRestoreAll) {
        int back = 0;
        while (g_movedCount) {
            Moved m = g_moved[g_movedCount - 1];
            --g_movedCount;
            const u32 p = Object(m.handle);
            if (p && p == m.object) back += Put(p, m.at, m.yaw, false) == kEditedOk;
        }
        Log("studio: %d moved objects put back", back);
        return kEditedOk;
    }
    const u32 p = Object(e.handle);
    Moved* was = MovedOf(e.handle);
    if (was && was->object != p) {  // the handle is another thing's now
        Forget(was);
        was = nullptr;
    }
    if (!p) {
        return kEditedGone;
    }
    if (e.op == kEditRestore) {
        if (!was) return kEditedOk;
        const Moved m = *was;
        Forget(was);
        const u32 r = Put(p, m.at, m.yaw, false);
        Log("studio: object %08X (type %02X) put back at %d %d %d: %u", e.handle, Kind(p), (int)m.at[0], (int)m.at[1], (int)m.at[2], r);
        return r;
    }
    if (!was && g_movedCount >= kMovedMax) return kEditedFull;
    const Moved first = {e.handle, p, {F(p + 0x58), F(p + 0x5C), F(p + 0x60)}, F(p + 0x7C)};
    const u32 r = Put(p, e.at, e.yaw, e.op == kEditDrag);
    if (r == kEditedOk && !was && Finite3(first.at)) g_moved[g_movedCount++] = first;
    if (e.op == kEditPlace && said < 200) {
        ++said;
        Log("studio: object %08X (type %02X, %04X/%04X) placed at %d %d %d, heading %d: %u", e.handle, Kind(p), U(p + 0x2C) & 0xFFFF, U(p + 0x2C) >> 16, (int)e.at[0],
            (int)e.at[1], (int)e.at[2], (int)(e.yaw * 57.3f), r);
    }
    return r;
}

// ---- the list ----

struct Near {
    u32 object, handle;
    float d2;
};
Near g_near[kViewObjects];
int g_nearCount = 0;
DWORD g_walked = 0;

void Walk(const float eye[3]) {
    g_nearCount = 0;
    ForgetRegions();
    const u32 mgr = Manager();
    if (!mgr) return;
    u32 p = U(mgr + kChainOff);
    int seen = 0;
    for (int steps = 0; p && steps < 20000; ++steps) {
        if (p >= mgr && p < mgr + kHeadsEnd) {  // the head of a group: a link and nothing else
            if (!Readable(p, 0x58)) break;
            p = U(p + 0x54);
            continue;
        }
        if ((p & 3) || !Readable(p, 0x168)) break;  // not a chain any more
        const u32 next = U(p + 0x54);
        const u32 vt = U(p), kind = Kind(p);
        const float at[3] = {F(p + 0x58), F(p + 0x5C), F(p + 0x60)};
        const float dx = at[0] - eye[0], dy = at[1] - eye[1], dz = at[2] - eye[2], d2 = dx * dx + dy * dy + dz * dz;
        if (vt >= 0x0076E000u && vt < 0x00885000u && !(U(p + 0xDC) & 0x80000060u) && U(p + 0x3C) && Finite3(at) && d2 < kReach * kReach &&
            (U(p + 0x160) || (kind >= 1 && kind <= 9))) {
            ++seen;
            int i = g_nearCount < kViewObjects ? g_nearCount++ : kViewObjects - 1;  // the nearest ones, in order
            if (i == g_nearCount - 1 || d2 < g_near[i].d2) {
                for (; i > 0 && g_near[i - 1].d2 > d2; --i) g_near[i] = g_near[i - 1];
                g_near[i] = {p, U(p + 0x3C), d2};
            }
        }
        p = next;
    }
    static int said = 0;
    if (said < 3) {
        ++said;
        Log("studio: objects: %d within %d units of the camera, %d listed", seen, (int)kReach, g_nearCount);
    }
}

void Describe(u32 p, ViewObject& o) {
    const u32 kind = Kind(p);
    o = {};
    o.handle = U(p + 0x3C);
    o.kind = kind;
    o.category = (u16)(U(p + 0x2C) & 0xFFFF);
    o.subtype = (u16)(U(p + 0x2C) >> 16);
    o.x = F(p + 0x58), o.y = F(p + 0x5C), o.z = F(p + 0x60), o.yaw = F(p + 0x7C);
    if (!(Abs(o.yaw) < 100.f)) o.yaw = 0.f;
    const float feet[3] = {o.x, o.y, o.z};
    const bool driven = kind == 0x53 && Readable(p, kCarSpan) && DrivenNow(p);
    const bool can = kind == 1 ? PlayerObjectNow() != 0 : (kind == 0x53 ? g_checks.car && !driven : kind >= 2 && kind <= 8 ? true : kind != 9 && g_checks.pose);
    o.flags = (can ? kObjMovable : 0u) | (MovedOf(o.handle) ? kObjMoved : 0u);
    for (int i = 0; i < 6; ++i) o.box[i] = F(p + (i < 3 ? 0xE0 : 0xF4 - 12) + (u32)i * 4);
    if (ViewShapeOk(o.box, o.box + 3, 3, feet, 5000.f)) o.flags |= kObjBox;
    if (kind == 1 && Readable(p, 0x960)) {
        if (Capsule((int)U(p + 0x950), feet, o.capsule)) o.flags |= kObjCapsule;
        int type = 0;
        if (ControllerAt((int)U(p + 0x94C), feet, &type, o.solid) && type == 0) {
            // the box's own half extents: slot +38h of a box controller returns their address (three floats); the numbers of
            // his set-up code stand in only when that answer makes no sense
            o.solid[3] = 3.2f, o.solid[4] = 2.0f, o.solid[5] = 3.2f;
            const u32 c = Controller((int)U(p + 0x94C));
            const float* half = c ? ((CtrlExtentsFn)(uintptr_t)U(U(c) + 0x38))((void*)(uintptr_t)c) : nullptr;
            if (half && Readable((u32)(uintptr_t)half, 12) && Finite3(half) && half[0] > 0.05f && half[0] < 60.f && half[1] > 0.05f && half[1] < 60.f && half[2] > 0.05f && half[2] < 60.f)
                o.solid[3] = half[0], o.solid[4] = half[1], o.solid[5] = half[2];
            o.flags |= kObjSolid;
        }
        lstrcpynA(o.name, "York", sizeof(o.name));
    } else if (kind >= 2 && kind <= 8 && Readable(p, 0x6D8)) {
        if (Capsule((int)U(p + 0x6D4), feet, o.capsule)) o.flags |= kObjCapsule;
        if (kind == 2) {
            if (o.subtype > 0x7F00 && o.subtype <= 0x7F00 + 49) o.resident = o.subtype - 0x7F00u;
            if (!NpcNameOf(p, o.name, sizeof(o.name))) o.name[0] = 0;
        }
    }
    for (char& c : o.name)
        if (c && (c < 0x20 || c > 0x7E)) c = '?';
    o.name[sizeof(o.name) - 1] = 0;
}

}  // namespace

// The things near the camera, nearest first. The whole chain is walked four times a second; in between the list is only looked up
// again by handle, so a thing that is gone is left out at once.
int StudioObjectsFill(ViewObject* out, int max, const float eye[3]) {
    Check();
    const DWORD now = GetTickCount();
    if (!g_walked || now - g_walked >= 250) {
        g_walked = StampNow();
        Walk(eye);
    }
    int n = 0;
    for (int i = 0; i < g_nearCount && n < max; ++i) {
        const u32 p = Object(g_near[i].handle);
        if (!p || p != g_near[i].object || !Readable(p, Span(Kind(p)))) continue;
        Describe(p, out[n]);
        ++n;
    }
    return n;
}

// A world is loaded, for the Studio: York's update ran a moment ago, or (a scene on the engine does not update him) the game's own
// handle of the player still finds him.
bool StudioWorldLoaded() {
    if (PlayerObjectNow()) return true;
    Check();
    const u32 p = Object(U(kPlayerHandleVa));
    return p && Kind(p) == 1 && Readable(p, Span(1));
}

// An edit of the Studio, if there is a new one. Once a frame, on the game's thread.
void StudioEditFrame(ViewBlock* b, bool inWorld) {
    static u32 last = 0;
    static bool known = false;
    Check();
    const u32 seq = b->editSeq;
    if (!known) {  // what stands there from before this game began is not for it
        known = true;
        last = seq;
    }
    for (int i = g_movedCount - 1; i >= 0; --i)  // what the game has taken away needs no first place any more
        if (!inWorld || Object(g_moved[i].handle) != g_moved[i].object) Forget(&g_moved[i]);
    b->moved = (u32)g_movedCount;
    if (g_carWatch.frames && !--g_carWatch.frames) {
        const u32 car = inWorld ? Object(g_carWatch.handle) : 0;
        if (car && car == g_carWatch.object && Readable(car, kCarSpan))
            Log("studio: car %08X later: flags %08X, state %u, body %08X, boxes %08X, at %d %d %d", g_carWatch.handle, U(car + 0x434), *(volatile u8*)(uintptr_t)(car + 0x12F0),
                U(car + 0x26C), U(car + 0x264), (int)F(car + 0x58), (int)F(car + 0x5C), (int)F(car + 0x60));
    }
    if (seq == last) return;
    const u32 op = b->editOp, handle = b->editHandle;
    const float at[4] = {b->editAt[0], b->editAt[1], b->editAt[2], b->editAt[3]};
    __sync_synchronize();
    if (b->editSeq != seq) return;  // being written: the next frame has all of it
    last = seq;
    ViewEdit e;
    const u32 result = !inWorld ? kEditedGone : ViewEditRead(op, handle, at, &e) ? Apply(e) : kEditedBad;
    b->editResult = result;
    b->moved = (u32)g_movedCount;
    __sync_synchronize();
    b->editAck = seq;
}

}  // namespace ufx
