# Neural frame generation: Thor repair and device validation

## Status

Device testing resumed on 5 December 2026. The first tested APK was
`1.1.0-fg.3` / `10103`, built from `c59810decd1c7ad0a235c18548c43d394bd63f52`.
Its SHA-256 is
`ea26e27b82b34fd25e8b0958c897ac43c26962782225a1c4984189cf62c5b279`.
It was installed as an in-place update of `com.aure.totk.test`, preserving
the existing game, shader cache, settings and save. The separate original
application was not replaced.

**The Baseline observations subsection describes FG.3 only.** Candidate results
below separately record the partial FG.4 device tests and the FG.5 build, which
has not been installed or device-tested. FG.4 remains the installed test version.
Host fixtures do not establish gameplay performance or image quality on Thor.

## Device and method

- AYN Thor, Android 13, Snapdragon 8 Gen 2 class (`QCS8550`), main display
  1920 × 1080. The application's observed 120 Hz mode had approximately
  8.399 ms refresh intervals (about 119.06 Hz in the sampled windows).
- Release APK, bundled Turnip driver, no root, no debug build, no private-data
  extraction. ADB over the user's authorized wireless connection drove the
  actual Android settings and document picker.
- Repeated scene: the existing Beneath Hyrule Castle save, stationary on the
  stairs. Camera checks used a bounded, symmetric right-stick movement with
  neutral release; no movement through the level or new save was required.
- Changes used the application's Restart or Close game protocol. The observed
  native close logged `save=idle` and pipeline-cache flush before exit. There
  was no uninstall or forced termination of an active game.
- The scoped `TotkFG`/`TotkSetup` log records configuration, model completion,
  budget, app handoffs and framework present-fence cadence. Model jobs and
  app handoffs are not physical scanout. A complete 300-pair fence window is
  stronger presentation evidence, but still does not measure the panel with
  an external high-speed camera.
- Screenshots and Android screen recording perturb workload. The one recorded
  video changed presentation timing and is excluded from steady performance
  comparisons. Static screenshots establish visible content, not interpolation
  smoothness or every motion-artifact case.

The user-owned Lossless Scaling DLL was imported through `ACTION_OPEN_DOCUMENT`.
The pinned MAKO 1.24 folder was imported through `ACTION_OPEN_DOCUMENT_TREE`.
Both were copied into private app storage by the application's import code.
No proprietary DLL/model payload was added to the repository or APK.

## Baseline observations (`c59810d`)

Both engines used Performance, 50% motion-analysis scale and Auto precision,
with Game default render resolution. The actual selected precision was logged;
it was not inferred from the setting alone.

| Case | Runtime evidence | Presentation evidence and result |
| --- | --- | --- |
| MAKO 2× | PID 11992; 1920 × 1080 model input/output; FP16 motion / FP32 learned blend; steady model mean about 5.33 ms; 1,656 timed jobs with zero missing timing at a sampled point | Real about 29.77 fps. Complete fence-window mean 17.077 ms, about 58.56 results/s; other windows near 58–59. Occasional gaps remain. |
| MAKO 4× | PID 16007; three independent analyses, about 5.36 ms each; observed UI full GPU cost about 14.7 ms real + 18.5 ms generated | **Reproduced failure.** Almost all groups rejected by the 30 ms GPU ceiling: roughly 290 pre-admission overloads per 300 real frames and only 2–8 generated handoffs. Output stayed near 30. The model was running, but useful 4× presentation was not. |
| LSFG 2× | PID 16794; 1280 × 720; native FP16 SPIR-V resources from the DLL; model mean about 2.084 ms; zero missing timing | Typical 300-real window: 289 generated, 286 handed off, three output arbitration drops. Complete fence-window mean 16.972 ms, about 58.92 results/s, with occasional longer gaps. |
| LSFG 4× | PID 17816; model mean about 2.05 ms; whole GPU cost fit the limit; active presentation pool was eight | Output exceeded 100 but did not stay at 120. One 300-real window had 759 generated handoffs and 79 no-buffer failures. Good complete fence windows measured 8.596–8.875 ms, about 112.7–116.3 results/s. |
| LSFG Adaptive 120 | PID 19345; correct requested 120 / real cap 60 / observed clock 120; real about 59.54 fps; model mean around 1.62 ms after warmup | A complete fence window measured 9.074–9.100 ms, about 109.9–110.2 results/s. Output/arbitration losses remained. |
| LSFG Adaptive 73 | PID 20369; UI and native log both retained 73, real cap 60; no silent reset to 60 | **Below target.** Some steady windows had only 9–15 generated outputs per 300 real frames, with 19–54 pre-admission overloads. This is a scheduling/budget problem, not loss of the saved custom target. |

