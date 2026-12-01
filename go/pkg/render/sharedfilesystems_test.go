package render

import (
	"context"
	"net/http"
	"net/http/httptest"
	"testing"
	"time"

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
