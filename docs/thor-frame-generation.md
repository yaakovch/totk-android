# TotK FG Lab: Thor multipliers and adaptive output

This is an **experimental fork** of [AurelioB/totk-android](https://github.com/AurelioB/totk-android),
starting from upstream commit `56c48513fe2197059957093c8f890a90b1d15a72`.
It makes the existing Qualcomm generation path accessible from the menu and adds
bounded output-target and producer-rate policies. It is intended for the AYN Thor.
The fork's changes are not a claim of upstream endorsement or device qualification.

## What you can select

Open **Graphics → Performance → Frame output**. This one control owns both the
game-frame policy and the generation policy. There is no separate frame-rate
switch that can accidentally disable the selected generation mode.

![Frame output set to Adaptive 120 with the matching live session's Resume action](images/fg-lab-frame-output-fg2.png)

Captured on the Thor in fg.2. The system FPS badge in this settings screenshot
measures the menu's own redraws. Gameplay measurements are recorded separately.

| Menu choice | Real game-frame ceiling | Generated-frame ceiling | Output target |
| --- | --- | --- | --- |
| **Native 30 fps / Native 40 fps / Native 60 fps / Native unlimited** | The rate named in the profile | None | Real game frames only |
| **60 fps · Original 2×** | Existing fixed 30 fps policy | One intermediate frame | Existing 60 fps interpolation |
| **60 fps · Thor 2×** | 30 fps | At most one predicted frame per real frame | Up to 60 fps |
| **90 fps · Thor 3×** | 30 fps | At most two predicted frames per real frame | Up to 90 fps |
| **120 fps · Thor 4×** | 30 fps | At most three predicted frames per real frame | Up to 120 fps |
| **Adaptive → target fps** | Up to 60 fps, reduced if the output target is lower | The count adapts to observed source intervals and output budget | Any whole-number target from 30 to 120 fps |

For Adaptive, an additional **Adaptive output target** row changes by one fps with the
arrows or D-pad. The default is 120. Its value is remembered when you select
another profile, and the row is hidden outside Adaptive. The details state the
real game-frame cap separately from the combined real-plus-generated output
target. A game cap of 60 in Adaptive therefore means that the game can produce up
to 60 real frames; it does not change a 120 output target into a 60 output target.

“4×” means up to four output pictures **including the real frame**, not four
generated frames plus the real one. A game delivering 28 real fps in fixed 4×
mode therefore has a ceiling of 112 output fps, with actual output potentially
lower. Adaptive can vary its count toward the chosen target instead of keeping
a fixed multiplier.

Generated images do not add game-simulation or input-response updates. A fixed
30 → 120 profile still runs the game at up to 30 real fps. Adaptive 120 allows up
to 60 real fps and adds images toward the output target, which makes it the
better first trial when the device has enough capacity for the higher real rate.

The generation modes are off by default. The original Smooth preset still
selects the original 30 → 60 interpolation with its existing timing and settings.
Existing settings migrate to their matching combined profile. Switching to a
Native profile explicitly turns generation off; changing the Adaptive target
keeps Adaptive selected. The output profile is the only frame-policy control.

## Applying a changed profile

These performance settings are chosen when a game process starts. They are not
applied live to an already running game. The game process keeps an immutable
session describing the settings it read at startup. The menu queries that live
session through the app's existing private Binder service so its main action can
say what will happen:

- **Start game** starts a new session with the selected settings.
- **Resume game** returns to an existing session whose launch settings still
  match the menu.
- **Restart with new settings** appears when the menu differs from the existing
  session, or the old session's launch settings cannot be verified.

The restart confirmation lets you resume first to save, or restart from the last
save. Restart uses the application's existing safe-close path and starts the new
process only after the previous process releases its game-data lock. Finishing
pending writes does not create a new game save: save in game first if you want to
keep your current progress. Ordinary Resume preserves the running session's
original configuration.

While the asynchronous query is pending, the action reads **Checking game
settings…**. A disconnected, dead or unknown session cannot establish a settings
match. The menu discards stale replies when the connection or visible activity
changes; a persisted snapshot or another process's `/proc` entry is not used as
proof that the current game has those settings.

## Display cadence and performance

The new Thor modes request a 120 Hz Android display mode. They do not override
Android's actual display mode or the user's system refresh-rate setting.
The native implementation continues to admit only the existing 60/120 Hz clock
ranges. On an actual 60 Hz display the output budget is capped at 60; unsupported
refresh clocks leave generation inactive.

A 120 Hz screen has a new display slot every approximately 8.33 ms. A 60 fps
output can use every second slot and a 120 fps output can use every slot. A 90 fps
output must mix intervals; it cannot have perfectly even 11.11 ms intervals on
that screen. Other targets that do not divide the physical refresh evenly have
the same limitation. A selectable target is a ceiling and scheduling request,
not a measurement of physical scanout.

The real game producer is limited independently after texture and GPU waits,
including after stalls and resets. It cannot make a catch-up burst because
generated frames are available. For custom targets below 60 fps, the effective
real-frame ceiling is reduced to the selected target; whole display intervals
can limit the real producer further, with eligible generated frames filling gaps.

Generation still needs two eligible sources, a valid scene and simulation clock,
and sufficient GPU time. It suspends below the existing 25 real fps threshold,
while loading, after scene/camera cuts and in other unsupported conditions.
Missed or rejected generated pictures are dropped; they do not become queued
work to be delivered later. Thermal limits, GPU contention and expensive scenes
can all prevent the selected target from being reached.

The performance overlay separates **REAL** (real-frame handoffs) from **OUT**
(all successful app handoffs, including generated frames). Its full panel reports
**GEN/S**, the generated handoffs observed in the trailing one-second window.
The selected target is not used as a measured rate. A ready generator with zero
observed generated handoffs reports **NO GEN**; warmup, cooldown and refusal
states retain their own labels. These are app presentation measurements, not
proof that Android physically scanned out every submitted image.

For selected Thor profiles, Android logcat's **TotkFG** tag records startup
admission/refusal, Qualcomm warmup and existing periodic generation summaries.
Use those diagnostics and Android display timestamps to distinguish real game
frames, generated attempts, accepted presentation and physical display behavior.
Visual review remains necessary for prediction artifacts and timing problems.

## Which engine it uses

**60 fps · Original 2×** preserves the existing camera/depth interpolation path.
The new **Thor** modes use the repository's existing Qualcomm/AFME prediction
backend, not Lossless Scaling. Prediction estimates a later scene from earlier
real scenes and composes the retained real HUD over it.

Upstream already includes an experimental Lossless Scaling backend for a user's
own purchased DLL, but explicitly disables adaptive LSFG pending repair and
qualification of a whole-scene doubling defect. This fork preserves that
restriction. It neither includes nor downloads `Lossless.dll`, proprietary
translated shaders, game files or console keys. No DLL is required for the new
Thor menu options.

The runtime's exact AYN Thor / Qualcomm / Turnip Adreno 740 admission remains in
place. The menu does not turn a different device into an admitted one. Unsupported
hardware or drivers keep real-only output; a failure is not silently replaced
with a different adaptive generator.

## Install and first trial

Use the **TotK FG Lab** APK, package **`com.aure.totk.test`**, version
**`1.1.0-fg.2`**. This is a separate application from upstream's `com.aure.totk`.
It uses its own private settings, saves and signing key. Keep the original
installed; the lab APK is not an update for its package.

1. Install the lab APK through Android's normal package installer. If fg.1 is
   already installed, install fg.2 as an update; do not uninstall the lab app.
   The update uses the same package and signing key and keeps its private data.
2. For a first lab install, complete its setup using your own game dump. A separate app does not
   automatically inherit the original app's private prepared game files.
3. If you want an existing save, export it through the original app's Saves
   menu and import the exported copy into the lab. Keep that export as a backup.
4. Set the Thor's main display to 120 Hz using its normal system controls.
5. Start with **Adaptive → 120 fps** for a real game rate up to 60 fps, or
   **60 fps · Thor 2×** for a 30 fps game. Device checks confirmed output above
   60 fps with Adaptive 120, approximately 60 fps with Thor 2×, and approximately
   90 fps with Adaptive 90. Fixed 3× and 4× need more GPU headroom and remain
   more variable. A lower render resolution can help 4×, but does not guarantee
   120 fps. Compare profiles in the same scene and see the
   [validation record](fg-lab-validation.md) for exact builds, measured cadence
   and remaining limitations.
6. The new modes use **Handheld** and **Native HUD On** while active. The screen
   settings show these effective values; your previous choices return when you
   leave the experiment. The GPU feed option is inactive during generation.

The final regular APK's recorded cave comparison favored **Adaptive 120**:
about **113.8 framework presentations/s** at Game default resolution, versus
about **58.5/s** for fixed 4× even with the lower **960×540** render setting.
Fixed 3× averaged approximately **86.9/s** at 960×540 in its separate cave check.
After restoring Adaptive 120, a repeat cave check measured approximately
**104–107/s**; performance varies between launches as well as scenes.
Fixed 4× reached approximately 114–116/s in the lighter title screen; that result
does not describe gameplay. A higher multiplier therefore does not necessarily
produce a higher delivered rate. See the validation record for sample durations,
frame counts and the distinction between framework timestamps and panel scanout.

For an initial performance comparison, use the same render resolution and the
same save/scene in each arm. If real FPS falls or the picture develops artifacts,
try a lower generation target or turn generation off. Do not use an on-screen
recording's FPS alone to judge the panel: recording can change GPU load.

Avoid running the two apps against the same writable game-data directory at the
same time. The lab's development version does not use the upstream stable updater.
Future lab updates must use the same lab signing key.

## Implementation contract

The new modes explicitly select the existing multi-output adaptive path with
`TOTK_FG_ADAPTIVE_SLOTS=0`. The newer prepared-slot path supports one child per
real source; this fork does not relabel it as a multi-child scheduler or remove
its ownership restrictions.

Common menu-generated values:

```ini
TOTK_FPS60=1
TOTK_FRAMEGEN=adaptive
TOTK_FRAMEGEN_ENGINE=qcom
TOTK_REALTIME=1
TOTK_FRAME_LAG=0
TOTK_FPS_AUTO=0
TOTK_UNCAPPED=0
DM_PRESENT_HZ=120
DM_PRESENT_INTERVAL=game
TOTK_PRESENT_SLOTS=1
TOTK_VK_PRESENT=ahb
TOTK_ACQUIRE_SLACK=0
TOTK_ACQUIRE_CLOCK=0
TOTK_PACE=0
TOTK_ASYNC_REPLAY=0
TOTK_FG_ADAPTIVE_SLOTS=0
TOTK_FG_ASYNC_RETIRE=on
TOTK_FG_ADAPTIVE_BACKPRESSURE=request
TOTK_FRAME_RATE_HINT=1
TOTK_FRAME_RATE_HINT_HZ=120
TOTK_OPERATION_MODE=handheld
TOTK_NATIVE_UI=1
```

| Mode | `TOTK_FG_OUTPUT_HZ` | `TOTK_FG_REAL_CAP_HZ` |
| --- | --- | --- |
| Thor 30 → 60 (2×) | `60` | `30` |
| Thor 30 → 90 (3×) | `90` | `30` |
| Thor 30 → 120 (4×) | `120` | `30` |
| Adaptive Thor | Selected integer `30`–`120` | `60` |

The native parser requires canonical integers and fails closed on invalid values.
The configured cap of 30 with target 60/90/120 identifies the fixed multiplier
profiles and limits children to one/two/three respectively. Adaptive uses a
configured cap of 60 even when a low output target reduces its effective cap.

Selected Thor output profiles use Android API 33's copied Choreographer timeline
entries: the real reservation and each generated child retain an actual
expected-present time, deadline and vsync ID. Reserving and enqueuing a new real
frame share the publication lock. Child phases come from that immutable display
anchor; simulation timestamps and already queued targets do not move.

Fixed Thor 3× and 4× reserve two physical refreshes of preparation time instead
of the one-refresh default used by Thor 2× and Adaptive. This gives sibling GPU
work an additional approximately 8.4 ms on the tested 120 Hz Thor. It also raises
the bounded image allocation from seven to eight buffers (one additional buffer
when FSR is active), while the asynchronous transaction limit stays at two. An
explicit developer `TOTK_FRAMEGEN_LEAD_REFRESHES` value retains precedence.
This changes only new reservations, not an existing output's target or deadline.

Fixed Thor 4× also serializes sibling issuance: before recording the second or
third generated image, it waits for the previous image's exact submitted GPU
ticket. That receipt is copied only after the image has been queued. Waiting is
bounded by the previous image's original API deadline and checks the source
epoch, window and display clock again. A missing, late or stale receipt forfeits
the remaining siblings; ordinary ownership and retirement still apply to work
already submitted. This avoids overlapping sibling work that repeatedly caused
a missing native GPU timestamp in the earlier device tests. It does not change
Thor 2×, Thor 3× or Adaptive, and does not change render resolution automatically.

Transactions keep Android's automatic timestamps and attach the selected frame
timeline immediately before publication. The desired-time setter is omitted,
including for real-only fallback. A missing, stale or expired API clock allows
automatic real presentation and grants no generated work. Generated jobs must
still pass source, GPU, epoch, window, order and deadline checks. The existing
two-context asynchronous retirement limit remains in force.

A generated GPU job can finish before its sibling costs and the interval's seal
are available. A read-only completion probe now distinguishes that pending state
from an invalid or over-budget result. It keeps the job and its source references
until the exact interval is complete or the original API deadline expires.
Publication still requires the existing measured total GPU-budget acceptance;
unfinished work is never treated as zero cost.

The fixed 4× pre-admission check can reuse a measured incremental GPU-cost
estimate within the existing 32-real-frame history window, alongside a fresh
real-frame estimate. Previously, a short generation gap discarded that measured
cost after four frames and reduced recovery to one unestimated probe per 30 real
frames. Reusing the recent measurement retains the same 30 ms predicted ceiling.
It does not authorize presentation: every generated image must still pass the
full current interval's actual GPU-cost check, including all sibling work. Missing,
invalid or over-budget current costs remain refusals. This policy applies only
to the admitted fixed 4× profile; other profiles retain their existing admission.

With neither new selector present, upstream's existing adaptive behavior is
retained. Setting either new selector requires explicit
`TOTK_FG_ADAPTIVE_SLOTS=0`. The ordinary off, locked, hybrid and original
interpolation paths remain outside this new policy. A developer's existing
`totk.env` still overrides menu settings and can cause the native gates to refuse
a combination; remove stale overrides when testing the menu alone.

## Validation boundaries

See [the build instructions](fg-lab-build.md) for reproducible source builds,
prebuilt-component provenance, signature verification and content auditing.
Host tests exercise settings migration, all 91 target values, invalid input,
real-frame caps, fractional counting, bounded child slots, strict release timing,
mode transitions and the preserved hardware/LSFG refusal gates.

The host policy checks use controlled inputs. Separate live device checks use the
installed ARM64 APK on the Thor, its existing game/save, Android presentation
fences and app handoff counters. The [validation record](fg-lab-validation.md)
identifies the exact APK checksum and source commit for each result. A short
scene test does not establish whole-game stability, motion quality, input latency,
power use or sustained 120 FPS. Framework present fences also do not constitute
an optical measurement of the panel's physical scanout.
