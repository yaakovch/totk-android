# FG.3 neural engines: settings contract and validation

## Status — 2026-12-05

**Thor validation is partial.** FG.3 (`c59810d`) supplied the baseline. FG.4
(`bcaec86`, version code `10104`) was built, installed and partly tested after the
readiness, capacity and neural workload repairs. Its LSFG Adaptive 73 result
improved but remained below target; its MAKO 4× test ended at initialization when
wireless access was lost, without a captured gameplay result.

FG.5 (`566758845b66c109d6f46ad566f7a81916a697ca`, version code `10105`) has been
built with the additional neural Adaptive count-policy correction. It is
**not installed or device-tested**; FG.4 remains the installed test version and
Thor remains offline. See the [build identities and validation record](fg4-thor-validation.md)
for the APK hashes, [FG.5 draft download](https://github.com/yaakovch/totk-android/releases/tag/untagged-ccfb82eb9b7365558f87),
executed checks and pending device matrix.

Host results do not establish Android driver compatibility, gameplay quality,
sustained output rate or physical scanout. An available APK is not a device pass.

The existing [FG Lab packaging guide](fg-lab-build.md) and
[fg.2 Thor findings](thor-frame-generation.md) provide background. Their earlier
device screenshots and measurements do not qualify these new engines.

## One output policy, three separate engines

**Graphics → Performance → Frame output** owns the real-frame policy and generated
output target together. **Generation engine** selects Qualcomm, Lossless Scaling
or **MAKO · experimental** for the generated profiles. It does not select another
rate policy. The Generation tab contains engine-specific tuning and imported-file
status; Native and Original keep the saved engine choice inactive.

| Frame output | Real-game ceiling | Generated output |
| --- | --- | --- |
| Native 30 / 40 / 60 | Selected rate | None |
| Native unlimited | Existing 120 fps safety ceiling | None |
| Original 2× | Existing 30 fps policy | Existing camera-based 30 → 60 path |
| 2× / 3× / 4× | 30 fps | Selected engine; at most 1 / 2 / 3 generated pictures per real frame, toward 60 / 90 / 120 total fps |
| Adaptive | Up to `min(60, target)` real fps | Selected engine; any whole-number total-output target from 30 through 120 |

The Adaptive target appears only in Adaptive and is remembered across profile
changes. Fixed profiles ignore that saved target. Legacy persisted IDs
`qcom2x`, `qcom3x`, `qcom4x` now identify engine-independent rate policies, preserving
old settings. The selected-engine fixed and Adaptive profiles retain Handheld +
Native HUD requirements and hide the irrelevant latency/GPU-feed controls while
preserving saved values. Original keeps its existing profile behavior.
Changes apply to a new game process; the existing session comparison determines
whether the action is Resume or Restart with new settings.

| Engine | Inputs and temporal behavior | Imported asset |
| --- | --- | --- |
| Qualcomm | Existing prediction path; no retained interpolation interval added by this change | None |
| Lossless Scaling | Same-device Vulkan LSFG interpolation between older/current pre-UI scenes, with retained HUD composition | User-owned `Lossless.dll`; shader resources are read, Windows code is not executed |
| MAKO experimental | Bloodframe motion estimation plus the unchanged MAKO-FG 1.24 learned blend, using display-encoded SDR pictures including HUD | Pinned model folder and original license; not the official MAKO runtime |

LSFG and MAKO retain one real picture until the next real picture exists. They
release the older real first, followed only by phases strictly inside that pair;
the newer real becomes the next pair's older real. This adds one real interval
of interpolation latency. Generated images do not increase simulation or input
update rate. An engine refusal produces real-only output and a diagnostic, not a
silent substitution of a different generator.

Targets remain ceilings. The policy requests 120 Hz, admits supported 60/120 Hz
clocks, and cannot produce 120 displayed pictures on a 60 Hz screen. Targets such
as 73 or 90 have uneven cadence on a fixed 120 Hz display. Scene eligibility,
GPU budget, source readiness and child deadlines may reduce output.

Both neural engines generate **at most three pictures per real frame**, including
Adaptive: at most 4× the real frame rate. Below 30 real fps, a 120 fps target is
unreachable even before GPU, display and deadline limits. The neural workload
policy may reduce the child count further before selecting phases; a fixed 4×
profile remains an upper limit. Qualcomm keeps its existing adaptive count policy.

Neural 4× admits nine presentation buffers within the existing nine-slot allocation
bound. A reachable overlap consists of three compositor-owned pictures, one prior
child held by the presenter, both real pair members, and three new children.
Default neural 2×/3× retain seven/eight slots; neural Adaptive reserves up to nine.
This does not increase transaction capacity, change source-history count or free
pixels before GPU/compositor retirement. Allocations remain lazy; prolonged
backpressure can still cause work to be forfeited.

Adaptive retains the existing **30 ms full-interval GPU ceiling**. Its 60 real
fps setting is a maximum, not a promise to preserve 60 real fps while adding
model work. Prioritizing the output target can reduce the real frame rate; this
tradeoff must be measured alongside output cadence and input latency. A separate
strict 15 ms policy would prevent that tradeoff but would also refuse generation
when the real GPU work alone exceeds 15 ms. This candidate keeps the existing
policy while requiring complete measured costs for every generated sibling.

## Tuning and asset contract

Both optional engines save independent controls: Performance/Quality, flow scale
0.25/0.5/0.75/1.0, and Auto/FP32 precision. Defaults are **Performance, 0.5, Auto**.
Flow changes motion-analysis resolution, not final picture size. Auto prefers an
enabled compatible FP16 implementation and permits diagnosed FP32 fallback.
MAKO's learned blend remains FP32; its quality choices control Bloodframe's motion
estimator. Log the actual shader/precision choice, not just the requested option.

Imports copy into private app storage while holding the game's free lock:

| Asset | Validation and expected behavior |
| --- | --- |
| `files/lsfg/Lossless.dll` | At most 64 MiB; staged bounded copy, PE structure checks and atomic replacement. Import success does not certify compatible model shaders; native initialization checks them. |
| `files/mako/` | Exact SHA-256 and sizes for `LICENSE`, `weights.bin`, `transport.spv`, `ops.spv`, `mixture.spv`, pinned in [release.json](../games/totk/android/third_party/mako/release.json). Accept a flat folder or the original `LICENSE` plus `model/` layout. Validate everything before replacement. |

Malformed, incomplete or failed imports must preserve the last good asset set.
Cancel leaves it unchanged. Import/removal requires a closed game. Missing assets
block only an active optional-engine profile and offer Import or an explicit
Native 30 choice. Removing one engine's files does not affect the other engine.
No proprietary DLL, derived proprietary shader, original MAKO model binary or
official runtime binary is included in this repository/APK.

The Android picker uses `ACTION_OPEN_DOCUMENT` plus `CATEGORY_OPENABLE` for the
DLL and `ACTION_OPEN_DOCUMENT_TREE` for MAKO, requesting read access and copying
immediately. Persistent source access is unnecessary. On Android 11+, select an
ordinary extracted model subfolder: the storage root and Download root cannot be
selected as document trees, and `Android/data` and `Android/obb` are restricted.
See the [Android Storage Access Framework guide](https://developer.android.com/training/data-storage/shared/documents-files).
Actual picker/provider behavior remains a device check.

## Evidence already available

| Evidence | Scope and limit |
| --- | --- |
| [Settings tests](../tests/test_android_settings.py), [session tests](../tests/test_android_game_settings.py), [setup controls](../tests/test_android_setup_controls.py) | Executed host Java checks for profile ownership, every integer target's labels/storage, selected/inactive engine environment, tuning, preservation and session identity. No Android visual evidence. |
| [Asset tests](../tests/test_android_frame_generation_assets.py) | Host transaction, malformed-input and manifest checks; transaction fixtures use synthetic inputs. A separate production-manifest import of the five real pinned MAKO files also passed. No SAF provider evidence. |
| [Neural policy test](../tests/test_framegen_neural_policy.py) | Passed executable C checks of retained order, phase bounds, epoch/window/gap transitions, complete sibling cost, invalid samples and overload refusal. GPU costs and identities are deterministic fixtures. |
| [Presenter arbitration test](../tests/test_framegen_adaptive_publication.py), [neural capacity test](../tests/test_framegen_neural_capacity.py) | Execute production metadata/decision and pool-selection/allocation code. A current source may complete after its retained predecessor's deadline but must meet the child's unchanged deadline. The ownership fixture reproduces an eight-slot neural child refusal and nine-slot admission while preserving release guards. Scalar fixtures, not Android timing or FPS evidence. |
| [LSFG backend README](../games/totk/android/third_party/lsfg/README.md) and [MAKO backend README](../games/totk/android/third_party/mako/README.md) | Backend provenance, executed host fixtures and their limitations. Keep real-model shader tests distinct from DLL-free/mock interface tests. Neither is Thor qualification. |

## Final-candidate Thor matrix

Use a reproducible moving camera scene plus a demanding scene. Capture the launch
configuration, device/driver, effective display mode, engine/model identity,
temperature/power mode, and the exact APK for each run. These are final-candidate
verification gates; baseline observations do not mark later source fixes passed.

| Area | Required cases | Pass condition |
| --- | --- | --- |
| Profile regressions | Native 30/40/60/unlimited and Original 2×; repeat Native with missing optional assets | Correct cap/backend, no inactive asset gate or model initialization; saved choices survive |
| Engine × rate | Each engine at fixed 2×/3×/4× and Adaptive 30/59/60/61/73/90/119/120 | Correct effective cap/target; arbitrary target preserved; no hidden conflicting rate setting |
| Neural tuning | Each neural engine: 2 quality modes × 4 flow scales × 2 precision modes = 16 combinations | Requested controls reach the runtime; actual precision logged; complete outputs and valid model timing |
| Extents and composition | Lowest render size, quarter flow, supported AA/upscalers; HUD, map/text and screen edges | No extent rejection hidden as success, stale HUD, black frame, corrupted edge or double transfer encoding |
| Picker and imports | DLL; both MAKO layouts; bad hash/missing file; cancel; provider failure; activity recreation; replacement/removal | Correct request/engine, actionable error, last good assets preserved, private copy survives restart |
| UI/session | Touch and controller, every row/value, defaults, tab focus, restart/resume comparison | No clipping/overlap or lost settings; running session stays immutable until restart |
| Lifecycle/pressure | First pair, loading/menu, cut, pause/resume, window/display change, below-25-fps scene, buffer pressure | Monotonic image order, real-only recovery, no stale cross-epoch child or permanently busy slot |
| Timing/budget | Stable 30→60/90/120, 60→120 where affordable, neural Adaptive below 30 real fps, overload and missed deadlines | At most three neural children, GPU work includes all siblings, and output may remain below target; late/refused pictures are retired, not displayed later |

Run the 16 tuning combinations at one stable output profile; use the default
tuning for the rate sweep. Verify all integer target entries with the host test
and inspect boundary/custom values on the device. Record failures as failures;
lowering quality or changing engines is a separate result.

Measure **real render rate**, **model-recorded/timed outputs**, **accepted app
handoffs**, and **displayed cadence** separately. Compare ordered intermediate
pictures and trace phase/source IDs; a game's 30/60 FPS badge cannot establish
generation. The app's REAL/OUT/GEN/S counters describe app handoffs, not proof of
SurfaceFlinger scanout. Use available display/presentation evidence and label any
unmeasured scanout outcome unknown. Check artifacts and input latency as well as
throughput; a high submission count alone is not a successful result.

## Sources and licenses

- LSFG integration: [README](../games/totk/android/third_party/lsfg/README.md),
  [LICENSE](../games/totk/android/third_party/lsfg/LICENSE.md) and its dependency notices.
- MAKO compatibility runtime: [README](../games/totk/android/third_party/mako/README.md),
  [MIT runtime LICENSE](../games/totk/android/third_party/mako/LICENSE.md).
- MAKO FG by Eugenio Segala: model revision
  `18d7d690515a658c993f84029b245cb710cb83f2`, CC BY-NC 4.0 with the release's
  non-commercial research/educational conditions. Preserve the original imported
  `LICENSE`; the manifest pins its bytes along with the model files.
