from enum import StrEnum


class BuildSourceServiceLinkStatus(StrEnum):
    LINKED = "linked"
    LINKED_DEPLOY_NOT_STARTED = "linked_deploy_not_started"
    LINKED_DEPLOY_QUEUED = "linked_deploy_queued"
    NOT_LINKED = "not_linked"

    def __str__(self) -> str:
        return str(self.value)
