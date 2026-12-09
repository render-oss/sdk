package render

import (
	"context"
	"errors"
	"fmt"
	"net/http"
	"net/http/httptest"
	"testing"
	"time"

	"github.com/stretchr/testify/require"
)

func conflictRenderClient(t *testing.T, code string) *Client {
	t.Helper()
	return statusRenderClient(t, http.StatusConflict, code, "conflict")
}

func statusRenderClient(t *testing.T, status int, code, message string) *Client {
	t.Helper()
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		w.WriteHeader(status)
		_, _ = fmt.Fprintf(w, "{\"code\":%q,\"message\":%q}\n", code, message)
	}))
	t.Cleanup(server.Close)
	c, err := NewClient(WithBaseURL(server.URL), WithToken("t"), WithOwnerID("tea-1"))
	require.NoError(t, err)
	return c
}

const unmappedConflictBody = `{"code":"something_else","message":"conflict"}`

type apiErrorOutcome struct {
	StatusCode      int
	Code            string
	Message         string
	MatchesSentinel bool
	Error           string
}

func outcomeOf(t *testing.T, err, sentinel error) apiErrorOutcome {
	t.Helper()
	var apiErr *APIError
	require.ErrorAs(t, err, &apiErr)
	return apiErrorOutcome{
		StatusCode:      apiErr.StatusCode,
		Code:            apiErr.Code,
		Message:         apiErr.Message,
		MatchesSentinel: errors.Is(err, sentinel),
		Error:           err.Error(),
	}
}

func TestAPIErrorCarriesStatusAndCode(t *testing.T) {
	ctx := context.Background()
	tests := []struct {
		name     string
		code     string
		sentinel error
		call     func(c *Client) error
		want     apiErrorOutcome
	}{
		{
			name:     "sandbox call with a mapped code",
			code:     "sandbox_group_suspended",
			sentinel: ErrSandboxGroupSuspended,
			call: func(c *Client) error {
				_, err := c.Sandboxes.Create(ctx, CreateSandboxParams{})
				return err
			},
			want: apiErrorOutcome{
				StatusCode:      409,
				Code:            "sandbox_group_suspended",
				Message:         "conflict",
				MatchesSentinel: true,
				Error:           "sandbox group suspended: create sandbox failed: conflict",
			},
		},
		{
			name: "sandbox call with an unmapped code",
			code: "something_else",
			call: func(c *Client) error {
				return c.Sandboxes.DeleteGroup(ctx, "sbg-1")
			},
			want: apiErrorOutcome{
				StatusCode: 409,
				Code:       "something_else",
				Message:    "conflict",
				Error:      "delete sandbox group failed with status 409: " + unmappedConflictBody,
			},
		},
		{
			name: "object storage call",
			code: "something_else",
			call: func(c *Client) error {
				return c.Experimental.Objects.Delete(ctx, "tea-1", Region("oregon"), "key")
			},
			want: apiErrorOutcome{
				StatusCode: 409,
				Code:       "something_else",
				Message:    "conflict",
				Error:      "delete object failed with status 409: " + unmappedConflictBody,
			},
		},
		{
			name: "workflows call",
			code: "something_else",
			call: func(c *Client) error {
				return c.Workflows.CancelTaskRun(ctx, "trn-1")
			},
			want: apiErrorOutcome{
				StatusCode: 409,
				Code:       "something_else",
				Message:    "conflict",
				Error:      "cancel task run failed with status 409: " + unmappedConflictBody,
			},
		},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			err := tt.call(conflictRenderClient(t, tt.code))

			require.Equal(t, tt.want, outcomeOf(t, err, tt.sentinel))
		})
	}
}

const fileNotFoundBody = `{"code":"file_not_found","message":"not found"}`

var sandboxNotFound = apiErrorOutcome{
	StatusCode:      404,
	Message:         "not found",
	MatchesSentinel: true,
	Error:           "sandbox not found: sbx-1",
}

func TestNotFoundErrorsAreAPIErrors(t *testing.T) {
	ctx := context.Background()
	tests := []struct {
		name     string
		code     string
		sentinel error
		call     func(s *SandboxClient) error
		want     apiErrorOutcome
	}{
		{
			name:     "sandbox FromID",
			sentinel: ErrSandboxNotFound,
			call: func(s *SandboxClient) error {
				_, err := s.FromID(ctx, "sbx-1")
				return err
			},
			want: sandboxNotFound,
		},
		{
			name:     "Terminate",
			sentinel: ErrSandboxNotFound,
			call:     func(s *SandboxClient) error { return s.Terminate(ctx, "sbx-1") },
			want:     sandboxNotFound,
		},
		{
			name:     "Suspend",
			sentinel: ErrSandboxNotFound,
			call:     func(s *SandboxClient) error { return s.Suspend(ctx, "sbx-1") },
			want:     sandboxNotFound,
		},
		{
			name:     "Snapshots.Create",
			sentinel: ErrSandboxNotFound,
			call: func(s *SandboxClient) error {
				_, err := s.Snapshots.Create(ctx, "sbx-1", CreateSnapshotParams{})
				return err
			},
			want: sandboxNotFound,
		},
		{
			name:     "Snapshots.FromID",
			code:     "snapshot_not_found",
			sentinel: ErrSnapshotNotFound,
			call: func(s *SandboxClient) error {
				_, err := s.Snapshots.FromID(ctx, "sbg-1", "snap-1")
				return err
			},
			want: apiErrorOutcome{
				StatusCode:      404,
				Code:            "snapshot_not_found",
				Message:         "not found",
				MatchesSentinel: true,
				Error:           "snapshot not found: snap-1",
			},
		},
		{
			name:     "Images.FromID",
			code:     "build_not_found",
			sentinel: ErrImageNotFound,
			call: func(s *SandboxClient) error {
				_, err := s.Images.FromID(ctx, "sbg-1", "sbb-1")
				return err
			},
			want: apiErrorOutcome{
				StatusCode:      404,
				Code:            "build_not_found",
				Message:         "not found",
				MatchesSentinel: true,
				Error:           "image not found: sbb-1",
			},
		},
		{
			name:     "CopyFrom a missing path",
			code:     "file_not_found",
			sentinel: ErrSandboxFileNotFound,
			call: func(s *SandboxClient) error {
				_, err := s.CopyFrom(ctx, "sbx-1", "/missing", t.TempDir()+"/out")
				return err
			},
			want: apiErrorOutcome{
				StatusCode:      404,
				Code:            "file_not_found",
				Message:         "not found",
				MatchesSentinel: true,
				Error:           "sandbox file not found: " + fileNotFoundBody,
			},
		},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			c := statusRenderClient(t, http.StatusNotFound, tt.code, "not found")
			err := tt.call(c.Sandboxes)

			require.Equal(t, tt.want, outcomeOf(t, err, tt.sentinel))
		})
	}
}

