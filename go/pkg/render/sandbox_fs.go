package render

import (
	"context"
	"fmt"
	"strconv"
	"strings"
	"time"
)

// SandboxFileStat is metadata for a sandbox path without following its final symlink.
type SandboxFileStat struct {
	// Type is file, directory, symlink, or other.
	Type string
	// Size is in bytes.
	Size int64
	// Mode contains Unix permission and file-type bits.
	Mode uint32
	// ModifiedAt has whole-second precision.
	ModifiedAt time.Time
}

func quoteSandboxFilePath(path string) (string, error) {
	if path == "" || strings.ContainsRune(path, 0) {
		return "", fmt.Errorf("%w: path must be non-empty and contain no null bytes", ErrSandboxExec)
	}
	return "'" + strings.ReplaceAll(path, "'", "'\\''") + "'", nil
}

func (s *SandboxClient) fileCommand(ctx context.Context, sandboxID, command string) (string, error) {
	var stdout, stderr strings.Builder
	var exitCode *int
	for event, err := range s.Exec(ctx, sandboxID, command) {
		if err != nil {
			return "", err
		}
		switch event := event.(type) {
		case SandboxExecOutput:
			if event.Stream == "stderr" {
				stderr.WriteString(event.Data)
			} else {
				stdout.WriteString(event.Data)
			}
		case SandboxExecExit:
			exitCode = &event.ExitCode
		}
	}
	if exitCode == nil {
		return "", fmt.Errorf("%w: missing exit event", ErrSandboxExec)
	}
	if *exitCode != 0 {
		return "", fmt.Errorf("%w: sandbox file operation failed (exit code %d): %s", ErrSandboxExec, *exitCode, strings.TrimSpace(stderr.String()))
	}
	return stdout.String(), nil
}

// Stat returns metadata without following the final symlink, including broken links.
// It runs GNU stat through Exec. Relative paths resolve in Exec's initial working
// directory. Trailing slashes are ignored so they do not cause the final symlink
// to be followed. Invalid paths, failed commands and malformed metadata return
// ErrSandboxExec. Request and stream errors are returned unchanged.
// Cancelling ctx closes the stream; the command may continue running.
func (s *SandboxClient) Stat(ctx context.Context, sandboxID, path string) (*SandboxFileStat, error) {
	if _, err := quoteSandboxFilePath(path); err != nil {
		return nil, err
	}
	path = strings.TrimRight(path, "/")
	if path == "" {
		path = "/"
	}
	// GNU stat treats a bare dash as stdin even after --.
	if !strings.HasPrefix(path, "/") {
		path = "./" + path
	}
	quoted, _ := quoteSandboxFilePath(path)
	output, err := s.fileCommand(ctx, sandboxID, "stat --printf='%f %s %Y' -- "+quoted)
	if err != nil {
		return nil, err
	}
	parts := strings.Split(output, " ")
	invalid := fmt.Errorf("%w: sandbox stat returned malformed metadata", ErrSandboxExec)
	if len(parts) != 3 {
		return nil, invalid
	}
	mode, modeErr := strconv.ParseUint(parts[0], 16, 16)
	size, sizeErr := strconv.ParseInt(parts[1], 10, 64)
	modified, timeErr := strconv.ParseInt(parts[2], 10, 64)
	if modeErr != nil || sizeErr != nil || timeErr != nil || size < 0 {
		return nil, invalid
	}
	kind := "other"
	switch mode & 0xf000 {
	case 0x8000:
		kind = "file"
	case 0x4000:
		kind = "directory"
	case 0xa000:
		kind = "symlink"
	}
	return &SandboxFileStat{Type: kind, Size: size, Mode: uint32(mode), ModifiedAt: time.Unix(modified, 0).UTC()}, nil
}

// Listdir lists immediate entry names, including hidden entries, in unspecified order.
// It runs GNU find through Exec. The path must name a directory; a symlink to a
// directory is followed. Relative paths resolve in Exec's initial working directory.
// Names containing newlines are preserved. Invalid paths, failed commands and
// malformed output return ErrSandboxExec. Request and stream errors are returned
// unchanged. Cancelling ctx closes the stream; the command may continue running.
func (s *SandboxClient) Listdir(ctx context.Context, sandboxID, path string) ([]string, error) {
	if _, err := quoteSandboxFilePath(path); err != nil {
		return nil, err
	}
	if !strings.HasPrefix(path, "/") {
		path = "./" + path
	}
	quoted, _ := quoteSandboxFilePath(path)
	command := "if [ -d " + quoted + " ]; then find -H " + quoted + " -mindepth 1 -maxdepth 1 -printf '%f\\0'; else printf '%s\\n' 'Not a directory' >&2; exit 1; fi"
	output, err := s.fileCommand(ctx, sandboxID, command)
	if err != nil {
		return nil, err
	}
	if output == "" {
		return []string{}, nil
	}
	if !strings.HasSuffix(output, "\x00") {
		return nil, fmt.Errorf("%w: sandbox listdir returned malformed output", ErrSandboxExec)
	}
	return strings.Split(strings.TrimSuffix(output, "\x00"), "\x00"), nil
}

// Rename moves a path to the exact destination, replacing a compatible existing path.
// It runs GNU mv -T through Exec. An existing destination directory is not treated
// as a container. Parent directories must exist. Relative paths resolve in Exec's
// initial working directory. Cross-filesystem moves may copy then remove the source
// and are not atomic. Invalid paths and failed commands return ErrSandboxExec.
// Request and stream errors are returned unchanged. Cancelling ctx closes the
// stream; the command may continue running.
func (s *SandboxClient) Rename(ctx context.Context, sandboxID, source, destination string) error {
	src, err := quoteSandboxFilePath(source)
	if err != nil {
		return err
	}
	dst, err := quoteSandboxFilePath(destination)
	if err != nil {
		return err
	}
	_, err = s.fileCommand(ctx, sandboxID, "mv -T -- "+src+" "+dst)
	return err
}
