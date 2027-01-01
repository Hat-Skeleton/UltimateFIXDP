// The next-day wait of a side mission (SUBEVENT.PRM, asked in CEvent 0043B3F0). Plain C++, tested on the host.
// A row is 30h bytes: +4 the mission, +7 the kind of condition, +8 the mission the condition is about. Two of the kinds:
//   1 = that mission done, and the story in a later chapter than it was done in;
//   12 = the same, and a midnight passed since (missions 7 and 8, the only rows with a wait for a day).
#pragma once
#include <stdint.h>

namespace ufx {

// The condition the game is to apply to this row: with `noWait` kind 12 becomes kind 1, so the wait for the chapter stays.
inline uint8_t SideWaitKind(const uint8_t* row, bool noWait) { return noWait && row[7] == 12 ? 1 : row[7]; }

}  // namespace ufx
