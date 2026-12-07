#define WIN32_LEAN_AND_MEAN
#include <windows.h>

#include "gamedate.h"
#include "../common/native_memory.h"

static const int kGregorianMonthDayCounts[12] = { 31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31 };

#define GD_BASE_HOURS 43800000

unsigned char* GameDate_GameState(void)
{
    unsigned char* img = (unsigned char*)GetModuleHandleA(NULL);
    if (img == NULL || RVA_GD_GS_GLOBAL == 0 || !NativeAdapter_GroupReady(NG_GAMEDATE)) return NULL;
    if (!NativeMemory_IsReadable(img + RVA_GD_GS_GLOBAL, sizeof(void*))) return NULL;
    return *(unsigned char**)(img + RVA_GD_GS_GLOBAL);
}

int GameDate_GetRaw(void)
{
    unsigned char* gs = GameDate_GameState();
    if (gs == NULL) return -1;
    if (!NativeMemory_IsReadable(gs + OFF_GD_RAW, 4)) return -1;
    return *(int*)(gs + OFF_GD_RAW);
}

int GameDate_DecodeRaw(int raw, int* year, int* month, int* day, int* hour)
{
    long long off;
    long long days;
    int hr;
    int yr;
    int rem;
    int i;

    off = (long long)raw - GD_BASE_HOURS;
    days = off / 24;
    hr = (int)(off % 24);
    if (hr < 0) { hr += 24; --days; }
    yr = (int)(days / 365);
    rem = (int)(days % 365);
    if (rem < 0) { rem += 365; --yr; }

    if (year != NULL)  *year = yr;
    if (hour != NULL)  *hour = hr;
    for (i = 0; i < 12; ++i) {
        if (rem < kGregorianMonthDayCounts[i]) {
            if (month != NULL) *month = i + 1;
            if (day != NULL)   *day = rem + 1;
            return 1;
        }
        rem -= kGregorianMonthDayCounts[i];
    }
    if (month != NULL) *month = 12;
    if (day != NULL)   *day = 31;
    return 1;
}
