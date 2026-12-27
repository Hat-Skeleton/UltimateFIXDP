// Corrections of slips in the game's own event scripts, made in memory when the game loads a script.
//
// The scripts were read as text (tools/dsc.py, docs/technical/12-event-scripts.md) and checked against each other by a
// program; what is here are the places where one copy of an event differs from its sister copies in a way that loses something
// for the player. A correction changes a few bytes of one command and never the size of anything. It is made only when the
// script is exactly the game's own: its number, its size and the checksum of the whole file must be the ones the correction
// was made for, and the bytes to be replaced must be the old ones. A script changed by a mod is left alone.
//
// Nothing of the game's data is in this file but the few bytes that are replaced.
//
// No Windows headers: the table and the function are tested on the host (tests/test_scriptfix.cpp).
#pragma once
#include <stdint.h>

namespace ufx {

struct ScriptFix {
    uint16_t script;   // number of the script (0_NNNN.DSB)
    uint8_t group;     // which correction this is (a bit of the mask given to ApplyScriptFixes)
    uint8_t len;
    uint32_t offset;   // from the start of the file
    uint8_t was[12];
    uint8_t now[12];
};
struct ScriptOrigin {
    uint16_t script;
    uint32_t size;
    uint32_t fnv;      // FNV-1a of the whole file as the game ships it
};

// Group 1. Script 76, event 19: the end of side mission 2 when the talk is held on a sofa. Its three sister events (standing,
//   on a chair, in a car) hand over a trading card after the line "Here, take this. It's a small gift."; this one has
//   sub-command 2009 of command 8F there, which the PC game has no code for (the jump table at 0x446808 sends it to the common
//   exit). The correction puts the sisters' command in its place: Item(give, 240, 1), same size.
// Group 2. Script 656, event 3: puts the three destination marks of the challenge maps back on a timer, after event 7 took
//   them away. It asks three flags that nothing in the game ever sets; the area's own start-up (script 14, event 30001) asks
//   the three flags the maps do set for the same three calls. The correction makes event 3 ask those.
// Group 4. Script 60, start-up: nine pictures of the gallery have a remark of their own and a common one for one chapter. Six
//   of them leave that chapter out of the first remark's chapters, three do not, so for those three the common remark can never
//   show (the game takes the first row that fits, 0x439C60). The correction gives the three the chapters of the other six.
// Group 8. Scripts 114, 116, 126, 130, 131, 135 (talks of six residents): the gesture event for an angry answer in a car is
//   named `@talk_drive_angly`. The game asks for `@talk_drive_angry` (it builds the name from the word "angry", 0x780DC8), as
//   ten other talks spell it, so these six never play theirs. The correction is the one letter.
constexpr ScriptOrigin kScriptOrigins[] = {
    {76, 19162, 0xDAAFEC49u},
    {656, 9794, 0xE602A999u},
    {60, 1974, 0xCB3B49DBu},
    {114, 7479, 0xFA229DDDu},
    {116, 8922, 0x1874EE67u},
    {126, 17653, 0x81B635E1u},
    {130, 14776, 0xDAF01F75u},
    {131, 21055, 0xA7F5DB83u},
    {135, 14448, 0x81B42C6Fu},
};
constexpr ScriptFix kScriptFixes[] = {
    {76, 1, 12, 0x2CDD, {0x8F, 0x04, 0x00, 0x00, 0xD9, 0x07, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF}, {0x84, 0x04, 0x00, 0x00, 0x00, 0x00, 0xF0, 0x00, 0x01, 0x00, 0x00, 0x00}},
    {656, 2, 2, 0x220E, {0x2C, 0x0D}, {0x36, 0x17}},
    {656, 2, 2, 0x222A, {0x2D, 0x0D}, {0x37, 0x17}},
    {656, 2, 2, 0x2246, {0x2E, 0x0D}, {0x38, 0x17}},
    {60, 4, 3, 0x01BE, {0xFF, 0xFF, 0x7F}, {0xF7, 0xFF, 0x07}},
    {60, 4, 3, 0x01D7, {0xFF, 0xFF, 0x7F}, {0xF7, 0xFF, 0x07}},
    {60, 4, 3, 0x029F, {0xFF, 0xFF, 0x7F}, {0xF7, 0xFF, 0x07}},
    {114, 8, 1, 0x1CA6, {'l'}, {'r'}},
    {116, 8, 1, 0x2227, {'l'}, {'r'}},
    {126, 8, 1, 0x441F, {'l'}, {'r'}},
    {130, 8, 1, 0x387D, {'l'}, {'r'}},
    {131, 8, 1, 0x509C, {'l'}, {'r'}},
    {135, 8, 1, 0x35FD, {'l'}, {'r'}},
};
constexpr int kScriptFixGroups = 15;  // every group's bit

namespace scriptfix {
inline uint32_t R32(const uint8_t* p) { return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24); }
inline uint32_t Fnv(const uint8_t* p, uint32_t n) {
    uint32_t h = 0x811C9DC5u;
    for (uint32_t i = 0; i < n; ++i) h = (h ^ p[i]) * 0x01000193u;
    return h;
}
}  // namespace scriptfix

