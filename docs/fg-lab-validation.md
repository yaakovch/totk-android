# TotK FG Lab fg.2: experimental release validation

This is the validation record for **1.1.0-fg.2 / 10102**, tested on an AYN Thor
on **2026-12-04**. The release is the experimental prerelease
**fg-lab-v1.1.0-fg.2**. It is not a qualified stable release. The exact regular
APK below was installed as an update after the prior game process closed; no
uninstall was used. The bounded device checks are complete, with their measured
results and limits below.

## Released APK and device results

**Regular APK source:**
`5dec2ad25273645173b60123b1260262a18b5c82`. It includes the fixed-4× headroom
explanation and two narrowly scoped native changes: sequential sibling issuance
through exact GPU completion receipts, and use of the existing measured
incremental-cost window when admitting new fixed-4× work. The production policy
requires the exact 30-real-to-120-output profile with an admitted Android output
timeline. It leaves Thor 2×, Thor 3× and Adaptive policy unchanged. Missing or
expired history still uses the limited probe path. Publication still requires
the current output's actual completed costs, identity, deadlines and unchanged
30 ms budget. The regular APK passed the full Android build and independent
verification gates without diagnostic macros, using the ordinary pinned driver.
Its SHA-256 is
`a84c3fc9a1fe59a4e9829b148e5f74c81333874e5867a30d829d1be76c3dd9b2`.
Both production fixed-4× status markers are present in the packaged native
library, while all three diagnostic-only markers are absent. The build-time
receipt is preserved unchanged;
the following device results refer to this exact source and hash.

| Check on the current regular APK | Observed result | Limit |
| --- | --- | --- |
| Install and identity | Update installation succeeded with the existing app ID, version code and signing certificate. | This establishes installation, not runtime output. |
| Thor 4×, selected 960×540, title screen | Three complete 300-fence windows had mean intervals of **8.708 / 8.791 / 8.595 ms**, approximately **114.8 / 113.8 / 116.3 fps**. All 300 fences in each window signaled; missing, repeated and reversed counts were zero. Real delivery was about **29.764 fps**. | This is the title screen, not cave gameplay or a locked 120 fps claim. |
| Thor 4×, selected 960×540, cave | Across **201.586 s** of steady gameplay, 39 wholly in-game fence windows contained **11,689 valid sampled intervals**, weighted mean **17.0854 ms**, about **58.53 fps**. Real delivery stayed **29.752–29.784 fps**. No permanent generator refusal or QCOM timeout occurred in the full 275.516 s capture. | Active generation and bounded stability improved, but this scene did **not** sustain 120 fps. Window averages ranged roughly **50.0–70.0 fps**, with uneven pacing and actual-budget refusals. |
| Thor 3×, selected 960×540, cave | Across **60.471 s** of wholly in-cave observation, 16 matching fence windows contained **4,798 valid intervals**, weighted mean **11.50988 ms**, about **86.88 fps**. Real delivery stayed **29.748–29.772 fps**. | Window averages ranged roughly **79.7–88.6 fps**. This is a short control near the requested 90 target, not a locked 90 or long-run qualification. |
| Adaptive 120, Game default resolution, cave | Across **136.095 s** of the conservative gameplay sample, 50 wholly post-warmup fence windows contained **14,994 valid intervals**, weighted mean **8.78559 ms**, about **113.82 fps**. Real delivery stayed **59.174–59.580 fps**. | Window averages ranged roughly **101.7–119.1 fps**. This is observed output near 114 on average, not guaranteed or locked 120. |
| Current menu and unchanged-settings Resume | The final menu showed **Adaptive → 120 fps**, target **120**, **Game default** resolution, matching live settings and a fully visible **Resume game** action. Pressing Resume retained the same game process. | Confirms the live session and complete labels on the tested device. |

![Final Frame output menu with Adaptive 120, matching settings and Resume game](images/fg-lab-frame-output-fg2.png)

The final unchanged-settings check retained process 6490 before and after Resume.
After loading the cave again in that restored session, three final complete
300-result fence windows averaged **9.376 / 9.405 / 9.602 ms**, approximately
**104.1–106.7 fps**, with 300 signaled fences and zero missing, repeated or
reversed observations in each. The real game still ran about 59.5–59.6 fps
and handed off 234–236 generated frames per 300 real frames. This repeat
check demonstrates variation between launches; the earlier 113.82 fps average
is a measured sample, not a guarantee for every session. Evidence:
`fg2-5dec2ad-adaptive120-restored.log`.
The public screenshot is the settings menu only; gameplay images and raw device
logs remain outside the source repository. The upper-left OS FPS badge measures
the open menu in this screenshot; the gameplay results come from the separate
recorded samples above.

At the 1,200-real-frame title report, the app generated 820 outputs and handed
off 810 generated frames per 300 real frames, with six actual-cost refusals. Those
handoff counts corroborate active generation; the independent framework-fence
cadence above supplies the output timing evidence. The unchanged refusal is
retained when current work exceeds budget.

