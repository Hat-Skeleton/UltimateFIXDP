// The game's own sounds for quests: only their numbers go into a quest's file, the game's tables give the rest
// (docs/technical/13-sound.md). Here is what needs neither Windows nor the game: tests/test_dpquest.cpp.
#pragma once

namespace ufx {

constexpr int kSoundEffects = 1031;  // SND_SE: the effects by number
constexpr int kSoundCues = 1015;     // SE_LIST: the names the numbers lead to
constexpr int kSoundMusic = 92;      // SND_BGM and BGM_LIST
constexpr int kSoundNameMax = 12;    // a name of the game's tables is shorter than this (7 letters and digits for an effect)

// A number from a file, from the Studio or from a request: itself, or -1 = none.
inline int SoundNarrow(int number) { return number >= 0 && number < kSoundEffects ? number : -1; }
inline int MusicNarrow(int number) { return number >= 0 && number < kSoundMusic ? number : -1; }

// A name as the game's tables hold it, copied only while it is made of letters, digits and the underline. False = it is empty, too
// long or holds anything else: such a name goes nowhere (not into a script, not to the Studio).
inline bool SoundNameClean(const char* in, int room, char out[kSoundNameMax + 1]) {
    int n = 0;
    for (; n < room && in[n]; ++n) {
        const char c = in[n];
        const bool good = (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '_';
        if (!good || n >= kSoundNameMax) {
            out[0] = 0;
            return false;
        }
        out[n] = c;
    }
    out[n] = 0;
    return n > 0 && n < room;  // (a name that fills its whole room has no end)
}

// The effects a quest's steps began, kept so that one which never ends by itself (a siren, an engine) is not left on when the quest
// is over. The game has no "is it still heard" for a number; so: after the quest's end an effect is stopped once it has sounded for
// kSoundLeftMs, long enough for one that ends by itself. All zero = empty. Times are GetTickCount's, only their differences are used.
constexpr int kSoundHeld = 8;
constexpr unsigned kSoundLeftMs = 10000;
struct QuestEffects {
    struct One { short number; bool on, owed; unsigned at; } e[kSoundHeld];

    // A step began this effect. The same number again takes its old place; with no place free the oldest gives its own.
    void Began(int number, unsigned now) {
        if (SoundNarrow(number) < 0) return;
        int at = -1;
        for (int i = 0; i < kSoundHeld; ++i)
            if (e[i].on && e[i].number == number) at = i;
        for (int i = 0; at < 0 && i < kSoundHeld; ++i)
            if (!e[i].on) at = i;
        if (at < 0) {
            at = 0;
            for (int i = 1; i < kSoundHeld; ++i)
                if (now - e[i].at > now - e[at].at) at = i;
        }
        e[at].number = (short)number, e[at].on = true, e[at].owed = false, e[at].at = now;
    }
    // The quest is over: everything it began is owed a stop.
    void Over() {
        for (One& one : e) one.owed = one.on;
    }
    // One effect whose stop is due now, taken out of the list; -1 = none (ask again until it says so).
    int Due(unsigned now) {
        for (One& one : e)
            if (one.on && one.owed && now - one.at >= kSoundLeftMs) {
                one.on = one.owed = false;
                return one.number;
            }
        return -1;
    }
};

}  // namespace ufx
