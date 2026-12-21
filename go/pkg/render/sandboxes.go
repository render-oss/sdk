package render

import (
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"iter"
	"net/http"
	"strings"
	"time"

	"github.com/render-oss/sdk/go/pkg/render/internal/client"
	sandboxes "github.com/render-oss/sdk/go/pkg/render/internal/client/sandboxes"
)

// Errors returned by SandboxClient and SnapshotClient. Match them with errors.Is.
var (
	// ErrSandboxNotFound means the sandbox does not exist or has been terminated.
	ErrSandboxNotFound = errors.New("sandbox not found")
	// ErrSandboxFileNotFound means the sandbox is alive but has no such path.
	ErrSandboxFileNotFound = errors.New("sandbox file not found")
	// ErrSnapshotNotFound means the snapshot does not exist, was deleted, has
	// expired, or belongs to another sandbox group.
	ErrSnapshotNotFound = errors.New("snapshot not found")
	// ErrSnapshotNotReady means the snapshot is still creating (on delete) or
	// is not available to start a sandbox from (on create).
	ErrSnapshotNotReady = errors.New("snapshot not ready")
	// ErrSnapshotPlanMismatch means a sandbox create named a runtime snapshot
	// captured on a different plan.
	ErrSnapshotPlanMismatch = errors.New("snapshot plan mismatch")
	// ErrSandboxGroupDefaultNotDeletable means a delete named the workspace's
	// default sandbox group. Make another group the default first with
	// SetDefaultGroup.
	ErrSandboxGroupDefaultNotDeletable = errors.New("default sandbox group not deletable")
	// ErrSandboxGroupSuspended means the call acted on a suspended sandbox group
	// or a sandbox in one.
	ErrSandboxGroupSuspended = errors.New("sandbox group suspended")
	// ErrSandboxDownload means a download could not be written to disk safely:
	// a truncated archive, an entry that escapes the destination, or a
	// response encoding the SDK cannot decode.
	ErrSandboxDownload = errors.New("sandbox download failed")
	// ErrSandboxExec means a requested execution ID was missing, an exec
	// stream ended abnormally (no terminal event, an unknown event type, or
	// unparseable event data), or Rm returned a non-zero exit code.
	ErrSandboxExec = errors.New("sandbox exec failed")
	// ErrSandboxIdleTimeout means an exec or file transfer stream received no
	// bytes for 45 seconds. It also matches context.DeadlineExceeded.
	ErrSandboxIdleTimeout = fmt.Errorf("sandbox stream idle timeout: %w", context.DeadlineExceeded)
)

// SandboxExecStreamError is a terminal error event delivered by an exec stream.
type SandboxExecStreamError struct {
	Status  int
	Message string
}

func (e *SandboxExecStreamError) Error() string { return e.Message }

// Codes the API and sandbox agent send in error bodies.
const (
	fileNotFoundCode         = "file_not_found"
	snapshotNotFoundCode     = "snapshot_not_found"
	snapshotPlanMismatchCode = "snapshot_plan_mismatch"
	snapshotCreatingCode     = "snapshot_creating"
	snapshotNotAvailableCode = "snapshot_not_available"
	groupNotDeletableCode    = "default_sandbox_group_not_deletable"
	groupSuspendedCode       = "sandbox_group_suspended"
)

// Read timeout at 3x the server's 15s SSE keep-alive interval, so a dead
// connection is detected without cutting off a live but idle stream.
const sandboxIdleTimeout = 45 * time.Second

// EgressRule is a destination admitted by an allow-list network policy.
// Domain matching is exact; a wildcard is only allowed as the leftmost label.
type EgressRule struct {
	Domain string
	// Protocol defaults to https.
	Protocol string
}

// NetworkPolicy controls outbound sandbox traffic. Type is allow-all, deny-all,
// or allow-list. Rules are accepted only for allow-list.
type NetworkPolicy struct {
	Type  string
	Rules []EgressRule
}

// SharedFilesystemMount mounts a workspace shared filesystem in a sandbox.
// The first sandbox to use Name creates the filesystem; later sandboxes in
// the workspace that use the same Name share it.
type SharedFilesystemMount struct {
	Name string
	// MountPath is an absolute path in the sandbox, e.g. /data.
	MountPath string
}

// Sandbox is a sandbox as returned by Create, FromID, and List.
type Sandbox struct {
	SandboxGroupID string
	ID             string
	// Name is the label set at create, or "" if none was set. Names aren't
	// unique; use ID to address the sandbox.
	Name              string
	Status            string
	Plan              string
	NetworkPolicy     NetworkPolicy
	Region            string
	TimeoutSeconds    int
	CreatedAt         time.Time
	TerminatedAt      *time.Time
	SharedFilesystems []SharedFilesystemMount
}

// SandboxList is a page of sandboxes. NextCursor is nil when the page is empty.
type SandboxList struct {
	Sandboxes  []Sandbox
	NextCursor *string
}

// SandboxGroup is a sandbox group as returned by ListGroups.
type SandboxGroup struct {
	ID               string
	OwnerID          string
	Name             string
	Region           string
	IsDefault        bool
	ConcurrencyLimit int
	CreatedAt        time.Time
	UpdatedAt        time.Time
	EnvironmentID    *string
}

// SandboxGroupList is a page of sandbox groups.
type SandboxGroupList struct {
	Groups     []SandboxGroup
	NextCursor *string
}

// Snapshot is a snapshot of a sandbox. ExpiresAt is when the snapshot can no
// longer be restored. Each restore moves it forward. TTLSeconds is how many
// seconds the snapshot lives after its last use. 0 means the snapshot never
// expires. It is nil when the API sends none, for a snapshot that was created
// before snapshots had a TTL.
type Snapshot struct {
	ID              string
	SandboxGroupID  string
	SourceSandboxID string
	Kind            string
	Status          string
	Plan            string
	RequestedAt     time.Time
	ExpiresAt       time.Time
	TTLSeconds      *int
	Name            *string
	CapturedAt      *time.Time
	SizeBytes       *int64
	Error           *string
}

// SnapshotList is a page of snapshots.
type SnapshotList struct {
	Snapshots  []Snapshot
	NextCursor *string
}

// SandboxExecOptions configures a streamed sandbox command.
type SandboxExecOptions struct {
	// OnExecutionID is called once with the execution ID before the command
	// is sent. Pass the ID to StopExecution to stop the command. If the
	// callback cancels the context, the command is not sent.
	OnExecutionID func(executionID string)
}

