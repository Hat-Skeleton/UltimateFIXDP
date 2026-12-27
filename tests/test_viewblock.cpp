// The memory shared with DPQuest Studio: sizes, the order of the places, the camera's numbers. With a path it also compares the
// beginning of a filled block with the file the Studio's own test reads, so the two programs cannot disagree about the layout.
#include "viewblock.h"
#include <cmath>
#include <cstddef>
#include <cstdio>
#include <cstring>
#include <vector>
using namespace ufx;

static int g_failed = 0;
#define CHECK(x) do { if (!(x)) { ++g_failed; printf("FAIL line %d: %s\n", __LINE__, #x); } } while (0)

static void Sizes() {
    uint32_t w, h;
    CHECK(ViewFit(1920, 1080, 1280, 720, &w, &h) && w == 1280 && h == 720);
    CHECK(ViewFit(3440, 1440, 1280, 900, &w, &h) && w == 1280 && h == 534);
    CHECK(ViewFit(1024, 768, 1600, 600, &w, &h) && w == 800 && h == 600);
    CHECK(ViewFit(1280, 720, 1600, 1000, &w, &h) && w == 1280 && h == 720);  // never larger than the game's own
    CHECK(!ViewFit(0, 720, 1280, 720, &w, &h) && !ViewFit(1280, 20000, 1280, 720, &w, &h));
    const uint32_t odd[] = {0, 1, 63, 64, 333, 720, 1080, 2160, 5000, 16384, 0xFFFFFFFFu};
    for (uint32_t bw : odd)
        for (uint32_t bh : odd)
            for (uint32_t a : odd)
                for (uint32_t b : odd)
                    if (ViewFit(bw, bh, a, b, &w, &h)) CHECK(w * h * 4 <= kViewSlotBytes && w <= bw && h <= bh && !(w & 1) && !(h & 1));
}

static void Steering() {
    ViewSteer s = {};
    ViewMove m;
    ViewRead(s, 5000, -700, 0, 100, &m);
    CHECK(m.yaw == 0 && m.pitch == 0 && m.speed == 1.f);  // the first numbers turn nothing
    ViewRead(s, 5010, -690, kViewForward | kViewLeft | kViewUp, 100, &m);
    CHECK(std::fabs(m.yaw + 0.03f) < 1e-5f && std::fabs(m.pitch + 0.03f) < 1e-5f);
    CHECK(m.forward == 1 && m.side == -1 && m.up == 1);
    ViewRead(s, 5010, -690, kViewForward | kViewBack | kViewFast, 0xFFFFFFFFu, &m);
    CHECK(m.yaw == 0 && m.forward == 0 && m.speed == 30.f);
    ViewRead(s, 2000000000, -2000000000, 0, 0, &m);
    CHECK(std::fabs(m.yaw) <= 1.21f && std::fabs(m.pitch) <= 1.21f && m.speed > 0);
    ViewRead(s, -2000000000, 2000000000, 0, 100, &m);  // round the end of the numbers
    CHECK(std::fabs(m.yaw) <= 1.21f);
    CHECK(ViewNextSlot(0) == 1 && ViewNextSlot(1) == 2 && ViewNextSlot(2) == 0 && ViewNextSlot(0xFFFFFFFFu) == 0);
}

static std::vector<unsigned char> Sample() {
    std::vector<unsigned char> bytes(kViewPixels);
    ViewBlock& b = *new (bytes.data()) ViewBlock();
    b.magic = kViewMagic, b.version = kViewVersion, b.bytes = kViewBytes, b.pid = 4321;
    b.width = 320, b.height = 180, b.latest = 1, b.frames = 7, b.inGame = 1;
    b.slotSeq[0] = 5, b.slotSeq[1] = 7, b.slotSeq[2] = 6;
    for (int s = 0; s < kViewSlots; ++s)
        for (int i = 0; i < 16; ++i) b.slotProj[s][i] = (float)(s * 100 + i);
    b.objectSeq = 8, b.objectCount = 2, b.state = kViewFree | kViewNoHud, b.failures = 3;
    b.alive = 11, b.beat = 12, b.wantW = 1280, b.wantH = 720, b.command = 13, b.flags = kViewFree, b.lookX = -14, b.lookY = 15, b.keys = 33, b.speed = 150;
    b.objects[0] = {4, 2, 6, 10.5f, 1.f, -20.f, 0.5f, 90, "Emily"};
    b.objects[1] = {128, 1, 0, 12.f, 1.f, -22.f, 3.f, 60, "York"};
    return bytes;
}

int main(int argc, char** argv) {
    Sizes();
    Steering();
    CHECK(offsetof(ViewBlock, alive) == 264 && offsetof(ViewBlock, objects) == 512);
    const auto now = Sample();
    if (argc > 2 && !strcmp(argv[2], "write")) {
        FILE* f = fopen(argv[1], "wb");
        if (!f) return 1;
        fwrite(now.data(), 1, now.size(), f);
        fclose(f);
    } else if (argc > 1) {
        std::vector<unsigned char> file(now.size() + 1);
        FILE* f = fopen(argv[1], "rb");
        const size_t n = f ? fread(file.data(), 1, file.size(), f) : 0;
        if (f) fclose(f);
        CHECK(n == now.size() && !memcmp(file.data(), now.data(), n));  // else: test_viewblock studio/tests/block.bin write, and view.rs
    }
    printf("viewblock: %s\n", g_failed ? "checks failed" : "all good");
    return g_failed ? 1 : 0;
}
