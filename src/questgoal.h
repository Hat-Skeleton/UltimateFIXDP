// What a quest step can wait for besides a talk, a place and an hour: catches, a score of darts, things and money York has, the
// wheel of a car, enemies put down. Only the counting is here (no Windows headers, no game): tests/test_dpquest.cpp.
#pragma once

namespace ufx {

enum MissionKind { kMkTalk, kMkLine, kMkReach, kMkWait, kMkFish, kMkDarts, kMkItem, kMkMoney, kMkDrive, kMkDefeat, kMkScene, kMkCount };

// The words of the .dpquest file, in the order of the numbers.
inline int MissionKindOf(const wchar_t* word) {
    static const char* const kWords[kMkCount] = {"talk", "line", "reach", "wait", "fish", "darts", "have_item", "have_money", "drive", "defeat", "scene"};
    for (int k = 0; k < kMkCount; ++k) {
        int i = 0;
        while (kWords[k][i] && word[i] == (wchar_t)(unsigned char)kWords[k][i]) ++i;
        if (!kWords[k][i] && !word[i]) return k;
    }
    return kMkTalk;
}
inline bool MissionKindGoal(int kind) { return kind >= kMkFish && kind <= kMkDefeat; }
inline bool MissionKindTimed(int kind) { return kind >= kMkReach && kind <= kMkDefeat; }
inline bool MissionKindTalks(int kind) { return kind == kMkTalk || kind == kMkLine; }

// What the line brought up. `item` is the game's number of the thing (75h..77h are the fish), `result` how the cast ended
// (0 = a thing of the item list, 2..7 = a thing with a model of its own). wanted: 0 = any fish, 1 = any catch, else the item.
constexpr int kFishFirst = 0x75, kFishLast = 0x77;
inline bool CatchCounts(int item, int result, int wanted) {
    const bool fish = item >= kFishFirst && item <= kFishLast;
    if (wanted == 0) return fish;
    if (wanted == 1) return fish || (result >= 2 && result <= 7) || (result == 0 && item > 0);
    return item == wanted;
}

// The angler holds his catch up for a while: it counts once.
struct CatchWatch {
    bool held;
    bool Look(bool holds) {
        const bool fresh = holds && !held;
        held = holds;
        return fresh;
    }
};

// Enemies by their handles: one counts when his health was above zero at the last look and is not now. One first seen already
// down does not count. A slot not looked at for a round is free again.
struct DownWatch {
    static constexpr int kMax = 128;
    struct One { unsigned handle; bool up, seen; } all[kMax];
    void Reset() {
        for (One& o : all) o = {0, false, false};
    }
    void Begin() {
        for (One& o : all) o.seen = false;
    }
    bool Look(unsigned handle, int health) {
        if (!handle) return false;
        One* spare = nullptr;
        for (One& o : all) {
            if (o.handle == handle) {
                const bool down = o.up && health <= 0;
                o.up = health > 0;
                o.seen = true;
                return down;
            }
            if (!o.handle && !spare) spare = &o;
        }
        if (spare) *spare = {handle, health > 0, true};
        return false;
    }
    void End() {
        for (One& o : all)
            if (!o.seen) o = {0, false, false};
    }
};

// The time a step gives, in milliseconds of play: a pause, a scene or a load between two looks takes a quarter of a second at most.
struct StepClock {
    unsigned last, left;
    bool on, warned;
    void Start(int seconds, unsigned now) { *this = {now, seconds > 0 ? (unsigned)seconds * 1000u : 0u, seconds > 0, false}; }
    bool Over(unsigned now) {  // true once, when it runs out
        if (!on) return false;
        unsigned gone = now - last;
        last = now;
        if (gone > 250) gone = 250;
        if (gone < left) return left -= gone, false;
        left = 0;
        on = false;
        return true;
    }
    bool Warn(unsigned under) {  // true once, when less than `under` ms is left
        if (!on || warned || left > under) return false;
        return warned = true;
    }
};

}  // namespace ufx
