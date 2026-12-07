#pragma once
#include "../../adapter/native_adapter.h"

#define RVA_GD_GS_GLOBAL NativeAdapter_Symbol(NSY_GAMESTATE)
#define OFF_GD_RAW       NativeAdapter_Field(NFL_GD_RAW)

unsigned char* GameDate_GameState(void);
int GameDate_GetRaw(void);
int GameDate_DecodeRaw(int raw, int* year, int* month, int* day, int* hour);
