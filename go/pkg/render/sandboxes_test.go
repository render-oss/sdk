package render

import (
	"archive/tar"
	"bytes"
	"compress/gzip"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"net/url"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"sync/atomic"
	"testing"
	"testing/iotest"
	"time"

	"github.com/stretchr/testify/require"
)

const sandboxJSON = `{"id":"sbx-1","status":"running","plan":"starter","networkPolicy":{"type":"allow-all","default":"allow-all"},"region":"oregon","timeoutSeconds":60,"createdAt":"2026-01-01T00:00:00Z"}`

// newSandboxTestClient serves the API under /v1 and the sandbox proxy under
// /proxy. Every token mint points at /proxy/<operation>.
func newSandboxTestClient(t *testing.T, proxy http.HandlerFunc) *SandboxClient {
	t.Setenv(UseLocalDev, "")
	t.Setenv(LocalDevURL, "")
	mux := http.NewServeMux()
	var srv *httptest.Server
	mint := func(w http.ResponseWriter, r *http.Request) {
		require.Equal(t, "tea-1", r.URL.Query().Get("ownerId"))
		w.Header().Set("Content-Type", "application/json")
		w.WriteHeader(http.StatusCreated)
		method := map[string]string{"stream": "POST", "upload": "PUT", "download": "GET"}[r.PathValue("op")]
		_, _ = fmt.Fprintf(w, `{"executionId":"e","expiresAt":"2026-01-01T00:00:00Z","method":%q,"token":"tok","uri":"%s/proxy/%s"}`,
			method, srv.URL, r.PathValue("op"))
	}
	mux.HandleFunc("POST /v1/sandboxes/sbx-1/runs/{op}/token", func(w http.ResponseWriter, r *http.Request) {
		body, _ := io.ReadAll(r.Body)
		require.JSONEq(t, `{}`, string(body))
		mint(w, r)
	})
	mux.HandleFunc("POST /v1/sandboxes/sbx-1/files/{op}/token", mint)
	mux.HandleFunc("POST /v1/sandboxes", func(w http.ResponseWriter, r *http.Request) {
		body, _ := io.ReadAll(r.Body)
		require.JSONEq(t, `{"ownerId":"tea-1","plan":"pro"}`, string(body))
		w.Header().Set("Content-Type", "application/json")
		w.WriteHeader(http.StatusCreated)
		_, _ = w.Write([]byte(sandboxJSON))
	})
	mux.HandleFunc("GET /v1/sandboxes", func(w http.ResponseWriter, r *http.Request) {
		require.Equal(t, "running", r.URL.Query().Get("status"))
		w.Header().Set("Content-Type", "application/json")
		_, _ = fmt.Fprintf(w, `[{"cursor":"c1","sandbox":%s}]`, sandboxJSON)
	})
	mux.HandleFunc("GET /v1/sandboxes/missing", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		w.WriteHeader(http.StatusNotFound)
		_, _ = w.Write([]byte(`{"message":"not found"}`))
	})
	mux.HandleFunc("DELETE /v1/sandbox-groups/grp-1/snapshots/snap-1", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		w.WriteHeader(http.StatusConflict)
		_, _ = w.Write([]byte(`{"code":"snapshot_creating","message":"still creating"}`))
	})
	mux.HandleFunc("/proxy/", func(w http.ResponseWriter, r *http.Request) {
		require.Equal(t, "Bearer tok", r.Header.Get("Authorization"))
		proxy(w, r)
	})
	srv = httptest.NewServer(mux)
	t.Cleanup(srv.Close)

	c, err := NewClient(WithBaseURL(srv.URL), WithToken("t"), WithOwnerID("tea-1"), WithRegion("ohio"))
	require.NoError(t, err)
	return c.Sandboxes
}

func TestSandboxAPI(t *testing.T) {
	sandboxes := newSandboxTestClient(t, nil)
	ctx := context.Background()

	sbx, err := sandboxes.Create(ctx, CreateSandboxParams{Plan: "pro"})
	require.NoError(t, err)
	require.Equal(t, &Sandbox{ID: "sbx-1", Status: "running", Plan: "starter", NetworkPolicy: NetworkPolicy{Type: "allow-all"},
		Region: "oregon", TimeoutSeconds: 60, CreatedAt: sbx.CreatedAt}, sbx)

	list, err := sandboxes.List(ctx, &ListSandboxesOptions{Status: []string{"running"}})
	require.NoError(t, err)
	require.Len(t, list.Sandboxes, 1)
	require.Equal(t, "c1", *list.NextCursor)

	_, err = sandboxes.FromID(ctx, "missing")
	require.ErrorIs(t, err, ErrSandboxNotFound)

	err = sandboxes.Snapshots.Delete(ctx, "grp-1", "snap-1")
	require.ErrorIs(t, err, ErrSnapshotNotReady)
	require.ErrorContains(t, err, "still creating")

	_, err = sandboxes.Create(ctx, CreateSandboxParams{SnapshotID: "a", SnapshotName: "b"})
	require.ErrorContains(t, err, "mutually exclusive")
}

func TestSandboxExecutionID(t *testing.T) {
	t.Setenv(UseLocalDev, "")
	t.Setenv(LocalDevURL, "")
	ctx := context.Background()
	var dispatched, stopped atomic.Int32
	var reported atomic.Bool
	mux := http.NewServeMux()
	mux.HandleFunc("POST /v1/sandboxes/{id}/runs/stream/token", func(w http.ResponseWriter, r *http.Request) {
		id := map[string]string{
			"sbx-1": `"executionId":"exe-1",`,
			"empty": `"executionId":"",`,
			"blank": `"executionId":" ",`,
		}[r.PathValue("id")]
		writeJSON(w, http.StatusCreated, fmt.Sprintf(`{%s"method":"POST","token":"tok","uri":"http://%s/stream"}`, id, r.Host))
	})
	mux.HandleFunc("POST /stream", func(w http.ResponseWriter, r *http.Request) {
		if dispatched.Add(1) == 1 && !reported.Load() {
			t.Error("command sent before the execution ID was reported")
		}
		_, _ = io.WriteString(w, "event: output\ndata: {\"stream\":\"stdout\",\"data\":\"hi\"}\n\nevent: exit\ndata: {\"exit_code\":0}\n\n")
	})
	mux.HandleFunc("POST /v1/sandboxes/sbx-1/execs/exe-1/stop", func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Query().Get("ownerId") != "tea-1" {
			t.Error("stop request missing workspace ID")
		}
		stopped.Add(1)
		w.WriteHeader(http.StatusNoContent)
	})
	server := httptest.NewServer(mux)
	t.Cleanup(server.Close)
	c, err := NewClient(WithBaseURL(server.URL), WithToken("t"), WithOwnerID("tea-1"))
	require.NoError(t, err)

	var ids []string
	opts := &SandboxExecOptions{OnExecutionID: func(id string) {
		ids = append(ids, id)
		reported.Store(true)
	}}
	stream := c.Sandboxes.ExecWithOptions(ctx, "sbx-1", "echo hi", opts)
	require.Empty(t, ids)
	for event, err := range stream {
		require.NoError(t, err)
		require.Equal(t, SandboxExecOutput{Stream: "stdout", Data: "hi"}, event)
		break
	}
	require.Equal(t, []string{"exe-1"}, ids)
	require.Zero(t, stopped.Load(), "closing a stream must not stop its command")
	require.NoError(t, c.Sandboxes.StopExecution(ctx, "sbx-1", ids[0]))
	require.EqualValues(t, 1, stopped.Load())

	for _, sandboxID := range []string{"missing", "empty", "blank"} {
		var last error
		for _, err := range c.Sandboxes.ExecWithOptions(ctx, sandboxID, "echo hi", opts) {
			last = err
		}
		require.ErrorIs(t, last, ErrSandboxExec)
	}
	require.Equal(t, []string{"exe-1"}, ids)
	require.EqualValues(t, 1, dispatched.Load())

	// Existing callers can still run commands if the API omits the ID.
	for _, err := range c.Sandboxes.Exec(ctx, "missing", "echo hi") {
		require.NoError(t, err)
	}
	require.EqualValues(t, 2, dispatched.Load())
}

type runTokenBody struct {
	io.Reader
	onClose func()
}

func (b runTokenBody) Close() error {
	b.onClose()
	return nil
}

type runTokenTransport struct {
	onClose func()
	paths   []string
}

