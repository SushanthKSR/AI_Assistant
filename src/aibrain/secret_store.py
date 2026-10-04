from __future__ import annotations

import ctypes
import platform
import subprocess
from abc import ABC, abstractmethod
from pathlib import Path


class SecretStoreError(RuntimeError):
    pass


class SecretStore(ABC):
    service = "AI Brain"

    @property
    @abstractmethod
    def backend(self) -> str:
        raise NotImplementedError

    @property
    @abstractmethod
    def available(self) -> bool:
        raise NotImplementedError

    @abstractmethod
    def get(self, account: str) -> str:
        raise NotImplementedError

    @abstractmethod
    def set(self, account: str, value: str) -> None:
        raise NotImplementedError

    @abstractmethod
    def delete(self, account: str) -> None:
        raise NotImplementedError


class UnavailableSecretStore(SecretStore):
    @property
    def backend(self) -> str:
        return "unavailable"

    @property
    def available(self) -> bool:
        return False

    def get(self, account: str) -> str:
        return ""

    def set(self, account: str, value: str) -> None:
        raise SecretStoreError("Secure credential storage is unavailable on this system")

    def delete(self, account: str) -> None:
        return None


class MacOSKeychainStore(SecretStore):
    def __init__(self) -> None:
        self._security = "/usr/bin/security"

    @property
    def backend(self) -> str:
        return "macos_keychain"

    @property
    def available(self) -> bool:
        return Path(self._security).is_file()

    def get(self, account: str) -> str:
        result = subprocess.run(
            [self._security, "find-generic-password", "-s", self.service, "-a", account, "-w"],
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )
        return result.stdout.rstrip("\n") if result.returncode == 0 else ""

    def set(self, account: str, value: str) -> None:
        if not value:
            raise ValueError("Cannot store an empty credential")
        result = subprocess.run(
            [
                self._security,
                "add-generic-password",
                "-U",
                "-s",
                self.service,
                "-a",
                account,
                "-w",
                value,
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )
        if result.returncode:
            raise SecretStoreError("macOS Keychain rejected the credential")

    def delete(self, account: str) -> None:
        subprocess.run(
            [self._security, "delete-generic-password", "-s", self.service, "-a", account],
            check=False,
            capture_output=True,
            timeout=10,
        )


class WindowsCredentialStore(SecretStore):
    _CRED_TYPE_GENERIC = 1
    _CRED_PERSIST_LOCAL_MACHINE = 2

    @property
    def backend(self) -> str:
        return "windows_credential_manager"

    @property
    def available(self) -> bool:
        return platform.system() == "Windows"

    @staticmethod
    def _target(account: str) -> str:
        return f"AI Brain/{account}"

    def get(self, account: str) -> str:
        if not self.available:
            return ""
        from ctypes import wintypes

        class Credential(ctypes.Structure):
            _fields_ = [
                ("Flags", wintypes.DWORD),
                ("Type", wintypes.DWORD),
                ("TargetName", wintypes.LPWSTR),
                ("Comment", wintypes.LPWSTR),
                ("LastWritten", wintypes.FILETIME),
                ("CredentialBlobSize", wintypes.DWORD),
                ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
                ("Persist", wintypes.DWORD),
                ("AttributeCount", wintypes.DWORD),
                ("Attributes", ctypes.c_void_p),
                ("TargetAlias", wintypes.LPWSTR),
                ("UserName", wintypes.LPWSTR),
            ]

        pointer = ctypes.POINTER(Credential)()
        advapi = ctypes.WinDLL("Advapi32.dll")
        if not advapi.CredReadW(self._target(account), self._CRED_TYPE_GENERIC, 0, ctypes.byref(pointer)):
            return ""
        try:
            blob = ctypes.string_at(pointer.contents.CredentialBlob, pointer.contents.CredentialBlobSize)
            return blob.decode("utf-16-le")
        finally:
            advapi.CredFree(pointer)

    def set(self, account: str, value: str) -> None:
        if not self.available:
            raise SecretStoreError("Windows Credential Manager is unavailable")
        if not value:
            raise ValueError("Cannot store an empty credential")
        from ctypes import wintypes

        class Credential(ctypes.Structure):
            _fields_ = [
                ("Flags", wintypes.DWORD),
                ("Type", wintypes.DWORD),
                ("TargetName", wintypes.LPWSTR),
                ("Comment", wintypes.LPWSTR),
                ("LastWritten", wintypes.FILETIME),
                ("CredentialBlobSize", wintypes.DWORD),
                ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
                ("Persist", wintypes.DWORD),
                ("AttributeCount", wintypes.DWORD),
                ("Attributes", ctypes.c_void_p),
                ("TargetAlias", wintypes.LPWSTR),
                ("UserName", wintypes.LPWSTR),
            ]

        encoded = value.encode("utf-16-le")
        buffer = (ctypes.c_ubyte * len(encoded)).from_buffer_copy(encoded)
        credential = Credential(
            0,
            self._CRED_TYPE_GENERIC,
            self._target(account),
            "AI Brain API credential",
            wintypes.FILETIME(),
            len(encoded),
            ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)),
            self._CRED_PERSIST_LOCAL_MACHINE,
            0,
            None,
            None,
            account,
        )
        if not ctypes.WinDLL("Advapi32.dll").CredWriteW(ctypes.byref(credential), 0):
            raise SecretStoreError("Windows Credential Manager rejected the credential")

    def delete(self, account: str) -> None:
        if self.available:
            ctypes.WinDLL("Advapi32.dll").CredDeleteW(self._target(account), self._CRED_TYPE_GENERIC, 0)


def system_secret_store() -> SecretStore:
    system = platform.system()
    if system == "Darwin":
        return MacOSKeychainStore()
    if system == "Windows":
        return WindowsCredentialStore()
    return UnavailableSecretStore()
