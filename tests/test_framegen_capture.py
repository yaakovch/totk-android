"""Production adaptive capture routing plus optional actual Vulkan walker fixture.

The source contracts cover app-only callsites unavailable to the host presenter;
the --adaptive-capture executable exercises real walker/native-UI/SMAA GPU work
with genuine host AFME refusal, never a replacement generated-output backend.
"""
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
DRAW = ROOT / 'games/totk/android/gfx/vk_draw.c'


def function_body(source, name):
    match = re.search(r'\b' + re.escape(name) + r'\s*\([^;{}]*\)\s*\{', source)
    if not match:
        raise AssertionError(f'missing production function {name}')
    start = match.end() - 1
    depth = 0
    tokens = re.finditer(r'/\*.*?\*/|//[^\n]*|"(?:\\.|[^"\\])*"|[{}]',
                         source[start:], re.S)
    for token in tokens:
        value = token.group()
        if value == '{':
            depth += 1
        elif value == '}':
            depth -= 1
            if not depth:
                return source[start + 1:start + token.start()]
    raise AssertionError(f'unclosed production function {name}')


class FramegenCapture(unittest.TestCase):
    def test_actual_present_uses_shared_capture_and_end_selectors(self):
        source = DRAW.read_text()
        selector = function_body(source, 'fg_extract_requested_config')
        self.assertRegex(selector, r'!strcmp\(e,\s*"adaptive"\)')
        refresh = function_body(source, 'fg_extract_refresh')
        self.assertIn('fg_extract_requested_config()', refresh)
        self.assertIn('vk_fg_capturing()', refresh)
        self.assertIn('fg_extract_requested_config()', function_body(source, 'vk_fg_present_begin'))
        self.assertIn('vk_fg_extract_present(t)', function_body(source, 'vk_fg_present_begin'))
        end = function_body(source, 'vk_fg_present_end')
        self.assertIn('fg_extract_requested_config()', end)
        self.assertIn('vk_fg_extract_end()', end)
        self.assertIn('vk_fg_frame_end(fence)', end)
        present = function_body(source, 'mtl_present')
        self.assertIn('vk_fg_present_begin(t)', present)
        self.assertIn('vk_fg_present_end(vk_submit_now())', present)
        self.assertIn('vk_fg_present_begin(t)', function_body(source, 'vk_fg_test_present_begin'))
        self.assertIn('vk_fg_present_end(fence)', function_body(source, 'vk_fg_test_present_end'))

    def test_present_boundary_publishes_current_proof_or_negative_result(self):
        """Execute the actual boundary wrapper with controlled extractor results.

        The runtime bridge and call order are production code. Source/depth
        validity is an input fixture, not a GPU extraction or AFME-output claim.
        """
        body = function_body(DRAW.read_text(), 'vk_fg_present_begin')
        runtime = ROOT / 'games/totk/runtime'
        source = r'''
#include "fps_adaptive_runtime.h"
#include <assert.h>
#include <stdint.h>
#include <stdlib.h>
#include <stdio.h>
typedef int tex_t;
static uint64_t now = 1000000000;
static int requested = 1, vk_fg_extract_active = 1, input_valid = 1, cut = 0;
static struct { int probe_started, eligible; } FGX;
static int fg_extract_requested_config(void) { return requested; }
static uint64_t host_now_ns(void) { return now + 200000; }
static void vk_fg_extract_present(const tex_t *t) {
    assert(!runtime_fps_adaptive_snapshot().eligible);
    if (!vk_fg_extract_active || !t) return;
    FGX.probe_started = 1;
    FGX.eligible = input_valid;
    if (cut) runtime_fps_adaptive_reset();
}
void vk_fg_present_begin(const tex_t *t) {
''' + body + r'''
}
static runtime_fps_adaptive_frame frame(const tex_t *t, uint64_t draws) {
    now += 33333333;
    runtime_fps_adaptive_acquire(now - 1000000, 8333333, 2);
    runtime_fps_adaptive_step(now, 1.0f/30.0f);
    runtime_fps_adaptive_frame staged = runtime_fps_adaptive_present(now + 100000, draws, 0);
    assert(!staged.eligible && staged.present_id);
    vk_fg_present_begin(t);
    runtime_fps_adaptive_frame result = runtime_fps_adaptive_snapshot();
    if (!cut) assert(result.anchor_ns == staged.anchor_ns && result.sim_ns == staged.sim_ns);
    return result;
}
int main(void) {
    setenv("TOTK_FRAMEGEN", "adaptive", 1);
    setenv("TOTK_FRAMEGEN_ENGINE", "qcom", 1);
    setenv("TOTK_FPS60", "1", 1);
    setenv("TOTK_REALTIME", "1", 1);
    setenv("TOTK_FPS_AUTO", "0", 1);
    setenv("TOTK_UNCAPPED", "0", 1);
    setenv("TOTK_PRESENT_SLOTS", "1", 1);
    setenv("TOTK_NATIVE_UI", "1", 1);
    setenv("TOTK_ASYNC_REPLAY", "0", 1);
    setenv("TOTK_PACE", "0", 1);
    setenv("TOTK_FG_OUTPUT_HZ", "120", 1);
    setenv("TOTK_FG_REAL_CAP_HZ", "30", 1);
    setenv("TOTK_FG_ADAPTIVE_SLOTS", "0", 1);
    tex_t texture = 1;
    /* High-draw title/empty/missing-depth result: no renderer proof. */
    input_valid = 0;
    for (unsigned i=0; i<320; i++) assert(!frame(&texture,12000).eligible);
    input_valid = 1;
    runtime_fps_adaptive_frame f={0};
    for (unsigned i=0; i<320; i++) f=frame(&texture,1034);
    assert(f.eligible);
    /* Deliberately retain the old extractor bits: none may authorize these
     * early-return/inactive paths at the next present boundary. */
    assert(FGX.probe_started && FGX.eligible);
    assert(!frame(NULL,1034).eligible);
    assert(frame(&texture,1034).eligible);
    vk_fg_extract_active=0;
    assert(!frame(&texture,1034).eligible);
    vk_fg_extract_active=1;
    assert(frame(&texture,1034).eligible);
    requested=0;
    assert(!frame(&texture,1034).eligible);
    requested=1;
    assert(frame(&texture,1034).eligible);
    input_valid=0;
    assert(!frame(&texture,24000).eligible);
    input_valid=1;
    assert(frame(&texture,1034).eligible);
    cut=1;
    assert(!frame(&texture,1034).eligible);
    cut=0;
    assert(frame(&texture,1034).eligible);
    puts("pass: production present boundary publishes matching source proof and fails closed on absent/reset extraction");
}
'''
        with tempfile.TemporaryDirectory(prefix='totk-source-proof-') as directory:
            path = Path(directory) / 'probe.c'
            binary = Path(directory) / 'probe'
            path.write_text(source)
            result = subprocess.run([
                *shlex.split(os.environ.get('CC', 'cc')), '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror',
                '-D_GNU_SOURCE', '-DGPU_VK', '-DTOTK_VK_TESTS', '-I', str(runtime),
                str(path), str(runtime / 'fps_adaptive_runtime.c'), '-lm', '-pthread', '-o', str(binary)],
                capture_output=True, text=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            env = {key: value for key, value in os.environ.items()
                   if not key.startswith(('TOTK_', 'DM_'))}
            result = subprocess.run([str(binary)], env=env, capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn('pass: production present boundary', result.stdout)

    def test_generated_smaa_refreshes_primary_after_external_split(self):
        body = function_body(DRAW.read_text(), 'present_generated')
        producer = body.index('vk_fg_generate_phase(')
        post = body.index('vk_post_run(', producer)
        self.assertRegex(body[producer:post], r'cb\s*=\s*vk_cb\s*\(\s*\)\s*;')
        self.assertRegex(body[post:], r'vk_post_run\(cb,')

    def test_dropped_real_uses_same_temporal_cancel_as_host_fixture(self):
        source = DRAW.read_text()
        cancel = function_body(source, 'fg_adaptive_present_cancel')
        self.assertIn('runtime_fps_adaptive_reset()', cancel)
        self.assertIn('vk_fg_skip()', cancel)
        self.assertIn('fg_adaptive_present_cancel()', function_body(source, 'vk_fg_test_present_cancel'))
        self.assertIn('fg_adaptive_present_cancel()', function_body(source, 'present_window'))

    def test_actual_adaptive_walker_native_ui_and_smaa(self):
        executable = os.environ.get('TOTK_VKFRAMEGENTEST')
        seed = os.environ.get('TOTK_SHADER_SEED_DIR')
        if not executable or not seed:
            self.skipTest('Set TOTK_VKFRAMEGENTEST and TOTK_SHADER_SEED_DIR for actual Vulkan capture acceptance')
        executable = Path(executable).resolve()
        self.assertTrue(executable.is_file() and os.access(executable, os.X_OK), str(executable))
        self.assertTrue((Path(seed) / '.done').is_file(), 'complete owned vkdraw shader seed is required')
        env = {key: value for key, value in os.environ.items()
               if not key.startswith(('TOTK_', 'DM_'))}
        env['TOTK_SHADER_SEED_DIR'] = str(Path(seed).resolve())
        result = subprocess.run([str(executable), '--adaptive-capture'], env=env,
                                capture_output=True, text=True, timeout=180)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('adaptive capture: actual640-wide walker/nativeUI/history/frame-end', result.stdout)
        self.assertIn('no AFME output claim', result.stdout)


if __name__ == '__main__':
    unittest.main()
