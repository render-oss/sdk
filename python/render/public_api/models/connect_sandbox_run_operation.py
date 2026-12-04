from enum import StrEnum


class ConnectSandboxRunOperation(StrEnum):
    SESSION = "session"
    STREAM = "stream"
    SYNC = "sync"

    def __str__(self) -> str:
        return str(self.value)