// SandboxExecutionRecord is a command or file transfer in a sandbox, as returned
// by GetExecution.
type SandboxExecutionRecord struct {
	ID        string
	SandboxID string
	// Type is "runs" for a command and "files" for a file transfer.
	Type      string
	Operation string
	// UserID is the user that the execution token was created for.
	UserID string
	// Command is the command, or the target path for a file transfer. It can
	// be redacted or truncated, and it is "" if the caller cannot view commands.
	Command   string
	StartedAt time.Time
	// StoppedAt and ExitCode are nil until the execution ends. A command
	// stopped with StopExecution exits with -1.
	StoppedAt *time.Time
	ExitCode  *int
}

// SandboxExecEvent is a SandboxExecOutput or a SandboxExecExit.
type SandboxExecEvent interface{ isSandboxExecEvent() }

// SandboxExecOutput is a chunk of stdout or stderr from an exec stream.
type SandboxExecOutput struct {
	Stream string
	Data   string
}

// SandboxExecExit is the terminal exit event of an exec stream.
type SandboxExecExit struct {
	ExitCode int
}

func (SandboxExecOutput) isSandboxExecEvent() {}
func (SandboxExecExit) isSandboxExecEvent()   {}

// CreateSandboxParams configures a new sandbox. Zero fields fall back to the
// defaults enforced by the API (default plan, 7200s timeout, and network policy).
type CreateSandboxParams struct {
	// SandboxGroupID defaults to the workspace's default group.
	SandboxGroupID string
	// Name is an optional label, like "my-agent". Names aren't unique, so the
	// sandbox ID stays the way to address it. At most 64 characters, and it
	// can't start with "sbx-". Empty means no name.
	Name           string
	Plan           string
	TimeoutSeconds int
	// NetworkPolicy nil uses the API default.
	NetworkPolicy *NetworkPolicy
	// Deprecated: Region is ignored by the API; the group determines placement.
	Region string
	Env    map[string]string
	// SnapshotID starts the sandbox from that snapshot. SnapshotName starts it
	// from the available snapshot that name currently resolves to in the
	// sandbox group. They are mutually exclusive.
	SnapshotID   string
	SnapshotName string
	// Image starts the sandbox from an image imported with Images.Import. An
	// image ID ("sbb-" and 20 characters, like sbb-cph1rs3idesc73a2b2mg) pins
	// that version; any other value is a name and uses the newest succeeded
	// version with that name in the sandbox group. Mutually exclusive with the
	// snapshot fields.
	Image string
	// SharedFilesystems are mounted in the sandbox.
	// Shared filesystems are currently in alpha and the API is subject to change.
	SharedFilesystems []SharedFilesystemMount
}

// ListSandboxesOptions filters and pages ListSandboxes.
type ListSandboxesOptions struct {
	SandboxGroupID string
	// Name returns only sandboxes with exactly this name. Names aren't unique,
	// so it can match more than one sandbox.
	Name string
	// Status filters by sandbox status (creating, running, suspended,
	// resuming, errored, terminated).
	Status []string
	Cursor string
	// Limit is capped at 100 by the API.
	Limit int
}

// CreateSnapshotParams configures a new snapshot.
type CreateSnapshotParams struct {
	// Kind is filesystem or runtime (the default; also memory and CPU state).
	Kind string
	// Name is case sensitive and can be reused within a sandbox group.
	Name string
	// TTLSeconds is how many seconds the snapshot lives after its last use.
	// Each sandbox you create from the snapshot starts the time again. Zero
	// keeps the snapshot until you delete it. Nil means Render's default
	// lifetime.
	TTLSeconds *int
}

// ListSnapshotsOptions filters and pages ListSnapshots.
type ListSnapshotsOptions struct {
	// Status filters by snapshot status (creating, available, failed).
	Status []string
	Cursor string
	// Limit is capped at 100 by the API.
	Limit int
}

// SandboxClient creates and operates Render sandboxes.
//
// Calls are scoped to the client's owner ID (WithOwnerID, or the
// RENDER_WORKSPACE_ID environment variable).
type SandboxClient struct {
	client    *Client
	Snapshots *SnapshotClient
	Images    *ImageClient
}

func newSandboxClient(c *Client) *SandboxClient {
	sandboxes := &SandboxClient{client: c}
	sandboxes.Snapshots = &SnapshotClient{sandboxes: sandboxes}
	sandboxes.Images = &ImageClient{sandboxes: sandboxes}
	return sandboxes
}

// SnapshotClient manages sandbox snapshots, via SandboxClient.Snapshots.
type SnapshotClient struct {
	sandboxes *SandboxClient
}

func (s *SandboxClient) ownerID() (string, error) {
	if id := s.optionalOwnerID(); id != nil {
		return *id, nil
	}
	return "", fmt.Errorf("owner ID is required: use WithOwnerID or set the RENDER_WORKSPACE_ID environment variable")
}

func (s *SandboxClient) optionalOwnerID() *string {
	id := s.client.defaultOwnerID()
	if id == "" {
		return nil
	}
	return &id
}

