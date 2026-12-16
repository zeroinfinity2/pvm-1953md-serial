import contextlib
import io
import json
import unittest
from unittest.mock import patch

from sony_pvm import PVM1953MD
from sony_pvm.cli import main
from test_driver import SimulatedMonitor


class CliTests(unittest.TestCase):
    def test_capabilities_without_hardware(self):
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            self.assertEqual(main(["--json", "capabilities"]), 0)
        self.assertEqual(json.loads(stdout.getvalue())["model"], "Sony PVM-1953MD")

    def test_cli_json_success_and_error(self):
        stdout, stderr = io.StringIO(), io.StringIO()
        monitor = PVM1953MD(transport=SimulatedMonitor())
        with patch("sony_pvm.cli.PVM1953MD", return_value=monitor), (
            contextlib.redirect_stdout(stdout)
        ), contextlib.redirect_stderr(stderr):
            self.assertEqual(main(["--port", "virtual", "--json", "picture", "set", "brightness", "-20"]), 0)
            self.assertEqual(main(["--port", "virtual", "--json", "picture", "set", "brightness", "-21"]), 1)

        result = json.loads(stdout.getvalue())
        self.assertEqual(result["requested"], -20)
        self.assertEqual(result["serially_reported"]["value"], -20)
        self.assertIsNone(result["physically_verified"])
        self.assertEqual(json.loads(stderr.getvalue())["error"]["type"], "UnsupportedValue")