func (tr *runTokenTransport) RoundTrip(req *http.Request) (*http.Response, error) {
	if req.Body != nil {
		_ = req.Body.Close()
	}
	tr.paths = append(tr.paths, req.URL.Path)
	if req.URL.Path == "/stream" {
		return nil, errors.New("command sent after cancellation")
	}
	return &http.Response{
		StatusCode: http.StatusCreated,
		Header:     http.Header{"Content-Type": {"application/json"}},
		Body: runTokenBody{
			Reader:  strings.NewReader(`{"executionId":"exe-1","method":"POST","token":"tok","uri":"https://proxy.test/stream"}`),
			onClose: tr.onClose,
		},
	}, nil
}

func TestSandboxExecCanceledBeforeDispatch(t *testing.T) {
	t.Setenv(UseLocalDev, "")
	t.Setenv(LocalDevURL, "")
	c, err := NewClient(WithBaseURL("https://api.test"), WithToken("t"), WithOwnerID("tea-1"))
	require.NoError(t, err)
	for _, tc := range []struct {
		name             string
		opts             *SandboxExecOptions
		withCallback     bool
		cancelInCallback bool
	}{
		{name: "nil options"},
		{name: "empty options", opts: &SandboxExecOptions{}},
		{name: "before callback", withCallback: true},
		{name: "in callback", withCallback: true, cancelInCallback: true},
	} {
		t.Run(tc.name, func(t *testing.T) {
			ctx, cancel := context.WithCancel(t.Context())
			defer cancel()
			// The generated client closes the response body after decoding the token.
			tr := &runTokenTransport{onClose: func() {
				if !tc.cancelInCallback {
					cancel()
				}
			}}
			original := http.DefaultTransport
			http.DefaultTransport = tr
			defer func() { http.DefaultTransport = original }()

			var reported bool
			opts := tc.opts
			if tc.withCallback {
				opts = &SandboxExecOptions{OnExecutionID: func(string) {
					reported = true
					cancel()
				}}
			}
			var last error
			for event, err := range c.Sandboxes.ExecWithOptions(ctx, "sbx-1", "true", opts) {
				require.Nil(t, event)
				last = err
			}
			require.Equal(t, tc.cancelInCallback, reported)
			require.Equal(t, []string{"/v1/sandboxes/sbx-1/runs/stream/token"}, tr.paths)
			require.ErrorIs(t, last, context.Canceled)
		})
	}
}

func TestSandboxStopExecutionBeforeFirstOutput(t *testing.T) {
	t.Setenv(UseLocalDev, "")
	t.Setenv(LocalDevURL, "")
	ctx, cancel := context.WithTimeout(t.Context(), 5*time.Second)
	defer cancel()

	started := make(chan struct{})
	stopped := make(chan struct{})
	mux := http.NewServeMux()
	mux.HandleFunc("POST /v1/sandboxes/sbx-1/runs/stream/token", func(w http.ResponseWriter, r *http.Request) {
		writeJSON(w, http.StatusCreated, fmt.Sprintf(`{"executionId":"exe-1","method":"POST","token":"tok","uri":"http://%s/stream"}`, r.Host))
	})
	mux.HandleFunc("POST /stream", func(w http.ResponseWriter, r *http.Request) {
		// Withhold even the response headers until the stop request arrives.
		close(started)
		select {
		case <-stopped:
			_, _ = io.WriteString(w, "event: exit\ndata: {\"exit_code\":-1}\n\n")
		case <-ctx.Done():
		}
	})
	mux.HandleFunc("POST /v1/sandboxes/sbx-1/execs/exe-1/stop", func(w http.ResponseWriter, r *http.Request) {
		close(stopped)
		w.WriteHeader(http.StatusNoContent)
	})
	server := httptest.NewServer(mux)
	t.Cleanup(server.Close)
	c, err := NewClient(WithBaseURL(server.URL), WithToken("t"), WithOwnerID("tea-1"))
	require.NoError(t, err)

	stopResult := make(chan error, 1)
	opts := &SandboxExecOptions{OnExecutionID: func(id string) {
		go func() {
			select {
			case <-started:
				stopResult <- c.Sandboxes.StopExecution(ctx, "sbx-1", id)
			case <-ctx.Done():
			}
		}()
	}}
	var events []SandboxExecEvent
	for event, err := range c.Sandboxes.ExecWithOptions(ctx, "sbx-1", "sleep 60", opts) {
		require.NoError(t, err)
		events = append(events, event)
	}
	require.Equal(t, []SandboxExecEvent{SandboxExecExit{ExitCode: -1}}, events)
	require.NoError(t, <-stopResult)
}

func TestSandboxStopExecutionErrors(t *testing.T) {
	t.Setenv(UseLocalDev, "")
	t.Setenv(LocalDevURL, "")
	for _, tc := range []struct {
		status  int
		message string
	}{
		{http.StatusNotFound, "not found"},
		{http.StatusServiceUnavailable, "sandbox command is currently unavailable"},
	} {
		t.Run(http.StatusText(tc.status), func(t *testing.T) {
			server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				w.Header().Set("Render-Request-Id", "req-stop")
				writeJSON(w, tc.status, fmt.Sprintf(`{"message":%q}`, tc.message))
			}))
			t.Cleanup(server.Close)
			c, err := NewClient(WithBaseURL(server.URL), WithToken("t"), WithOwnerID("tea-1"))
			require.NoError(t, err)

			err = c.Sandboxes.StopExecution(t.Context(), "sbx-1", "exe-1")
			var apiErr *APIError
			require.ErrorAs(t, err, &apiErr)
			require.Equal(t, tc.status, apiErr.StatusCode)
			require.Empty(t, apiErr.Code)
			require.Equal(t, tc.message, apiErr.Message)
			require.Equal(t, "req-stop", apiErr.RequestID)
			require.NotErrorIs(t, err, ErrSandboxNotFound)
		})
	}
}

func TestSandboxExec(t *testing.T) {
	stream := ": keep-alive\n\n" +
		"event: output\ndata: {\"stream\":\"stdout\",\ndata: \"data\":\"hi\\n\"}\n\n" +
		"event: exit\ndata: {\"exit_code\":3}\n\n"
	sandboxes := newSandboxTestClient(t, func(w http.ResponseWriter, r *http.Request) {
		body, _ := io.ReadAll(r.Body)
		require.JSONEq(t, `{"command":"echo hi"}`, string(body))
		if r.URL.Path == "/proxy/stream" {
			_, _ = w.Write([]byte(stream))
		}
	})

	var events []SandboxExecEvent
	for event, err := range sandboxes.Exec(context.Background(), "sbx-1", "echo hi") {
		require.NoError(t, err)
		events = append(events, event)
	}
	require.Equal(t, []SandboxExecEvent{SandboxExecOutput{Stream: "stdout", Data: "hi\n"}, SandboxExecExit{ExitCode: 3}}, events)

	stream = "event: error\ndata: {\"status\":500,\"message\":\"boom\"}\n\n"
	var streamErr *SandboxExecStreamError
	for _, err := range sandboxes.Exec(context.Background(), "sbx-1", "echo hi") {
		require.ErrorAs(t, err, &streamErr)
	}
	require.Equal(t, &SandboxExecStreamError{Status: 500, Message: "boom"}, streamErr)

	stream = "event: output\ndata: {\"stream\":\"stdout\",\"data\":\"x\"}\n\n"
	var last error
	for _, err := range sandboxes.Exec(context.Background(), "sbx-1", "echo hi") {
		last = err
	}
	require.ErrorIs(t, last, ErrSandboxExec)

	// An exit event cut off before its terminating blank line is not an exit.
	stream = "event: exit\ndata: {\"exit_code\":0}\n"
	events = nil
	for event, err := range sandboxes.Exec(context.Background(), "sbx-1", "echo hi") {
		events = append(events, event)
		last = err
	}
	require.Equal(t, []SandboxExecEvent{nil}, events)
	require.ErrorContains(t, last, "without an exit event")
}

func TestSSEEventsReadError(t *testing.T) {
	reset := errors.New("connection reset")
	var readErr error
	var names []string
	for name := range sseEvents(io.MultiReader(strings.NewReader("event: output\ndata: {\"str"), iotest.ErrReader(reset)), &readErr) {
		names = append(names, name)
	}
	require.Empty(t, names, "half-received event yielded")
	require.ErrorIs(t, readErr, reset)
}