// Create creates a sandbox and returns its initial state.
//
// For a runtime snapshot, Plan must match the snapshot's plan. Returns
// ErrSnapshotNotFound if the snapshot does not resolve, ErrSnapshotNotReady if
// it is not available, and ErrSnapshotPlanMismatch on a runtime plan mismatch.
// With Image, returns ErrImageNotFound if the group has no such image and
// ErrImageNotReady if it has not succeeded.
func (s *SandboxClient) Create(ctx context.Context, params CreateSandboxParams) (*Sandbox, error) {
	if params.SnapshotID != "" && params.SnapshotName != "" {
		return nil, fmt.Errorf("SnapshotID and SnapshotName are mutually exclusive")
	}
	if params.Image != "" && (params.SnapshotID != "" || params.SnapshotName != "") {
		return nil, fmt.Errorf("Image and a snapshot are mutually exclusive")
	}
	ownerID, err := s.ownerID()
	if err != nil {
		return nil, err
	}

	body := sandboxes.SandboxPOST{OwnerId: ownerID}
	if params.SandboxGroupID != "" {
		body.SandboxGroupId = &params.SandboxGroupID
	}
	if params.Name != "" {
		body.Name = &params.Name
	}
	if params.Plan != "" {
		plan := sandboxes.SandboxPlan(params.Plan)
		body.Plan = &plan
	}
	if params.TimeoutSeconds != 0 {
		body.TimeoutSeconds = &params.TimeoutSeconds
	}
	if params.NetworkPolicy != nil {
		body.NetworkPolicy, err = toNetworkPolicyPost(*params.NetworkPolicy)
		if err != nil {
			return nil, err
		}
	}
	if params.Env != nil {
		body.Env = &params.Env
	}
	if params.SnapshotID != "" {
		body.SnapshotId = &params.SnapshotID
	}
	if params.SnapshotName != "" {
		body.SnapshotName = &params.SnapshotName
	}
	if imageIDPattern.MatchString(params.Image) {
		body.BuildId = &params.Image
	} else if params.Image != "" {
		body.BuildName = &params.Image
	}
	if len(params.SharedFilesystems) > 0 {
		mounts := make([]sandboxes.SandboxSharedFilesystem, 0, len(params.SharedFilesystems))
		for _, mount := range params.SharedFilesystems {
			mounts = append(mounts, sandboxes.SandboxSharedFilesystem{Name: mount.Name, MountPath: mount.MountPath})
		}
		body.SharedFilesystems = &mounts
	}

	resp, err := s.client.internal.CreateSandboxWithResponse(ctx, body)
	if err != nil {
		return nil, fmt.Errorf("failed to make create sandbox request: %w", err)
	}
	if resp.StatusCode() != 201 {
		snapshotRef := params.SnapshotID
		if snapshotRef == "" {
			snapshotRef = params.SnapshotName
		}
		if snapshotRef == "" && params.Image != "" {
			return nil, imageError("create sandbox", params.Image, resp.HTTPResponse, resp.Body)
		}
		if snapshotRef == "" {
			return nil, sandboxAPIError("create sandbox", resp.HTTPResponse, resp.Body)
		}
		return nil, snapshotError("create sandbox", snapshotRef, resp.HTTPResponse, resp.Body, false)
	}
	if resp.JSON201 == nil {
		return nil, fmt.Errorf("unexpected response format")
	}
	// Connect to the sandbox's proxy host while the sandbox starts. The first
	// request to a new host is slow, and exec reuses the open connection.
	if host := resp.JSON201.ConnectHost; host != nil && *host != "" {
		go func() {
			ctx, cancel := context.WithTimeout(context.WithoutCancel(ctx), 30*time.Second)
			defer cancel()
			req, err := http.NewRequestWithContext(ctx, http.MethodGet, "https://"+*host+"/warmup", nil)
			if err != nil {
				return
			}
			res, err := http.DefaultClient.Do(req)
			if err != nil {
				return
			}
			_, _ = io.Copy(io.Discard, res.Body)
			_ = res.Body.Close()
		}()
	}
	return toSandboxDetail(*resp.JSON201), nil
}

// FromID reconnects to an existing sandbox. Returns ErrSandboxNotFound if the
// sandbox does not exist or has been terminated.
func (s *SandboxClient) FromID(ctx context.Context, sandboxID string) (*Sandbox, error) {
	ownerID, err := s.ownerID()
	if err != nil {
		return nil, err
	}
	resp, err := s.client.internal.RetrieveSandboxWithResponse(ctx, sandboxID, &client.RetrieveSandboxParams{OwnerId: &ownerID})
	if err != nil {
		return nil, fmt.Errorf("failed to make retrieve sandbox request: %w", err)
	}
	if resp.StatusCode() != 200 {
		return nil, sandboxHTTPError(sandboxID, resp.HTTPResponse, resp.Body, "retrieve sandbox")
	}
	if resp.JSON200 == nil {
		return nil, fmt.Errorf("unexpected response format")
	}
	return toSandboxDetail(*resp.JSON200), nil
}

// List lists sandboxes for the workspace. opts may be nil.
func (s *SandboxClient) List(ctx context.Context, opts *ListSandboxesOptions) (*SandboxList, error) {
	ownerID, err := s.ownerID()
	if err != nil {
		return nil, err
	}
	params := &client.ListSandboxesParams{OwnerId: ownerID}
	if opts != nil {
		params.Cursor, params.Limit = page(opts.Cursor, opts.Limit)
		if opts.SandboxGroupID != "" {
			params.SandboxGroupId = &opts.SandboxGroupID
		}
		if opts.Name != "" {
			params.Name = &opts.Name
		}
		if len(opts.Status) > 0 {
			statuses := make([]sandboxes.SandboxStatus, len(opts.Status))
			for i, status := range opts.Status {
				statuses[i] = sandboxes.SandboxStatus(status)
			}
			params.Status = &statuses
		}
	}

	resp, err := s.client.internal.ListSandboxesWithResponse(ctx, params)
	if err != nil {
		return nil, fmt.Errorf("failed to make list sandboxes request: %w", err)
	}
	if resp.StatusCode() != 200 {
		return nil, sandboxAPIError("list sandboxes", resp.HTTPResponse, resp.Body)
	}
	if resp.JSON200 == nil {
		return nil, fmt.Errorf("unexpected response format")
	}

	items := *resp.JSON200
	list := &SandboxList{Sandboxes: make([]Sandbox, len(items))}
	for i, item := range items {
		list.Sandboxes[i] = *toSandbox(item.Sandbox)
	}
	if len(items) > 0 {
		list.NextCursor = &items[len(items)-1].Cursor
	}
	return list, nil
}

// ListGroups returns all sandbox groups the workspace owns.
func (s *SandboxClient) ListGroups(ctx context.Context) (*SandboxGroupList, error) {
	return s.ListGroupsPage(ctx, nil)
}

// ListSandboxGroupsOptions opts into server-side pagination.
type ListSandboxGroupsOptions struct {
	Cursor string
	Limit  int
}

// ListGroupsPage lists groups newest first. With nil options it returns all groups.
// Continue with the last entry's cursor until a page is empty.
func (s *SandboxClient) ListGroupsPage(ctx context.Context, opts *ListSandboxGroupsOptions) (*SandboxGroupList, error) {
	ownerID, err := s.ownerID()
	if err != nil {
		return nil, err
	}
	params := &client.ListSandboxGroupsParams{OwnerId: ownerID}
	if opts != nil {
		params.Cursor, params.Limit = page(opts.Cursor, opts.Limit)
	}
	resp, err := s.client.internal.ListSandboxGroupsWithResponse(ctx, params)
	if err != nil {
		return nil, fmt.Errorf("failed to make list sandbox groups request: %w", err)
	}
	if resp.StatusCode() != 200 {
		return nil, sandboxAPIError("list sandbox groups", resp.HTTPResponse, resp.Body)
	}
	if resp.JSON200 == nil {
		return nil, fmt.Errorf("unexpected response format")
	}

	items := *resp.JSON200
	list := &SandboxGroupList{Groups: make([]SandboxGroup, len(items))}
	for i, item := range items {
		list.Groups[i] = *toSandboxGroup(item.SandboxGroup)
	}
	if len(items) > 0 {
		list.NextCursor = &items[len(items)-1].Cursor
	}
	return list, nil
}

