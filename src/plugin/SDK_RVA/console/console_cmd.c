#include "console_cmd.h"
#include "../common/native_memory.h"

int ConsoleCmd_IsReadable(const void* p, size_t n) {
    return NativeMemory_IsReadable(p, n);
}