// cancelMidBody serves a partial body of the given type, then cancels the
// client's context and holds the connection open. The pause lets the client
// get past Do and block reading the body, so the cancel lands mid-body.
func cancelMidBody(contentType, body string, cancel context.CancelFunc) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		_, _ = io.Copy(io.Discard, r.Body)
		w.Header().Set("Content-Type", contentType)
		_, _ = w.Write([]byte(body))
		w.(http.Flusher).Flush()
		time.Sleep(100 * time.Millisecond)
		cancel()
		<-r.Context().Done()
	}
}

func TestSandboxStreamsReportCancellation(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	sandboxes := newSandboxTestClient(t, cancelMidBody("text/event-stream", "event: output\ndata: {\"str", cancel))
	var last error
	for _, err := range sandboxes.Exec(ctx, "sbx-1", "echo hi") {
		last = err
	}
	require.ErrorIs(t, last, context.Canceled)
	require.NotErrorIs(t, last, ErrSandboxExec)

	ctx, cancel = context.WithCancel(context.Background())
	sandboxes = newSandboxTestClient(t, cancelMidBody(contentTypeTar, strings.Repeat("x", 100), cancel))
	_, err := sandboxes.CopyFrom(ctx, "sbx-1", "/tmp/dir", t.TempDir())
	require.ErrorIs(t, err, context.Canceled)
	require.NotErrorIs(t, err, ErrSandboxDownload)

	require.ErrorIs(t, ErrSandboxIdleTimeout, context.DeadlineExceeded)
}

// TestSandboxCopyRoundTrip uploads a directory and downloads the same archive
// back, so it covers both writeTarGzip and extractTar.
func TestSandboxCopyRoundTrip(t *testing.T) {
	var archive []byte
	sandboxes := newSandboxTestClient(t, func(w http.ResponseWriter, r *http.Request) {
		switch r.Method {
		case "PUT":
			require.Equal(t, contentTypeTar, r.Header.Get("Content-Type"))
			require.Equal(t, "gzip", r.Header.Get("Content-Encoding"))
			gz, err := gzip.NewReader(r.Body)
			require.NoError(t, err)
			archive, err = io.ReadAll(gz)
			require.NoError(t, err)
			w.WriteHeader(http.StatusNoContent)
		case "GET":
			w.Header().Set("Content-Type", contentTypeTar)
			_, _ = w.Write(archive)
		}
	})
	ctx := context.Background()

	src := t.TempDir()
	require.NoError(t, os.MkdirAll(filepath.Join(src, "sub"), 0o755))
	require.NoError(t, os.WriteFile(filepath.Join(src, "sub", "a.txt"), []byte("hello"), 0o644))
	require.NoError(t, os.Symlink("sub/a.txt", filepath.Join(src, "link")))
	require.NoError(t, sandboxes.CopyTo(ctx, "sbx-1", src, "dir/"))

	dest := filepath.Join(t.TempDir(), "out")
	written, err := sandboxes.CopyFrom(ctx, "sbx-1", "dir", dest)
	require.NoError(t, err)
	require.Equal(t, dest, written)
	data, err := os.ReadFile(filepath.Join(dest, "link"))
	require.NoError(t, err)
	require.Equal(t, "hello", string(data))
}

func TestSandboxCopyFromFile(t *testing.T) {
	sandboxes := newSandboxTestClient(t, func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Disposition", `attachment; filename="../../evil.txt"`)
		_, _ = w.Write([]byte("data"))
	})
	dir := t.TempDir()
	written, err := sandboxes.CopyFrom(context.Background(), "sbx-1", "/tmp/x.txt", dir)
	require.NoError(t, err)
	require.Equal(t, filepath.Join(dir, "evil.txt"), written)
	entries, err := os.ReadDir(dir)
	require.NoError(t, err)
	require.Len(t, entries, 1, "temp file left behind")
}

func TestExtractTarRefusesUnsafeArchives(t *testing.T) {
	build := func(complete bool, headers ...*tar.Header) io.Reader {
		var buf bytes.Buffer
		tw := tar.NewWriter(&buf)
		for _, h := range headers {
			require.NoError(t, tw.WriteHeader(h))
			_, _ = tw.Write(make([]byte, h.Size))
		}
		if complete {
			require.NoError(t, tw.Close())
		} else {
			require.NoError(t, tw.Flush())
		}
		return terminatedReader(&buf)
	}
	file := func(name string) *tar.Header {
		return &tar.Header{Name: name, Typeflag: tar.TypeReg, Mode: 0o644, Size: 1}
	}

	for name, archive := range map[string]io.Reader{
		"dot-dot":      build(true, file("../evil")),
		"absolute":     build(true, file("/etc/evil")),
		"through link": build(true, &tar.Header{Name: "l", Typeflag: tar.TypeSymlink, Linkname: "/tmp"}, file("l/evil")),
		"truncated":    build(false, file("a")),
		"hardlink out": build(true, &tar.Header{Name: "h", Typeflag: tar.TypeLink, Linkname: "../x"}),
		"replaces dir": build(true, &tar.Header{Name: "d/", Typeflag: tar.TypeDir, Mode: 0o755}, &tar.Header{Name: "d", Typeflag: tar.TypeSymlink, Linkname: "x"}),
	} {
		t.Run(name, func(t *testing.T) {
			require.Error(t, extractTar(t.TempDir(), archive))
		})
	}
	require.NoError(t, extractTar(t.TempDir(), build(true, file("ok"))))
}

func TestSandboxNetworkPolicyCreate(t *testing.T) {
	tests := []struct {
		name   string
		policy *NetworkPolicy
		wire   string
		want   NetworkPolicy
	}{
		{"nil uses default", nil, "", NetworkPolicy{Type: "allow-all"}},
		{"allow all", &NetworkPolicy{Type: "allow-all"}, `{"type":"allow-all"}`, NetworkPolicy{Type: "allow-all"}},
		{"deny all", &NetworkPolicy{Type: "deny-all"}, `{"type":"deny-all"}`, NetworkPolicy{Type: "deny-all"}},
		{"allow list", &NetworkPolicy{Type: "allow-list", Rules: []EgressRule{{Domain: "pypi.org"}, {Domain: "*.github.com", Protocol: "https"}}}, `{"type":"allow-list","rules":[{"domain":"pypi.org","protocol":"https"},{"domain":"*.github.com","protocol":"https"}]}`, NetworkPolicy{Type: "allow-list", Rules: []EgressRule{{Domain: "pypi.org", Protocol: "https"}, {Domain: "*.github.com", Protocol: "https"}}}},
		{"empty allow list reaches API validation", &NetworkPolicy{Type: "allow-list"}, `{"type":"allow-list","rules":[]}`, NetworkPolicy{}},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			t.Setenv(UseLocalDev, "")
			t.Setenv(LocalDevURL, "")
			server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				require.Equal(t, "/v1/sandboxes", r.URL.Path)
				require.Equal(t, http.MethodPost, r.Method)
				var body map[string]json.RawMessage
				require.NoError(t, json.NewDecoder(r.Body).Decode(&body))
				if tt.wire == "" {
					require.NotContains(t, body, "networkPolicy")
				} else {
					require.JSONEq(t, tt.wire, string(body["networkPolicy"]))
				}
				w.Header().Set("Content-Type", "application/json")
				if tt.policy != nil && tt.policy.Type == "allow-list" && len(tt.policy.Rules) == 0 {
					w.WriteHeader(http.StatusBadRequest)
					_, _ = w.Write([]byte(`{"message":"networkPolicy.rules must list at least one rule"}`))
					return
				}
				policy := tt.wire
				if policy == "" {
					policy = `{"type":"allow-all"}`
				}
				w.WriteHeader(http.StatusCreated)
				_, _ = w.Write([]byte(strings.Replace(sandboxJSON, `{"type":"allow-all","default":"allow-all"}`, policy, 1)))
			}))
			defer server.Close()
			client, err := NewClient(WithToken("test"), WithBaseURL(server.URL), WithOwnerID("tea-1"))
			require.NoError(t, err)
			sandbox, err := client.Sandboxes.Create(context.Background(), CreateSandboxParams{NetworkPolicy: tt.policy})
			if tt.policy != nil && tt.policy.Type == "allow-list" && len(tt.policy.Rules) == 0 {
				require.ErrorContains(t, err, "networkPolicy.rules must list at least one rule")
				return
			}
			require.NoError(t, err)
			require.Equal(t, tt.want, sandbox.NetworkPolicy)
		})
	}
}

