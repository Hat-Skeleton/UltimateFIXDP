// The block of memory the game and DPQuest Studio share while the Studio shows the game's picture (modules/studio_view.cpp and
// studio/src/view.rs). It is a named block on this computer: nothing of it goes over a network.
//
// The game writes the picture, what it was taken with and where the characters stand; the Studio writes that it is there, how
// large it wants the picture and how the camera should fly. Everything the game reads from it is a number and is narrowed here.
//
// The pictures go round three places. The writer moves to the next one each time, so the picture a reader began to copy is left
// alone for two more; `slotSeq` (0 while a place is being written) tells the reader if it was too slow all the same.
#pragma once
#include <stdint.h>

namespace ufx {

struct ViewObject {
    uint32_t slot;      // 0..127 the game's list of characters, 128 York
    uint32_t kind;      // the game's type: 1 York, 2 resident, 3 enemy, 4 crowd, 5..8 animals and the like
    uint32_t resident;  // the resident's number (1..49), 0 for others
    float x, y, z, yaw;
    uint32_t frames;    // the length of the motion that plays
    char name[24];      // ASCII, ended by 0
};
static_assert(sizeof(ViewObject) == 56, "studio/src/view.rs reads this by offsets");

constexpr uint32_t kViewMagic = 0x56584655, kViewVersion = 1;  // "UFXV"
constexpr int kViewSlots = 3, kViewObjects = 129;
constexpr uint32_t kViewMaxW = 1600, kViewMaxH = 1000, kViewSlotBytes = kViewMaxW * kViewMaxH * 4, kViewPixels = 8192;
constexpr uint32_t kViewBytes = kViewPixels + kViewSlotBytes * (uint32_t)kViewSlots;

enum { kViewForward = 1, kViewBack = 2, kViewLeft = 4, kViewRight = 8, kViewUp = 16, kViewDown = 32, kViewFast = 64, kViewSlow = 128 };
enum { kViewFree = 1, kViewFrozen = 2, kViewNoHud = 4 };

struct ViewBlock {
    // the game's part
    uint32_t magic, version, bytes, pid;         // 0
    uint32_t width, height;                      // 16: the picture, rows of width * 4 bytes, blue first
    uint32_t latest, frames;                     // 24: the place of the newest picture; how many there have been
    uint32_t slotSeq[kViewSlots];                // 32
    uint32_t inGame;                             // 44: 1 while York is in the world
    float slotProj[kViewSlots][16];              // 48: the world to the picture, row vector times matrix
    uint32_t objectSeq, objectCount;             // 240: odd while the list is being written
    uint32_t state, failures;                    // 248: kViewFree..., pictures that could not be taken
    uint32_t spare[2];                           // 256
    // the Studio's part
    uint32_t alive;                              // 264: grows five times a second while the program runs
    uint32_t beat;                               // 268: grows with every picture the program shows; none asked for = none taken
    uint32_t wantW, wantH;                       // 272: the largest size it can use
    uint32_t command, flags;                     // 280: a new `command` = take over `flags`
    int32_t lookX, lookY;                        // 288: how far the mouse has gone in all, in its own steps
    uint32_t keys, speed;                        // 296: the keys held; percent of the camera's own speed
    uint32_t spare2[52];                         // 304
    ViewObject objects[kViewObjects];            // 512
};
static_assert(sizeof(ViewBlock) == 512 + sizeof(ViewObject) * kViewObjects && sizeof(ViewBlock) <= kViewPixels, "the pictures begin after it");

// The picture's size: the back buffer's shape, no larger than it, than what is asked for and than a place holds. Even numbers.
inline bool ViewFit(uint32_t bw, uint32_t bh, uint32_t wantW, uint32_t wantH, uint32_t* w, uint32_t* h) {
    if (bw < 64 || bh < 64 || bw > 16384 || bh > 16384) return false;
    uint32_t mw = wantW < 320 ? 320 : wantW > kViewMaxW ? kViewMaxW : wantW, mh = wantH < 200 ? 200 : wantH > kViewMaxH ? kViewMaxH : wantH;
    if (mw > bw) mw = bw;
    if (mh > bh) mh = bh;
    if (mw * bh <= mh * bw) *w = mw, *h = mw * bh / bw;
    else *h = mh, *w = mh * bw / bh;
    *w &= ~1u;
    *h &= ~1u;
    return *w >= 16 && *h >= 16;
}

inline int ViewNextSlot(uint32_t latest) { return latest >= (uint32_t)kViewSlots - 1 ? 0 : (int)latest + 1; }

// How the camera flies, from the numbers of the Studio.
struct ViewSteer {
    int32_t lookX, lookY;
    bool known;  // the first numbers are only where the mouse stands
};
struct ViewMove {
    float yaw, pitch;            // to add, radians
    float forward, side, up;     // -1..1
    float speed;                 // times the camera's own
};
inline void ViewRead(ViewSteer& s, int32_t lookX, int32_t lookY, uint32_t keys, uint32_t speed, ViewMove* out) {
    int32_t dx = (int32_t)((uint32_t)lookX - (uint32_t)s.lookX), dy = (int32_t)((uint32_t)lookY - (uint32_t)s.lookY);
    if (!s.known) dx = dy = 0;
    s.lookX = lookX, s.lookY = lookY, s.known = true;
    const int32_t most = 400;  // of one frame: about 70 degrees
    dx = dx > most ? most : dx < -most ? -most : dx;
    dy = dy > most ? most : dy < -most ? -most : dy;
    out->yaw = (float)-dx * 0.003f;  // the world is right-handed as seen: a larger yaw turns to the left (freecam.cpp)
    out->pitch = (float)-dy * 0.003f;
    const auto pair = [keys](uint32_t plus, uint32_t minus) { return (keys & plus ? 1.f : 0.f) - (keys & minus ? 1.f : 0.f); };
    out->forward = pair(kViewForward, kViewBack);
    out->side = pair(kViewRight, kViewLeft);
    out->up = pair(kViewUp, kViewDown);
    const uint32_t percent = speed < 5 ? 5 : speed > 1000 ? 1000 : speed;
    out->speed = (float)percent / 100.f * (keys & kViewFast ? 3.f : 1.f) * (keys & kViewSlow ? 0.25f : 1.f);
}

}  // namespace ufx
