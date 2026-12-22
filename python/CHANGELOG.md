# Changelog

## [1.17.0] - 2026-12-21

### Added

- (Sandboxes) `sandboxes.spawn()`, async and sync, starts a command with stdin support and returns a process handle with `send_stdin()`, `close_stdin()`, `kill()` and `wait()`, plus stdout and stderr callbacks. Closing the handle kills the command; a dropped connection leaves it running.
- (Sandboxes) `sandboxes.stat()`, `listdir()`, `rename()` and `rm()`, async and sync, inspect, list, move and remove sandbox paths through exec. These helpers require the corresponding GNU utilities in the sandbox image. `stat()` does not follow the final symlink, `listdir()` includes hidden entries, and `rename()` uses an exact destination path. Removing directories requires `recursive=True`.
- (Shared filesystems) Alpha: `shared_filesystems.delete()`, async and sync, deletes a shared filesystem and its data. It raises `SharedFilesystemInUseError` while a sandbox still mounts it, or `SharedFilesystemNotFoundError` if it does not exist. Runtime snapshots that mounted a deleted filesystem can no longer be restored. This API is subject to change.
- (Shared filesystems) `SharedFilesystemMount` accepts `read_only=True` to prevent writes from that sandbox, and preserves the access mode when reading sandbox mounts. Existing mounts remain writable by default.
- (Workflows) `await ctx.invoke(flow, *args)` starts a registered flow as a child flow run and returns its result, or raises `StepError` if it fails or is canceled. The flow context's metadata adds `root_flow_run_id` and `parent_flow_run_id`.
- (Workflows) Durable flows read zstd-compressed step payloads.
- (REST API) Workflow schedules: `create_schedule`, `list_schedules`, `get_schedule`, `update_schedule` and `delete_schedule` in `render.public_api.api.workflow_schedules`.
- (REST API) `create_hosted_repo_upload_url` creates a source upload URL. `delete_shared_filesystem` deletes a shared filesystem.
- (REST API) `SandboxPlan` includes `16c-32g`, `32c-64g` and `32c-128g`. `ErrorCode` includes `logical_replication_operation_in_progress`, `logical_replication_unavailable`, `maintenance_in_progress`, `replication_slot_limit_reached` and `shared_filesystem_in_use`.

### Changed

- **Breaking:** (Workflows) Flow code can only await ctx calls and `asyncio.sleep(0)`. Awaiting a timer, thread, executor, async socket or subprocess fails the run, even if the flow catches the error. Use `ctx.sleep` for durable timers and `ctx.step` for I/O. Code that drives a flow on its own event loop must use the workflow runtime instead. Flows still allow one ctx call at a time.
- (Workflows) Inline durable step inputs and outputs of 1 KiB or more are compressed with zstd. Smaller payloads remain JSON. Replaying compressed history requires this SDK release or later. Python 3.14 builds must include zstd support; older supported Python versions use the backport.
- (REST API) Doc comments clarify the plan requirements for environment protection, network isolation and IP allow lists, that build-source service links exclude PR previews, and the HTTPS apt sources needed for custom sandbox images under an allow-list network policy. This is a documentation change.

### Fixed

- (REST API) `get_task_runs_completed` and `get_task_runs_queued` parse 404 error responses.

## [1.16.0] - 2026-12-15

### Added

- (Workflows) `await ctx.wait_for_signal(channel_name)` waits for a signal sent to the workflow run and returns its payload, or `None` for a signal with no payload. Send one with `render workflows signals send <flowRunId> <channelName>` or `POST /flow-runs/{flowRunId}/signals/{channelName}`. Each wait on a channel gets the first signal sent on it, even one sent before the wait. A channel name that isn't 1 to 128 letters, digits, spaces, `.`, `_` or `-` raises `ValueError`.
- (REST API) `ServerError` has `status_code`, as `ClientError` has.
- (REST API) `trigger_build_source_build` accepts `commit_id` to build a specific commit.
- (REST API) `BuildWithDeploys` has `queued_services`. `ServiceInstance` has `status` and `ready`.

