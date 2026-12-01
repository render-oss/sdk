package render

import (
	"context"
	"fmt"
	"time"

	"github.com/render-oss/sdk/go/pkg/render/internal/client"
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

// SharedFilesystemClient manages shared filesystems. A filesystem is created
// the first time a sandbox mounts its name; see CreateSandboxParams.
//
// Calls are scoped to the client's owner ID (WithOwnerID, or the
// RENDER_WORKSPACE_ID environment variable).
//
// Shared filesystems are currently in alpha and the API is subject to change.
type SharedFilesystemClient struct {
	client *Client
}

// List returns the shared filesystems in the workspace.
func (s *SharedFilesystemClient) List(ctx context.Context) ([]SharedFilesystem, error) {
	ownerID := s.client.defaultOwnerID()
	if ownerID == "" {
		return nil, fmt.Errorf("owner ID is required: use WithOwnerID or set the RENDER_WORKSPACE_ID environment variable")
	}
	resp, err := s.client.internal.ListSharedFilesystemsWithResponse(ctx, &client.ListSharedFilesystemsParams{OwnerId: ownerID})
	if err != nil {
		return nil, fmt.Errorf("failed to make list shared filesystems request: %w", err)
	}
	if resp.StatusCode() != 200 {
		return nil, apiError("list shared filesystems", resp.StatusCode(), resp.Body)
	}
	if resp.JSON200 == nil {
		return nil, fmt.Errorf("unexpected response format")
	}

	filesystems := make([]SharedFilesystem, 0, len(*resp.JSON200))
	for _, fs := range *resp.JSON200 {
		filesystems = append(filesystems, SharedFilesystem{
			ID:        fs.Id,
			OwnerID:   fs.OwnerId,
			Name:      fs.Name,
			Region:    fs.Region,
			CreatedAt: fs.CreatedAt,
		})
	}
	return filesystems, nil
}
