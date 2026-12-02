"""Public return types for the shared filesystem client."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass
class SharedFilesystem:
    """A named filesystem shared by workloads in a workspace.

    It lives in one region, and only workloads in that region can mount it.
    """

    id: str
    owner_id: str
    name: str
    region: str
    created_at: datetime