### Changed

- **Breaking:** (REST API) The generated client follows the REST API's breaking changes. `list_env_groups` returns `EnvGroupWithCursor` items, `get_bandwidth_sources` returns a list of `TimeSeries`, and the `GetBandwidthSourcesResponse200*`, `AddHeadersResponse201` and `PatchRouteResponse200` models are removed. Several calls return a different success status.
- (REST API) An API error whose body isn't JSON, such as a 429 or 503 from an edge proxy, raises `RateLimitError`, `ClientError` or `ServerError` with `status_code`, `request_id` and `retry_after`, as a JSON error does, and its text is the message. Before, it raised a plain `RenderError`.

### Fixed

- (REST API) `FlowRunStepType` accepts `signal`, `ServiceEventType` accepts `edge_cache_disabled`, `edge_cache_enabled` and `edge_cache_purged`, `PostgresVersion` accepts `19`, and `ErrorCode` accepts `default_sandbox_group_not_allowed_in_environment`. Responses with these values parse instead of raising `ValueError`.

## [1.15.0] - 2026-12-14

### Added

- (Sandboxes) `ClientError` and `ServerError` have `request_id`, `retry_after` and `rate_limit`, read from the response's `render-request-id` (or `Rndr-ID`), `Retry-After` and `RateLimit-*` headers. Each is `None` when the response didn't carry it. `RateLimit` is in `render.client.errors`.
- (REST API) `link_services_to_build_source` links services to a build source.
- (REST API) Postgres metrics: `get_postgres_database_size`, `get_postgres_load`, `get_postgres_replication_slot_active`, `get_postgres_replication_slot_lag`, `get_postgres_replication_slot_retained_wal`, `get_postgres_transaction_id_exhaustion` and `get_postgres_transaction_id_exhaustion_limit`.
- (REST API) `Postgres` and `PostgresDetail` have `minor_version` and `password_encryption`. `PostgresPATCHInput` accepts `password_encryption`.
- (REST API) `list_task_runs` accepts `environment`, `project` and `region`.

### Changed

- (Sandboxes) The first `exec()` after `sandboxes.create()` is faster. While the sandbox starts, the client opens a connection to the sandbox's host, and `exec()` reuses it.
- (Shared filesystems) A sandbox can mount several shared filesystems. Pass more than one mount to `sandboxes.create()`. Before, the docs said a sandbox could mount at most one. This is a documentation change.

### Fixed

- (REST API) `EventType` accepts `workflow_version_ended`, so `retrieve_event`, `list_webhook_events` and the webhook calls parse that event type instead of raising `ValueError`.

## [1.14.0] - 2026-12-08

### Added

- (Workflows) `await ctx.sleep(duration)` pauses a flow for 5 seconds to 30 days. It takes a `timedelta` or a string with a whole number and one unit (`ms`, `s`, `m`, `h` or `d`), such as `"90m"`. A string in another form, or a duration outside that range, raises `ValueError`. While the sleep runs, the attempt can suspend, and the flow resumes in a new attempt that replays it from the top.
- (Workflows) `await ctx.invoke(task, *args)` runs a registered task as its own task run and returns its result. The task starts when `invoke` is called, so await the result before the next `ctx` call. It raises `StepError` if the task fails for good. Keyword inputs aren't supported.
- (Workflows) `ctx.step()` accepts an `async def` function. Async steps in one attempt share an event loop, so a loop-bound client can be reused across them.
- (Workflows) `FlowSuspended`, which `ctx` calls raise when the attempt suspends. It is a `BaseException`, so `except Exception` doesn't catch it. Let it propagate.
- (REST API) `stop_sandbox_execution` stops a sandbox execution. `connect_sandbox_run` accepts `ConnectSandboxRunOperation.SESSION`.

### Changed

- **Breaking:** (Workflows) Flows must be `async def` and await every `ctx` call, for example `await ctx.step(...)`. `@app.flow` raises `ValueError` for a sync flow, with a message that says how to migrate. Before, flows had to be sync.
- (Workflows) A flow runs one `ctx` call at a time. A `ctx` call made while another is open, such as from `asyncio.gather`, `asyncio.TaskGroup` or `create_task`, fails the run.
- (Workflows) Flows drop the payloads of replayed steps as replay moves past them, so long flows with large step payloads use less memory.

