package render

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"testing"

	"github.com/stretchr/testify/require"
)

func TestSandboxFileOperations(t *testing.T) {
	dir := t.TempDir()
	tools := filepath.Join(dir, "bin")
	require.NoError(t, os.Mkdir(tools, 0755))
	for _, tool := range []string{"stat", "find", "mv"} {
		name := tool
		if runtime.GOOS == "darwin" {
			name = "g" + name
		}
		binary, err := exec.LookPath(name)
		if err != nil {
			t.Skip("GNU stat, find and mv are required")
		}
		require.NoError(t, os.Symlink(binary, filepath.Join(tools, tool)))
	}
	requests := 0
	client := newSandboxTestClient(t, func(w http.ResponseWriter, r *http.Request) {
		requests++
		var body struct {
			Command string `json:"command"`
		}
		require.NoError(t, json.NewDecoder(r.Body).Decode(&body))
		cmd := exec.Command("bash", "-c", body.Command)
		cmd.Dir = dir
		cmd.Env = append(os.Environ(), "PATH="+tools+string(os.PathListSeparator)+os.Getenv("PATH"))
		var stdout, stderr bytes.Buffer
		cmd.Stdout, cmd.Stderr = &stdout, &stderr
		code := 0
		if err := cmd.Run(); err != nil {
			var exit *exec.ExitError
			require.ErrorAs(t, err, &exit)
			code = exit.ExitCode()
		}
		w.Header().Set("Content-Type", "text/event-stream")
		for _, output := range []map[string]string{{"stream": "stdout", "data": stdout.String()}, {"stream": "stderr", "data": stderr.String()}} {
			data, err := json.Marshal(output)
			require.NoError(t, err)
			_, _ = fmt.Fprintf(w, "event: output\ndata: %s\n\n", data)
		}
		_, _ = fmt.Fprintf(w, "event: exit\ndata: {\"exit_code\":%d}\n\n", code)
	})
	ctx := context.Background()
	_, err := client.Stat(ctx, "sbx-1", "-")
	require.ErrorIs(t, err, ErrSandboxExec)
	require.NoError(t, os.WriteFile(filepath.Join(dir, "-"), []byte("hello"), 0600))
	dashInfo, err := client.Stat(ctx, "sbx-1", "-")
	require.NoError(t, err)
	require.Equal(t, "file", dashInfo.Type)
	require.EqualValues(t, 5, dashInfo.Size)
	name := "-dir '$(touch injected)'\n雪"
	folder := filepath.Join(dir, name)
	require.NoError(t, os.Mkdir(folder, 0755))
	file := filepath.Join(folder, ".hidden\n雪")
	require.NoError(t, os.WriteFile(file, []byte("hello"), 0600))
	require.NoError(t, os.Mkdir(filepath.Join(folder, "nested"), 0755))
	require.NoError(t, os.Symlink("missing", filepath.Join(folder, "broken")))
	require.NoError(t, os.Symlink(folder, filepath.Join(dir, "folder-link")))
	info, err := client.Stat(ctx, "sbx-1", file)
	require.NoError(t, err)
	require.Equal(t, "file", info.Type)
	require.EqualValues(t, 5, info.Size)
	require.EqualValues(t, 0100000, info.Mode&0170000)
	localInfo, err := os.Stat(file)
	require.NoError(t, err)
	require.Equal(t, localInfo.ModTime().Unix(), info.ModifiedAt.Unix())
	for path, kind := range map[string]string{folder: "directory", filepath.Join(folder, "broken"): "symlink", "folder-link/": "symlink"} {
		info, err := client.Stat(ctx, "sbx-1", path)
		require.NoError(t, err)
		require.Equal(t, kind, info.Type)
	}
	for _, path := range []string{name, "folder-link"} {
		entries, err := client.Listdir(ctx, "sbx-1", path)
		require.NoError(t, err)
		require.ElementsMatch(t, []string{".hidden\n雪", "nested", "broken"}, entries)
	}
	entries, err := client.Listdir(ctx, "sbx-1", filepath.Join(folder, "nested"))
	require.NoError(t, err)
	require.Empty(t, entries)
	destination := "-renamed '$(touch injected)'\n雪"
	require.NoError(t, os.WriteFile(filepath.Join(dir, destination), []byte("old"), 0600))
	require.NoError(t, client.Rename(ctx, "sbx-1", file, destination))
	require.NoFileExists(t, file)
	data, err := os.ReadFile(filepath.Join(dir, destination))
	require.NoError(t, err)
	require.Equal(t, "hello", string(data))
	require.ErrorIs(t, client.Rename(ctx, "sbx-1", destination, folder), ErrSandboxExec)
	_, err = client.Stat(ctx, "sbx-1", "missing")
	require.ErrorIs(t, err, ErrSandboxExec)
	for _, path := range []string{destination, "missing"} {
		_, err = client.Listdir(ctx, "sbx-1", path)
		require.ErrorIs(t, err, ErrSandboxExec)
	}
	require.ErrorIs(t, client.Rename(ctx, "sbx-1", "missing", "new"), ErrSandboxExec)
	count := requests
	for _, path := range []string{"", "bad\x00path"} {
		_, err = client.Stat(ctx, "sbx-1", path)
		require.ErrorIs(t, err, ErrSandboxExec)
		_, err = client.Listdir(ctx, "sbx-1", path)
		require.ErrorIs(t, err, ErrSandboxExec)
		require.ErrorIs(t, client.Rename(ctx, "sbx-1", path, "new"), ErrSandboxExec)
		require.ErrorIs(t, client.Rename(ctx, "sbx-1", "old", path), ErrSandboxExec)
	}
	require.Equal(t, count, requests)
	require.NoFileExists(t, filepath.Join(dir, "injected"))
}

func TestSandboxFileMalformedOutput(t *testing.T) {
	client := newSandboxTestClient(t, func(w http.ResponseWriter, r *http.Request) {
		_, _ = fmt.Fprint(w, "event: output\ndata: {\"stream\":\"stdout\",\"data\":\"invalid\"}\n\nevent: exit\ndata: {\"exit_code\":0}\n\n")
	})
	_, err := client.Stat(context.Background(), "sbx-1", "path")
	require.ErrorIs(t, err, ErrSandboxExec)
	require.True(t, strings.Contains(err.Error(), "malformed"))
	_, err = client.Listdir(context.Background(), "sbx-1", "path")
	require.ErrorIs(t, err, ErrSandboxExec)
	require.ErrorContains(t, err, "malformed")
}
