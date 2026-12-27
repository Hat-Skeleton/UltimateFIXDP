// Quests of the editor and what runs them. A quest is a text file, UltimateFix\missions\missionN.ini (UTF-8 or UTF-16, the
// reader takes both), written by the quest editor (the page the mod serves, editor_server.cpp) or by hand:
//
//   [Mission]  Name, Author, Banner (the start banner; empty = none), EndText (shown when the quest is done), Steps (1..16)
//   [StepN]    Kind      0 a talk with a choice of two answers, 1 a line without a choice, 2 reach a place, 3 wait for an hour,
//                        4 catch fish, 5 score at darts, 6 have a thing, 7 have money, 8 drive a car, 9 put enemies down,
//                        10 a scene: its shots are the sections [ShotN]
//              Title     the objective shown when the step begins
//              talk / line: Resident (1..49), Placed (0 = in front of York, 1 = at X Y Z, 2 = the resident himself, wherever his
//                           day has taken him: the game shows its icon over him and begins the talk itself), X Y Z Yaw (thousandths), MotionSet, Motion,
//                           Line, Question, Yes, No, AfterYes, AfterNo
//              reach:       X Y Z, Radius (metres), Zone (-1 = any)
//              wait:        Hour (0..23)
//              4..9:        GoalItem (fish: 0 any fish, 1 any catch, 117..119 that fish; a thing: its number), GoalCount (how many,
//                           the points or the dollars), Take (1 = the thing or the money is taken when the step is done)
//              2..9:        Limit (seconds; 0 = none): when they are over the quest goes to NextNo, or fails when that is -1
//              when it begins: Teleport (1 = York is put at TX TY TZ TYaw), SetHour (-1 = leave), Weather (0 leave, 1 clear,
//                           2 cloudy, 3 rain), Car (0 none, 1..16 of the spawner's list), CarPlace (0 behind York, 1 well ahead of him,
//                           2 at CarX CarY CarZ CarYaw)
//                           Sound (the game's own effect by its number 0..1030, heard once; -1 = none), Music (the game's own piece
//                           0..91 from this step on, until the quest is over or stopped: then the area's own again; -1 = none)
//              when it is done: GiveItem, GiveCount, Money (a talk: for the first answer only)
//              a scene:     Resident (0 = nobody), Placed, X Y Z Yaw as for a talk
//   [ShotN]    (1..48) Step (whose scene it is in), X Y Z (the camera) TX TY TZ (what it looks at) in thousandths, Fov (thousandths of a
//              radian), Relative (1 = both points are counted from York as the scene begins: X to the side, Y up, Z ahead), Move (tenths of a second the camera takes to come here from the shot before, 0 = a cut), Hold (tenths of a second),
//              Who (whose motion: 0 nobody, 1 York, 2 the character), MotionSet, Motion, Line, Sound (an effect as the shot begins, -1 = none)
//              then:        NextYes, NextNo (0 = the following step, -1 = the quest ends, N = step N; "No" only for a talk and a limit)
//
// A file of the first version ([Actor] and [Talk]) is read as a quest of one talk. One character stands at a time: the one of
// the running step. Where a quest stopped is kept in missions\progress.ini, never in the game's save.
//
// Running uses what the mission lab proved in the game: the mod's own event script (number 900) with its texts in the game's
// messages, rewritten in place for each step, and the doll for the character (combat_strafe.cpp).
#include "../base.h"
#include "../lab_dsb.h"
#include "../questsound.h"
#include "../scenebuild.h"
#include "../sites.h"

