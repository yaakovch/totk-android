"""Compile and execute the native DLL shader-interface regression fixture."""
import pathlib
import shutil
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
BACKEND = ROOT / "games/totk/android/third_party/lsfg"


class LsfgSpirvTest(unittest.TestCase):
    def test_native_shader_interface(self):
        compiler = shutil.which("c++") or shutil.which("g++")
        if not compiler:
            self.skipTest("C++20 compiler unavailable")
        with tempfile.TemporaryDirectory(prefix="totk-lsfg-spirv-") as directory:
            executable = pathlib.Path(directory) / "spirv-test"
            build = subprocess.run([
                compiler, "-std=c++20", "-Wall", "-Wextra", "-Werror", "-O2",
                "-I", str(BACKEND), str(ROOT / "tests/test_lsfg_spirv.cpp"),
                str(BACKEND / "spirv.cpp"), "-o", str(executable),
            ], capture_output=True, text=True, timeout=60)
            self.assertEqual(build.returncode, 0, build.stdout + build.stderr)
            result = subprocess.run([str(executable)], capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("PASS LSFG native shader interface", result.stdout)


if __name__ == "__main__":
    unittest.main()