### Fixed

- (Workflows) A task that returns a one-item list, such as `["only"]`, now reads back as that list from a subtask call or `ctx.invoke`, not as the bare item. A Python task's list result now shows as `[[1, 2]]` in the run's `results`, as a TypeScript task's already does.
- (REST API) `ExecutionOperation` accepts `session`, so `retrieve_sandbox_execution` and `list_sandbox_executions` parse a session execution instead of raising `ValueError`.
- (REST API) `AuditLogEvent` accepts `CreateSandboxCredentialEvent`, `UpdateSandboxCredentialEvent`, `DeleteSandboxCredentialEvent` and `RestoreSandboxCredentialEvent`, so `list_owner_audit_logs` and `list_organization_audit_logs` parse those events instead of raising `ValueError`.

## [1.13.0] - 2026-12-03

### Added

- (Shared filesystems) Alpha: `shared_filesystems.create()` creates a shared filesystem by name. If the workspace already has one with that name, it returns that shared filesystem rather than creating a new one. This API is in alpha and can change in a minor release.
- (Shared filesystems) Alpha: `shared_filesystems.list()` lists the workspace's shared filesystems. This API is in alpha and can change in a minor release.
- (Shared filesystems) Alpha: `sandboxes.create()` accepts `shared_filesystems`, a list of `SharedFilesystemMount`, to mount in a new sandbox. `Sandbox.shared_filesystems` lists the mounted filesystems. Import `SharedFilesystemMount` from `render.sandbox`. Currently, a sandbox can mount at most one shared filesystem. This API is in alpha and can change in a minor release.
- (REST API) `create_shared_filesystem` creates a shared filesystem.
- (REST API) `WorkflowVersion.commit_id` is the Git commit that a workflow version was built from. It is unset for image-backed versions.

### Changed

- (Sandboxes) Sandbox operations reuse open connections, so calls after the first skip the TLS handshake.
- (Sandboxes) Waits for a sandbox check every 0.1 seconds for the first 2 seconds, then back off. The default `SandboxWaitOptions.interval_seconds` is now 0.1 instead of 0.25.
- (REST API) `create_workflow_version` returns the new `WorkflowVersion`. Before, it returned `None`.

### Fixed

- (Workflows) `@app.task` and `@app.flow` raise `ValueError` asking for `name=` when the function has no `__name__`, such as a `functools.partial`. Before, they raised `AttributeError`.

## [1.12.0] - 2026-11-30

### Added

- (Sandboxes) Private alpha: `sandboxes.ports.expose()` makes a sandbox port reachable at a public URL and returns an `ExposedPort`, on the async and sync clients. A sandbox can expose up to 10 ports; past that it raises `PortLimitExceededError`, with `limit` and `usage`. This API is in private alpha and can change in a minor release.
- (Sandboxes) Private alpha: `sandboxes.ports.hide()` removes a port's public URL and closes its open connections. Hiding a port that isn't exposed succeeds.
- (Sandboxes) Private alpha: `sandboxes.ports.list()` returns a sandbox's exposed ports and their URLs. `sandboxes.ports.get()` returns one.
- (Sandboxes) Private alpha: `sandboxes.create()` accepts `expose_ports` to expose ports when the sandbox starts. `Sandbox.exposed_ports` lists them with their URLs. It is always empty on the sandboxes from `sandboxes.list()`.

## [1.11.0] - 2026-11-24

### Added

