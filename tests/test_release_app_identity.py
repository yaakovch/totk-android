"""Exercise release CLI identity forwarding through the real APK manifest packer.

The native compiler, dex compiler and external signature verifier are replaced by
fixtures; the signed APK and content audit are real. No Android device or game
files are used. The built APK is independently decoded by the existing binary
manifest reader so an ignored override cannot accidentally target the live app.
"""
from contextlib import ExitStack
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'games/totk/android/apk'), str(Path(__file__).resolve().parent)]
import build_apk
from test_android_apk import manifest_elements

spec = importlib.util.spec_from_file_location('release_identity_build', ROOT / 'games/totk/android/build_release.py')
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)


class ReleaseAppIdentityTests(unittest.TestCase):
    def test_cli_identity_reaches_signed_manifest_and_keeps_upstream_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ndk = root / 'ndk'
            (ndk / 'build/cmake').mkdir(parents=True)
            (ndk / 'build/cmake/android.toolchain.cmake').touch()
            lib = root / 'libtotk.so'
            lib.write_bytes(b'\x7fELF' + bytes(60))
            dex = root / 'classes.dex'
            dex.write_bytes(b'dex\n035\0')
            key = root / 'test.pem'
            build_apk.load_key(key, None, make=True)
            assets = root / 'assets'
            (assets / 'licenses').mkdir(parents=True)
            (assets / 'licenses/fixture.txt').write_text('Synthetic packaging fixture.\n')

            def run_packer(cmd, log):
                self.assertEqual(Path(cmd[1]).name, 'build_apk.py')
                build_apk.main([str(arg) for arg in cmd[2:]])

            with ExitStack() as mocks:
                for name, value in (
                    ('build_native', [lib]), ('strip_debug', [lib]), ('release_translator', lib),
                    ('build_classes', dex), ('licence_texts', {}), ('stage_assets', assets),
                    ('check_turnip', None), ('source_commit', '0123456789ab'), ('git', '1767225600'),
                    ('verify_signatures', ['Verified using v3 scheme (APK Signature Scheme v3): true']),
                ):
                    mocks.enter_context(patch.object(release, name, return_value=value))
                mocks.enter_context(patch.object(release, 'run', side_effect=run_packer))
                mocks.enter_context(patch.object(build_apk, 'PSO_SOURCE', root / 'absent-pso.tsv'))
                # main() checks Python >=3.12; this fixture does not execute version-specific build dependencies.
                mocks.enter_context(patch.object(release.sys, 'version_info', (3, 12)))
                for extra, package, label in (
                    ([], 'com.aure.totk', 'TotK Native'),
                    (['--package', 'com.aure.totk.test', '--label', 'TotK FG Lab'],
                     'com.aure.totk.test', 'TotK FG Lab'),
                ):
                    with self.subTest(package=package):
                        output = root / f'{package}.apk'
                        release.main([
                            '--ndk', str(ndk), '--turnip', str(root / 'unused-driver.so'), '--key', str(key),
                            '--work', str(root / 'work'), '--out', str(output), '--version-code', '10101',
                            '--version-name', '1.1.0-fg.1', *extra,
                        ])
                        with zipfile.ZipFile(output) as apk:
                            manifest = manifest_elements(apk.read('AndroidManifest.xml'))
                            self.assertIn('META-INF/CERT.RSA', apk.namelist())
                        self.assertEqual(manifest['manifest'][(None, 'package')], (3, package))
                        self.assertEqual(manifest['application'][(build_apk.ANDROID_NS, 'label')], (3, label))
                        self.assertEqual(manifest['application'][(build_apk.ANDROID_NS, 'debuggable')], (0x12, 0))
                        self.assertEqual(manifest['manifest'][(build_apk.ANDROID_NS, 'versionName')], (3, '1.1.0-fg.1'))
                        self.assertEqual(release.audit_apk.audit(output), [])


if __name__ == '__main__':
    unittest.main()
