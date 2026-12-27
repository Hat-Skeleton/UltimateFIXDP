// The reader of .dpquest files (src/dpquest.h): a file of DPQuest Studio, broken and hostile files. Part of `make test`.
#include "dpquest.h"
#include "scenebuild.h"

#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <initializer_list>
#include <string>
#include <utility>

using namespace ufx;

static int g_failed = 0;
#define CHECK(c) do { if (!(c)) { std::printf("FAILED line %d: %s\n", __LINE__, #c); ++g_failed; } } while (0)

static bool Parse(const std::string& text, Mission& m) {
    std::memset(&m, 0, sizeof m);
    for (MissionStep& s : m.steps) s.resident = 6, s.radius = 15, s.zone = -1, s.setHour = -1, s.giveCount = 1, s.sound = -1, s.music = -1;
    return DpquestParse(text.data(), text.size(), m);
}
static bool Same(const wchar_t* a, const wchar_t* b) { return std::wcscmp(a, b) == 0; }

int main() {
    static Mission m;
    const std::string good =
        "\xEF\xBB\xBF{\"format\":\"dpquest\",\"version\":1,\"name\":\"\xD0\x9F\xD0\xB8\xD1\x80\xD1\x96\xD0\xB3\",\"author\":\"A\",\"banner\":\"B\",\"end_text\":\"line one\\nline two\","
        "\"future\":{\"deep\":[1,2,{\"x\":null}],\"t\":true},"
        "\"steps\":[{\"kind\":\"talk\",\"title\":\"T\\u0456\",\"resident\":12,\"character_at\":{\"x\":1203.4,\"y\":12.0,\"z\":-884.25,\"yaw\":3.1},"
        "\"question\":\"Q?\",\"yes\":\"Y\",\"no\":\"N\",\"next_yes\":0,\"next_no\":-1,\"give_item\":86,\"give_count\":2,\"money\":500,\"node\":[10,20]},"
        "{\"kind\":\"reach\",\"target\":{\"x\":-10.5,\"y\":1,\"z\":2e2,\"yaw\":0},\"radius\":20,\"zone\":-1,\"character_at\":null,"
        "\"teleport\":{\"x\":1,\"y\":2,\"z\":3,\"yaw\":0.5},\"set_hour\":19,\"weather\":3,\"car\":4,\"car_place\":2,\"car_at\":{\"x\":7,\"y\":8,\"z\":9,\"yaw\":1}},"
        "{\"kind\":\"wait\",\"hour\":21},{\"kind\":\"line\",\"line\":\"bye\",\"motion_set\":2,\"motion\":17}]}";
    CHECK(Parse(good, m));
    CHECK(m.stepCount == 4);
    CHECK(Same(m.name, L"\x41F\x438\x440\x456\x433"));
    CHECK(Same(m.endText, L"line one line two"));  // one line always
    CHECK(m.steps[0].kind == 0 && m.steps[0].resident == 12 && m.steps[0].placed == 1);
    CHECK(m.steps[0].x == 1203400 && m.steps[0].y == 12000 && m.steps[0].z == -884250 && m.steps[0].yaw == 3100);
    CHECK(Same(m.steps[0].title, L"T\x456") && Same(m.steps[0].question, L"Q?") && Same(m.steps[0].yes, L"Y"));
    CHECK(m.steps[0].nextNo == -1 && m.steps[0].giveItem == 86 && m.steps[0].giveCount == 2 && m.steps[0].money == 500);
    CHECK(m.steps[1].kind == 2 && m.steps[1].x == -10500 && m.steps[1].y == 1000 && m.steps[1].z == 200000 && m.steps[1].placed == 0);
    CHECK(m.steps[1].radius == 20 && m.steps[1].teleport == 1 && m.steps[1].tx == 1000 && m.steps[1].tyaw == 500);
    CHECK(m.steps[1].setHour == 19 && m.steps[1].weather == 3 && m.steps[1].car == 4 && m.steps[1].carPlace == 2 && m.steps[1].carZ == 9000);
    CHECK(m.steps[2].kind == 3 && m.steps[2].hour == 21);
    CHECK(m.steps[3].kind == 1 && m.steps[3].motionSet == 2 && m.steps[3].motion == 17 && Same(m.steps[3].line, L"bye"));

    // the resident himself: no place is needed, and only a talk or a line can have it
    static Mission own;
    CHECK(Parse("{\"format\":\"dpquest\",\"version\":1,\"steps\":[{\"kind\":\"talk\",\"resident\":5,\"own\":1,\"character_at\":null},"
                "{\"kind\":\"line\",\"own\":0},{\"kind\":\"reach\",\"own\":1}]}", own));
    CHECK(own.steps[0].placed == 2 && own.steps[0].resident == 5 && own.steps[1].placed == 0 && own.steps[2].placed == 0);

    // a scene: its shots, and the script made of them walked as the game walks it (header: block length, length, command, values, opens)
    static Mission sc;
    CHECK(Parse("{\"format\":\"dpquest\",\"version\":1,\"steps\":[{\"kind\":\"wait\",\"hour\":3},{\"kind\":\"scene\",\"resident\":6,\"shots\":["
                "{\"camera\":{\"x\":1,\"y\":2,\"z\":3},\"target\":{\"x\":4,\"y\":5,\"z\":-6.5},\"fov\":700,\"hold\":20,\"who\":1,\"motion_set\":0,\"motion\":5,\"line\":\"One\"},"
                "{\"camera\":{\"x\":7,\"y\":8,\"z\":9},\"target\":{\"x\":1,\"y\":1,\"z\":1},\"fov\":436,\"move\":15,\"hold\":10,\"who\":2,\"motion\":3,\"new\":[1]}]}]}", sc));
    CHECK(sc.stepCount == 2 && sc.steps[1].kind == kMkScene && sc.shots[0].step == 2 && sc.shots[1].step == 2 && sc.shots[2].step == 0);
    CHECK(sc.shots[0].tz == -6500 && sc.shots[0].fov == 700 && Same(sc.shots[0].line, L"One") && sc.shots[1].move == 15 && sc.shots[1].who == 2);
    {
        int motion[kSceneShots] = {0x2417, 0x2559};
        static unsigned char code[0x2000];
        const unsigned size = SceneBuild(sc.shots, 2, motion, true, 0x2557, code, sizeof code);
        CHECK(size > 200 && size < 2000);
        CHECK(!SceneBuild(sc.shots, 1, motion, true, 0x2557, code, sizeof code));   // no shots
        CHECK(!SceneBuild(sc.shots, 2, motion, true, 0x2557, code, size - 1));      // no room
        CHECK(SceneBuild(sc.shots, 2, motion, true, 0x2557, code, size) == size);
        int modes[2] = {0, 0}, messages = 0, blocks = 0, motions = 0, joins = 0, eases = 0;
        unsigned at = 0, blockEnd = 0;
        bool ended = false;
        while (at + 8 <= size && !ended) {
            const unsigned block = code[at] | code[at + 1] << 8, length = code[at + 2] | code[at + 3] << 8, op = code[at + 4];
            const unsigned char* v = code + at + 8;
            at += 8 + length;
            CHECK((block != 0) == (code[at - length - 2] == 1));
            if (block) { CHECK(!blockEnd); blockEnd = at + block; ++blocks; }
            if (op == 0x85) ++modes[v[0] ? 1 : 0];
            if (op == 0x80) { ++messages; CHECK(v[0] == 0x40 && v[1] == 0x44); }
            if (op == 0x22) { ++motions; CHECK(blockEnd != 0); }
            if (op == 0x87) { ++joins; CHECK(!modes[1]); }
            if (op == 0x28 && (v[0] | v[1] << 8) == 90) ++eases;
            if (op == 0x11) { CHECK(!blockEnd); }  // a block that waits for blocks waits for itself
            if (op == 0x01) {
                if (blockEnd) { CHECK(blockEnd == at); blockEnd = 0; }
                else ended = true;
            }
        }
        CHECK(ended && at == size && modes[0] == 1 && modes[1] == 1 && messages == 1 && motions == 4 && joins == 1 && eases == 1 && blocks == 9);  // (two of the blocks: York looks at him, and no longer)
        // without the character none of the script names him
        const unsigned alone = SceneBuild(sc.shots, 2, motion, false, 0x2557, code, sizeof code);
        bool named = false;
        for (unsigned i = 0; i + 1 < alone; ++i) named |= code[i] == 0xF7 && code[i + 1] == 0x7C;
        CHECK(alone && !named);
        if (const char* to = std::getenv("SCENE_OUT")) {
            const unsigned n = SceneBuild(sc.shots, 2, motion, true, 0x2557, code, sizeof code);
            if (FILE* f = std::fopen(to, "wb")) std::fwrite(code, 1, n, f), std::fclose(f);
        }
    }
    {   // who speaks, and what the script does about it
        CHECK(SceneSpeaker(L"\x419\x43E\x440\x43A: a") == 1 && SceneSpeaker(L"Agent York: a") == 1 && SceneSpeaker(L"Emily: York, a") == 2);
        CHECK(SceneSpeaker(L"The next day") == 0 && SceneSpeaker(L": a") == 0 && SceneSpeaker(L"") == 0 && SceneSpeaker(L"A long line with its colon far away: a") == 0);
        CHECK(Parse("{\"format\":\"dpquest\",\"version\":1,\"steps\":[{\"kind\":\"scene\",\"resident\":6,\"shots\":["
                    "{\"line\":\"Emily: One\"},{\"line\":\"York: Two\"},{\"line\":\"Three\"},{\"line\":\"Emily: Four\",\"who\":2,\"motion\":3}]}]}", sc));
        const int motion[kSceneShots] = {0, 0, 0, 0x2559};
        static unsigned char code[0x2000];
        auto count = [&](bool character, bool turn, unsigned op) {
            const unsigned size = SceneBuild(sc.shots, 1, motion, character, 0x25AA, code, sizeof code, turn, true);
            int found = 0;
            for (unsigned at = 0; at + 8 <= size; at += 8 + (code[at + 2] | code[at + 3] << 8)) found += code[at + 4] == op;
            return size ? found : -1;
        };
        CHECK(count(true, true, 0x3B) == 4 && count(true, true, 0x20) == 2 && count(true, true, 0xB2) == 2 && count(true, true, 0x01) >= 9);
        CHECK(count(true, false, 0x20) == 0 && count(false, true, 0x20) == 0 && count(false, true, 0x3B) == 2 && count(false, true, 0xB2) == 0);
        // the bytes the game's own scripts have for these commands
        SceneCode c = {code, 0, sizeof code, false, -1};
        static const unsigned char kLayer[] = {0x16, 0, 0x3B, 6, 0, 0, 0, 0, 0, 0, 0xB7, 0x25, 0, 0, 0xE2, 0xFF, 9, 0, 'P', 'M', '_', 'W', 'a', 'i', 's', 't', 0, 0};
        static const unsigned char kTurn[] = {0x19, 0, 0x20, 7, 0, 0, 0, 0, 0, 0, 0x64, 0x7F, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0};
        static const unsigned char kLook[] = {0x17, 0, 0xB2, 7, 0, 0, 1, 0x64, 0x7F, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0x80, 0xBF, 0, 0, 0, 0};
        c.Layer(kActorQuest, 0x25B7, "PM_Waist", false);
        CHECK(!std::memcmp(code + 14, kLayer, sizeof kLayer) && c.size == 12 + 8 + 22 + 8);
        c.size = 0, c.Face(kActorQuest, kActorYork);
        CHECK(!std::memcmp(code + 14, kTurn, 29) && c.size == 12 + 8 + 25 + 8);
        c.size = 0, c.Look(kActorQuest, kActorYork, true);
        CHECK(!std::memcmp(code + 14, kLook, sizeof kLook) && c.size == 12 + 8 + 23 + 8);
        // an effect by its name: the whole command as 34 places of the game's scripts have it for "gmse055"
        static const unsigned char kSound[] = {0, 0, 0x2C, 0, 0x8D, 0x0D, 0, 0, 8, 0, 'g', 'm', 's', 'e', '0', '5', '5', 0, 0, 0, 0, 0, 0, 0, 0, 0, 0xFF, 0xFF, 0xFF, 0xFF,
                                               0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0};
        c.size = 0, c.Sound("gmse055");
        CHECK(c.size == sizeof kSound && !std::memcmp(code, kSound, sizeof kSound));
        float widest = 0.f;
        for (unsigned ms = 0; ms < 6000; ms += 7) {
            const float open = SceneMouth(ms, 40);
            CHECK(open >= 0.f && open <= 0.8f && (ms < 2600 || open == 0.f));
            if (open > widest) widest = open;
        }
        CHECK(widest > 0.6f);
    }
    {   // the game's own sounds: a step's effect and music, a shot's effect; whatever the file says, a number of the tables or none
        static Mission snd;
        CHECK(Parse("{\"format\":\"dpquest\",\"version\":1,\"steps\":[{\"kind\":\"line\",\"sound\":1030,\"music\":91},{\"kind\":\"line\"},"
                    "{\"kind\":\"scene\",\"sound\":0,\"music\":0,\"shots\":[{\"sound\":0,\"line\":\"a\"},{\"hold\":5},{\"sound\":-1},{\"sound\":1031},{\"sound\":1e12},{\"sound\":57}]}]}", snd));
        CHECK(snd.steps[0].sound == 1030 && snd.steps[0].music == 91 && snd.steps[1].sound == -1 && snd.steps[1].music == -1 && snd.steps[2].sound == 0 && snd.steps[2].music == 0);
        CHECK(snd.shots[0].sound == 1 && snd.shots[1].sound == 0 && snd.shots[2].sound == 0 && snd.shots[3].sound == 0 && snd.shots[4].sound == 0 && snd.shots[5].sound == 58);
        CHECK(SoundNarrow(0) == 0 && SoundNarrow(1030) == 1030 && SoundNarrow(1031) == -1 && SoundNarrow(-1) == -1 && SoundNarrow(-2147483647 - 1) == -1 && SoundNarrow(2147483647) == -1);
        CHECK(MusicNarrow(0) == 0 && MusicNarrow(91) == 91 && MusicNarrow(92) == -1 && MusicNarrow(-1) == -1 && MusicNarrow(1030) == -1);
        // a name of the game's tables: letters, digits, the underline; anything else, an empty one or one without an end is no name
        char name[kSoundNameMax + 1];
        CHECK(SoundNameClean("plse000\0\0\0\0\0\x02", 13, name) && !std::strcmp(name, "plse000"));
        CHECK(SoundNameClean("bgm00", 12, name) && !std::strcmp(name, "bgm00") && SoundNameClean("DESE_07", 13, name));
        CHECK(!SoundNameClean("", 13, name) && !name[0] && !SoundNameClean("a\"b", 13, name) && !name[0] && !SoundNameClean("a\\b", 13, name) && !SoundNameClean("..\\x", 13, name));
        CHECK(!SoundNameClean("a b", 13, name) && !SoundNameClean("abc\x80", 13, name) && !SoundNameClean("abcdefghijklm", 13, name) && !SoundNameClean("abcdefghijkl", 12, name));
        CHECK(SoundNameClean("abcdefghijkl", 13, name) && !std::strcmp(name, "abcdefghijkl"));
        {   // the effects a quest began: nothing is due while it runs; after its end each one once it has sounded for kSoundLeftMs
            QuestEffects q = {};
            CHECK(q.Due(0) == -1 && q.Due(4000000000u) == -1);
            q.Began(40, 1000), q.Began(41, 6000), q.Began(-1, 6000), q.Began(1031, 6000);
            CHECK(q.Due(1000000) == -1);  // the quest runs: however long ago
            q.Over();
            CHECK(q.Due(1000 + kSoundLeftMs - 1) == -1);
            CHECK(q.Due(1000 + kSoundLeftMs) == 40 && q.Due(1000 + kSoundLeftMs) == -1);  // once only
            CHECK(q.Due(6000 + kSoundLeftMs - 1) == -1 && q.Due(6000 + kSoundLeftMs) == 41 && q.Due(4000000000u) == -1);
            // the same effect again takes its old place and its new time; one begun by the next quest is not owed by the last one
            q.Began(7, 100), q.Began(7, 5000), q.Over();
            CHECK(q.Due(100 + kSoundLeftMs) == -1);
            q.Began(7, 20000);
            CHECK(q.Due(20000 + kSoundLeftMs) == -1);
            q.Over();
            CHECK(q.Due(20000 + kSoundLeftMs) == 7 && q.Due(4000000000u) == -1);
            // more than the list holds: the oldest gives its place, the rest are all stopped
            QuestEffects many = {};
            for (int i = 0; i < kSoundHeld + 2; ++i) many.Began(100 + i, 1000u * (unsigned)(i + 1));
            many.Over();
            int got = 0, low = 9999;
            for (int due; (due = many.Due(1000000)) >= 0; ++got) low = due < low ? due : low;
            CHECK(got == kSoundHeld && low == 102);
            // the clock goes round (49 days): differences still hold
            QuestEffects round = {};
            round.Began(5, 0xFFFFFF00u), round.Over();
            CHECK(round.Due(0xFFFFFF00u + kSoundLeftMs - 1) == -1 && round.Due(0xFFFFFF00u + kSoundLeftMs) == 5);
        }
        // the scene's script: one PlaySe for every shot that has a name, before the shot's line, none without names
        const int motion[kSceneShots] = {};
        static unsigned char code[0x2000];
        const char* sound[kSceneShots] = {"gmse055", nullptr, nullptr, "", nullptr, "plse172"};
        auto walk = [&](const char* const* names, int* before) {
            const unsigned size = SceneBuild(snd.shots, 3, motion, false, 0, code, sizeof code, false, false, names);
            int found = 0, messages = 0;
            for (unsigned at = 0; at + 8 <= size; at += 8 + (code[at + 2] | code[at + 3] << 8)) {
                if (code[at + 4] == 0x80) ++messages;
                if (code[at + 4] == 0x8D) {
                    if (!found) *before = messages;
                    ++found;
                    CHECK((code[at + 2] | code[at + 3] << 8) == 44 && code[at + 5] == 13 && !code[at] && !code[at + 1]);
                }
            }
            return size ? found : -1;
        };
        int before = -1;
        CHECK(walk(sound, &before) == 2 && before == 0);
        CHECK(walk(nullptr, &before) == 0);
    }
    {   // a place for the character: where York walked, never across what he walked round
        static Trail t;
        float out[3];
        t.Clear();
        const float desk[3] = {0.f, 5.f, 20.f};
        CHECK(!t.Pick(desk, out));
        for (int i = 0; i <= 40; ++i) t.Step(0.f, 5.f, (float)i / 2.f);
        CHECK(t.Pick(desk, out) && out[0] == 0.f && out[1] == 5.f && out[2] <= 13.5f && out[2] >= 10.f);
        for (int i = 0; i < 300; ++i) t.Step(i & 1 ? 1.5f : 0.f, 5.f, 20.f);  // he shuffles at the desk
        CHECK(t.Pick(desk, out) && out[2] <= 13.5f);
        t.Clear();
        for (int i = 0; i <= 8; ++i) t.Step(0.f, 5.f, (float)i);
        for (int i = 1; i <= 8; ++i) t.Step((float)i, 5.f, 8.f);
        for (int i = 1; i <= 8; ++i) t.Step(8.f, 5.f, 8.f - (float)i);
        const float round[3] = {8.f, 5.f, 0.f};
        CHECK(t.Pick(round, out) && out[0] == 8.f && out[2] >= 6.5f);  // up his last leg, not across to the first one
        t.Clear();
        for (int i = 0; i <= 8; ++i) t.Step(0.f, 5.f, (float)i);
        for (int i = 1; i <= 5; ++i) t.Step((float)i, 5.f, 8.f);
        const float corner[3] = {5.f, 5.f, 8.f};
        CHECK(!t.Pick(corner, out));  // near enough, but across the corner he walked round
        t.Step(300.f, 5.f, 0.f);
        CHECK(t.n == 1);  // a door
        for (int i = 0; i < 200; ++i) t.Step(300.f + (float)i, 5.f, 0.f);
        CHECK(t.n == Trail::kPoints);
    }
    {   // counted from York: he stands at 100, 5, 200 and looks along +x (a heading of 90 degrees), the camera 10 ahead of him and 3 to the side
        SceneShot s = {};
        const float york[3] = {100.f, 5.f, 200.f};
        s.x = 3000, s.y = 15000, s.z = 10000, s.tz = 1000;
        SceneShot same = s;
        SceneFromYork(same, york, 1.f, 0.f);
        CHECK(same.x == 3000 && same.z == 10000);
        s.rel = 1;
        SceneFromYork(s, york, 1.f, 0.f);
        CHECK(s.x == 110000 && s.y == 20000 && s.z == 197000 && s.tx == 101000 && s.ty == 5000 && s.tz == 200000 && !s.rel);
    }
    {   // too many shots: a step keeps eight, a quest forty-eight
        std::string many = "{\"format\":\"dpquest\",\"version\":1,\"steps\":[";
        for (int s = 0; s < 20; ++s) {
            many += s ? ",{\"kind\":\"scene\",\"shots\":[" : "{\"kind\":\"scene\",\"shots\":[";
            for (int i = 0; i < 12; ++i) many += i ? ",{\"hold\":5}" : "{\"hold\":5}";
            many += "]}";
        }
        CHECK(Parse(many + "]}", sc) && sc.shots[7].step == 1 && sc.shots[8].step == 2 && sc.shots[47].step == 6);
    }

    // not a quest, another version, broken
    CHECK(!Parse("", m));
    CHECK(!Parse("{}", m));
    CHECK(!Parse("{\"format\":\"dpquest\",\"version\":2,\"steps\":[]}", m));
    CHECK(!Parse("{\"format\":\"other\",\"version\":1}", m));
    CHECK(!Parse("{\"format\":\"dpquest\",\"version\":1,\"steps\":[{\"kind\":\"talk\"", m));
    CHECK(!Parse("{\"format\":\"dpquest\",\"version\":1,\"name\":\"unclosed", m));
    CHECK(!Parse("[1,2,3]", m));
    CHECK(Parse("{\"format\":\"dpquest\",\"version\":1}", m) && m.stepCount == 0);

    // every cut of a good file is refused or read, never a crash (run under the sanitizers when there are any)
    for (size_t n = 0; n < good.size(); ++n) Parse(good.substr(0, n), m);

    // more steps than the runner holds: the rest is dropped
    std::string many = "{\"format\":\"dpquest\",\"version\":1,\"steps\":[";
    for (int i = 0; i < 40; ++i) many += std::string(i ? "," : "") + "{\"kind\":\"wait\",\"hour\":" + std::to_string(i % 24) + "}";
    many += "]}";
    CHECK(Parse(many, m) && m.stepCount == kMissionSteps && m.steps[15].hour == 15);

    // texts longer than their fields are cut, with the ending zero in place
    const std::string longText = "{\"format\":\"dpquest\",\"version\":1,\"name\":\"" + std::string(5000, 'x') + "\",\"steps\":[{\"yes\":\"" + std::string(900, 'y') + "\"}]}";
    CHECK(Parse(longText, m) && std::wcslen(m.name) == 63 && std::wcslen(m.steps[0].yes) == 39);

    // nesting without an end, huge numbers
    CHECK(!Parse("{\"format\":\"dpquest\",\"version\":1,\"a\":" + std::string(5000, '[') + "}", m));
    CHECK(Parse("{\"format\":\"dpquest\",\"version\":1,\"steps\":[{\"radius\":1e400,\"hour\":-99999999999999999999,\"money\":1e-400}]}", m));

    // the goals: every kind by its word, what an unknown word becomes, the fields of a goal
    CHECK(Parse("{\"format\":\"dpquest\",\"version\":1,\"steps\":[{\"kind\":\"fish\",\"goal_item\":119,\"goal_count\":3,\"limit\":90,\"next_no\":-1},{\"kind\":\"darts\",\"goal_count\":500},"
                "{\"kind\":\"have_item\",\"goal_item\":100,\"take\":1},{\"kind\":\"have_money\"},{\"kind\":\"drive\"},{\"kind\":\"defeat\"},{\"kind\":\"defeated\"},{\"kind\":\"dance\"}]}", m));
    for (int i = 0; i < 6; ++i) CHECK(m.steps[i].kind == kMkFish + i);
    CHECK(m.steps[6].kind == kMkTalk && m.steps[7].kind == kMkTalk);
    CHECK(m.steps[0].goalItem == 119 && m.steps[0].goalCount == 3 && m.steps[0].limit == 90 && m.steps[1].goalCount == 500 && m.steps[2].take == 1);

    CHECK(CatchCounts(0x75, 0, 0) && CatchCounts(0x77, 4, 0) && !CatchCounts(0x70, 0, 0) && !CatchCounts(-2, 3, 0));
    CHECK(CatchCounts(0x70, 0, 1) && CatchCounts(-2, 3, 1) && !CatchCounts(0, 1, 1) && !CatchCounts(-2, 8, 1));
    CHECK(CatchCounts(0x76, 0, 0x76) && !CatchCounts(0x75, 0, 0x76));
    CatchWatch held = {true};
    CHECK(!held.Look(true) && !held.Look(false) && held.Look(true) && !held.Look(true) && !held.Look(false) && held.Look(true));

    static DownWatch down;
    const auto round = [&](std::initializer_list<std::pair<unsigned, int>> all) {
        int n = 0;
        down.Begin();
        for (const auto& [h, hp] : all) n += down.Look(h, hp);
        down.End();
        return n;
    };
    CHECK(round({{5, 100}, {6, 0}, {7, 40}}) == 0);  // number 6 lay there before
    CHECK(round({{5, 20}, {6, 0}, {7, 0}}) == 1);
    CHECK(round({{5, 0}, {6, 0}, {7, -3}}) == 1);
    CHECK(round({}) == 0 && round({{5, 0}}) == 0);   // gone, and its number comes back on another one
    CHECK(round({{5, 80}}) == 0 && round({{5, 0}}) == 1);
    int n = 0;
    down.Reset(), down.Begin();
    for (unsigned h = 1; h <= 300; ++h) n += down.Look(h, 10);
    down.End(), down.Begin();
    for (unsigned h = 1; h <= 300; ++h) n += down.Look(h, 0);
    CHECK(n == DownWatch::kMax);

    StepClock clock;
    clock.Start(0, 1000);
    CHECK(!clock.Over(900000) && !clock.Warn(10000));
    clock.Start(1, 0xFFFFFF00u);  // across the turn of the tick counter
    CHECK(!clock.Over(0xFFFFFFF0u) && clock.left == 760);
    CHECK(!clock.Over(500000) && clock.left == 510);  // a pause takes a quarter of a second
    CHECK(clock.Warn(600) && !clock.Warn(600));
    CHECK(!clock.Over(500200) && !clock.Over(500400) && clock.Over(500600) && !clock.Over(500800));

    if (g_failed) return 1;
    std::printf("test_dpquest: ok\n");
    return 0;
}
