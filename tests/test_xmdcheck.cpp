// The look-over of a mod's model (src/xmdcheck.h) on the made-up model that tests/test_xmd.py writes: the whole model passes, and
// each rule refuses the damage aimed at it with its own words. The same damage list is in test_xmd.py for the Python copy of
// the rules (tools/xmd.py `validate`), so the two cannot drift apart unseen.
//
//     test_xmdcheck build/synthetic.XMD build/synthetic_rigid.XMD
#include "xmdcheck.h"
#include <cstdio>
#include <cstring>
#include <fstream>
#include <functional>
#include <string>
#include <vector>
using namespace ufx;

static int g_failed = 0;
#define CHECK(x) do { if (!(x)) { ++g_failed; printf("FAIL line %d: %s\n", __LINE__, #x); } } while (0)

typedef std::vector<uint8_t> Bytes;

static void P8(Bytes& b, size_t o, uint32_t v) { b.at(o) = (uint8_t)v; }
static void P16(Bytes& b, size_t o, uint32_t v) { b.at(o) = (uint8_t)v, b.at(o + 1) = (uint8_t)(v >> 8); }
static void P32(Bytes& b, size_t o, uint32_t v) { P16(b, o, v & 0xFFFF), P16(b, o + 2, v >> 16); }
static uint32_t G32(const Bytes& b, size_t o) { return xmdcheck::R32(&b.at(o)); }
static uint32_t Sec(const Bytes& b, int i) { return G32(b, 0x64 + (size_t)i * 4); }

// The verdict on an exact-size heap copy, so that the address sanitizer sees a read past the file.
static const char* Verdict(const Bytes& b) {
    uint8_t* d = new uint8_t[b.size() ? b.size() : 1];
    if (!b.empty()) memcpy(d, b.data(), b.size());
    const char* r = XmdProblem(d, (uint32_t)b.size());
    delete[] d;
    return r;
}

struct Rule {
    const char* want;
    std::function<void(Bytes&)> damage;
};