The final fixed-4× cave aggregate contains 6,000 real observations, 7,457
generated jobs and 5,800 successful generated handoffs. Reported combined
handoffs were 11,801, about 58.54/s; real-plus-generated counts differ by one
frame at an asynchronous reporting boundary. There were 2,746 preliminary
overload refusals, 1,599 actual-cost refusals, 34 completion skips for missing
required budget/timing evidence, 54 late cases and 486 cooldown skips.
The completion skips do not identify a specific driver failure. QCOM missing,
disjoint and timeout counters
were all zero. Typical fence intervals had a median around 8.40 ms but a 95th
percentile around 33.60 ms, so this is not uniformly paced 120 output. Ten
boundary pairs were excluded and one 301-sample window was capped at 300; no
missing pairs or lost history were reported. The full capture contained 9,632
generated jobs without a permanent refusal, suspension, missing-timestamp,
QCOM-timeout or quarantine log entry. That is a bounded successful stability
check, not proof that the previous fault can never recur. The positive
114–116 fps title-screen result must not be used to describe cave gameplay.

The final Adaptive 120 cave sample contains 8,100 real observations, 7,360
generated handoffs (about 54.08/s) and 15,459 combined handoffs (about 113.59/s).
The independent weighted fence rate of 113.82/s agrees with those counters.
There were no missing fence observations or lost history; budget, QCOM-missing
and QCOM-timeout counters were zero. The capture includes the final bounded
1.6-second camera pan. This is evidence of the presentation cadence, not an
optical scanout measurement or a comprehensive motion-artifact assessment.

The fixed-3× control on this exact APK contains 1,800 real observations, 3,465
generated jobs and 3,456 generated handoffs in the conservative 60.471-second
cave window. Combined handoffs were 5,256, about 86.92/s, consistent with the
86.88/s framework-fence result. There were no pre-/post-budget overloads,
missing completion evidence, QCOM missing/disjoint/timeout counters, missing
fence pairs or lost history. Two boundary pairs were excluded. Two deadline-late
outcomes and eight cooldown skips remained. Across the full captured run, 7,420
generated jobs were recorded without permanent refusal, suspension,
timestamp-error or quarantine log entries. Neither fixed-4× production marker was active.
Evidence: `fg2-5dec2ad-3x-540p.log`. The shorter scene coverage is retained as a
limit rather than presented as extended stability testing.

Changing the settings to Adaptive 120 and Game default resolution then used the
explicit restart path: the previous game process closed and a new process
started with a 60 fps real cap and lead 1. The fixed-4× production markers were
not active in that profile. Current evidence files are
`fg2-5dec2ad-4x-540p.log` and `fg2-5dec2ad-adaptive120-720p.log`, with the matching
gameplay screenshots retained privately. Only a final settings-menu screenshot
is intended for the public documentation.

## Historical comparison builds and diagnostic arms

**Source for the earlier Adaptive 120 and Thor 2× performance samples:**
`d8315b9cf82fa99379a327c6e23ca959e9dbf4b8`.
Its exact APK checksum appears in the provenance table below. It was installed
as an update after the previous game process closed through the app's close
protocol. **Compositor baseline source:**
`7d7e974d1b9a19832b951982311b0872fb2a1b42`.

**Earlier regular source with completed comparison samples:**
`7ba682e2dfc00a17aa6ed85e80d16f64097ca24b`. It adds a two-refresh default lead
for Thor 3×/4× while retaining explicit override precedence, and repairs the host
fixtures described below. Its release APK passed all build checks with diagnostic
logging compiled out. Adaptive 90 had a complete framework-cadence sample near
90 fps; Thor 3× improved but remained variable, and Thor 4× failed with the native
timestamp error. These are results of that earlier build, not the current
regular qualification candidate.

**Follow-up diagnostic source:**
`8ad57f2e511fc32d751aed92788b75d6e4165c17`, built with
`PROFILE_FLAGS=-DTOTK_FG_LAB_DIAG_LOGCAT=1`. This separate APK adds actual
command-buffer submission and retirement receipts and enables the existing
native-log mirror only for the selected Lab output profiles when no explicit
`TOTK_LOGCAT` value exists. Its build checks passed, and the device reproduced
the missing source timestamp with the submission and retirement receipts below.
Its logging overhead excludes it from output-rate qualification. The regular
`d8315b9` APK is retained for performance comparisons.

