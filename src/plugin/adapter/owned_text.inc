// Consume exactly one engine-owned string; never free it with the plugin CRT.
bool NativeTextConsume(NativeString& text,std::string& out) {
    bool valid=text.size<=65536 && text.cap>=text.size && text.cap<=1048576;
    if(valid) {out.resize(text.size);if(text.size)valid=Read(NativeString_Data(&text),out.data(),text.size);}
    if(text.cap>15 && text.cap<=1048576) {
        uintptr_t data=(uintptr_t)NativeString_Data(&text);size_t bytes=(size_t)text.cap+1;
        if(bytes>=0x1000) {uintptr_t allocation=0;if(data<8 || !Ptr((void*)(data-8),allocation) ||
            allocation>data-8 || data-allocation-8>0x1f)return false;data=allocation;bytes+=0x27;}
        bool updated=AgentVersionNew(g_sha.c_str());if(!updated&&!AgentVersionOld(g_sha.c_str()))return false;
        DWORD release=updated?A1194(0x222f060):0x21c9b00;if(!TimeCode(release,5))return false;
        ((void (__fastcall*)(void*,size_t))(g_base+release))((void*)data,bytes);
    }
    memset(&text,0,sizeof(text));text.cap=15;
    return valid;
}
