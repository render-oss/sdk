from enum import StrEnum


class FlowRunStepType(StrEnum):
    DETACHED = "detached"
    INLINE = "inline"
    SIGNAL = "signal"
    SLEEP = "sleep"

    def __str__(self) -> str:
        return str(self.value)
