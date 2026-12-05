# MAKO-FG V1.24 compatibility backend

This opt-in library uses **Bloodframe's independent motion estimator** and the
unchanged MAKO-FG V1.24 learned blend. It is experimental and is **not the official
MAKO runtime**. No Lossless.dll is needed.

## Provenance and model

The MIT runtime, shaders, package reader and portable verification fixtures derive
from [ducvd89/bloodframe](https://github.com/ducvd89/bloodframe) at
`f4ac713aef58d9403a136e179b3b0d163d85eb66`. The original MIT notice is in LICENSE.md.
Volk comes from the existing sibling LSFG dependency and retains its own MIT notice.

The separately obtained model is **MAKO FG by Eugenio Segala**, V1.24, from immutable
Hugging Face revision `18d7d690515a658c993f84029b245cb710cb83f2`. Its model files and
shaders are CC BY-NC 4.0 with the release's non-commercial research/educational
conditions. Keep its LICENSE and attribution with the model. `release.json` pins
all five original files by SHA-256. The native loader independently rejects altered
weights and transport shader before allocating Vulkan resources.

No original model weights, model shader bytecode, official runtime binary, or GPL
MAKO Renderer code is vendored or automatically included in the APK. Download a
verified, flat import folder outside the repository with:

```sh
python3 fetch_model.py --out /path/to/mako-import
```

## Host-owned Vulkan integration

`api.h` is the private C ABI. `libtotk_mako.so` has isolated volk dispatch and
borrows the renderer's instance, physical device and logical device. It creates no
device, queue, AHardwareBuffer transport, semaphore, command pool, command buffer or
fence. The host retains every input/output and owns submission, exact GPU queries,
presentation and retirement.

Contexts support one to three distinct RGBA8 outputs and arbitrary ordered phases
in `[0,1]`. A batch computes both endpoint pyramids and the motion field once, then
the guidance and learned blend for each output. The incremental
`totk_mako_record_phase` entry point preserves that same analysis across separately
submitted children: the first successful call records analysis and synthesis, and
later calls record only guidance and learned synthesis for their requested phase.
Each call writes a different output image and its own two timestamps. Commands
must be submitted in recording order on the same host queue. This retains each
child's individual presentation deadline without repeating motion analysis.

The renderer has three bounded pair contexts, each with three output images.
Capture serials identify image **contents**; reused Vulkan handles do not imply
cached motion is still valid. A producer lease prevents a fast first child from
releasing the pair while later siblings are being recorded. Each recorded child
then pins it through its exact final submission, including downstream output
copies. All producer and reader ownership must finish before rebind or destruction.
Rebinding, including identical handles for new captures, clears analysis. Rebuilding
both pyramids then avoids reliance on another context's history or implicit frame
alternation. If every pair is still busy, generation is forfeited for that attempt.

Sources must be distinct snapshots, entering and leaving
`SHADER_READ_ONLY_OPTIMAL`. Sampled RGBA8/BGRA8 UNORM or **SDR** RGBA16F sources are supported.
The shader uses floating-point sampled images, but its storage output is fixed
RGBA8; the backend does not perform HDR tone mapping. Outputs enter UNDEFINED on
first recording and GENERAL thereafter, leaving GENERAL with shader and transfer
read visibility. Initial internal image transitions happen in the caller's first
primary. `totk_mako_abandon` invalidates a context when a recorded command buffer is
discarded before submission. It rejects further recording and rebind; the host
retires it after any earlier submitted readers, then creates a fresh context.

All calls are serialized by the renderer. Rebind and destruction require retirement
of every covering command and every output reader. Recording performs no allocation,
descriptor write, submit or wait. The caller resets the optional two-entry query
pool; timestamps enclose all generated work and transitions. Do not present a result
until its actual submission and GPU timing have passed the host's normal checks.

`half_enabled` means the host actually enabled `shaderFloat16` on its VkDevice.
When true, the motion-analysis pipelines prefer FP16 with a FP32 pipeline fallback.
The original learned blend is always FP32. A device reporting feature support is
insufficient if the host did not enable it at device creation.

## Controls and limits

- Flow scale: 0.25 to 1.0, default 0.5. This scales motion analysis, not final output.
- Performance mode: narrower coarse search and one fewer refinement level. It is
  Bloodframe's mode, not MAKO's unpublished official Performance model.
- Precision: FP16 motion when enabled; otherwise FP32. Blend remains FP32.
- At most three generated children per pair, including adaptive output: up to 4×
  total. Real-rate, display and GPU-budget limits can reduce the achieved output.
- Geometry: 2–8192 in each dimension, at most 8,294,400 pixels; odd extents supported.
- Both backends have interpolation latency. More output frames do not improve the
  input rate of the real game simulation.
- Official motion search, thin-object stage, scene-cut logic and motion-reuse modes
  are not implemented. Repeated textures, disocclusion, fast turns and scene cuts
  can show artifacts; static HUD protection is a heuristic.

## Build and verification

Requires C++20, CMake 3.18+, Vulkan headers, and a **host** `glslangValidator`,
`glslang` or NDK `glslc` executable even for an Android cross build. The MAKO shaders authored by
Bloodframe compile during the build and are embedded. Example Android target:

```sh
cmake -S . -B /path/to/mako-build \
  -DCMAKE_TOOLCHAIN_FILE="$NDK/build/cmake/android.toolchain.cmake" \
  -DANDROID_ABI=arm64-v8a -DANDROID_PLATFORM=android-33 \
  -DANDROID_STL=c++_shared -DCMAKE_BUILD_TYPE=Release
cmake --build /path/to/mako-build --target totk_mako -j4
```

The library uses the NDK's libc++_shared.so, already shipped for LSFG. Host tests
execute the real released model, rather than substituting a mock shader:

```sh
cmake -S . -B /path/to/mako-host -DTOTK_MAKO_HOST_TEST=ON \
  -DTOTK_MAKO_MODEL=/path/to/mako-import
cmake --build /path/to/mako-host -j4
ctest --test-dir /path/to/mako-host --output-on-failure
```

The package fixture covers hashes, known weight layout, truncated/corrupted data
and altered shader rejection. The GPU fixture compares the released learned blend
with an independent CPU evaluation, distinguishes it from a crossfade, checks
stationary and endpoint frames, known translation, three phases, lower flow,
performance mode, odd extents and phase validation. A settings matrix covers both
quality choices, all four flow scales and FP32/FP16 when enabled on the test device;
each case uses 2×, 3×, 4× and arbitrary phases. The C ABI is exercised with actual
borrowed images, including format/alias rejection, rebind, retirement and shutdown.
The incremental path must match batch pixels exactly across the same matrix. An
actual Vulkan dispatch observer verifies that the first child includes analysis
and subsequent children issue only the two phase-specific passes. Reused source
handles with new contents, abandoned initial recordings, per-child timestamps and
an event-gated downstream GPU copy exercise the production pair-lease helper. That
last fixture proves an earlier model fence cannot release a still-pending output
reader. A separate portable fixture covers zero/reversed capture serials, duplicate
tickets, producer closure, capacity and poisoned context reuse.

Such synthetic checks do not establish Thor driver compatibility or gameplay
quality; the integration must also be exercised on the target device with its
actual Vulkan loader and game scenes. Device diagnostics expose fresh/reused model
means and pair-capacity misses separately from presented-frame measurements.

### Repair found during integration

Bloodframe's original `flow.comp` charged only `0.04` for an out-of-frame sample,
although a valid normalized luma difference can be as large as `1.0`. A changing
flat area could therefore appear to match better by moving beyond the image edge.
The resulting false motion caused the learned blend to reject a warped endpoint
and keep nearly the previous frame at several requested phases.

The copied shader now charges `1.0`, the maximum valid difference, for invalid
samples. This changes Bloodframe's motion estimator only; the original model
weights and released transport shader remain byte-for-byte unchanged.

On 2026-12-05, both the unmodified upstream runtime/test and the initial same-device
adapter failed the original full-image CPU-reference assertion on Mesa 25.0.7
Lavapipe (LLVM 19.1.7). The adapter's maximum normalized channel error was
`0.726034`. With the invalid-sample correction, that error is `0.00138706`, below
the unchanged `1.1/255` tolerance. No image-quality assertion was weakened.

The repaired build passed the package and GPU fixtures, including 16 settings
combinations with eight confirmed FP16 executions. On the deterministic eight-pixel
translation fixture, full-flow quality had squared error `0` versus crossfade
`233753`; the lowest-flow Performance configuration remained better than crossfade
(`105136` in FP32). These numbers describe a small synthetic correctness fixture,
not performance or image quality of TotK gameplay on the Thor.
