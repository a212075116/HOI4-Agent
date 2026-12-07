#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <stdarg.h>
#include <string.h>

#include "carrier.h"
#include "SDK_RVA/common/log.h"
#include "SDK_RVA/common/plugin_log.h"
#include "adapter/native_adapter.h"
#include "agent_bridge/frame_host.h"

static HMODULE g_self = NULL;

void Plugin_Log(const char* fmt, ...) {
    va_list arguments;
    va_start(arguments, fmt);
    Log_AppendV(LOADER_LOG_DIR "/mod_loader_" CARRIER_LIBRARY ".log", fmt, arguments);
    va_end(arguments);
}

static DWORD WINAPI PluginThread(LPVOID p)
{
    (void)p;
    Plugin_Log("[plugin] thread start, pid=%lu", (unsigned long)GetCurrentProcessId());
    Plugin_Log("[plugin] hoi4 base=%p", (void*)GetModuleHandleA(NULL));
    NativeAdapter_Initialize();
    Plugin_Log("[adapter] core=%d reason=%s", NativeAdapter_GroupReady(NG_CORE), NativeAdapter_GroupDiagnostic(NG_CORE));
    NativeAdapter_Report("agent.runtime", 1, "OBSERVER_ONLY_LEGACY_DISABLED");
    AgentFrame_Start();
    return 0;
}

BOOL WINAPI DllMain(HINSTANCE h, DWORD reason, LPVOID r)
{
    (void)r;
    if (reason == DLL_PROCESS_ATTACH) {
        HANDLE t;
        DisableThreadLibraryCalls(h);
        g_self = (HMODULE)h;
        t = CreateThread(NULL, 0, PluginThread, NULL, 0, NULL);
        if (t) CloseHandle(t);
    }
    return TRUE;
}