- (Sandboxes) `suspend()` starts suspending a running sandbox, on the async and sync clients. It returns once the suspension starts, and also when the sandbox is already `suspending` or `suspended`. It does not wait for `suspended`; retrieve the sandbox with `from_id()` until it is. A sandbox that is not running raises `ClientError` with code `sandbox_not_running`.
- (REST API) Alpha: `expose_sandbox_port`, `list_sandbox_ports`, `retrieve_sandbox_port`, and `hide_sandbox_port` manage the ports that a sandbox exposes.
- (REST API) The logs and metrics functions accept `environment`, `project`, and `region` filters. On `list_logs`, `subscribe_logs`, and `list_logs_values`, `resource` is now optional.
- (REST API) `trigger_build_source_build` accepts `deploy`, a `BuildDeployInput`. Use its `service_scope` and `service_ids` to deploy only some of the services linked to the build source.

### Changed

- **Breaking:** (REST API) `trigger_build_source_build` returns a `BuildWithDeploys` instead of a `Build`. It has the fields of `Build`, plus `deploys` and `skipped_services`. Code that checks `isinstance(result, Build)` must check `BuildWithDeploys`.

## [1.10.0] - 2026-11-19

### Added

- (Sandboxes) `create_group()` accepts `environment_id`, the ID of an environment to create the group in. Without it, the group isn't in a project. Creating a group in a protected environment requires the Admin role in the workspace.
- (Sandboxes) `set_group_environment()` puts a sandbox group in a project environment or moves it to another one. Pass `environment_id=None` to take the group out of its environment.

### Deprecated

- (Sandboxes) `render.experimental.sandbox`. Import from `render.sandbox`. The old path still works.

### Fixed

- (Sandboxes) `sandboxes.create(wait=True)` terminates the new sandbox if the call is canceled while it waits for the sandbox to become ready. Before, the sandbox kept running and its ID was lost.
- (Workflows) A durable step that loses its completion write uses the recorded outcome. An interrupted step that resumes after it used all its retries records a final failure.

## [1.9.0] - 2026-11-16

### Added

- (Sandboxes) `images.list()` lists the images of a sandbox group, newest first. It accepts `name`, `status`, `cursor`, and `limit`, and returns an `ImageList` with `images` and `next_cursor`.
- (Sandboxes) `images.delete()` deletes an image. It raises `ImageInUseError` while sandboxes or snapshots still use the image. The error message names them.
- (Sandboxes) `SandboxEndedError`, raised by `exec()`, `copy_to()`, and `copy_from()` for a sandbox that was terminated or errored. The message says when the sandbox ended, and `sandbox_status` is `terminated` or `errored`. It is a `ClientError`.
- (Sandboxes) `snapshots.create()` accepts `ttl_seconds`, the number of seconds the snapshot lives after its last use. Use `0` to keep the snapshot until you delete it. Omit it for Render's default snapshot lifetime. `Snapshot.ttl_seconds` is the TTL of a snapshot. It is `None` for a snapshot that was created before snapshots had a TTL.
- (Sandboxes) Alpha: brokered credentials on `sandboxes.credentials`, with `create()`, `from_id()`, `list()`, `update()`, `delete()`, `list_versions()`, and `restore()`. Render adds a credential's secret to the requests from a sandbox group's sandboxes that match its domain, methods, and paths, so code in the sandbox never sees the secret. `CredentialInjection` says how the secret is added. Import it, `Credential`, `CredentialVersion`, and `CredentialNotFoundError` from `render.experimental.sandbox`. This API is in alpha and can change in a minor release.
- (REST API) `create_hosted_repo_git_credentials` issues a short-lived Git token for a hosted repository.
- (REST API) `trigger_build_source_build` accepts a `TriggerBuildSourceBuildBody` with `clear_cache`, to clear the build cache before the build.
- `ErrorCode.IMAGE_IN_USE` for the `image_in_use` API error code.

### Changed

