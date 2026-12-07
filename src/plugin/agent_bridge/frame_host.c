#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <string.h>
#include "frame_host.h"
#include "observation.h"
#include "../adapter/native_adapter.h"
#include "../SDK_RVA/console/console_cmd.h"
#include "../SDK_RVA/hook/inline_hook.h"

static DWORD g_thread;
static volatile LONG g_frameThread;
static volatile LONG g_started;
static long long (__fastcall *g_frame)(long long, char);
static __declspec(thread) int g_dispatching;

static void ReleaseString(CmdString* s) {
    void* p;
    if (!s) return;
    if (s->cap > CMD_SSO_MAX) {
        p = s->u.ptr;
        if (p && NativeAdapter_RegistryReady() && NativeAdapter_RegistryRva(NS_GAME_FREE)) {
            ((void (__cdecl*)(void*))((char*)GetModuleHandleW(NULL) + NativeAdapter_RegistryRva(NS_GAME_FREE)))(p);
        }
    }
    s->u.buf[0] = 0;
    s->size = 0;
    s->cap = CMD_SSO_MAX;
}

#include "lifecycle_diagnostic.inc"

static long long __fastcall Frame(long long object, char mode) {
    long long r = g_frame(object, mode);
    DWORD cur = GetCurrentThreadId();
    DWORD expected = (DWORD)InterlockedCompareExchange(&g_frameThread, (LONG)cur, 0);
    if (!expected) expected = cur;
    if (cur != expected || g_dispatching) return r;
    g_dispatching = 1;
    AgentObservation_OnGameFrame(expected, (void*)object);
    LifecycleDiagnostic_OnFrame(expected);
    g_dispatching = 0;
    return r;
}

static BOOL CALLBACK FindWindowThread(HWND w, LPARAM unused) {
    DWORD pid = 0, tid = GetWindowThreadProcessId(w, &pid);
    (void)unused;
    if (pid == GetCurrentProcessId() && !GetWindow(w, GW_OWNER) && IsWindowVisible(w)) {
        g_thread = tid;
        return FALSE;
    }
    return TRUE;
}

static DWORD WINAPI StartScheduler(LPVOID unused) {
    int i;
    void* target;
    (void)unused;
    for (i = 0; i < 1200 && !g_thread; ++i) {
        EnumWindows(FindWindowThread, 0);
        if (!g_thread) Sleep(100);
    }
    target = NativeAdapter_ObservationFrameTarget();
    if (!g_thread || !target || !InlineHook_Init() ||
        !AgentObservation_InstallLoadBoundary() ||
        !InlineHook_InstallInto(target, Frame, (void**)&g_frame)) {
        InterlockedExchange(&g_started, 0);
        NativeAdapter_Report("agent.observation.scheduler", 0, "OBSERVER_SCHEDULER_FAILED");
        return 1;
    }
    NativeAdapter_Report("agent.observation.scheduler", 1, "OBSERVER_ONLY_NO_COMMAND_PIPES");
    return 0;
}

void AgentFrame_Start(void) {
    HANDLE t;
    if (InterlockedCompareExchange(&g_started, 1, 0) != 0) return;
    t = CreateThread(NULL, 0, StartScheduler, NULL, 0, NULL);
    if (t) CloseHandle(t);
    else InterlockedExchange(&g_started, 0);
}
