import subprocess
import unittest
from unittest.mock import patch

from tools.apps import open_app


class OpenAppTests(unittest.TestCase):
    def test_launches_application_without_a_shell_window(self):
        with patch("tools.apps.subprocess.Popen") as popen:
            result = open_app("notepad")

        self.assertIn("lancee", result)
        popen.assert_called_once_with(
            ["notepad"],
            shell=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )


if __name__ == "__main__":
    unittest.main()