// headerRenderClient serves every request a JSON error with the given status
// and response headers.
func headerRenderClient(t *testing.T, status int, headers map[string]string) *Client {
	t.Helper()
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		for k, v := range headers {
			w.Header().Set(k, v)
		}
		w.Header().Set("Content-Type", "application/json")
		w.WriteHeader(status)
		_, _ = w.Write([]byte(`{"message":"nope"}`))
	}))
	t.Cleanup(server.Close)
	c, err := NewClient(WithBaseURL(server.URL), WithToken("t"), WithOwnerID("tea-1"))
	require.NoError(t, err)
	return c
}

type responseContext struct {
	RequestID  string
	RetryAfter time.Duration
	RateLimit  *RateLimit
}

func responseContextOf(t *testing.T, err error) responseContext {
	t.Helper()
	var apiErr *APIError
	require.ErrorAs(t, err, &apiErr)
	return responseContext{RequestID: apiErr.RequestID, RetryAfter: apiErr.RetryAfter, RateLimit: apiErr.RateLimit}
}

func TestAPIErrorCarriesResponseHeaders(t *testing.T) {
	ctx := context.Background()
	calls := []struct {
		name string
		call func(c *Client) error
	}{
		{"sandbox create", func(c *Client) error {
			_, err := c.Sandboxes.Create(ctx, CreateSandboxParams{})
			return err
		}},
		{"sandbox FromID", func(c *Client) error {
			_, err := c.Sandboxes.FromID(ctx, "sbx-1")
			return err
		}},
		{"snapshot FromID", func(c *Client) error {
			_, err := c.Sandboxes.Snapshots.FromID(ctx, "sbg-1", "snap-1")
			return err
		}},
		{"object delete", func(c *Client) error {
			return c.Experimental.Objects.Delete(ctx, "tea-1", Region("oregon"), "key")
		}},
		{"workflows cancel", func(c *Client) error {
			return c.Workflows.CancelTaskRun(ctx, "trn-1")
		}},
	}

	t.Run("rate limited", func(t *testing.T) {
		headers := map[string]string{
			"render-request-id":   "req-1",
			"Retry-After":         "7",
			"RateLimit-Limit":     "100",
			"RateLimit-Remaining": "0",
			"RateLimit-Reset":     "7",
		}
		want := responseContext{
			RequestID:  "req-1",
			RetryAfter: 7 * time.Second,
			RateLimit:  &RateLimit{Limit: 100, Remaining: 0, Reset: 7 * time.Second},
		}
		for _, tt := range calls {
			t.Run(tt.name, func(t *testing.T) {
				err := tt.call(headerRenderClient(t, http.StatusTooManyRequests, headers))

				require.Equal(t, want, responseContextOf(t, err))
			})
		}
	})

	t.Run("not found with only a request ID", func(t *testing.T) {
		for _, tt := range calls {
			t.Run(tt.name, func(t *testing.T) {
				c := headerRenderClient(t, http.StatusNotFound, map[string]string{"render-request-id": "req-2"})
				err := tt.call(c)

				require.Equal(t, responseContext{RequestID: "req-2"}, responseContextOf(t, err))
			})
		}
	})
}

func TestSandboxProxyErrorCarriesRndrID(t *testing.T) {
	sandboxes := newSandboxTestClient(t, func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Rndr-ID", "rndr-1")
		w.Header().Set("Retry-After", "3")
		w.WriteHeader(http.StatusServiceUnavailable)
	})

	var last error
	for _, err := range sandboxes.Exec(context.Background(), "sbx-1", "echo hi") {
		last = err
	}

	require.Equal(t, responseContext{RequestID: "rndr-1", RetryAfter: 3 * time.Second}, responseContextOf(t, last))
}

func TestAPIErrorConvertsADateRetryAfterToADelay(t *testing.T) {
	for _, tt := range []struct {
		name     string
		offset   time.Duration
		min, max time.Duration
	}{
		{"future", 2 * time.Minute, 119 * time.Second, 2 * time.Minute},
		{"past", -time.Minute, 0, 0},
	} {
		t.Run(tt.name, func(t *testing.T) {
			c := headerRenderClient(t, http.StatusServiceUnavailable, map[string]string{
				"Retry-After": time.Now().Add(tt.offset).UTC().Format(http.TimeFormat),
			})
			_, err := c.Sandboxes.FromID(context.Background(), "sbx-1")

			got := responseContextOf(t, err).RetryAfter
			require.GreaterOrEqual(t, got, tt.min)
			require.LessOrEqual(t, got, tt.max)
		})
	}
}
