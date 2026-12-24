"""Installation des deux pilotes necessaires, sans outil externe.

- ViGEmBus : installeur signe par Nefarius, fourni avec vgamepad.
- WinUSB   : pilote signe par Microsoft et deja present dans Windows (winusb.inf). On l'affecte a
  l'interface USB de la manette, comme le ferait le Gestionnaire de peripheriques. Aucun
  certificat n'est ajoute au systeme.

L'installation tourne dans un second processus eleve (invite UAC), lance avec ELEVATED_FLAG.
"""
import ctypes as C
import importlib.util
import os
import platform
import subprocess
import sys
import winreg
from ctypes import wintypes as W

import dji_usb

ELEVATED_FLAG = "--installer-pilotes"
# identifiant d'acces de ce programme, inscrit pour l'interface de la manette
INTERFACE_GUID = "{5B0C7C5E-3E0B-4C35-9A53-0E6B7F6B1021}"
USBDEVICE_CLASS = "{88BAE032-5A81-49F0-BC3D-A4FF138216D6}"
WINUSB_ID = "USB\\MS_COMP_WINUSB"
OK, FAILED, REBOOT = 0, 1, 2

H = C.c_void_p
setup, newdev = dji_usb.setup, C.WinDLL("newdev", use_last_error=True)


class DevInfo(C.Structure):
    _fields_ = [("cb", W.DWORD), ("cls", dji_usb.GUID), ("inst", W.DWORD), ("res", C.c_size_t)]


class InstallParams(C.Structure):
    _fields_ = [("cb", W.DWORD), ("flags", W.DWORD), ("flags_ex", W.DWORD), ("hwnd", H),
                ("handler", H), ("context", H), ("queue", H), ("cls_res", C.c_size_t),
                ("res", W.DWORD), ("path", W.WCHAR * 260)]


class DrvInfo(C.Structure):
    _fields_ = [("cb", W.DWORD), ("type", W.DWORD), ("res", C.c_size_t),
                ("desc", W.WCHAR * 256), ("mfg", W.WCHAR * 256), ("provider", W.WCHAR * 256),
                ("date", W.FILETIME), ("version", C.c_ulonglong)]


class DrvDetail(C.Structure):
    _fields_ = [("cb", W.DWORD), ("date", W.FILETIME), ("compat_off", W.DWORD),
                ("compat_len", W.DWORD), ("res", C.c_size_t), ("section", W.WCHAR * 256),
                ("inf", W.WCHAR * 260), ("desc", W.WCHAR * 256), ("hwid", W.WCHAR * 1)]


class ShellInfo(C.Structure):
    _fields_ = [("cb", W.DWORD), ("mask", W.ULONG), ("hwnd", H), ("verb", W.LPCWSTR),
                ("file", W.LPCWSTR), ("params", W.LPCWSTR), ("dir", W.LPCWSTR), ("show", C.c_int),
                ("inst", H), ("idlist", H), ("cls", W.LPCWSTR), ("hkey", H), ("hotkey", W.DWORD),
                ("icon", H), ("process", H)]


setup.SetupDiCreateDeviceInfoList.restype = H
setup.SetupDiCreateDeviceInfoList.argtypes = [H, H]
setup.SetupDiOpenDeviceInfoW.argtypes = [H, W.LPCWSTR, H, W.DWORD, C.POINTER(DevInfo)]
for _f in (setup.SetupDiGetDeviceInstallParamsW, setup.SetupDiSetDeviceInstallParamsW):
    _f.argtypes = [H, C.POINTER(DevInfo), C.POINTER(InstallParams)]
setup.SetupDiBuildDriverInfoList.argtypes = [H, C.POINTER(DevInfo), W.DWORD]
setup.SetupDiEnumDriverInfoW.argtypes = [H, C.POINTER(DevInfo), W.DWORD, W.DWORD,
                                         C.POINTER(DrvInfo)]
setup.SetupDiGetDriverInfoDetailW.argtypes = [H, C.POINTER(DevInfo), C.POINTER(DrvInfo), H,
                                              W.DWORD, C.POINTER(W.DWORD)]
