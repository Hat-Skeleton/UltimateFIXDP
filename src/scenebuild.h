// A scene of a quest (step kind "scene"): the author's shots turned into commands of the game's own event scripts, the way the
// game's scenes are made (docs/technical/12-event-scripts.md). A quest file holds only numbers and texts: this is what writes the
// script. Nothing of Windows or of the game here: tests/test_dpquest.cpp.
#pragma once
#include "dpquest.h"

namespace ufx {

constexpr int kActorYork = 0x7F64, kActorNone = 0xFFFF;
constexpr int kActorQuest = 0x7CF7;    // the number the quest's character gets for a scene: no script and no object of the game has it
constexpr int kSceneMsgFirst = 0x4440; // the lines of the shots, one record each
constexpr int kNodYork = 0x2579;       // the head's movement the game gives York while he speaks, over his neck
constexpr int kNod = 0x26A8, kGestureA = 0x25BC, kGestureB = 0x25B7;  // the same for anybody; the hands of the women, from the waist up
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
    void Name(const char* bone) {  // its length counts the ending zero
        unsigned n = 0;
        while (bone[n]) ++n;
        Half(n + 1);
        for (unsigned i = 0; i <= n; ++i) Byte((unsigned char)bone[i]);
    }
    // a motion over a part of the body, above the one the whole body plays; off = it fades out
    void Layer(unsigned actor, int motion, const char* bone, bool on) {
        unsigned n = 0;
        while (bone[n]) ++n;
        Op(0x1C, 2, 4, true), Half(actor), Half(0);
        Op(0x3B, 6, 14 + n), Word(0), Half((unsigned)motion), Half(0), Half(on ? 30 : (unsigned)-30), Name(bone), Byte(0);
        Close();
    }
    void Face(unsigned actor, unsigned target) {  // turns to him at once
        Op(0x1C, 2, 4, true), Half(actor), Half(0);
        Op(0x20, 7, 25), Word(0), Half(target), Name(""), Word(0), Word(0), Word(0), Word(0);
        Close();
    }
    void Look(unsigned actor, unsigned target, bool on) {  // the eyes and the head
        Op(0x1C, 2, 4, true), Half(actor), Half(0);
        Op(0xB2, 7, 23), Byte(on ? 1 : 0), Half(on ? target : kActorNone), Word(0), Word(0), Word(0), Real(-1.f), Word(0);
        Close();
    }
    // An effect by its name, as the game's scenes play one that has no place (PlaySe, 8Dh: 13 values). Its commonest form in the
    // game's own scripts: play, no fade, the table's volume (-1), -1, the table's distances (-1, -1), no source, no point, no flags.
    void Sound(const char* name) {
        unsigned n = 0;
        while (name[n]) ++n;
        Op(0x8D, 13, n + 37), Name(name), Half(0), Half(0), Word(0), Half(0xFFFF), Half(0xFFFF), Half(0xFFFF), Half(0xFFFF), Half(kActorNone);
        Real(0.f), Real(0.f), Real(0.f), Word(0);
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

// Who says a line: 1 York, 2 the character, 0 nobody (a caption). A quest's lines begin with the name, "Емілі: ...", as there is no
// window for it: York's own names are his, any other name is the character's.
inline int SceneSpeaker(const wchar_t* line) {
    int colon = 0;
    while (colon < 24 && line[colon] && line[colon] != L':') ++colon;
    if (!colon || line[colon] != L':') return 0;
    // (two lists: a Ukrainian text beside an English one would be taken for a translation by tools/extract_lang.py)
    static const wchar_t* const kUk[] = {L"\x419\x43E\x440\x43A", L"\x41C\x43E\x440\x491\x430\x43D", L"\x41C\x43E\x440\x433\x430\x43D"};
    static const wchar_t* const kEn[] = {L"York", L"Morgan"};
    for (int which = 0; which < 5; ++which) {
        const wchar_t* const name = which < 3 ? kUk[which] : kEn[which - 3];
        for (int at = 0; at < colon; ++at) {
            int n = 0;
            while (name[n] && line[at + n] == name[n]) ++n;
            if (!name[n]) return 1;
        }
    }
    return 2;
}

// How far the mouth is open `ms` after a line of `letters` letters appeared, 0..1. There is no voice to take it from: syllables of
// about a sixth of a second, not all alike, for as long as the line would take to say.
inline float SceneMouth(unsigned ms, int letters) {
    const unsigned whole = (unsigned)(letters < 4 ? 4 : letters > 90 ? 90 : letters) * 65;
    if (ms >= whole) return 0.f;
    static const unsigned char kOpen[11] = {45, 70, 30, 60, 0, 55, 75, 35, 50, 65, 15};
    const unsigned syllable = ms / 170, part = ms % 170;
    const unsigned rise = part < 85 ? part : 170 - part;  // 0..85
    return (float)(kOpen[syllable % 11] * rise) / 8500.f;
}

// Where York has walked: a place he stood on is on the floor and clear of walls and furniture, which nothing else here can tell.
struct Trail {
    static constexpr int kPoints = 40;
    float at[kPoints][3];
    int n;          // the newest is the last
    float last[3];  // where he was at the last step

    void Clear() { n = 0; }
    void Step(float x, float y, float z) {
        if (n) {
            const float dx = x - last[0], dy = y - last[1], dz = z - last[2];
            if (dx * dx + dz * dz > 36.f || dy > 6.f || dy < -6.f) n = 0;  // a door, a teleport
        }
        last[0] = x, last[1] = y, last[2] = z;
        for (int i = 0; i < n; ++i) {  // a place that is kept already: standing about must not push the way here out
            const float dx = x - at[i][0], dy = y - at[i][1], dz = z - at[i][2];
            if (dx * dx + dy * dy + dz * dz < 1.f) return;
        }
        if (n == kPoints) {
            for (int i = 1; i < n; ++i)
                for (int k = 0; k < 3; ++k) at[i - 1][k] = at[i][k];
            --n;
        }
        at[n][0] = x, at[n][1] = y, at[n][2] = z, ++n;
    }
    // a place 6.5 to 10 units from him, the newest one with a straight way he has walked himself: every unit of it near a kept point
    bool Pick(const float york[3], float out[3]) const {
        for (int i = n - 1; i >= 0; --i) {
            const float dx = at[i][0] - york[0], dy = at[i][1] - york[1], dz = at[i][2] - york[2], d = dx * dx + dz * dz;
            if (d < 42.25f || d > 100.f || dy > 3.f || dy < -3.f) continue;
            bool clear = true;
            for (int part = 1; part < 10 && clear; ++part) {
                const float x = york[0] + dx * (float)part / 10.f, z = york[2] + dz * (float)part / 10.f;
                clear = false;
                for (int j = 0; j < n && !clear; ++j) {
                    const float px = at[j][0] - x, pz = at[j][2] - z;
                    clear = px * px + pz * pz < 2.25f;
                }
            }
            if (!clear) continue;
            for (int k = 0; k < 3; ++k) out[k] = at[i][k];
            return true;
        }
        return false;
    }
};

// The scene of step `step` (from 1) into code[room]; the length, 0 = it has no shots or does not fit.
// motion[i] = the game's number of the motion shot i plays, 0 = none; character = the quest's character stands there;
// idle = the motion he stands with after the scene; turn = the two turn to each other; hands = he has the women's gestures;
// sound[i] = the name of the game's effect shot i begins with (the game's table gave it), null or empty = none.
inline unsigned SceneBuild(const SceneShot* shots, int step, const int* motion, bool character, int idle, unsigned char* code, unsigned room,
                           bool turn = false, bool hands = false, const char* const* sound = nullptr) {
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
    if (character && turn) c.Face(kActorYork, kActorQuest), c.Face(kActorQuest, kActorYork);
    if (character) c.Look(kActorYork, kActorQuest, true);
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
        int says = s.line[0] ? SceneSpeaker(s.line) : 0;
        if ((says == 2 && !idle) || (says == 2 && !character) || (says && motion[at[k]] && s.who == says)) says = 0;  // (the author's motion stands)
        const unsigned who = says == 1 ? kActorYork : kActorQuest;
        const int gesture = says == 1 ? kNodYork : !hands ? kNod : k & 1 ? kGestureA : kGestureB;
        const char* const bone = says == 1 ? "N_NECK" : !hands ? "n_Neck" : "PM_Waist";
        if (says) c.Layer(who, gesture, bone, true);
        if (sound && sound[at[k]] && sound[at[k]][0]) c.Sound(sound[at[k]]);
        if (s.line[0]) c.Message((unsigned)(kSceneMsgFirst + k));
        c.Wait(glide + (unsigned)s.hold * 6);
        c.WaitFor(0);  // the line has been read, the camera has come, the screen is lit
        if (says) c.Layer(who, gesture, bone, false);
    }
    c.Fade(kFadeOut, true);
    c.WaitFor(101);
    if (character) c.Look(kActorYork, kActorQuest, false);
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