- **Breaking:** Python 3.10 is no longer supported. Use Python 3.11 or later.
- **Breaking:** REST clients now use `httpx2`. Custom HTTP clients, transports, timeout objects, and transport exception handling must use `httpx2`. The `set_httpx_client`, `set_async_httpx_client`, and `httpx_args` names are unchanged. The SDK still raises its existing `ClientError`, `ServerError`, and `TimeoutError` types.
- **Breaking:** (Sandboxes) `snapshots.create()` no longer accepts `expires_at`. Use `ttl_seconds`, or omit it for Render's default snapshot lifetime.
- **Breaking:** (REST API) An optional list field that the API omits is now `UNSET` on the parsed model. Before, it was an empty list. `EnvGroup.env_vars` and `EnvGroup.secret_files` are now optional: the API omits them if the caller cannot read the secret values of the environment group.
- **Breaking:** (REST API) `EnvGroup` constructor arguments changed order when `env_vars` and `secret_files` became optional. Pass `env_vars`, `secret_files`, and `environment_id` by keyword when constructing `EnvGroup` directly. Existing positional calls can silently assign values to the wrong fields.
- (Sandboxes) Every sandbox call raises the specific error for a known API error code. For example, `sandboxes.create()` in a suspended group raises `SandboxGroupSuspendedError`. Before, only some calls did, and the others raised a plain `ClientError`. The specific errors are `ClientError` subclasses.

### Fixed

- (Workflows) `TaskRunStatus` and `FlowRunStatus` accept `suspended` and `sleeping`. Before, the client raised `ValueError` on runs with these statuses.
- `LogLabelName` accepts `build`. Before, the client raised `ValueError` on logs with this label.

## [1.8.0] - 2026-11-06

### Added

- (Sandboxes) Sandbox names: `sandboxes.create()` accepts `name`, a label like `my-agent`, and `sandboxes.list()` accepts `name` to return only sandboxes with exactly that name. `Sandbox.name` returns it. Names aren't unique, so use the sandbox ID to address one sandbox.
- (Sandboxes) `sandboxes.delete_group()` deletes a sandbox group and terminates its sandboxes. It raises `SandboxGroupDefaultNotDeletableError` for the workspace's default group.
- (Sandboxes) `sandboxes.set_default_group()` makes a sandbox group the workspace's default.
- (Sandboxes) `SandboxGroupSuspendedError`, raised by `delete_group()` and `set_default_group()` for a suspended group.
- `ErrorCode.DEFAULT_SANDBOX_GROUP_NOT_DELETABLE` and `ErrorCode.INVALID_SANDBOX_NAME` for the matching API error codes.
- `default_version_id` on `Workflow`.

### Fixed

- (Workflows) A flow can catch the `StepError` from a step's final failed attempt and continue. An uncaught `StepError` fails the run with the last step error. Replay keeps the recorded attempt.
- (Sandboxes) `sandboxes.create()` from a snapshot without `timeout_seconds` or `idle_timeout_seconds` keeps the source sandbox's timeouts. Before, the client always sent the 24-hour and 15-minute defaults.

## [1.7.0] - 2026-11-02

### Added

- (Workflows) Durable flows: register a flow with `@app.flow`. A flow is a function that takes a `FlowContext` as its first parameter. `ctx.step(name, fn, *args, retry=...)` runs a plain function inline as a durable step and records its result. After a crash, the flow reruns from the top and finished steps return their recorded results. A replay that makes different `ctx` calls fails the run with `DeterminismError`.
- (Workflows) `run_flow()` on `render.workflows` and the sync client (joining the other methods from 1.6.0).
- `ErrorCode.BUILD_SOURCE_REGION_MISMATCH` for the `build_source_region_mismatch` API error code.
- `owner_id` on `Blueprint` and `BlueprintDetail`.

### Fixed

- `AuditLogEvent` accepts `UpdateBuildSourceEvent` and `UpdateServiceBuildSourceEvent`. Before, the client raised `ValueError` on audit logs that contain these events.

## [1.6.0] - 2026-10-29

### Added

- (Sandboxes) Sandbox images: `sandboxes.images.import_()` imports an OCI image so sandboxes can start from it, `images.from_id()` fetches an image, and `images.wait_until_ready()` waits for the import to succeed. Private registries are supported with `registry_credentials`.
- (Sandboxes) `sandboxes.create()` accepts `image`, an image ID or name.
- (Workflows) Flow runs: `start_flow()`, `get_flow_run()`, `cancel_flow_run()`, and `list_flow_runs()` on `render.workflows` and the sync client.
- `ErrorCode.INSUFFICIENT_TOKEN_SCOPE` for the `insufficient_token_scope` API error code.