// Terminate terminates a sandbox. Terminating an already-terminated sandbox
// succeeds; a sandbox ID that was never valid returns ErrSandboxNotFound.
func (s *SandboxClient) Terminate(ctx context.Context, sandboxID string) error {
	ownerID, err := s.ownerID()
	if err != nil {
		return err
	}
	resp, err := s.client.internal.TerminateSandboxWithResponse(ctx, sandboxID, &client.TerminateSandboxParams{OwnerId: &ownerID})
	if err != nil {
		return fmt.Errorf("failed to make terminate sandbox request: %w", err)
	}
	if resp.StatusCode() >= 300 {
		return sandboxHTTPError(sandboxID, resp.HTTPResponse, resp.Body, "terminate sandbox")
	}
	return nil
}

// Suspend starts suspending a running sandbox. It returns nil once the
// suspension starts, and also if the sandbox is already suspending or
// suspended. Call FromID until the sandbox's status is "suspended". Open
// commands and connections end. The next connection resumes the sandbox.
//
// A sandbox that is not running returns an *APIError with StatusCode 409 and
// Code "sandbox_not_running". A sandbox ID that was never valid returns
// ErrSandboxNotFound.
func (s *SandboxClient) Suspend(ctx context.Context, sandboxID string) error {
	ownerID, err := s.ownerID()
	if err != nil {
		return err
	}
	resp, err := s.client.internal.SuspendSandboxWithResponse(ctx, sandboxID, &client.SuspendSandboxParams{OwnerId: &ownerID})
	if err != nil {
		return fmt.Errorf("failed to make suspend sandbox request: %w", err)
	}
	if resp.StatusCode() >= 300 {
		return sandboxHTTPError(sandboxID, resp.HTTPResponse, resp.Body, "suspend sandbox")
	}
	return nil
}

// Exec runs command with bash -c in the sandbox and streams its output: zero
// or more SandboxExecOutput events, then one SandboxExecExit. A non-zero exit
// code arrives as a SandboxExecExit, not an error. A terminal error reported
// by the sandbox arrives as a *SandboxExecStreamError. Breaking out of the
// loop early closes the stream. Closing the stream leaves the command
// running. Use ExecWithOptions to get the execution ID for StopExecution.
func (s *SandboxClient) Exec(ctx context.Context, sandboxID, command string) iter.Seq2[SandboxExecEvent, error] {
	return s.ExecWithOptions(ctx, sandboxID, command, nil)
}

// ExecWithOptions streams a command like Exec and optionally reports its
// execution ID. If OnExecutionID is set and the API omits the ID, the
// iterator yields ErrSandboxExec without sending the command.
func (s *SandboxClient) ExecWithOptions(ctx context.Context, sandboxID, command string, opts *SandboxExecOptions) iter.Seq2[SandboxExecEvent, error] {
	return func(yield func(SandboxExecEvent, error) bool) {
		if err := s.exec(ctx, sandboxID, command, opts, yield); err != nil {
			yield(nil, err)
		}
	}
}

// SandboxRmOptions configures removal of a sandbox path.
type SandboxRmOptions struct {
	// Recursive removes a directory and its contents. Defaults to false.
	Recursive bool
}

// Rm removes a file, or a directory and its contents when Recursive is true.
// It runs rm through Exec and waits for it to finish. Paths are literal, with
// relative paths resolved in Exec's initial working directory. Missing paths
// fail. Directories require Recursive. Removal is not atomic: an error can
// leave a directory partially removed. An unsuccessful rm returns ErrSandboxExec
// with its stderr. Request and stream errors are returned unchanged.
// Cancelling ctx closes the stream; the command may continue running.
func (s *SandboxClient) Rm(ctx context.Context, sandboxID, path string, opts *SandboxRmOptions) error {
	if path == "" || strings.ContainsRune(path, 0) {
		return fmt.Errorf("%w: path must be non-empty and contain no null bytes", ErrSandboxExec)
	}
	command := "rm "
	if opts != nil && opts.Recursive {
		command += "-r "
	}
	command += "-- '" + strings.ReplaceAll(path, "'", "'\\''") + "'"
	var stderr strings.Builder
	for event, err := range s.Exec(ctx, sandboxID, command) {
		if err != nil {
			return err
		}
		switch event := event.(type) {
		case SandboxExecOutput:
			if event.Stream == "stderr" {
				stderr.WriteString(event.Data)
			}
		case SandboxExecExit:
			if event.ExitCode != 0 {
				return fmt.Errorf("%w: failed to remove sandbox path %q (exit code %d): %s", ErrSandboxExec, path, event.ExitCode, strings.TrimSpace(stderr.String()))
			}
		}
	}
	return nil
}

// GetExecution returns one command or file transfer in a sandbox. Pass the
// ID received by OnExecutionID. StopExecution does not wait for the command
// to exit, so poll GetExecution until ExitCode is set to confirm that it has.
//
// A missing sandbox or execution returns an *APIError with status 404.
func (s *SandboxClient) GetExecution(ctx context.Context, sandboxID, executionID string) (*SandboxExecutionRecord, error) {
	ownerID, err := s.ownerID()
	if err != nil {
		return nil, err
	}
	resp, err := s.client.internal.RetrieveSandboxExecutionWithResponse(ctx, sandboxID, executionID,
		&client.RetrieveSandboxExecutionParams{OwnerId: &ownerID})
	if err != nil {
		return nil, fmt.Errorf("failed to make retrieve sandbox execution request: %w", err)
	}
	if resp.StatusCode() != http.StatusOK {
		return nil, sandboxAPIError("retrieve sandbox execution", resp.HTTPResponse, resp.Body)
	}
	if resp.JSON200 == nil {
		return nil, fmt.Errorf("unexpected response format")
	}
	return toSandboxExecutionRecord(*resp.JSON200), nil
}

func toSandboxExecutionRecord(e sandboxes.Execution) *SandboxExecutionRecord {
	execution := &SandboxExecutionRecord{
		ID:        e.Id,
		SandboxID: e.SandboxId,
		Type:      string(e.Type),
		Operation: string(e.Operation),
		UserID:    e.UserId,
		StartedAt: e.StartedAt,
		StoppedAt: e.StoppedAt,
		ExitCode:  e.ExitCode,
	}
	if e.Command != nil {
		execution.Command = *e.Command
	}
	return execution
}

