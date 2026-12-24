"""Acces WinUSB minimal (ctypes, sans dependance) au DJI RC Motion 3."""
import ctypes as C
import winreg
from ctypes import wintypes as W

VID_PID = "vid_2ca3&pid_1021"
ERROR_SEM_TIMEOUT = 121

k32 = C.WinDLL("kernel32", use_last_error=True)
setup = C.WinDLL("setupapi", use_last_error=True)
wusb = C.WinDLL("winusb", use_last_error=True)
ole = C.WinDLL("ole32")
cfgmgr = C.WinDLL("cfgmgr32")


class GUID(C.Structure):
    _fields_ = [("a", W.DWORD), ("b", W.WORD), ("c", W.WORD), ("d", C.c_ubyte * 8)]


class IfData(C.Structure):
    _fields_ = [("cb", W.DWORD), ("guid", GUID), ("flags", W.DWORD), ("res", C.c_size_t)]


class IfDesc(C.Structure):
    _fields_ = [(n, C.c_ubyte) for n in
                ("len", "type", "num", "alt", "eps", "cls", "sub", "proto", "istr")]


class PipeInfo(C.Structure):
    _fields_ = [("type", C.c_int), ("id", C.c_ubyte), ("maxpkt", W.USHORT),
                ("interval", C.c_ubyte)]


H = C.c_void_p
setup.SetupDiGetClassDevsW.restype = H
setup.SetupDiGetClassDevsW.argtypes = [C.POINTER(GUID), W.LPCWSTR, H, W.DWORD]
setup.SetupDiEnumDeviceInterfaces.argtypes = [H, H, C.POINTER(GUID), W.DWORD, C.POINTER(IfData)]
setup.SetupDiGetDeviceInterfaceDetailW.argtypes = [H, C.POINTER(IfData), H, W.DWORD,
                                                   C.POINTER(W.DWORD), H]
setup.SetupDiDestroyDeviceInfoList.argtypes = [H]
k32.CreateFileW.restype = H
k32.CreateFileW.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD, H, W.DWORD, W.DWORD, H]
k32.CloseHandle.argtypes = [H]
wusb.WinUsb_Initialize.argtypes = [H, C.POINTER(H)]
wusb.WinUsb_Free.argtypes = [H]
wusb.WinUsb_QueryInterfaceSettings.argtypes = [H, C.c_ubyte, C.POINTER(IfDesc)]
wusb.WinUsb_QueryPipe.argtypes = [H, C.c_ubyte, C.c_ubyte, C.POINTER(PipeInfo)]
wusb.WinUsb_SetPipePolicy.argtypes = [H, C.c_ubyte, W.ULONG, W.ULONG, H]
for _f in (wusb.WinUsb_ReadPipe, wusb.WinUsb_WritePipe):
    _f.argtypes = [H, C.c_ubyte, H, W.ULONG, C.POINTER(W.ULONG), H]

INVALID = C.c_void_p(-1).value


class DriverMissing(OSError):
    """La manette est branchee mais Windows n'utilise pas WinUSB pour elle."""


def _subkeys(key):
    i = 0
    while True:
        try:
            yield winreg.EnumKey(key, i)
        except OSError:
            return
        i += 1


def instances():
    """[(identifiant, service, [GUID])] des interfaces de la manette actuellement branchees."""
    found, root = [], r"SYSTEM\CurrentControlSet\Enum\USB"
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, root) as usb:
        for dev in list(_subkeys(usb)):
            if not dev.lower().startswith(VID_PID + "&mi_"):
                continue
            with winreg.OpenKey(usb, dev) as devkey:
                for inst in list(_subkeys(devkey)):
                    node = W.DWORD()
                    if cfgmgr.CM_Locate_DevNodeW(C.byref(node), f"USB\\{dev}\\{inst}", 0):
                        continue  # memorisee par Windows mais debranchee
                    service, guids = "", []
                    with winreg.OpenKey(devkey, inst) as k:
                        try:
                            service = winreg.QueryValueEx(k, "Service")[0]
                        except OSError:
                            pass
                        for name in ("DeviceInterfaceGUIDs", "DeviceInterfaceGUID"):
                            try:
                                with winreg.OpenKey(k, "Device Parameters") as params:
                                    v = winreg.QueryValueEx(params, name)[0]
                                guids += [v] if isinstance(v, str) else v
                            except OSError:
                                pass
                    found.append((f"USB\\{dev}\\{inst}", service, guids))
    return found