### Changed

- (Sandboxes) The `sandboxes.create()` docs state that a `timeout_seconds` of `0` disables the sandbox lifetime limit. This is a documentation change; the SDK sends the value as before.

### Deprecated

- (Sandboxes) `sandboxes.builds`, `Build`, `BuildSource`, `RegistryCredential`, `BuildNotFoundError`, and `BuildNotReadyError`. Use `sandboxes.images`, `Image`, `ImageSource`, `RegistryCredentials`, `ImageNotFoundError`, and `ImageNotReadyError`.
- (Sandboxes) The `build_id` and `build_name` arguments of `sandboxes.create()`. Use `image`.

### Fixed

- `AuditLogEvent` accepts `DeleteBuildSourceEvent`, `LinkBuildSourceEnvGroupEvent`, and `UnlinkBuildSourceEnvGroupEvent`. Before, the client raised `ValueError` on audit logs that contain these events.

## [1.5.0] - 2026-10-27

### Added

- (Sandboxes) Sandboxes are out of experimental: use `render.sandboxes` and import from `render.sandbox`.
- (Sandboxes) Sandbox groups: `create_group()`, `get_group()`, `update_group()`, and `sandbox_group_id` on `create()` and `list()`. `list_groups()` accepts `cursor` and `limit`.
- (Sandboxes) `wait_until_running()`, `snapshots.wait_until_available()`, and a `wait` option on `create()` and `snapshots.create()`.
- (Sandboxes) `SandboxPlan` hints the known plans; any plan string still works.

### Changed

- **Breaking:** (Sandboxes) Removed `render.experimental.sandboxes`; use `render.sandboxes`.
(Sandboxes) `sandboxes.create()` `region` is deprecated and ignored.

### Fixed

- (Sandboxes) `copy_to()` cleans the remote path the same way as downloads.

## [1.4.0] - 2026-10-21

### Added

- (Sandboxes) `sandboxes.create()` accepts `idle_timeout_seconds`; use `0` to disable automatic idle suspension. Returned `Sandbox` values expose the effective setting.
- (Sandboxes) `sandboxes.create()` accepts any plan string.

### Changed

- (Sandboxes) `snapshots.create()` no longer defaults `kind` to `"filesystem"`. When `kind` is omitted the API picks the default, which is currently `runtime`. Pass `kind="filesystem"` to keep the previous behavior.
- (Workflows) Idempotency keys are scoped to the workflow rather than a single workflow version, so the same key resolves to the original run across deploys. This is a documentation change; the SDK sends the key as before.
- **Breaking:** (REST API) Removed the unused `update_sandbox_exec` endpoint and its request and response models. Error codes include `sandbox_group_suspended` and `sandbox_group_limit_reached`.

## [1.3.0] - 2026-10-17

### Added

- (Sandboxes) `sandboxes.create()` accepts `network_policy=NetworkPolicy(type="allow-list", rules=[EgressRule(domain="pypi.org")])` to restrict outbound traffic. Rules support domain names and wildcard domains such as `*.pypi.org`. `EgressRule.protocol` defaults to `"https"`. Both the sync and async clients support these rules.
- (REST API) Generated clients include flows, flow runs, run steps, and individual build retrieval.

### Changed

- **Breaking:** (Sandboxes) `Sandbox.network_policy` is a `NetworkPolicy` object with `type` and `rules` instead of a string. Read `sandbox.network_policy.type` to get the policy type. String inputs such as `network_policy="deny-all"` still work when you create a sandbox.
- **Breaking:** (REST API) Removed `create_blueprint` and its request and response models. Build source Git fields use `docker_context` instead of `base_dir`. Build lists return `BuildWithCursor` entries with `build` and `cursor` fields instead of bare `Build` entries.
- (REST API) Service creation can omit `runtime` when `build_source_id` is set. `auto_deploy` is deprecated; use `auto_deploy_trigger`. Sandbox status includes `suspending`. Service event list entries include a `cursor`.
- (Workflows) The SDK sends import and startup timestamps with the initial input request. The runtime can use these timestamps to measure SDK import and startup time.