// StopExecution stops one command and leaves the sandbox running. Pass the ID
// received by OnExecutionID. Stopping an already finished command succeeds.
// File transfers cannot be stopped.
//
// If the stop completes before dispatch, the command cannot start. A
// subsequent stream for that execution reports exit code -1. For a running
// command, StopExecution signals its process group without waiting for exit.
// Processes outside that group can keep running.
//
// A missing sandbox or execution returns an *APIError with status 404.
func (s *SandboxClient) StopExecution(ctx context.Context, sandboxID, executionID string) error {
	ownerID, err := s.ownerID()
	if err != nil {
		return err
	}
	resp, err := s.client.internal.StopSandboxExecutionWithResponse(ctx, sandboxID, executionID,
		&client.StopSandboxExecutionParams{OwnerId: &ownerID})
	if err != nil {
		return fmt.Errorf("failed to make stop sandbox execution request: %w", err)
	}
	if resp.StatusCode() >= 300 {
		return sandboxAPIError("stop sandbox execution", resp.HTTPResponse, resp.Body)
	}
	return nil
}

func (s *SandboxClient) exec(ctx context.Context, sandboxID, command string, opts *SandboxExecOptions, yield func(SandboxExecEvent, error) bool) error {
	ownerID, err := s.ownerID()
	if err != nil {
		return err
	}
	mint, err := s.client.internal.ConnectSandboxRunWithResponse(ctx, sandboxID, "stream",
		&client.ConnectSandboxRunParams{OwnerId: &ownerID}, client.ConnectSandboxRunJSONRequestBody{})
	if err != nil {
		return fmt.Errorf("failed to connect sandbox run: %w", err)
	}
	if mint.StatusCode() >= 400 {
		return sandboxHTTPError(sandboxID, mint.HTTPResponse, mint.Body, "exec")
	}
	if mint.JSON201 == nil {
		return fmt.Errorf("unexpected response format")
	}
	if err := ctx.Err(); err != nil {
		return err
	}
	if opts != nil && opts.OnExecutionID != nil {
		if strings.TrimSpace(mint.JSON201.ExecutionId) == "" {
			return fmt.Errorf("%w: missing execution ID in run token response", ErrSandboxExec)
		}
		opts.OnExecutionID(mint.JSON201.ExecutionId)
		if err := ctx.Err(); err != nil {
			return err
		}
	}

	payload, err := json.Marshal(map[string]string{"command": command})
	if err != nil {
		return err
	}
	ctx, idle := withIdleTimeout(ctx)
	defer idle.stop()
	req, err := http.NewRequestWithContext(ctx, mint.JSON201.Method, mint.JSON201.Uri, bytes.NewReader(payload))
	if err != nil {
		return err
	}
	req.Header.Set("Authorization", "Bearer "+mint.JSON201.Token)
	req.Header.Set("Accept", "text/event-stream")
	req.Header.Set("Content-Type", "application/json")

	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		return idleError(ctx, fmt.Errorf("failed to exec in sandbox: %w", err))
	}
	defer func() { _ = resp.Body.Close() }()
	if resp.StatusCode >= 400 {
		body, _ := io.ReadAll(resp.Body)
		return sandboxHTTPError(sandboxID, resp, body, "exec")
	}

	var readErr error
	for name, data := range sseEvents(idle.reader(resp.Body), &readErr) {
		switch name {
		case "output":
			var event struct{ Stream, Data string }
			if err := json.Unmarshal([]byte(data), &event); err != nil {
				return fmt.Errorf("%w: failed to parse event data: %s", ErrSandboxExec, data)
			}
			if !yield(SandboxExecOutput{Stream: event.Stream, Data: event.Data}, nil) {
				return nil
			}
		case "exit":
			var event struct {
				ExitCode int `json:"exit_code"`
			}
			if err := json.Unmarshal([]byte(data), &event); err != nil {
				return fmt.Errorf("%w: failed to parse event data: %s", ErrSandboxExec, data)
			}
			yield(SandboxExecExit{ExitCode: event.ExitCode}, nil)
			return nil
		case "error":
			var event SandboxExecStreamError
			if err := json.Unmarshal([]byte(data), &event); err != nil {
				return fmt.Errorf("%w: failed to parse event data: %s", ErrSandboxExec, data)
			}
			return &event
		default:
			return fmt.Errorf("%w: unknown event %q", ErrSandboxExec, name)
		}
	}
	if err := ctx.Err(); err != nil {
		return idleError(ctx, err)
	}
	if readErr != nil {
		return fmt.Errorf("%w: failed to read stream: %w", ErrSandboxExec, readErr)
	}
	return fmt.Errorf("%w: stream ended without an exit event", ErrSandboxExec)
}

// sseEvents yields (event name, data) pairs from a server-sent event stream.
// The stream ending, cleanly or not, ends the sequence and discards any event
// not yet terminated by a blank line, as the SSE spec requires. A read error
// other than io.EOF is stored in *errp.
func sseEvents(r io.Reader, errp *error) iter.Seq2[string, string] {
	return func(yield func(string, string) bool) {
		// A Reader rather than a Scanner: an output chunk can exceed the
		// Scanner's line limit.
		br := bufio.NewReader(r)
		var name string
		var data []string
		for {
			line, err := br.ReadString('\n')
			if err != nil {
				if err != io.EOF {
					*errp = err
				}
				return
			}
			line = strings.TrimRight(line, "\r\n")
			switch {
			case line == "":
				if name != "" || data != nil {
					if !yield(name, strings.Join(data, "\n")) {
						return
					}
					name, data = "", nil
				}
			case strings.HasPrefix(line, ":"):
			case strings.HasPrefix(line, "event:"):
				name = strings.TrimSpace(line[len("event:"):])
			case strings.HasPrefix(line, "data:"):
				data = append(data, strings.TrimPrefix(line[len("data:"):], " "))
			}
		}
	}
}

