import os
import subprocess
import sys
import tempfile
import unittest
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import scripts.install as install_mod
from scripts.install import find_installation, is_typecraft_installation

ROOT = Path(__file__).resolve().parents[1]


class FindInstallationTests(unittest.TestCase):
    def test_matches_repository_source_url(self):
        row = {
            "skillName": "typecraft-skills",
            "sourceURL": "https://github.com/krupakar5535Kk/typecraft-skills/",
            "scope": "user",
            "agentHosts": ["claude-code"],
        }
        self.assertTrue(is_typecraft_installation(row))
        self.assertIs(find_installation([row], "claude-code", "user"), row)

    def test_matches_shared_install_when_source_url_is_blank(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            skill_dir = Path(temp_dir) / "typecraft-skills"
            skill_dir.mkdir()
            (skill_dir / "SKILL.md").write_text(
                "---\nname: typecraft-skills\ndescription: Typography design\n---\n"
                "# TypeCraft Skills\n",
                encoding="utf-8",
            )
            row = {
                "skillName": "typecraft-skills",
                "sourceURL": "",
                "path": str(skill_dir),
                "scope": "user",
                "agentHosts": ["claude-code", "codex"],
            }
            self.assertTrue(is_typecraft_installation(row))
            self.assertIs(find_installation([row], "codex", "user"), row)

    def test_does_not_match_unrelated_or_incomplete_directory(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            skill_dir = Path(temp_dir) / "typecraft-skills"
            skill_dir.mkdir()
            (skill_dir / "SKILL.md").write_text(
                "---\nname: another-skill\n---\n# Another Skill\n",
                encoding="utf-8",
            )
            row = {
                "skillName": "typecraft-skills",
                "sourceURL": "",
                "path": str(skill_dir),
                "scope": "user",
                "agentHosts": ["claude-code"],
            }
            self.assertFalse(is_typecraft_installation(row))
            self.assertIsNone(find_installation([row], "claude-code", "user"))

    def test_respects_agent_and_scope(self):
        row = {
            "skillName": "typecraft-skills",
            "sourceURL": "https://github.com/krupakar5535Kk/typecraft-skills",
            "scope": "user",
            "agentHosts": ["claude-code"],
        }
        self.assertIsNone(find_installation([row], "codex", "user"))
        self.assertIsNone(find_installation([row], "claude-code", "project"))


class DirectScriptExecutionTests(unittest.TestCase):
    def test_direct_script_execution_list_from_repo_root(self):
        """python scripts/install.py --list succeeds when executed from repository root."""
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "install.py"), "--list"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, f"Stderr: {result.stderr}")
        self.assertIn("TYPECRAFT REGISTERED AGENTS", result.stdout)
        self.assertIn("antigravity", result.stdout)

    def test_direct_script_execution_list_from_scripts_dir(self):
        """python install.py --list succeeds when executed from inside scripts/ directory."""
        result = subprocess.run(
            [sys.executable, "install.py", "--list"],
            cwd=str(ROOT / "scripts"),
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, f"Stderr: {result.stderr}")
        self.assertIn("TYPECRAFT REGISTERED AGENTS", result.stdout)
        self.assertIn("antigravity", result.stdout)

    def test_direct_script_execution_list_from_arbitrary_dir(self):
        """python <path>/install.py --list succeeds when executed from an arbitrary cwd."""
        with tempfile.TemporaryDirectory() as temp_dir:
            result = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "install.py"), "--list"],
                cwd=temp_dir,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, f"Stderr: {result.stderr}")
            self.assertIn("TYPECRAFT REGISTERED AGENTS", result.stdout)

    def test_module_execution_list_from_repo_root(self):
        """python -m scripts.install --list succeeds when executed from repository root."""
        result = subprocess.run(
            [sys.executable, "-m", "scripts.install", "--list"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, f"Stderr: {result.stderr}")
        self.assertIn("TYPECRAFT REGISTERED AGENTS", result.stdout)

    def test_direct_install_url_execution_help(self):
        """python scripts/install_url.py --help succeeds from arbitrary directory."""
        with tempfile.TemporaryDirectory() as temp_dir:
            result = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "install_url.py"), "--help"],
                cwd=temp_dir,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, f"Stderr: {result.stderr}")
            self.assertIn("usage:", result.stdout.lower())


