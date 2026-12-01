from unittest.mock import patch
"""Direct and encoded input converge into one Core call."""
import tempfile
from pathlib import Path
import hashlib
import contextlib
import io
import unittest
from stb_rdc.cli import run
from tests.fakes import RunClient

def file_ref(text):
    from stb_rdc.command_input import COMMAND_DIR
    ref = hashlib.sha256(text.encode()).hexdigest()[:16]
    (COMMAND_DIR / (ref + ".cmd")).write_bytes(text.encode())
    return ref


class CliRunTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        patcher = patch("stb_rdc.command_input.COMMAND_DIR", Path(directory.name))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_direct_and_base64_are_identical(self):
        for text in [r"""printf '%s\n' "$HOME" '中文'""", "echo " + "x" * 40000]:
            for options in (["--text", text], ["--file", file_ref(text)]):
                client = RunClient()
                self.assertEqual(run(["run", "verify33", *options, "--wait-ms", "1"], client)["job_id"], "job-one")
                self.assertEqual([m for m, _ in client.calls], ["terminal_session_resolve", "terminal_run"])
                self.assertEqual(client.calls[-1][1]["text"], text)
                self.assertNotIn("request_id", client.calls[-1][1])

    def test_invalid_encoding_never_contacts_core(self):
        client = RunClient()
        with self.assertRaises(RuntimeError):
            run(["run", "verify33", "--file", "!!"], client)
        self.assertEqual(client.calls, [])

    def test_removed_stdio_and_exclusive_inputs(self):
        for command, target in (("run", "verify33"),):
            for options in (["--stdio"], ["--stdin"], ["--text", "pwd", "--base64", "cHdk"]):
                client = RunClient()
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                    run([command, target, *options], client)
                self.assertEqual(client.calls, [])

    def test_consumed_file_is_not_recreated_on_core_failure(self):
        from unittest.mock import patch
        ref = file_ref("pwd")
        client = RunClient()
        with patch.object(client, "call", side_effect=RuntimeError("core failed")):
            with self.assertRaisesRegex(RuntimeError, "core failed"):
                run(["run", "verify33", "--file", ref], client)
        with self.assertRaisesRegex(RuntimeError, "FILE_NOT_FOUND"):
            run(["run", "verify33", "--file", ref], RunClient())

    def test_removed_base64_flags(self):
        for flag in ("--base64", "--base64-chunks"):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                run(["run", "verify33", flag, "cHdk"], RunClient())