setup.SetupDiSetSelectedDriverW.argtypes = [H, C.POINTER(DevInfo), C.POINTER(DrvInfo)]
setup.SetupDiSetDeviceRegistryPropertyW.argtypes = [H, C.POINTER(DevInfo), W.DWORD, H, W.DWORD]
setup.SetupDiCreateDevRegKeyW.restype = H
setup.SetupDiCreateDevRegKeyW.argtypes = [H, C.POINTER(DevInfo), W.DWORD, W.DWORD, W.DWORD, H,
                                          W.LPCWSTR]
setup.SetupDiOpenDevRegKey.restype = H
setup.SetupDiOpenDevRegKey.argtypes = [H, C.POINTER(DevInfo), W.DWORD, W.DWORD, W.DWORD, W.DWORD]
newdev.DiInstallDevice.argtypes = [H, H, C.POINTER(DevInfo), C.POINTER(DrvInfo), W.DWORD,
                                   C.POINTER(W.BOOL)]


def _check(ok):
    if not ok:
        raise C.WinError(C.get_last_error())


def vigem_installed():
    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                       r"SYSTEM\CurrentControlSet\Services\ViGEmBus"))
        return True
    except OSError:
        return False


def winusb_targets():
    """Identifiants des interfaces de la manette branchees sans WinUSB utilisable."""
    return [i for i, service, guids in dji_usb.instances()
            if service.lower() != "winusb" or not guids]


def missing():
    names = [] if vigem_installed() else ["ViGEmBus (manette virtuelle)"]
    return names + (["WinUSB (lecture de la RC Motion 3)"] if winusb_targets() else [])


def vigem_msi():
    # sans importer vgamepad, qui echoue tant que ViGEmBus est absent
    package = os.path.dirname(importlib.util.find_spec("vgamepad").origin)
    arch = "x64" if platform.machine().endswith("64") else "x86"
    return os.path.join(package, "win", "vigem", "install", arch, f"ViGEmBusSetup_{arch}.msi")


def install_vigem():
    """Renvoie vrai si un redemarrage est demande."""
    msiexec = os.path.join(os.environ["SystemRoot"], "System32", "msiexec.exe")
    code = subprocess.run([msiexec, "/i", vigem_msi(), "/qn", "/norestart"]).returncode
    if code not in (0, 1641, 3010):
        raise OSError(f"l'installeur ViGEmBus a échoué (code {code})")
    return code != 0