func TestSandboxCreateWarmsConnectHost(t *testing.T) {
	t.Setenv(UseLocalDev, "")
	t.Setenv(LocalDevURL, "")
	warmed := make(chan string, 1)
	proxy := httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		warmed <- r.URL.Path
		w.WriteHeader(http.StatusNoContent)
	}))
	defer proxy.Close()
	// Exec sends its requests with http.DefaultClient, so the warm-up must use
	// it too for exec to reuse the connection.
	defaultClient := http.DefaultClient
	http.DefaultClient = proxy.Client()
	defer func() { http.DefaultClient = defaultClient }()
	created := strings.Replace(sandboxJSON, `"id":"sbx-1"`,
		`"id":"sbx-1","connectHost":"`+strings.TrimPrefix(proxy.URL, "https://")+`"`, 1)
	api := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		w.WriteHeader(http.StatusCreated)
		_, _ = w.Write([]byte(created))
	}))
	defer api.Close()
	client, err := NewClient(WithToken("test"), WithBaseURL(api.URL), WithOwnerID("tea-1"))
	require.NoError(t, err)

	_, err = client.Sandboxes.Create(context.Background(), CreateSandboxParams{})
	require.NoError(t, err)

	select {
	case path := <-warmed:
		require.Equal(t, "/warmup", path)
	case <-time.After(time.Minute):
		t.Fatal("Create did not send a warm-up request to the connect host")
	}
}

func TestSandboxName(t *testing.T) {
	named := strings.Replace(sandboxJSON, `"id":"sbx-1"`, `"id":"sbx-1","name":"my-agent"`, 1)
	t.Setenv(UseLocalDev, "")
	t.Setenv(LocalDevURL, "")
	var createBodies []map[string]json.RawMessage
	var listQuery url.Values
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		if r.Method == http.MethodGet {
			listQuery = r.URL.Query()
			// Names repeat, so one name can match several sandboxes.
			_, _ = fmt.Fprintf(w, `[{"cursor":"c1","sandbox":%s},{"cursor":"c2","sandbox":%s}]`,
				named, strings.Replace(named, `"sbx-1"`, `"sbx-2"`, 1))
			return
		}
		var body map[string]json.RawMessage
		require.NoError(t, json.NewDecoder(r.Body).Decode(&body))
		createBodies = append(createBodies, body)
		w.WriteHeader(http.StatusCreated)
		if _, ok := body["name"]; ok {
			_, _ = w.Write([]byte(named))
		} else {
			_, _ = w.Write([]byte(sandboxJSON))
		}
	}))
	defer server.Close()
	client, err := NewClient(WithToken("test"), WithBaseURL(server.URL), WithOwnerID("tea-1"))
	require.NoError(t, err)
	sandboxes := client.Sandboxes
	ctx := context.Background()

	sandbox, err := sandboxes.Create(ctx, CreateSandboxParams{Name: "my-agent"})
	require.NoError(t, err)
	require.Equal(t, "my-agent", sandbox.Name)
	require.JSONEq(t, `"my-agent"`, string(createBodies[0]["name"]))

	sandbox, err = sandboxes.Create(ctx, CreateSandboxParams{})
	require.NoError(t, err)
	require.Empty(t, sandbox.Name)
	require.NotContains(t, createBodies[1], "name")

	page, err := sandboxes.List(ctx, &ListSandboxesOptions{Name: "my-agent"})
	require.NoError(t, err)
	require.Equal(t, "my-agent", listQuery.Get("name"))
	require.Len(t, page.Sandboxes, 2)
	require.Equal(t, "my-agent", page.Sandboxes[1].Name)
}

func TestSandboxSharedFilesystemsCreate(t *testing.T) {
	tests := []struct {
		name   string
		mounts []SharedFilesystemMount
		wire   string
	}{
		{name: "nil omits the field"},
		{name: "one mount", mounts: []SharedFilesystemMount{{Name: "data", MountPath: "/data"}}, wire: `[{"name":"data","mountPath":"/data"}]`},
		{name: "two mounts", mounts: []SharedFilesystemMount{{Name: "data", MountPath: "/data"}, {Name: "logs", MountPath: "/logs"}}, wire: `[{"name":"data","mountPath":"/data"},{"name":"logs","mountPath":"/logs"}]`},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			t.Setenv(UseLocalDev, "")
			t.Setenv(LocalDevURL, "")
			server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				require.Equal(t, "/v1/sandboxes", r.URL.Path)
				var body map[string]json.RawMessage
				require.NoError(t, json.NewDecoder(r.Body).Decode(&body))
				response := sandboxJSON
				if tt.wire == "" {
					require.NotContains(t, body, "sharedFilesystems")
				} else {
					require.JSONEq(t, tt.wire, string(body["sharedFilesystems"]))
					response = sandboxJSON[:len(sandboxJSON)-1] + `,"sharedFilesystems":` + tt.wire + `}`
				}
				w.Header().Set("Content-Type", "application/json")
				w.WriteHeader(http.StatusCreated)
				_, _ = w.Write([]byte(response))
			}))
			defer server.Close()
			client, err := NewClient(WithToken("test"), WithBaseURL(server.URL), WithOwnerID("tea-1"))
			require.NoError(t, err)

			sandbox, err := client.Sandboxes.Create(context.Background(), CreateSandboxParams{SharedFilesystems: tt.mounts})

			require.NoError(t, err)
			require.Equal(t, tt.mounts, sandbox.SharedFilesystems)
		})
	}
}

func TestSnapshotCreateKind(t *testing.T) {
	tests := []struct {
		name string
		kind string
		wire string
	}{
		{"empty omits kind", "", ""},
		{"filesystem", "filesystem", `"filesystem"`},
		{"runtime", "runtime", `"runtime"`},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			t.Setenv(UseLocalDev, "")
			t.Setenv(LocalDevURL, "")
			server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				require.Equal(t, "/v1/sandboxes/sbx-1/snapshots", r.URL.Path)
				require.Equal(t, http.MethodPost, r.Method)
				var body map[string]json.RawMessage
				require.NoError(t, json.NewDecoder(r.Body).Decode(&body))
				if tt.wire == "" {
					require.NotContains(t, body, "kind")
				} else {
					require.JSONEq(t, tt.wire, string(body["kind"]))
				}
				w.Header().Set("Content-Type", "application/json")
				w.WriteHeader(http.StatusAccepted)
				_, _ = w.Write([]byte(`{"id":"snp-1","sandboxGroupId":"sbg-1","sourceSandboxId":"sbx-1","kind":"runtime","status":"creating","plan":"starter","requestedAt":"2026-01-01T00:00:00Z","expiresAt":"2026-01-08T00:00:00Z","ttlSeconds":604800}`))
			}))
			defer server.Close()
			client, err := NewClient(WithToken("test"), WithBaseURL(server.URL), WithOwnerID("tea-1"))
			require.NoError(t, err)
			snapshot, err := client.Sandboxes.Snapshots.Create(context.Background(), "sbx-1", CreateSnapshotParams{Kind: tt.kind})
			require.NoError(t, err)
			require.Equal(t, "snp-1", snapshot.ID)
			require.NotNil(t, snapshot.TTLSeconds)
			require.Equal(t, 604800, *snapshot.TTLSeconds)
		})
	}
}

func TestSnapshotCreateTTLSeconds(t *testing.T) {
	ttl := func(n int) *int { return &n }
	tests := []struct {
		name string
		ttl  *int
		wire string
	}{
		{"nil omits ttlSeconds", nil, ""},
		{"positive value", ttl(3600), "3600"},
		{"zero is sent", ttl(0), "0"},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			t.Setenv(UseLocalDev, "")
			t.Setenv(LocalDevURL, "")
			server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				var body map[string]json.RawMessage
				require.NoError(t, json.NewDecoder(r.Body).Decode(&body))
				if tt.wire == "" {
					require.NotContains(t, body, "ttlSeconds")
				} else {
					require.JSONEq(t, tt.wire, string(body["ttlSeconds"]))
				}
				w.Header().Set("Content-Type", "application/json")
				w.WriteHeader(http.StatusAccepted)
				_, _ = w.Write([]byte(`{"id":"snp-1","sandboxGroupId":"sbg-1","sourceSandboxId":"sbx-1","kind":"runtime","status":"creating","plan":"starter","requestedAt":"2026-01-01T00:00:00Z","expiresAt":"2026-01-08T00:00:00Z"}`))
			}))
			defer server.Close()
			client, err := NewClient(WithToken("test"), WithBaseURL(server.URL), WithOwnerID("tea-1"))
			require.NoError(t, err)

			snapshot, err := client.Sandboxes.Snapshots.Create(context.Background(), "sbx-1", CreateSnapshotParams{TTLSeconds: tt.ttl})

			require.NoError(t, err)
			require.Nil(t, snapshot.TTLSeconds, "the API sent no ttlSeconds")
		})
	}
}