## [1.2.0] - 2026-09-23

### Added

- (Workflows) `start_task()` and `run_task()` accept a keyword-only `idempotency_key`, which makes starting a run safe to retry: repeating a call with the same key within 24 hours returns the run the first call started
- (Workflows) `ctx.metadata` exposes `task_run_id`, `root_task_run_id` and `parent_task_run_id` for the running task. The IDs come from the task's initial input, so reading them does not make a network request; each is `None` when unavailable
- (Sandboxes) Snapshot names: `snapshots.create()` accepts `name`, `sandboxes.create()` accepts `snapshot_name` to start from the snapshot that name resolves to, and `Snapshot` exposes `name`. Passing both `snapshot_id` and `snapshot_name` raises `ValueError`

### Changed

- Regenerated the REST client from the latest OpenAPI schema: blueprint creation, `include_previews` when listing build sources, and allowed domains on sandbox network policies. `Deploy` no longer has a `build_id` field

## [1.1.0] - 2026-09-10

### Added

- (Sandboxes) `sandboxes.list_groups()`, async and sync, returning a `SandboxGroupList` of `SandboxGroup` snapshots and an optional `next_cursor`. Alpha guarantees at most one group per workspace, so the page holds zero or one group
- (Sandboxes) Sandbox snapshots through `sandboxes.snapshots`, with `create`, `from_id`, `list` and `delete`, async and sync
- (Sandboxes) Snapshot `kind` in `snapshots.create()`: `filesystem` captures the writable filesystem, `runtime` also captures memory and CPU state; optional `expires_at`
- (Sandboxes) `sandboxes.create()` accepts `snapshot_id` to start from a snapshot instead of the base image
- (Sandboxes) Snapshot error types `SnapshotNotFoundError`, `SnapshotNotReadyError` and `SnapshotPlanMismatchError`, each exposing the API error `code` when the API sends one
- (Key Value) The size-based plan names (`256mb`, `1g`, `5g`, `10g`, `20g`, `40g`) are accepted as `InstanceConfiguration.plan` for automatic provisioning
- `ClientError.code` carries the API error code when the response includes one

### Fixed

- (Blueprints) `ResourceRefType.WORKFLOW`, so `BlueprintDetail.from_dict` parses a blueprint that declares workflows instead of raising `ValueError`

### Changed

- Regenerated the REST client from the latest OpenAPI schema: the new compute plan identifiers, sandbox execution listing and retrieval, service disk usage events, and env group linking against artifact sources

## [1.0.1] - 2026-08-21

### Changed

- **Breaking** The package is now named `render` rather than `render_sdk`; install `render` and import `render`. `render_sdk` remains on PyPI as a shim that re-exports `render` at the same version and warns on import

## [1.0.0] - 2026-08-20

### Changed

- **Breaking** (Workflows) Tasks now take a `TaskContext` as their first parameter, followed by their inputs
- **Breaking** (Workflows) Subtasks are reached through the context instead of by awaiting a task directly: `await ctx.run(task, input)` runs it on its own compute and returns its result
- **Breaking** (Workflows) `@app.task` returns a `TaskDefinition` rather than a `TaskCallable`. A definition is not callable; use `ctx.run` to schedule it, or its `func` attribute to invoke it in-process
- **Breaking** (Workflows) Registering a task whose first parameter cannot receive a context now raises `ValueError`
- (Workflows) The context parameter is excluded from the parameter schema sent at registration
- (Workflows) `ctx.run` is fully typed: a task's inputs and result are inferred from its function signature, for sync and async bodies alike
- (Workflows) `TaskContext` is a `Protocol`, so a test can supply its own stand-in without subclassing. The runtime implementation is exported as `WorkflowTaskContext`

## [0.8.0] - 2026-08-19

### Added

