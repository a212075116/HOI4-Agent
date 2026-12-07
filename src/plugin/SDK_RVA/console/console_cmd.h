#pragma once

#include <stddef.h>
#include "../common/native_string.h"

#pragma pack(push, 8)

typedef NativeString CmdString;

#define CMD_MAX_ALIAS 3

typedef struct {
    int         entryStateFlag;
    int         reservedField04;
    CmdString   name;
    int         aliasCount;
    int         reservedField2C;
    const char* aliases[CMD_MAX_ALIAS];
    CmdString   description;
    void*       handler;
    void*       reservedField70;
    void*       reservedField78;
    int         argCount;
    int         reservedField84;
    CmdString   args[10];
} CmdEntry;

typedef struct {
    CmdEntry* data;
    int       capacity;
    int       count;
} CmdTable;

typedef struct {
    CmdString* data;
    int        capacity;
    int        count;
} CmdArgs;

typedef struct {
    unsigned char ok;
    unsigned char pad[7];
    CmdString     message;
} CmdResult;

#pragma pack(pop)

#define CMD_SSO_MAX   15
#define CMD_MAX_ARGS  8
#define CMD_MAX_BATCH 16

typedef long long (__fastcall *CmdHandlerFn)(CmdResult* out, CmdArgs* args);

int  ConsoleCmd_IsReadable(const void* p, size_t n);
