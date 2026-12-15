package skill_test

import (
	"os"
	"path/filepath"
	"testing"

	"github.com/scylladb/argus/cli/internal/skill"
	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"
)

func TestInstall_WritesTheSkillTree(t *testing.T) {
	t.Parallel()
	dir := t.TempDir()

	path, err := skill.Install(dir, false)
	require.NoError(t, err)

	assert.Equal(t, filepath.Join(dir, skill.Name), path)
	written, err := os.ReadFile(filepath.Join(path, "SKILL.md"))
	require.NoError(t, err)
	assert.Equal(t, skill.Markdown(), written)
	assert.FileExists(t, filepath.Join(path, "references", "commands.md"))
}

func TestInstall_RefusesAnExistingSkillWithoutForce(t *testing.T) {
	t.Parallel()
	dir := t.TempDir()
	existing := filepath.Join(dir, skill.Name)
	require.NoError(t, os.MkdirAll(existing, 0o755))
	require.NoError(t, os.WriteFile(filepath.Join(existing, "SKILL.md"), []byte("local edit"), 0o600))

	_, err := skill.Install(dir, false)
	require.Error(t, err)

	kept, err := os.ReadFile(filepath.Join(existing, "SKILL.md"))
	require.NoError(t, err)
	assert.Equal(t, "local edit", string(kept))
}

func TestInstall_ForceReplacesTheExistingSkill(t *testing.T) {
	t.Parallel()
	dir := t.TempDir()
	existing := filepath.Join(dir, skill.Name)
	require.NoError(t, os.MkdirAll(existing, 0o755))
	require.NoError(t, os.WriteFile(filepath.Join(existing, "stale.md"), []byte("stale"), 0o600))

	path, err := skill.Install(dir, true)
	require.NoError(t, err)

	written, err := os.ReadFile(filepath.Join(path, "SKILL.md"))
	require.NoError(t, err)
	assert.Equal(t, skill.Markdown(), written)
	assert.NoFileExists(t, filepath.Join(path, "stale.md"))
}

func TestInstall_LeavesNoStagingDirectoryBehind(t *testing.T) {
	t.Parallel()
	dir := t.TempDir()

	_, err := skill.Install(dir, false)
	require.NoError(t, err)
	_, err = skill.Install(dir, true)
	require.NoError(t, err)

	entries, err := os.ReadDir(dir)
	require.NoError(t, err)
	require.Len(t, entries, 1)
	assert.Equal(t, skill.Name, entries[0].Name())
}

func TestInstall_CreatesAMissingSkillsDirectory(t *testing.T) {
	t.Parallel()
	dir := filepath.Join(t.TempDir(), "nested", "skills")

	path, err := skill.Install(dir, false)
	require.NoError(t, err)
	assert.FileExists(t, filepath.Join(path, "SKILL.md"))
}
