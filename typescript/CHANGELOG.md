# Changelog

All notable changes to the `@renderinc/sdk` TypeScript SDK will be documented in this file.

This project follows [Semantic Versioning](https://semver.org/).

## [1.18.0] - 2026-12-21

### Added

- (Sandboxes) `sandboxes.spawn()` starts a command with stdin support and returns a process handle with `sendStdin()`, `closeStdin()`, `kill()` and `wait()`, plus stdout and stderr callbacks. Closing the handle or aborting its signal kills the command; a dropped connection leaves it running.
- (Sandboxes) `sandboxes.stat()`, `listdir()`, `rename()` and `rm()` inspect, list, move and remove sandbox paths through exec. These helpers require the corresponding GNU utilities in the sandbox image. `stat()` does not follow the final symlink, `listdir()` includes hidden entries, and `rename()` uses an exact destination path. Removing directories requires `recursive: true`.
- (Shared filesystems) Alpha: `sharedFilesystems.delete({ sharedFilesystemId })` deletes a shared filesystem and its data. It throws `SharedFilesystemInUseError` while a sandbox still mounts it, or `SharedFilesystemNotFoundError` if it does not exist. Runtime snapshots that mounted a deleted filesystem can no longer be restored. This API is subject to change.
- (Shared filesystems) Sandbox shared filesystem mounts accept `readOnly: true` to prevent writes from that sandbox. Existing mounts remain writable by default.
- (Workflows) `ctx.invoke(flow, [args])` starts a registered flow as a child flow run and returns its result, or throws `StepError` if it fails or is canceled. The flow context's metadata adds `rootFlowRunId` and `parentFlowRunId`.
- (Workflows) Durable flows read zstd-compressed step payloads.
- (REST API) Sandbox plan types include `16c-32g`, `32c-64g` and `32c-128g`.

### Changed

- (Workflows) Inline durable step inputs and outputs of 1 KiB or more are compressed with zstd. Smaller payloads remain JSON. Replaying compressed history requires this SDK release or later. Runtimes without built-in zstd use a WebAssembly fallback.
- (Sandboxes) Doc comments explain the HTTPS apt sources needed for custom sandbox images under an allow-list network policy. This is a documentation change.

## [1.17.0] - 2026-12-15

### Added

- (Workflows) `ctx.waitForSignal(channelName)` waits for a signal sent to the workflow run and returns its payload, or `undefined` for a signal with no payload. Send one with `render workflows signals send <flowRunId> <channelName>` or `POST /flow-runs/{flowRunId}/signals/{channelName}`. Each wait on a channel gets the first signal sent on it, even one sent before the wait. To give up after a while, race it with `ctx.sleep`. A channel name that isn't 1 to 128 letters, digits, spaces, `.`, `_` or `-` throws `RenderError`.
- (REST API) Generated types include `commitId` when triggering a build-source build, `queuedServices` on builds, and the new 403 and 409 responses.

### Changed

- (REST API) Generated types follow the REST API's breaking changes, such as the `listEnvGroups` items, the `getBandwidthSources` response, and the changed success statuses.

### Fixed

- (Workflows) A `DeterminismError` for a recorded step with no input shows `<missing recorded input>` as the expected call. Before, it showed the new call's input.

## [1.16.0] - 2026-12-14

### Added

- (Sandboxes) `ClientError` and `ServerError` have `requestId`, `retryAfter` and `rateLimit`, read from the response's `render-request-id` (or `Rndr-ID`), `Retry-After` and `RateLimit-*` headers. Each is `undefined` when the response didn't carry it.
- (REST API) Generated types include linking services to a build source, the Postgres metrics endpoints, Postgres `minorVersion` and `passwordEncryption`, the `workflow_version_ended` event, and the `environment`, `project` and `region` filters on task runs.

### Changed

- (Sandboxes) The first `exec()` after `sandboxes.create()` is faster. While the sandbox starts, the client opens a connection to the sandbox's host, and `exec()` reuses it.
- (Shared filesystems) A sandbox can mount several shared filesystems. Pass more than one mount to `sandboxes.create()`. Before, the docs said a sandbox could mount at most one. This is a documentation change.

## [1.15.0] - 2026-12-08

### Changed

- (Workflows) A flow can run `ctx.step` calls in parallel. Make several `ctx` calls before you await them, for example with `Promise.all` or `Promise.race`, and a replay settles them in the order they finished. Before, a `ctx` call made while an inline step ran failed the run with a `FlowFailedError`.

### Fixed

- (Workflows) A flow that races or fans out over `ctx.sleep` and `ctx.invoke` calls replays them in the order they completed. Before, its replay could take a different branch and fail with a `DeterminismError`.

## [1.14.0] - 2026-12-07

### Added

- (Workflows) `ctx.sleep(duration)` pauses a flow for 5 seconds to 30 days. It takes a `DurationString` such as `"90m"` (a whole number and one of `ms`, `s`, `m`, `h` or `d`), a whole number of milliseconds, or a `Temporal.Duration` in days or smaller units from native `Temporal` or a polyfill. A duration outside that range, or in another form, throws a `RenderError`. The flow waits only when it awaits the sleep. The attempt then stops, and the flow resumes in a new attempt that replays it from the top.
- (Workflows) `ctx.invoke(task, [args])` starts a registered task as its own task run. The task starts right away, and the flow waits for it only when it awaits the returned promise, so start several tasks before you await any to run them in parallel. The promise rejects with a `StepError` if the task fails.

### Changed

- (Workflows) Every request from a task or flow to Render times out after 60 seconds and retries, up to 25 tries in all. Before, a hung request blocked the attempt forever.

## [1.13.0] - 2026-12-03

### Added

- (Shared filesystems) Alpha: `sharedFilesystems.create({ name })` creates a shared filesystem by name. If the workspace already has one with that name, it returns that shared filesystem rather than creating a new one. This API is in alpha and can change in a minor release.
- (Shared filesystems) Alpha: `sharedFilesystems.list()` lists the workspace's shared filesystems. This API is in alpha and can change in a minor release.
- (Shared filesystems) Alpha: `sandboxes.create()` accepts `sharedFilesystems`, a list of `SandboxSharedFilesystem`, to mount in a new sandbox. Currently, a sandbox can mount at most one shared filesystem. This API is in alpha and can change in a minor release.

### Changed

- (Sandboxes) Waits for a sandbox check every 100 ms for the first 2 seconds, then back off. The default `intervalMs` is now 100 instead of 250.
- (Workflows) A task or flow that fails after it fetched its input logs `Task execution failed` with the original error. Before, it logged `Failed to start task server`.

## [1.12.0] - 2026-11-30

### Added

- (Sandboxes) Private alpha: `sandboxes.ports.expose()` makes a sandbox port reachable at a public URL and returns a `SandboxExposedPort`. A sandbox can expose up to 10 ports; past that it throws `SandboxPortLimitExceededError`, with `limit` and `usage`. This API is in private alpha and can change in a minor release.
- (Sandboxes) Private alpha: `sandboxes.ports.hide()` removes a port's public URL and closes its open connections. Hiding a port that isn't exposed succeeds.
- (Sandboxes) Private alpha: `sandboxes.ports.list()` returns a sandbox's exposed ports and their URLs. `sandboxes.ports.get()` returns one.
- (Sandboxes) Private alpha: `sandboxes.create()` accepts `exposePorts` to expose ports when the sandbox starts. `Sandbox.exposedPorts` lists them with their URLs.
- (Sandboxes) `SandboxNotFoundError`, thrown by `sandboxes.get()`, `terminate()`, and `suspend()` when the sandbox does not exist. Before, they threw a plain `ClientError`. It is a `ClientError`, so existing `instanceof ClientError` checks still match.

## [1.11.0] - 2026-11-24

### Added

- (Sandboxes) `suspend()` starts suspending a running sandbox. It returns once the suspension starts, and also when the sandbox is already `suspending` or `suspended`. It does not wait for `suspended`; retrieve the sandbox with `get()` until it is. A sandbox that is not running throws a `ClientError` with code `sandbox_not_running`.
- (Sandboxes) `exec()` returns a `SandboxExecPromise`. Call `result()` on it to wait for the command to finish and get its `stdout`, `stderr`, and `exitCode`: `await sandboxes.exec(id, "ls").result()`. Awaiting it still gives the event stream, now a `SandboxExecution`, which also has `result()`. A stream can be read once, so `result()` throws after you iterate it.

### Changed

- (Key Value) Importing `@renderinc/sdk` no longer loads `redis`. `keyValue.newClient()` loads it on first use. This makes the SDK import 8 to 10 times faster.

## [1.10.0] - 2026-11-19

### Added

- (Sandboxes) `createGroup()` accepts `environmentId`, the ID of an environment to create the group in. Without it, the group isn't in a project. Creating a group in a protected environment requires the Admin role in the workspace.
- (Sandboxes) `setGroupEnvironment()` puts a sandbox group in a project environment or moves it to another one. Pass `null` as the environment ID to take the group out of its environment.

### Changed

- (Workflows) A failed inline step's `StepError` message includes the step name and original error type. `stepName` and `originalMessage` preserve the structured values, and the error type comes from the thrown error's `name`.

## [1.9.0] - 2026-11-16

### Added

- (Sandboxes) `images.list()` lists the images of a sandbox group, newest first. It accepts `name`, `status`, `cursor`, and `limit`, and returns `SandboxImageWithCursor[]`.
- (Sandboxes) `images.delete()` deletes an image. It throws `SandboxImageInUseError` while sandboxes or snapshots still use the image. The error message names them.
- (Sandboxes) `copyTo()` copies a local file to a sandbox, and `copyFrom()` copies a sandbox file to a local path. Neither holds the file in memory. `copyFrom()` accepts `maxSizeBytes`, with no limit by default, and throws `SandboxDownloadError` if it cannot write the local file.
- (Sandboxes) `SandboxEndedError`, thrown by `exec()`, `upload()`, `download()`, `copyTo()`, and `copyFrom()` for a sandbox that was terminated or errored. The message says when the sandbox ended, and `sandboxStatus` is `terminated` or `errored`. It is a `ClientError`.
- (Sandboxes) `snapshots.create()` accepts `ttlSeconds`, the number of seconds the snapshot lives after its last use. Use `0` to keep the snapshot until you delete it. Omit it for Render's default snapshot lifetime. `SandboxSnapshot.ttlSeconds` is the TTL of a snapshot. It is absent for a snapshot that was created before snapshots had a TTL.
- (Sandboxes) Alpha: brokered credentials on `sandboxes.credentials`, with `create()`, `get()`, `list()`, `update()`, `delete()`, `listVersions()`, and `restore()`. Render adds a credential's secret to the requests from a sandbox group's sandboxes that match its domain, methods, and paths, so code in the sandbox never sees the secret. `SandboxCredentialInjection` says how the secret is added. `get()`, `update()`, `listVersions()`, and `restore()` throw `SandboxCredentialNotFoundError` for a credential that does not exist. This API is in alpha and can change in a minor release.
- (Sandboxes) `failureCode` on `SandboxImage`, a machine-readable reason that the import failed.
- (Workflows) `FlowRunStatus.SUSPENDED` and `FlowRunStatus.SLEEPING`.

### Changed

- **Breaking:** (Sandboxes) `snapshots.create()` no longer accepts `expiresAt`. Use `ttlSeconds`, or omit it for Render's default snapshot lifetime.
- (Sandboxes) Every sandbox call throws the specific error for a known API error code. For example, `sandboxes.create()` in a suspended group throws `SandboxGroupSuspendedError`. Before, only `deleteGroup()` and `setDefaultGroup()` threw the sandbox group errors, and the other calls threw a plain `ClientError`. The specific errors are `ClientError` subclasses.
- (REST API) `envVars` and `secretFiles` on an environment group are optional in the generated types. The API omits them if the caller cannot read the secret values of the environment group.

## [1.8.0] - 2026-11-06

### Added

- (Sandboxes) Sandbox names: `sandboxes.create()` accepts `name`, a label like `my-agent`, and `sandboxes.list()` accepts `name` to return only sandboxes with exactly that name. The sandbox returns it as `name`. Names aren't unique, so use the sandbox ID to address one sandbox.
- (Sandboxes) `sandboxes.deleteGroup()` deletes a sandbox group and terminates its sandboxes. It throws `SandboxGroupDefaultNotDeletableError` for the workspace's default group.
- (Sandboxes) `sandboxes.setDefaultGroup()` makes a sandbox group the workspace's default.
- (Sandboxes) `SandboxGroupSuspendedError`, thrown by `deleteGroup()` and `setDefaultGroup()` for a suspended group.
- (Sandboxes) `download()` accepts `{ maxSizeBytes, signal }`. Passing an `AbortSignal` alone still works.

### Fixed

- (Sandboxes) `download()` no longer reads an unbounded file into memory. It stops at 256 MiB by default and throws `SandboxDownloadTooLargeError`. Pass `{ maxSizeBytes }` to allow a larger download.

## [1.7.0] - 2026-11-02

### Added

- (Workflows) Durable flows: register a flow with `flow()`. A flow is a function that takes a `FlowContext` as its first parameter. `ctx.step(name, fn, [args], { retry })` runs a plain function inline as a durable step and records its result. After a crash, the flow reruns from the top and finished steps return their recorded results. A replay that makes different `ctx` calls fails the run with `DeterminismError`.
- (Workflows) Flow runs: `startFlow()`, `runFlow()`, `getFlowRun()`, `cancelFlowRun()`, and `listFlowRuns()` on `render.workflows`. `runFlow()` starts a flow run and waits for it to succeed, fail, or be canceled, and returns its details.

### Fixed

- (Workflows) A task started with input that isn't an array fails with an error that says to pass an array of the task's arguments.

## [1.6.0] - 2026-10-29

### Added

- (Sandboxes) Sandbox images: `sandboxes.images.import()` imports an OCI image so sandboxes can start from it, `images.get()` fetches an image, and `images.waitUntilReady()` waits for the import to succeed. Private registries are supported with `registryCredentials`.
- (Sandboxes) `sandboxes.create()` accepts `image`, an image ID or name.

### Changed

- (Sandboxes) The `SandboxCreateInput.timeoutSeconds` docs state that `0` disables the sandbox lifetime limit. This is a documentation change; the SDK sends the value as before.

### Deprecated

- (Sandboxes) `sandboxes.builds`, `SandboxBuildsClient`, `SandboxBuildCreateInput`, and `SandboxBuildGetInput`. Use `sandboxes.images`, `SandboxImagesClient`, `SandboxImageImportInput`, and `SandboxImageGetInput`.
- (Sandboxes) `SandboxBuild`, `SandboxBuildStatus`, `SandboxBuildSource`, `SandboxRegistryCredential`, `SandboxBuildNotFoundError`, and `SandboxBuildNotReadyError`. Use `SandboxImage`, `SandboxImageStatus`, `SandboxImageSource`, `SandboxRegistryCredentials`, `SandboxImageNotFoundError`, and `SandboxImageNotReadyError`.
- (Sandboxes) The `buildId` and `buildName` options of `sandboxes.create()`. Use `image`.

## [1.5.0] - 2026-10-27

### Added

- (Sandboxes) Sandboxes are out of experimental: use `render.sandboxes` and import from `@renderinc/sdk`.
- (Sandboxes) Sandbox groups: `createGroup()`, `getGroup()`, `updateGroup()`, and `sandboxGroupId` on `create()` and `list()`. `listGroups()` accepts `cursor` and `limit`.
- (Sandboxes) `waitUntilRunning()`, `snapshots.waitUntilAvailable()`, and a `wait` option on `create()` and `snapshots.create()`.
- (Sandboxes) `sandboxes.create()` accepts `idleTimeoutSeconds`.
- (Sandboxes) `SandboxPlan` hints the known plans; any plan string still works.

### Changed

- **Breaking:** (Sandboxes) Removed `render.experimental.sandboxes` and the sandbox exports from `@renderinc/sdk/experimental`.
- (Sandboxes) `SandboxCreateInput.region` is deprecated and ignored.

### Fixed

- (Sandboxes) `upload()` and `download()` clean the remote path before requesting a file token.
- The npm package no longer ships stale build output.

## [1.4.0] - 2026-10-21

### Added

- (Sandbox) `sandboxes.create()` accepts any `plan` string. Returned `Sandbox` values expose `idleTimeoutSeconds`.
- (Sandbox) `exec()`, `upload()`, and `download()` throw `SandboxEndedError` when the sandbox is `terminated` or `errored`, for example because it passed its timeout. The error names the sandbox and its status so callers can tell it apart from a sandbox that is still starting.

### Changed

- (Sandbox) Errors from `create()`, `list()`, `listGroups()`, and `snapshots.list()` name the workspace the SDK used, which makes a stale `RENDER_WORKSPACE_ID` easier to spot.
- (Workflows) Idempotency keys are scoped to the workflow rather than a single workflow version, so the same key resolves to the original run across deploys. This is a documentation change; the SDK sends the key as before.
- **Breaking:** (REST API) Removed the unused `update-sandbox-exec` operation and its request and response types. Error codes include `sandbox_group_suspended` and `sandbox_group_limit_reached`.

### Fixed

- (Sandbox) `SandboxDownload.data` is typed as an `ArrayBuffer`-backed buffer, so it passes to Web and Bun APIs that take `Uint8Array<ArrayBuffer>`, such as `new Blob()` or `Bun.gunzipSync()`, under TypeScript 5.7 and later.

## [1.3.0] - 2026-10-17

### Added

- (Sandbox) `sandboxes.create()` accepts `networkPolicy: { type: "allow-list", rules: [{ domain: "pypi.org" }] }` to restrict outbound traffic. Rules support domain names and wildcard domains such as `*.pypi.org`. A rule's `protocol` defaults to `"https"`. The SDK exports `SandboxNetworkPolicy` and `SandboxEgressRule`.
- (REST API) Generated types include flows, flow runs, run steps, and individual build retrieval.

### Changed

- **Breaking:** (Sandbox) `SandboxCreateInput.networkPolicy` uses `type` instead of `default`. An `allow-list` policy requires `rules`. The other policy types do not accept `rules`.
- **Breaking:** (REST API) Removed Blueprint creation and its request and response types. Build source Git fields use `dockerContext` instead of `baseDir`. Build list entries contain `build` and `cursor` instead of a bare build.
- (REST API) Service creation can omit `runtime` when `buildSourceId` is set. `autoDeploy` is deprecated; use `autoDeployTrigger`. Sandbox status includes `suspending`. Service event list entries include a `cursor`.
- (Workflows) The SDK sends import and startup timestamps with the initial input request. The runtime can use these timestamps to measure SDK import and startup time.

### Fixed

- (Sandbox) `get()`, `list()`, `listGroups()`, `terminate()`, `exec()`, `upload()`, and `download()` throw `ClientError` or `ServerError` when the API returns an error status with an empty body. These responses could previously appear to succeed or cause a later `TypeError`.

## [1.2.0] - 2026-09-23

### Added

- (Workflows) `startTask()` and `runTask()` accept an options object with an `idempotencyKey`, which makes starting a run safe to retry: repeating a call with the same key within 24 hours returns the run the first call started. The third argument still accepts a bare `AbortSignal`
- (Workflows) `ctx.metadata` exposes `taskRunId`, `rootTaskRunId` and `parentTaskRunId` for the running task. The IDs come from the task's initial input, so reading them does not make a network request. For a root run, `rootTaskRunId` equals `taskRunId` and `parentTaskRunId` is `undefined`
- (Sandbox) Snapshot names: `snapshots.create()` accepts `name`, and `sandboxes.create()` accepts `snapshotName` to start from the snapshot that name resolves to. `SandboxCreateInput` takes either `snapshotId` or `snapshotName`, not both
- (Sandbox) The `Sandbox` type is exported, and `sandboxes.create()` is typed to return it

### Changed

- Regenerated the REST API types from the latest OpenAPI schema: blueprint creation, `includePreviews` when listing build sources, and allowed domains on sandbox network policies. `Deploy` no longer has a `buildId` field

### Fixed

- The npm package no longer ships `e2e-helpers` or `.d.ts.map` files
- `js-yaml` is pinned to 4.3.2 or later through an npm override, which resolves GHSA-2883-xcg3-v3hh

## [1.1.0] - 2026-09-10

### Added

- (Sandbox) `sandboxes.listGroups()`, returning `SandboxGroupWithCursor[]` and taking an optional `ownerId`. Alpha guarantees at most one group per workspace, so the array holds zero or one group
- (Sandbox) Sandbox snapshots through `sandboxes.snapshots`, with `create`, `get`, `list` and `delete`
- (Sandbox) Snapshot `kind` in `snapshots.create()`: `filesystem` captures the writable filesystem, `runtime` also captures memory and CPU state; optional `expiresAt`
- (Sandbox) `sandboxes.create()` accepts `snapshotId` to start from a snapshot instead of the base image
- (Sandbox) Snapshot error types `SandboxSnapshotNotFoundError`, `SandboxSnapshotNotReadyError` and `SandboxSnapshotPlanMismatchError`, each exposing the API error `code` when the API sends one
- (Key Value) The size-based plan names (`256mb`, `1g`, `5g`, `10g`, `20g`, `40g`) are accepted by `autoProvision.plan` on `keyValue.connectionInfo()`
- `ClientError` exposes the API error `code` when the response includes one

## [1.0.0]

### Changed

- **Breaking** (Workflows) Tasks now take a `TaskContext` as their first parameter, followed by their inputs
- **Breaking** (Workflows) Subtasks are reached through the context instead of by calling a task directly: `ctx.run(task, input)` runs it on its own compute and resolves with its result
- **Breaking** (Workflows) `task()` returns a `TaskDefinition` rather than a wrapped function. A definition is not callable; use `ctx.run` to schedule it, or its `func` property to invoke it in-process
- **Breaking** (Workflows) `TaskFunction` now takes a `TaskContext` as its first parameter
- **Breaking** (Workflows) Removed `getCurrentContext` and `setCurrentContext` — the context is now passed explicitly

## [0.7.0] - 2026-08-19

### Added

- Experimental Sandbox client
- Sandbox life cycle through `create`, `get`, `list` and `terminate`, filtering a list by one status or several
- Environment variable support in `create()`
- Execution in a Sandbox via streaming `exec`, recording the run command for the execution audit trail
- File transfer to and from a Sandbox with `upload` and `download`

### Changed

- Idempotent subtask submission

### Fixed

- Workflows errors are no longer stringified by the SDK
- Retry the SSE stream on error in `taskRunEvents`
- Void-returning task functions no longer fail

## [0.6.0] - 2026-06-01

### Added

- Experimental Key Value SDK client for provisioning and connecting to Render Key Value (Redis) instances, with automatic provisioning and service configuration sync
- Local development support for Key Value client creation

### Fixed

- Don't error when no API token is set in dev mode
- Preserve JSDoc comments in build output

## [0.5.1] - 2026-04-07

### Fixed

- (Workflows) Increased retry window from ~2 minutes to ~5 minutes for better resilience to transient failures
- (Workflows) Omit private fields from `TaskRunResult`

## [0.5.0] - 2026-03-05

### Added

- `SUCCEEDED` workflows task run status for forward-compatibility with upcoming status rename
- `TaskRunWithCursor` type export for paginated list responses

### Changed

- **Breaking:** Workflows `taskIdentifier` parameter renamed to `taskSlug` in `startTask()` and `runTask()`
- **Breaking:** Workflows `listTaskRuns()` now returns `TaskRunWithCursor[]` (use `.taskRun` to access the `TaskRun`)

### Fixed

- Object storage: auto-calculate size for string inputs in `put()`, removing need for callers to provide it
- Object storage: replace generic "Unknown error" with typed `ClientError`/`ServerError` including HTTP status codes

## [0.4.1] - 2026-02-25

### Fixed

- Treat `CANCELED` as a terminal task run status to prevent hanging on canceled tasks for workflows

## [0.4.0] - 2026-02-20

### Added

- `startTask()` method that decouples task invocation from event streaming for workflows
- `taskRunEvents()` method on `WorkflowsClient` for streaming run events from workflows
- Automatic retries with exponential backoff for transient errors and rate limits for workflows
- Accept `RENDER_OWNER_ID` and `RENDER_REGION` environment variables for object storage

### Changed

- Updated README with Bun installation instructions

## [0.3.0] - 2026-02-11

### Added

- Added `list()` method to `ObjectClient` and `ScopedObjectClient` with cursor-based pagination
- Added Bun runtime compatibility for object storage uploads

### Fixed

- Fixed `Content-Length` calculation in workflows UDS client for correct multi-byte UTF-8 handling
- Improved validation of object file sizes

## [0.2.1] - 2026-01-29

### Changed

- Updated package name in README from @render/sdk to @renderinc/sdk
- Renamed experimental blob storage API to object storage (Blob*-> Object*)
- Switched internal workflows task communication from SSE to HTTP requests

## [0.2.0] - 2026-01-26

### Added

- Add experimental blob storage API with `BlobClient` and `ScopedBlobClient`
- Add plan support for task execution
- Add per-task timeout override via `timeoutSeconds` option

### Changed

- Auto-start task server on task registration (no need to call `startTaskServer()` manually)
- Rename `wait_duration` to `wait_duration_ms` for cross-SDK consistency
- Move generated API schema to `generated/` directory

## [0.1.0] - 2025-12-15

### Added

- Add initial TypeScript SDK for Render Workflows
- Add task registration and execution via `@renderinc/sdk/workflows`
- Add `TaskContext` for task metadata and subtask execution
- Add configurable retry policies with exponential backoff
- Add generated OpenAPI types for full type safety