// What ApplyScriptFixes found.
enum ScriptFixResult {
    kSfNotOurs = 0,   // not a script any correction is for (or not a script at all)
    kSfDiffers = -1,  // a script with corrections, but not the game's own file: nothing changed
};

// `buf` is a script as the game has just read it; `room` is how many bytes may be read and written there (the game gives only
// the address, so the caller passes what it can vouch for). Returns the number of places changed (1 or more), kSfNotOurs or
// kSfDiffers. `*script` gets the script's number when it is one with corrections. Calling it twice changes nothing more: the
// second call sees a checksum that is not the game's and returns kSfDiffers.
// (The tables are arguments so that the test can run the function on a made-up script.)
inline int ApplyScriptFixesWith(uint8_t* buf, uint32_t room, int groups, int* script, const ScriptOrigin* origins, int originCount,
                                const ScriptFix* fixes, int fixCount) {
    using namespace scriptfix;
    if (script) *script = -1;
    if (!buf || room < 0x84) return kSfNotOurs;
    if (buf[0] != '6' || buf[1] != 'B' || buf[2] != 'S' || buf[3] != 'D' || R32(buf + 8) != 11) return kSfNotOurs;
    const uint32_t size = R32(buf + 0x10), sec = R32(buf + 0x14);
    if (size > room || size < 0x84 || sec > size || size - sec < 4 || R32(buf + 0x20) == 0) return kSfNotOurs;
    const uint32_t id = R32(buf + sec);
    const ScriptOrigin* org = nullptr;
    for (int i = 0; i < originCount; ++i)
        if (origins[i].script == id) org = &origins[i];
    if (!org) return kSfNotOurs;
    if (script) *script = (int)id;
    if (size != org->size || Fnv(buf, size) != org->fnv) return kSfDiffers;
    int changed = 0;
    for (int k = 0; k < fixCount; ++k) {
        const ScriptFix& f = fixes[k];
        if (f.script != id || !(f.group & groups)) continue;
        if (f.len > sizeof f.was || f.offset > size || size - f.offset < f.len) continue;
        bool same = true;
        for (int i = 0; i < f.len; ++i) same = same && buf[f.offset + i] == f.was[i];
        if (!same) continue;  // cannot happen when the checksum is the game's; kept so that a wrong table changes nothing
        for (int i = 0; i < f.len; ++i) buf[f.offset + i] = f.now[i];
        ++changed;
    }
    return changed;
}
inline int ApplyScriptFixes(uint8_t* buf, uint32_t room, int groups, int* script) {
    return ApplyScriptFixesWith(buf, room, groups, script, kScriptOrigins, (int)(sizeof kScriptOrigins / sizeof kScriptOrigins[0]), kScriptFixes,
                                (int)(sizeof kScriptFixes / sizeof kScriptFixes[0]));
}

}  // namespace ufx
