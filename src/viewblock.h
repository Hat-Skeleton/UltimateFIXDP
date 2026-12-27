// The block of memory the game and DPQuest Studio share while the Studio shows the game's picture (modules/studio_view.cpp and
// studio/src/view.rs). It is a named block on this computer: nothing of it goes over a network.
//
// The game writes the picture, what it was taken with and where the characters stand; the Studio writes that it is there, how
// large it wants the picture and how the camera should fly. Everything the game reads from it is a number and is narrowed here.
//
// The list of things belongs to the newest picture: both are read from the game at the same moment and given out together, so a
// frame drawn from the list lies on what the picture shows, also while the thing moves.
//
// The pictures go round three places. The writer moves to the next one each time, so the picture a reader began to copy is left
// alone for two more; `slotSeq` (0 while a place is being written) tells the reader if it was too slow all the same.
#pragma once
#include <stdint.h>

namespace ufx {

// One thing of the game's world near the camera. The shapes are the game's own numbers, in world units and along the world's axes.
enum { kObjMoved = 1, kObjMovable = 2, kObjBox = 4, kObjCapsule = 8, kObjSolid = 16 };
struct ViewObject {
    uint32_t handle;    // the game's handle of the object: what an edit names it by
    uint32_t kind;      // the game's type: 1 York, 2 resident, 3 enemy, 4 crowd, 5..8 animals and the like, 53h a car, 33h a house...
    uint32_t resident;  // the resident's number (1..49), 0 for others
    uint32_t flags;     // kObj...
    float x, y, z, yaw;
    float box[6];       // kObjBox: centre and half extents of the box the game tests the object's visibility with
    float capsule[5];   // kObjCapsule: the character controller's centre, radius and the height of its straight part
    float solid[6];     // kObjSolid: York's second controller, a box: centre and half extents
    uint16_t category, subtype;  // the object's +2Ch and +2Eh (a car's number is the subtype)
    char name[24];      // ASCII, ended by 0; empty when the type says it all
};
static_assert(sizeof(ViewObject) == 128, "studio/src/view.rs reads this by offsets");

constexpr uint32_t kViewMagic = 0x56584655, kViewVersion = 2;  // "UFXV"
constexpr int kViewSlots = 3, kViewObjects = 384;
constexpr uint32_t kViewMaxW = 1600, kViewMaxH = 1000, kViewSlotBytes = kViewMaxW * kViewMaxH * 4, kViewPixels = 65536;
constexpr uint32_t kViewBytes = kViewPixels + kViewSlotBytes * (uint32_t)kViewSlots;

enum { kViewForward = 1, kViewBack = 2, kViewLeft = 4, kViewRight = 8, kViewUp = 16, kViewDown = 32, kViewFast = 64, kViewSlow = 128 };
// kViewQuiet goes with kViewFree: the camera is only held still for a moment (York is dragged in the Studio), so the game shows
// none of the photo mode's own signs and keeps its own look and angle of view.
enum { kViewFree = 1, kViewFrozen = 2, kViewNoHud = 4, kViewQuiet = 8 };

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
    uint32_t moved, editAck;                     // 256: how many things stand where the Studio put them; the last edit taken
    // the Studio's part
    uint32_t alive;                              // 264: grows five times a second while the program runs
    uint32_t beat;                               // 268: grows with every picture the program shows; none asked for = none taken
    uint32_t wantW, wantH;                       // 272: the largest size it can use
    uint32_t command, flags;                     // 280: a new `command` = take over `flags`
    int32_t lookX, lookY;                        // 288: how far the mouse has gone in all, in its own steps
    uint32_t keys, speed;                        // 296: the keys held; percent of the camera's own speed
    uint32_t editSeq, editOp, editHandle;        // 304: a new `editSeq` = do this: kEdit... with the object of this handle
    float editAt[4];                             // 316: x y z and the heading
    uint32_t editResult;                         // 332: the game's answer to `editAck`: kEdited...
    uint32_t spare2[44];                         // 336
    ViewObject objects[kViewObjects];            // 512
};
static_assert(sizeof(ViewBlock) == 512 + sizeof(ViewObject) * kViewObjects && sizeof(ViewBlock) <= kViewPixels, "the pictures begin after it");

enum { kEditPlace = 1, kEditRestore = 2, kEditRestoreAll = 3, kEditDrag = 4 };
enum { kEditedOk = 0, kEditedGone = 1, kEditedFixed = 2, kEditedDriven = 3, kEditedBad = 4, kEditedFull = 5 };

// An edit as the game takes it: a known action, a place inside the world (it reaches 40000 units from its middle), a heading
// between -pi and pi.
struct ViewEdit {
    uint32_t op, handle;
    float at[3], yaw;
};
inline bool ViewEditRead(uint32_t op, uint32_t handle, const float at[4], ViewEdit* out) {
    if (op < kEditPlace || op > kEditDrag) return false;
    out->op = op;
    out->handle = handle;
    if (op == kEditRestoreAll) return true;
    if (!handle) return false;
    if (op == kEditRestore) return true;
    for (int i = 0; i < 3; ++i) {
        if (!(at[i] > -100000.f && at[i] < 100000.f)) return false;  // not a number fails both
        out->at[i] = at[i];
    }
    float yaw = at[3];
    if (!(yaw > -100.f && yaw < 100.f)) return false;
    const float pi = 3.14159265f;
    while (yaw > pi) yaw -= 2.f * pi;
    while (yaw < -pi) yaw += 2.f * pi;
    out->yaw = yaw;
    return true;
}

// Whether three numbers of the game are a place and three more a size one can draw.
inline bool ViewShapeOk(const float* centre, const float* half, int halves, const float from[3], float most) {
    for (int i = 0; i < 3; ++i)
        if (!(centre[i] - from[i] > -most && centre[i] - from[i] < most)) return false;
    for (int i = 0; i < halves; ++i)
        if (!(half[i] > 0.01f && half[i] < most)) return false;
    return true;
}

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
