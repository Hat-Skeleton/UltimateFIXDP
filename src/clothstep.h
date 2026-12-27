// The time step of the physics scenes that hold the figures' loose parts (coat tails, tie, hair, skirts).
//
// Every frame the game tells each PhysX scene how to step (0x6EAE20: NxScene::setTiming(longest step, most steps, method)) and
// then asks for 1/15 s (0x40B850), so the number of steps alone decides how far a scene goes. In free play the scenes 1..19
// (the figures; scene 0 is the world) get "one step of 1/30 s": real time at 30 frames a second, twice as fast as the figure
// that drags the cloth at 60, four times at 120. In scenes they get steps of 1/60 s, at least one: too fast above 60.
// The rule here is asked after the game has set its timing: when the game's steps would carry the scene further than the frame
// lasted, the frame's own length is taken instead, in as few equal steps as keep each no longer than the game's step (one step
// in free play). A step is never longer than the game's, never shorter than 1/240 s, and there are never more steps than the
// game set.
//
// No Windows headers: tested on the host (tests/test_scriptfix.cpp).
#pragma once

namespace ufx {

constexpr float kClothShortestStep = 1.f / 240.f;

// `step` and `steps`: what the game has just set. `frameDelta`: the game's frame time in sixtieths of a second (1.0 at 60
// frames a second). True when the timing is to be replaced by `*newSteps` steps of `*newStep` seconds.
inline bool ClothStep(float step, unsigned steps, float frameDelta, float* newStep, unsigned* newSteps) {
    if (!(step > 0.f) || !(step <= 1.f / 29.f) || steps < 1 || steps > 4) return false;  // not a timing of 0x6EAE20 (or not a number)
    if (!(frameDelta > 0.f) || !(frameDelta < 60.f)) return false;                        // a pause, a hitch of a second, not a number
    const float real = frameDelta / 60.f;
    const float game = step * (float)steps;
    if (game <= real * 1.02f) return false;  // the game's own steps do not outrun the frame
    unsigned k = 1;
    while (k < steps && real > step * (float)k) ++k;  // the fewest steps no longer than the game's
    float s = real / (float)k;
    if (s < kClothShortestStep) s = kClothShortestStep;
    if (s > step) s = step;
    if (!(s * (float)k < game * 0.999f)) return false;  // nothing would change
    *newStep = s;
    *newSteps = k;
    return true;
}

}  // namespace ufx
