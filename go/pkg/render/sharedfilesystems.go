package render

import (
	"context"
	"fmt"
	"time"

	"github.com/render-oss/sdk/go/pkg/render/internal/client"
	sharedfilesystems "github.com/render-oss/sdk/go/pkg/render/internal/client/sharedfilesystems"
)

// SharedFilesystem is a named filesystem shared by workloads in a workspace.
// It lives in one region, and only workloads in that region can mount it.
type SharedFilesystem struct {
	ID        string
	OwnerID   string
	Name      string
	Region    string
	CreatedAt time.Time
}

// SharedFilesystemClient manages shared filesystems.
//
// A filesystem can be created explicitly via this client, or it is created
// automatically the first time a sandbox mounts it by name (see
// CreateSandboxParams).
//
// Calls are scoped to the client's owner ID (WithOwnerID, or the
// RENDER_WORKSPACE_ID environment variable).
//
// Shared filesystems are currently in alpha and the API is subject to change.
type SharedFilesystemClient struct {
	client *Client
}

type CreateSharedFilesystemParams struct {
	Name string
}

// Creates a new shared filesystem with the given name in the active workspace.
//
// This call is idempotent, so creating with an existing name will return the
// existing filesystem with that name.
func (s *SharedFilesystemClient) Create(ctx context.Context, params CreateSharedFilesystemParams) (*SharedFilesystem, error) {
	ownerID, err := s.ownerID()
	if err != nil {
		return nil, err
	}
	resp, err := s.client.internal.CreateSharedFilesystemWithResponse(ctx, sharedfilesystems.SharedFilesystemPOST{OwnerId: ownerID, Name: params.Name})
	if err != nil {
		return nil, fmt.Errorf("failed to make create shared filesystem request: %w", err)
	}
	var filesystem *sharedfilesystems.SharedFilesystem
	switch resp.StatusCode() {
	case 201:
		filesystem = resp.JSON201
	case 200:
		filesystem = resp.JSON200
	default:
		return nil, apiError("create shared filesystem", resp.HTTPResponse, resp.Body)
	}
	if filesystem == nil {
		return nil, fmt.Errorf("unexpected response format")
	}
	return new(toSharedFilesystem(*filesystem)), nil
}

// List returns the shared filesystems in the workspace.
func (s *SharedFilesystemClient) List(ctx context.Context) ([]SharedFilesystem, error) {
	ownerID, err := s.ownerID()
	if err != nil {
		return nil, err
	}
	resp, err := s.client.internal.ListSharedFilesystemsWithResponse(ctx, &client.ListSharedFilesystemsParams{OwnerId: ownerID})
	if err != nil {
		return nil, fmt.Errorf("failed to make list shared filesystems request: %w", err)
	}
	if resp.StatusCode() != 200 {
		return nil, apiError("list shared filesystems", resp.HTTPResponse, resp.Body)
	}
	if resp.JSON200 == nil {
		return nil, fmt.Errorf("unexpected response format")
	}

	filesystems := make([]SharedFilesystem, 0, len(*resp.JSON200))
	for _, fs := range *resp.JSON200 {
		filesystems = append(filesystems, toSharedFilesystem(fs))
	}
	return filesystems, nil
}

func (s *SharedFilesystemClient) ownerID() (string, error) {
	ownerID := s.client.defaultOwnerID()
	if ownerID == "" {
		return "", fmt.Errorf("owner ID is required: use WithOwnerID or set the RENDER_WORKSPACE_ID environment variable")
	}
	return ownerID, nil
}

func toSharedFilesystem(fs sharedfilesystems.SharedFilesystem) SharedFilesystem {
	return SharedFilesystem{
		ID:        fs.Id,
		OwnerID:   fs.OwnerId,
		Name:      fs.Name,
		Region:    fs.Region,
		CreatedAt: fs.CreatedAt,
	}
}
