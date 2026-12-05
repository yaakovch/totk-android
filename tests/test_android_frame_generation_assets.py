"""Private FG asset import transactions on the host JVM.

The DLL fixtures are synthetic PE containers, never LSFG shaders. MAKO copy/failure tests use an explicitly
substituted synthetic manifest in the test process; they prove integrity/atomicity, not image generation.
The real pinned manifest is independently compared with the vendored native backend when present.
"""
from pathlib import Path
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'games/totk/android/java/com/aure/totk/setup/FrameGenerationAssets.java'
PROBE = r'''package com.aure.totk.setup;
import java.io.*;
import java.nio.*;
import java.nio.file.*;
import java.security.*;
import java.util.*;
public class AssetProbe {
    static void require(boolean value, String message) { if (!value) throw new AssertionError(message); }
    interface Action { void run() throws Exception; }
    static void fails(Action action) throws Exception { try { action.run(); } catch (IOException expected) { return; } throw new AssertionError("did not refuse"); }
    static byte[] dll() {
        byte[] data = new byte[1024]; ByteBuffer b = ByteBuffer.wrap(data).order(ByteOrder.LITTLE_ENDIAN);
        b.putShort(0, (short)0x5a4d); b.putInt(0x3c, 0x80); b.putInt(0x80, 0x4550);
        b.putShort(0x84, (short)0x8664); b.putShort(0x86, (short)1); b.putShort(0x94, (short)240); b.putShort(0x96, (short)0x2000);
        int opt = 0x98; b.putShort(opt, (short)0x20b); b.putInt(opt+108, 16); b.putInt(opt+128, 0x1000); b.putInt(opt+132, 512);
        int sec = opt+240; b.putInt(sec+12, 0x1000); b.putInt(sec+16, 512); b.putInt(sec+20, 512);
        return data;
    }
    static String digest(byte[] value) throws Exception {
        StringBuilder b = new StringBuilder(); for (byte v:MessageDigest.getInstance("SHA-256").digest(value)) b.append(String.format("%02x",v & 255)); return b.toString();
    }
    static Map<String,byte[]> syntheticModel() throws Exception {
        Map<String,byte[]> data = new LinkedHashMap<>();
        for(int i=0;i<FrameGenerationAssets.MODEL_NAMES.length;i++) {
            String name = FrameGenerationAssets.MODEL_NAMES[i]; byte[] bytes = ("synthetic test fixture " + name).getBytes(java.nio.charset.StandardCharsets.UTF_8);
            FrameGenerationAssets.MODEL_SIZES[i] = bytes.length; FrameGenerationAssets.MODEL_SHA256[i] = digest(bytes); data.put(name,bytes);
        }
        return data;
    }
    static FrameGenerationAssets.Source source(Map<String,byte[]> data) {
        return name -> { if(!data.containsKey(name)) throw new FileNotFoundException(name); return new ByteArrayInputStream(data.get(name)); };
    }
    public static void main(String[] args) throws Exception {
        File files = new File(args[1]); files.mkdirs(); String mode = args[0];
        switch(mode) {
            case "dll-valid": {
                byte[] data=dll(); FrameGenerationAssets.importDll(files,new ByteArrayInputStream(data));
                require(FrameGenerationAssets.ready(files,"lsfg"),"valid PE container unavailable");
                require(Arrays.equals(Files.readAllBytes(FrameGenerationAssets.dll(files).toPath()),data),"copy changed");
                require(FrameGenerationAssets.status(files,"lsfg").contains("checked at game start"),"must not claim running engine"); break;
            }
            case "dll-refusal-preserves": {
                byte[] good=dll(); FrameGenerationAssets.importDll(files,new ByteArrayInputStream(good));
                for(int broken=0;broken<5;broken++) {
                    byte[] data=dll(); ByteBuffer b=ByteBuffer.wrap(data).order(ByteOrder.LITTLE_ENDIAN);
                    if(broken==0)b.putShort(0,(short)0); if(broken==1)b.putInt(0x3c,Integer.MAX_VALUE);
                    if(broken==2)b.putShort(0x96,(short)0); if(broken==3)b.putInt(0x98+128,0x6000);
                    if(broken==4)b.putInt(0x98+240+16,Integer.MAX_VALUE);
                    fails(()->FrameGenerationAssets.importDll(files,new ByteArrayInputStream(data)));
                    require(Arrays.equals(Files.readAllBytes(FrameGenerationAssets.dll(files).toPath()),good),"invalid DLL replaced working copy");
                }
                require(FrameGenerationAssets.dll(files).getParentFile().list().length==1,"temporary DLL leaked"); break;
            }
            case "dll-stream-failure": {
                byte[] good=dll(); FrameGenerationAssets.importDll(files,new ByteArrayInputStream(good));
                InputStream broken=new InputStream(){ int position; public int read()throws IOException {if(position++<70)return 0;throw new IOException("provider gone");}};
                fails(()->FrameGenerationAssets.importDll(files,broken));
                require(Arrays.equals(Files.readAllBytes(FrameGenerationAssets.dll(files).toPath()),good),"provider failure replaced old DLL");
                require(FrameGenerationAssets.dll(files).getParentFile().list().length==1,"partial DLL remained"); break;
            }
            case "dll-size-bound": {
                InputStream huge=new InputStream(){long remaining=FrameGenerationAssets.MAX_DLL_BYTES+1;
                    public int read(){if(remaining--<=0)return -1;return 0;}
                    public int read(byte[] b,int off,int len){if(remaining<=0)return -1;int n=(int)Math.min(remaining,len);Arrays.fill(b,off,off+n,(byte)0);remaining-=n;return n;}};
                fails(()->FrameGenerationAssets.importDll(files,huge)); require(!FrameGenerationAssets.dll(files).exists(),"oversized DLL installed");break;
            }
            case "model-valid": {
                Map<String,byte[]> data=syntheticModel(); FrameGenerationAssets.importModel(files,source(data));
                require(FrameGenerationAssets.ready(files,"mako"),"verified fixture unavailable");
                require(FrameGenerationAssets.model(files).list().length==5,"model package incomplete");
                for(String name:FrameGenerationAssets.MODEL_NAMES)require(Arrays.equals(Files.readAllBytes(new File(FrameGenerationAssets.model(files),name).toPath()),data.get(name)),"model copy altered");
                FrameGenerationAssets.importModel(files,source(data)); require(files.list().length==1,"reimport leaked staging");break;
            }
            case "model-refusal-preserves": {
                Map<String,byte[]> data=syntheticModel(); FrameGenerationAssets.importModel(files,source(data));
                for(String name:FrameGenerationAssets.MODEL_NAMES) {
                    Map<String,byte[]> invalid=new LinkedHashMap<>(data); byte[] bad=data.get(name).clone(); bad[0]^=1;invalid.put(name,bad);
                    fails(()->FrameGenerationAssets.importModel(files,source(invalid)));
                    require(FrameGenerationAssets.ready(files,"mako"),"bad import invalidated good model");
                }
                require(files.list().length==1,"invalid import leaked staging");break;
            }
            case "model-partial-refusal": {
                Map<String,byte[]> data=syntheticModel(); data.remove("mixture.spv");
                fails(()->FrameGenerationAssets.importModel(files,source(data)));require(!FrameGenerationAssets.model(files).exists(),"partial model installed");
                final Map<String,byte[]> noLicense=syntheticModel(); noLicense.remove("LICENSE");
                fails(()->FrameGenerationAssets.importModel(files,source(noLicense)));require(!FrameGenerationAssets.ready(files,"mako"),"missing licence accepted");break;
            }
            case "model-repair": {
                Map<String,byte[]> data=syntheticModel(); File target=FrameGenerationAssets.model(files);target.mkdirs();
                Files.writeString(new File(target,"weights.bin").toPath(),"broken");
                FrameGenerationAssets.importModel(files,source(data));require(FrameGenerationAssets.ready(files,"mako"),"corrupt model not repaired");
                require(files.list().length==1,"repair leaked previous directory");
                Files.writeString(new File(target,"LICENSE").toPath(),"tampered");require(!FrameGenerationAssets.ready(files,"mako"),"corrupt model still ready");break;
            }
            case "remove": {
                FrameGenerationAssets.importDll(files,new ByteArrayInputStream(dll()));Map<String,byte[]>data=syntheticModel();FrameGenerationAssets.importModel(files,source(data));
                FrameGenerationAssets.remove(files,"lsfg");require(!FrameGenerationAssets.ready(files,"lsfg")&&FrameGenerationAssets.ready(files,"mako"),"DLL removal touched model");
                FrameGenerationAssets.remove(files,"mako");require(!FrameGenerationAssets.ready(files,"mako"),"model removal failed");
                FrameGenerationAssets.remove(files,"mako");break;
            }
            case "start-gate": {
                Settings settings=new Settings(Map.of("frame_gen","qcom4x","frame_gen_engine","lsfg"),"QCS8550");
                require(FrameGenerationAssets.startProblem(files,settings)!=null,"missing LSFG allowed startup");
                settings.set("frame_output","native40");
                require(FrameGenerationAssets.startProblem(files,settings)==null,"Native retained engine blocked startup");
                settings.set("frame_output","on");
                require(FrameGenerationAssets.startProblem(files,settings)==null,"Original retained engine blocked startup");
                settings.set("frame_output","adaptive"); settings.set("frame_gen_engine","mako");
                require(FrameGenerationAssets.startProblem(files,settings)!=null,"missing MAKO allowed startup");
                Map<String,byte[]> data=syntheticModel();FrameGenerationAssets.importModel(files,source(data));
                require(FrameGenerationAssets.startProblem(files,settings)==null,"verified MAKO model blocked startup");
                settings.set("frame_gen_engine","qcom");
                require(FrameGenerationAssets.startProblem(files,settings)==null,"built-in engine blocked startup");break;
            }
            case "bounded-stream": {
                fails(()->FrameGenerationAssets.bounded(new ByteArrayInputStream(new byte[17]),16));
                fails(()->FrameGenerationAssets.bounded(null,16));
                require(FrameGenerationAssets.ready(files,"qcom")&&!FrameGenerationAssets.ready(files,"unknown"),"wrong built-in status");break;
            }
            default:throw new IllegalArgumentException(mode);
        }
        System.out.println("PASS " + mode);
    }
}
'''

class FrameGenerationAssetsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.javac, cls.java = shutil.which('javac'), shutil.which('java')
        if not cls.javac or not cls.java:
            raise unittest.SkipTest('javac/java not found')
        cls.temp = tempfile.TemporaryDirectory(prefix='totk-fg-assets-')
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name)
        probe = cls.root / 'AssetProbe.java'
        probe.write_text(PROBE)
        compiled = subprocess.run([cls.javac, '--release', '17', '-d', str(cls.root), str(SOURCE), str(SOURCE.parent / 'Settings.java'), str(probe)],
                                  capture_output=True, text=True)
        if compiled.returncode:
            raise AssertionError(compiled.stderr)

    def test_import_integrity_replacement_and_removal_contracts(self):
        cases = ('dll-valid', 'dll-refusal-preserves', 'dll-stream-failure', 'dll-size-bound',
                 'model-valid', 'model-refusal-preserves', 'model-partial-refusal', 'model-repair', 'remove', 'bounded-stream', 'start-gate')
        for case in cases:
            with self.subTest(case=case):
                result = subprocess.run([self.java, '-cp', str(self.root), 'com.aure.totk.setup.AssetProbe', case, str(self.root / case)],
                                        check=True, capture_output=True, text=True, timeout=30)
                self.assertEqual(result.stdout.strip(), 'PASS ' + case)

    def test_java_model_hashes_match_pinned_native_manifest(self):
        manifest_path = ROOT / 'games/totk/android/third_party/mako/release.json'
        manifest = json.loads(manifest_path.read_text())
        hashes = re.findall(r'"([0-9a-f]{64})"', SOURCE.read_text())
        self.assertEqual(set(hashes), set(manifest['files'].values()))
        self.assertEqual(manifest['version'], '1.24')
        self.assertEqual(manifest['revision'], '18d7d690515a658c993f84029b245cb710cb83f2')


if __name__ == '__main__':
    unittest.main()
