import io
import os
import socket
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from ia.cli import main
from ia.isolated import run_isolated
from ia.linux_sandbox import SandboxSetupError


@unittest.skipUnless(sys.platform.startswith("linux"), "nécessite Linux")
class LinuxSandboxTests(unittest.TestCase):
    def make_source(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        source = root / "source.ia"
        source.write_text('print "ok";', encoding="utf-8")
        return root, source

    def require_backend(self, root, source):
        from ia import linux_sandbox

        if not linux_sandbox.is_available():
            self.skipTest("namespaces Linux indisponibles")
        try:
            linux_sandbox.environment_for(str(source), str(root))
        except SandboxSetupError as error:
            self.skipTest(str(error))

    def run_command(self, command, root, source):
        output = io.StringIO()
        errors = io.StringIO()
        with redirect_stdout(output), redirect_stderr(errors):
            result = run_isolated(
                command,
                linux_sandbox=True,
                sandbox_root=str(root),
                source_path=str(source),
                timeout=5,
            )
        return result, output.getvalue(), errors.getvalue()

    def test_filesystem_and_namespaces_are_enforced(self):
        root, source = self.make_source()
        self.require_backend(root, source)
        (root / "allowed.txt").write_text("ok", encoding="utf-8")
        with tempfile.TemporaryDirectory() as outside_directory:
            outside = Path(outside_directory) / "secret.txt"
            outside.write_text("secret", encoding="utf-8")
            (root / "escape").symlink_to(outside)
            code = r'''
import os, sys
from pathlib import Path
root, outside, parent_net, parent_mnt, parent_user = sys.argv[1:]
assert Path(root, "allowed.txt").read_text() == "ok"
for filename in (outside, str(Path(root, "escape")), "/etc/passwd", "/proc/self/root/etc/passwd", "/proc/1/root/etc/passwd"):
    try:
        Path(filename).read_text()
    except OSError:
        pass
    else:
        raise SystemExit(2)
try:
    os.listdir("/")
except OSError:
    pass
else:
    raise SystemExit(4)
Path(root, "written.txt").write_text("ok")
for current, parent in (("net", parent_net), ("mnt", parent_mnt), ("user", parent_user)):
    if os.readlink(f"/proc/self/ns/{current}") == parent:
        raise SystemExit(3)
print("ok")
'''
            result, output, errors = self.run_command(
                [
                    sys.executable,
                    "-c",
                    code,
                    str(root),
                    str(outside),
                    os.readlink("/proc/self/ns/net"),
                    os.readlink("/proc/self/ns/mnt"),
                    os.readlink("/proc/self/ns/user"),
                ],
                root,
                source,
            )
        self.assertEqual(result, 0, errors)
        self.assertIn("ok", output)

    def test_venv_configuration_is_allowed(self):
        root, source = self.make_source()
        configuration = root / "pyvenv.cfg"
        configuration.write_text("home = /usr/bin\n", encoding="utf-8")
        from ia import linux_sandbox

        with mock.patch.object(
            linux_sandbox.sys, "prefix", str(root)
        ), mock.patch.object(
            linux_sandbox.sys, "base_prefix", str(root)
        ):
            rules = linux_sandbox._build_rules(str(source), str(root), 0)
        self.assertIn(
            str(configuration.resolve()), {path for path, _ in rules}
        )

    def test_capabilities_are_dropped(self):
        root, source = self.make_source()
        self.require_backend(root, source)
        code = r'''
import ctypes
class Header(ctypes.Structure):
    _fields_ = [("version", ctypes.c_uint32), ("pid", ctypes.c_int)]
class Data(ctypes.Structure):
    _fields_ = [("effective", ctypes.c_uint32), ("permitted", ctypes.c_uint32), ("inheritable", ctypes.c_uint32)]
header = Header(0x20080522, 0)
data = (Data * 2)()
libc = ctypes.CDLL(None, use_errno=True)
assert libc.capget(ctypes.byref(header), data) == 0
assert data[0].effective == 0 and data[1].effective == 0
print("capabilities dropped")
'''
        result, output, errors = self.run_command(
            [sys.executable, "-c", code], root, source
        )
        self.assertEqual(result, 0, errors)
        self.assertIn("capabilities dropped", output)

    def test_network_namespace_blocks_loopback_access(self):
        root, source = self.make_source()
        self.require_backend(root, source)
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.addCleanup(server.close)
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        port = server.getsockname()[1]
        code = r'''
import socket, sys
client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
client.settimeout(0.5)
try:
    client.connect(("127.0.0.1", int(sys.argv[1])))
except OSError:
    print("network denied")
else:
    raise SystemExit(2)
finally:
    client.close()
'''
        result, output, errors = self.run_command(
            [sys.executable, "-c", code, str(port)], root, source
        )
        self.assertEqual(result, 0, errors)
        self.assertIn("network denied", output)

    def test_setup_failure_does_not_execute_command(self):
        root, source = self.make_source()
        with tempfile.TemporaryDirectory() as outside_directory:
            marker = Path(outside_directory) / "executed.txt"
            configuration = {
                "IA_LINUX_SANDBOX": "1",
                "IA_LINUX_SANDBOX_RULES": "[]",
                "IA_LINUX_SANDBOX_HANDLED": "0",
                "IA_SANDBOX_ROOT": str(root),
                "IA_SANDBOX_SOURCE": str(source),
            }
            with mock.patch(
                "ia.isolated.linux_backend.environment_for",
                return_value=configuration,
            ), mock.patch(
                "ia.isolated.linux_backend.apply",
                side_effect=SandboxSetupError("blocage de test"),
            ):
                result, _, _ = self.run_command(
                    [
                        sys.executable,
                        "-c",
                        f"from pathlib import Path; Path({str(marker)!r}).write_text('bad')",
                    ],
                    root,
                    source,
                )
            self.assertEqual(result, 1)
            self.assertFalse(marker.exists())

    def test_configuration_failure_does_not_execute_command(self):
        root, source = self.make_source()
        with tempfile.TemporaryDirectory() as outside_directory:
            marker = Path(outside_directory) / "executed.txt"
            with mock.patch(
                "ia.isolated.linux_backend.environment_for",
                side_effect=SandboxSetupError("configuration refusée"),
            ):
                result, _, _ = self.run_command(
                    [
                        sys.executable,
                        "-c",
                        f"from pathlib import Path; Path({str(marker)!r}).write_text('bad')",
                    ],
                    root,
                    source,
                )
            self.assertEqual(result, 1)
            self.assertFalse(marker.exists())

    def test_sandbox_child_requires_parent_configuration(self):
        _, source = self.make_source()
        errors = io.StringIO()
        with mock.patch.dict(os.environ, {"IA_LINUX_SANDBOX": "0"}):
            with redirect_stderr(errors):
                result = main(["--sandbox", "--sandbox-child", str(source)])
        self.assertEqual(result, 1)
        self.assertIn("parent", errors.getvalue())


if __name__ == "__main__":
    unittest.main()