def find_paths():
    # le GUID depend de l'installation du pilote (Zadig en genere un au hasard) : lu au registre
    guids = [g for _, _, gs in instances() for g in gs]
    return [p for g in dict.fromkeys(guids) for p in _paths_for(g)]


def _paths_for(interface_guid):
    guid = GUID()
    ole.CLSIDFromString(C.c_wchar_p(interface_guid), C.byref(guid))
    devs = setup.SetupDiGetClassDevsW(C.byref(guid), None, None, 0x12)  # present | interface
    paths, i = [], 0
    try:
        while True:
            data = IfData(cb=C.sizeof(IfData))
            if not setup.SetupDiEnumDeviceInterfaces(devs, None, C.byref(guid), i, C.byref(data)):
                break
            i += 1
            need = W.DWORD()
            setup.SetupDiGetDeviceInterfaceDetailW(devs, C.byref(data), None, 0, C.byref(need), None)
            buf = C.create_string_buffer(need.value)
            C.cast(buf, C.POINTER(W.DWORD))[0] = 8 if C.sizeof(H) == 8 else 6
            if setup.SetupDiGetDeviceInterfaceDetailW(devs, C.byref(data), buf, need, None, None):
                path = C.wstring_at(C.addressof(buf) + 4)
                if VID_PID in path.lower():
                    paths.append(path)
    finally:
        setup.SetupDiDestroyDeviceInfoList(devs)
    return paths


class Device:
    def __init__(self, timeout_ms=200):
        paths = find_paths()
        if not paths:
            present = instances()
            if present and all(s.lower() != "winusb" or not guids for _, s, guids in present):
                raise DriverMissing("pilote WinUSB à installer")
            raise OSError("RC Motion 3 introuvable (branché et allumé ?)")
        self.file = k32.CreateFileW(paths[0], 0xC0000000, 3, None, 3, 0x40000080, None)
        if self.file in (None, INVALID):
            if C.get_last_error() == 5:
                raise OSError("déjà utilisée par un autre programme")
            raise C.WinError(C.get_last_error())
        self.h = H()
        if not wusb.WinUsb_Initialize(self.file, C.byref(self.h)):
            err = C.get_last_error()
            k32.CloseHandle(self.file)
            raise C.WinError(err)
        self.desc = IfDesc()
        wusb.WinUsb_QueryInterfaceSettings(self.h, 0, C.byref(self.desc))
        self.pipes = []
        for n in range(self.desc.eps):
            p = PipeInfo()
            if wusb.WinUsb_QueryPipe(self.h, 0, n, C.byref(p)):
                self.pipes.append(p)
                ms = W.ULONG(timeout_ms)
                wusb.WinUsb_SetPipePolicy(self.h, p.id, 3, 4, C.byref(ms))
        self.ep_in = next(p.id for p in self.pipes if p.id & 0x80)
        self.ep_out = next(p.id for p in self.pipes if not p.id & 0x80)
        self.buf = C.create_string_buffer(16384)

    def read(self):
        """Octets recus, ou b'' si rien avant le delai."""
        n = W.ULONG()
        if not wusb.WinUsb_ReadPipe(self.h, self.ep_in, self.buf, len(self.buf), C.byref(n), None):
            err = C.get_last_error()
            if err == ERROR_SEM_TIMEOUT:
                return b""
            raise C.WinError(err)
        return self.buf.raw[:n.value]

    def write(self, data):
        n = W.ULONG()
        if not wusb.WinUsb_WritePipe(self.h, self.ep_out, data, len(data), C.byref(n), None):
            raise C.WinError(C.get_last_error())
        return n.value

    def close(self):
        wusb.WinUsb_Free(self.h)
        k32.CloseHandle(self.file)
