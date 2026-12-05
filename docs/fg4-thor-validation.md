# Neural frame generation: Thor repair and device validation

## Status

Device testing resumed on 5 December 2026. The first tested APK was
`1.1.0-fg.3` / `10103`, built from `c59810decd1c7ad0a235c18548c43d394bd63f52`.
Its SHA-256 is
`ea26e27b82b34fd25e8b0958c897ac43c26962782225a1c4984189cf62c5b279`.
It was installed as an in-place update of `com.aure.totk.test`, preserving
the existing game, shader cache, settings and save. The separate original
application was not replaced.

**The measurements below are the baseline, not verification of later repairs.**
The next candidate must be recorded separately with its exact source, APK hash,
installation and measured results. Host fixtures do not establish gameplay
performance or image quality on Thor.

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

Pending the rebuilt candidate. Record configuration acceptance, actual model
completion, budget behavior, presentation evidence and visual limitations
separately. A settings option reaching the renderer is not proof that it can
achieve its output ceiling on this device.

See [the settings contract and test matrix](fg3-neural-validation.md) for the
profile/asset/tuning requirements and engine provenance.