// Create captures a snapshot of a running sandbox. The snapshot comes back
// with status creating; poll FromID until it is available or failed.
func (s *SnapshotClient) Create(ctx context.Context, sandboxID string, params CreateSnapshotParams) (*Snapshot, error) {
	body := sandboxes.SandboxSnapshotPOST{TTLSeconds: params.TTLSeconds}
	if params.Kind != "" {
		kind := sandboxes.SandboxSnapshotKind(params.Kind)
		body.Kind = &kind
	}
	if params.Name != "" {
		body.Name = &params.Name
	}
	resp, err := s.sandboxes.client.internal.CreateSandboxSnapshotWithResponse(ctx, sandboxID,
		&client.CreateSandboxSnapshotParams{OwnerId: s.sandboxes.optionalOwnerID()}, body)
	if err != nil {
		return nil, fmt.Errorf("failed to make create snapshot request: %w", err)
	}
	if resp.StatusCode() != 202 {
		return nil, sandboxHTTPError(sandboxID, resp.HTTPResponse, resp.Body, "create snapshot")
	}
	if resp.JSON202 == nil {
		return nil, fmt.Errorf("unexpected response format")
	}
	return toSnapshot(*resp.JSON202), nil
}

// FromID fetches a snapshot. Returns ErrSnapshotNotFound if it does not exist,
// was deleted, has expired, or belongs to another sandbox group.
func (s *SnapshotClient) FromID(ctx context.Context, sandboxGroupID, snapshotID string) (*Snapshot, error) {
	resp, err := s.sandboxes.client.internal.RetrieveSandboxSnapshotWithResponse(ctx, sandboxGroupID, snapshotID,
		&client.RetrieveSandboxSnapshotParams{OwnerId: s.sandboxes.optionalOwnerID()})
	if err != nil {
		return nil, fmt.Errorf("failed to make retrieve snapshot request: %w", err)
	}
	if resp.StatusCode() != 200 {
		return nil, snapshotError("retrieve snapshot", snapshotID, resp.HTTPResponse, resp.Body, true)
	}
	if resp.JSON200 == nil {
		return nil, fmt.Errorf("unexpected response format")
	}
	return toSnapshot(*resp.JSON200), nil
}

// List lists snapshots of one sandbox group, newest first. Deleted and expired
// snapshots are omitted. opts may be nil.
func (s *SnapshotClient) List(ctx context.Context, sandboxGroupID string, opts *ListSnapshotsOptions) (*SnapshotList, error) {
	ownerID, err := s.sandboxes.ownerID()
	if err != nil {
		return nil, err
	}
	params := &client.ListSandboxSnapshotsParams{OwnerId: ownerID}
	if opts != nil {
		params.Cursor, params.Limit = page(opts.Cursor, opts.Limit)
		if len(opts.Status) > 0 {
			statuses := make([]sandboxes.SandboxSnapshotStatus, len(opts.Status))
			for i, status := range opts.Status {
				statuses[i] = sandboxes.SandboxSnapshotStatus(status)
			}
			params.Status = &statuses
		}
	}

	resp, err := s.sandboxes.client.internal.ListSandboxSnapshotsWithResponse(ctx, sandboxGroupID, params)
	if err != nil {
		return nil, fmt.Errorf("failed to make list snapshots request: %w", err)
	}
	if resp.StatusCode() != 200 {
		return nil, sandboxAPIError("list snapshots", resp.HTTPResponse, resp.Body)
	}
	if resp.JSON200 == nil {
		return nil, fmt.Errorf("unexpected response format")
	}

	items := *resp.JSON200
	list := &SnapshotList{Snapshots: make([]Snapshot, len(items))}
	for i, item := range items {
		list.Snapshots[i] = *toSnapshot(item.Snapshot)
	}
	if len(items) > 0 {
		list.NextCursor = &items[len(items)-1].Cursor
	}
	return list, nil
}

// Delete deletes a snapshot. Deleting an already-deleted or expired snapshot
// succeeds. Returns ErrSnapshotNotFound if it never existed and
// ErrSnapshotNotReady if it is still creating.
func (s *SnapshotClient) Delete(ctx context.Context, sandboxGroupID, snapshotID string) error {
	resp, err := s.sandboxes.client.internal.DeleteSandboxSnapshotWithResponse(ctx, sandboxGroupID, snapshotID,
		&client.DeleteSandboxSnapshotParams{OwnerId: s.sandboxes.optionalOwnerID()})
	if err != nil {
		return fmt.Errorf("failed to make delete snapshot request: %w", err)
	}
	if resp.StatusCode() >= 300 {
		return snapshotError("delete snapshot", snapshotID, resp.HTTPResponse, resp.Body, true)
	}
	return nil
}

func toNetworkPolicyPost(policy NetworkPolicy) (*sandboxes.SandboxNetworkPolicyPOST, error) {
	policyType := sandboxes.SandboxNetworkPolicyType(policy.Type)
	if !policyType.Valid() {
		return nil, fmt.Errorf("invalid network policy type %q", policy.Type)
	}
	body := &sandboxes.SandboxNetworkPolicyPOST{Type: &policyType}
	if policy.Type == "allow-list" {
		rules := make([]sandboxes.SandboxEgressRule, 0, len(policy.Rules))
		for _, rule := range policy.Rules {
			protocol := sandboxes.SandboxEgressRuleProtocol(rule.Protocol)
			if protocol == "" {
				protocol = sandboxes.Https
			}
			if !protocol.Valid() {
				return nil, fmt.Errorf("invalid egress rule protocol %q", rule.Protocol)
			}
			rules = append(rules, sandboxes.SandboxEgressRule{Domain: rule.Domain, Protocol: &protocol})
		}
		body.Rules = &rules
	} else if len(policy.Rules) > 0 {
		return nil, fmt.Errorf("rules are only allowed for an allow-list network policy")
	}
	return body, nil
}

func toNetworkPolicy(model sandboxes.SandboxNetworkPolicy) NetworkPolicy {
	policy := NetworkPolicy{Type: string(model.Type)}
	if model.Rules != nil {
		policy.Rules = make([]EgressRule, 0, len(*model.Rules))
		for _, rule := range *model.Rules {
			protocol := "https"
			if rule.Protocol != nil {
				protocol = string(*rule.Protocol)
			}
			policy.Rules = append(policy.Rules, EgressRule{Domain: rule.Domain, Protocol: protocol})
		}
	}
	return policy
}

func toSandbox(m sandboxes.Sandbox) *Sandbox {
	groupID := ""
	if m.SandboxGroupId != nil {
		groupID = *m.SandboxGroupId
	}
	name := ""
	if m.Name != nil {
		name = *m.Name
	}
	sandbox := &Sandbox{
		SandboxGroupID: groupID,
		ID:             m.Id,
		Name:           name,
		Status:         string(m.Status),
		Plan:           string(m.Plan),
		NetworkPolicy:  toNetworkPolicy(m.NetworkPolicy),
		Region:         m.Region,
		TimeoutSeconds: m.TimeoutSeconds,
		CreatedAt:      m.CreatedAt,
		TerminatedAt:   m.TerminatedAt,
	}
	if m.SharedFilesystems != nil {
		for _, mount := range *m.SharedFilesystems {
			sandbox.SharedFilesystems = append(sandbox.SharedFilesystems, SharedFilesystemMount{Name: mount.Name, MountPath: mount.MountPath})
		}
	}
	return sandbox
}

