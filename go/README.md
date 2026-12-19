# Render Workflows Go SDK

A Go SDK for defining and executing tasks in the Render Workflows system.

**⚠️ Early Access:** This SDK is in early access and subject to breaking changes without notice.

## Task metadata

The task context exposes `ctx.Metadata()`, which returns the task run IDs from
the initial input response. It does not make network requests.

```go
metadata := ctx.Metadata()
fmt.Println(metadata.TaskRunID)
fmt.Println(metadata.RootTaskRunID)
fmt.Println(metadata.ParentTaskRunID)
```

For a root run, `RootTaskRunID` equals `TaskRunID` and `ParentTaskRunID` is
empty.

## Sandbox network policies

Create sandboxes through `client.Sandboxes`. Use `render.NetworkPolicy` with egress rules:

```go
sandbox, err := client.Sandboxes.Create(ctx, render.CreateSandboxParams{
    NetworkPolicy: &render.NetworkPolicy{
        Type: "allow-list",
        Rules: []render.EgressRule{
            {Domain: "pypi.org"},
            {Domain: "*.github.com", Protocol: "https"},
        },
    },
})
```

An allow-list needs at least one rule. Sandbox responses expose the policy and
rules in `sandbox.NetworkPolicy`.

## Sandbox names

Give a sandbox a name to tell it apart, then filter by it:

```go
sandbox, err := client.Sandboxes.Create(ctx, render.CreateSandboxParams{
    Name: "my-agent",
})
page, err := client.Sandboxes.List(ctx, &render.ListSandboxesOptions{
    Name: "my-agent",
})
```

Names aren't unique, so `List` can return several sandboxes. Use `sandbox.ID`
to address one.

## Sandbox shared filesystems

Mount a shared filesystem by name. Create one ahead of time with
`SharedFilesystems.Create`, or let the first sandbox that uses a name create it.
Later sandboxes that use the same name share it.

```go
filesystem, err := client.SharedFilesystems.Create(ctx, render.CreateSharedFilesystemParams{
    Name: "data",
})

sandbox, err := client.Sandboxes.Create(ctx, render.CreateSandboxParams{
    SharedFilesystems: []render.SharedFilesystemMount{
        {Name: "data", MountPath: "/data"},
    },
})

filesystems, err := client.SharedFilesystems.List(ctx)

err = client.SharedFilesystems.Delete(ctx, filesystem.ID)
```

`Create` is idempotent: if the workspace already has a filesystem with that
name, it returns that filesystem. If that filesystem is in a different region,
`Create` returns an `*APIError` with `StatusCode` 409.

`Delete` deletes a shared filesystem and its data. Once deleted, the shared
filesystem name is immediately available for reuse. Shared filesystems that are
in-use can't be deleted. `Delete` returns `ErrSharedFilesystemInUse` while the
filesystem is in-use, and `ErrSharedFilesystemNotFound` if it does not exist.
Match them with `errors.Is`.

Note: Any sandbox runtime snapshots that had the shared filesystem mounted will
no longer be able to be restored once the shared filesystem is deleted.

## Development

### Generating the OpenAPI spec

```bash
oapi-codegen -config oapi-generate.yaml ../openapi/openapi.yaml
```
