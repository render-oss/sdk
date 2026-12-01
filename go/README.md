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

Mount a shared filesystem by name. The first sandbox to use a name creates the
filesystem in the workspace; later sandboxes that use the same name share it.

```go
sandbox, err := client.Sandboxes.Create(ctx, render.CreateSandboxParams{
    SharedFilesystems: []render.SharedFilesystemMount{
        {Name: "data", MountPath: "/data"},
    },
})

filesystems, err := client.SharedFilesystems.List(ctx)
```

A sandbox can mount at most one shared filesystem.

## Development

### Generating the OpenAPI spec

```bash
oapi-codegen -config oapi-generate.yaml ../openapi/openapi.yaml
```