**Driver-allocation diagnostic: negative result:**
`ea45544141185e9e6678d737aabf9d99891e1a33`, built with both
`TOTK_FG_LAB_DIAG_LOGCAT=1` and `TOTK_FG_LAB_DIAG_NOSLABCS=1`. Its separate APK
retains the nondebuggable manifest and signing identity. The default-off driver
arm requests process-local `TU_DEBUG=noslabcs` and lead 1 only for an exact Lab
profile when both values are absent; every explicit value, including empty,
preserves the existing configuration. Lead 1 matches the earlier diagnostic's
effective default for the comparison. The exact activation marker is verified
inside the APK, and the device confirmed the requested flags and lead 1 at
startup. The first run prewarmed 2,594 cache items and produced zero generated
frames through approximately 8,400 real presents; that warmup cannot establish
generation stability. After a restart into the warmed title-screen scene, the
arm failed at frame 1656 with query 34 on source 0: opening endpoint available,
closing endpoint unavailable. Qualcomm sibling outputs timed out at 714.900 and
711.437 ms. The exact actual-submit/fence receipt matched ticket 9891, slot 4,
generation 1151, with one command buffer, successful submission and fence wait,
and published retirement. Evidence:
`fg2-ea45544-4x-noslabcs-lead1-title.log`. The noslabcs arm did not resolve the
failure and is **not adopted**. No lead-2 noslabcs follow-up is planned.
No system property or device-wide graphics setting is changed by this arm.

**Sibling-issuance diagnostic: partial improvement, limited gameplay output:**
`72fab5dad581964d8698221d573c7e957aab096c`, built with
`TOTK_FG_LAB_DIAG_LOGCAT=1` and `TOTK_FG_LAB_DIAG_SERIAL_SIBLINGS=1`, with the
noslabcs macro absent. This separate diagnostic uses the ordinary driver and
the source's default lead 2. It scopes bounded sibling issuance to the exact
Lab profile with real cap 30, output target 90/120 and adaptive slots 0. The
existing deadline, identity and GPU-budget checks remain required. Its build,
signature and distinct marker checks passed. It is excluded from output-rate
qualification because the native-log mirror is enabled.

The regular Thor 3×, Adaptive 90 and Adaptive 120 samples below used the menu's
**Game default** resolution. Startup frame-generation diagnostics reported a
1280×720 source canvas. The sibling diagnostic was first started with Game
default, then restarted with an explicitly verified **960×540** menu selection.
Its frame-generation scratch/source canvas still reported 1280×720; that is not
proof that the selected internal rendering resolution was ignored. These are
different measurements and are recorded separately. The lower-resolution
diagnostic log is `fg2-72fab5d-4x-serial-siblings-540p.log`.

In the lower-resolution title-screen run, application reports reached
approximately 735–765 generated outputs and 727–745 successful generated
handoffs per 300 real frames, with observed framework-fence intervals around
9–10 ms. No missing-source-timestamp failure was observed through approximately
7,500 real presents in the 540p session.
After loading the cave gameplay scene, observed output fell to approximately
36–42 fps and the existing GPU-overload refusal remained active. This is a
partial improvement under a lighter workload, not acceptance of sustained 120
fps gameplay or proof that the native failure cannot recur. These observations
led to the narrowly scoped production fixed-4× policy measured above; Thor 3×,
Adaptive and Thor 2× policy remain unchanged. The observed cave screenshot is
`fg2-72fab5d-4x-540p-gameplay.png`.

The investigation also found a distinct recovery problem: the fixed 4× admission
path rejected a valid incremental-cost estimate once it was about ten real
frames old and reduced new probes to approximately one per second, even when
the fresh real-frame cost plus the retained incremental estimate was below the
existing 30 ms ceiling. The separate fix in `5dec2ad` lets only the exact
fixed-4× profile use the existing stale-estimate recovery policy. Such an
estimate can admit new work; publication still requires that work's current,
actual completed GPU/GL measurements to pass the unchanged budget and identity
checks. The current regular measurements above record its observed effect on
the low-output cave case.

## Verified device behavior

| Check | Result and evidence |
| --- | --- |
| Update the existing lab app | Installed as an update with package `com.aure.totk.test`, version code `10102`, and the existing lab signing certificate. The app was not uninstalled. |
| One frame-policy control | The device displayed the combined **Frame output** selector, including **120 fps · Thor 4×** and **Adaptive → 120 fps**. The custom target row appeared only in Adaptive and the inspected menu text was not clipped. |
| Full action labels | Build `154e08532c2373fa46e04aee159a8590c0d9cfa0` displayed both **Resume game** and the longest **Restart with new settings** footer label fully within the 1920-pixel screen. The **Game frame cap** wording was visible. |
| Fresh Start footer | Build `7ba682e2dfc00a17aa6ed85e80d16f64097ca24b` displayed **Start game** completely; UIAutomator reported text bounds `[1733,990][1850,1020]`, inside the 1920-pixel screen. Screenshot: `fg2-7ba682e-start-footer.png`. No additional source change was needed for this check. |
| Unchanged settings | Build `3c2e068bb6dc9fb0baa0c572a39dc00bfc73ace8` resolved its live Binder query from pending to match in approximately 86 ms. The main action became **Resume game**. Selecting it retained the same game process; reopening Graphics still reported a match. |
| Changed settings | Changing Thor 4× to Adaptive 120 offered **Restart** or **Resume to save first**. The selected Restart closed the previous process through the existing close protocol and started a new process. Startup diagnostics reported output target 120 Hz, real cap 60 Hz, and a four-child maximum. |
| Fixed multiplier policy | A previous changed-profile restart to Thor 4× started a new process with a 30 Hz real-game cap. The selected 120 output target and 30 real cap are distinct settings. |
| Camera input for observation | A temporary, bounded shell-UID joystick helper moved only the camera, reversed the movement and released its axes. Visual observation showed a small pan and a return close to the initial view, without moving the player character. This is an input check, not output-rate proof. |

