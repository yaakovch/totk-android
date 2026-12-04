"""Host fixture for the one Linux proc-file boundary in production GameSettings.

macOS has no /proc. Redirect only the exact pathname in a generated source copy;
the production stat parser, capture, persistence and immutable session code stay
unchanged. Every host uses the same controlled proc records, including Linux.
"""
from pathlib import Path


HOST_PROC = r'''package com.aure.totk;
import java.io.*;
import java.nio.file.*;
public final class GameSettingsHostProc {
    public static final String START="9876543210";
    public static Path path() {
        return new File(System.getProperty("totk.test.proc"),ProcessHandle.current().pid()+"/stat").toPath();
    }
    public static void prepare(File root) throws IOException {
        File proc=new File(root,"proc");
        System.setProperty("totk.test.proc",proc.getAbsolutePath());
        Files.createDirectories(path().getParent());
        valid();
    }
    public static void valid() throws IOException {
        // Linux field 22 follows state plus 18 fields. Embedded parentheses and
        // spaces in comm exercise the production final-')' parser boundary.
        Files.writeString(path(),ProcessHandle.current().pid()+" (test (process) name) S"+" 0".repeat(18)+" "+START+" 0\n");
    }
    private GameSettingsHostProc() {}
}
'''


def game_settings_sources(java: Path, work: Path):
    source = (java / 'GameSettings.java').read_text()
    original = 'new File("/proc/" + pid + "/stat")'
    replacement = 'new File(System.getProperty("totk.test.proc"), pid + "/stat")'
    if source.count(original) != 1:
        raise AssertionError('review the production proc-file boundary before updating the host fixture')
    fixture = work / 'GameSettings.java'
    fixture.write_text(source.replace(original, replacement, 1))
    host_proc = work / 'GameSettingsHostProc.java'
    host_proc.write_text(HOST_PROC)
    return [fixture, host_proc]