class WinUsbInstall:
    """Affecte winusb.inf a une interface USB precise."""

    def __init__(self, instance_id):
        self.devs = setup.SetupDiCreateDeviceInfoList(None, None)
        if self.devs in (None, dji_usb.INVALID):
            raise C.WinError(C.get_last_error())
        self.dev = DevInfo(cb=C.sizeof(DevInfo))
        self.drv = None
        try:
            _check(setup.SetupDiOpenDeviceInfoW(self.devs, instance_id, None, 0,
                                                C.byref(self.dev)))
        except OSError:
            self.close()
            raise

    def close(self):
        setup.SetupDiDestroyDeviceInfoList(self.devs)

    def select(self):
        """Trouve le pilote dans winusb.inf. Ne modifie rien."""
        params = InstallParams(cb=C.sizeof(InstallParams))
        _check(setup.SetupDiGetDeviceInstallParamsW(self.devs, C.byref(self.dev),
                                                    C.byref(params)))
        params.flags |= 0x00010000                 # DI_ENUMSINGLEINF
        params.flags_ex |= 0x00000800              # DI_FLAGSEX_ALLOWEXCLUDEDDRVS
        params.path = os.path.join(os.environ["SystemRoot"], "INF", "winusb.inf")
        _check(setup.SetupDiSetDeviceInstallParamsW(self.devs, C.byref(self.dev),
                                                    C.byref(params)))
        _check(setup.SetupDiBuildDriverInfoList(self.devs, C.byref(self.dev), 1))  # par classe
        i = 0
        while True:
            drv = DrvInfo(cb=C.sizeof(DrvInfo))
            if not setup.SetupDiEnumDriverInfoW(self.devs, C.byref(self.dev), 1, i, C.byref(drv)):
                raise OSError("pilote WinUSB introuvable dans Windows")
            buf = C.create_string_buffer(C.sizeof(DrvDetail) + 4096)
            detail = C.cast(buf, C.POINTER(DrvDetail))
            detail.contents.cb = C.sizeof(DrvDetail)
            if setup.SetupDiGetDriverInfoDetailW(self.devs, C.byref(self.dev), C.byref(drv), buf,
                                                 len(buf), None):
                ids = C.wstring_at(C.addressof(buf) + DrvDetail.hwid.offset)
                if ids.upper() == WINUSB_ID:
                    self.drv = drv
                    return drv
            i += 1

    def set_class(self):
        """Sans pilote (pas de classe) ou avec un autre, WinUSB ne serait pas propose."""
        value = C.create_unicode_buffer(USBDEVICE_CLASS)
        _check(setup.SetupDiSetDeviceRegistryPropertyW(self.devs, C.byref(self.dev), 8, value,
                                                       C.sizeof(value)))

    def write_guid(self):
        args = (self.devs, C.byref(self.dev), 1, 0, 1)  # DICS_FLAG_GLOBAL, DIREG_DEV
        handle = setup.SetupDiOpenDevRegKey(*args, winreg.KEY_READ | winreg.KEY_WRITE)
        if handle in (None, dji_usb.INVALID):
            handle = setup.SetupDiCreateDevRegKeyW(*args, None, None)
        if handle in (None, dji_usb.INVALID):
            raise C.WinError(C.get_last_error())
        try:
            winreg.SetValueEx(handle, "DeviceInterfaceGUIDs", 0, winreg.REG_MULTI_SZ,
                              [INTERFACE_GUID])
        finally:
            winreg.CloseKey(handle)

    def install(self):
        """Renvoie vrai si un redemarrage est demande."""
        self.write_guid()  # avant l'installation : lu au demarrage du peripherique
        _check(setup.SetupDiSetSelectedDriverW(self.devs, C.byref(self.dev), C.byref(self.drv)))
        reboot = W.BOOL()
        _check(newdev.DiInstallDevice(None, self.devs, C.byref(self.dev), C.byref(self.drv), 0,
                                      C.byref(reboot)))
        return bool(reboot.value)


def install_winusb(instance_id):
    job = WinUsbInstall(instance_id)
    try:
        if job.dev.cls.a != int(USBDEVICE_CLASS[1:9], 16):
            job.set_class()
            job.close()
            job = WinUsbInstall(instance_id)  # relit la classe
        job.select()
        return job.install()
    finally:
        job.close()


def install_missing():
    """A executer en administrateur. Renvoie vrai si un redemarrage est demande."""
    reboot = False
    if not vigem_installed():
        reboot |= install_vigem()
    for instance_id in winusb_targets():
        reboot |= install_winusb(instance_id)
    return reboot


def elevated_main():
    """Point d'entree du processus eleve : le code de sortie donne le resultat."""
    try:
        return REBOOT if install_missing() else OK
    except Exception as e:
        C.windll.user32.MessageBoxW(None, f"Installation des pilotes interrompue :\n\n{e}",
                                    "RC Motion 3", 0x10)
        return FAILED


def run_elevated():
    """Demande les droits administrateur, installe ce qui manque et renvoie OK, FAILED ou REBOOT."""
    if getattr(sys, "frozen", False):
        file, params = sys.executable, ELEVATED_FLAG
    else:
        script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ecran.py")
        file, params = sys.executable, f'"{script}" {ELEVATED_FLAG}'
    info = ShellInfo(cb=C.sizeof(ShellInfo), mask=0x40, verb="runas", file=file, params=params)
    shell = C.WinDLL("shell32", use_last_error=True)
    if not shell.ShellExecuteExW(C.byref(info)):
        return FAILED  # invite refusee
    k32 = dji_usb.k32
    k32.WaitForSingleObject.argtypes = [H, W.DWORD]
    k32.GetExitCodeProcess.argtypes = [H, C.POINTER(W.DWORD)]
    k32.WaitForSingleObject(info.process, 0xFFFFFFFF)
    code = W.DWORD(FAILED)
    k32.GetExitCodeProcess(info.process, C.byref(code))
    k32.CloseHandle(info.process)
    return code.value
