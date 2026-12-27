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

}  // namespace ufx
