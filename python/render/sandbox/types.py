"""Public return and event types for the sandbox client."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

from render.sandbox._wait import DEFAULT_INTERVAL_SECONDS

# The plans the API offered when this SDK was released, for editor hints. The
# API can add plans at any time, and create() sends any plan string as is, so a
# newer plan works without an SDK update.
SandboxPlan = Literal[
    "1c-2g", "2c-4g", "4c-8g", "8c-16g", "16c-32g", "32c-64g", "32c-128g"
]


@dataclass
class SandboxFileStat:
    """Metadata for a sandbox path, without following its final symlink.

    mode contains Unix permission and file-type bits. size is in bytes and
    modified_at has whole-second precision. type is file, directory, symlink,
    or other.
    """

    type: str
    size: int
    mode: int
    modified_at: datetime


@dataclass
class EgressRule:
    """A destination a sandbox under an ``allow-list`` network policy may reach.

    Matching on domain is exact: ``foo.local`` does not cover ``api.foo.local``,
    which needs its own rule or ``*.foo.local``. A wildcard is only allowed as
    the leftmost label.
    """

    domain: str
    protocol: str = "https"


@dataclass
class NetworkPolicy:
    """How a sandbox's outbound traffic is handled.

    type is ``allow-all``, ``deny-all``, or ``allow-list``. rules lists the
    destinations an ``allow-list`` policy admits and is empty otherwise.
    """

    type: str
    rules: list[EgressRule] = field(default_factory=list)


@dataclass
class ExposedPort:
    """A sandbox port that is reachable from the internet, and its public URL.

    protocol is ``tcp``.
    """

    protocol: str
    port: int
    url: str


@dataclass
class SharedFilesystemMount:
    """A workspace shared filesystem mounted in a sandbox.

    The first sandbox to use a name creates the filesystem. Later sandboxes in
    the workspace can use the same name to share it. Set mount_path to an
    absolute path in the sandbox, such as ``/data``. Set ``read_only=True`` to
    prevent this sandbox from writing to the filesystem.
    """

    name: str
    mount_path: str
    read_only: bool = False


@dataclass
class Sandbox:
    """A sandbox as returned by create, from_id, and list."""

    id: str
    status: str
    plan: str
    network_policy: NetworkPolicy
    region: str
    timeout_seconds: int
    idle_timeout_seconds: int
    created_at: datetime
    terminated_at: datetime | None = None
    sandbox_group_id: str | None = None
    # A label set at create. Names aren't unique; use id to address the sandbox.
    name: str | None = None
    # The ports reachable from the internet. list does not return them, so a
    # sandbox from list always has an empty list.
    exposed_ports: list[ExposedPort] = field(default_factory=list)
    shared_filesystems: list[SharedFilesystemMount] = field(default_factory=list)


@dataclass
class SandboxWaitOptions:
    """How create(wait=...) and snapshots.create(wait=...) wait for the result.

    timeout_seconds bounds the whole wait, including status checks. None uses
    the default: 60 seconds for a sandbox, 5 minutes for a snapshot.
    interval_seconds is the first delay between checks. It doubles after each
    check, up to 2 seconds or interval_seconds, whichever is longer. A sandbox
    wait keeps it fixed for the first 2 seconds before doubling.
    """

    timeout_seconds: float | None = None
    interval_seconds: float = DEFAULT_INTERVAL_SECONDS


@dataclass
class SandboxList:
    """A page of sandboxes with an optional pagination cursor."""

    sandboxes: list[Sandbox] = field(default_factory=list)
    next_cursor: str | None = None


@dataclass
class SandboxGroup:
    """A sandbox group as returned by list_groups."""

    id: str
    owner_id: str
    name: str
    region: str
    is_default: bool
    concurrency_limit: int
    created_at: datetime
    updated_at: datetime
    environment_id: str | None = None


@dataclass
class SandboxGroupList:
    """A page of sandbox groups with an optional pagination cursor."""

    groups: list[SandboxGroup] = field(default_factory=list)
    next_cursor: str | None = None


@dataclass
class Snapshot:
    """A snapshot of a sandbox, as returned by snapshots.create, from_id, and list.

    expires_at is when the snapshot can no longer be restored. Each restore moves
    it forward. ttl_seconds is how long the snapshot lives after its last use. 0
    means the snapshot never expires. It is None when the API sends none, for a
    snapshot that was created before snapshots had a TTL.
    """

    id: str
    sandbox_group_id: str
    source_sandbox_id: str
    kind: str
    status: str
    plan: str
    requested_at: datetime
    expires_at: datetime
    name: str | None = None
    captured_at: datetime | None = None
    size_bytes: int | None = None
    error: str | None = None
    ttl_seconds: int | None = None


@dataclass
class SnapshotList:
    """A page of snapshots with an optional pagination cursor."""

    snapshots: list[Snapshot] = field(default_factory=list)
    next_cursor: str | None = None


@dataclass
class ImageSource:
    """The OCI image an import converts, as the registry resolved it.

    repository is the registry host and namespace, like ``docker.io/library``,
    image the name within it, like ``python``, and reference the tag or digest
    the image was imported at, like ``3.13``.
    """

    repository: str
    image: str
    reference: str


@dataclass
class Image:
    """A sandbox image, as returned by images.import_, from_id and wait_until_ready.

    status is ``pending``, ``running``, ``succeeded`` or ``failed``. Sandboxes
    can start from the image once it has ``succeeded``.
    """

    id: str
    sandbox_group_id: str
    name: str
    source: ImageSource
    source_digest: str
    status: str
    created_at: datetime
    failure_reason: str | None = None
    finished_at: datetime | None = None


@dataclass
class ImageList:
    """A page of images with an optional pagination cursor."""

    images: list[Image] = field(default_factory=list)
    next_cursor: str | None = None


@dataclass
class RegistryCredentials:
    """Credentials for pulling an image from a private registry.

    The API uses them for that import only and does not store them.
    """

    username: str
    password: str = field(repr=False)


# Deprecated aliases from when images were called builds.
Build = Image
BuildSource = ImageSource
RegistryCredential = RegistryCredentials


@dataclass
class CredentialInjection:
    """How a credential is added to a sandbox request that matches it.

    type is ``header``, ``cookie``, ``query`` or ``basic``. name is the header,
    cookie or query parameter to set; it is required for every type but
    ``basic``, which rejects it. template wraps the secret, like
    ``Bearer ${SECRET}``, with 1 to 5 occurrences of ``${SECRET}``; omit it to
    send the secret as is. ``basic`` expects the secret, after the template,
    in ``username:password`` form.
    """

    type: str
    name: str | None = None
    template: str | None = None


@dataclass
class CredentialVersion:
    """One saved configuration of a credential.

    fingerprint covers the routing, injection and secret value, so two
    versions in the same sandbox group with the same fingerprint are
    equivalent. restored_from_version_id is set when restore created this
    version.
    """

    id: int
    updated_at: datetime
    updated_by: str
    fingerprint: str
    restored_from_version_id: int | None = None


@dataclass
class Credential:
    """A credential that Render adds to matching requests from a group's sandboxes.

    Sandboxes never see the secret value, and the API never returns it.
    domain is the exact hostname the credential applies to. methods and paths
    narrow which requests match; an empty list matches any. In paths, ``*``
    matches one path segment and ``**`` one or more.
    """

    id: str
    domain: str
    enabled: bool
    methods: list[str]
    paths: list[str]
    injection: CredentialInjection
    version: CredentialVersion | None = None


@dataclass
class SandboxExecOutput:
    """A chunk of stdout or stderr from an exec stream."""

    stream: str
    data: str


@dataclass
class SandboxExecExit:
    """The terminal exit event of an exec stream."""

    exit_code: int


SandboxExecEvent = SandboxExecOutput | SandboxExecExit


@dataclass
class SandboxProcessResult:
    """How a process started with spawn ended, and everything it wrote.

    exit_code is -1 when a signal ended the process, and signal then names it,
    such as ``SIGTERM``. It is also -1, with no signal, when the sandbox stopped
    the command before it started. stdout and stderr hold all of the process's
    output, decoded as UTF-8 with invalid bytes replaced.
    """

    exit_code: int
    signal: str | None
    stdout: str
    stderr: str