- Experimental Sandbox client, async and sync
- Sandbox life cycle through `create`, `from_id`, `list` and `terminate`, filtering a list by one status or several
- Environment variable support in `create()`
- Execution in a Sandbox via streaming `exec`, recording the run command for the execution audit trail
- File transfer to and from a Sandbox with `copy_to` and `copy_from`, for files and directories

### Changed

- Idempotent subtask submission
- Moved `openapi-python-client` to dev dependencies

## [0.7.0] - 2026-06-01

### Added

- Experimental Key Value SDK for provisioning and connecting to Render Key Value (Redis) instances, with automatic provisioning and service configuration sync
- Local development support for Key Value client creation

### Changed

- Lazy-load SDK modules to speed up worker cold start
- Hand-rolled the workflows callback API to slim the worker import graph

### Fixed

- Don't error when no API token is set in dev mode

## [0.6.1] - 2026-04-07

### Fixed

- (Workflows) Also retry on `RemoteProtocolError` failures over Unix domain sockets, and use a longer retry window (5 minutes) to survive server restarts
- (Workflows) Coerce dict retry configs to `Retry` instances at task option construction, fixing possible `AttributeError` during registration
- Handle non-JSON error responses (e.g. plain-text 401) in HTTP decorators instead of surfacing a misleading `JSONDecodeError`

## [0.6.0] - 2026-03-05

### Added

- `SUCCEEDED` workflow task run status for forward-compatibility with upcoming status rename

### Changed

- **Breaking:** Workflows `TaskIdentifier` type renamed to `TaskSlug`
- **Breaking:** Workflows `task_identifier` parameter renamed to `task_slug` in `run_task()` and `start_task()`
- **Breaking:** Workflows `list_task_runs()` now returns `list[TaskRunWithCursor]` (use `.task_run` to access the `TaskRun`)

## [0.5.0] - 2026-02-25

### Added

- Synchronous `Render` client for use with Flask, Django, and other sync frameworks
- `start_task()` method for fire-and-forget and deferred-wait task invocation patterns for workflows

### Changed

- **Breaking:** `Render` is now the synchronous client; use `RenderAsync` for async
- **Breaking:** `run_task()` now starts and waits for completion, returning `TaskRunDetails`; use `start_task()` for the previous `run_task()` behavior for workflows
- **Breaking:** Renamed workflows task-level `timeout` parameter to `timeout_seconds`
- Migrated from Poetry to uv for dependency management and builds

### Fixed

- Treat `CANCELED` as a terminal task run status to prevent hanging on canceled tasks for workflows

## [0.4.0] - 2026-02-20

### Added

- E2E tests for object storage
- Automatic retries with exponential backoff for transient errors and rate limits for workflows

### Changed

- **Breaking:** Moved `client.stream_task_run_events()` to `workflows.task_run_events()`
- Accept `RENDER_OWNER_ID` and `RENDER_REGION` environment variables for object storage
- Updated README and workflows example code

### Fixed

- **Breaking:** Remove `auto_start` to avoid `atexit` conflicts for workflows task definition
- Fix `render-workflows` CLI wrapper when used as Render service start command

## [0.3.0] - 2026-02-11

### Added

- Cursor-based pagination support for list objects (`hasNext`, `nextCursor` fields)

### Changed

- Sanitize storage error messages to hide provider details
- Updated README with `@app.task()` pattern

### Fixed

- Object file streaming uploads
- Better detection and handling of error messages
- Removed client-side region validation for forward compatibility
- Removed timeouts on httpx get/put from presigned URLs
- Raise `ClientError` when uploading objects larger than server allows
- Allow uploading streams of size 0

## [0.2.0] - 2026-02-02

### Added

- `Workflows` class for defining and registering tasks (`from render import Workflows`)
- `Render` class as primary entry point for REST API access
- `timeout_seconds` parameter for specifying timeout during task definition
- `plan` parameter for specifying resource plan during task definition
- `render-workflows` CLI command for running workflow applications
- Experimental object storage API
- `list()` method for object storage with cursor pagination

### Changed

- Regenerated API clients from latest OpenAPI spec

### Fixed

- Renamed `wait_duration` to `wait_duration_ms` in retry config
