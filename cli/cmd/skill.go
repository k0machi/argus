package cmd

import (
	"fmt"

	"github.com/spf13/cobra"

	"github.com/scylladb/argus/cli/internal/skill"
)

var skillCmd = &cobra.Command{
	Use:   "skill",
	Short: "Install the agent Skill that teaches an AI harness to use this CLI",
	Long: `The using-argus-cli Skill tells an AI agent (Claude Code or another harness)
how to read and change Argus through this CLI. It ships inside the binary, so it
matches this version's commands.`,
	PersistentPreRunE: func(_ *cobra.Command, _ []string) error { return nil },
}

var skillInstallCmd = &cobra.Command{
	Use:         "install",
	Annotations: map[string]string{SkipAuthRetryAnnotation: "true"},
	Short:       "Write the Skill into a skills directory (default ~/.claude/skills)",
	Args:        cobra.NoArgs,
	RunE: func(cmd *cobra.Command, _ []string) error {
		cmd.SilenceUsage = true
		dir, _ := cmd.Flags().GetString("dir")
		force, _ := cmd.Flags().GetBool("force")
		if dir == "" {
			var err error
			if dir, err = skill.DefaultDir(); err != nil {
				return err
			}
		}
		path, err := skill.Install(dir, force)
		if err != nil {
			return err
		}
		_, err = fmt.Fprintf(cmd.OutOrStdout(), "Installed the %s skill at %s\n", skill.Name, path)
		return err
	},
}

var skillPrintCmd = &cobra.Command{
	Use:         "print",
	Annotations: map[string]string{SkipAuthRetryAnnotation: "true"},
	Short:       "Write the Skill's SKILL.md to stdout",
	Long: `Write the Skill's SKILL.md to stdout, for a harness that reads its
instructions from an AGENTS.md file or a system prompt.`,
	Args: cobra.NoArgs,
	RunE: func(cmd *cobra.Command, _ []string) error {
		cmd.SilenceUsage = true
		_, err := cmd.OutOrStdout().Write(skill.Markdown())
		return err
	},
}

func init() {
	skillInstallCmd.Flags().String("dir", "", "skills directory to install into (default ~/.claude/skills)")
	skillInstallCmd.Flags().Bool("force", false, "replace an installed copy of the skill")
	skillCmd.AddCommand(skillInstallCmd, skillPrintCmd)
	rootCmd.AddCommand(skillCmd)
}
