// The game's own effects and music by their numbers, for quests and for DPQuest Studio's "listen" (docs/technical/13-sound.md).
// Nothing but a number ever comes in: no file, no path, no name. The names go out only, read from the game's tables.
//
// What is called, each read in DP.exe 1.01b (all thiscall on the sound manager CSound, [138A6E0h]):
//   46BB30h (number, flags), ret 8      an effect without a place. The game's own code gives flags 0 nearly everywhere; so does this.
//   46DEB0h (1, piece, fade, start, area, volume), ret 18h   a wish for music, carried out by the manager later. The script command
//                                       Bgm (438AA0h) plays with (1, piece, 0, 0, 0, 1.0): the same here. The piece that is asked for
//                                       or plays already changes nothing, so the wish can be repeated.
//   46EDF0h (), ret                     the game's own "the area's music again" (its scripts' system command calls it): behind the
//                                       wheel the car's, else 46DEB0h(1, the area's piece, 78h, 0, 1, 1.0). It reads York's object.
//   46ADF0h (number, fade, mask), ret 0Ch   stops what is heard of an effect: it walks the voices (71FF00h), takes those whose cue is
//                                       the number's (720C10h) and, with a mask, whose flags meet it, and stops each (7201F0h) over
//                                       "fade" frames. Mask 0 = any voice: the game's own 46094Ah calls it as (number, 0, 0). The
//                                       script command PlaySe stops with mask 400h, which the voices it began carry; the ones begun
//                                       here have flags 0, so the mask here is 0.
// Everything is called on the game's thread, from the player update; another thread only leaves a wish.
#include "../base.h"
#include "../questsound.h"
#include "../sites.h"

