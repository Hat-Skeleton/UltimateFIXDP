// The driving camera behind the car, without any Windows dependency, so the host can test it.
//
// The game (FUN_00537F10) aims its camera at the car's heading, turned by the steering by up to 25 degrees and by the right stick, and
// closes 10/fps of the gap a frame. Here the camera follows a heading of its own instead, which comes after the car's by a lag that can
// be set, and the steering's part is left out. The camera is turned along with that heading, so the game's own easing is left with what
// the right stick asks for. The heading goes through two equal stages: the camera eases into a bend and out of it, and the car's turn,
// which comes in whole physics steps (60 a second), does not make the picture jerk at a high frame rate.
#pragma once

namespace ufx {

struct CarCam {
    float stage = 0.0f;    // the first stage, radians
    float heading = 0.0f;  // the second: the heading the camera follows
};

inline float CarCamWrap(float a) {
    const float pi = 3.14159265f;
    if (!(a > -1000.0f && a < 1000.0f)) return 0.0f;  // not an angle
    while (a > pi) a -= 2.0f * pi;
    while (a < -pi) a += 2.0f * pi;
    return a;
}

// How far the camera turns in this frame, radians. `seconds` is the length of the frame, `lag` how many degrees the camera hangs back
// in a steady bend of a quarter turn a second.
inline float CarCamTurn(CarCam& c, float carHeading, float seconds, float lag) {
    if (!(seconds > 0.0f)) return 0.0f;
    if (seconds > 0.1f) seconds = 0.1f;
    const float k = seconds / (lag / 90.0f * 0.5f);
    const float share = k / (1.0f + k);
    c.stage = CarCamWrap(c.stage + CarCamWrap(carHeading - c.stage) * share);
    const float turn = CarCamWrap(c.stage - c.heading) * share;
    c.heading = CarCamWrap(c.heading + turn);
    return turn;
}

}  // namespace ufx