func TestSnapshotTTLSecondsIsZeroWhenTheSnapshotNeverExpires(t *testing.T) {
	t.Setenv(UseLocalDev, "")
	t.Setenv(LocalDevURL, "")
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		w.WriteHeader(http.StatusAccepted)
		_, _ = w.Write([]byte(`{"id":"snp-1","sandboxGroupId":"sbg-1","sourceSandboxId":"sbx-1","kind":"runtime","status":"creating","plan":"starter","requestedAt":"2026-01-01T00:00:00Z","expiresAt":"9999-12-31T23:59:59Z","ttlSeconds":0}`))
	}))
	defer server.Close()
	client, err := NewClient(WithToken("test"), WithBaseURL(server.URL), WithOwnerID("tea-1"))
	require.NoError(t, err)

	snapshot, err := client.Sandboxes.Snapshots.Create(context.Background(), "sbx-1", CreateSnapshotParams{})

	require.NoError(t, err)
	require.NotNil(t, snapshot.TTLSeconds)
	require.Equal(t, 0, *snapshot.TTLSeconds)
}

func TestSandboxRejectsInvalidNetworkPolicy(t *testing.T) {
	t.Setenv(UseLocalDev, "")
	t.Setenv(LocalDevURL, "")
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		t.Error("invalid policy reached the API")
	}))
	defer server.Close()
	client, err := NewClient(WithToken("test"), WithBaseURL(server.URL), WithOwnerID("tea-1"))
	require.NoError(t, err)
	for _, policy := range []NetworkPolicy{
		{Type: "allow-all", Rules: []EgressRule{{Domain: "pypi.org"}}},
		{Type: "deny-all", Rules: []EgressRule{{Domain: "pypi.org"}}},
		{Type: "allow-list", Rules: []EgressRule{{Domain: "pypi.org", Protocol: "http"}}},
		{Type: "unknown"}, {},
	} {
		_, err := client.Sandboxes.Create(context.Background(), CreateSandboxParams{NetworkPolicy: &policy})
		require.Error(t, err)
	}
}

func TestSandboxNetworkPolicyRead(t *testing.T) {
	// Responses may contain historical protocols or omit the default protocol.
	model, err := json.Marshal(map[string]any{
		"id": "sbx-1", "status": "running", "plan": "starter", "region": "oregon",
		"timeoutSeconds": 60, "createdAt": "2026-01-01T00:00:00Z",
		"networkPolicy": map[string]any{"type": "allow-list", "rules": []map[string]string{
			{"domain": "example.com"}, {"domain": "legacy.example.com", "protocol": "http"},
		}},
	})
	require.NoError(t, err)
	t.Setenv(UseLocalDev, "")
	t.Setenv(LocalDevURL, "")
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		if r.URL.Path == "/v1/sandboxes" {
			_, _ = fmt.Fprintf(w, `[{"cursor":"c1","sandbox":%s}]`, model)
		} else {
			_, _ = w.Write(model)
		}
	}))
	defer server.Close()
	client, err := NewClient(WithToken("test"), WithBaseURL(server.URL), WithOwnerID("tea-1"))
	require.NoError(t, err)
	want := NetworkPolicy{Type: "allow-list", Rules: []EgressRule{
		{Domain: "example.com", Protocol: "https"}, {Domain: "legacy.example.com", Protocol: "http"},
	}}
	sandbox, err := client.Sandboxes.FromID(context.Background(), "sbx-1")
	require.NoError(t, err)
	require.Equal(t, want, sandbox.NetworkPolicy)
	page, err := client.Sandboxes.List(context.Background(), nil)
	require.NoError(t, err)
	require.Len(t, page.Sandboxes, 1)
	require.Equal(t, want, page.Sandboxes[0].NetworkPolicy)
}

func TestSandboxGroupSelectionAndManagement(t *testing.T) {
	groupJSON := `{"id":"sbg-1","ownerId":"tea-1","name":"agents","region":"oregon","isDefault":false,"concurrencyLimit":10,"createdAt":"2026-01-01T00:00:00Z","updatedAt":"2026-01-01T00:00:00Z"}`
	mux := http.NewServeMux()
	mux.HandleFunc("POST /v1/sandbox-groups", func(w http.ResponseWriter, r *http.Request) {
		body, _ := io.ReadAll(r.Body)
		require.JSONEq(t, `{"ownerId":"tea-1","name":"agents"}`, string(body))
		w.Header().Set("Content-Type", "application/json")
		w.WriteHeader(http.StatusCreated)
		_, _ = w.Write([]byte(groupJSON))
	})
	mux.HandleFunc("GET /v1/sandbox-groups/sbg-1", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte(groupJSON))
	})
	mux.HandleFunc("PATCH /v1/sandbox-groups/sbg-1", func(w http.ResponseWriter, r *http.Request) {
		body, _ := io.ReadAll(r.Body)
		require.JSONEq(t, `{"concurrencyLimit":200}`, string(body))
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte(groupJSON))
	})
	mux.HandleFunc("GET /v1/sandbox-groups", func(w http.ResponseWriter, r *http.Request) {
		require.Equal(t, "g1", r.URL.Query().Get("cursor"))
		require.Equal(t, "2", r.URL.Query().Get("limit"))
		w.Header().Set("Content-Type", "application/json")
		_, _ = fmt.Fprintf(w, `[{"sandboxGroup":%s,"cursor":"g2"}]`, groupJSON)
	})
	mux.HandleFunc("POST /v1/sandboxes", func(w http.ResponseWriter, r *http.Request) {
		body, _ := io.ReadAll(r.Body)
		require.JSONEq(t, `{"ownerId":"tea-1","sandboxGroupId":"sbg-1"}`, string(body))
		w.Header().Set("Content-Type", "application/json")
		w.WriteHeader(http.StatusCreated)
		_, _ = w.Write([]byte(strings.Replace(sandboxJSON, `"id":`, `"sandboxGroupId":"sbg-1","id":`, 1)))
	})
	mux.HandleFunc("GET /v1/sandboxes", func(w http.ResponseWriter, r *http.Request) {
		require.Equal(t, "sbg-1", r.URL.Query().Get("sandboxGroupId"))
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte(`[]`))
	})
	srv := httptest.NewServer(mux)
	defer srv.Close()
	c, err := NewClient(WithBaseURL(srv.URL), WithToken("t"), WithOwnerID("tea-1"))
	require.NoError(t, err)
	s := c.Sandboxes
	ctx := context.Background()
	g, err := s.CreateGroup(ctx, CreateSandboxGroupParams{Name: "agents"})
	require.NoError(t, err)
	require.Equal(t, "sbg-1", g.ID)
	_, err = s.GetGroup(ctx, g.ID)
	require.NoError(t, err)
	g, err = s.UpdateGroup(ctx, g.ID, 200)
	require.NoError(t, err)
	require.Equal(t, 10, g.ConcurrencyLimit)
	page, err := s.ListGroupsPage(ctx, &ListSandboxGroupsOptions{Cursor: "g1", Limit: 2})
	require.NoError(t, err)
	require.Equal(t, "g2", *page.NextCursor)
	sb, err := s.Create(ctx, CreateSandboxParams{SandboxGroupID: g.ID})
	require.NoError(t, err)
	require.Equal(t, g.ID, sb.SandboxGroupID)
	_, err = s.List(ctx, &ListSandboxesOptions{SandboxGroupID: g.ID})
	require.NoError(t, err)
}

func conflictClient(t *testing.T, code string) *SandboxClient {
	t.Helper()
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		w.WriteHeader(http.StatusConflict)
		_, _ = fmt.Fprintf(w, `{"code":%q,"message":"conflict"}`, code)
	}))
	t.Cleanup(server.Close)
	c, err := NewClient(WithBaseURL(server.URL), WithToken("t"), WithOwnerID("tea-1"))
	require.NoError(t, err)
	return c.Sandboxes
}