namespace ufx {
namespace {

constexpr u32 kSoundPtrVa = 0x138A6E0;
volatile int g_askEffect = 0;  // the Studio's wish: number + 1
volatile int g_askMusic = 0;   // number + 1, or -1 = the area's own again
volatile int g_askStop = 0;    // the Studio's wish: 1 = what it listened to last is to be silent
volatile DWORD g_studioAt = 0; // when the Studio asked for anything last (it asks about once a second while it is open)
int g_heard = 0;               // the effect the Studio listened to last + 1
bool g_heardMusic = false;     // ... and it listened to a piece: the area's own music is owed when the Studio is gone
QuestEffects g_questEffects;   // what the running quest's steps began
constexpr int kStopFade = 6;   // frames
constexpr DWORD kStudioGoneMs = 6000;
int g_questMusic = 0;          // the running quest's piece + 1, 0 = it has none
bool g_musicBack = false;      // the area's music is owed
int g_musicTicks = 0;

u8* TheSound() {
    u8* cs = *(u8* volatile*)(uintptr_t)kSoundPtrVa;
    return cs && !IsBadReadPtr(cs, 0x6620) ? cs : nullptr;
}

// The record of SE_LIST an effect leads to (the first word of its record of SND_SE, 12 bytes each), -1 = none. Two numbers of the
// game's table lead nowhere (-1).
int CueOf(const u8* cs, int number) {
    number = SoundNarrow(number);
    const u8* se = *(const u8* volatile*)(cs + 0x6604);
    if (number < 0 || !se || IsBadReadPtr(se + number * 12, 12)) return -1;
    const int cue = *(const volatile short*)(se + number * 12);
    return cue >= 0 && cue < kSoundCues ? cue : -1;
}

bool MusicNow(int number, bool quiet) {
    const SiteDef& fn = kSiteSoundMusic;
    u8* cs = TheSound();
    number = MusicNarrow(number);
    if (!cs || number < 0 || !BytesMatch(fn.va, fn.bytes, (size_t)fn.len)) {
        if (!quiet) Log("sound: music %d not asked for (%s)", number, !cs ? "the game has no sound yet" : number < 0 ? "no such piece" : "this is not DP.exe 1.01b");
        return false;
    }
    ((void(__attribute__((thiscall)) *)(void*, int, int, int, int, int, float))(uintptr_t)fn.va)(cs, 1, number, 0, 0, 0, 1.f);
    if (!quiet) Log("sound: music %d asked for", number);
    return true;
}

// What is heard of an effect falls silent. The game's thread only.
bool StopNow(int number, const char* why) {
    const SiteDef& fn = kSiteSoundStop;
    u8* cs = TheSound();
    number = SoundNarrow(number);
    const u8* se = cs ? *(const u8* volatile*)(cs + 0x6604) : nullptr;  // the function reads the number's record of SND_SE
    if (number < 0 || !se || IsBadReadPtr(se + number * 12, 12) || !BytesMatch(fn.va, fn.bytes, (size_t)fn.len)) {
        Log("sound: effect %d not stopped (%s)", number, !cs ? "the game has no sound yet" : "no such effect, or this is not DP.exe 1.01b");
        return false;
    }
    ((void(__attribute__((thiscall)) *)(void*, int, int, int))(uintptr_t)fn.va)(cs, number, kStopFade, 0);
    Log("sound: effect %d stopped (%s)", number, why);
    return true;
}

// York must be there: the game's function reads his state.
bool MusicBack() {
    const SiteDef& fn = kSiteSoundAreaMusic;
    u8* cs = TheSound();
    if (!cs || !BytesMatch(fn.va, fn.bytes, (size_t)fn.len)) {
        Log("sound: the area's music not given back (%s)", !cs ? "the game has no sound yet" : "this is not DP.exe 1.01b");
        return false;
    }
    ((void(__attribute__((thiscall)) *)(void*))(uintptr_t)fn.va)(cs);
    Log("sound: the area's music again");
    return true;
}

}  // namespace

// The name of effect 0..1030 as the game's tables give it ("plse000"). Any thread; false = none.
bool SoundEffectName(int number, char* out13) {
    out13[0] = 0;
    const u8* cs = TheSound();
    const int cue = cs ? CueOf(cs, number) : -1;
    const u8* list = cs ? *(const u8* volatile*)(cs + 0x54AC) : nullptr;  // SE_LIST: 16 bytes each, the name first, a kind at +0Dh
    if (cue < 0 || !list || IsBadReadPtr(list + cue * 16, 16)) return false;
    return SoundNameClean((const char*)list + cue * 16, 13, out13);
}

// The name of the piece of music 0..91 ("bgm00").
bool SoundMusicName(int number, char* out13) {
    out13[0] = 0;
    const u8* cs = TheSound();
    number = MusicNarrow(number);
    const u8* bgm = cs ? *(const u8* volatile*)(cs + 0x6608) : nullptr;  // SND_BGM: 4 bytes each, the record of BGM_LIST first
    if (number < 0 || !bgm || IsBadReadPtr(bgm + number * 4, 4)) return false;
    const int at = *(const volatile short*)(bgm + number * 4);
    const u8* list = *(const u8* volatile*)(cs + 0x648C);  // BGM_LIST: 12 bytes each, the name first
    if (at < 0 || at >= kSoundMusic || !list || IsBadReadPtr(list + at * 12, 12)) return false;
    return SoundNameClean((const char*)list + at * 12, 12, out13);
}

// The game's thread only.
bool SoundEffectNow(int number) {
    const SiteDef& fn = kSiteSoundEffect;
    u8* cs = TheSound();
    const int cue = cs ? CueOf(cs, number) : -1;
    // the function goes on to 46AC40h, which reads the cue's record of SE_LIST and the sound loaded for it with no test of its own
    const u8* list = cs ? *(const u8* volatile*)(cs + 0x54AC) : nullptr;
    if (cue < 0 || !list || IsBadReadPtr(list + cue * 16, 16) || !*(volatile u32*)(cs + 0x54B0 + cue * 4) || !BytesMatch(fn.va, fn.bytes, (size_t)fn.len)) {
        Log("sound: effect %d not played (%s)", number, !cs ? "the game has no sound yet" : cue < 0 ? "no such effect" : "its sound is not loaded, or this is not DP.exe 1.01b");
        return false;
    }
    const int voice = ((int(__attribute__((thiscall)) *)(void*, int, int))(uintptr_t)fn.va)(cs, SoundNarrow(number), 0);
    Log("sound: effect %d played (the game answered %d)", number, voice);
    return true;
}

void SoundAsk(int effect) {
    if (SoundNarrow(effect) < 0) return;
    g_askEffect = effect + 1;
    g_studioAt = StampNow();
    PhotoThaw(20);
}
void SoundAskMusic(int music) {
    g_askMusic = MusicNarrow(music) < 0 ? -1 : music + 1;
    g_studioAt = StampNow();
    PhotoThaw(20);
}
// The effect listened to last is to be silent.
void SoundAskStop() {
    g_askEffect = 0;
    g_askStop = 1;
    PhotoThaw(20);
}
// The Studio is there: any request of its counts. When none came for a while, what it listened to is stopped (SoundTick).
void SoundStudioSeen() { g_studioAt = StampNow(); }

// A quest's step names an effect: played now, and remembered until the quest is over.
void SoundQuestEffect(int number) {
    if (SoundEffectNow(number)) g_questEffects.Began(number, GetTickCount());
}

// A quest's step names a piece: it plays from now on, until the quest is over.
void SoundQuestMusic(int number) {
    if (MusicNarrow(number) < 0) return;
    g_questMusic = number + 1;
    g_musicBack = false;
    g_musicTicks = 0;
    MusicNow(number, false);
}
// The quest is done, has failed or was stopped: the area gets its own music back.
void SoundQuestEnd() {
    if (g_questMusic) g_musicBack = true;
    g_questMusic = 0;
    g_questEffects.Over();
}

void SoundTick(void* player) {
    if (g_askStop) {
        g_askStop = 0;
        if (g_heard) StopNow(g_heard - 1, "the Studio asked");
        g_heard = 0;
    }
    if (const int ask = g_askEffect) {
        g_askEffect = 0;
        // one effect at a time: the one listened to before falls silent first, also when it is the same one again
        if (g_heard) StopNow(g_heard - 1, "another one is listened to");
        g_heard = SoundEffectNow(ask - 1) ? ask : 0;
    }
    if (const int ask = g_askMusic) {
        if (ask > 0) g_askMusic = 0, g_heardMusic = MusicNow(ask - 1, false);
        else if (player) g_askMusic = 0, g_heardMusic = false, MusicBack();  // (without York the wish waits for him)
    }
    // The Studio was closed with something still on: an effect that never ends, or a piece instead of the area's own.
    if ((g_heard || g_heardMusic) && g_studioAt && GetTickCount() - g_studioAt > kStudioGoneMs) {
        if (g_heard) StopNow(g_heard - 1, "the Studio is gone");
        g_heard = 0;
        if (g_heardMusic && player && !g_questMusic) g_heardMusic = false, MusicBack();
        else if (g_questMusic) g_heardMusic = false;  // (the quest's own piece comes back below)
    }
    for (int due; (due = g_questEffects.Due(GetTickCount())) >= 0;) StopNow(due, "its quest is over");
    if (g_musicBack && player) {
        g_musicBack = false;
        MusicBack();
    }
    // The game gives an area its own music when York comes into it and after a scene. The quest's piece is asked for again then; a
    // wish for the piece that plays changes nothing. In free play only: a scene of the game keeps its own music.
    if (g_questMusic && player && ++g_musicTicks >= 15) {
        g_musicTicks = 0;
        if (*(volatile u32*)(uintptr_t)kGameplayModeVa == 3 && !(*(volatile u32*)(uintptr_t)kEventModeVa & 0x80000000u)) MusicNow(g_questMusic - 1, true);
    }
}

}  // namespace ufx