int main(int argc, char** argv) {
    if (argc < 2) {
        printf("usage: test_xmdcheck SYNTHETIC.XMD SYNTHETIC_RIGID.XMD\n");
        return 2;
    }
    std::ifstream in(argv[1], std::ios::binary);
    const Bytes good((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
    CHECK(good.size() > 0xB0);
    if (good.size() <= 0xB0) return 1;
    const char* v = Verdict(good);
    if (v) printf("the made-up model is refused: %s\n", v);
    CHECK(v == nullptr);
    CHECK(XmdProblem(nullptr, 0) != nullptr);

    const uint32_t n = (uint32_t)good.size();
    const std::vector<Rule> rules = {
        {"shorter than a model's header", [](Bytes& b) { b.resize(0x40); }},
        {"not an XMD3 model", [](Bytes& b) { P8(b, 3, 0x32); }},
        {"the size in the header is not the file's", [n](Bytes& b) { P32(b, 4, n + 16); }},
        {"more than three weights a vertex", [](Bytes& b) { P8(b, 0x34, 4); }},
        {"an unknown body type", [](Bytes& b) { P8(b, 0x35, 6); }},
        {"a reserved header field is not zero", [](Bytes& b) { P8(b, 0x36, 1); }},
        {"the model's box is not a number", [](Bytes& b) { P32(b, 0x40, 0x7F800000); }},
        {"the number of nodes is out of range", [](Bytes& b) { P16(b, 0x2A, 256); }},
        {"no meshes or no texture sets", [](Bytes& b) { P16(b, 0x2C, 0); }},
        {"a count is out of range", [](Bytes& b) { P32(b, 0x14, 0x10000); }},
        {"the first vertex stream has an unknown size", [](Bytes& b) { P8(b, 0x39, 28); }},
        {"the second vertex stream has an unknown size", [](Bytes& b) { P8(b, 0x3A, 12); }},
        {"palettes do not fit the model's kind", [](Bytes& b) { P16(b, 0x5A, 0); }},
        {"a section the game's models never have", [](Bytes& b) { P32(b, 0x64 + 15 * 4, 0x12345678); }},
        {"the index section is not in the file", [](Bytes& b) { P32(b, 0x64 + 10 * 4, 0); }},
        {"an empty section has an offset", [](Bytes& b) { P8(b, 0x37, 0); }},
        {"a section lies outside the block before the indices", [](Bytes& b) { P32(b, 0x64 + 1 * 4, 0xFFFFFF00); }},
        {"the indices run past the end of the file", [](Bytes& b) { P32(b, 8, 0x7FFFFFF); }},
        {"the first vertex stream is not in the file", [](Bytes& b) { P32(b, 0x64 + 11 * 4, 16); }},
        {"the second vertex stream is not in the file", [n](Bytes& b) { P32(b, 0x64 + 12 * 4, n - 8); }},
        {"a texture set's name has no end", [](Bytes& b) { for (int i = 0; i < 16; ++i) P8(b, Sec(b, 0) + i, 'A'); }},
        {"a node's name has no end", [](Bytes& b) { for (int i = 0; i < 15; ++i) P8(b, Sec(b, 1) + i, 'A'); }},
        {"a node's parent does not come before it", [](Bytes& b) { P8(b, Sec(b, 1) + 0x90 + 15, 2); }},
        {"a node's matrix is not a number", [](Bytes& b) { P32(b, Sec(b, 1) + 0x50, 0xFFC00000); }},
        {"a palette's range is wrong", [](Bytes& b) { P16(b, Sec(b, 17), 1); }},
        {"a palette names a node the model does not have", [](Bytes& b) { P8(b, Sec(b, 17) + 5, 3); }},
        {"the palettes' total is not the header's", [](Bytes& b) { P32(b, 0x5C, 3); }},
        {"a mesh's name has no end", [](Bytes& b) { for (int i = 0; i < 14; ++i) P8(b, Sec(b, 2) + i, 'A'); }},
        {"a mesh field the game's models keep at -1 is not", [](Bytes& b) { P16(b, Sec(b, 2) + 0x10, 0); }},
        {"a mesh hangs on a node the model does not have", [](Bytes& b) { P16(b, Sec(b, 2) + 0x12, 3); }},
        {"a mesh's box is not a number", [](Bytes& b) { P32(b, Sec(b, 2) + 0x30, 0x7F800001); }},
        {"a mesh has too few indices or a wrong number of vertices", [](Bytes& b) { P32(b, Sec(b, 2) + 0x34, 2); }},
        {"a mesh's index or vertex range is out of step", [](Bytes& b) { P32(b, Sec(b, 2) + 0x3C, 1); }},
        {"a mesh has more than three weights a vertex", [](Bytes& b) { P8(b, Sec(b, 2) + 0x45, 4); }},
        {"a mesh field has a value the game's models never have", [](Bytes& b) { P8(b, Sec(b, 2) + 0x46, 2); }},
        {"a reserved mesh field is not zero", [](Bytes& b) { P8(b, Sec(b, 2) + 0x4F, 1); }},
        {"a mesh uses a palette the model does not have", [](Bytes& b) { P8(b, Sec(b, 2) + 0x44, 1); }},
        {"an index points past its mesh's vertices", [](Bytes& b) { P16(b, Sec(b, 10) + 2, 24); }},
        {"a vertex is bound to a bone its palette does not have", [](Bytes& b) { P8(b, Sec(b, 11) + 12, 2); }},
        {"the meshes do not cover all indices and vertices", [](Bytes& b) { P32(b, 8, G32(b, 8) + 1); }},
        {"a physics shape is not a number", [](Bytes& b) { P32(b, Sec(b, 5), 0x7F800000); }},
        {"a physics shape is out of range", [](Bytes& b) { P8(b, Sec(b, 5) + 0x28, 3); }},
        {"the collision counts do not fit each other", [](Bytes& b) { P32(b, 0x1C, 9); }},
        {"a collision group's head is not as the game's models have it", [](Bytes& b) { P16(b, Sec(b, 6), 0); }},
        {"a collision group's range is wrong", [](Bytes& b) { P32(b, Sec(b, 6) + 8, 3); }},
        {"a collision triangle points past the points", [](Bytes& b) { P16(b, Sec(b, 8) + 4, 5); }},
        {"a collision triangle's normal is past the points", [](Bytes& b) { P16(b, Sec(b, 9) + 8, 5); }},
        {"a collision point is not a number", [](Bytes& b) { P32(b, Sec(b, 7) + 4, 0x7F800000); }},
    };
    for (const Rule& r : rules) {
        Bytes b = good;
        r.damage(b);
        const char* got = Verdict(b);
        if (!got || strcmp(got, r.want)) {
            ++g_failed;
            printf("FAIL: the damage for [%s] gave [%s]\n", r.want, got ? got : "ok");
        }
    }

    // Rules that need their own damage. Collision without groups, and groups that stop short of the triangles:
    {
        Bytes b = good;
        P8(b, 0x38, 0), P32(b, 0x64 + 6 * 4, 0);
        const char* got = Verdict(b);
        CHECK(got && !strcmp(got, "collision groups without triangles or triangles without groups"));
        b = good;
        P32(b, Sec(b, 6) + 4, 3);
        got = Verdict(b);
        CHECK(got && !strcmp(got, "the collision groups do not cover all triangles"));
    }
    // A vertex with no weight on a bone may name any bone (the game's models do): only weighted ones are judged.
    {
        Bytes b = good;
        const size_t v0 = Sec(b, 11);
        P8(b, v0 + 12 + 3, 200);      // the fourth bone byte, its weight is 0
        CHECK(Verdict(b) == nullptr);
        P8(b, v0 + 16 + 3, 1);        // now it has a weight
        CHECK(Verdict(b) != nullptr);
    }
    // A model with no weights: the vertex's one bone byte is judged against the nodes of its palette.
    if (argc > 2) {
        std::ifstream in2(argv[2], std::ios::binary);
        const Bytes rigid((std::istreambuf_iterator<char>(in2)), std::istreambuf_iterator<char>());
        CHECK(rigid.size() > 0xB0 && rigid[0x34] == 0 && rigid[0x39] == 20);
        if (rigid.size() > 0xB0) {
            CHECK(Verdict(rigid) == nullptr);
            Bytes b = rigid;
            P8(b, Sec(b, 11) + 16, 2);    // the palette has two nodes
            const char* got = Verdict(b);
            CHECK(got && !strcmp(got, "a vertex is bound to a bone its palette does not have"));
            b = rigid;
            P8(b, Sec(b, 11) + 17, 200);  // the three bytes after it are not read
            CHECK(Verdict(b) == nullptr);
        }
    } else {
        ++g_failed;
        printf("FAIL: the rigid model was not given\n");
    }
    // Every cut of the file is refused, and none makes the check read past the end (the address sanitizer would stop it).
    for (uint32_t cut = 0; cut < n; cut += (cut < 0x100 ? 1 : 7)) {
        Bytes b(good.begin(), good.begin() + cut);
        CHECK(Verdict(b) != nullptr);
        if (b.size() >= 8) {
            P32(b, 4, cut);           // with the header's size made to agree, so that the later rules are reached
            CHECK(Verdict(b) != nullptr);
        }
    }
    // Every single byte of the header and of the block before the indices set to FFh and to 80h: no crash, whatever the verdict.
    for (uint32_t o = 0; o < Sec(good, 10); ++o) {
        Bytes b = good;
        b[o] = 0xFF;
        (void)Verdict(b);
        b[o] = 0x80;
        (void)Verdict(b);
    }
    // ---- The physics set-up file (XNV): a made-up one passes, each rule catches its damage, no cut and no byte makes the check
    // read past the file.
    {
        using namespace xnvcheck;
        Bytes x(kSize, 0);
        P32(x, 0x20, kCount), P32(x, 0x24, kCount);
        const uint32_t one = 0x3F800000u, nan = 0x7FC00000u, inf = 0x7F800000u, minus = 0xBF800000u, huge = 0x501502F9u;  // 1e10
        P32(x, 0x1C, one);
        for (uint32_t i = 0; i < kCount; ++i) {
            P32(x, kBodies + i * kBody + 0x28, one);
            P32(x, kBodies + i * kBody + 0x1C, nan);   // not read without the flag: the game's own files have such
            P32(x, kJoints + i * kJoint + 0x20, 8 + i % 4);
            P32(x, kJoints + i * kJoint + 0x3C, minus);  // a limit of -1 degree
            P32(x, kLinks + i * kJoint + 0x20, 0x40B75C42u);  // a free slot's leftovers
            P32(x, kLinks + i * kJoint + 0x30, nan);
        }
        P32(x, kLinks + 3 * kJoint + 0x70, 1), P32(x, kLinks + 3 * kJoint + 0x20, 11), P32(x, kLinks + 3 * kJoint + 0x30, one);
        auto verdict = [](const Bytes& b) {
            uint8_t* d = new uint8_t[b.size() ? b.size() : 1];
            if (!b.empty()) memcpy(d, b.data(), b.size());
            const char* r = XnvProblem(d, (uint32_t)b.size());
            delete[] d;
            return r;
        };
        const char* v0 = verdict(x);
        if (v0) printf("the made-up physics file is refused: %s\n", v0);
        CHECK(v0 == nullptr);
        CHECK(XnvProblem(nullptr, 0) != nullptr);
        const uint32_t b7 = kBodies + 7 * kBody, j9 = kJoints + 9 * kJoint, l3 = kLinks + 3 * kJoint, jLast = kJoints + 219 * kJoint, l199 = kLinks + 199 * kJoint;
        const std::vector<Rule> xr = {
            {"not the size of the game's physics files", [](Bytes& b) { b.resize(kSize - 1); }},
            {"not the size of the game's physics files", [](Bytes& b) { b.resize(kSize + 1); }},
            {"the record count is not the game's", [](Bytes& b) { P32(b, 0x20, 221); }},
            {"the record count is not the game's", [](Bytes& b) { P32(b, 0x20, 219); }},
            {"the record count is not the game's", [](Bytes& b) { P32(b, 0x20, 0); }},
            {"the record count is not the game's", [](Bytes& b) { P32(b, 0x20, 0x7FFFFFFF); }},
            {"the inertia scale in the header is not a sane number", [=](Bytes& b) { P32(b, 0x1C, nan); }},
            {"the inertia scale in the header is not a sane number", [=](Bytes& b) { P32(b, 0x1C, minus); }},
            {"a body's density is not a sane number", [=](Bytes& b) { P32(b, b7 + 0x28, inf); }},
            {"a body's density is not a sane number", [=](Bytes& b) { P32(b, b7 + 0x28, minus); }},
            {"a body's density is not a sane number", [=](Bytes& b) { P32(b, kBodies + 219 * kBody + 0x28, huge); }},
            {"a body's inertia scale is not a sane number", [=](Bytes& b) { P32(b, b7 + 0x20, 0x12000); }},
            {"a joint of a type the game's files do not use", [=](Bytes& b) { P32(b, j9 + 0x20, 7); }},
            {"a joint of a type the game's files do not use", [=](Bytes& b) { P32(b, jLast + 0x20, 12); }},
            {"a joint's value is not a sane number", [=](Bytes& b) { P32(b, j9 + 0x38, nan); }},
            {"a joint's value is not a sane number", [=](Bytes& b) { P32(b, j9 + 0x60, inf); }},
            {"a joint's value is not a sane number", [=](Bytes& b) { P32(b, jLast + 0x74, huge | 0x80000000u); }},
            {"a link of a type the game's files do not use", [=](Bytes& b) { P32(b, l3 + 0x20, 0); }},
            {"a link's value is not a sane number", [=](Bytes& b) { P32(b, l3 + 0x30, nan); }},
            {"a link's value is not a sane number", [=](Bytes& b) { P32(b, l3 + 0x60, inf); }},
            {"a link's value is not a sane number", [=](Bytes& b) { P32(b, l3 + 0x74, nan); }},
            {"a link of a type the game's files do not use", [=](Bytes& b) { P32(b, l199 + 0x70, 1); }},
        };
        for (const Rule& r : xr) {
            Bytes b = x;
            r.damage(b);
            const char* got = verdict(b);
            if (!got || strcmp(got, r.want)) {
                ++g_failed;
                printf("FAIL: wanted \"%s\", got \"%s\"\n", r.want, got ? got : "(passed)");
            }
        }
        // What the game does not read may hold anything: a joint's first three floats, a link the game skips or never reaches,
        // an inertia scale without its flag.
        {
            Bytes b = x;
            P32(b, j9 + 0x2C, nan), P32(b, j9 + 0x30, inf), P32(b, j9 + 0x34, nan);
            P32(b, kLinks + 200 * kJoint + 0x70, 1), P32(b, kLinks + 200 * kJoint + 0x30, nan);
            P32(b, b7 + 0x1C, inf);
            P32(b, 0x1C, 0x80000000u);  // minus zero is zero
            CHECK(verdict(b) == nullptr);
        }
        for (uint32_t cut = 0; cut < kSize; cut += 997) {
            Bytes b(x.begin(), x.begin() + cut);
            CHECK(verdict(b) != nullptr);
        }
        for (uint32_t o = 0; o < kSize; o += 3) {
            Bytes b = x;
            b[o] = 0xFF;
            (void)verdict(b);
        }
    }
    printf("test_xmdcheck: %d checks failed\n", g_failed);
    return g_failed ? 1 : 0;
}