type groupCreateOutcome struct {
	Body string
	Err  error
}

func TestSandboxGroupCreate(t *testing.T) {
	tests := []struct {
		name   string
		params CreateSandboxGroupParams
		want   groupCreateOutcome
	}{
		{
			name: "name only",
			params: CreateSandboxGroupParams{
				Name: "agents",
			},
			want: groupCreateOutcome{
				Body: `{"name":"agents","ownerId":"tea-1"}`,
			},
		},
		{
			name: "with region",
			params: CreateSandboxGroupParams{
				Name:   "agents",
				Region: "frankfurt",
			},
			want: groupCreateOutcome{
				Body: `{"name":"agents","ownerId":"tea-1","region":"frankfurt"}`,
			},
		},
		{
			name: "with environment",
			params: CreateSandboxGroupParams{
				Name:          "agents",
				EnvironmentID: "evm-1",
			},
			want: groupCreateOutcome{
				Body: `{"environmentId":"evm-1","name":"agents","ownerId":"tea-1"}`,
			},
		},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			// arrange
			client, gotBody := recordingGroupCreateClient(t)

			// act
			_, err := client.CreateGroup(context.Background(), tt.params)

			// assert
			require.Equal(t, tt.want, groupCreateOutcome{Body: *gotBody, Err: err})
		})
	}
}

func recordingGroupCreateClient(t *testing.T) (*SandboxClient, *string) {
	t.Helper()
	var gotBody string
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		body, _ := io.ReadAll(r.Body)
		var compact bytes.Buffer
		_ = json.Compact(&compact, body)
		gotBody = compact.String()

		writeJSON(w, http.StatusCreated, groupInEnvironmentJSON(""))
	}))
	t.Cleanup(server.Close)

	c, err := NewClient(WithToken("test"), WithBaseURL(server.URL), WithOwnerID("tea-1"))
	require.NoError(t, err)

	return c.Sandboxes, &gotBody
}

func TestSandboxSuspend(t *testing.T) {
	mux := http.NewServeMux()
	mux.HandleFunc("POST /v1/sandboxes/sbx-1/suspend", func(w http.ResponseWriter, r *http.Request) {
		require.Equal(t, "tea-1", r.URL.Query().Get("ownerId"))
		w.WriteHeader(http.StatusAccepted)
	})
	srv := httptest.NewServer(mux)
	defer srv.Close()
	c, err := NewClient(WithBaseURL(srv.URL), WithToken("t"), WithOwnerID("tea-1"))
	require.NoError(t, err)

	require.NoError(t, c.Sandboxes.Suspend(context.Background(), "sbx-1"))
}

func TestSandboxSuspendNotRunning(t *testing.T) {
	c := statusRenderClient(t, http.StatusConflict, "sandbox_not_running", "sandbox is not running")

	err := c.Sandboxes.Suspend(context.Background(), "sbx-1")

	var apiErr *APIError
	require.ErrorAs(t, err, &apiErr)
	require.Equal(t, http.StatusConflict, apiErr.StatusCode)
	require.Equal(t, "sandbox_not_running", apiErr.Code)
	require.Equal(t, "sandbox is not running", apiErr.Message)
	require.ErrorContains(t, err, "suspend sandbox failed with status 409")
}

func TestSandboxGroupDelete(t *testing.T) {
	mux := http.NewServeMux()
	mux.HandleFunc("DELETE /v1/sandbox-groups/sbg-1", func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusNoContent)
	})
	srv := httptest.NewServer(mux)
	defer srv.Close()
	c, err := NewClient(WithBaseURL(srv.URL), WithToken("t"), WithOwnerID("tea-1"))
	require.NoError(t, err)

	require.NoError(t, c.Sandboxes.DeleteGroup(context.Background(), "sbg-1"))
}

func TestSandboxGroupDeleteConflicts(t *testing.T) {
	tests := []struct {
		code string
		want error
	}{
		{code: "default_sandbox_group_not_deletable", want: ErrSandboxGroupDefaultNotDeletable},
		{code: "sandbox_group_suspended", want: ErrSandboxGroupSuspended},
	}
	for _, tt := range tests {
		t.Run(tt.code, func(t *testing.T) {
			err := conflictClient(t, tt.code).DeleteGroup(context.Background(), "sbg-1")

			require.ErrorIs(t, err, tt.want)
		})
	}
}

func TestSandboxGroupDeleteUnknownConflictIsNotTyped(t *testing.T) {
	err := conflictClient(t, "something_else").DeleteGroup(context.Background(), "sbg-1")

	require.ErrorContains(t, err, "409")
	require.NotErrorIs(t, err, ErrSandboxGroupDefaultNotDeletable)
	require.NotErrorIs(t, err, ErrSandboxGroupSuspended)
}

func TestSandboxGroupSetDefault(t *testing.T) {
	groupJSON := `{"id":"sbg-1","ownerId":"tea-1","name":"agents","region":"oregon","isDefault":true,` +
		`"concurrencyLimit":10,"createdAt":"2026-01-01T00:00:00Z","updatedAt":"2026-01-01T00:00:00Z"}`
	mux := http.NewServeMux()
	mux.HandleFunc("POST /v1/sandbox-groups/sbg-1/set-default", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte(groupJSON))
	})
	srv := httptest.NewServer(mux)
	defer srv.Close()
	c, err := NewClient(WithBaseURL(srv.URL), WithToken("t"), WithOwnerID("tea-1"))
	require.NoError(t, err)

	g, err := c.Sandboxes.SetDefaultGroup(context.Background(), "sbg-1")

	require.NoError(t, err)
	require.Equal(t, "sbg-1", g.ID)
	require.True(t, g.IsDefault)
}

func TestSandboxGroupSetDefaultSuspended(t *testing.T) {
	_, err := conflictClient(t, "sandbox_group_suspended").SetDefaultGroup(context.Background(), "sbg-1")

	require.ErrorIs(t, err, ErrSandboxGroupSuspended)
}

func TestSandboxGroupSetDefaultUnknownConflictIsNotTyped(t *testing.T) {
	_, err := conflictClient(t, "something_else").SetDefaultGroup(context.Background(), "sbg-1")

	require.ErrorContains(t, err, "409")
	require.NotErrorIs(t, err, ErrSandboxGroupSuspended)
	require.NotErrorIs(t, err, ErrSandboxGroupDefaultNotDeletable)
}

type groupEnvironmentStub struct {
	environmentID string
	groupStatus   int
	addStatus     int
	deleteStatus  int
}

type recordedRequest struct {
	Method string
	Path   string
	Body   any
}

type groupEnvironmentOutcome struct {
	Requests      []recordedRequest
	EnvironmentID string
	ErrorStatus   int
}

