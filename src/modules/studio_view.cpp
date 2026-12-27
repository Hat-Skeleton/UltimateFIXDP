// The game's picture inside DPQuest Studio, and the camera flown from there.
//
// The Studio asks for it (POST /api/view, editor_server.cpp); the mod makes a named block of memory (viewblock.h) and answers with
// its number. From then on, while the Studio shows pictures and not faster than it does, the finished frame is made small on the
// video card, brought into the computer's memory a few frames later (at once would make the
// processor wait for the video card), and copied into the block. Nobody looks: nothing is copied, nothing is kept on the card.
//
// The other way come numbers only: what the mouse and the keys of the Studio's window do with the free camera. The game's window
// does not have to be in front for that.
#include "../base.h"
#include "../ui/ui.h"
#include "../ui/d3d9.h"
#include "../viewblock.h"

namespace ufx {
int StudioObjectsFill(ViewObject* out, int max, const float eye[3]);  // studio_edit.cpp
void StudioEditFrame(ViewBlock* b, bool inWorld);
bool StudioWorldLoaded();
namespace {

using namespace d3d;
enum { kGetDesc = 12, kSurfLock = 13, kSurfUnlock = 14, kDevRenderTarget = 28, kGetRenderTargetData = 32, kStretchRect = 34, kCreatePlain = 36 };
constexpr DWORD kFmtX8R8G8B8 = 22, kPoolSystem = 2, kLinear = 2, kPoint = 1, kLockReadOnly = 0x10, kLockDoNotWait = 0x4000;
constexpr HRESULT kStillDrawing = (HRESULT)0x8876021CL;
constexpr u32 kViewProjVa = 0x01481238;  // the matrix the game draws the world with

typedef ULONG(WINAPI* ReleaseFn)(void*);
typedef HRESULT(WINAPI* TargetFn)(void*, UINT, UINT, DWORD, DWORD, DWORD, BOOL, void**, void*);
typedef HRESULT(WINAPI* PlainFn)(void*, UINT, UINT, DWORD, DWORD, void**, void*);
typedef HRESULT(WINAPI* StretchFn)(void*, void*, const RECT*, void*, const RECT*, DWORD);
typedef HRESULT(WINAPI* DataFn)(void*, void*, void*);
typedef HRESULT(WINAPI* LockFn)(void*, LockedRect*, const RECT*, DWORD);
typedef HRESULT(WINAPI* UnlockFn)(void*);

ViewBlock* volatile g_block = nullptr;  // set by the server's thread, once

// Only the thread that presents touches what follows
// A picture's way: made small on the card, two frames later asked for, a frame after that read. Asking for the contents of a target
// the card has not drawn yet makes the game's thread wait for the card (a player's log of 2026-12-27: about 5 ms a picture).
enum { kIdle = 0, kDrawn, kAsked };
struct Shot {
    void *target, *surface;
    int phase;
    int age;  // frames since the phase began
    float proj[16];
    u32 objectCount;  // how many of g_shotObjects are this picture's
} g_shots[kViewSlots];
// What stood where when each picture was taken. The picture reaches the Studio two or three frames later; a list read only then was
// ahead of it, and the frame of anything that moved was drawn beside its figure (seen by the user on 2026-12-27 while dragging York).
ViewObject g_shotObjects[kViewSlots][kViewObjects];
bool g_quiet = false;  // the Studio holds the camera still for a drag: none of the photo mode's signs
void* g_device = nullptr;
UINT g_w = 0, g_h = 0;
int g_next = 0;  // the one the next picture goes into; the oldest when all are on their way
bool g_refused = false;
u32 g_command = 0;
bool g_commandKnown = false;
ViewSteer g_steer;

struct Pulse {  // a number of the Studio that grows while it lives
    u32 value;
    DWORD at;
    bool known;
    bool Alive(u32 now, DWORD tick, DWORD limit) {
        if (!known || now != value) {
            const bool first = !known;
            known = true;
            value = now;
            if (!first) at = StampNow();
        }
        return at && tick - at < limit;
    }
} g_alive, g_beat;

void Drop(void*& p) {
    if (p) Method<ReleaseFn>(p, kRelease)(p);
    p = nullptr;
}
void Free() {
    for (Shot& s : g_shots) {
        Drop(s.target);
        Drop(s.surface);
        s.phase = kIdle;
    }
    g_w = g_h = 0;
    g_next = 0;
}

bool Make(void* dev, UINT w, UINT h) {
    Free();
    bool ok = true;
    for (Shot& s : g_shots) ok = ok && SUCCEEDED(Method<TargetFn>(dev, kDevRenderTarget)(dev, w, h, kFmtX8R8G8B8, 0, 0, FALSE, &s.target, nullptr)) && s.target;
    for (Shot& s : g_shots) ok = ok && SUCCEEDED(Method<PlainFn>(dev, kCreatePlain)(dev, w, h, kFmtX8R8G8B8, kPoolSystem, &s.surface, nullptr)) && s.surface;
    if (!ok) {
        Free();
        return false;
    }
    g_w = w;
    g_h = h;
    g_device = dev;
    Log("studio: the game's picture goes to DPQuest Studio at %ux%u", w, h);
    return true;
}

// Where the time goes, in the log now and then: small on the card, asked for, waited for, copied (millionths of a second)
struct Cost {
    u64 sum[4];
    u32 pictures;
    void Log() {
        if (pictures < 300) return;
        ufx::Log("studio: a picture costs the game's thread %u us to make small, %u to ask for, %u to wait for, %u to copy (%ux%u, average of %u)",
                 (u32)(sum[0] / pictures), (u32)(sum[1] / pictures), (u32)(sum[2] / pictures), (u32)(sum[3] / pictures), g_w, g_h, pictures);
        *this = {};
    }
} g_cost;
u64 Micro() {
    LARGE_INTEGER t;
    QueryPerformanceCounter(&t);
    static LARGE_INTEGER f = {};
    if (!f.QuadPart) QueryPerformanceFrequency(&f);
    return (u64)t.QuadPart * 1000000u / (u64)f.QuadPart;
}
void Lap(int part, u64* t) {
    const u64 now = Micro();
    g_cost.sum[part] += now - *t;
    *t = now;
}

// The pictures on their way, a step further; one that is late is waited for.
void Collect(void* dev, ViewBlock* b) {
    u64 t = Micro();
    for (Shot& s : g_shots) {
        if (s.phase != kDrawn || s.age < 2) continue;
        const HRESULT hr = Method<DataFn>(dev, kGetRenderTargetData)(dev, s.target, s.surface);
        s.phase = SUCCEEDED(hr) ? kAsked : kIdle;
        s.age = 0;
        if (FAILED(hr)) ++b->failures;
        Lap(1, &t);
    }
    Shot* oldest = nullptr;  // they go round: the first from the one to be used next
    for (int i = 0; i < kViewSlots && !oldest; ++i) {
        Shot& c = g_shots[(g_next + i) % kViewSlots];
        if (c.phase == kAsked) oldest = &c;
    }
    if (!oldest || oldest->age < 1) return;
    LockedRect lr = {};
    const HRESULT hr = Method<LockFn>(oldest->surface, kSurfLock)(oldest->surface, &lr, nullptr, kLockReadOnly | (oldest->age > 4 ? 0 : kLockDoNotWait));
    Lap(2, &t);
    if (hr == kStillDrawing) return;
    oldest->phase = kIdle;
    if (FAILED(hr) || !lr.bits || lr.pitch < (INT)(g_w * 4)) {
        if (SUCCEEDED(hr)) Method<UnlockFn>(oldest->surface, kSurfUnlock)(oldest->surface);
        ++b->failures;
        return;
    }
    const int slot = ViewNextSlot(b->latest);
    u8* to = (u8*)b + kViewPixels + kViewSlotBytes * (u32)slot;
    b->slotSeq[slot] = 0;
    __sync_synchronize();
    for (UINT y = 0; y < g_h; ++y) CopyMemory(to + y * g_w * 4, (const u8*)lr.bits + y * (UINT)lr.pitch, g_w * 4);
    for (int i = 0; i < 16; ++i) b->slotProj[slot][i] = oldest->proj[i];
    b->width = g_w;
    b->height = g_h;
    __sync_synchronize();
    b->slotSeq[slot] = b->frames + 1 ? b->frames + 1 : 1;
    __sync_synchronize();
    // the things as they stood in this picture, given out with it
    const u32 count = oldest->objectCount <= (u32)kViewObjects ? oldest->objectCount : 0;
    ++b->objectSeq;
    __sync_synchronize();
    if (count) CopyMemory(b->objects, g_shotObjects[oldest - g_shots], sizeof(ViewObject) * count);
    b->objectCount = count;
    __sync_synchronize();
    ++b->objectSeq;
    __sync_synchronize();
    b->latest = (u32)slot;
    ++b->frames;
    Lap(3, &t);
    ++g_cost.pictures;
    g_cost.Log();
    Method<UnlockFn>(oldest->surface, kSurfUnlock)(oldest->surface);
}

void Take(void* dev, ViewBlock* b) {
    UINT bw = 0, bh = 0, fmt = 0;
    void* back = ui::PostBackBuffer(dev, &bw, &bh, &fmt);
    if (!back) return;
    u32 w = 0, h = 0;
    bool ok = ViewFit(bw, bh, b->wantW, b->wantH, &w, &h);
    if (ok && (dev != g_device || w != g_w || h != g_h)) {
        ok = Make(dev, w, h);
        if (!ok && !g_refused) {
            g_refused = true;  // the log says it once; the Studio sees `failures` grow
            Log("studio: the surfaces for the picture (%ux%u) could not be made", w, h);
        }
    }
    if (ok && g_shots[g_next].phase == kIdle) {
        u64 t = Micro();
        Shot& s = g_shots[g_next];
        StretchFn stretch = Method<StretchFn>(dev, kStretchRect);
        HRESULT hr = stretch(dev, back, nullptr, s.target, nullptr, kLinear);
        if (FAILED(hr)) {  // a smoothed (multisampled) back buffer cannot be made smaller in one go: first a plain copy of it
            void *tex = nullptr, *copy = nullptr;
            if (ui::PostCopyTarget(dev, bw, bh, fmt, &tex, &copy) && SUCCEEDED(stretch(dev, back, nullptr, copy, nullptr, kPoint)))
                hr = stretch(dev, copy, nullptr, s.target, nullptr, kLinear);
        }
        Lap(0, &t);
        if (SUCCEEDED(hr)) {
            const float* m = (const float*)(uintptr_t)kViewProjVa;
            for (int i = 0; i < 16; ++i) s.proj[i] = m[i];
            float eye[3] = {0, 0, 0}, target[3], fov;
            s.objectCount = b->inGame && CameraView(eye, target, &fov) ? (u32)StudioObjectsFill(g_shotObjects[g_next], kViewObjects, eye) : 0;
            s.phase = kDrawn;
            s.age = 0;
            g_next = (g_next + 1) % kViewSlots;
        } else {
            ok = false;
        }
    }
    if (!ok) ++b->failures;
    Method<ReleaseFn>(back, kRelease)(back);
}

void Flags(ViewBlock* b) {
    const u32 command = b->command, flags = b->flags;
    if (!g_commandKnown) {
        g_commandKnown = true;
        g_command = command;
    }
    if (command == g_command) return;
    g_command = command;
    const bool free = (flags & kViewFree) && StudioWorldLoaded();
    g_quiet = free && (flags & kViewQuiet);
    if (free) {
        g_cfg.photoActive = 1;
        g_cfg.photoFreeze = (flags & kViewFrozen) ? 1 : 0;
        g_cfg.photoHud = (flags & kViewNoHud) ? 1 : 0;  // 1 = the game's own signs are hidden (SetHud)
    } else {
        PhotoModeLeave();
    }
    Log("studio: camera %s%s%s%s", free ? "free" : "the game's", free && (flags & kViewFrozen) ? ", the time stands" : "", free && (flags & kViewNoHud) ? ", no signs" : "",
        g_quiet ? ", held for a drag" : "");
}

}  // namespace

// The number the Studio opens the block by, 0 when it could not be made. From the editor server's thread.
u32 StudioViewOpen() {
    const DWORD pid = GetCurrentProcessId();
    if (g_block) return pid;
    wchar_t name[64];
    wsprintfW(name, L"Local\\UltimateFIXDP.View.%u", (unsigned)pid);
    HANDLE m = CreateFileMappingW(INVALID_HANDLE_VALUE, nullptr, PAGE_READWRITE, 0, kViewBytes, name);
    ViewBlock* b = m ? (ViewBlock*)MapViewOfFile(m, FILE_MAP_WRITE, 0, 0, kViewBytes) : nullptr;
    if (!b) {
        Log("studio: no memory for the picture (error %u)", (unsigned)GetLastError());
        if (m) CloseHandle(m);
        return 0;
    }
    b->version = kViewVersion;
    b->bytes = kViewBytes;
    b->pid = pid;
    __sync_synchronize();
    b->magic = kViewMagic;
    g_block = b;  // the handle stays open for as long as the game runs
    Log("studio: DPQuest Studio asked for the game's picture");
    return pid;
}

// Once a frame from the Present hook, after the filters and before the mod's own panels and menu.
void StudioViewFrame(void* dev) {
    ViewBlock* b = g_block;
    if (!b) return;
    const DWORD now = GetTickCount();
    static bool here = false, ours = false;
    const bool alive = g_alive.Alive(b->alive, now, 3000);
    if (alive) {
        Flags(b);
        if (g_cfg.photoActive && g_command) ours = true;
    }
    if (here && !alive) {
        Log("studio: DPQuest Studio is gone");
        if (ours) PhotoModeLeave();  // nobody would fly the camera any more
        ours = false;
        g_alive = {};
        g_beat = {};
        g_commandKnown = false;
        g_steer = {};
    }
    here = alive;
    if (!g_cfg.photoActive) ours = g_steer.known = g_quiet = false;  // a camera that is let go later does not jump by what the mouse did meanwhile

    // York's update does not run in a scene on the engine, and the Studio is wanted there too: see StudioWorldLoaded
    b->inGame = StudioWorldLoaded() ? 1 : 0;
    b->state = (g_cfg.photoActive ? kViewFree : 0u) | (g_cfg.photoFreeze ? kViewFrozen : 0u) | (g_cfg.photoHud ? kViewNoHud : 0u) | (g_quiet ? kViewQuiet : 0u);

    if (alive) StudioEditFrame(b, b->inGame != 0);

    if (dev != g_device && g_device) Free();
    for (Shot& s : g_shots) ++s.age;
    static u32 lastBeat = 0;
    static DWORD lastTake = 0;
    if (!alive || !g_beat.Alive(b->beat, now, 1000)) {
        if (g_w && !alive) Free();
        else for (Shot& s : g_shots) s.phase = kIdle;
        return;
    }
    Collect(dev, b);
    if (b->beat != lastBeat && now - lastTake >= 25) {  // a picture for each one shown, at most about forty a second
        lastBeat = b->beat;
        lastTake = now;
        Take(dev, b);  // (with the things as they stand now: Collect gives both out together)
    }
}

void StudioViewRelease() { Free(); }  // before the device is reset

// The free camera is on only because the Studio holds the picture still while something is dragged: the game shows it as play.
bool StudioCameraQuiet() { return g_quiet && g_cfg.photoActive; }

// The free camera, from the Studio's window (freecam.cpp, once for every picture of the world). False: the Studio is not there.
bool StudioSteer(float* yaw, float* pitch, float* forward, float* side, float* up, float* speed) {
    ViewBlock* b = g_block;
    if (!b || !g_alive.at) return false;
    ViewMove m;
    ViewRead(g_steer, b->lookX, b->lookY, b->keys, b->speed, &m);
    *yaw = m.yaw, *pitch = m.pitch, *forward = m.forward, *side = m.side, *up = m.up, *speed = m.speed;
    return true;
}

}  // namespace ufx
