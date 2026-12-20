"""Build a counted UTF-16 FILE_RENAME_INFO with explicit trailing storage."""
import ctypes as c
import os


def rename_info(target, *, replace):
    path = str(target)
    if not path or '\x00' in path or type(replace) is not bool:
        raise ValueError('Invalid rename request')
    encoded = path.encode('utf-16-le')
    if len(encoded) > 65532:
        raise ValueError('Destination too long')

    class Rename(c.Structure):
        _fields_ = [('flags', c.c_uint32), ('root', c.c_void_p),
                    ('length', c.c_uint32), ('name', c.c_ubyte * (len(encoded) + 2))]

    # Keep a zero WCHAR inside the allocation regardless of ABI padding.
    # The length field counts UTF-16 bytes, excluding the terminator.
    info = Rename(3 if replace else 0, None, len(encoded))
    c.memmove(c.addressof(info) + Rename.name.offset, encoded, len(encoded))
    return info


def move(source, target, mark, *, replace):
    """Caller holds ancestor and writer guards. Rename the checked file handle."""
    if os.name != 'nt' or not target.is_absolute() or not source.is_absolute():
        raise ValueError('Requires absolute Windows paths')
    from ctypes import wintypes as w
    info = rename_info(target, replace=replace)
    api = c.WinDLL('kernel32', use_last_error=True)
    api.CreateFileW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.HANDLE]
    api.CreateFileW.restype = w.HANDLE
    api.GetFileInformationByHandle.argtypes = [w.HANDLE, w.LPVOID]
    api.SetFileInformationByHandle.argtypes = [w.HANDLE, c.c_int, w.LPVOID, w.DWORD]
    api.CloseHandle.argtypes = [w.HANDLE]
    handle = api.CreateFileW(str(source), 0x10080, 5, None, 3, 0x00200000, None)
    if handle == w.HANDLE(-1).value:
        raise c.WinError(c.get_last_error())
    try:
        fields = (w.DWORD * 13)()
        if not api.GetFileInformationByHandle(handle, c.byref(fields)):
            raise c.WinError(c.get_last_error())
        if (fields[0] & 0x410 or fields[10] != 1 or
                (fields[11] << 32 | fields[12]) != mark[1] or source.lstat().st_dev != mark[0]):
            raise FileExistsError('Rename identity changed')
        if not api.SetFileInformationByHandle(handle, 22, c.byref(info), c.sizeof(info)):
            raise c.WinError(c.get_last_error())
    finally:
        api.CloseHandle(handle)