// toSandboxDetail converts the create and retrieve response. It adds
// exposed ports to the list shape, which the SDK does not surface yet.
func toSandboxDetail(m sandboxes.SandboxDetailResponse) *Sandbox {
	return toSandbox(sandboxes.Sandbox{
		CreatedAt:          m.CreatedAt,
		Id:                 m.Id,
		IdleTimeoutSeconds: m.IdleTimeoutSeconds,
		Name:               m.Name,
		NetworkPolicy:      m.NetworkPolicy,
		Plan:               m.Plan,
		Region:             m.Region,
		SandboxGroupId:     m.SandboxGroupId,
		SharedFilesystems:  m.SharedFilesystems,
		Status:             m.Status,
		TerminatedAt:       m.TerminatedAt,
		TimeoutSeconds:     m.TimeoutSeconds,
	})
}

func toSnapshot(m sandboxes.SandboxSnapshot) *Snapshot {
	return &Snapshot{
		ID:              m.Id,
		SandboxGroupID:  m.SandboxGroupId,
		SourceSandboxID: m.SourceSandboxId,
		Kind:            string(m.Kind),
		Status:          string(m.Status),
		Plan:            string(m.Plan),
		RequestedAt:     m.RequestedAt,
		ExpiresAt:       m.ExpiresAt,
		TTLSeconds:      m.TTLSeconds,
		Name:            m.Name,
		CapturedAt:      m.CapturedAt,
		SizeBytes:       m.SizeBytes,
		Error:           m.Error,
	}
}

func page(cursor string, limit int) (*client.CursorParam, *client.LimitParam) {
	var c *client.CursorParam
	var l *client.LimitParam
	if cursor != "" {
		c = &cursor
	}
	if limit != 0 {
		l = &limit
	}
	return c, l
}

var sandboxErrorsByCode = map[string]error{
	snapshotCreatingCode:     ErrSnapshotNotReady,
	snapshotNotAvailableCode: ErrSnapshotNotReady,
	snapshotPlanMismatchCode: ErrSnapshotPlanMismatch,
	imageNotSucceededCode:    ErrImageNotReady,
	imageInUseCode:           ErrImageInUse,
	groupNotDeletableCode:    ErrSandboxGroupDefaultNotDeletable,
	groupSuspendedCode:       ErrSandboxGroupSuspended,
}

// sandboxAPIError wraps the sentinel error for a 4xx whose code it knows.
func sandboxAPIError(op string, resp *http.Response, body []byte) error {
	err := apiError(op, resp, body)
	sentinel, known := sandboxErrorsByCode[err.Code]
	isClientError := resp.StatusCode >= 400 && resp.StatusCode < 500
	if !known || !isClientError {
		return err
	}

	failure := op + " failed"
	if err.Message != "" {
		failure += ": " + err.Message
	}
	return err.withSentinel(sentinel, failure)
}

// snapshotError maps snapshot failures to sentinel errors. pathNamesSnapshot
// says whether the request path names the snapshot, in which case any 404 is
// the snapshot's; otherwise only a snapshot_not_found code is.
func snapshotError(op, snapshotRef string, resp *http.Response, body []byte, pathNamesSnapshot bool) error {
	code, _ := errorBody(body)
	if resp.StatusCode == 404 && (pathNamesSnapshot || code == snapshotNotFoundCode) {
		return notFoundError(ErrSnapshotNotFound, snapshotRef, resp, body)
	}
	return sandboxAPIError(op, resp, body)
}

// sandboxHTTPError maps a failed call to the sandbox (or its token mint).
func sandboxHTTPError(sandboxID string, resp *http.Response, body []byte, action string) error {
	if resp.StatusCode == 404 {
		// The agent 404s a missing remote path with this code, and the sandbox
		// is alive when it does. Any other 404 is the sandbox itself being gone.
		if code, _ := errorBody(body); code == fileNotFoundCode {
			return notFoundError(ErrSandboxFileNotFound, string(bytes.TrimSpace(body)), resp, body)
		}
		return notFoundError(ErrSandboxNotFound, sandboxID, resp, body)
	}
	return sandboxAPIError(action, resp, body)
}

// idleTimeout cancels its context when no bytes arrive for sandboxIdleTimeout.
// It bounds the wait for the next chunk, not the whole transfer, so a long
// transfer still has as long as it needs while a dead one fails.
type idleTimeout struct {
	timer  *time.Timer
	cancel context.CancelCauseFunc
}

func withIdleTimeout(ctx context.Context) (context.Context, *idleTimeout) {
	ctx, cancel := context.WithCancelCause(ctx)
	timer := time.AfterFunc(sandboxIdleTimeout, func() { cancel(ErrSandboxIdleTimeout) })
	return ctx, &idleTimeout{timer: timer, cancel: cancel}
}

func (t *idleTimeout) stop() {
	t.timer.Stop()
	t.cancel(nil)
}

// reader resets the timer on every read from r.
func (t *idleTimeout) reader(r io.Reader) io.Reader {
	return readerFunc(func(p []byte) (int, error) {
		n, err := r.Read(p)
		t.timer.Reset(sandboxIdleTimeout)
		return n, err
	})
}

type readerFunc func([]byte) (int, error)

func (f readerFunc) Read(p []byte) (int, error) { return f(p) }

// idleError reports an idle timeout instead of the bare cancellation it caused.
func idleError(ctx context.Context, err error) error {
	if errors.Is(context.Cause(ctx), ErrSandboxIdleTimeout) {
		return ErrSandboxIdleTimeout
	}
	return err
}

// CreateSandboxGroupParams names a new group. Region defaults to Oregon. EnvironmentID puts the group in
// that environment; leave it empty for no environment. Creating a group in a protected environment
// requires an admin.
type CreateSandboxGroupParams struct {
	Name          string
	Region        string
	EnvironmentID string
}