func TestSandboxGroupSetEnvironment(t *testing.T) {
	tests := []struct {
		name          string
		stub          groupEnvironmentStub
		environmentID string
		want          groupEnvironmentOutcome
	}{
		{
			name: "into an environment",
			stub: groupEnvironmentStub{
				groupStatus: http.StatusOK,
				addStatus:   http.StatusCreated,
			},
			environmentID: "evm-1",
			want: groupEnvironmentOutcome{
				Requests: []recordedRequest{
					{
						Method: "POST",
						Path:   "/v1/environments/evm-1/resources",
						Body: map[string]any{
							"resourceIds": []any{
								"sbg-1",
							},
						},
					},
					{
						Method: "GET",
						Path:   "/v1/sandbox-groups/sbg-1",
					},
				},
				EnvironmentID: "evm-1",
			},
		},
		{
			name: "into an environment when the API answers 200",
			stub: groupEnvironmentStub{
				groupStatus: http.StatusOK,
				addStatus:   http.StatusOK,
			},
			environmentID: "evm-1",
			want: groupEnvironmentOutcome{
				Requests: []recordedRequest{
					{
						Method: "POST",
						Path:   "/v1/environments/evm-1/resources",
						Body: map[string]any{
							"resourceIds": []any{
								"sbg-1",
							},
						},
					},
					{
						Method: "GET",
						Path:   "/v1/sandbox-groups/sbg-1",
					},
				},
				EnvironmentID: "evm-1",
			},
		},
		{
			name: "empty environment ID",
			stub: groupEnvironmentStub{
				groupStatus: http.StatusOK,
				addStatus:   http.StatusCreated,
			},
			environmentID: "",
			want: groupEnvironmentOutcome{
				Requests:    []recordedRequest{},
				ErrorStatus: -1,
			},
		},
		{
			name: "to another environment",
			stub: groupEnvironmentStub{
				environmentID: "evm-1",
				groupStatus:   http.StatusOK,
				addStatus:     http.StatusCreated,
			},
			environmentID: "evm-2",
			want: groupEnvironmentOutcome{
				Requests: []recordedRequest{
					{
						Method: "POST",
						Path:   "/v1/environments/evm-2/resources",
						Body: map[string]any{
							"resourceIds": []any{
								"sbg-1",
							},
						},
					},
					{
						Method: "GET",
						Path:   "/v1/sandbox-groups/sbg-1",
					},
				},
				EnvironmentID: "evm-2",
			},
		},
		{
			name: "unknown group or environment",
			stub: groupEnvironmentStub{
				groupStatus: http.StatusOK,
				addStatus:   http.StatusNotFound,
			},
			environmentID: "evm-1",
			want: groupEnvironmentOutcome{
				Requests: []recordedRequest{
					{
						Method: "POST",
						Path:   "/v1/environments/evm-1/resources",
						Body: map[string]any{
							"resourceIds": []any{
								"sbg-1",
							},
						},
					},
				},
				ErrorStatus: http.StatusNotFound,
			},
		},
		{
			name: "protected environment without admin",
			stub: groupEnvironmentStub{
				groupStatus: http.StatusOK,
				addStatus:   http.StatusForbidden,
			},
			environmentID: "evm-1",
			want: groupEnvironmentOutcome{
				Requests: []recordedRequest{
					{
						Method: "POST",
						Path:   "/v1/environments/evm-1/resources",
						Body: map[string]any{
							"resourceIds": []any{
								"sbg-1",
							},
						},
					},
				},
				ErrorStatus: http.StatusForbidden,
			},
		},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			// arrange
			client, requests := groupEnvironmentClient(t, tt.stub)

			// act
			group, err := client.SetGroupEnvironment(context.Background(), "sbg-1", tt.environmentID)

			// assert
			got := groupEnvironmentOutcome{
				Requests:      *requests,
				EnvironmentID: environmentOf(group),
				ErrorStatus:   apiErrorStatus(err),
			}
			require.Equal(t, tt.want, got)
		})
	}
}

func TestSandboxGroupClearEnvironment(t *testing.T) {
	tests := []struct {
		name string
		stub groupEnvironmentStub
		want groupEnvironmentOutcome
	}{
		{
			name: "in an environment",
			stub: groupEnvironmentStub{
				environmentID: "evm-1",
				groupStatus:   http.StatusOK,
				deleteStatus:  http.StatusNoContent,
			},
			want: groupEnvironmentOutcome{
				Requests: []recordedRequest{
					{
						Method: "GET",
						Path:   "/v1/sandbox-groups/sbg-1",
					},
					{
						Method: "DELETE",
						Path:   "/v1/environments/evm-1/resources?resourceIds=sbg-1",
					},
					{
						Method: "GET",
						Path:   "/v1/sandbox-groups/sbg-1",
					},
				},
			},
		},
		{
			name: "not in an environment",
			stub: groupEnvironmentStub{
				groupStatus:  http.StatusOK,
				deleteStatus: http.StatusNoContent,
			},
			want: groupEnvironmentOutcome{
				Requests: []recordedRequest{
					{
						Method: "GET",
						Path:   "/v1/sandbox-groups/sbg-1",
					},
				},
			},
		},
		{
			name: "unknown group",
			stub: groupEnvironmentStub{
				groupStatus: http.StatusNotFound,
			},
			want: groupEnvironmentOutcome{
				Requests: []recordedRequest{
					{
						Method: "GET",
						Path:   "/v1/sandbox-groups/sbg-1",
					},
				},
				ErrorStatus: http.StatusNotFound,
			},
		},
		{
			name: "protected environment without admin",
			stub: groupEnvironmentStub{
				environmentID: "evm-1",
				groupStatus:   http.StatusOK,
				deleteStatus:  http.StatusForbidden,
			},
			want: groupEnvironmentOutcome{
				Requests: []recordedRequest{
					{
						Method: "GET",
						Path:   "/v1/sandbox-groups/sbg-1",
					},
					{
						Method: "DELETE",
						Path:   "/v1/environments/evm-1/resources?resourceIds=sbg-1",
					},
				},
				ErrorStatus: http.StatusForbidden,
			},
		},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			// arrange
			client, requests := groupEnvironmentClient(t, tt.stub)

			// act
			group, err := client.ClearGroupEnvironment(context.Background(), "sbg-1")

			// assert
			got := groupEnvironmentOutcome{
				Requests:      *requests,
				EnvironmentID: environmentOf(group),
				ErrorStatus:   apiErrorStatus(err),
			}
			require.Equal(t, tt.want, got)
		})
	}
}

func groupEnvironmentClient(t *testing.T, stub groupEnvironmentStub) (*SandboxClient, *[]recordedRequest) {
	t.Helper()
	environmentID := stub.environmentID
	requests := []recordedRequest{}
	record := func(r *http.Request) {
		var body any
		_ = json.NewDecoder(r.Body).Decode(&body)
		requests = append(requests, recordedRequest{
			Method: r.Method,
			Path:   r.URL.RequestURI(),
			Body:   body,
		})
	}

	mux := http.NewServeMux()
	mux.HandleFunc("GET /v1/sandbox-groups/sbg-1", func(w http.ResponseWriter, r *http.Request) {
		record(r)
		if stub.groupStatus != http.StatusOK {
			writeJSON(w, stub.groupStatus, `{"message":"sandbox group not found"}`)
			return
		}
		writeJSON(w, http.StatusOK, groupInEnvironmentJSON(environmentID))
	})
	mux.HandleFunc("POST /v1/environments/{id}/resources", func(w http.ResponseWriter, r *http.Request) {
		record(r)
		if stub.addStatus >= http.StatusMultipleChoices {
			writeJSON(w, stub.addStatus, `{"message":"add failed"}`)
			return
		}
		environmentID = r.PathValue("id")
		writeJSON(w, stub.addStatus, environmentJSON(environmentID))
	})
	mux.HandleFunc("DELETE /v1/environments/{id}/resources", func(w http.ResponseWriter, r *http.Request) {
		record(r)
		if stub.deleteStatus != http.StatusNoContent {
			writeJSON(w, stub.deleteStatus, `{"message":"remove failed"}`)
			return
		}
		environmentID = ""
		w.WriteHeader(http.StatusNoContent)
	})
	server := httptest.NewServer(mux)
	t.Cleanup(server.Close)

	c, err := NewClient(WithToken("test"), WithBaseURL(server.URL), WithOwnerID("tea-1"))
	require.NoError(t, err)

	return c.Sandboxes, &requests
}

func environmentJSON(environmentID string) string {
	return fmt.Sprintf(`{"id":%q,"name":"production","projectId":"prj-1","protectedStatus":"unprotected",`+
		`"networkIsolationEnabled":false,"serviceIds":[],"databasesIds":[],"redisIds":[],"envGroupIds":[]}`,
		environmentID)
}

func groupInEnvironmentJSON(environmentID string) string {
	environment := ""
	if environmentID != "" {
		environment = fmt.Sprintf(`,"environmentId":%q`, environmentID)
	}
	return `{"id":"sbg-1","ownerId":"tea-1","name":"agents","region":"oregon","isDefault":false,` +
		`"concurrencyLimit":10,"createdAt":"2026-01-01T00:00:00Z","updatedAt":"2026-01-01T00:00:00Z"` +
		environment + `}`
}

func environmentOf(group *SandboxGroup) string {
	if group == nil || group.EnvironmentID == nil {
		return ""
	}
	return *group.EnvironmentID
}

func apiErrorStatus(err error) int {
	if err == nil {
		return 0
	}
	var apiErr *APIError
	if !errors.As(err, &apiErr) {
		return -1
	}
	return apiErr.StatusCode
}

func firstExecError(ctx context.Context, s *SandboxClient) error {
	for _, err := range s.Exec(ctx, "sbx-1", "echo hi") {
		if err != nil {
			return err
		}
	}
	return nil
}