namespace ufx {

Mission g_mission;

namespace {

volatile int g_request = 0;  // 2 = run (from the saved step), 3 = stop, 4 = run from the first step
volatile int g_requestSlot = 0;  // the slot the request is for (0 = the loaded one)
bool g_active = false;
int g_step = 0;              // the running step, 0-based
int g_phase = 0;             // 0 = the step has to begin, 1 = it waits for its condition
volatile int g_talkDone = 0; // 1 = the talk ended with the second answer (or had none), 2 = with the first
int g_count = 0;             // how far the goal of the running step is
CatchWatch g_catch;
DownWatch g_down;
StepClock g_clock;
int g_sceneTicks = 0;        // a scene step: updates it has waited for its beginning, -1 = it runs
Trail g_trail;                // where York has walked lately
float g_scenePlace[4];       // where the scene's character was put
struct { int resident; float place[4]; } g_lastPut;  // the character put before York last, and where
int g_bannerWait = 0;        // player updates to wait for the start banner before the first step begins
wchar_t g_state[2][40] = {L"не запущено", L"not running"};

// The row shows a few words; the reason goes to a notice
void SetState(const wchar_t* uk, const wchar_t* en, const wchar_t* whyUk = nullptr, const wchar_t* whyEn = nullptr) {
    lstrcpynW(g_state[0], uk, 38);
    lstrcpynW(g_state[1], en, 38);
    if (whyUk) ShowNotice(uk, en, whyUk, whyEn, 6);
}

void ProgressPath(wchar_t* out) {
    lstrcpyW(out, g_paths.dataDir);
    lstrcatW(out, L"missions\\progress.ini");
}
void SaveProgress(int stepOneBased, int done) {
    wchar_t path[MAX_PATH + 40], sec[16], v[16];
    ProgressPath(path);
    wsprintfW(sec, L"mission%d", g_mission.slot);
    wsprintfW(v, L"%d", stepOneBased);
    WritePrivateProfileStringW(sec, L"Step", v, path);
    if (done) {
        wsprintfW(v, L"%d", (int)GetPrivateProfileIntW(sec, L"Done", 0, path) + 1);
        WritePrivateProfileStringW(sec, L"Done", v, path);
    }
}
int SavedStep() {
    wchar_t path[MAX_PATH + 40], sec[16];
    ProgressPath(path);
    wsprintfW(sec, L"mission%d", g_mission.slot);
    return (int)GetPrivateProfileIntW(sec, L"Step", 0, path);
}

// A new file: an example of three steps the author can change
void CreateFileFor(const wchar_t* path) {
    static const wchar_t kText[] =
        L"\xFEFF; Квест редактора UltimateFIXDP. Зручніше редагувати в редакторі: F10 -> Редактор місій -> «Відкрити редактор».\r\n"
        L"[Mission]\r\nName=Вишневий пиріг\r\nAuthor=\r\nBanner=Вишневий пиріг\r\nEndText=Дякую за допомогу, агенте.\r\nSteps=2\r\n\r\n"
        L"[Step1]\r\nKind=0\r\nTitle=Поговоріть із персонажем\r\nResident=6\r\nPlaced=0\r\nMotionSet=1\r\n"
        L"Line=Доброго дня, агенте Морган.\r\nQuestion=Хочете вишневого пирога?\r\nYes=Так\r\nNo=Ні\r\n"
        L"AfterYes=Смачного!\r\nAfterNo=Тоді іншим разом.\r\nGiveItem=100\r\nGiveCount=1\r\nNextNo=-1\r\n\r\n"
        L"[Step2]\r\nKind=1\r\nTitle=Поговоріть ще раз\r\nResident=6\r\nPlaced=0\r\nMotionSet=1\r\nLine=Заходьте ще, агенте.\r\nMoney=50\r\n";
    HANDLE f = CreateFileW(path, GENERIC_WRITE, 0, nullptr, CREATE_NEW, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (f == INVALID_HANDLE_VALUE) return;
    DWORD put;
    WriteFile(f, kText, (DWORD)(sizeof(kText) - sizeof(wchar_t)), &put, nullptr);
    CloseHandle(f);
}

// A text of the file as the message language wants it: UTF-8, braces taken out (they would be read as markers), one line
// with the empty line the game's windows have after a single one
bool SetMessage(u32 id, const wchar_t* text, const char* before, const char* after) {
    wchar_t clean[220];
    int n = 0;
    for (const wchar_t* p = text; *p && n < 200; ++p)
        if (*p != L'{' && *p != L'}' && *p >= 0x20) clean[n++] = *p;
    clean[n] = 0;
    char utf8[900];
    int at = lstrlenA(before);
    lstrcpyA(utf8, before);
    at += WideCharToMultiByte(CP_UTF8, 0, clean, n, utf8 + at, 700, nullptr, nullptr);
    utf8[at] = 0;
    lstrcatA(utf8, after);
    return LabSetText(id, utf8);
}

// ---- A talk with the resident himself (Placed = 2) ----
// The game asks one function whether a resident has a side mission for York and which script event begins it. While the running
// step waits for its resident the mod answers for him; everything after that is the game's: the icon over his head and on the
// map, the prompt, the talk's camera, York turning to him. What was answered comes back as a flag the script sets at its end.
struct EventRef {  // the game's description of an event to begin, 18h bytes
    u16 group, script, event, zero;
    u32 rest[3];
    u16 actor, pad;
};
static_assert(sizeof(EventRef) == 0x18, "the game copies 18h bytes");
typedef int(__attribute__((thiscall)) * OfferFn)(void* events, EventRef* out, const u8* npc, int dog, int icon, int more);
OfferFn g_offerWas = nullptr;
bool g_offerIn = false;   // the hook is in
int g_offered = 0;        // times the running step's talk was handed to the game
constexpr u32 kEventPtrVa = 0xBD9E58;  // CEvent; +34h = a script holds the scene
constexpr int kOfferIcon = 122;  // "side mission 122": its "taken" flag (B79h) belongs to nothing, so the icon is always the one of a new mission
                                 // (the game writes the number next to the icon, "No.122"; the sign's text below hides it)
// What the sign over a resident says, a format the game gives the mission's number. The sign asks OfferHook right before it is drawn,
// so the hook leaves here the text for this very resident. Plain letters: it is the game's own printf, as its "Lunch" sign.
char g_sign[12] = "No.%03d";
void SetSign(bool ours) { lstrcpyA(g_sign, ours ? "Quest" : "No.%03d"); }

u8* TheGame();
bool OwnTalk(const MissionStep& s) { return s.kind <= 1 && s.placed == 2; }
bool PutsCharacter(const MissionStep& s) { return (s.kind <= 1 && s.placed != 2) || (s.kind == kMkScene && s.resident); }

int __attribute__((thiscall)) OfferHook(void* events, EventRef* out, const u8* npc, int dog, int icon, int more) {
    if (g_active && g_phase == 1 && g_step < g_mission.stepCount && out && npc && !dog && !g_talkDone) {
        const MissionStep& s = g_mission.steps[g_step];
        if (OwnTalk(s) && *(const volatile u16*)(npc + 0x30) == 2 && *(const volatile u16*)(npc + 0x2E) == (0x7F00 | s.resident) && LabReady()) {
            *out = {0, (u16)kLabDsbNo, (u16)(s.kind == kMkTalk ? kMrEvTalk : kMrEvSay), 0, {0, 0, 0}, (u16)(0x7F00 | s.resident), 0};
            if (icon & 0xFF) SetSign(true);
            if (!(icon & 0xFF) && ++g_offered <= 3) Log("mission: step %d: the talk of resident %d is handed to the game", g_step + 1, s.resident);
            return kOfferIcon;
        }
    }
    if (icon & 0xFF) SetSign(false);
    return g_offerWas(events, out, npc, dog, icon, more);
}

// The flags of the talk's end: 2 = the first answer or said, 1 = the second answer, 0 = not yet
int TakeTalkFlags() {
    u8* game = TheGame();
    if (!game) return 0;
    volatile u8* bits = game + 0x8CDF8 + (kMrFlagYes >> 3);
    static_assert((kMrFlagYes & 7) == 0 && kMrFlagNo == kMrFlagYes + 1, "both in one byte");
    const int was = *bits & 3;
    if (was) *bits = (u8)(*bits & ~3);
    return was & 1 ? 2 : was & 2 ? 1 : 0;
}

// ---- What a quest tells the player, in the game's own letters: a green heading (as its "Start" lines are) and one or two lines
// under it, in the upper middle of the picture, drawn with the game's drawer from York's update as its own prompts are.
constexpr u32 kTellFirst = 0x4427;
struct Tell { wchar_t head[64], text[200]; int seconds; };
Tell g_tells[3];
int g_tellCount = 0;
DWORD g_tellAt = 0;  // when the first of them began to show, 0 = not yet
int g_tellLines = 0;
u32 g_tellCopy = 0;

void QuestText(const wchar_t* headUk, const wchar_t* headEn, const wchar_t* textUk, const wchar_t* textEn, int seconds) {
    const bool en = g_cfg.language == 1;
    if (!LabTextsIn()) return ShowNotice(headUk, headEn, textUk, textEn, seconds);
    if (g_tellCount == 3) g_tellCount = 2;
    Tell& t = g_tells[g_tellCount++];
    lstrcpynW(t.head, en ? headEn : headUk, 60);
    lstrcpynW(t.text, en ? textEn : textUk, 200);
    t.seconds = seconds;
}
bool TellSet() {  // the first of them into the records
    Tell& t = g_tells[0];
    wchar_t line[2][200];
    lstrcpynW(line[0], t.text, 200);
    line[1][0] = 0;
    constexpr int kWide = 56;  // letters a line holds in the middle of the picture
    if (lstrlenW(t.text) > kWide) {
        int cut = lstrlenW(t.text) / 2;  // about the middle, at a space
        for (int d = 0; d <= cut; ++d) {
            if (t.text[cut + d] == L' ') { cut += d; break; }
            if (t.text[cut - d] == L' ') { cut -= d; break; }
        }
        if (cut > 0 && t.text[cut] == L' ') {
            line[0][cut] = 0;
            lstrcpynW(line[1], t.text + cut + 1, 200);
        }
    }
    g_tellLines = line[1][0] ? 2 : line[0][0] ? 1 : 0;
    g_tellCopy = LabTextsCopy();
    return SetMessage(kTellFirst, t.head, "{SET_COLOR color=135, 240, 120}", "{RESET_COLOR}") && (g_tellLines < 1 || SetMessage(kTellFirst + 1, line[0], "", "")) &&
           (g_tellLines < 2 || SetMessage(kTellFirst + 2, line[1], "", ""));
}
void TellDraw() {
    if (!g_tellCount) return;
    u8* msg = *(u8* volatile*)(uintptr_t)0xBDA000;
    if (!msg || !LabTextsIn() || ui::IsOpen() || g_cfg.photoActive || *(volatile u32*)(uintptr_t)kGameplayModeVa != 3 || (*(volatile u32*)(uintptr_t)kEventModeVa & 0x80000000u)) return;
    const DWORD now = GetTickCount();
    if (!g_tellAt || g_tellCopy != LabTextsCopy()) {  // (the game reads its texts anew now and then)
        if (!TellSet()) {
            const Tell t = g_tells[0];
            Log("mission: a line could not be written in the game's letters, shown in a panel");
            ShowNotice(t.head, t.head, t.text, t.text, t.seconds);
            g_tellAt = 1;
        } else if (!g_tellAt) {
            g_tellAt = now ? now : 1u;
        }
    }
    if (now - g_tellAt > (DWORD)g_tells[0].seconds * 1000) {
        for (int i = 1; i < g_tellCount; ++i) g_tells[i - 1] = g_tells[i];
        --g_tellCount;
        g_tellAt = 0;
        return;
    }
    for (int i = 0; i <= g_tellLines; ++i)
        ((int(__attribute__((thiscall)) *)(void*, float, float, int, const float*, u32, int, int, int, float, int))(uintptr_t)0x45C9F0)(
            msg, 640.f, 118.f + 34.f * (float)i, 2, (const float*)(msg + 0x14), kTellFirst + (u32)i, 1, 0, 1, i ? 0.9f : 1.f, -1);
}

// What comes when a step is over, one thing after another and each only once the game is free: the thing York got, on the game's own
// screen for it, then the end of the quest with the game's jingle.
int g_gotItem = 0, g_gotCount = 0;
bool g_endWaits = false;

bool GameFree(const void* player) {
    const u8* events = *(const u8* volatile*)(uintptr_t)kEventPtrVa;
    const u8* msg = *(const u8* volatile*)(uintptr_t)0xBDA000;
    return player && events && *(volatile u32*)(uintptr_t)kGameplayModeVa == 3 && !(*(volatile u32*)(uintptr_t)kEventModeVa & 0x80000000u) && !*(const volatile u32*)(events + 0x34) &&
           !*(volatile u32*)(uintptr_t)0x1470F24 && !LabBusy() && !g_cfg.photoActive && msg && *(volatile const int*)(msg + 0x120A8) < 0;
}
bool AfterStep(const void* player) {  // true while something of it is left
    if (!g_gotItem && !g_endWaits) return false;
    if (!GameFree(player)) return true;
    if (g_gotItem) {
        static const u8 kGot[8] = {0x56, 0x57, 0x6A, 0x01, 0x6A, 0x00, 0x6A, 0x00};
        const u32 state = *(const volatile u32*)((const u8*)player + 0x654);
        const bool ours = *(volatile u8*)(uintptr_t)kSiteStoryGot.va == 0xE9;  // (the co-op's hook)
        if (state != 0x87 && state != 0x88 && state != 0x38 && state != 0x40 && (ours || BytesMatch(kSiteStoryGot.va, kGot, 8))) {
            ((void*(__attribute__((thiscall)) *)(void*, int, int, u8))(uintptr_t)kSiteStoryGot.va)((void*)(uintptr_t)0x1470F28, g_gotItem, g_gotCount, 0);
        } else if (u8* game = *(u8* volatile*)(uintptr_t)kGameManagerPtrVa) {
            *(volatile int*)(game + 8 + 4 * g_gotItem) = g_gotCount;  // the game's queue of "obtained" lines (454590)
        }
        g_gotItem = 0;
        return true;
    }
    g_endWaits = false;
    const Mission& m = g_mission;
    const bool en = g_cfg.language == 1;
    if (SetMessage(kMsMsgBanner, m.name[0] ? m.name : en ? L"Quest" : L"Квест", "{SET_COLOR color=135, 240, 120}", en ? "{NEXT_SEGMENT}                                 --Done{RESET_COLOR}" : u8"{NEXT_SEGMENT}                                 --Виконано{RESET_COLOR}") &&
        SetMessage(kMsMsgLine, m.endText[0] ? m.endText : en ? L"The quest is done." : L"Квест завершено.", "", "{NEXT_SEGMENT}") && LabRunEvent(kMsEvDone) != -1)
        return true;
    QuestText(L"Квест завершено", L"Quest done", m.endText[0] ? m.endText : m.name, m.endText[0] ? m.endText : m.name, 8);
    return false;
}

void Stop(const wchar_t* uk, const wchar_t* en) {
    g_active = false;
    SoundQuestEnd();
    g_talkDone = 0;
    DollTalkDefault();
    RequestDoll(2);
    SetState(uk, en);
}

void Finish() {
    Mission& m = g_mission;
    Stop(L"квест завершено", L"quest done");
    SaveProgress(0, 1);
    g_endWaits = true;
    Log("mission: slot %d done", m.slot);
}

// The time was over and the step leads nowhere
void Fail() {
    Stop(L"не встигли", L"out of time");
    SaveProgress(0, 0);
    QuestText(L"Час вийшов", L"Out of time", L"Квест не виконано. Його можна почати знову в F10.", L"The quest has failed. It can be started again in F10.", 7);
    Log("mission: slot %d failed, the time was over", g_mission.slot);
}

u8* TheGame() { return *(u8* volatile*)(uintptr_t)kGameManagerPtrVa; }

// York fishes (a copy of him does, NetAngler) or plays darts: a character must not be put before him now
bool AtSmallGame(const void* player) { return NetAngler() || (player && *(volatile u8*)((const u8*)player + 0x673)); }

// Looks at the game for the running goal. The new count, or what is there now (a score, a purse, a pocket).
int GoalLook(const MissionStep& s, const void* player) {
    u8* game = TheGame();
    if (s.kind == kMkFish) {
        const u8* a = NetAngler();
        if (!g_catch.Look(a && *(void* volatile*)(a + 0x7E8))) return g_count;
        const int item = *(volatile int*)(a + 0x64C), result = *(volatile int*)(a + 0x648);
        const bool counts = CatchCounts(item, result, s.goalItem);
        Log("mission: a catch: item %d, result %d, wanted %d: %s", item, result, s.goalItem, counts ? "counts" : "does not count");
        return g_count + (counts ? 1 : 0);
    }
    if (s.kind == kMkDarts) {  // the running total of the game that is played (60BCF5 adds to it, 60B997 shows it)
        const u8* darts = *(const u8* volatile*)(uintptr_t)0x1470668;
        if (!darts || !player || !*(volatile u8*)((const u8*)player + 0x673) || IsBadReadPtr(darts, 0x114)) return 0;
        return *(const volatile u16*)(darts + 0xA6);
    }
    if (s.kind == kMkItem) return game && s.goalItem > 0 ? *(volatile int*)(game + 0x98270 + s.goalItem * 4) : 0;
    if (s.kind == kMkMoney) return game ? (int)*(volatile float*)(game + 0x8C5F0) : 0;
    if (s.kind == kMkDrive) return player && *(volatile u32*)((const u8*)player + 0x654) == 0x87 ? 1 : 0;
    if (s.kind == kMkDefeat) {
        const u8* main = *(const u8* volatile*)(uintptr_t)0x138A760;  // the live characters (+114h, 128 of them)
        if (!main || IsBadReadPtr(main + 0x114, 128 * 4)) return g_count;
        int count = g_count;
        g_down.Begin();
        for (int i = 0; i < 128; ++i) {
            const u8* npc = *(const u8* const volatile*)(main + 0x114 + i * 4);
            if (!npc || IsBadReadPtr(npc, 0x670)) continue;
            const u8* what = *(const u8* const*)(*(const u8* const*)npc + 0xA4);  // mov al, KIND; ret
            if (what[0] != 0xB0 || (what[1] != 3 && what[1] != 4)) continue;      // an enemy or a hostile dog
            if (g_down.Look(*(const volatile u32*)(npc + 0x3C), *(const volatile short*)(npc + 0x66E))) ++count;
        }
        g_down.End();
        return count;
    }
    return g_count;
}
int GoalNeed(const MissionStep& s) { return s.kind == kMkDrive || s.goalCount < 1 ? 1 : s.goalCount; }

// The thing or the money the step asked for goes away. A weapon stays: its place in the hands is more than a number.
void GoalTake(const MissionStep& s) {
    u8* game = TheGame();
    if (!s.take || !game) return;
    if (s.kind == kMkItem && s.goalItem > 66) {
        volatile int* have = (volatile int*)(game + 0x98270 + s.goalItem * 4);
        const int was = *have;
        *have = was > GoalNeed(s) ? was - GoalNeed(s) : 0;
        Log("mission: item %d taken, carried %d -> %d", s.goalItem, was, *have);
    } else if (s.kind == kMkMoney) {
        volatile float* have = (volatile float*)(game + 0x8C5F0);
        const float left = *have - (float)GoalNeed(s);
        *have = left > 0.f ? left : 0.f;
        Log("mission: %d dollars taken, %d left", GoalNeed(s), (int)*have);
    }
}

void StepState() {
    const Mission& m = g_mission;
    const MissionStep& s = m.steps[g_step];
    wchar_t st[2][40];
    int a = wsprintfW(st[0], L"крок %d із %d", g_step + 1, m.stepCount), b = wsprintfW(st[1], L"step %d of %d", g_step + 1, m.stepCount);
    if (MissionKindGoal(s.kind) && s.kind != kMkDrive) {
        wsprintfW(st[0] + a, L" · %d/%d", g_count, GoalNeed(s));
        wsprintfW(st[1] + b, L" · %d/%d", g_count, GoalNeed(s));
    }
    SetState(st[0], st[1]);
}

void CompleteStep(bool first);
// The residents the game's scenes give the gestures of the hands (kGestureA, kGestureB); the others nod
bool HasHands(int resident) {
    static const u8 kWho[] = {3, 4, 6, 13, 17};
    for (u8 who : kWho)
        if (who == resident) return true;
    return false;
}
// A step's scene: the lines into the game's texts, the motions looked up, the script written and begun. False = not now.
bool SceneBegin(int index, bool character) {
    const Mission& m = g_mission;
    int motion[kSceneShots] = {}, line = 0;
    static char soundName[kSceneShots][kSoundNameMax + 1];
    const char* sound[kSceneShots] = {};
    for (int i = 0; i < kSceneShots; ++i) {
        const SceneShot& s = m.shots[i];
        if (s.step != index + 1 || line >= kStepShots) continue;
        // the effect goes into the script by the name the game's own table gives its number: nothing of the file but the number
        if (s.sound > 0 && SoundEffectName(s.sound - 1, soundName[i])) sound[i] = soundName[i];
        else if (s.sound > 0) Log("scene: step %d shot %d: the game gave no name for effect %d, the shot is silent", index + 1, line + 1, s.sound - 1);
        if (s.line[0] && !SetMessage((u32)(kSceneMsgFirst + line), s.line, "", "{NEXT_SEGMENT}")) {
            Log("scene: step %d shot %d: the line could not be encoded, shown as dots", index + 1, line + 1);
            SetMessage((u32)(kSceneMsgFirst + line), L"...", "", "{NEXT_SEGMENT}");
        }
        ++line;
        if (s.who && s.motion > 0) motion[i] = SceneMotion(s.who, s.motionSet, s.motion);
    }
    if (character) character = SceneActorReady(kActorQuest);
    static u8 code[0x2000];
    static SceneShot shots[kSceneShots];
    float york[4], sn, cs;
    if (!PlayerPlace(york)) return false;
    const MissionStep& step = m.steps[index];
    const bool turn = character && !step.placed;  // the two turn to each other, so "ahead of York" is where the character stands
    if (turn) {
        const float dx = g_scenePlace[0] - york[0], dz = g_scenePlace[2] - york[2];
        if (dx * dx + dz * dz > 1.f) __asm__("fpatan" : "=t"(york[3]) : "0"(dz), "u"(dx) : "st(1)");
    }
    __asm__("fsincos" : "=t"(cs), "=u"(sn) : "0"(york[3]));
    for (int i = 0; i < kSceneShots; ++i) {
        shots[i] = m.shots[i];
        SceneFromYork(shots[i], york, sn, cs);
    }
    const u32 size = SceneBuild(shots, index + 1, motion, character, SceneIdle(), code, sizeof code, turn, HasHands(step.resident), sound);
    if (!size) {
        Log("scene: step %d has no shots", index + 1);
        CompleteStep(true);
        return true;
    }
    if (!LabSceneSet(code, size) || LabRunEvent(kMsEvScene) == -1) return false;
    Log("scene: step %d: %d shots, %u bytes of script, the character %s", index + 1, line, size, character ? "plays" : "is not there");
    g_sceneTicks = -1;
    return true;
}

// The step begins: what it changes in the world, its character, its objective
// A place for the character beside York, facing him. Where York has just walked there is room; straight ahead of him may stand a desk
// (the first scene seen in the game: the guest stood in the hotel's counter). Whoever stands near already stays where they are.
void InFront(float place[4], int resident) {
    float to[3] = {};
    bool found = false;
    if (DollStands() && g_lastPut.resident == resident) {
        const float dx = g_lastPut.place[0] - place[0], dz = g_lastPut.place[2] - place[2];
        found = dx * dx + dz * dz < 400.f;
        for (int i = 0; i < 3; ++i) to[i] = g_lastPut.place[i];
    }
    const char* how = found ? "where they stood" : "on York's way here";
    if (!found) found = g_trail.Pick(place, to);
    if (found) {
        const float dx = place[0] - to[0], dz = place[2] - to[2];
        float yaw;
        __asm__("fpatan" : "=t"(yaw) : "0"(dz), "u"(dx) : "st(1)");
        for (int i = 0; i < 3; ++i) place[i] = to[i];
        place[3] = yaw;
        Log("mission: resident %d is put %s", resident, how);
        return;
    }
    Log("mission: resident %d is put straight ahead of York (no clear way behind him is known)", resident);
    const float yaw = place[3];
    float sn, cs;
    __asm__("fsincos" : "=t"(cs), "=u"(sn) : "0"(yaw));
    place[0] += sn * 8.f;
    place[2] += cs * 8.f;
    place[3] = yaw + 3.14159265f;
}
void NotePut(int resident, const float place[4]) {
    g_lastPut.resident = resident;
    for (int i = 0; i < 4; ++i) g_lastPut.place[i] = place[i];
}
bool BeginStep(int index) {
    Mission& m = g_mission;
    MissionStep& s = m.steps[index];
    float place[4];
    if (!PlayerPlace(place)) return false;
    if (s.teleport) {
        float to[4] = {(float)s.tx / 1000.f, (float)s.ty / 1000.f, (float)s.tz / 1000.f, (float)s.tyaw / 1000.f};
        CheatYorkTo(to);
        for (int i = 0; i < 4; ++i) place[i] = to[i];
    }
    if (s.setHour >= 0 && s.setHour <= 23) CheatSetHour(s.setHour);
    if (s.weather >= 1 && s.weather <= 3) CheatWeather(s.weather);
    if (s.car >= 1 && s.car <= 16) {
        const float at[4] = {(float)s.carX / 1000.f, (float)s.carY / 1000.f, (float)s.carZ / 1000.f, (float)s.carYaw / 1000.f};
        CheatSpawnCarAt(CarNumberOf(s.car), s.carPlace == 2 ? 3 : s.carPlace == 1 ? 2 : 1, at);
    }
    if (s.kind <= 1) {
        bool ok = SetMessage(kMsMsgLine, s.line, "", "{NEXT_SEGMENT}");
        if (s.kind == 0)
            ok = ok && SetMessage(kMsMsgQuestion, s.question, "", "{NEXT_SEGMENT}") && SetMessage(kMsMsgYes, s.yes[0] ? s.yes : L"Так", "", "") &&
                 SetMessage(kMsMsgNo, s.no[0] ? s.no : L"Ні", "", "") && SetMessage(kMsMsgAfterYes, s.afterYes, "", "{NEXT_SEGMENT}") &&
                 SetMessage(kMsMsgAfterNo, s.afterNo, "", "{NEXT_SEGMENT}");
        if (!ok) {
            Stop(L"текст не закодовано", L"a text failed");
            ShowNotice(L"Квест: текст не закодовано", L"Quest: a text failed", L"Якийсь текст кроку не вдалося закодувати: літера без клітинки у шрифті або задовгий рядок. Деталі в ufx.log.",
                       L"A text of the step could not be encoded: a letter without a cell in the font, or a line too long. See ufx.log.", 8);
            Log("mission: step %d: a text could not be encoded", index + 1);
            return false;
        }
        if (OwnTalk(s) && (!g_offerIn || !LabReady())) {
            Stop(L"не вийшло", L"failed");
            ShowNotice(L"Квест: розмова недоступна", L"Quest: no such talk", L"Ця версія гри не дає моду почати розмову мешканця. Деталі в ufx.log.",
                       L"This version of the game does not let the mod begin a resident's talk. See ufx.log.", 8);
            Log("mission: step %d: a resident's own talk is not possible (hook %d)", index + 1, g_offerIn);
            return false;
        }
        LabSetGiveItem(0, 1);  // the runner gives the reward itself (MissionTalkOver)
        if (OwnTalk(s)) {
            TakeTalkFlags();
            g_offered = 0;
            DollTalkDefault();
            RequestDoll(2);  // the resident walks about himself
        } else if (s.placed) {
            place[0] = (float)s.x / 1000.f;
            place[1] = (float)s.y / 1000.f;
            place[2] = (float)s.z / 1000.f;
            place[3] = (float)s.yaw / 1000.f;
        } else {
            InFront(place, s.resident);
        }
        if (!OwnTalk(s)) NotePut(s.resident, place), DollPutAt(s.resident, place, s.motionSet, s.motion, s.kind == 0 ? kMsEvTalkGift : kMsEvSay);
    } else if (s.kind == kMkScene && s.resident) {
        if (s.placed) for (int i = 0; i < 4; ++i) place[i] = (float)(i == 0 ? s.x : i == 1 ? s.y : i == 2 ? s.z : s.yaw) / 1000.f;
        else InFront(place, s.resident);
        for (int i = 0; i < 4; ++i) g_scenePlace[i] = place[i];
        NotePut(s.resident, place);
        DollPutAt(s.resident, place, 0, 0, 0);  // (0: he is not to be talked to)
    } else {
        DollTalkDefault();
        RequestDoll(2);  // no character in this step
    }
    if (SoundNarrow(s.sound) >= 0) SoundQuestEffect(s.sound);
    if (MusicNarrow(s.music) >= 0) SoundQuestMusic(s.music);
    g_sceneTicks = 0;
    g_talkDone = 0;
    g_phase = 1;
    SaveProgress(index + 1, 0);
    g_count = 0;
    g_catch = {true};  // a catch held up already is not this step's
    g_down.Reset();
    g_clock.Start(MissionKindTimed(s.kind) ? s.limit : 0, GetTickCount());
    StepState();
    if (s.kind == kMkScene) {
        Log("mission: slot %d step %d of %d begins (a scene, resident %d)", m.slot, index + 1, m.stepCount, s.resident);
        return true;
    }
    static const wchar_t* const kDefUk[kMkCount] = {L"Поговоріть із персонажем.", L"Поговоріть із персонажем.", L"Дійдіть до позначеного місця.", L"Дочекайтеся потрібної години.",
                                               L"Наловіть риби.", L"Наберіть очки в дартсі.", L"Здобудьте потрібний предмет.", L"Зберіть гроші.", L"Сядьте за кермо машини.", L"Здолайте ворогів.", L""};
    static const wchar_t* const kDefEn[kMkCount] = {L"Talk to the character.", L"Talk to the character.", L"Reach the place.", L"Wait for the hour.",
                                               L"Catch some fish.", L"Score at darts.", L"Get the item.", L"Get the money.", L"Get behind the wheel of a car.", L"Defeat the enemies.", L""};
    wchar_t head[2][64];
    int a = wsprintfW(head[0], L"Ціль %d / %d", index + 1, m.stepCount), b = wsprintfW(head[1], L"Objective %d / %d", index + 1, m.stepCount);
    if (g_clock.on) {
        wsprintfW(head[0] + a, L" · час: %d с", s.limit);
        wsprintfW(head[1] + b, L" · time: %d s", s.limit);
    }
    const bool own = OwnTalk(s);
    QuestText(head[0], head[1], s.title[0] ? s.title : own ? L"Знайдіть мешканця зі значком над головою й поговоріть із ним." : kDefUk[s.kind],
               s.title[0] ? s.title : own ? L"Find the resident with the icon over his head and talk to him." : kDefEn[s.kind], 7);
    Log("mission: slot %d step %d of %d begins (kind %d, resident %d, teleport %d, hour %d, weather %d, car %d)", m.slot, index + 1, m.stepCount, s.kind,
        s.kind <= 1 ? s.resident : 0, s.teleport, s.setHour, s.weather, s.car);
    return true;
}

// The step is done: its reward (for a talk only with the first answer), then the step it leads to
void CompleteStep(bool first) {
    g_tellCount = 0;  // what was told belongs to the step that is over
    g_tellAt = 0;
    Mission& m = g_mission;
    const MissionStep& s = m.steps[g_step];
    if (first) {
        if (s.giveItem >= 1 && s.giveItem <= 0x16D) {
            const int r = GiveItemNow(s.giveItem, s.giveCount < 1 ? 1 : s.giveCount);
            Log("mission: step %d: item %d x %d given (the game answered %d)", g_step + 1, s.giveItem, s.giveCount, r);
            if (r == -2) ShowNotice(L"Гра не дала предмет", L"The game gave no item", L"Він уже є або для нього немає місця.", L"York has it already or there is no room.", 4);
            else {
                g_gotItem = s.giveItem;
                g_gotCount = s.giveCount < 1 ? 1 : s.giveCount;
                if (r == -3) QuestText(L"Предмет пішов у сховище", L"The item went to the storage", L"При собі для нього немає місця.", L"There is no room for it here.", 4);
            }
        }
        if (s.money > 0) {
            CheatMoney(s.money > 9999 ? 9999 : s.money);
            wchar_t sum[24];
            wsprintfW(sum, L"$%d", s.money > 9999 ? 9999 : s.money);
            QuestText(L"Отримано", L"Received", sum, sum, 3);
        }
    }
    g_clock.on = false;
    int next = first ? s.nextYes : s.nextNo;
    Log("mission: step %d done (%s), next %d", g_step + 1, first ? "first answer / reached" : "second answer / out of time", next);
    if (next < 0 && !first && MissionKindTimed(s.kind)) { Fail(); return; }
    if (next < 0) { Finish(); return; }
    next = next == 0 ? g_step + 1 : next - 1;
    if (next >= m.stepCount) { Finish(); return; }
    g_step = next;
    g_phase = 0;
}

void Run(bool fromStart) {
    Mission& m = g_mission;
    float place[4];
    if (!m.stepCount) {
        SetState(L"немає кроків", L"no steps", L"У файлі квесту немає жодного кроку.", L"The quest's file has no steps.");
        return;
    }
    if (!LabTextsIn()) {
        SetState(L"немає текстів", L"no texts", L"Тексти квестів не додано до повідомлень гри: перезапустіть гру. Якщо не допоможе, пришліть ufx.log.", L"The quest texts are not in the game's messages: restart the game. If that does not help, send ufx.log.");
        Log("mission: the lab texts are not in the game's messages, nothing started");
        return;
    }
    if (*(volatile u32*)(uintptr_t)kGameplayModeVa != 3 || (*(volatile u32*)(uintptr_t)kEventModeVa & 0x80000000u) || !PlayerPlace(place)) {
        SetState(L"не зараз", L"not now", L"Потрібна вільна гра, пішки, не сцена.", L"It needs free play on foot, no scene.");
        return;
    }
    int from = fromStart ? 0 : SavedStep() - 1;
    if (from < 0 || from >= m.stepCount) from = 0;
    g_step = from;
    g_phase = 0;
    g_talkDone = 0;
    g_bannerWait = 0;
    g_tellCount = 0;
    g_tellAt = 0;
    g_gotItem = 0;
    g_endWaits = false;
    g_active = true;
    if (m.banner[0] && from == 0 &&
        SetMessage(kMsMsgBanner, m.banner, "{SET_COLOR color=135, 240, 120}", u8"{NEXT_SEGMENT}                                 --Початок{RESET_COLOR}") &&
        LabRunEvent(kMsEvBanner) != -1)
        g_bannerWait = 30;
    Log("mission: slot %d started at step %d of %d (banner %s)", m.slot, from + 1, m.stepCount, g_bannerWait ? "yes" : "no");
}

// The file's text as UTF-16, whatever it was saved as: UTF-16 with a mark, UTF-8 with or without one. The caller frees it.
wchar_t* ReadFileText(const wchar_t* path, int* chars) {
    *chars = 0;
    HANDLE f = CreateFileW(path, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE, nullptr, OPEN_EXISTING, 0, nullptr);
    if (f == INVALID_HANDLE_VALUE) return nullptr;
    const DWORD size = GetFileSize(f, nullptr);
    u8* raw = size && size < 400000 ? (u8*)VirtualAlloc(nullptr, size + 4, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE) : nullptr;
    DWORD got = 0;
    if (raw) ReadFile(f, raw, size, &got, nullptr);
    CloseHandle(f);
    if (!raw) return nullptr;
    wchar_t* out = (wchar_t*)VirtualAlloc(nullptr, (got + 4) * sizeof(wchar_t), MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
    if (out) {
        if (got >= 2 && raw[0] == 0xFF && raw[1] == 0xFE) {
            *chars = (int)(got - 2) / 2;
            for (int i = 0; i < *chars; ++i) out[i] = (wchar_t)(raw[2 + i * 2] | raw[3 + i * 2] << 8);
        } else {
            const int skip = got >= 3 && raw[0] == 0xEF && raw[1] == 0xBB && raw[2] == 0xBF ? 3 : 0;
            *chars = MultiByteToWideChar(CP_UTF8, 0, (const char*)raw + skip, (int)got - skip, out, (int)got + 2);
        }
        out[*chars] = 0;
    }
    VirtualFree(raw, 0, MEM_RELEASE);
    return out;
}

bool SameText(const wchar_t* a, int n, const wchar_t* b) {
    for (int i = 0; i < n; ++i)
        if (!b[i] || (a[i] | 0x20) != (b[i] | 0x20)) return false;
    return !b[n];
}

int ToInt(const wchar_t* p) {
    bool neg = *p == L'-';
    if (neg) ++p;
    int v = 0;
    for (; *p >= L'0' && *p <= L'9'; ++p) v = v * 10 + (*p - L'0');
    return neg ? -v : v;
}

void ShotField(SceneShot& s, const wchar_t* key, int keyLen, const wchar_t* value) {
    struct Num { const wchar_t* key; int SceneShot::*at; };
    static const Num nums[] = {{L"Step", &SceneShot::step}, {L"X", &SceneShot::x}, {L"Y", &SceneShot::y}, {L"Z", &SceneShot::z}, {L"TX", &SceneShot::tx},
                               {L"TY", &SceneShot::ty}, {L"TZ", &SceneShot::tz}, {L"Fov", &SceneShot::fov}, {L"Move", &SceneShot::move}, {L"Hold", &SceneShot::hold},
                               {L"Relative", &SceneShot::rel}, {L"Who", &SceneShot::who}, {L"MotionSet", &SceneShot::motionSet}, {L"Motion", &SceneShot::motion}};
    for (const Num& n : nums)
        if (SameText(key, keyLen, n.key)) { s.*(n.at) = ToInt(value); return; }
    if (SameText(key, keyLen, L"Line")) lstrcpynW(s.line, value, 160);
    if (SameText(key, keyLen, L"Sound")) s.sound = SoundNarrow(ToInt(value)) + 1;
}

// One key of a step: where its value goes
void StepField(MissionStep& s, const wchar_t* key, int keyLen, const wchar_t* value) {
    struct Num { const wchar_t* key; int MissionStep::*at; };
    struct Txt { const wchar_t* key; wchar_t* at; int cap; };
    static const Num nums[] = {
        {L"Kind", &MissionStep::kind}, {L"Resident", &MissionStep::resident}, {L"Placed", &MissionStep::placed}, {L"X", &MissionStep::x},
        {L"Y", &MissionStep::y}, {L"Z", &MissionStep::z}, {L"Yaw", &MissionStep::yaw}, {L"MotionSet", &MissionStep::motionSet},
        {L"Motion", &MissionStep::motion}, {L"Radius", &MissionStep::radius}, {L"Zone", &MissionStep::zone}, {L"Hour", &MissionStep::hour},
        {L"GoalItem", &MissionStep::goalItem},
        {L"GoalCount", &MissionStep::goalCount}, {L"Take", &MissionStep::take}, {L"Limit", &MissionStep::limit},
        {L"NextYes", &MissionStep::nextYes}, {L"NextNo", &MissionStep::nextNo}, {L"GiveItem", &MissionStep::giveItem},
        {L"GiveCount", &MissionStep::giveCount}, {L"Money", &MissionStep::money}, {L"Car", &MissionStep::car}, {L"SetHour", &MissionStep::setHour},
        {L"Weather", &MissionStep::weather}, {L"Teleport", &MissionStep::teleport}, {L"TX", &MissionStep::tx}, {L"TY", &MissionStep::ty},
        {L"TZ", &MissionStep::tz}, {L"TYaw", &MissionStep::tyaw}, {L"CarPlace", &MissionStep::carPlace}, {L"CarX", &MissionStep::carX},
        {L"CarY", &MissionStep::carY}, {L"CarZ", &MissionStep::carZ}, {L"CarYaw", &MissionStep::carYaw}, {L"Sound", &MissionStep::sound},
        {L"Music", &MissionStep::music}};
    for (const Num& n : nums)
        if (SameText(key, keyLen, n.key)) { s.*(n.at) = ToInt(value); return; }
    const Txt txts[] = {{L"Title", s.title, 96}, {L"Line", s.line, 200}, {L"Question", s.question, 200}, {L"Yes", s.yes, 40}, {L"No", s.no, 40},
                        {L"AfterYes", s.afterYes, 200}, {L"AfterNo", s.afterNo, 200}};
    for (const Txt& t : txts)
        if (SameText(key, keyLen, t.key)) { lstrcpynW(t.at, value, t.cap); return; }
}

}  // namespace

// Whatever the file said, the runner gets values it can use.
void MissionTidy(Mission& m) {
    if (m.stepCount < 0) m.stepCount = 0;
    if (m.stepCount > kMissionSteps) m.stepCount = kMissionSteps;
    for (MissionStep& s : m.steps) {
        if (s.kind < 0 || s.kind >= kMkCount) s.kind = kMkTalk;
        if (s.goalItem < 0 || s.goalItem > 0x16D) s.goalItem = 0;
        if (s.goalCount < 1) s.goalCount = 1;
        if (s.goalCount > 99999) s.goalCount = 99999;
        s.take = s.take ? 1 : 0;
        if (s.limit < 0) s.limit = 0;
        if (s.limit > 3600) s.limit = 3600;
        s.motionSet &= 3;
        if (s.placed < 0 || s.placed > 2) s.placed = 0;
        if (s.resident < 1 || s.resident > 49) s.resident = s.kind == kMkScene ? 0 : 6;
        if (s.kind == kMkScene && s.placed == 2) s.placed = 0;
        if (s.giveItem < 0 || s.giveItem > 0x16D) s.giveItem = 0;
        if (s.giveCount < 1 || s.giveCount > 99) s.giveCount = 1;
        if (s.money < 0 || s.money > 99999) s.money = 0;
        if (s.radius < 2) s.radius = 2;
        if (s.radius > 500) s.radius = 500;
        if (s.hour < 0 || s.hour > 23) s.hour = 0;
        if (s.setHour < -1 || s.setHour > 23) s.setHour = -1;
        if (s.weather < 0 || s.weather > 3) s.weather = 0;
        if (s.car < 0 || s.car > 16) s.car = 0;
        if (s.carPlace < 0 || s.carPlace > 2) s.carPlace = 0;
        if (s.nextYes > kMissionSteps || s.nextYes < -1) s.nextYes = 0;
        if (s.nextNo > kMissionSteps || s.nextNo < -1) s.nextNo = 0;
        s.sound = SoundNarrow(s.sound);
        s.music = MusicNarrow(s.music);
    }
    for (SceneShot& s : m.shots) {
        if (s.step < 0 || s.step > kMissionSteps) s.step = 0;
        if (s.fov < 100 || s.fov > 2500) s.fov = 698;  // 40 degrees
        if (s.move < 0) s.move = 0;
        if (s.move > 600) s.move = 600;
        if (s.hold < 1) s.hold = 1;
        if (s.hold > 600) s.hold = 600;
        if (s.who < 0 || s.who > 2) s.who = 0;
        s.motionSet &= 3;
        if (s.motion < 0 || s.motion > 400) s.motion = 0;
        if (s.sound < 0 || s.sound > kSoundEffects) s.sound = 0;  // (number + 1)
        if (s.x == s.tx && s.y == s.ty && s.z == s.tz) s.tz += 1000;  // a camera has to look somewhere
    }
}

void MissionPath(int slot, wchar_t* out) {
    lstrcpyW(out, g_paths.dataDir);
    lstrcatW(out, L"missions");
    CreateDirectoryW(out, nullptr);
    wsprintfW(out + lstrlenW(out), L"\\mission%d.ini", slot);
}

// Quest files: slot 10 and up, in the order they were found. Data only; nothing in them is run.
namespace {
constexpr int kQuestFiles = 32;
wchar_t g_questFiles[kQuestFiles][MAX_PATH];
int g_questCount = 0;

void AddQuestFiles(const wchar_t* dir) {  // dir ends with a backslash
    wchar_t pattern[MAX_PATH + 16];
    if (lstrlenW(dir) + 12 >= MAX_PATH) return;
    lstrcpyW(pattern, dir);
    lstrcatW(pattern, L"*.dpquest");
    WIN32_FIND_DATAW fd;
    HANDLE h = FindFirstFileW(pattern, &fd);
    if (h == INVALID_HANDLE_VALUE) return;
    do {
        if (fd.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) continue;
        if (g_questCount >= kQuestFiles || lstrlenW(dir) + lstrlenW(fd.cFileName) + 1 >= MAX_PATH) continue;
        lstrcpyW(g_questFiles[g_questCount], dir);
        lstrcatW(g_questFiles[g_questCount], fd.cFileName);
        ++g_questCount;
    } while (FindNextFileW(h, &fd));
    FindClose(h);
}

// A quest file into `m` (already holding the defaults). False: no file, too large, or not a quest this version reads.
bool LoadQuestFile(const wchar_t* path, Mission& m) {
    HANDLE f = CreateFileW(path, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE, nullptr, OPEN_EXISTING, 0, nullptr);
    if (f == INVALID_HANDLE_VALUE) return false;
    const DWORD size = GetFileSize(f, nullptr);
    char* raw = size && size < 400000 ? (char*)VirtualAlloc(nullptr, size + 4, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE) : nullptr;
    DWORD got = 0;
    if (raw) ReadFile(f, raw, size, &got, nullptr);
    CloseHandle(f);
    if (!raw) return false;
    const bool ok = DpquestParse(raw, got, m);
    VirtualFree(raw, 0, MEM_RELEASE);
    return ok;
}
}  // namespace

int MissionSlotLast() { return 9 + g_questCount; }
int MissionFilesRefresh() {
    g_questCount = 0;
    wchar_t dir[MAX_PATH + 16];
    lstrcpyW(dir, g_paths.dataDir);
    lstrcatW(dir, L"quests\\");
    AddQuestFiles(dir);
    static wchar_t mods[16][MAX_PATH];
    const int n = ModRootDirs(mods, 16);
    for (int i = 0; i < n; ++i) {
        if (lstrlenW(mods[i]) + 8 >= MAX_PATH) continue;
        lstrcpyW(dir, mods[i]);
        lstrcatW(dir, L"quests\\");
        AddQuestFiles(dir);
    }
    return MissionSlotLast();
}

void MissionLoad(int slot) {
    if (slot < 1) slot = 1;
    if (slot > MissionSlotLast()) slot = MissionSlotLast();
    Mission& m = g_mission;
    wchar_t path[MAX_PATH + 40];
    MissionPath(slot, path);
    for (u32 i = 0; i < sizeof(Mission); ++i) ((volatile u8*)&m)[i] = 0;  // (no memset in this build)
    m.slot = slot;
    for (MissionStep& s : m.steps) {
        s.resident = 6;
        s.motionSet = 1;
        s.giveCount = 1;
        s.goalCount = 1;
        s.radius = 15;
        s.zone = -1;
        s.setHour = -1;
        s.sound = -1;
        s.music = -1;
    }
    if (slot > 9) {
        m.exists = LoadQuestFile(g_questFiles[slot - 10], m);
        if (!m.exists) {
            Log("mission: the quest file of slot %d could not be read (not a .dpquest of version 1, or broken)", slot);
            m.stepCount = 0;
        }
        MissionTidy(m);
        return;
    }
    int chars = 0, steps = -1;
    bool legacy = false;
    wchar_t* text = ReadFileText(path, &chars);
    m.exists = text != nullptr;
    wchar_t section[32] = L"";
    for (int i = 0; text && i < chars;) {
        int end = i;
        while (end < chars && text[end] != L'\r' && text[end] != L'\n') ++end;
        int a = i, b = end;
        while (a < b && (text[a] == L' ' || text[a] == L'\t' || text[a] == 0xFEFF)) ++a;
        while (b > a && (text[b - 1] == L' ' || text[b - 1] == L'\t')) --b;
        if (a < b && text[a] == L'[' && text[b - 1] == L']') {
            lstrcpynW(section, text + a + 1, b - a - 1 < 31 ? b - a - 1 : 31);
        } else if (a < b && text[a] != L';') {
            int eq = a;
            while (eq < b && text[eq] != L'=') ++eq;
            int ke = eq, vs = eq + 1;
            while (ke > a && (text[ke - 1] == L' ' || text[ke - 1] == L'\t')) --ke;
            while (vs < b && (text[vs] == L' ' || text[vs] == L'\t')) ++vs;
            if (eq < b) {
                wchar_t value[220];
                lstrcpynW(value, text + vs, b - vs + 1 < 220 ? b - vs + 1 : 220);
                if (vs >= b) value[0] = 0;
                const wchar_t* key = text + a;
                const int kl = ke - a, sl = lstrlenW(section);
                if (SameText(section, sl, L"Mission")) {
                    if (SameText(key, kl, L"Name")) lstrcpynW(m.name, value, 64);
                    else if (SameText(key, kl, L"Author")) lstrcpynW(m.author, value, 64);
                    else if (SameText(key, kl, L"Banner")) lstrcpynW(m.banner, value, 96);
                    else if (SameText(key, kl, L"EndText")) lstrcpynW(m.endText, value, 200);
                    else if (SameText(key, kl, L"Steps")) steps = ToInt(value);
                } else if (sl > 4 && SameText(section, 4, L"Step")) {
                    const int n = ToInt(section + 4);
                    if (n >= 1 && n <= kMissionSteps) StepField(m.steps[n - 1], key, kl, value);
                } else if (sl > 4 && SameText(section, 4, L"Shot")) {
                    const int n = ToInt(section + 4);
                    if (n >= 1 && n <= kSceneShots) ShotField(m.shots[n - 1], key, kl, value);
                } else if (SameText(section, sl, L"Actor") || SameText(section, sl, L"Talk")) {  // a file of the first version: one talk
                    legacy = true;
                    StepField(m.steps[0], key, kl, value);
                }
            }
        }
        i = end;
        while (i < chars && (text[i] == L'\r' || text[i] == L'\n')) ++i;
    }
    if (text) VirtualFree(text, 0, MEM_RELEASE);
    if (steps < 0) steps = legacy ? 1 : 0;
    m.stepCount = steps > kMissionSteps ? kMissionSteps : steps;
    MissionTidy(m);
}

// The file in Notepad (made first when the slot is empty)
void MissionOpenFile() {
    wchar_t path[MAX_PATH + 40], cmd[MAX_PATH + 80];
    if (g_mission.slot > 9) return;  // a quest file belongs to its mod; DPQuest Studio edits those
    MissionPath(g_mission.slot, path);
    if (GetFileAttributesW(path) == INVALID_FILE_ATTRIBUTES) {
        CreateFileFor(path);
        MissionLoad(g_mission.slot);
    }
    wsprintfW(cmd, L"notepad.exe \"%s\"", path);
    STARTUPINFOW si = {};
    si.cb = sizeof si;
    PROCESS_INFORMATION pi = {};
    const bool ok = CreateProcessW(nullptr, cmd, nullptr, nullptr, FALSE, 0, nullptr, nullptr, &si, &pi) != 0;
    if (ok) {
        CloseHandle(pi.hThread);
        CloseHandle(pi.hProcess);
    }
    Log("mission: the file of slot %d %s", g_mission.slot, ok ? "was opened in Notepad" : "could not be opened (Notepad did not start)");
}

void MissionRequest(int what, int slot) {
    g_requestSlot = slot;
    g_request = what;
    PhotoThaw(180);  // the game thread does it, and the model loads from disk
}
// A quest's talk begins at once with a shopkeeper too (Polly at the reception, the shops). The game would open the shopkeeper's own
// talk and keep a side mission for the answer "ask for information", where nobody looks for a quest. Its own missions keep that way.
void InstallShopTalk() {
    const SiteDef &s = kSiteQuestShop, &begin = kSiteQuestBegin;
    u8* stub = BytesMatch(s.va, s.bytes, s.len) && BytesMatch(begin.va, begin.bytes, begin.len) ? AllocStub(32) : nullptr;
    bool in = false;
    if (stub) {
        static_assert(kOfferIcon < 128, "a byte in the compare below");
        static const u8 kCompare[7] = {0x83, 0x7C, 0x24, 0x18, (u8)kOfferIcon, 0x0F, 0x84};  // cmp dword [esp+18h], kOfferIcon; je begin
        for (int i = 0; i < 7; ++i) stub[i] = kCompare[i];
        PutRel32(stub + 7, (u32)(uintptr_t)stub + 11, begin.va);
        for (int i = 0; i < s.len; ++i) stub[11 + i] = s.bytes[i];
        stub[11 + s.len] = 0xE9;
        PutRel32(stub + 12 + s.len, (u32)(uintptr_t)stub + 16 + s.len, s.va + s.len);
        in = PatchJump(s.va, s.bytes, s.len, stub);
    }
    Log("mission: a quest's talk with a shopkeeper %s", in ? "begins at once" : "waits for the answer \"ask for information\"");
}

void InstallMissions() {
    const SiteDef& s = kSiteQuestOffer;
    u8* stub = AllocStub(16);
    if (!stub || !BytesMatch(s.va, s.bytes, s.len)) {
        Log("mission: %s at %08X differs from DP.exe 1.01b: quests cannot use the residents themselves", s.name, s.va);
        return;
    }
    for (int i = 0; i < s.len; ++i) stub[i] = s.bytes[i];
    stub[s.len] = 0xE9;
    const u32 rel = s.va + s.len - ((u32)(uintptr_t)stub + s.len + 5);
    for (int i = 0; i < 4; ++i) stub[s.len + 1 + i] = (u8)(rel >> (8 * i));
    g_offerWas = (OfferFn)stub;
    g_offerIn = PatchJump(s.va, s.bytes, s.len, (const void*)OfferHook);
    Log("mission: the residents' side mission question %s", g_offerIn ? "goes through the mod" : "could not be hooked");
    if (!g_offerIn) return;
    InstallShopTalk();
    u8 push[5] = {0x68};
    const u32 text = (u32)(uintptr_t)g_sign;
    for (int i = 0; i < 4; ++i) push[1 + i] = (u8)(text >> (8 * i));
    if (!BytesMatch(kSiteQuestSign.va, kSiteQuestSign.bytes, 5) || !WriteCode(kSiteQuestSign.va, push, 5)) Log("mission: the sign over a quest's resident stays a number");
}
bool MissionActive() { return g_active; }
int MissionStepNow() { return g_active ? g_step + 1 : 0; }
const wchar_t* MissionState() { return g_state[g_cfg.language == 1 ? 1 : 0]; }
void MissionTalkOver(bool firstAnswer) { g_talkDone = firstAnswer ? 2 : 1; }

// Lines of a quest have no voice, and the game moves a mouth by the voice.
void MissionFrame() {
    if (!g_active || g_phase != 1 || g_step >= g_mission.stepCount) return;
    const u8* msg = *(const u8* volatile*)(uintptr_t)0xBDA000;
    if (!msg) return;
    static int shown = -1;
    static DWORD since = 0;
    const int id = *(volatile const int*)(msg + 0x120A8);
    if (id != shown) {
        shown = id;
        since = GetTickCount();
    }
    const MissionStep& s = g_mission.steps[g_step];
    const wchar_t* line = nullptr;
    int who = 0;
    if (s.kind == kMkScene && id >= kSceneMsgFirst && id < kSceneMsgFirst + kStepShots) {
        int k = id - kSceneMsgFirst;
        for (const SceneShot& shot : g_mission.shots)
            if (shot.step == g_step + 1 && !k--) {
                line = shot.line;
                who = SceneSpeaker(line);
                break;
            }
    } else if (s.kind <= 1 && !OwnTalk(s)) {
        line = id == (int)kMsMsgLine ? s.line : id == (int)kMsMsgQuestion ? s.question : id == (int)kMsMsgAfterYes ? s.afterYes : id == (int)kMsMsgAfterNo ? s.afterNo : nullptr;
        who = 2;
    }
    if (line && who) ActorMouth(who, SceneMouth(GetTickCount() - since, lstrlenW(line)));
}

void MissionTick(void* player) {
    float here[4];
    SoundTick(player);
    const u32 doing = player ? *(volatile u32*)((u8*)player + 0x654) : 0;
    if (doing == 0x87 || doing == 0x88) g_trail.Clear();  // a car goes where nobody can stand
    else if (*(volatile u32*)(uintptr_t)kGameplayModeVa == 3 && PlayerPlace(here)) g_trail.Step(here[0], here[1], here[2]);
    const int req = g_request;
    if (req) {
        g_request = 0;
        if (req == 2 || req == 4) {
            MissionLoad(g_requestSlot ? g_requestSlot : g_mission.slot ? g_mission.slot : 1);
            Run(req == 4);
        } else if (req == 3) {
            Stop(L"зупинено", L"stopped");
            Log("mission: slot %d stopped", g_mission.slot);
        }
    }
    TellDraw();
    if (AfterStep(player) || !g_active) return;
    Mission& m = g_mission;
    if (g_bannerWait > 0) {  // the start banner is an event of ours: the first step begins when it has had its time
        --g_bannerWait;
        return;
    }
    if (g_phase == 0) {
        // a step with a character begins in free play only (the doll goes with a scene)
        if (*(volatile u32*)(uintptr_t)kGameplayModeVa != 3 || (*(volatile u32*)(uintptr_t)kEventModeVa & 0x80000000u)) return;
        // behind the wheel (player state 87h, 88h while getting out) a character would be put under the car: the step waits
        const u32 state = player ? *(volatile u32*)((u8*)player + 0x654) : 0;
        if (PutsCharacter(m.steps[g_step]) && (state == 0x87 || state == 0x88)) {
            static int told = -1;
            if (told != g_step) {
                told = g_step;
                Log("mission: step %d waits: York is in a car", g_step + 1);
                QuestText(L"Квест чекає", L"The quest waits", L"Вийдіть з машини: персонаж з'явиться, коли Йорк стоятиме на землі.",
                           L"Get out of the car: the character appears once York stands on the ground.", 5);
            }
            return;
        }
        if ((PutsCharacter(m.steps[g_step]) || m.steps[g_step].teleport) && AtSmallGame(player)) return;  // he puts the rod or the darts away first
        BeginStep(g_step);
        return;
    }
    const MissionStep& s = m.steps[g_step];
    if (s.kind == kMkScene) {
        if (g_sceneTicks < 0) {
            if (!LabBusy()) CompleteStep(true);
            return;
        }
        ++g_sceneTicks;
        const bool stands = s.resident && DollStands();
        if ((s.resident && !stands && g_sceneTicks < 300) || g_sceneTicks < 15 || !GameFree(player)) return;  // the model is read from the disk
        SceneBegin(g_step, stands);
        return;
    }
    if (OwnTalk(s)) {
        // the reward and the next step come when the talk has let York go
        const u8* events = *(const u8* volatile*)(uintptr_t)kEventPtrVa;
        if (!g_talkDone) g_talkDone = TakeTalkFlags();
        if (g_talkDone && events && !*(const volatile u32*)(events + 0x34) && !(*(volatile u32*)(uintptr_t)kEventModeVa & 0x80000000u)) {
            const int done = g_talkDone;
            g_talkDone = 0;
            Log("mission: step %d: the resident's talk is over (%s)", g_step + 1, done == 2 ? "first answer / said" : "second answer");
            CompleteStep(s.kind == kMkLine || done == 2);
        }
        return;
    }
    if (s.kind <= 1) {
        const int done = g_talkDone;
        if (done) {
            g_talkDone = 0;
            CompleteStep(s.kind == 1 || done == 2);
        } else if ((*(volatile u32*)(uintptr_t)kEventModeVa & 0x80000000u) && !DollStands()) {
            g_phase = 0;  // a scene of the game took the character away: the step begins again after it
        }
        return;
    }
    if (g_clock.Over(GetTickCount())) {
        CompleteStep(false);
        if (g_active) QuestText(L"Час вийшов", L"Out of time", L"Крок не виконано вчасно.", L"The step was not done in time.", 4);
        return;
    }
    if (g_clock.Warn(10000) && s.limit > 15) QuestText(L"Лишилося 10 секунд", L"10 seconds left", L"Поспішіть.", L"Hurry up.", 3);
    if (MissionKindGoal(s.kind)) {
        const int now = GoalLook(s, player), need = GoalNeed(s), was = g_count;
        g_count = now;
        if (now >= need) {
            GoalTake(s);
            CompleteStep(true);
        } else if (now != was) {
            StepState();
            if (now > was && (s.kind == kMkFish || s.kind == kMkDefeat || s.kind == kMkItem)) {
                wchar_t head[24];
                wsprintfW(head, L"%d / %d", now, need);
                g_tellCount = 0;  // the newest count at once
                g_tellAt = 0;
                QuestText(head, head, s.kind == kMkFish ? L"Є улов." : s.kind == kMkDefeat ? L"Ворога здолано." : L"Предмет є.",
                           s.kind == kMkFish ? L"A catch." : s.kind == kMkDefeat ? L"An enemy is down." : L"The item is there.", 3);
            }
        }
        return;
    }
    if (s.kind == 2) {
        float p[4];
        if (!PlayerPlace(p)) return;
        const u8* game = *(const u8* volatile*)(uintptr_t)kGameManagerPtrVa;
        if (s.zone >= 0 && game && *(volatile int*)(game + 0x834FE0) != s.zone) return;
        const float dx = p[0] - (float)s.x / 1000.f, dz = p[2] - (float)s.z / 1000.f, r = (float)s.radius * 4.f;  // about 4 units to a metre
        if (dx * dx + dz * dz <= r * r) CompleteStep(true);
        return;
    }
    const u32 timer = *(volatile u32*)(uintptr_t)0xBE1EA0;
    if (timer > 0x10000 && !IsBadReadPtr((void*)(uintptr_t)timer, 0x18) && *(volatile int*)(timer + 0xC) == s.hour) CompleteStep(true);
}

// The editor's drag: the running step's character stands where it was let go, from now on and in the file.
bool MissionPlaceCharacter(const float* pos, float yaw) {
    Mission& mission = g_mission;
    if (!g_active || g_step < 0 || g_step >= mission.stepCount) return false;
    MissionStep& step = mission.steps[g_step];
    if (!PutsCharacter(step)) return false;  // only a talk, a line or a scene has a character
    step.placed = 1;
    step.x = (int)(pos[0] * 1000.f);
    step.y = (int)(pos[1] * 1000.f);
    step.z = (int)(pos[2] * 1000.f);
    step.yaw = (int)(yaw * 1000.f);
    if (mission.slot > 9) return true;  // a quest file is not written to: the place holds for this run
    wchar_t path[MAX_PATH], section[16], value[16];
    MissionPath(mission.slot, path);
    wsprintfW(section, L"Step%d", g_step + 1);
    const struct {
        const wchar_t* key;
        int v;
    } fields[5] = {{L"Placed", 1}, {L"X", step.x}, {L"Y", step.y}, {L"Z", step.z}, {L"Yaw", step.yaw}};
    for (const auto& field : fields) {
        wsprintfW(value, L"%d", field.v);
        if (!WritePrivateProfileStringW(section, field.key, value, path)) {
            Log("mission: the character's place could not be written (error %u)", GetLastError());
            return false;
        }
    }
    Log("mission: step %d: the character now stands at %d %d %d", g_step + 1, (int)pos[0], (int)pos[1], (int)pos[2]);
    return true;
}

}  // namespace ufx
