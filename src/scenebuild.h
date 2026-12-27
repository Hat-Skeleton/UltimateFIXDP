// A scene of a quest (step kind "scene"): the author's shots turned into commands of the game's own event scripts, the way the
// game's scenes are made (docs/technical/12-event-scripts.md). A quest file holds only numbers and texts: this is what writes the
// script. Nothing of Windows or of the game here: tests/test_dpquest.cpp.
#pragma once
#include "dpquest.h"

namespace ufx {

constexpr int kActorYork = 0x7F64, kActorNone = 0xFFFF;
constexpr int kActorQuest = 0x7CF7;    // the number the quest's character gets for a scene: no script and no object of the game has it
constexpr int kSceneMsgFirst = 0x4440; // the lines of the shots, one record each
constexpr int kStandYork = 0x2413;     // how York stands (the game's scenes put him back to it)

struct SceneCode {
    unsigned char* at;
    unsigned size, room;
    bool full;
    int block;  // where the open block's header is, -1 = none

    void Byte(unsigned v) {
        if (size < room) at[size++] = (unsigned char)v;
        else full = true;
    }
    void Half(unsigned v) { Byte(v & 0xFF), Byte(v >> 8 & 0xFF); }
    void Word(unsigned v) { Half(v & 0xFFFF), Half(v >> 16); }
    void Real(float v) {
        unsigned bits;
        const unsigned char* from = (const unsigned char*)&v;
        bits = from[0] | from[1] << 8 | from[2] << 16 | (unsigned)from[3] << 24;
        Word(bits);
    }
    // the header of a command: its parameters are `length` bytes in `count` values
    void Op(unsigned op, unsigned count, unsigned length, bool opens = false) {
        if (opens) block = (int)size;
        Half(0), Half(length), Byte(op), Byte(count), Byte(opens ? 1 : 0), Byte(0);
    }
    void Close() {  // a block ends with End, and its header holds how long it is behind its own parameters
        Op(0x01, 0, 0);
        if (full || block < 0) return;
        const unsigned length = size - ((unsigned)block + 8 + (at[block + 2] | at[block + 3] << 8));
        at[block] = (unsigned char)(length & 0xFF), at[block + 1] = (unsigned char)(length >> 8);
        block = -1;
    }
    void WaitFor(unsigned kind) { Op(0x11, 2, 4), Half(kind), Half(kActorNone); }
    void Wait(unsigned frames) { Op(0x0F, 1, 4), Word(frames); }
    void Fade(unsigned frames, bool out) { Op(0x90, 3, 10), Word(frames), Half(out ? 1 : 0), Word(0xFF000000u); }
    void Mode(bool scene) { Op(0x85, 2, 4), Half(scene ? 1 : 0), Half(0); }
    void Skippable(bool on) { Op(0x12, 1, 1), Byte(on ? 1 : 0); }
    void Join(unsigned actor) { Op(0x87, 3, 6), Half(actor), Half(0xFFFF), Half(0xFFFF); }
    void Message(unsigned id) { Op(0x80, 3, 8), Word(id), Half(kActorNone), Half(0); }
    void CameraTrack() { Op(0x27, 1, 2, true), Half(0); }
    void CameraRelease() { Op(0x32, 8, 18), Word(0), Byte(1), Half(0), Half(kActorNone), Half(1), Byte(0), Half(0), Half(0), Half(0); }
    void CameraFov(unsigned frames, float fov) { Op(0x2C, 2, 8), Word(frames), Real(fov); }
    void CameraSet(unsigned frames, const float eye[3], const float target[3]) {
        Op(0x28, 7, 28), Word(frames);
        for (int i = 0; i < 3; ++i) Real(eye[i]);
        for (int i = 0; i < 3; ++i) Real(target[i]);
    }
    void Motion(unsigned actor, int motion, unsigned blend) {
        Op(0x1C, 2, 4, true), Half(actor), Half(0);
        Op(0x22, 5, 11), Word(0), Half((unsigned)motion), Half(0), Half(blend), Byte(0);
        Close();
    }
};

constexpr int kFadeOut = 20, kFadeIn = 40;

// The view of a shot. frames 0 = a cut, else the camera goes there from where it is: the place and the angle are two tracks, for
// each command of a track waits until it is done.
inline void SceneView(SceneCode& c, const SceneShot& s, unsigned frames, bool first) {
    const float eye[3] = {(float)s.x / 1000.f, (float)s.y / 1000.f, (float)s.z / 1000.f}, target[3] = {(float)s.tx / 1000.f, (float)s.ty / 1000.f, (float)s.tz / 1000.f};
    c.CameraTrack();
    if (first) c.CameraRelease();
    if (!frames) c.CameraFov(0, (float)s.fov / 1000.f);
    c.CameraSet(frames, eye, target);
    c.Close();
    if (!frames) return;
    c.CameraTrack();
    c.CameraFov(frames, (float)s.fov / 1000.f);
    c.Close();
}

// A shot counted from York becomes one of the world: york = his place, sn and cs = of his heading.
inline void SceneFromYork(SceneShot& s, const float york[3], float sn, float cs) {
    if (!s.rel) return;
    s.rel = 0;
    int* points[2] = {&s.x, &s.tx};
    for (int* p : points) {
        const float side = (float)p[0], ahead = (float)p[2];
        p[0] = (int)(york[0] * 1000.f + side * cs + ahead * sn);
        p[1] = (int)(york[1] * 1000.f + (float)p[1]);
        p[2] = (int)(york[2] * 1000.f - side * sn + ahead * cs);
    }
}

// The scene of step `step` (from 1) into code[room]; the length, 0 = it has no shots or does not fit.
// motion[i] = the game's number of the motion shot i plays, 0 = none; character = the quest's character stands there;
// idle = the motion he stands with after the scene.
inline unsigned SceneBuild(const SceneShot* shots, int step, const int* motion, bool character, int idle, unsigned char* code, unsigned room) {
    SceneCode c = {code, 0, room, false, -1};
    int at[kSceneShots], n = 0;
    for (int i = 0; i < kSceneShots; ++i)
        if (shots[i].step == step && n < kStepShots) at[n++] = i;
    if (!n) return 0;
    bool york = false, moved = false;
    auto play = [&](int i, unsigned blend) {
        const SceneShot& s = shots[i];
        if (!motion[i] || !s.who || (s.who == 2 && !character)) return;
        c.Motion(s.who == 1 ? kActorYork : kActorQuest, motion[i], blend);
        (s.who == 1 ? york : moved) = true;
    };
    if (character) c.Join(kActorQuest);
    c.Mode(true);
    c.Fade(kFadeOut, true);
    c.WaitFor(101);
    SceneView(c, shots[at[0]], 0, true);
    play(at[0], 0);
    c.WaitFor(5);
    c.Wait(15);
    c.Fade(kFadeIn, false);
    for (int k = 0; k < n; ++k) {
        const SceneShot& s = shots[at[k]];
        const unsigned glide = k ? (unsigned)s.move * 6 : 0;  // tenths of a second -> frames of 1/60
        if (k) {
            SceneView(c, s, glide, false);
            play(at[k], 20);
        }
        if (s.line[0]) c.Message((unsigned)(kSceneMsgFirst + k));
        c.Wait(glide + (unsigned)s.hold * 6);
        c.WaitFor(0);  // the line has been read, the camera has come, the screen is lit
    }
    c.Fade(kFadeOut, true);
    c.WaitFor(101);
    if (york) c.Motion(kActorYork, kStandYork, 0);
    if (moved && idle) c.Motion(kActorQuest, idle, 0);
    c.WaitFor(0);
    c.Wait(30);
    c.Fade(60, false);
    c.Mode(false);
    c.Op(0x01, 0, 0);
    return c.full ? 0 : c.size;
}

}  // namespace ufx
