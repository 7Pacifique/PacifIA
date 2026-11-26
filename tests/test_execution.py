import unittest
from unittest.mock import Mock, patch

from tools.execution import execute_shell_command


class ShellExecutionTests(unittest.TestCase):
    @patch("tools.execution.subprocess.run")
    def test_non_destructive_command_runs_without_confirmation(self, run):
        run.return_value = Mock(returncode=0, stdout="ok", stderr="")

        result = execute_shell_command("Get-Date")

        self.assertIn("Commande exécutée", result)
        run.assert_called_once_with(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", "Get-Date"],
            shell=False,
            capture_output=True,
            text=True,
            timeout=30,
        )

    @patch("tools.execution.subprocess.run")
    def test_delete_command_is_blocked_for_confirmed_delete_tool(self, run):
        result = execute_shell_command("Remove-Item report.txt")

        self.assertIn("confirmation explicite", result)
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
