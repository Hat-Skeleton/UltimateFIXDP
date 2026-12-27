// The game's picture inside DPQuest Studio, and the camera flown from there.
//
// The Studio asks for it (POST /api/view, editor_server.cpp); the mod makes a named block of memory (viewblock.h) and answers with
// its number. From then on, while the Studio shows pictures and not faster than it does, the finished frame is made small on the
// video card, brought into the computer's memory by a surface that is read a frame or two later (reading at once would make the
// processor wait for the video card), and copied into the block. Nobody looks: nothing is copied, nothing is kept on the card.
//
// The other way come numbers only: what the mouse and the keys of the Studio's window do with the free camera. The game's window
// does not have to be in front for that.
#include "../base.h"
#include "../ui/ui.h"
#include "../ui/d3d9.h"
#include "../viewblock.h"

namespace ufx {
int StudioObjects(ViewObject* out, int max);  // char_watch.cpp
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
struct Shot {
    void* surface;
    bool waiting;
    int age;  // frames since the card was asked for it
    float proj[16];
} g_shots[kViewSlots];
void *g_target = nullptr, *g_device = nullptr;
UINT g_w = 0, g_h = 0;
int g_next = 0;  // the surface the next picture goes into; the oldest waiting one when it waits itself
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
    Drop(g_target);
    for (Shot& s : g_shots) {
        Drop(s.surface);
        s.waiting = false;
    }
    g_w = g_h = 0;
    g_next = 0;
}

bool Make(void* dev, UINT w, UINT h) {
    Free();
    bool ok = SUCCEEDED(Method<TargetFn>(dev, kDevRenderTarget)(dev, w, h, kFmtX8R8G8B8, 0, 0, FALSE, &g_target, nullptr)) && g_target;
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

// The oldest picture that waits, into the block; one that is late is waited for.
void Collect(ViewBlock* b) {
    Shot* oldest = nullptr;  // they go round: the first that waits from the one to be used next
    for (int i = 0; i < kViewSlots && !oldest; ++i) {
        Shot& c = g_shots[(g_next + i) % kViewSlots];
        if (c.waiting) oldest = &c;
    }
    if (!oldest || oldest->age < 1) return;
    LockedRect lr = {};
    const HRESULT hr = Method<LockFn>(oldest->surface, kSurfLock)(oldest->surface, &lr, nullptr, kLockReadOnly | (oldest->age > 4 ? 0 : kLockDoNotWait));
    if (hr == kStillDrawing) return;
    oldest->waiting = false;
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
    b->latest = (u32)slot;
    ++b->frames;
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
    if (ok && !g_shots[g_next].waiting) {
        Shot& s = g_shots[g_next];
        StretchFn stretch = Method<StretchFn>(dev, kStretchRect);
        HRESULT hr = stretch(dev, back, nullptr, g_target, nullptr, kLinear);
        if (FAILED(hr)) {  // a smoothed (multisampled) back buffer cannot be made smaller in one go: first a plain copy of it
            void *tex = nullptr, *copy = nullptr;
            if (ui::PostCopyTarget(dev, bw, bh, fmt, &tex, &copy) && SUCCEEDED(stretch(dev, back, nullptr, copy, nullptr, kPoint)))
                hr = stretch(dev, copy, nullptr, g_target, nullptr, kLinear);
        }
        if (SUCCEEDED(hr)) hr = Method<DataFn>(dev, kGetRenderTargetData)(dev, g_target, s.surface);
        if (SUCCEEDED(hr)) {
            const float* m = (const float*)(uintptr_t)kViewProjVa;
            for (int i = 0; i < 16; ++i) s.proj[i] = m[i];
            s.waiting = true;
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
    const bool free = (flags & kViewFree) && PlayerObjectNow();
    if (free) {
        g_cfg.photoActive = 1;
        g_cfg.photoFreeze = (flags & kViewFrozen) ? 1 : 0;
        g_cfg.photoHud = (flags & kViewNoHud) ? 1 : 0;  // 1 = the game's own signs are hidden (SetHud)
    } else {
        PhotoModeLeave();
    }
    Log("studio: camera %s%s%s", free ? "free" : "the game's", free && (flags & kViewFrozen) ? ", the time stands" : "", free && (flags & kViewNoHud) ? ", no signs" : "");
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

// Once a frame from the Present hook, after the menu was drawn: the Studio sees what the player would.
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
    if (!g_cfg.photoActive) ours = g_steer.known = false;  // a camera that is let go later does not jump by what the mouse did meanwhile

    b->inGame = PlayerObjectNow() ? 1 : 0;
    b->state = (g_cfg.photoActive ? kViewFree : 0u) | (g_cfg.photoFreeze ? kViewFrozen : 0u) | (g_cfg.photoHud ? kViewNoHud : 0u);

    if (dev != g_device && g_device) Free();
    for (Shot& s : g_shots) ++s.age;
    static u32 lastBeat = 0;
    static DWORD lastTake = 0;
    if (!alive || !g_beat.Alive(b->beat, now, 1000)) {
        if (g_target && !alive) Free();
        else if (g_target) for (Shot& s : g_shots) s.waiting = false;
        return;
    }
    Collect(b);
    if (b->beat != lastBeat && now - lastTake >= 25) {  // a picture for each one shown, at most about forty a second
        lastBeat = b->beat;
        lastTake = now;
        Take(dev, b);
        ++b->objectSeq;
        __sync_synchronize();
        b->objectCount = b->inGame ? (u32)StudioObjects(b->objects, kViewObjects) : 0;
        __sync_synchronize();
        ++b->objectSeq;
    }
}

void StudioViewRelease() { Free(); }  // before the device is reset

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