// CreateGroup creates a group within the workspace's configured group count limit.
func (s *SandboxClient) CreateGroup(ctx context.Context, params CreateSandboxGroupParams) (*SandboxGroup, error) {
	ownerID, err := s.ownerID()
	if err != nil {
		return nil, err
	}
	body := sandboxes.SandboxGroupPOST{OwnerId: ownerID, Name: params.Name}
	if params.Region != "" {
		body.Region = &params.Region
	}
	if params.EnvironmentID != "" {
		body.EnvironmentId = &params.EnvironmentID
	}
	resp, err := s.client.internal.CreateSandboxGroupWithResponse(ctx, body)
	if err != nil {
		return nil, fmt.Errorf("failed to create sandbox group: %w", err)
	}
	if resp.StatusCode() != 201 {
		return nil, sandboxAPIError("create sandbox group", resp.HTTPResponse, resp.Body)
	}
	if resp.JSON201 == nil {
		return nil, fmt.Errorf("unexpected response format")
	}
	return toSandboxGroup(*resp.JSON201), nil
}

// GetGroup retrieves a sandbox group by ID.
func (s *SandboxClient) GetGroup(ctx context.Context, groupID string) (*SandboxGroup, error) {
	resp, err := s.client.internal.RetrieveSandboxGroupWithResponse(ctx, groupID)
	if err != nil {
		return nil, fmt.Errorf("failed to retrieve sandbox group: %w", err)
	}
	if resp.StatusCode() != 200 {
		return nil, sandboxAPIError("retrieve sandbox group", resp.HTTPResponse, resp.Body)
	}
	if resp.JSON200 == nil {
		return nil, fmt.Errorf("unexpected response format")
	}
	return toSandboxGroup(*resp.JSON200), nil
}

// UpdateGroup changes a group's concurrency limit. The response reports the
// effective limit after applying Render's cap for the workspace.
func (s *SandboxClient) UpdateGroup(ctx context.Context, groupID string, concurrencyLimit int) (*SandboxGroup, error) {
	resp, err := s.client.internal.UpdateSandboxGroupWithResponse(ctx, groupID, sandboxes.SandboxGroupPATCH{ConcurrencyLimit: concurrencyLimit})
	if err != nil {
		return nil, fmt.Errorf("failed to update sandbox group: %w", err)
	}
	if resp.StatusCode() != 200 {
		return nil, sandboxAPIError("update sandbox group", resp.HTTPResponse, resp.Body)
	}
	if resp.JSON200 == nil {
		return nil, fmt.Errorf("unexpected response format")
	}
	return toSandboxGroup(*resp.JSON200), nil
}

// DeleteGroup deletes a group. Its sandboxes are terminated and its snapshots
// and credentials are deleted shortly after. Returns
// ErrSandboxGroupDefaultNotDeletable for the workspace's default group (make
// another group the default first with SetDefaultGroup) and
// ErrSandboxGroupSuspended for a suspended group.
func (s *SandboxClient) DeleteGroup(ctx context.Context, groupID string) error {
	resp, err := s.client.internal.DeleteSandboxGroupWithResponse(ctx, groupID)
	if err != nil {
		return fmt.Errorf("failed to delete sandbox group: %w", err)
	}
	if resp.StatusCode() != 204 {
		return sandboxAPIError("delete sandbox group", resp.HTTPResponse, resp.Body)
	}
	return nil
}

// SetDefaultGroup makes a group the workspace's default. Calling it on the
// current default returns the group unchanged. Returns ErrSandboxGroupSuspended
// for a suspended group.
func (s *SandboxClient) SetDefaultGroup(ctx context.Context, groupID string) (*SandboxGroup, error) {
	resp, err := s.client.internal.SetDefaultSandboxGroupWithResponse(ctx, groupID)
	if err != nil {
		return nil, fmt.Errorf("failed to set default sandbox group: %w", err)
	}
	if resp.StatusCode() != 200 {
		return nil, sandboxAPIError("set default sandbox group", resp.HTTPResponse, resp.Body)
	}
	if resp.JSON200 == nil {
		return nil, fmt.Errorf("unexpected response format")
	}
	return toSandboxGroup(*resp.JSON200), nil
}

// SetGroupEnvironment sets the environment a sandbox group belongs to and
// returns the updated group. A group belongs to at most one environment, so
// setting a new one replaces the old one.
//
// Changing the environment of a group in a protected environment, or setting a
// protected environment, requires an admin. environmentID must not be empty; to
// clear the environment, use ClearGroupEnvironment.
func (s *SandboxClient) SetGroupEnvironment(ctx context.Context, groupID, environmentID string) (*SandboxGroup, error) {
	if environmentID == "" {
		return nil, errors.New("environment ID is required; to clear it, use ClearGroupEnvironment")
	}

	body := client.AddResourcesToEnvironmentJSONRequestBody{ResourceIds: []string{groupID}}
	resp, err := s.client.internal.AddResourcesToEnvironmentWithResponse(ctx, environmentID, body)
	if err != nil {
		return nil, fmt.Errorf("failed to set sandbox group environment: %w", err)
	}
	if resp.StatusCode() != 200 && resp.StatusCode() != 201 {
		return nil, sandboxAPIError("set sandbox group environment", resp.HTTPResponse, resp.Body)
	}

	return s.GetGroup(ctx, groupID)
}

// ClearGroupEnvironment clears a sandbox group's environment and returns the
// updated group. A group with no environment is returned unchanged.
//
// Clearing a protected environment requires an admin.
func (s *SandboxClient) ClearGroupEnvironment(ctx context.Context, groupID string) (*SandboxGroup, error) {
	group, err := s.GetGroup(ctx, groupID)
	if err != nil {
		return nil, err
	}
	if group.EnvironmentID == nil {
		return group, nil
	}

	params := &client.RemoveResourcesFromEnvironmentParams{ResourceIds: []string{groupID}}
	resp, err := s.client.internal.RemoveResourcesFromEnvironmentWithResponse(ctx, *group.EnvironmentID, params)
	if err != nil {
		return nil, fmt.Errorf("failed to clear sandbox group environment: %w", err)
	}
	if resp.StatusCode() != 204 {
		return nil, sandboxAPIError("clear sandbox group environment", resp.HTTPResponse, resp.Body)
	}

	return s.GetGroup(ctx, groupID)
}

func toSandboxGroup(g sandboxes.SandboxGroup) *SandboxGroup {
	return &SandboxGroup{ID: g.Id, OwnerID: g.OwnerId, Name: g.Name, Region: g.Region,
		IsDefault: g.IsDefault, ConcurrencyLimit: g.ConcurrencyLimit,
		CreatedAt: g.CreatedAt, UpdatedAt: g.UpdatedAt, EnvironmentID: g.EnvironmentId}
}
