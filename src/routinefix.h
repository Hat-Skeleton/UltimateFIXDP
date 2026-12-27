// Misspelt action names in the residents' timetables.
//
// A timetable row (TB_*.PRM) names what a resident does at that hour; the game looks for an event of that name in the
// resident's own script (0x43C040, called from 0x4D0850) and, when there is none, leaves the resident standing with no routine.
// In thirteen cases the name is a typing slip of a name that the same resident's script has and that other rows of the same
// timetables use. When the game's own search has failed, the mod asks once more with the name as it is spelt everywhere else.
// A name that the game finds is never changed.
//
// No Windows headers: tested on the host (tests/test_scriptfix.cpp).
#pragma once

namespace ufx {

struct RoutineName {
    const char* slip;
    const char* meant;
};
constexpr RoutineName kRoutineNames[] = {
    {"idirng", "idling"},
    {"idlig", "idling"},
    {"iding", "idling"},
    {"idring", "idling"},
    {"ilding", "idling"},
    {"lunch.forrest", "lunch.forest"},
    {"leave .forrest", "leave.forrest"},
    {"leave .diane", "leave.diane"},
    {"deskwork.", "deskwork"},
    {"relaxr", "relax.r"},
    {"pillowtark", "pillow.tark"},
    {"care.for.lod", "care.for.rod"},
    {"shoping", "shopping"},
};

// The name meant for a misspelt one, or null. `name` is read up to 32 characters (the size of the field in the timetable).
inline const char* RoutineNameMeant(const char* name) {
    if (!name) return nullptr;
    for (const RoutineName& r : kRoutineNames) {
        int i = 0;
        while (i < 32 && r.slip[i] && name[i] == r.slip[i]) ++i;
        if (i < 32 && !r.slip[i] && !name[i]) return r.meant;
    }
    return nullptr;
}

}  // namespace ufx
