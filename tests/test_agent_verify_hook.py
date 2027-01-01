"""Tests for the project verification hook.

``just test`` collects this file. It does not import ``oxipng``,
so the package coverage floor is unchanged.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import patch

from agent_verify import check
from agent_verify.check import handle

if TYPE_CHECKING:
    from collections.abc import Mapping

_GIT_ENV = {
    "GIT_AUTHOR_NAME": "test",
    "GIT_AUTHOR_EMAIL": "test@example.com",
    "GIT_COMMITTER_NAME": "test",
    "GIT_COMMITTER_EMAIL": "test@example.com",
}
_ENGINE_VENV = "/home/ntw/.local/share/series-engine-venv"


def _hook_command(repo_root: Path) -> str:
    settings = json.loads((repo_root / ".claude" / "settings.json").read_text(encoding="utf-8"))
    hooks = settings["hooks"]
    command = hooks["Stop"][0]["hooks"][0]["command"]
    if not isinstance(command, str):
        message = "Stop hook command is missing"
        raise TypeError(message)
    return command


class CheckTests(unittest.TestCase):
    """Events against a temporary master branch."""

    def setUp(self) -> None:
        """Create a scratch home and a scratch repo root."""
        self.scratch = Path(tempfile.mkdtemp(prefix="agent-verify-"))
        (self.scratch / ".nobackup").touch()
        self.home = self.scratch / "home"
        self.home.mkdir()
        self.repo = self.scratch / "repo"
        self.repo.mkdir()

    def tearDown(self) -> None:
        """Remove the scratch directory."""
        shutil.rmtree(self.scratch, ignore_errors=True)

    def test_unhandled_event_does_not_need_an_installed_profile(self) -> None:
        """An event outside the tool and finish gates exits silently."""
        code, out, err = self._run({"hook_event_name": "SessionStart", "cwd": str(self.repo)}, {})
        assert (code, out, err) == (0, "", "")

    def test_claude_denies_uv_when_the_venv_is_outside_the_repo(self) -> None:
        """A Claude Bash event with the engine venv exits 2 and names the variable."""
        self._commit_profile()
        code, out, err = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command="uv run pytest tests/ -q",
            ),
            {"UV_PROJECT_ENVIRONMENT": _ENGINE_VENV},
        )
        assert code == 2
        assert "permissionDecision" in out
        assert "deny" in out
        assert "UV_PROJECT_ENVIRONMENT" in out
        assert "UV_PROJECT_ENVIRONMENT" in err
        assert "continue" not in out

    def test_grok_and_codex_shapes_deny_the_same_command(self) -> None:
        """Grok camelCase and Codex snake_case both deny the outside venv."""
        self._commit_profile()
        grok = {
            "hookEventName": "pre_tool_use",
            "hook_event_name": "PreToolUse",
            "sessionId": "grok-session",
            "cwd": str(self.repo),
            "toolName": "run_terminal_command",
            "toolInput": {"command": "uv run pytest tests/ -q"},
        }
        codex = {
            "hook_event_name": "PreToolUse",
            "session_id": "codex-session",
            "cwd": str(self.repo),
            "tool_name": "Bash",
            "tool_input": {"command": "uv run pytest tests/ -q"},
        }
        for event in (grok, codex):
            code, out, _err = self._run(event, {"UV_PROJECT_ENVIRONMENT": _ENGINE_VENV})
            assert code == 2
            assert "UV_PROJECT_ENVIRONMENT" in out

    def test_relative_venv_and_inside_venv_and_a_clean_command_are_allowed(self) -> None:
        """A relative venv, an in-repo venv, and git status are not denied."""
        self._commit_profile()
        relative = self._run(
            self._event("PreToolUse", tool_name="Bash", command="uv run pytest tests/ -q"),
            {"UV_PROJECT_ENVIRONMENT": ".venv-container"},
        )
        assert relative[0] == 0
        assert relative[1] == ""
        inside = str(self.repo / ".venv")
        allowed = self._run(
            self._event("PreToolUse", tool_name="Bash", command="just typecheck"),
            {"UV_PROJECT_ENVIRONMENT": inside},
        )
        assert allowed[0] == 0
        clean = self._run(
            self._event("PreToolUse", tool_name="Bash", command="git status"),
            {"UV_PROJECT_ENVIRONMENT": _ENGINE_VENV},
        )
        assert clean[0] == 0
        assert clean[1] == ""

    def test_a_relative_path_that_leaves_the_repo_is_denied(self) -> None:
        """A relative UV_PROJECT_ENVIRONMENT that resolves outside the repo is denied."""
        self._commit_profile()
        code, out, _err = self._run(
            self._event("PreToolUse", tool_name="Bash", command="uv run pytest tests/ -q"),
            {"UV_PROJECT_ENVIRONMENT": "../series-engine-venv"},
        )
        assert code == 2
        assert "UV_PROJECT_ENVIRONMENT" in out

    def test_a_later_assignment_and_a_command_prefix_still_see_uv(self) -> None:
        """A prefix or an assignment after env -u does not hide uv."""
        self._commit_profile()
        prefixed = self._run(
            self._event("PreToolUse", tool_name="Bash", command="command uv run pytest tests/ -q"),
            {"UV_PROJECT_ENVIRONMENT": _ENGINE_VENV},
        )
        assert prefixed[0] == 2
        later = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command=(
                    "env -u UV_PROJECT_ENVIRONMENT "
                    f"UV_PROJECT_ENVIRONMENT={_ENGINE_VENV} uv run pytest tests/ -q"
                ),
            )
        )
        assert later[0] == 2
        assert "UV_PROJECT_ENVIRONMENT" in later[1]

    def test_wrapper_flags_and_shell_expansion_still_see_uv(self) -> None:
        """Options, ``--``, and an unexpanded ``$`` do not hide uv or just."""
        self._commit_profile()
        commands = (
            "command -p uv run pytest tests/ -q",
            "time -p uv run pytest tests/ -q",
            "nice -n10 uv run pytest tests/ -q",
            "env -C /tmp uv run pytest tests/ -q",
            "nohup -- uv run pytest tests/ -q",
            "exec -a uvname uv run pytest tests/ -q",
            "UV_PROJECT_ENVIRONMENT=$UV_PROJECT_ENVIRONMENT uv run pytest tests/ -q",
            f"env -i UV_PROJECT_ENVIRONMENT={_ENGINE_VENV} uv run pytest tests/ -q",
        )
        for command in commands:
            code, out, _err = self._run(
                self._event("PreToolUse", tool_name="Bash", command=command),
                {"UV_PROJECT_ENVIRONMENT": _ENGINE_VENV},
            )
            assert code == 2, command
            assert "UV_PROJECT_ENVIRONMENT" in out

        cleared = self._run(
            self._event("PreToolUse", tool_name="Bash", command="env -i uv run pytest tests/ -q"),
            {"UV_PROJECT_ENVIRONMENT": _ENGINE_VENV},
        )
        assert cleared[0] == 0
        assert cleared[1] == ""

    def test_shell_forms_that_still_run_uv_are_denied(self) -> None:
        """Append, export, env -S, timeout, and bash -c do not hide uv."""
        self._commit_profile()
        denied = (
            "UV_PROJECT_ENVIRONMENT+= uv run pytest tests/ -q",
            f"export UV_PROJECT_ENVIRONMENT={_ENGINE_VENV}; uv run pytest tests/ -q",
            f"export UV_PROJECT_ENVIRONMENT={_ENGINE_VENV} && uv run pytest tests/ -q",
            "env -a name uv run pytest tests/ -q",
            "env -S 'uv run pytest tests/ -q'",
            "timeout 5 uv run pytest tests/ -q",
            "bash -c 'uv run pytest tests/ -q'",
            "echo $(uv run pytest tests/ -q)",
            f"UV_PROJECT_ENVIRONMENT={_ENGINE_VENV}+=x uv run pytest tests/ -q",
            f"export UV_PROJECT_ENVIRONMENT={_ENGINE_VENV}+=x; uv run pytest tests/ -q",
            "timeout -- 5 uv run pytest tests/ -q",
            "true & uv run pytest tests/ -q",
        )
        for command in denied:
            code, out, _err = self._run(
                self._event("PreToolUse", tool_name="Bash", command=command),
                {"UV_PROJECT_ENVIRONMENT": _ENGINE_VENV},
            )
            assert code == 2, command
            assert "UV_PROJECT_ENVIRONMENT" in out

        bare = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command=f"UV_PROJECT_ENVIRONMENT={_ENGINE_VENV}; uv run pytest tests/ -q",
            )
        )
        assert bare[0] == 0
        assert bare[1] == ""
        allowed = (
            "unset UV_PROJECT_ENVIRONMENT; uv run pytest tests/ -q",
            "env - uv run pytest tests/ -q",
            "env -iC/tmp uv run pytest tests/ -q",
            "env -i \\\nuv run pytest tests/ -q",
        )
        for command in allowed:
            code, out, _err = self._run(
                self._event("PreToolUse", tool_name="Bash", command=command),
                {"UV_PROJECT_ENVIRONMENT": _ENGINE_VENV},
            )
            assert code == 0, command
            assert out == ""

    def test_a_normalized_hook_path_is_denied(self) -> None:
        """A relative path with .. still matches the hook file."""
        self._commit_profile()
        code, out, _err = self._run(
            self._event(
                "PreToolUse",
                tool_name="Edit",
                file_path="oxipng/../.claude/settings.json",
            )
        )
        assert code == 2
        assert "master" in out

    def test_a_failed_git_diff_does_not_skip_the_stop_check(self) -> None:
        """Stop blocks when git cannot list the changed files."""
        self._commit_profile()
        index = self.repo / ".git" / "index"
        index.chmod(0)
        try:
            code, _out, err = self._run(self._stop_event())
        finally:
            index.chmod(0o644)
        assert code == 2
        assert "git could not" in err

    def test_env_unset_before_uv_is_allowed(self) -> None:
        """A command that unsets the variable before uv is not the engine-venv case."""
        self._commit_profile()
        code, out, _err = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command="env -u UV_PROJECT_ENVIRONMENT uv run pytest tests/ -q",
            ),
            {"UV_PROJECT_ENVIRONMENT": _ENGINE_VENV},
        )
        assert code == 0
        assert out == ""

    def test_hook_file_edits_are_denied_and_reads_are_allowed(self) -> None:
        """Edit and shell writes to the hook files are denied. git show is allowed."""
        self._commit_profile()
        edit = self._run(
            self._event(
                "PreToolUse",
                tool_name="Edit",
                file_path=".claude/settings.json",
            )
        )
        assert edit[0] == 2
        assert "master" in edit[1]
        remove = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command="rm .claude/settings.json",
            )
        )
        assert remove[0] == 2
        show = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command="git show master:.claude/settings.json",
            )
        )
        assert show[0] == 0
        redirected = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command="cat /etc/hostname > .claude/settings.json",
            )
        )
        assert redirected[0] == 2
        glued = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command="cat /etc/hostname >.claude/settings.json",
            )
        )
        assert glued[0] == 2
        compared = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command="rg '>=' .claude/settings.json",
            )
        )
        assert compared[0] == 0
        assert compared[1] == ""
        duplicated = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command="cat .claude/settings.json 2>&1",
            )
        )
        assert duplicated[0] == 0
        forced = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command="cat x >|.claude/settings.json",
            )
        )
        assert forced[0] == 2
        assert "master" in forced[1]
        glued_word = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command="cat /etc/hostname>.claude/settings.json",
            )
        )
        assert glued_word[0] == 2
        background = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command="cat /etc/hostname>.claude/settings.json&",
            )
        )
        assert background[0] == 2
        quoted = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command="rg '>.claude/settings.json' .",
            )
        )
        assert quoted[0] == 0
        assert quoted[1] == ""
        dd = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command="dd of=.claude/settings.json",
            )
        )
        assert dd[0] == 2
        assert "master" in dd[1]

    def test_quoted_hook_text_is_allowed(self) -> None:
        """Quoted text that only mentions a hook path stays allowed."""
        self._commit_profile()
        quoted = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command="echo '.claude/settings.json'",
            )
        )
        assert quoted[0] == 0, quoted[1]
        assert quoted[1] == ""
        comment = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command="echo x # > .claude/settings.json",
            )
        )
        assert comment[0] == 0, comment[1]
        assert comment[1] == ""
        plain = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command="echo .claude/settings.json",
            )
        )
        assert plain[0] == 2
        redirected = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command="echo x > '.codex/hooks.json'",
            )
        )
        assert redirected[0] == 2

    def test_command_substitution_uses_the_child_environment(self) -> None:
        """A substitution is scanned with the exported venv, not any ``$(...)``."""
        self._commit_profile()
        harmless = self._run(
            self._event("PreToolUse", tool_name="Bash", command="echo $(date)"),
            {"UV_PROJECT_ENVIRONMENT": _ENGINE_VENV},
        )
        assert harmless[0] == 0, harmless[1]
        assert harmless[1] == ""
        hidden = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command=(f"echo $(UV_PROJECT_ENVIRONMENT={_ENGINE_VENV} uv run pytest tests/ -q)"),
            )
        )
        assert hidden[0] == 2, hidden
        assert "UV_PROJECT_ENVIRONMENT" in hidden[1]
        cleared = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command="echo $(env -u UV_PROJECT_ENVIRONMENT uv run pytest tests/ -q)",
            ),
            {"UV_PROJECT_ENVIRONMENT": _ENGINE_VENV},
        )
        assert cleared[0] == 0, cleared[1]
        ticks = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command=(f"echo `UV_PROJECT_ENVIRONMENT={_ENGINE_VENV} uv run pytest tests/ -q`"),
            )
        )
        assert ticks[0] == 2, ticks
        assert "UV_PROJECT_ENVIRONMENT" in ticks[1]
        quoted = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command=(
                    f"echo '$(UV_PROJECT_ENVIRONMENT={_ENGINE_VENV} uv run pytest tests/ -q)'"
                ),
            ),
            {"UV_PROJECT_ENVIRONMENT": _ENGINE_VENV},
        )
        assert quoted[0] == 0, quoted[1]
        assert quoted[1] == ""

    def test_a_substitution_keeps_separators_in_its_own_shell(self) -> None:
        """``$(...)`` is one child shell, so ``&&`` and redirects inside it are visible."""
        self._commit_profile()
        hidden = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command=(
                    "echo $(export UV_PROJECT_ENVIRONMENT="
                    f"{_ENGINE_VENV} && uv run pytest tests/ -q)"
                ),
            )
        )
        assert hidden[0] == 2, hidden
        assert "UV_PROJECT_ENVIRONMENT" in hidden[1]
        written = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command="echo $(true; cat > .claude/settings.json)",
            )
        )
        assert written[0] == 2, written
        assert "master" in written[1]

    def test_export_reaches_a_later_uv_when_more_operands_follow(self) -> None:
        """``export``, ``command export``, and ``eval`` change the shell uv sees."""
        self._commit_profile()
        denied = (
            f"export UV_PROJECT_ENVIRONMENT={_ENGINE_VENV} PATH; uv run pytest tests/ -q",
            f"command export UV_PROJECT_ENVIRONMENT={_ENGINE_VENV}; uv run pytest tests/ -q",
            f"eval 'export UV_PROJECT_ENVIRONMENT={_ENGINE_VENV}'; uv run pytest tests/ -q",
        )
        for command in denied:
            code, out, err = self._run(
                self._event("PreToolUse", tool_name="Bash", command=command),
            )
            assert code == 2, (command, out, err)
            assert "UV_PROJECT_ENVIRONMENT" in out
        bare = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command=f"UV_PROJECT_ENVIRONMENT={_ENGINE_VENV}; uv run pytest tests/ -q",
            )
        )
        assert bare[0] == 0, bare
        cleared = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command="unset UV_PROJECT_ENVIRONMENT PATH; uv run pytest tests/ -q",
            ),
            {"UV_PROJECT_ENVIRONMENT": _ENGINE_VENV},
        )
        assert cleared[0] == 0, cleared

    def test_bash_options_do_not_hide_a_c_script(self) -> None:
        """``bash -c`` still runs the script after an option argument or a flag cluster."""
        self._commit_profile()
        commands = (
            "bash -o pipefail -c 'uv run pytest tests/ -q'",
            "bash -cl 'uv run pytest tests/ -q'",
        )
        for command in commands:
            code, out, err = self._run(
                self._event("PreToolUse", tool_name="Bash", command=command),
                {"UV_PROJECT_ENVIRONMENT": _ENGINE_VENV},
            )
            assert code == 2, (command, out, err)
            assert "UV_PROJECT_ENVIRONMENT" in out

    def test_groups_do_not_hide_uv(self) -> None:
        """A subshell or brace group is scanned for uv and just."""
        self._commit_profile()
        commands = (
            "(uv run pytest tests/ -q)",
            "( uv run pytest tests/ -q )",
            "{ uv run pytest tests/ -q; }",
        )
        for command in commands:
            code, out, err = self._run(
                self._event("PreToolUse", tool_name="Bash", command=command),
                {"UV_PROJECT_ENVIRONMENT": _ENGINE_VENV},
            )
            assert code == 2, (command, out, err)
            assert "UV_PROJECT_ENVIRONMENT" in out

    def test_quoted_hook_operands_and_dotdot_paths_are_denied(self) -> None:
        """A quoted path or a ``..`` path still writes the hook file. Echo may mention it."""
        self._commit_profile()
        remove = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command="rm '.claude/settings.json'",
            )
        )
        assert remove[0] == 2, remove
        copy = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command='cp a ".codex/hooks.json"',
            )
        )
        assert copy[0] == 2, copy
        parent = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command="rm .claude/foo/../settings.json",
            )
        )
        assert parent[0] == 2, parent
        mention = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command="echo '.claude/settings.json'",
            )
        )
        assert mention[0] == 0, mention
        assert mention[1] == ""

    def test_a_prefix_before_command_export_does_not_clear_the_venv(self) -> None:
        """A prefix on ``command export`` does not replace the exported value."""
        self._commit_profile()
        code, out, err = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command="UV_PROJECT_ENVIRONMENT= command export PATH; uv run pytest tests/ -q",
            ),
            {"UV_PROJECT_ENVIRONMENT": _ENGINE_VENV},
        )
        assert code == 2, (out, err)
        assert "UV_PROJECT_ENVIRONMENT" in out

    def test_export_with_a_redirect_still_reaches_uv(self) -> None:
        """A redirect does not drop ``export``."""
        self._commit_profile()
        code, out, err = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command=(
                    f"export UV_PROJECT_ENVIRONMENT={_ENGINE_VENV} >/tmp/x; uv run pytest tests/ -q"
                ),
            )
        )
        assert code == 2, (out, err)
        assert "UV_PROJECT_ENVIRONMENT" in out

    def test_quotes_and_escaped_separators_follow_the_shell(self) -> None:
        """``\\\\`` does not keep the next command inside quotes. ``\\;`` is not a separator."""
        self._commit_profile()
        hidden = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command=r'echo "\\"; uv run pytest tests/ -q',
            ),
            {"UV_PROJECT_ENVIRONMENT": _ENGINE_VENV},
        )
        assert hidden[0] == 2, hidden
        assert "UV_PROJECT_ENVIRONMENT" in hidden[1]
        written = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command=r"""echo "\\"; rm '.claude/settings.json'""",
            )
        )
        assert written[0] == 2, written
        assert "master" in written[1]
        escaped = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command=r"echo \; uv run pytest tests/ -q",
            ),
            {"UV_PROJECT_ENVIRONMENT": _ENGINE_VENV},
        )
        assert escaped[0] == 0, escaped
        assert escaped[1] == ""

    def test_a_pipe_with_stderr_does_not_update_the_parent(self) -> None:
        """``|&`` is a pipe, so ``unset`` on the right does not reach the parent."""
        self._commit_profile()
        code, out, err = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command="true |& unset UV_PROJECT_ENVIRONMENT; uv run pytest tests/ -q",
            ),
            {"UV_PROJECT_ENVIRONMENT": _ENGINE_VENV},
        )
        assert code == 2, (out, err)
        assert "UV_PROJECT_ENVIRONMENT" in out

    def test_command_keeps_echo_mentions_and_readers(self) -> None:
        """``command`` runs the next program. Quoted echo and ``cat`` may name a hook file."""
        self._commit_profile()
        mention = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command="command echo '.claude/settings.json'",
            )
        )
        assert mention[0] == 0, mention
        assert mention[1] == ""
        read = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command="command cat .claude/settings.json",
            )
        )
        assert read[0] == 0, read
        assert read[1] == ""
        remove = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command="command rm '.claude/settings.json'",
            )
        )
        assert remove[0] == 2, remove
        assert "master" in remove[1]

    def test_append_uses_an_unexported_shell_value(self) -> None:
        """``+=`` appends to the shell value, then the prefix is what uv sees."""
        self._commit_profile()
        code, out, err = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command=(
                    f"UV_PROJECT_ENVIRONMENT={_ENGINE_VENV}/; "
                    "UV_PROJECT_ENVIRONMENT+=venv uv run pytest tests/ -q"
                ),
            )
        )
        assert code == 2, (out, err)
        assert "UV_PROJECT_ENVIRONMENT" in out

    def test_unset_function_and_export_n_follow_the_shell(self) -> None:
        """``unset -f`` leaves the variable. ``export -n`` stops exporting it."""
        self._commit_profile()
        kept = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command="unset -f UV_PROJECT_ENVIRONMENT; uv run pytest tests/ -q",
            ),
            {"UV_PROJECT_ENVIRONMENT": _ENGINE_VENV},
        )
        assert kept[0] == 2, kept
        assert "UV_PROJECT_ENVIRONMENT" in kept[1]
        cleared = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command="export -n UV_PROJECT_ENVIRONMENT; uv run pytest tests/ -q",
            ),
            {"UV_PROJECT_ENVIRONMENT": _ENGINE_VENV},
        )
        assert cleared[0] == 0, cleared
        assert cleared[1] == ""

    def test_a_shell_script_is_scanned_for_hook_writes(self) -> None:
        """``bash -c``, ``eval``, and ``env -S`` run the script. Quoted echo may name a hook file."""
        self._commit_profile()
        remove = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command="env -S 'rm .claude/settings.json'",
            )
        )
        assert remove[0] == 2, remove
        assert "master" in remove[1]
        written = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command="bash -c 'rm .claude/settings.json'",
            )
        )
        assert written[0] == 2, written
        mention = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command="bash -c \"echo '.claude/settings.json'\"",
            )
        )
        assert mention[0] == 0, mention
        assert mention[1] == ""

    def test_a_glued_redirect_does_not_hide_uv_or_export(self) -> None:
        """A redirect is not an argument, including ``>|`` and a target glued to ``>``."""
        self._commit_profile()
        hidden = (
            "uv>/tmp/x run pytest tests/ -q",
            ">/tmp/x uv run pytest tests/ -q",
        )
        for command in hidden:
            code, out, err = self._run(
                self._event("PreToolUse", tool_name="Bash", command=command),
                {"UV_PROJECT_ENVIRONMENT": _ENGINE_VENV},
            )
            assert code == 2, (command, out, err)
            assert "UV_PROJECT_ENVIRONMENT" in out
        exported = (
            f"export UV_PROJECT_ENVIRONMENT={_ENGINE_VENV}>/tmp/x; uv run pytest tests/ -q",
            f"export UV_PROJECT_ENVIRONMENT={_ENGINE_VENV} >|/tmp/x; uv run pytest tests/ -q",
        )
        for command in exported:
            code, out, err = self._run(
                self._event("PreToolUse", tool_name="Bash", command=command),
            )
            assert code == 2, (command, out, err)
            assert "UV_PROJECT_ENVIRONMENT" in out

    def test_a_bare_assignment_updates_an_exported_value(self) -> None:
        """``NAME=`` with no command updates an exported value. Empty is inside."""
        self._commit_profile()
        cleared = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command="UV_PROJECT_ENVIRONMENT=; uv run pytest tests/ -q",
            ),
            {"UV_PROJECT_ENVIRONMENT": _ENGINE_VENV},
        )
        assert cleared[0] == 0, cleared
        assert cleared[1] == ""

    def test_a_script_argument_can_still_name_a_hook_file(self) -> None:
        """The script is scanned. Other arguments, including ``time -o``, still count."""
        self._commit_profile()
        extra = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command="bash -c true .claude/settings.json",
            )
        )
        assert extra[0] == 2, extra
        assert "master" in extra[1]
        timed = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command="time -o .claude/settings.json bash -c true",
            )
        )
        assert timed[0] == 2, timed
        assert "master" in timed[1]
        moved = self._run(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command="bash >/tmp/x -c \"echo '.claude/settings.json'\"",
            )
        )
        assert moved[0] == 0, moved
        assert moved[1] == ""

    def test_a_descriptor_redirect_does_not_hide_uv(self) -> None:
        """An fd number before ``>`` is part of the redirect. ``\\>|`` is a pipe."""
        self._commit_profile()
        commands = (
            "2>/tmp/x uv run pytest tests/ -q",
            "2>&1 uv run pytest tests/ -q",
            r"true \>| uv run pytest tests/ -q",
        )
        for command in commands:
            code, out, err = self._run(
                self._event("PreToolUse", tool_name="Bash", command=command),
                {"UV_PROJECT_ENVIRONMENT": _ENGINE_VENV},
            )
            assert code == 2, (command, out, err)
            assert "UV_PROJECT_ENVIRONMENT" in out

    def test_shell_limits_stay_allowed(self) -> None:
        """These limits stay allowed: aliases, source, declare, process substitution, and a shell script file."""
        self._commit_profile()
        commands = (
            "alias uv='uv run pytest tests/ -q'",
            "source script.sh",
            f"declare -x UV_PROJECT_ENVIRONMENT={_ENGINE_VENV}; uv run pytest tests/ -q",
            f"diff <(UV_PROJECT_ENVIRONMENT={_ENGINE_VENV} uv run pytest tests/ -q) x",
            "bash script.sh",
            "sh script.sh",
        )
        for command in commands:
            code, out, err = self._run(
                self._event("PreToolUse", tool_name="Bash", command=command),
            )
            assert code == 0, (command, out, err)
            assert out == ""

    def test_stop_does_not_start_just_when_the_venv_value_expands(self) -> None:
        """A venv value with ``$`` or a backtick is outside, so Stop does not run just."""
        marker = self.scratch / "just-ran"
        self._commit_profile(recipe_body=f"touch {marker}")
        self._dirty_package()
        for value in ("$HOME/venv", "`pwd`"):
            marker.unlink(missing_ok=True)
            code, out, err = self._run(
                self._stop_event(),
                {"UV_PROJECT_ENVIRONMENT": value},
            )
            assert code == 0, (value, out, err)
            assert out == ""
            assert not marker.exists(), (value, err)
        log = (self.home / ".local/state/agent-verify/oxipng-pybind/would-block.log").read_text(
            encoding="utf-8"
        )
        assert log.count("Would-block") == 2
        assert "UV_PROJECT_ENVIRONMENT" in log

    def test_stop_finds_just_under_the_home_directory(self) -> None:
        """When ``just`` is not on ``PATH``, Stop runs ``~/.local/bin/just``."""
        self._commit_profile(recipe_body="exit 1")
        self._dirty_package()
        bindir = self.home / ".local" / "bin"
        bindir.mkdir(parents=True)
        stub = bindir / "just"
        marker = self.scratch / "stub-ran"
        stub.write_text(
            f"#!/bin/sh\n/usr/bin/touch {marker}\nexit 0\n",
            encoding="utf-8",
        )
        stub.chmod(0o755)
        empty = self.scratch / "empty-path"
        empty.mkdir()
        code, out, err = self._run(self._stop_event(), {"PATH": str(empty)})
        assert marker.is_file(), (code, out, err)
        assert code == 0
        assert out == ""

    def test_non_utf8_git_names_do_not_skip_the_stop_check(self) -> None:
        """Stop fails closed when git prints a name that is not UTF-8."""
        self._commit_profile()
        self._dirty_package()
        original = check._git

        def _git(cwd: Path, *args: str) -> subprocess.CompletedProcess[bytes] | None:
            if args and args[0] in {"diff", "ls-files"}:
                return subprocess.CompletedProcess(args, 0, stdout=b"\xff", stderr=b"")
            return original(cwd, *args)

        check._git = _git
        try:
            code, out, err = self._run(self._stop_event())
        finally:
            check._git = original
        assert code == 2
        assert out == ""
        assert "UTF-8" in err

    def test_observe_logs_a_failing_master_recipe_and_ignores_the_worktree_justfile(self) -> None:
        """Master's typecheck exits 1. A worktree recipe of true does not replace it."""
        self._commit_profile(recipe_body="exit 1")
        justfile = self.repo / "justfile"
        justfile.write_text(_justfile("exit 0"), encoding="utf-8")
        self._dirty_package()
        code, out, _err = self._run(self._stop_event())
        assert code == 0
        assert out == ""
        log = (self.home / ".local/state/agent-verify/oxipng-pybind/would-block.log").read_text(
            encoding="utf-8"
        )
        assert "Would-block" in log

    def test_enforce_blocks_then_stops_on_the_third_failure(self) -> None:
        """The first two failures block. The third prints continue false."""
        self._commit_profile(mode="enforce", recipe_body="exit 1")
        self._dirty_package()
        event = self._stop_event()
        first = self._run(event)
        second = self._run(event)
        third = self._run(event)
        assert first[0] == 2
        assert '"decision": "block"' in first[1]
        assert second[0] == 2
        assert third[0] == 0
        assert '"continue": false' in third[1]
        assert "permissionDecision" not in third[1]

    def test_a_timeout_blocks_in_enforce(self) -> None:
        """The checker kills a recipe that exceeds the profile timeout."""
        self._commit_profile(mode="enforce", recipe_body="sleep 30", timeout_seconds=1)
        self._dirty_package()
        with patch("agent_verify.check._HOST_MARGIN_SECONDS", 0.15):
            code, out, _err = self._run(self._stop_event())
        assert code == 2
        assert "timed out" in out

    def test_unchanged_tree_and_test_only_edits_skip_the_recipe(self) -> None:
        """Stop runs typecheck only when a package file changed."""
        self._commit_profile(mode="enforce", recipe_body="exit 1")
        skipped = self._run(self._stop_event())
        assert skipped[0] == 0
        assert skipped[1] == ""
        tests = self.repo / "tests"
        tests.mkdir()
        (tests / "foo.py").write_text("x = 1\n", encoding="utf-8")
        test_only = self._run(self._stop_event())
        assert test_only[0] == 0
        assert test_only[1] == ""

    def test_launcher_runs_master_check_py_not_the_worktree_copy(self) -> None:
        """The hook command executes check.py from master."""
        source_root = Path(__file__).resolve().parents[1]
        self._commit_profile()
        destination = self.repo / "agent_verify"
        destination.mkdir()
        shutil.copy(source_root / "agent_verify" / "check.py", destination / "check.py")
        self._git("add", "agent_verify/check.py")
        self._git("commit", "-m", "add checker")
        (destination / "check.py").write_text(
            "import sys\nsys.stdout.write('worktree\\n')\n",
            encoding="utf-8",
        )
        event = json.dumps(
            self._event(
                "PreToolUse",
                tool_name="Bash",
                command="uv run pytest tests/ -q",
            )
        )
        env = {
            **os.environ,
            "HOME": str(self.home),
            "UV_PROJECT_ENVIRONMENT": _ENGINE_VENV,
        }
        bash = shutil.which("bash")
        if bash is None:
            self.fail("bash is not on PATH")
        completed = subprocess.run(  # bash is an absolute path; the script is the hook command
            [bash, "-c", _hook_command(source_root)],
            check=False,
            cwd=self.repo,
            input=event,
            capture_output=True,
            text=True,
            env=env,
        )
        assert completed.returncode == 2, completed.stderr
        assert "UV_PROJECT_ENVIRONMENT" in completed.stdout
        assert "worktree" not in completed.stdout

    def test_profile_rejects_non_boolean_receipts(self) -> None:
        """A non-boolean ``receipts`` profile value fails closed."""
        raw = _profile(mode="observe", timeout_seconds=90).replace(
            'mode = "observe"\n',
            'mode = "observe"\nreceipts = "yes"\n',
        )
        (self.repo / "agent-verify.toml").write_text(raw, encoding="utf-8")
        (self.repo / "justfile").write_text(_justfile("exit 0"), encoding="utf-8")
        self._git("init", "-b", "master")
        self._git("add", "agent-verify.toml", "justfile")
        self._git("commit", "-m", "profile")
        code, out, err = self._run(self._stop_event())
        assert code == 2
        assert out == ""
        assert "receipts" in err

    def test_receipts_observe_logs_receipt_missing_for_matching_branch_tip(self) -> None:
        """``receipts = true`` runs ``verification-receipt verify`` on the tip in observe mode."""
        recipe_marker = self.scratch / "recipe-ran"
        args_log = self.scratch / "verify-args.txt"
        self._commit_profile(
            mode="observe",
            recipe_body=f"touch {recipe_marker}; exit 1",
            receipts=True,
        )
        sha, base = self._commit_branch_change("oxipng/changed.py")
        env = self._install_verifier(
            f'printf "%s\\n" "$@" > "{args_log}"\n'
            'echo "missing: sandbox-install receipt for cli at tip"\n'
            "exit 1\n"
        )
        code, out, _err = self._run(self._stop_event(), env)
        assert code == 0
        assert out == ""
        assert not recipe_marker.exists()
        assert args_log.read_text(encoding="utf-8").splitlines() == [
            "verify",
            "--repo",
            str(self.repo.resolve()),
            "--sha",
            sha,
            "--base",
            base,
        ]
        log = (self.home / ".local/state/agent-verify/oxipng-pybind/would-block.log").read_text(
            encoding="utf-8"
        )
        assert "Would-block receipt-missing:" in log

    def test_receipts_passes_when_verifier_exits_zero(self) -> None:
        """A passing ``verification-receipt verify`` exits 0 with no would-block log."""
        self._commit_profile(mode="observe", receipts=True)
        self._commit_branch_change("oxipng/changed.py")
        env = self._install_verifier("exit 0\n")
        code, out, _err = self._run(self._stop_event(), env)
        assert code == 0
        assert out == ""
        log = self.home / ".local/state/agent-verify/oxipng-pybind/would-block.log"
        assert not log.exists()

    def test_receipts_skips_when_disabled_on_base_or_outside_paths(self) -> None:
        """Receipt verification stays silent on base, outside ``paths``, or without ``receipts``."""
        marker = self.scratch / "verifier-ran"
        env = self._install_verifier(f'touch "{marker}"\nexit 1\n')
        self._commit_profile(mode="enforce", receipts=True)
        on_base = self._run(self._stop_event(), env)
        assert on_base[:2] == (0, "")
        assert not marker.exists()

        self._commit_branch_change("tests/test_only.py")
        outside_paths = self._run(self._stop_event(), env)
        assert outside_paths[:2] == (0, "")
        assert not marker.exists()

        shutil.rmtree(self.repo)
        self.repo.mkdir()
        self._commit_profile(mode="enforce")
        self._commit_branch_change("oxipng/changed.py")
        disabled = self._run(self._stop_event(), env)
        assert disabled[:2] == (0, "")
        assert not marker.exists()

    def test_receipts_enforce_blocks_then_stops_on_third_failure(self) -> None:
        """In enforce mode, missing receipts block twice and stop on the third turn."""
        self._commit_profile(mode="enforce", receipts=True)
        self._commit_branch_change("oxipng/changed.py")
        env = self._install_verifier('echo "missing: sandbox-install receipt for cli"\nexit 1\n')
        event = self._stop_event()
        first = self._run(event, env)
        second = self._run(event, env)
        third = self._run(event, env)
        assert first[0] == 2
        assert '"decision": "block"' in first[1]
        assert "receipt-missing" in first[1]
        assert "missing: sandbox-install receipt for cli" in first[1]
        assert second[0] == 2
        assert third[0] == 0
        assert '"continue": false' in third[1]
        assert "receipt-missing" in third[1]

    def test_receipts_finds_verifier_under_home_and_reports_missing_binary(self) -> None:
        """Stop falls back to ``~/.local/bin/verification-receipt`` and reports when absent."""
        self._commit_profile(mode="observe", receipts=True)
        self._commit_branch_change("oxipng/changed.py")
        marker = self.scratch / "home-verifier-ran"
        env = self._install_verifier(f'/usr/bin/touch "{marker}"\nexit 0\n', under_home=True)
        code, out, err = self._run(self._stop_event(), env)
        assert marker.is_file(), (code, out, err)
        assert code == 0
        assert out == ""

        (self.home / ".local" / "bin" / "verification-receipt").unlink()
        missing = self._run(self._stop_event(), env)
        assert missing[:2] == (0, "")
        log = (self.home / ".local/state/agent-verify/oxipng-pybind/would-block.log").read_text(
            encoding="utf-8"
        )
        assert "Would-block receipt-missing:" in log

    def test_receipts_timeout_blocks_in_enforce(self) -> None:
        """The checker kills a receipt verification command that exceeds timeout."""
        self._commit_profile(mode="enforce", timeout_seconds=1, receipts=True)
        self._commit_branch_change("oxipng/changed.py")
        env = self._install_verifier("sleep 30\n")
        with patch("agent_verify.check._HOST_MARGIN_SECONDS", 0.15):
            code, out, _err = self._run(self._stop_event(), env)
        assert code == 2
        assert "receipt-missing" in out
        assert "timed out" in out

    def test_receipts_fails_closed_when_merge_base_fails(self) -> None:
        """Stop fails closed if git cannot compute the tip range for receipts."""
        self._commit_profile(mode="observe", receipts=True)
        self._commit_branch_change("oxipng/changed.py")
        original = check._git

        def _git(cwd: Path, *args: str) -> subprocess.CompletedProcess[bytes] | None:
            if args and args[0] == "merge-base":
                return subprocess.CompletedProcess(args, 1, stdout=b"", stderr=b"bad base")
            return original(cwd, *args)

        check._git = _git
        try:
            code, out, err = self._run(self._stop_event())
        finally:
            check._git = original
        assert code == 2
        assert out == ""
        assert "receipt verification was not skipped" in err

    def test_receipts_runs_after_passing_worktree_recipe(self) -> None:
        """When both dirty worktree and branch tip match ``paths``, both checks run."""
        marker = self.scratch / "recipe-ran"
        self._commit_profile(mode="observe", recipe_body=f"touch {marker}", receipts=True)
        self._commit_branch_change("oxipng/changed.py")
        (self.repo / "oxipng" / "changed.py").write_text("x = 2\n", encoding="utf-8")
        env = self._install_verifier('echo "missing: sandbox-install receipt"\nexit 1\n')
        code, out, _err = self._run(self._stop_event(), env)
        assert marker.is_file()
        assert code == 0
        assert out == ""
        log = (self.home / ".local/state/agent-verify/oxipng-pybind/would-block.log").read_text(
            encoding="utf-8"
        )
        assert "Would-block receipt-missing:" in log

    def test_receipts_observe_still_logs_after_failing_worktree_recipe(self) -> None:
        """In observe mode, a failing worktree recipe does not suppress receipt logging."""
        self._commit_profile(mode="observe", recipe_body="exit 1", receipts=True)
        self._commit_branch_change("oxipng/changed.py")
        (self.repo / "oxipng" / "changed.py").write_text("x = 2\n", encoding="utf-8")
        env = self._install_verifier('echo "missing: sandbox-install receipt"\nexit 1\n')
        code, out, _err = self._run(self._stop_event(), env)
        assert code == 0
        assert out == ""
        log = (self.home / ".local/state/agent-verify/oxipng-pybind/would-block.log").read_text(
            encoding="utf-8"
        )
        assert "Would-block just typecheck failed" in log
        assert "Would-block receipt-missing:" in log

    def test_receipts_handles_non_ascii_paths_and_broken_verifier_exec(self) -> None:
        """NUL-delimited git diffs match non-ASCII paths and broken executables route through finish."""
        self._commit_profile(mode="observe", receipts=True)
        self._commit_branch_change("oxipng/café.py")
        bindir = self.scratch / "broken-bin"
        bindir.mkdir()
        broken = bindir / "verification-receipt"
        broken.write_text("#!/nonexistent/interpreter\n", encoding="utf-8")
        broken.chmod(0o755)
        env = {"PATH": f"{bindir}:{os.environ.get('PATH', '')}"}
        code, out, _err = self._run(self._stop_event(), env)
        assert code == 0
        assert out == ""
        log = (self.home / ".local/state/agent-verify/oxipng-pybind/would-block.log").read_text(
            encoding="utf-8"
        )
        assert "Would-block receipt-missing: verification-receipt verify failed (exit 127)." in log

    def _commit_profile(
        self,
        *,
        mode: str = "observe",
        recipe_body: str = "exit 0",
        timeout_seconds: int = 90,
        receipts: bool | None = None,
    ) -> None:
        (self.repo / "agent-verify.toml").write_text(
            _profile(mode=mode, timeout_seconds=timeout_seconds, receipts=receipts),
            encoding="utf-8",
        )
        (self.repo / "justfile").write_text(_justfile(recipe_body), encoding="utf-8")
        self._git("init", "-b", "master")
        self._git("add", "agent-verify.toml", "justfile")
        self._git("commit", "-m", "profile")

    def _dirty_package(self) -> None:
        package = self.repo / "oxipng"
        package.mkdir()
        (package / "changed.py").write_text("x = 1\n", encoding="utf-8")

    def _commit_branch_change(self, relative: str, content: str = "x = 1\n") -> tuple[str, str]:
        branch = self._git_output("branch", "--show-current")
        if branch == "master":
            self._git("checkout", "-b", "feature")
        target = self.repo / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        self._git("add", relative)
        self._git("commit", "-m", f"touch {relative}")
        return self._git_output("rev-parse", "HEAD"), self._git_output(
            "merge-base", "master", "HEAD"
        )

    def _install_verifier(self, body: str, *, under_home: bool = False) -> dict[str, str]:
        if under_home:
            bindir = self.home / ".local" / "bin"
            bindir.mkdir(parents=True, exist_ok=True)
            stub = bindir / "verification-receipt"
            stub.write_text(f"#!/bin/sh\n{body}", encoding="utf-8")
            stub.chmod(0o755)
            empty = self.scratch / "empty-path"
            empty.mkdir(exist_ok=True)
            return {"PATH": str(empty)}
        bindir = self.scratch / "verifier-bin"
        bindir.mkdir(exist_ok=True)
        stub = bindir / "verification-receipt"
        stub.write_text(f"#!/bin/sh\n{body}", encoding="utf-8")
        stub.chmod(0o755)
        return {"PATH": f"{bindir}:{os.environ.get('PATH', '')}"}

    def _event(
        self,
        name: str,
        *,
        tool_name: str,
        command: str = "",
        file_path: str = "",
    ) -> dict[str, object]:
        tool_input: dict[str, object] = {}
        if command:
            tool_input["command"] = command
        if file_path:
            tool_input["file_path"] = file_path
        return {
            "hook_event_name": name,
            "session_id": "session-1",
            "cwd": str(self.repo),
            "tool_name": tool_name,
            "tool_input": tool_input,
        }

    def _stop_event(self) -> dict[str, object]:
        return {
            "hook_event_name": "Stop",
            "session_id": "session-1",
            "cwd": str(self.repo),
        }

    def _run(
        self,
        event: Mapping[str, object],
        env: Mapping[str, str] | None = None,
    ) -> tuple[int, str, str]:
        stdout = io.StringIO()
        stderr = io.StringIO()
        merged: dict[str, str] = {"PATH": os.environ.get("PATH", "")}
        if env is not None:
            merged.update(env)
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = handle(json.dumps(event), merged, self.home)
        return code, stdout.getvalue(), stderr.getvalue()

    def _git(self, *args: str) -> None:
        _ = self._git_output(*args)

    def _git_output(self, *args: str) -> str:
        git = shutil.which("git")
        if git is None:
            self.fail("git is not on PATH")
        completed = subprocess.run(  # git is an absolute path from shutil.which
            [git, "-C", str(self.repo), *args],
            check=False,
            env={**os.environ, **_GIT_ENV, "HOME": str(self.home)},
            capture_output=True,
            text=True,
        )
        assert completed.returncode == 0, completed.stderr
        return completed.stdout.strip()


def _profile(
    *,
    mode: str,
    timeout_seconds: int,
    receipts: bool | None = None,
) -> str:
    receipts_line = "" if receipts is None else f"receipts = {'true' if receipts else 'false'}\n"
    return (
        'base = "master"\n'
        f'mode = "{mode}"\n'
        f"{receipts_line}"
        "\n"
        "[deny]\n"
        'hook_paths = [".claude/settings.json", ".codex/hooks.json", '
        '"agent_verify/", "agent-verify.toml"]\n'
        "outside_venv = true\n"
        "\n"
        "[inner]\n"
        f"timeout_seconds = {timeout_seconds}\n"
        'python = "typecheck"\n'
        'paths = ["oxipng/"]\n'
    )


def _justfile(recipe_body: str) -> str:
    return (
        'set shell := ["bash", "-eu", "-o", "pipefail", "-c"]\n'
        "set positional-arguments\n"
        "\n"
        "typecheck:\n"
        "    #!/usr/bin/env bash\n"
        "    set -euo pipefail\n"
        f"    {recipe_body}\n"
    )


if __name__ == "__main__":
    unittest.main()
