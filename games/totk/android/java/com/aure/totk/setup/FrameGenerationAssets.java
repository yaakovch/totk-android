package com.aure.totk.setup;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.RandomAccessFile;
import java.nio.file.Files;
import java.nio.file.StandardCopyOption;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.LinkedHashMap;
import java.util.Map;

/** User-supplied generator assets. No proprietary shaders or model payloads are bundled with the app.
 * Plain Java so the bounded-copy, integrity and replacement contracts are exercised on the host. Call mutations
 * while holding the game's free lock; a running generator must never have its input files changed underneath it. */
final class FrameGenerationAssets {
    private FrameGenerationAssets() { }
    static final long MAX_DLL_BYTES = 64L * 1024 * 1024;
    static final String MAKO_VERSION = "1.24";
    static final String MAKO_ATTRIBUTION = "MAKO FG by Eugenio Segala";
    static final String MAKO_LICENSE = "CC BY-NC 4.0 · non-commercial research and educational use";
    // MAKO-FG revision 18d7d690515a658c993f84029b245cb710cb83f2. Original files, including licence, retained intact.
    static final String[] MODEL_NAMES = {"LICENSE", "weights.bin", "transport.spv", "ops.spv", "mixture.spv"};
    static final int[] MODEL_SIZES = {2071, 914, 24412, 53432, 22392};
    static final String[] MODEL_SHA256 = {
        "e990112837dcd5af880065d292f22f394f87c69912f957eabc54dc0285c6a7fc",
        "08ed3acfefa71a6d29a208e9a64c73d6593bfc2e83eb0230fe4f8d62ff7ea781",
        "d2285a08b046fcb40ef63254589df3e1defa43e11e8f1026dd9a10c922db992d",
        "431ec6d0224111435a62e9e1235d844cc9180083e9e5c79461b47d46a2b950ea",
        "f5395a370e03783273c68295c1b11215e8c0c7c978e07299b68d7e843d6c0e8e"
    };
    interface Source { InputStream open(String name) throws IOException; }
    static File dll(File files) { return new File(files, "lsfg/Lossless.dll"); }
    static File model(File files) { return new File(files, "mako"); }
    static boolean ready(File files, String engine) {
        try {
            if (engine.equals("lsfg")) validateDll(dll(files));
            else if (engine.equals("mako")) validateModel(model(files));
            else if (!engine.equals("qcom")) return false;
            return true;
        } catch (IOException | SecurityException invalid) { return false; }
    }
    static String status(File files, String engine) {
        if (engine.equals("qcom")) return "Built in · no model files";
        if (!ready(files, engine)) return engine.equals("mako") ? "MAKO model missing or invalid" : "Import your own Lossless.dll";
        return engine.equals("mako") ? "MAKO " + MAKO_VERSION + " · SHA-256 verified" : "DLL imported · shaders checked at game start";
    }
    static String startProblem(File files, Settings settings) {
        String engine = settings.get("frame_gen_engine");
        return settings.modelFrameGeneration() && !ready(files, engine) ? missingMessage(engine) : null;
    }
    static String missingMessage(String engine) {
        return engine.equals("mako") ? "Import the MAKO-FG 1.24 model folder in Graphics → Generation before starting this engine. "
                + "Keep LICENSE and the four model files together."
                : "Import Lossless.dll from your own installed copy of Lossless Scaling in Graphics → Generation before starting this engine.";
    }
    static void importDll(File files, InputStream source) throws IOException {
        File target = dll(files), directory = target.getParentFile();
        if (!directory.mkdirs() && !directory.isDirectory()) throw new IOException("Cannot create the private LSFG folder");
        File staged = File.createTempFile(".dll-import-", ".tmp", directory);
        try {
            copy(source, staged, MAX_DLL_BYTES);
            validateDll(staged);
            Files.move(staged.toPath(), target.toPath(), StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING);
        } finally { staged.delete(); }
    }
    static void importModel(File files, Source source) throws IOException {
        // Validate all payloads before touching an existing installation. A provider may fail half way through.
        Map<String, byte[]> verified = new LinkedHashMap<>();
        for (int i = 0; i < MODEL_NAMES.length; i++) {
            byte[] bytes;
            try (InputStream in = source.open(MODEL_NAMES[i])) { bytes = bounded(in, MODEL_SIZES[i]); }
            if (bytes.length != MODEL_SIZES[i] || !sha256(bytes).equals(MODEL_SHA256[i]))
                throw new IOException("MAKO " + MAKO_VERSION + " integrity check failed: " + MODEL_NAMES[i]);
            verified.put(MODEL_NAMES[i], bytes);
        }
        File target = model(files);
        // This release accepts one immutable model. Re-importing it cannot invalidate a good installation.
        if (ready(files, "mako")) return;
        File staged = Files.createTempDirectory(files.toPath(), ".mako-import-").toFile();
        File previous = null;
        try {
            for (Map.Entry<String, byte[]> item : verified.entrySet())
                try (FileOutputStream out = new FileOutputStream(new File(staged, item.getKey()))) {
                    out.write(item.getValue()); out.getFD().sync();
                }
            validateModel(staged);
            if (target.exists()) {
                previous = Files.createTempDirectory(files.toPath(), ".mako-previous-").toFile();
                Files.delete(previous.toPath());
                Files.move(target.toPath(), previous.toPath(), StandardCopyOption.ATOMIC_MOVE);
            }
            try { Files.move(staged.toPath(), target.toPath(), StandardCopyOption.ATOMIC_MOVE); }
            catch (IOException failed) {
                if (previous != null && !target.exists())
                    Files.move(previous.toPath(), target.toPath(), StandardCopyOption.ATOMIC_MOVE);
                throw failed;
            }
        } finally {
            erase(staged);
            if (previous != null && target.isDirectory()) erase(previous);
        }
    }
    static void remove(File files, String engine) throws IOException {
        if (engine.equals("lsfg")) Files.deleteIfExists(dll(files).toPath());
        else if (engine.equals("mako")) erase(model(files));
        else throw new IOException("This engine has no imported files");
    }
    static void validateModel(File directory) throws IOException {
        for (int i = 0; i < MODEL_NAMES.length; i++) {
            File item = new File(directory, MODEL_NAMES[i]);
            if (!item.isFile() || item.length() != MODEL_SIZES[i]) throw new IOException("Missing or invalid " + MODEL_NAMES[i]);
            try (InputStream in = new FileInputStream(item)) {
                if (!sha256(bounded(in, MODEL_SIZES[i])).equals(MODEL_SHA256[i])) throw new IOException("Wrong checksum: " + MODEL_NAMES[i]);
            }
        }
    }
    /** Validate the PE container, not a filename or an MZ-only stand-in. Native code still validates every shader
     * resource and its compatibility with the selected Vulkan device; importing is not proof of a running engine. */
    static void validateDll(File file) throws IOException {
        if (!file.isFile() || file.length() < 256 || file.length() > MAX_DLL_BYTES)
            throw new IOException("Choose a Lossless.dll between 256 bytes and 64 MiB");
        try (RandomAccessFile in = new RandomAccessFile(file, "r")) {
            if (u16(in, 0) != 0x5a4d) throw new IOException("The selected file is not a Windows DLL");
            long pe = u32(in, 0x3c), length = in.length();
            if (pe < 64 || pe > length - 24 || u32(in, pe) != 0x4550) throw new IOException("Invalid PE header");
            int sections = u16(in, pe + 6), optional = u16(in, pe + 20), characteristics = u16(in, pe + 22);
            if (sections < 1 || sections > 96 || (characteristics & 0x2000) == 0)
                throw new IOException("The selected PE file is not a supported DLL");
            long opt = pe + 24, sectionTable = opt + optional;
            if (optional < 136 || sectionTable > length - sections * 40L) throw new IOException("Truncated DLL headers");
            int magic = u16(in, opt);
            int directories = magic == 0x20b ? 112 : magic == 0x10b ? 96 : -1;
            if (directories < 0 || optional < directories + 24 || u32(in, opt + directories - 4) < 3)
                throw new IOException("DLL resource directory is missing");
            long resourceRva = u32(in, opt + directories + 16), resourceBytes = u32(in, opt + directories + 20);
            if (resourceRva == 0 || resourceBytes < 16) throw new IOException("DLL shader resources are missing");
            boolean mapped = false;
            for (int i = 0; i < sections; i++) {
                long section = sectionTable + i * 40L;
                long address = u32(in, section + 12), bytes = u32(in, section + 16), offset = u32(in, section + 20);
                if (bytes > 0 && (offset > length || bytes > length - offset)) throw new IOException("Truncated DLL section");
                if (resourceRva >= address && resourceRva - address < bytes
                        && resourceBytes <= bytes - (resourceRva - address)) mapped = true;
            }
            if (!mapped) throw new IOException("DLL resource data is outside its sections");
        }
    }
    private static int u16(RandomAccessFile in, long offset) throws IOException {
        in.seek(offset); return in.readUnsignedByte() | in.readUnsignedByte() << 8;
    }
    private static long u32(RandomAccessFile in, long offset) throws IOException {
        in.seek(offset); return (long) in.readUnsignedByte() | (long) in.readUnsignedByte() << 8
                | (long) in.readUnsignedByte() << 16 | (long) in.readUnsignedByte() << 24;
    }
    static byte[] bounded(InputStream in, long maximum) throws IOException {
        if (in == null) throw new IOException("The selected file could not be opened");
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buffer = new byte[16384];
        for (int count; (count = in.read(buffer)) != -1;) {
            if (count == 0) { int value = in.read(); if (value < 0) break; out.write(value); }
            else out.write(buffer, 0, count);
            if (out.size() > maximum) throw new IOException("The selected file exceeds its size limit");
        }
        return out.toByteArray();
    }
    private static void copy(InputStream in, File destination, long maximum) throws IOException {
        if (in == null) throw new IOException("The selected file could not be opened");
        try (FileOutputStream out = new FileOutputStream(destination)) {
            byte[] buffer = new byte[65536]; long total = 0;
            for (int count; (count = in.read(buffer)) != -1;) {
                if (count == 0) { int value = in.read(); if (value < 0) break; total++; if (total > maximum) throw new IOException("DLL exceeds 64 MiB"); out.write(value); }
                else { total += count; if (total > maximum) throw new IOException("DLL exceeds 64 MiB"); out.write(buffer, 0, count); }
            }
            out.getFD().sync();
        }
    }
    private static String sha256(byte[] value) {
        try {
            byte[] hash = MessageDigest.getInstance("SHA-256").digest(value);
            StringBuilder result = new StringBuilder(64);
            for (byte b : hash) result.append(String.format(java.util.Locale.ROOT, "%02x", b & 255));
            return result.toString();
        } catch (NoSuchAlgorithmException impossible) { throw new AssertionError(impossible); }
    }
    private static void erase(File item) throws IOException {
        if (!Files.exists(item.toPath(), java.nio.file.LinkOption.NOFOLLOW_LINKS)) return;
        if (item.isDirectory() && !Files.isSymbolicLink(item.toPath())) {
            File[] children = item.listFiles();
            if (children == null) throw new IOException("Cannot read private model folder");
            for (File child : children) erase(child);
        }
        Files.deleteIfExists(item.toPath());
    }
}