These are selected complete windows and scoped diagnostic observations, not a
claim of sustained rates in every scene. Title/loading observations and cave
observations were distinguished while testing; loading/settling states correctly
withheld generation until a valid source chain existed.

## Repairs motivated by the baseline

1. **Source readiness deadline.** A neural child reads the newer endpoint, while
   the retained older real picture can already be presented. Its source fence
   must meet the child's unchanged deadline. The old association incorrectly
   required it to meet the predecessor's deadline. The correction retains
   source/output fence validity, epoch, window, clock and final ordering checks.
2. **Bounded presentation capacity.** Retained neural 4× can have nine distinct
   buffer owners. The existing maximum already allowed nine, but the active
   neural pool selected eight. Neural 4× and Adaptive now reserve the needed
   capacity without weakening retirement or transaction limits.
3. **Affordable child count.** Predict generation from authenticated complete
   per-child Vulkan submissions, including composition/post/copy, then choose
   the number of phases before scheduling them. A reduced group uses correctly
   spaced phases. The exact current full-interval GPU ceiling remains the final
   publication gate. Missing timing never means zero cost.
4. **MAKO analysis reuse.** Keep one immutable pair's motion analysis across
   separately submitted children. Each child still has its own output, timing
   and deadline. Producer ownership and every final downstream-reader ticket
   pin the pair; new capture serials invalidate analysis even if image handles
   are reused.

The implementation deliberately keeps both neural engines at a maximum of
three generated pictures per real frame. Adaptive's 120 fps value is a total
output ceiling; below 30 real fps, even that maximum cannot reach 120.

## Candidate results

### FG.4 build and installation

`1.1.0-fg.4` / `10104` was built from the clean source
`bcaec869d662aa5f4d0f5e67b5566a591cdce031` and installed in place successfully.
APK SHA-256:
`3646d538504a352f0ae3e018487c6a776d8f2d2ac47922ada704c8308b98b987`.
Its signing certificate matches the preceding Lab installation; package, game,
save and imported assets were preserved.

The real Android NDK/Java build passed, all three APK signature schemes verified,
and the package content audit passed with 75 entries and seven native libraries.
The release APK/app-identity suite passed 14 tests; the status/driver/logcat suite
passed 20. A combined Linux/JDK 17 run passed 87 settings, session, assets,
controls, budget, retention, capacity, publication and frame-lag tests. Its
publication fixture executed 170 checks. The MAKO real-model Lavapipe suite
passed all three fixtures, including 16 tuning combinations, eight FP16 cases,
queued sibling submissions and exact incremental-versus-batch pixels.

These focused results do not make the full macOS workflow green. The earlier
`c59810d` run had 32 failures and 27 errors among 1,071 tests. The directly
introduced frame-lag fixture extraction defect was repaired without weakening
its assertions. The `bcaec86` workflow reached its ten-minute limit while still
running tests, and was cancelled; subsequent sanitizer steps did not run.
Other host/platform/numerical failures remain unresolved in that full workflow.

### First device comparison

LSFG Adaptive 73 was tested under PID 29776 with the same default tuning and
Game default resolution. Both the UI and native startup retained the 73 fps
target and 60 real-frame cap. Imported DLL compatibility and native FP16 context
creation succeeded after the update and after the invalid-DLL preservation test.

A settled 300-real cave window reported approximately 59.51 real fps,
52 recorded children, 49 generated handoffs and zero GPU-budget refusals.
Complete framework-fence windows measured 14.333–14.532 ms on average
(about 68.8–69.8 results/s). This improves on the baseline's roughly 60–62,
but **does not achieve the 73 fps target**. Three output-arbitration losses
remained in the sampled window. The fixed count planner's sensitivity to
isolated short real intervals is being investigated separately from GPU cost.