The settings query uses the existing private `GameControlService` Binder with a
same-UID check. No new permission, exported component or device security change
was needed. The game process publishes the immutable launch session; the menu
does not infer settings from a saved PID or read another process's `/proc` data.

## Frame-generation findings and open checks

The original failure was reproduced as zero generated handoffs despite a selected
generation mode. Native diagnostics distinguish source eligibility, submitted
outputs, completed outputs and successful application handoffs. The overlay now
labels real handoffs as **REAL**, combined handoffs as **OUT**, and observed
generated handoffs as **GEN/S**. A ready generator with no observed generated
handoffs reports **NO GEN**.

The native source-admission repair requires proof of the exact current renderer
inputs. Existing
loading, clock, lifecycle, camera, GPU-budget and ownership checks remain in
place. Host tests cover stale, duplicate and invalidated renderer proof.

The async-retirement and backpressure build was admitted on the Thor: diagnostics
reported the selected retirement path, capacity two, and the available Android
backpressure API. API selection alone does not prove smooth display output.

All SurfaceFlinger `averageFPS` values in this record are **coarse reported
histogram averages**. The Android 13 reference
[TimeStats implementation](https://android.googlesource.com/platform/frameworks/native/+/refs/heads/android13-release/services/surfaceflinger/TimeStats/TimeStats.cpp)
truncates each positive interval to integer milliseconds; its
[summary helper](https://android.googlesource.com/platform/frameworks/native/+/refs/heads/android13-release/services/surfaceflinger/TimeStats/timestatsproto/TimeStatsHelper.cpp)
computes the reciprocal of the histogram's average bucket value. This is not a
frame-count/wall-time calculation and can overstate the rate by discarding
fractional milliseconds. Complete, high-precision present-fence cadence reports
are reported separately and take precedence for rate estimates.

### Historical missing-timestamp failures

Build `3c2e068bb6dc9fb0baa0c572a39dc00bfc73ace8` reproduced a later native failure
after Qualcomm output timing timeouts. The main Vulkan source replay timestamp
pair at query 36 had its opening endpoint available and its closing endpoint
unavailable, despite CPU state reporting both UI passes and three outstanding
source references. The failure remained a refusal; diagnostic retries did not
accept the output or substitute a timing value. The precise native cause was
not conclusively established. The current scoped mitigation and its bounded
successful stability check are recorded above.

The failure was reproduced again in `154e08532c2373fa46e04aee159a8590c0d9cfa0`
after about four minutes of a Thor 4× title-screen run. The query-36 diagnostics
showed raw, non-routed timestamp commands, matching capture identity, and a
recorded source ticket of 38071. The presenter had waited for source ticket 38071
and output ticket 38073; the closing query endpoint remained unavailable after
an approximately 550 ms stall. This rules out deferred command routing in that
specific reproduction. A longer run before the error is not evidence of a fix.
No driver-fault explanation has been established.

The current `d8315b9cf82fa99379a327c6e23ca959e9dbf4b8` candidate also failed the
Thor 4× title-screen check at frame 550. Query 36 again had an available opening
endpoint and unavailable closing endpoint after source ticket 3025 and output
ticket 3027 were reported complete. Qualcomm sibling outputs 3 and 4 timed out
at approximately 485 and 482 ms. **Thor 4× is not accepted on this candidate.**
The separate Adaptive 120 improvements below do not resolve this failure.

The same regular candidate's Thor 3× run survived the title screen and game
loading through approximately 9,000 real presents (about five minutes), without
the raw timestamp failure during that sample. Its reports contained only
133–277 generated handoffs per 300 real frames, compared with the profile's
ceiling of 600 generated frames for that many real frames. Deadline refusals
and cooldown remained active. **Thor 3× is not qualified for 90 fps.** The
last six reports recorded 1,183 cooldown frames out of 1,800 real frames. The
retained evidence is `fg2-d8315b9-3x-timeline.log`; absence of the timestamp fault
in this limited run is not evidence that its underlying cause was repaired.

The separate `8ad57f2e511fc32d751aed92788b75d6e4165c17` diagnostic APK reproduced
the Thor 4× failure at frame 1218. For source ticket 7089, both timestamp endpoints
were recorded in the same command buffer at reuse generation 799. The actual
queue submission contained one command buffer and exactly one match, returned
success, and the corresponding fence wait returned `VK_SUCCESS` with exactly
one matching receipt. Retirement was published and the original command-buffer
slot had not been reused. Nevertheless, source query 36 reported its opening
endpoint available and closing endpoint unavailable. The associated Qualcomm
timeout was 470.897 ms and the GPU wait 452.1 ms. No explicit driver-fault line
was observed in the mirrored native log. These receipts rule out omission or
reset of the watched command buffer in this reproduction; they do not establish
a particular driver cause. This diagnostic APK is excluded from performance
qualification because its full native-log mirror changes logging overhead.

Thor 2× was then checked as a positive control on the same regular candidate.
The title-screen cadence summary had 300 signaled fences out of 300 results,
median **16.791 ms**, with approximately 289 generated handoffs per 300 real
frames. An approximately 20-second cave-gameplay capture recorded **1,148
main-layer frames**, reported average **59.298 fps**, and 1,189 global display
frames, without a frame-generation suspension. This supports the expected
approximately 60 fps Thor 2× behavior in that check. Evidence:
`fg2-d8315b9-2x-gameplay-timestats.txt`.

### Application handoffs and Android presentation diverged

Build `541cfafa468aba9b9e91cad39f250c8268b92334` added bounded display lead to new
multi-output reservations. In the cave scene, Adaptive 120 reached an application
overlay sample of **REAL 59.6 / OUT 119.2 / GEN/S 59**, with 298 successful
generated handoffs in a 300-real-frame report. Independent Android observations
did not corroborate 120 presentations per second: a roughly 20-second
SurfaceFlinger window recorded 1,285 global display frames over 20.278 seconds,
and the OS FPS overlay remained around 66. The layer's TimeStats record contained
only 54 frames, so its reported average of 74.689 fps was a partial sample.
Global display statistics also include other visible layers. Neither figure is
an exact whole-window rate for the game layer.

Build `7d7e974d1b9a19832b951982311b0872fb2a1b42` exposed the existing framework
present-fence cadence in the scoped diagnostics. In the Adaptive 120 title-screen
baseline, the app reported 298 generated candidates and 297 generated handoffs per
300 real frames, while these three consecutive 300-result cadence summaries
showed incomplete and much slower display evidence:

| Baseline summary | Signaled / missing present fences | Adjacent valid pairs | Mean interval | Median interval |
| --- | ---: | ---: | ---: | ---: |
| First | 150 / 150 | 0 | Unavailable | Unavailable |
| Second | 178 / 122 | 55 | 14.66 ms | 16.797 ms |
| Third | 236 / 64 | Not retained in this summary | 14.90 ms | 16.794 ms |

Missing fences are unavailable observations, not an exact count of dropped
frames. The incomplete adjacent pairs cannot establish a whole-session frame
rate. They do establish that counting application handoffs alone was
insufficient. The retained evidence is
`fg2-7d7e974-adaptive120-cadence-baseline.log`; the earlier SurfaceFlinger capture
is `fg2-541cfaf-adaptive120-gameplay-timestats.txt`.

### API 33 timeline candidate: title screen and cave gameplay

The current `d8315b9cf82fa99379a327c6e23ca959e9dbf4b8` candidate assigns copied
Android API 33 timeline IDs, expected-present times and deadlines to the explicit
Lab output profiles. Transactions use automatic timestamps, and generated
frames must meet their immutable API deadlines. It also distinguishes a pending
actual GPU/GL cost from a terminal refusal before consuming generated-output
completion. The existing cost ceiling, source identity, lifecycle and ownership
checks remain required. The presenter retains capacity two for asynchronous
transactions and seven bounded image slots for these profiles.

In the initial live Adaptive 120 title-screen run, startup reported
`API=admitted automatic-timestamps=1`. The OS FPS overlay rose to about **116**,
compared with about **66.9** in the baseline. A complete 300-result framework
cadence summary had **300 signaled, zero missing**, with **300 valid adjacent
pairs**, a mean interval of **8.593 ms**, median **8.397 ms**, and 95th percentile
**8.399 ms**. The following summary reported mean **8.901 ms** and median
**8.398 ms**. The app overlay independently showed **REAL 59.8 / OUT 114.5 /
GEN/S 55**. The evidence is `fg2-d8315b9-adaptive120-timeline.log`.

The same candidate then ran in the cave/stairs gameplay scene. The screenshot
showed an OS FPS value around **115**, with **REAL 59.6 / OUT 116.2 / GEN/S 56**
in the app. An approximately 20-second SurfaceFlinger capture recorded **2,139
frames** for the main game layer and a reported layer average of **110.938 fps**
(2,152 global display frames). This supplies substantially more layer coverage
than the 54-frame sample in the earlier cave run. The retained evidence is
`fg2-d8315b9-adaptive120-gameplay-timestats.txt` and
`fg2-d8315b9-adaptive120-gameplay.png`.

These A/B observations support a substantial improvement in actual framework
presentation cadence above 60 fps in the tested scenes. They do not establish a
locked 120 fps or longer-run stability. **Thor 4× failed** its subsequent check,
and **Thor 3× did not meet its target**, as recorded above. At that stage,
camera-motion and longer-run checks were pending; the later bounded current-APK
checks are recorded at the beginning of this document. Thor 2× separately passed
the positive control described above.

### Two-refresh lead candidate

Regular build `7ba682e2dfc00a17aa6ed85e80d16f64097ca24b` increases the default
presentation lead only for Thor 3×/4×. Explicit developer overrides retain their
precedence.

Adaptive 90 was checked after the ordinary driver cache warmed, in the same cave
gameplay scene. The OS FPS overlay showed **89.8**, while the app showed **REAL
59.4 / OUT 89.6 / GEN/S 30**. The last application report accepted and handed off
all 154 generated frames, with zero missing or invalid timing. Three consecutive
300-result framework-cadence reports each had **300 signaled fences**, zero
missing, repeated or reversed timestamps, and mean intervals of **11.166,
11.111 and 11.166 ms**. These correspond to approximately 89.6–90.0 presentations
per second. Their one-/two-/three-refresh interval counts were respectively
202/97/1, 203/97/0 and 202/97/1, consistent with scheduling 90 output frames on a
120 Hz display. This provides direct evidence that the custom 90 target takes
effect in the tested scene.

The associated approximately 20-second SurfaceFlinger capture recorded **1,803
main-layer frames** and reported average **93.217 fps** in its integer-millisecond
histogram summary. Its bins were 1,222 intervals at 8 ms, 551 at 16 ms and 30 at
25 ms: 19,342 ms in total. Calculating `1803 × 1000 / 19342` reproduces the
reported 93.217 value exactly to its printed precision. That coarse reciprocal
is not used as an exact 93 fps output claim; the complete, higher-precision
present-fence intervals above establish the observed cadence near 90. The evidence is
`fg2-7ba682e-adaptive90-gameplay-timestats.txt`, with the companion screenshot and
scoped timing log retained in the device evidence folder. Longer-run and other
scene coverage remain limited.

Its initial Thor 3× gameplay check recorded **3,103 main-layer frames**
over approximately 40 seconds with SurfaceFlinger's reported average **82.094
fps**. Recent 300-real-frame reports contained 398–590 generated handoffs.
Cooldown still occurred, and no GPU fault was observed through approximately
4,500 real frames. This is an improvement over the prior 3× sample, with variable
output; it is not a locked 90 fps or sustained-stability qualification.

The same regular build's Thor 4× check failed at frame 924. Query 38, belonging to
source 2, again had an available opening endpoint and unavailable closing
endpoint. The actual submission/fence receipt matched source ticket 5807, slot 4,
reuse generation 638, with no command-buffer reuse; Qualcomm outputs timed out
at approximately 383 and 381 ms. The evidence is
`fg2-7ba682e-4x-lead2.log`. Increasing lead did not resolve the native timestamp
failure, so **Thor 4× on that earlier build was not accepted**.

The exact APK's `classes.dex` was independently inspected after the later footer
question. It defines `Widgets$PromptBar.onMeasure/onLayout`, and
`SetupActivity.prompts` instantiates that class and contains the 1780-pixel design
width constant. This confirms the updated layout was packaged. A fresh device
check then showed **Start game** fully within the bounds recorded above, resolving
the immediate question without another layout change. The earlier isolated
clipped observation was not reproduced in that check.

Coverage beyond the documented samples remains limited: other gameplay scenes,
longer sessions, and comprehensive motion-quality assessment have not been
qualified. The later current-APK tests combine generated handoffs, stable real
delivery, a bounded camera pan and independent Android display timing.
Application handoffs, overlay values and a 60 fps screen recording cannot alone
prove physical 120 Hz scanout.

## Build provenance

Each private candidate was built from a clean checkout of its exact commit using
WSL2 Ubuntu 22.04, Python 3.12, JDK 17, Android platform/build-tools 35, and NDK
28.2.13676358. Actual native and Android Java/dex compilation, the upstream APK
content audit, independent manifest inspection with `aapt2`, and v1/v2/v3
signature verification with `apksigner` passed for the artifacts below.

The first `7d7e974` packaging attempt stopped when Java's verifier could not
allocate memory for a file read. That candidate was removed by the existing
failure gate. A retry with `-Xms32m -Xmx512m -XX:ActiveProcessorCount=4` passed all
three signature schemes. Subsequent builds use those process-local Java options;
no signature check was bypassed. Build receipts record the exact source, APK
checksum, manifest identity, certificate and toolchain. Device acceptance is
recorded here separately from build verification.

| Source commit | APK SHA-256 | Bytes | Purpose |
| --- | --- | ---: | --- |
| `8a465eb34bedfcf481b89dcb3a7efda5f14ea60a` | `7eadb326a5bc374fc8ae041b02d451984d2b9070d65a9d3a5c1e8e86c8014a9b` | 18,596,403 | Exact suspension and timing diagnostics |
| `3c2e068bb6dc9fb0baa0c572a39dc00bfc73ace8` | `6e9dc6127c72a375440b0ff303a5640553163f78baea6f26c1310bfdd5876255` | 18,601,352 | Live Binder settings query and source endpoint diagnostics |
| `541cfafa468aba9b9e91cad39f250c8268b92334` | `e957151818b1086eabb3ce81709e076a6da3d6c213dd29be8d51ec77f62ed6ab` | 18,601,866 | Bounded display lead and updated documentation |
| `154e08532c2373fa46e04aee159a8590c0d9cfa0` | `cb252c2e7139f0bfe8d122044abe94a4cd14491a8676eed8487e63314dd7d73a` | 18,602,655 | Complete footer labels and timestamp-routing diagnostics |
| `7d7e974d1b9a19832b951982311b0872fb2a1b42` | `145fd8af7a37f1cd7835f93d5127298d6e8f01d0ae0e4120911376594e6d0558` | 18,603,759 | Seven presenter slots and framework-cadence baseline |
| `d8315b9cf82fa99379a327c6e23ca959e9dbf4b8` | `9ef83780fc11d23fa4fd934a748d5dfe60f9522f9db766a5eb5674e259a36f6f` | 18,608,479 | API 33 timeline publication and pending-cost preflight; accepted Adaptive 120 and Thor 2× samples |
| `8ad57f2e511fc32d751aed92788b75d6e4165c17` | `c2e847478d460183e10a8c9fde4dd545a621d31437f257e3c6f7563e635a9a52` | 18,611,762 | Separate diagnostic-logcat APK with exact native submit/fence receipts; not a performance candidate |
| `7ba682e2dfc00a17aa6ed85e80d16f64097ca24b` | `b9f423cdf924b9ecc61f20bbc961985829c5e4d4ba1f0f88121cd5dc83787615` | 18,611,793 | Regular build: Adaptive 90 cadence verified; two-refresh default lead improved 3× variable output; 4× timestamp failure reproduced |
| `ea45544141185e9e6678d737aabf9d99891e1a33` | `53f3be488f9ed61e4072b7ab33adb5e8a342700509eb21de01231933ee7c8f2f` | 18,612,752 | Separate noslabcs/lead-1 diagnostic with native-log mirror; timestamp failure reproduced, not adopted |
| `72fab5dad581964d8698221d573c7e957aab096c` | `6ef4bd6fa8ce358f6b037218abff640b297d556ac8ae0733be72164875051295` | 18,613,933 | Separate bounded-sibling diagnostic, ordinary driver and default lead 2; improved 540p title output, cave remained limited |
| `5dec2ad25273645173b60123b1260262a18b5c82` | `a84c3fc9a1fe59a4e9829b148e5f74c81333874e5867a30d829d1be76c3dd9b2` | 18,614,142 | Regular release APK: exact-APK Adaptive 120, fixed 3×/4× and final Resume/menu checks completed with the stated limits |

All listed candidates use package **`com.aure.totk.test`**, label **TotK FG Lab**, version
**1.1.0-fg.2 / 10102**, minimum and target Android API **33**, and a nondebuggable
release manifest. Their signing certificate SHA-256 is:

```text
e32889cec0d8460228fc3cb1a0e6235ad196515818f545c78c8eaccbb3364afa
```

The signing private key is kept outside the repository. APKs include neither game
files nor console keys nor `Lossless.dll`. The pinned upstream driver and shader
translator hashes are documented in [the build recipe](fg-lab-build.md#prebuilt-provenance).

## Test coverage and limits

Focused host tests exercised the combined menu mappings, migration and target
persistence; immutable game settings; the Binder protocol and asynchronous client;
pending, resume and restart controls; renderer source proof; and measured overlay
status. Binder host tests use controlled Android contract doubles, so the live
Thor checks above remain separate evidence. The complete Android compile also
caught an early duplicate string constant that the excerpt-based host tests had
missed; the corrected candidate passed the full compile.

After the fixed-4× headroom explanation in `d7071dc`, 42 settings tests passed
with JDK 17, including compilation of production Strings and the profile labels.
This wording check does not establish fixed-4× runtime performance.

The final native changes through `5dec2ad` passed 33 targeted tests, including
the production budget goldens, exact fixed-4× selection and unchanged policy for
other profiles. The full current-actual completion path and budget header were
not relaxed. Independent source review and the actual Android build both passed;
the device measurements at the beginning of this record remain the performance
evidence.

The API 33 integration in `d8315b9` passed 29 focused host tests covering the production
timeline policy, Android publication glue, native completion preflight and
nonblocking cost harvest. The production budget fixture also passed 13,802
assertions, including the GPU/GL completion orderings and interval-seal positions
for three generated children. These controlled tests do not execute the Thor's
driver or SurfaceFlinger. The exact candidate also passed the complete Android
native and Java/dex compilation before installation.

An attempted full Linux Vulkan overlay fixture build was blocked by a preexisting
duplicate `runtime_android_present_slot_events` definition between the Linux
runtime stub and `vk_draw.c`. No assertion or platform guard was changed to claim
a pass. Focused overlay tests and the Android production build passed; the full
Linux fixture remains blocked.

The earlier hosted CI run at commit `5b1f14d` did not acquire a hosted runner and
executed no test steps. It is not counted as a passing CI run for this candidate.

Later hosted macOS runs did execute the full Python suite and failed. The
[`b3859a9` run](https://github.com/yaakovch/totk-android/actions/runs/47303985137)
reported 1,028 tests, 45 failures, 31 errors and 111 skips. The
[`d8315b9` run](https://github.com/yaakovch/totk-android/actions/runs/47306824840)
reported 1,009 tests, 44 failures, 32 errors and 110 skips. Both stopped before
the three subsequent UBSan checks, which were skipped. These are failed gates,
not runner-capacity cancellations. The logs
include unsupported host APIs or missing headers as well as an extraction
fixture missing the new `FG_STATUS_LOG` dependency. Focused tests and successful
Android compilation do not replace these failed hosted results. The runs were
initially inspected read-only; no workflow was manually rerun during this
assessment.

The follow-up fixture repair in `7ba682e2dfc00a17aa6ed85e80d16f64097ca24b`
restores the production harvest call chain,
uses the actual status-logging macro and compares ordinary diagnostic output
across trace-disabled and trace-enabled runs, while retaining all ordered driver
call and ownership assertions. The lifecycle fixture covers the new output
timeline epoch as well as the existing adaptive-slot epoch. Java host fixtures
redirect only the exact Linux proc pathname in a generated source copy, retaining
the production parser and testing missing and malformed identity records. The
new Strings and settings-query dependencies are included in the existing display
lock and update-authorization fixtures. These changes passed **54 of 55 tests**
locally on Linux/JDK 17; the existing AHB trace prerequisite skip remained because
local Vulkan development headers were absent. No failing assertion was removed
and no new skip was introduced. The first hosted follow-up did not complete;
its timeout is recorded below.

An isolated checkout of upstream baseline `56c48513fe2197059957093c8f890a90b1d15a72`
passed the corresponding earlier extraction tests locally, confirming those
missing-dependency failures were introduced by this fork's integration. Several
other macOS failures use unchanged baseline source and fixtures: Linux-only
APIs, path spelling and case-sensitivity assumptions, the frame-generation math
golden, and host-specific compiler includes. The baseline Linux math fixture
passes; that does not resolve or invalidate its macOS failure. The macOS job,
test assertions and all UBSan commands are retained unchanged.

One concrete workflow prerequisite is repaired separately: checkout now requests
`fetch-depth: 0`. The inspected `d8315b9` checkout used `--depth=1 --no-tags`, but
the existing save-compatibility tests load actual `v1.0.1` and historical commit
sources with `git show`. Fetching their history and tags allows those tests to
exercise their intended inputs; it does not change or skip their assertions.
The change was committed as `6ec63ab` and included in the current code run below,
whose job could not acquire a hosted runner.
Read-only remote inspection also found that the fork lacks the `v1.0.1` tag,
while upstream advertises it at
`41c39116277ef1b5dd775516737a12e59f37b84b`. That commit exists in the local history
and is an ancestor of the candidate. A CI-only step now verifies that pinned
commit and ancestry, fetching only that public upstream commit if it is absent,
then creates a local `v1.0.1` alias only when the name is absent. An existing alias
must resolve to the exact pinned commit or the step fails; it is never replaced.
This alias exists only in the ephemeral CI checkout. No public tag or release is
created, and the historical test inputs and assertions remain unchanged. The
local-alias step was committed as `07b41a1` and tested in an isolated temporary
checkout: absent and already-correct aliases succeed; an existing mismatched
alias fails and remains unmodified.
The earlier automatically triggered `ea45544` run,
[47313025234](https://github.com/yaakovch/totk-android/actions/runs/47313025234),
executed on a hosted macOS runner and was cancelled at the existing ten-minute
job limit. Setup and dependency installation passed. The Python step ran from
10:18:25 to 10:28:21 UTC on December 4, 2026; its last named ShaderList test passed
at 10:28:18, followed by the runner's cancellation message. Thus the log does not
identify a hanging assertion. Earlier failures and errors were already recorded,
but the interrupted suite produced no final test total. All three later UBSan
steps were skipped. This run predates both history-prerequisite repairs and is
not a successful gate. Its full log is retained as
`verification-history/ci-ea45544-timeout.log`. The job timeout, runner and test
commands remain unchanged.

The normal fast-forward push of exact current code `5dec2ad` triggered
[run 47319344367](https://github.com/yaakovch/totk-android/actions/runs/47319344367),
which includes both historical-source prerequisite repairs. It completed with a
run-level failure and a cancelled job at 11:03:25 UTC on December 4, 2026. The
job acquired no hosted runner and executed zero steps; its runner name is empty.
GitHub's annotations identify repeated failure to acquire a hosted runner and
macOS ARM64 capacity constraints. This is an infrastructure failure, not a test
pass, and it cannot resolve the earlier executed macOS failures. No workflow was
manually rerun or changed to bypass a failing check.

The default-off log-mirror helper passed six focused production-helper tests
covering compile-time selection, exact Lab profile admission, idempotence,
explicit environment-value precedence and startup ordering. Fifteen existing
Android driver-startup tests also passed in the local Linux/JDK 17 environment.
The diagnostic APK receipt independently checks its compiled marker, separate
filename, exact source, package identity and unchanged signing certificate.
