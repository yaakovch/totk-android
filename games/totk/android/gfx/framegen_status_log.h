/* Small, scoped diagnostics for the FG Lab output profiles. Keep private game
 * paths, saves and ordinary application output out of logcat. Only callers
 * explicitly choosing this helper publish a status line, and only while the
 * adaptive output selector is present. This never enables full log mirroring. */
#pragma once
#include <stdlib.h>
#include <string.h>
#include <stdarg.h>
#include <stdio.h>

static inline int fg_status_selected(void) {
    const char *mode=getenv("TOTK_FRAMEGEN");
    return mode && !strcmp(mode,"adaptive") && getenv("TOTK_FG_OUTPUT_HZ");
}

#if defined(__ANDROID__) && defined(TOTK_ANDROID_APP)
#include <android/log.h>
static inline void fg_status_logcat(const char *format, ...)
    __attribute__((format(printf,1,2)));
static inline void fg_status_logcat(const char *format, ...) {
    if (!fg_status_selected()) return;
    char line[2048];
    va_list args; va_start(args,format);
    vsnprintf(line,sizeof line,format,args);
    va_end(args);
    __android_log_write(ANDROID_LOG_INFO,"TotkFG",line);
}
#else
static inline void fg_status_logcat(const char *format, ...)
    __attribute__((format(printf,1,2)));
static inline void fg_status_logcat(const char *format, ...) { (void)format; }
#endif

/* Format once: callers include atomic_exchange counters. Evaluating the
 * arguments separately for each sink consumes them in the file log and emits
 * false zeroes to logcat. Ordinary unselected logging keeps its existing path. */
#define FG_STATUS_LOG(...) do { \
    if (fg_status_selected()) { \
        char fg_status_line_[2048]; \
        snprintf(fg_status_line_,sizeof fg_status_line_,__VA_ARGS__); \
        LOGV("%s",fg_status_line_); \
        fg_status_logcat("%s",fg_status_line_); \
    } else { LOGV(__VA_ARGS__); } \
} while (0)
