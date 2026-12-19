package render

import (
	"context"
	"io"
	"net/http"
	"net/http/httptest"
	"testing"
	"time"

	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"
)

func TestSharedFilesystemsList(t *testing.T) {
	tests := []struct {
		name    string
		status  int
		body    string
		want    []SharedFilesystem
		wantErr string
	}{
		{
			name:   "maps filesystems",
			status: http.StatusOK,
			body:   `[{"id":"sfs-1","ownerId":"tea-1","name":"data","region":"oregon","createdAt":"2026-10-22T18:30:00Z"}]`,
			want: []SharedFilesystem{{
				ID: "sfs-1", OwnerID: "tea-1", Name: "data", Region: "oregon",
				CreatedAt: time.Date(2026, 10, 22, 18, 30, 0, 0, time.UTC),
			}},
		},
		{name: "empty list", status: http.StatusOK, body: `[]`, want: []SharedFilesystem{}},
		{name: "API error", status: http.StatusNotFound, body: `{"message":"not found"}`, wantErr: "list shared filesystems"},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			t.Setenv(UseLocalDev, "")
			t.Setenv(LocalDevURL, "")
			server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				require.Equal(t, "/v1/shared-filesystems", r.URL.Path)
				require.Equal(t, "tea-1", r.URL.Query().Get("ownerId"))
				w.Header().Set("Content-Type", "application/json")
				w.WriteHeader(tt.status)
				_, _ = w.Write([]byte(tt.body))
			}))
			defer server.Close()
			client, err := NewClient(WithToken("test"), WithBaseURL(server.URL), WithOwnerID("tea-1"))
			require.NoError(t, err)

			got, err := client.SharedFilesystems.List(context.Background())

			if tt.wantErr != "" {
				require.ErrorContains(t, err, tt.wantErr)
				return
			}
			require.NoError(t, err)
			require.Equal(t, tt.want, got)
		})
	}
}

func TestSharedFilesystemsCreate(t *testing.T) {
	const filesystemJSON = `{"id":"sfs-1","ownerId":"tea-1","name":"data","region":"oregon","createdAt":"2026-10-22T18:30:00Z"}`
	want := &SharedFilesystem{
		ID: "sfs-1", OwnerID: "tea-1", Name: "data", Region: "oregon",
		CreatedAt: time.Date(2026, 10, 22, 18, 30, 0, 0, time.UTC),
	}
	tests := []struct {
		name       string
		status     int
		body       string
		want       *SharedFilesystem
		wantStatus int
	}{
		{name: "creates a filesystem", status: http.StatusCreated, body: filesystemJSON, want: want},
		{name: "returns the existing filesystem", status: http.StatusOK, body: filesystemJSON, want: want},
		{name: "name in another region", status: http.StatusConflict, body: `{"message":"shared filesystem exists in a different region"}`, wantStatus: http.StatusConflict},
		{name: "invalid name", status: http.StatusBadRequest, body: `{"message":"invalid name"}`, wantStatus: http.StatusBadRequest},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			t.Setenv(UseLocalDev, "")
			t.Setenv(LocalDevURL, "")
			server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				assert.Equal(t, http.MethodPost, r.Method)
				assert.Equal(t, "/v1/shared-filesystems", r.URL.Path)
				body, err := io.ReadAll(r.Body)
				if assert.NoError(t, err) {
					assert.JSONEq(t, `{"ownerId":"tea-1","name":"data"}`, string(body))
				}
				w.Header().Set("Content-Type", "application/json")
				w.WriteHeader(tt.status)
				_, _ = w.Write([]byte(tt.body))
			}))
			defer server.Close()
			client, err := NewClient(WithToken("test"), WithBaseURL(server.URL), WithOwnerID("tea-1"))
			require.NoError(t, err)

			got, err := client.SharedFilesystems.Create(context.Background(), CreateSharedFilesystemParams{Name: "data"})

			if tt.wantStatus != 0 {
				var apiErr *APIError
				require.ErrorAs(t, err, &apiErr)
				assert.Equal(t, tt.wantStatus, apiErr.StatusCode)
				assert.ErrorContains(t, err, "create shared filesystem")
				return
			}
			require.NoError(t, err)
			assert.Equal(t, tt.want, got)
		})
	}
}

func TestSharedFilesystemsCreate_requiresOwner(t *testing.T) {
	t.Setenv(UseLocalDev, "")
	t.Setenv(LocalDevURL, "")
	t.Setenv("RENDER_WORKSPACE_ID", "")
	requests := 0
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		requests++
	}))
	defer server.Close()
	client, err := NewClient(WithToken("test"), WithBaseURL(server.URL))
	require.NoError(t, err)

	_, err = client.SharedFilesystems.Create(context.Background(), CreateSharedFilesystemParams{Name: "data"})

	require.ErrorContains(t, err, "owner ID is required")
	assert.Zero(t, requests)
}

func TestSharedFilesystemsDelete(t *testing.T) {
	tests := []struct {
		name         string
		status       int
		body         string
		wantSentinel error
		wantStatus   int
	}{
		{name: "deletes the filesystem", status: http.StatusNoContent},
		{name: "not found", status: http.StatusNotFound, body: `{"message":"shared filesystem not found"}`, wantSentinel: ErrSharedFilesystemNotFound, wantStatus: http.StatusNotFound},
		{
			name:         "in use",
			status:       http.StatusConflict,
			body:         `{"code":"shared_filesystem_in_use","message":"shared filesystem is mounted by a sandbox that has not ended; terminate those sandboxes before deleting it"}`,
			wantSentinel: ErrSharedFilesystemInUse,
			wantStatus:   http.StatusConflict,
		},
		{name: "conflict with another code", status: http.StatusConflict, body: `{"code":"other","message":"no"}`, wantStatus: http.StatusConflict},
		{name: "server error", status: http.StatusInternalServerError, body: `{"message":"boom"}`, wantStatus: http.StatusInternalServerError},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			t.Setenv(UseLocalDev, "")
			t.Setenv(LocalDevURL, "")
			server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				assert.Equal(t, http.MethodDelete, r.Method)
				assert.Equal(t, "/v1/shared-filesystems/sfs-1", r.URL.Path)
				if tt.body != "" {
					w.Header().Set("Content-Type", "application/json")
				}
				w.WriteHeader(tt.status)
				_, _ = w.Write([]byte(tt.body))
			}))
			defer server.Close()
			client, err := NewClient(WithToken("test"), WithBaseURL(server.URL))
			require.NoError(t, err)

			err = client.SharedFilesystems.Delete(context.Background(), "sfs-1")

			if tt.wantStatus == 0 {
				require.NoError(t, err)
				return
			}
			var apiErr *APIError
			require.ErrorAs(t, err, &apiErr)
			assert.Equal(t, tt.wantStatus, apiErr.StatusCode)
			if tt.wantSentinel != nil {
				assert.ErrorIs(t, err, tt.wantSentinel)
			} else {
				assert.NotErrorIs(t, err, ErrSharedFilesystemInUse)
			}
		})
	}
}
