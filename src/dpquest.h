// A quest as the runner holds it, and the reader of `.dpquest` files (JSON, written by DPQuest Studio; the format is in
// studio/src/model.rs). A quest file is data only: texts and numbers. The reader takes what it knows, skips what it does
// not, and never trusts a length. No Windows headers and no C library: tests/test_dpquest.cpp.
#pragma once
#include <stddef.h>

#include "questgoal.h"
#include "questsound.h"

namespace ufx {

struct MissionStep {
    int kind;  // MissionKind (questgoal.h): 0 talk with a choice of two answers, 1 a line without a choice, 2 reach a place, 3 wait for an hour, 4..9 a goal, 10 a scene
    int resident, placed, x, y, z, yaw, motionSet, motion;  // the character of a talk (placed 0 = in front of York, 1 = at x y z, 2 = the resident himself, wherever he is)
    int radius, zone, hour;                                  // reach: metres around x y z, zone -1 = any; wait: the hour
    int nextYes, nextNo;                                     // the step after it: 0 = the following one, -1 = the quest ends
    int goalItem, goalCount, take, limit;                    // a goal: which thing, how many (points, dollars), 1 = it is taken away; seconds the step gives (0 = no limit; then nextNo)
    int giveItem, giveCount, money;                          // the reward when the step is done (a talk: for the first answer)
    int carPlace, carX, carY, carZ, carYaw;                  // where the car goes: 0 behind York, 1 well ahead of him, 2 at carX.. (thousandths)
    int car, setHour, weather, teleport, tx, ty, tz, tyaw;   // done when the step begins: car 1..16, hour 0..23 or -1, weather 0..3 (0 none)
    int sound, music;                                        // the game's own effect (0..1030) heard when the step begins, its music (0..91) from the step on; -1 = none
    wchar_t title[96], line[200], question[200], yes[40], no[40], afterYes[200], afterNo[200];
};
constexpr int kMissionSteps = 16;
// One shot of a scene: where the camera is and what happens meanwhile. The shots of a step are those with its number, in this order.
struct SceneShot {
    int step;                           // 1..16, 0 = not used
    int x, y, z, tx, ty, tz, fov;       // the camera and the point it looks at, thousandths of a unit; the angle in thousandths of a radian
    int move, hold;                     // tenths of a second: how long the camera goes here from the shot before (0 = a cut), how long it stays at least
    int rel;                            // 1 = both points are counted from York as he stands when the scene begins: x to the side, y up, z ahead of him
    int who, motionSet, motion;         // who plays a motion: 0 nobody, 1 York, 2 the character of the step
    int sound;                          // the game's own effect heard as the shot begins, number + 1 (0 = none, so that an empty shot has none)
    wchar_t line[160];                  // what is said (empty = nothing); the shot lasts until it has been read
};
constexpr int kSceneShots = 48, kStepShots = 8;
struct Mission {
    int slot, exists, stepCount;
    wchar_t name[64], author[64], banner[96], endText[200];
    MissionStep steps[kMissionSteps];
    SceneShot shots[kSceneShots];
};

namespace dpq {

struct In {
    const char* p;
    const char* end;
    bool bad;
    int depth;
};

inline void Space(In& in) {
    while (in.p < in.end && (*in.p == ' ' || *in.p == '\t' || *in.p == '\r' || *in.p == '\n')) ++in.p;
}
inline bool Eat(In& in, char c) {
    Space(in);
    if (in.p < in.end && *in.p == c) {
        ++in.p;
        return true;
    }
    return false;
}
inline bool Word(In& in, const char* word) {
    Space(in);
    int n = 0;
    while (word[n]) ++n;
    if (in.end - in.p < n) return false;
    for (int i = 0; i < n; ++i)
        if (in.p[i] != word[i]) return false;
    in.p += n;
    return true;
}

// A string into out[cap] (cut when longer); a line break or a tab becomes a space, so a text is always one line.
inline bool String(In& in, wchar_t* out, int cap) {
    Space(in);
    if (in.p >= in.end || *in.p != '"') return in.bad = true, false;
    ++in.p;
    int n = 0;
    auto put = [&](unsigned c) {
        if (c < 32) c = ' ';
        if (c >= 0x10000 && sizeof(wchar_t) == 2) {
            if (out && n + 2 < cap) {
                c -= 0x10000;
                out[n++] = (wchar_t)(0xD800 + (c >> 10));
                out[n++] = (wchar_t)(0xDC00 + (c & 0x3FF));
            }
        } else if (out && n + 1 < cap) {
            out[n++] = (wchar_t)c;
        }
    };
    while (in.p < in.end && *in.p != '"') {
        unsigned c = (unsigned char)*in.p++;
        if (c == '\\') {
            if (in.p >= in.end) return in.bad = true, false;
            const char e = *in.p++;
            if (e == 'u') {
                c = 0;
                for (int i = 0; i < 4; ++i) {
                    if (in.p >= in.end) return in.bad = true, false;
                    const char h = *in.p++;
                    const int d = h >= '0' && h <= '9' ? h - '0' : h >= 'a' && h <= 'f' ? h - 'a' + 10 : h >= 'A' && h <= 'F' ? h - 'A' + 10 : -1;
                    if (d < 0) return in.bad = true, false;
                    c = c * 16 + (unsigned)d;
                }
            } else {
                c = e == 'n' || e == 't' || e == 'r' || e == 'b' || e == 'f' ? ' ' : (unsigned char)e;
            }
        } else if (c >= 0x80) {  // UTF-8
            const int more = c >= 0xF0 ? 3 : c >= 0xE0 ? 2 : c >= 0xC0 ? 1 : -1;
            if (more < 0) {
                c = '?';
            } else {
                c &= 0x3F >> more;
                for (int i = 0; i < more; ++i) {
                    if (in.p >= in.end || ((unsigned char)*in.p & 0xC0) != 0x80) {
                        c = '?';
                        break;
                    }
                    c = (c << 6) | ((unsigned char)*in.p++ & 0x3F);
                }
            }
        }
        put(c);
    }
    if (in.p >= in.end) return in.bad = true, false;
    ++in.p;
    if (out && cap > 0) out[n] = 0;
    return true;
}

inline bool Number(In& in, double* out) {
    Space(in);
    const char* start = in.p;
    double sign = 1, v = 0;
    if (in.p < in.end && *in.p == '-') sign = -1, ++in.p;
    while (in.p < in.end && *in.p >= '0' && *in.p <= '9') v = v * 10 + (*in.p++ - '0');
    if (in.p < in.end && *in.p == '.') {
        ++in.p;
        double scale = 0.1;
        while (in.p < in.end && *in.p >= '0' && *in.p <= '9') v += (*in.p++ - '0') * scale, scale *= 0.1;
    }
    if (in.p < in.end && (*in.p == 'e' || *in.p == 'E')) {
        ++in.p;
        int es = 1, e = 0;
        if (in.p < in.end && (*in.p == '+' || *in.p == '-')) es = *in.p++ == '-' ? -1 : 1;
        while (in.p < in.end && *in.p >= '0' && *in.p <= '9' && e < 400) e = e * 10 + (*in.p++ - '0');
        for (int i = 0; i < e && i < 400; ++i) v = es > 0 ? v * 10 : v / 10;
    }
    if (in.p == start) return in.bad = true, false;
    if (v > 1e9) v = 1e9;
    *out = sign * v;
    return true;
}

inline void Skip(In& in);
// Calls each(key) for every key of an object; `each` must read or skip the value.
template <typename Each>
inline void Object(In& in, Each each) {
    if (!Eat(in, '{') || ++in.depth > 16) {
        in.bad = true;
        return;
    }
    if (Eat(in, '}')) return void(--in.depth);
    while (!in.bad) {
        wchar_t wide[40];
        char key[40];
        if (!String(in, wide, 40) || !Eat(in, ':')) return void(in.bad = true);
        int n = 0;
        for (; wide[n] && n < 39; ++n) key[n] = wide[n] < 128 ? (char)wide[n] : '?';
        key[n] = 0;
        each(key);
        if (Eat(in, ',')) continue;
        if (Eat(in, '}')) return void(--in.depth);
        in.bad = true;
    }
}
template <typename Each>
inline void Array(In& in, Each each) {
    if (!Eat(in, '[') || ++in.depth > 16) {
        in.bad = true;
        return;
    }
    if (Eat(in, ']')) return void(--in.depth);
    while (!in.bad) {
        each();
        if (Eat(in, ',')) continue;
        if (Eat(in, ']')) return void(--in.depth);
        in.bad = true;
    }
}
inline void Skip(In& in) {
    Space(in);
    if (in.p >= in.end) return void(in.bad = true);
    const char c = *in.p;
    double number;
    if (c == '"') String(in, nullptr, 0);
    else if (c == '{') Object(in, [&](const char*) { Skip(in); });
    else if (c == '[') Array(in, [&] { Skip(in); });
    else if (Word(in, "true") || Word(in, "false") || Word(in, "null")) return;
    else Number(in, &number);
}

inline bool Is(const char* a, const char* b) {
    while (*a && *a == *b) ++a, ++b;
    return *a == *b;
}
inline int Whole(In& in) {
    double v = 0;
    Number(in, &v);
    return (int)(v < 0 ? v - 0.5 : v + 0.5);
}
inline int Thousandths(double v) {
    if (v > 2000000.0) v = 2000000.0;  // far outside the world; keeps the int from overflowing
    if (v < -2000000.0) v = -2000000.0;
    return (int)(v * 1000.0 + (v < 0 ? -0.5 : 0.5));
}

// {"x":..,"y":..,"z":..,"yaw":..} or null. Returns false for null.
inline bool Place(In& in, int* x, int* y, int* z, int* yaw) {
    if (Word(in, "null")) return false;
    Object(in, [&](const char* key) {
        double v = 0;
        if (Is(key, "x") || Is(key, "y") || Is(key, "z") || Is(key, "yaw")) {
            Number(in, &v);
            int* to = key[0] == 'x' ? x : key[0] == 'z' ? z : key[1] ? yaw : y;
            if (to) *to = Thousandths(v);
        } else {
            Skip(in);
        }
    });
    return true;
}

}  // namespace dpq

// Reads a .dpquest text into `m` (which the caller has filled with the defaults). False: not a quest file this version
// reads, or broken; `m` may then be half filled and must not be used.
inline bool DpquestParse(const char* text, size_t size, Mission& m) {
    using namespace dpq;
    In in = {text, text + size, false, 0};
    if (size >= 3 && (unsigned char)text[0] == 0xEF && (unsigned char)text[1] == 0xBB && (unsigned char)text[2] == 0xBF) in.p += 3;
    bool format = false, version = false;
    int steps = 0, shots = 0;
    Object(in, [&](const char* key) {
        if (Is(key, "format")) {
            wchar_t v[16];
            String(in, v, 16);
            static const wchar_t want[] = L"dpquest";
            format = true;
            for (int i = 0; i < 8; ++i)
                if (v[i] != want[i]) format = false;
        } else if (Is(key, "version")) {
            version = Whole(in) == 1;
        } else if (Is(key, "name")) {
            String(in, m.name, 64);
        } else if (Is(key, "author")) {
            String(in, m.author, 64);
        } else if (Is(key, "banner")) {
            String(in, m.banner, 96);
        } else if (Is(key, "end_text")) {
            String(in, m.endText, 200);
        } else if (Is(key, "steps")) {
            Array(in, [&] {
                MissionStep scratch = {};
                MissionStep& s = steps < kMissionSteps ? m.steps[steps] : scratch;  // more than 16: read and dropped
                ++steps;
                int own = 0;
                int targetX = 0, targetY = 0, targetZ = 0;  // the place of a "reach" step; the runner keeps it in x y z
                Object(in, [&](const char* k) {
                    if (Is(k, "kind")) {
                        wchar_t v[16] = {};
                        String(in, v, 16);
                        s.kind = MissionKindOf(v);
                    } else if (Is(k, "title")) String(in, s.title, 96);
                    else if (Is(k, "line")) String(in, s.line, 200);
                    else if (Is(k, "question")) String(in, s.question, 200);
                    else if (Is(k, "yes")) String(in, s.yes, 40);
                    else if (Is(k, "no")) String(in, s.no, 40);
                    else if (Is(k, "after_yes")) String(in, s.afterYes, 200);
                    else if (Is(k, "after_no")) String(in, s.afterNo, 200);
                    else if (Is(k, "resident")) s.resident = Whole(in);
                    else if (Is(k, "own")) own = Whole(in);
                    else if (Is(k, "motion_set")) s.motionSet = Whole(in);
                    else if (Is(k, "motion")) s.motion = Whole(in);
                    else if (Is(k, "radius")) s.radius = Whole(in);
                    else if (Is(k, "zone")) s.zone = Whole(in);
                    else if (Is(k, "hour")) s.hour = Whole(in);
                    else if (Is(k, "goal_item")) s.goalItem = Whole(in);
                    else if (Is(k, "goal_count")) s.goalCount = Whole(in);
                    else if (Is(k, "take")) s.take = Whole(in);
                    else if (Is(k, "limit")) s.limit = Whole(in);
                    else if (Is(k, "set_hour")) s.setHour = Whole(in);
                    else if (Is(k, "weather")) s.weather = Whole(in);
                    else if (Is(k, "sound")) s.sound = Whole(in);
                    else if (Is(k, "music")) s.music = Whole(in);
                    else if (Is(k, "car")) s.car = Whole(in);
                    else if (Is(k, "car_place")) s.carPlace = Whole(in);
                    else if (Is(k, "give_item")) s.giveItem = Whole(in);
                    else if (Is(k, "give_count")) s.giveCount = Whole(in);
                    else if (Is(k, "money")) s.money = Whole(in);
                    else if (Is(k, "next_yes")) s.nextYes = Whole(in);
                    else if (Is(k, "next_no")) s.nextNo = Whole(in);
                    else if (Is(k, "character_at")) {
                        int x = 0, y = 0, z = 0, yaw = 0;
                        if (Place(in, &x, &y, &z, &yaw)) s.placed = 1, s.x = x, s.y = y, s.z = z, s.yaw = yaw;
                    } else if (Is(k, "target")) {
                        Place(in, &targetX, &targetY, &targetZ, nullptr);
                    } else if (Is(k, "teleport")) {
                        if (Place(in, &s.tx, &s.ty, &s.tz, &s.tyaw)) s.teleport = 1;
                    } else if (Is(k, "shots")) {
                        int mine = 0;
                        Array(in, [&] {
                            if (steps > kMissionSteps || mine >= kStepShots || shots >= kSceneShots) return Skip(in);  // read and dropped
                            ++mine;
                            SceneShot& shot = m.shots[shots++];
                            shot.step = steps;
                            Object(in, [&](const char* f) {
                                if (Is(f, "camera")) Place(in, &shot.x, &shot.y, &shot.z, nullptr);
                                else if (Is(f, "target")) Place(in, &shot.tx, &shot.ty, &shot.tz, nullptr);
                                else if (Is(f, "fov")) shot.fov = Whole(in);
                                else if (Is(f, "move")) shot.move = Whole(in);
                                else if (Is(f, "hold")) shot.hold = Whole(in);
                                else if (Is(f, "relative")) shot.rel = Whole(in);
                                else if (Is(f, "who")) shot.who = Whole(in);
                                else if (Is(f, "motion_set")) shot.motionSet = Whole(in);
                                else if (Is(f, "motion")) shot.motion = Whole(in);
                                else if (Is(f, "sound")) shot.sound = SoundNarrow(Whole(in)) + 1;  // (the file holds the number, -1 = none)
                                else if (Is(f, "line")) String(in, shot.line, 160);
                                else Skip(in);
                            });
                        });
                    } else if (Is(k, "car_at")) {
                        Place(in, &s.carX, &s.carY, &s.carZ, &s.carYaw);
                    } else {
                        Skip(in);
                    }
                });
                if (s.kind == 2) s.x = targetX, s.y = targetY, s.z = targetZ, s.placed = 0;
                else if (own && s.kind <= 1) s.placed = 2;
            });
        } else {
            Skip(in);
        }
    });
    if (in.bad || !format || !version) return false;
    m.stepCount = steps > kMissionSteps ? kMissionSteps : steps;
    return true;
}

}  // namespace ufx
