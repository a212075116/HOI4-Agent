import ctypes
from ctypes import wintypes
import json
from pathlib import Path
import struct


def inspect(pid, host):
    kernel=ctypes.WinDLL("kernel32",use_last_error=True)
    kernel.OpenProcess.argtypes=(wintypes.DWORD,wintypes.BOOL,wintypes.DWORD);kernel.OpenProcess.restype=wintypes.HANDLE
    kernel.CloseHandle.argtypes=(wintypes.HANDLE,)
    kernel.ReadProcessMemory.argtypes=(wintypes.HANDLE,ctypes.c_void_p,ctypes.c_void_p,ctypes.c_size_t,ctypes.POINTER(ctypes.c_size_t))
    kernel.K32EnumProcessModules.argtypes=(wintypes.HANDLE,ctypes.POINTER(wintypes.HMODULE),wintypes.DWORD,ctypes.POINTER(wintypes.DWORD))
    kernel.K32GetModuleFileNameExW.argtypes=(wintypes.HANDLE,wintypes.HMODULE,wintypes.LPWSTR,wintypes.DWORD)
    process=kernel.OpenProcess(0x400|0x10,False,pid)
    if not process:raise OSError("REFERENCE_OPEN_FAILED")
    try:
        modules=(wintypes.HMODULE*1024)();needed=wintypes.DWORD()
        if not kernel.K32EnumProcessModules(process,modules,ctypes.sizeof(modules),ctypes.byref(needed)):raise OSError("MODULES_FAILED")
        paths={}
        for item in modules[:needed.value//ctypes.sizeof(wintypes.HMODULE)]:
            name=ctypes.create_unicode_buffer(32768)
            if kernel.K32GetModuleFileNameExW(process,item,name,len(name)):paths[name.value]=int(item)
        exe=next((path for path in paths if Path(path).resolve()==(host/"hoi4.exe").resolve()),None)
        if not exe:raise ValueError("WRONG_TEST_IMAGE")
        base=paths[exe]
        def read(address,size):
            out=ctypes.create_string_buffer(size);used=ctypes.c_size_t()
            if not kernel.ReadProcessMemory(process,address,out,size,ctypes.byref(used)) or used.value!=size:raise OSError("REFERENCE_READ_FAILED")
            return out.raw
        def q(address):return struct.unpack("<Q",read(address,8))[0]
        sha=__import__("hashlib").sha256((host/"hoi4.exe").read_bytes()).hexdigest()
        if sha!="7dc947be34970da1e1c787bcddbe7f62b610ff258aebf8f06aa8b348f3a031d5":raise ValueError("REFERENCE_UNSUPPORTED_IMAGE")
        profile=host/"hoi4mcpagent/bindings"/(sha+".symbols")
        values=dict(line.split("=",1) for line in profile.read_text(encoding="ascii").splitlines() if line)
        state=q(base+int(values["core.gamestate"],0));primary=struct.unpack("<i",read(state+int(values["field.var64.gamestate_primary"],0),4))[0];fallback=struct.unpack("<i",read(state+int(values["field.var64.gamestate_fallback"],0),4))[0]
        country=primary if primary>0 else fallback
        if not 0<country<100000:raise ValueError("REFERENCE_COUNTRY_RANGE")
        code=read(base+0xbb4f23,32)
        if code[:3]!=bytes.fromhex("488b0d") or code[7:10]!=bytes.fromhex("486303") or code[10:14]!=bytes.fromhex("48c1e005") or code[14:17]!=bytes.fromhex("480381"):raise ValueError("TAG_GETTER_WITNESS_CHANGED")
        referenced=0xbb4f23+7+struct.unpack_from("<i",code,3)[0]
        if referenced!=int(values["core.gamestate"],0):raise ValueError("TAG_GETTER_STATE_MISMATCH")
        offset=struct.unpack_from("<I",code,17)[0];row=read(q(state+offset)+country*32,32);length,capacity=struct.unpack_from("<QQ",row,16)
        if not 0<length<=32 or capacity<length:raise ValueError("TAG_STRING_INVALID")
        tag=(row[:length] if capacity<=15 else read(struct.unpack_from("<Q",row)[0],length)).decode("ascii")
        return {"pid":pid,"image_sha256":sha,"modules":paths,"primary":primary,"fallback":fallback,"country_id":country,"country_tag":tag,
                "date_window":{hex(offset):struct.unpack("<i",read(state+offset,4))[0] for offset in range(0x460,0x48c,4)},
                "tag_witness":{"function_tail_rva":"0xbb4f23","bytes":code.hex(),"table_offset":hex(offset),"scope":"Independent developer-only read, not an Agent memory API"}}
    finally:kernel.CloseHandle(process)
