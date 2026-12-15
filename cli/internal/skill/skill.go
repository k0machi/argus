// Package skill embeds the agent Skill that teaches an AI harness to drive
// Argus through this CLI, and installs it on disk.
package skill

import (
	"embed"
	"errors"
	"fmt"
	"io/fs"
	"os"
	"path/filepath"
)

// Name is the Skill's directory name and its front matter name.
const Name = "using-argus-cli"

//go:embed all:using-argus-cli
var files embed.FS

// ErrExists reports that the Skill directory is already there.
var ErrExists = errors.New("skill already installed")

// Markdown returns the Skill's SKILL.md.
func Markdown() []byte {
	data, err := files.ReadFile(Name + "/SKILL.md")
	if err != nil {
		panic(err)
	}
	return data
}

// DefaultDir is the personal skills directory of Claude Code.
func DefaultDir() (string, error) {
	home, err := os.UserHomeDir()
	if err != nil {
		return "", fmt.Errorf("resolve home directory: %w", err)
	}
	return filepath.Join(home, ".claude", "skills"), nil
}

// Install writes the Skill under dir and returns the Skill's path. It refuses
// an existing Skill directory unless force is set, and then replaces it. The
// Skill is written next to its target first, so a failed write leaves an
// installed copy as it was.
func Install(dir string, force bool) (string, error) {
	target := filepath.Join(dir, Name)
	_, err := os.Stat(target)
	exists := err == nil
	if err != nil && !errors.Is(err, fs.ErrNotExist) {
		return "", fmt.Errorf("stat %s: %w", target, err)
	}
	if exists && !force {
		return "", fmt.Errorf("%w at %s; pass --force to replace it", ErrExists, target)
	}

	if err := os.MkdirAll(dir, 0o755); err != nil {
		return "", fmt.Errorf("create %s: %w", dir, err)
	}
	staging, err := os.MkdirTemp(dir, "."+Name+"-")
	if err != nil {
		return "", fmt.Errorf("create a staging directory in %s: %w", dir, err)
	}
	defer func() { _ = os.RemoveAll(staging) }()

	if err := writeTree(staging); err != nil {
		return "", fmt.Errorf("write skill: %w", err)
	}
	if exists {
		if err := os.RemoveAll(target); err != nil {
			return "", fmt.Errorf("remove %s: %w", target, err)
		}
	}
	if err := os.Rename(filepath.Join(staging, Name), target); err != nil {
		return "", fmt.Errorf("move the skill into %s: %w", target, err)
	}
	return target, nil
}

func writeTree(root string) error {
	return fs.WalkDir(files, Name, func(path string, entry fs.DirEntry, walkErr error) error {
		if walkErr != nil {
			return walkErr
		}
		dest := filepath.Join(root, filepath.FromSlash(path))
		if entry.IsDir() {
			return os.MkdirAll(dest, 0o755)
		}
		data, err := files.ReadFile(path)
		if err != nil {
			return err
		}
		return os.WriteFile(dest, data, 0o644)
	})
}