func TestSuspendedGroupErrorFromEverySandboxCall(t *testing.T) {
	tests := map[string]func(s *SandboxClient, ctx context.Context, dir string) error{
		"Create": func(s *SandboxClient, ctx context.Context, _ string) error {
			_, err := s.Create(ctx, CreateSandboxParams{})
			return err
		},
		"Create from snapshot": func(s *SandboxClient, ctx context.Context, _ string) error {
			_, err := s.Create(ctx, CreateSandboxParams{SnapshotID: "snap-1"})
			return err
		},
		"Create from image": func(s *SandboxClient, ctx context.Context, _ string) error {
			_, err := s.Create(ctx, CreateSandboxParams{Image: "python"})
			return err
		},
		"Snapshots.Create": func(s *SandboxClient, ctx context.Context, _ string) error {
			_, err := s.Snapshots.Create(ctx, "sbx-1", CreateSnapshotParams{})
			return err
		},
		"Images.Import": func(s *SandboxClient, ctx context.Context, _ string) error {
			_, err := s.Images.Import(ctx, "sbg-1", ImportImageParams{Name: "python", Source: "python:3.13"})
			return err
		},
		"CreateGroup": func(s *SandboxClient, ctx context.Context, _ string) error {
			_, err := s.CreateGroup(ctx, CreateSandboxGroupParams{})
			return err
		},
		"DeleteGroup": func(s *SandboxClient, ctx context.Context, _ string) error {
			return s.DeleteGroup(ctx, "sbg-1")
		},
		"SetDefaultGroup": func(s *SandboxClient, ctx context.Context, _ string) error {
			_, err := s.SetDefaultGroup(ctx, "sbg-1")
			return err
		},
		"Exec": func(s *SandboxClient, ctx context.Context, _ string) error {
			return firstExecError(ctx, s)
		},
		"CopyTo": func(s *SandboxClient, ctx context.Context, dir string) error {
			local := filepath.Join(dir, "hello.txt")
			if err := os.WriteFile(local, []byte("hi"), 0o600); err != nil {
				return err
			}
			return s.CopyTo(ctx, "sbx-1", local, "/app/hello.txt")
		},
		"CopyFrom": func(s *SandboxClient, ctx context.Context, dir string) error {
			_, err := s.CopyFrom(ctx, "sbx-1", "/app/hello.txt", filepath.Join(dir, "out.txt"))
			return err
		},
	}
	for name, call := range tests {
		t.Run(name, func(t *testing.T) {
			err := call(conflictClient(t, "sandbox_group_suspended"), context.Background(), t.TempDir())

			require.ErrorIs(t, err, ErrSandboxGroupSuspended)
		})
	}
}

func TestSandboxGetExecution(t *testing.T) {
	t.Setenv(UseLocalDev, "")
	t.Setenv(LocalDevURL, "")
	records := []string{
		`{"id":"exe-1","sandboxId":"sbx-1","type":"runs","operation":"stream","userId":"usr-1","startedAt":"2026-01-01T01:00:00Z","command":"sleep 60"}`,
		`{"id":"exe-1","sandboxId":"sbx-1","type":"runs","operation":"stream","userId":"usr-1","startedAt":"2026-01-01T01:00:00Z","stoppedAt":"2026-01-01T01:00:01Z","exitCode":-1}`,
	}
	var calls atomic.Int32
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		require.Equal(t, http.MethodGet, r.Method)
		require.Equal(t, "/v1/sandboxes/sbx-1/execs/exe-1", r.URL.Path)
		require.Equal(t, "tea-1", r.URL.Query().Get("ownerId"))
		writeJSON(w, http.StatusOK, records[calls.Add(1)-1])
	}))
	t.Cleanup(server.Close)
	c, err := NewClient(WithBaseURL(server.URL), WithToken("t"), WithOwnerID("tea-1"))
	require.NoError(t, err)

	running, err := c.Sandboxes.GetExecution(t.Context(), "sbx-1", "exe-1")
	require.NoError(t, err)
	require.Equal(t, &SandboxExecutionRecord{
		ID:        "exe-1",
		SandboxID: "sbx-1",
		Type:      "runs",
		Operation: "stream",
		UserID:    "usr-1",
		Command:   "sleep 60",
		StartedAt: time.Date(2026, 1, 1, 1, 0, 0, 0, time.UTC),
	}, running)

	stopped, err := c.Sandboxes.GetExecution(t.Context(), "sbx-1", "exe-1")
	require.NoError(t, err)
	require.Equal(t, time.Date(2026, 1, 1, 1, 0, 1, 0, time.UTC), *stopped.StoppedAt)
	require.Equal(t, -1, *stopped.ExitCode)
	require.Empty(t, stopped.Command)
}

func TestSandboxGetExecutionNotFound(t *testing.T) {
	t.Setenv(UseLocalDev, "")
	t.Setenv(LocalDevURL, "")
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Render-Request-Id", "req-get")
		writeJSON(w, http.StatusNotFound, `{"message":"not found"}`)
	}))
	t.Cleanup(server.Close)
	c, err := NewClient(WithBaseURL(server.URL), WithToken("t"), WithOwnerID("tea-1"))
	require.NoError(t, err)

	_, err = c.Sandboxes.GetExecution(t.Context(), "sbx-1", "exe-1")
	require.NotErrorIs(t, err, ErrSandboxNotFound)
	var apiErr *APIError
	require.ErrorAs(t, err, &apiErr)
	require.Equal(t, http.StatusNotFound, apiErr.StatusCode)
	require.Equal(t, "req-get", apiErr.RequestID)
}

func TestSandboxRm(t *testing.T) {
	for _, recursive := range []bool{false, true} {
		t.Run(fmt.Sprint(recursive), func(t *testing.T) {
			dir := t.TempDir()
			target := filepath.Join(dir, "-a 'quoted' $(touch injected); *\nfile")
			require.NoError(t, os.Mkdir(target, 0755))
			require.NoError(t, os.WriteFile(filepath.Join(target, "child"), []byte("data"), 0600))
			requests := 0
			client := newSandboxTestClient(t, func(w http.ResponseWriter, r *http.Request) {
				requests++
				var body struct {
					Command string `json:"command"`
				}
				require.NoError(t, json.NewDecoder(r.Body).Decode(&body))
				cmd := exec.Command("bash", "-c", body.Command)
				cmd.Dir = dir
				var stderr bytes.Buffer
				cmd.Stderr = &stderr
				err := cmd.Run()
				code := 0
				if err != nil {
					var exit *exec.ExitError
					require.ErrorAs(t, err, &exit)
					code = exit.ExitCode()
				}
				data, err := json.Marshal(map[string]string{"stream": "stderr", "data": stderr.String()})
				require.NoError(t, err)
				w.Header().Set("Content-Type", "text/event-stream")
				_, _ = fmt.Fprintf(w, "event: output\ndata: %s\n\nevent: exit\ndata: {\"exit_code\":%d}\n\n", data, code)
			})
			ctx := context.Background()
			var opts *SandboxRmOptions
			if recursive {
				opts = &SandboxRmOptions{Recursive: true}
			}
			require.NoError(t, os.WriteFile(filepath.Join(dir, "-file"), []byte("data"), 0600))
			require.NoError(t, client.Rm(ctx, "sbx-1", "-file", nil))
			require.NoFileExists(t, filepath.Join(dir, "-file"))
			require.NoError(t, os.Symlink(target, filepath.Join(dir, "link")))
			require.NoError(t, client.Rm(ctx, "sbx-1", "link", &SandboxRmOptions{Recursive: true}))
			require.FileExists(t, filepath.Join(target, "child"))
			_, linkErr := os.Lstat(filepath.Join(dir, "link"))
			require.ErrorIs(t, linkErr, os.ErrNotExist)
			err := client.Rm(ctx, "sbx-1", filepath.Base(target), opts)
			if recursive {
				require.NoError(t, err)
				require.NoDirExists(t, target)
			} else {
				require.ErrorIs(t, err, ErrSandboxExec)
				require.DirExists(t, target)
			}
			require.NoFileExists(t, filepath.Join(dir, "injected"))
			require.ErrorIs(t, client.Rm(ctx, "sbx-1", filepath.Join(dir, "missing"), nil), ErrSandboxExec)
			count := requests
			for _, path := range []string{"", "bad\x00path"} {
				require.ErrorIs(t, client.Rm(ctx, "sbx-1", path, nil), ErrSandboxExec)
			}
			require.Equal(t, count, requests)
		})
	}
}