class InstallerRegressionTests(unittest.TestCase):
    def test_main_passes_requested_version_to_gh_and_prints_disclaimer(self):
        recorded_cmds = []

        def fake_run(cmd, **kwargs):
            recorded_cmds.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        with tempfile.TemporaryDirectory() as temp_home:
            buf = StringIO()
            with patch.object(sys, "argv", ["install.py", "--agent", "claude-code", "--version", "v1.0.0"]), \
                 patch.dict(os.environ, {"HOME": temp_home}), \
                 patch("scripts.install.check_gh"), \
                 patch("scripts.install.list_installed", return_value=[]), \
                 patch("scripts.install.resolve_all_candidate_destinations", return_value=[Path(temp_home) / ".claude" / "skills" / "typecraft-skills"]), \
                 patch("scripts.install.check_destination_collision", return_value=("none", None)), \
                 patch("subprocess.run", side_effect=fake_run), \
                 patch("sys.stdout", buf):
                rc = install_mod.main()

        self.assertEqual(rc, 0)
        self.assertEqual(len(recorded_cmds), 1)
        self.assertIn("typecraft-skills@v1.0.0", recorded_cmds[0])
        self.assertIn(
            "Installation success does not independently prove skill discovery.",
            buf.getvalue(),
        )

    def test_shared_directory_deduplication_with_force(self):
        install_calls = []

        with tempfile.TemporaryDirectory() as temp_home:
            shared_dir = Path(temp_home) / ".agents" / "skills" / "typecraft-skills"
            shared_dir.mkdir(parents=True)
            (shared_dir / "SKILL.md").write_text(
                "---\nname: typecraft-skills\n---\n# TypeCraft Skills\n",
                encoding="utf-8",
            )
            fake_inventory = [
                {
                    "skillName": "typecraft-skills",
                    "sourceURL": "https://github.com/krupakar5535Kk/typecraft-skills",
                    "path": str(shared_dir),
                    "scope": "user",
                    "agentHosts": ["codex", "cline"],
                }
            ]

            def fake_run(cmd, **kwargs):
                install_calls.append(cmd)
                return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

            buf = StringIO()
            with patch.object(sys, "argv", ["install.py", "--agent", "codex", "--agent", "cline", "--force"]), \
                 patch.dict(os.environ, {"HOME": temp_home}), \
                 patch("scripts.install.check_gh"), \
                 patch("scripts.install.list_installed", return_value=fake_inventory), \
                 patch("scripts.install.resolve_all_candidate_destinations", return_value=[shared_dir]), \
                 patch("scripts.install.check_destination_collision", return_value=("identical", shared_dir)), \
                 patch("subprocess.run", side_effect=fake_run), \
                 patch("sys.stdout", buf):
                rc = install_mod.main()

        self.assertEqual(rc, 0)
        self.assertEqual(len(install_calls), 1)
        self.assertIn("codex", install_calls[0])
        self.assertIn("shared directory already processed", buf.getvalue())

    def test_main_requires_all_agent_or_list(self):
        with patch.object(sys, "argv", ["install.py"]), \
             patch("sys.stderr", StringIO()):
            with self.assertRaises(SystemExit) as ctx:
                install_mod.main()
            self.assertEqual(ctx.exception.code, 2)

    def test_list_installed_raises_on_gh_failure(self):
        failed = subprocess.CompletedProcess(["gh"], 1, stdout="", stderr="auth required")
        with patch("subprocess.run", return_value=failed):
            with self.assertRaises(RuntimeError) as ctx:
                install_mod.list_installed("user")
        self.assertIn("auth required", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
