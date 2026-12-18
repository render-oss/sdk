from enum import StrEnum


class SandboxPlan(StrEnum):
    PRO = "pro"
    STANDARD = "standard"
    STARTER = "starter"
    VALUE_3 = "1c-2g"
    VALUE_4 = "2c-4g"
    VALUE_5 = "4c-8g"
    VALUE_6 = "8c-16g"
    VALUE_7 = "16c-32g"
    VALUE_8 = "32c-64g"
    VALUE_9 = "32c-128g"

    def __str__(self) -> str:
        return str(self.value)