MAKO 4× was then selected through the real menu and the game was restarted via
the save-safe protocol. PID 318 reported the correct 120 target / 30 real cap /
three-child maximum and MAKO `model-ready`, Performance, 0.50 flow and FP16
enabled. Wireless access was lost immediately after initialization: the captured
log contains no MAKO context, generation completion or gameplay window for
FG.4. Tailscale subsequently reported Thor offline; both known ADB endpoints
were unreachable. **This is an incomplete test, not an engine pass or a proven
engine crash.**

The remaining device rate/tuning/lifecycle/import matrix is still pending.
Record configuration acceptance, actual model completion, budget behavior,
presentation evidence and visual limitations separately. A settings option
reaching the renderer is not proof that it can achieve its output ceiling.

### Additional Adaptive correction after the disconnect

Source analysis reproduced a separate count-policy defect: a single interval
shorter than the requested output period erased the count planner's qualified
history, causing another 500 ms warmup. The coarse FG.4 device log cannot prove
the exact short intervals that caused the observed gaps, so that attribution
still requires the new device diagnostic.

Two conservative alternatives were compared. Both keep exact negative time
credit, so short real intervals must be paid back before more generated work
is earned. The selected option preserves demand history across transient jitter
but retains the existing qualification delay after genuinely sustained faster
real output. The alternative kept a one-child qualification floor and recovered
sooner after a fast regime, but added persistent state that was unnecessary for
the isolated-jitter defect.

In a 1,200-interval CPU scenario at approximately 59.51 real fps with a 73 fps
target, all policies granted 266 children for steady input. Introducing one
13 ms interval and a compensating 20.608 ms interval every 90 presents reduced
the old policy to 183 grants; the selected correction retained 266. These are
**deterministic count-policy results, not new Thor FPS measurements**.

The correction is restricted to explicit neural Adaptive profiles. Fixed
multiplier, Qualcomm and Original behavior is preserved. Eight new tests passed,
including 546,000 randomized observations over all targets 30–120 and both
supported clocks, sustained-fast recovery, debt repayment, overflow and reset
boundaries. The same tests passed under UBSan. Unchanged legacy goldens passed
112,340 checks; an independent one-million-observation differential found
identical returned counts and original state fields on the legacy path.

The once-per-300-present `[framegen-neural-count]` diagnostic records actual
short intervals, retained history, debt, warmup and qualification transitions.
GPU completion, API-slot selection and immutable presentation deadlines remain
separate gates. The FG.5 device run must qualify this correction.

### FG.5 build — not installed or device-tested

`1.1.0-fg.5` / `10105` was built from the clean source
`566758845b66c109d6f46ad566f7a81916a697ca`, including the additional neural Adaptive
count-policy correction above. APK SHA-256:
`0c31bc98276fcc1d885a751cf9ab2446f06457ed89ff251f88526ce80c7015c4`.
The Android build, package audit and APK signature verification succeeded.
These checks do not resolve the outstanding full-workflow limitations recorded
under FG.4, and do not establish a device performance result for FG.5.

The APK is available in the [FG.5 draft release](https://github.com/yaakovch/totk-android/releases/tag/untagged-ccfb82eb9b7365558f87).
The draft targets the exact source commit above; later documentation commits do
not change the built APK's identity.

**FG.5 has not been installed or tested on Thor. FG.4 / `10104` remains
installed.** Thor went offline during FG.4 MAKO 4× initialization and remains
unreachable. There is no FG.5 gameplay, output-rate or visual-quality result.
After reconnection, installation and a fresh device run must qualify the new
planner and the remaining rate/tuning/lifecycle/import matrix.

### Repeatable hardware tuning check

[android_neural_matrix.ps1](../tools/android_neural_matrix.ps1) drives the real
menu for the 16 tuning combinations of one engine. It requires an explicit
installed version and initial tuple, fixed 2× / 960 × 540, valid imported files,
a new game process, matching native configuration, timed generation, accepted
handoffs and framework-fence evidence. Every input targets display 0. An ADB
failure stops the run immediately; unique validated captures prevent stale
screenshots being accepted as evidence.

The committed helper was copied to Windows with a matching SHA-256 and parsed
successfully by PowerShell 5.1. **It has not yet run on hardware.** Start with one
case to verify the Thor's exact display-focus/XML format before running the
matrix. Saved screenshots still require scene and visual-quality review.

See [the settings contract and test matrix](fg3-neural-validation.md) for the
profile/asset/tuning requirements and engine provenance.
