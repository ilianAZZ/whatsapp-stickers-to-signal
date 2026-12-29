"""Run Python without administrator rights, as a normal user would: normal_user.py ARGUMENTS...

CI runs as administrator, where WebView2 ignores the settings that the script relies on. For test machines only."""
import ctypes as c, subprocess, sys
from ctypes import wintypes as w

advapi, kernel = c.WinDLL("advapi32", use_last_error=True), c.WinDLL("kernel32", use_last_error=True)


class SidAndAttributes(c.Structure):
    _fields_ = [("Sid", c.c_void_p), ("Attributes", w.DWORD)]


class StartupInfo(c.Structure):
    _fields_ = [("cb", w.DWORD), *((n, w.LPWSTR) for n in ("reserved", "desktop", "title")),
                *((n, w.DWORD) for n in ("x", "y", "xsize", "ysize", "xchars", "ychars", "fill", "flags")),
                ("show", w.WORD), ("cb2", w.WORD), ("reserved2", c.c_void_p), ("stdin", w.HANDLE), ("stdout", w.HANDLE), ("stderr", w.HANDLE)]


class ProcessInfo(c.Structure):
    _fields_ = [("process", w.HANDLE), ("thread", w.HANDLE), ("pid", w.DWORD), ("tid", w.DWORD)]


def check(ok):
    if not ok:
        raise c.WinError(c.get_last_error())


for f in (kernel.GetCurrentProcess, kernel.GetStdHandle):
    f.restype = w.HANDLE
token, limited, sid, descriptor, dacl = w.HANDLE(), w.HANDLE(), c.c_void_p(), c.c_void_p(), c.c_void_p()
check(advapi.OpenProcessToken(w.HANDLE(kernel.GetCurrentProcess()), 0xF01FF, c.byref(token)))
check(advapi.CreateRestrictedToken(token, 4, 0, None, 0, None, 0, None, c.byref(limited)))   # 4: LUA_TOKEN
check(advapi.ConvertStringSidToSidW("S-1-16-8192", c.byref(sid)))   # medium integrity
label = SidAndAttributes(sid, 0x20)
check(advapi.SetTokenInformation(limited, 25, c.byref(label), c.sizeof(label) + advapi.GetLengthSid(sid)))
check(advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW("D:(A;;GA;;;SY)(A;;GA;;;WD)", 1, c.byref(descriptor), None))
check(advapi.GetSecurityDescriptorDacl(descriptor, c.byref(w.BOOL()), c.byref(dacl), c.byref(w.BOOL())))
check(advapi.SetTokenInformation(limited, 6, c.byref(dacl), c.sizeof(dacl)))
start, process, code = StartupInfo(), ProcessInfo(), w.DWORD()
start.cb, start.flags = c.sizeof(start), 0x100
start.stdin, start.stdout, start.stderr = (kernel.GetStdHandle(w.DWORD(n)) for n in (-10 & 0xFFFFFFFF, -11 & 0xFFFFFFFF, -12 & 0xFFFFFFFF))
for h in (start.stdout, start.stderr):
    kernel.SetHandleInformation(w.HANDLE(h), 1, 1)
check(advapi.CreateProcessAsUserW(limited, None, c.create_unicode_buffer(subprocess.list2cmdline([sys.executable, *sys.argv[1:]])), None, None, True, 0, None, None,
                                  c.byref(start), c.byref(process)))
kernel.WaitForSingleObject(w.HANDLE(process.process), 0xFFFFFFFF)
kernel.GetExitCodeProcess(w.HANDLE(process.process), c.byref(code))
sys.exit(code.value)
