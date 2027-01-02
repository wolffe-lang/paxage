/* Test-only preload for tools/check-fault-inject on Linux.
 * Plants byte-flip or crash faults at descriptor boundaries inside staging where no
 * failpoint hook exists, without changing the shipped binary or failpoint trace.
 *
 * Environment controls:
 *   FAULT_MODE          seek-zero-flip | seek-member-flip | stage-close-flip | stage-close-crash | write-fail | second-open-swap
 *   FAULT_ARCHIVE       exact path of the cached payload object
 *   FAULT_STAGE_SUFFIX  path suffix of the staged file to fault on close
 *   FAULT_WRITE_SUBSTR  path substring of the target file whose write(2) fails
 *   FAULT_ERRNO         errno to return on write-fail (e.g. 28=ENOSPC, 5=EIO)
 *   FAULT_SEEK_AT       target offset for seek-member-flip
 *   FAULT_OFFSET        byte offset to flip (^= 1) in target file (default 0)
 *   FAULT_TARGET_PATH   exact path whose second open is redirected in second-open-swap
 *   FAULT_ALT_PATH      replacement path opened on the second open in second-open-swap
 *   FAULT_FIRED         log path written once when the fault fires
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/syscall.h>
#include <unistd.h>

static int fired = 0;
static int seen_seek_zero = 0;
static int seen_target_open = 0;

static ssize_t path_of(int fd, char *out, size_t size) {
    char name[64];
    snprintf(name, sizeof name, "/proc/self/fd/%d", fd);
    ssize_t n = readlink(name, out, size - 1);
    out[n > 0 ? n : 0] = 0;
    return n;
}

static int ends_with(const char *s, const char *suffix) {
    size_t sl = strlen(s), tl = strlen(suffix);
    return tl > 0 && sl >= tl && strcmp(s + sl - tl, suffix) == 0;
}

static void record_fired(const char *mode, const char *path, long long off) {
    const char *log = getenv("FAULT_FIRED");
    if (!log || !*log) return;
    int saved = errno;
    char line[4300];
    int n = snprintf(line, sizeof line, "FIRED %s %s %lld\n", mode, path, off);
    int fd = (int)syscall(SYS_openat, AT_FDCWD, log, O_WRONLY | O_CREAT | O_APPEND | O_CLOEXEC, 0600);
    if (fd >= 0) {
        ssize_t w = syscall(SYS_write, fd, line, (size_t)n);
        (void)w;
        syscall(SYS_close, fd);
    }
    errno = saved;
}

static int flip_byte(const char *path, long long off) {
    int saved = errno;
    int fd = (int)syscall(SYS_openat, AT_FDCWD, path, O_RDWR | O_NOFOLLOW | O_CLOEXEC, 0);
    if (fd < 0) {
        errno = saved;
        return 0;
    }
    unsigned char b = 0;
    ssize_t r = syscall(SYS_pread64, fd, &b, (size_t)1, (off_t)off);
    int ok = 0;
    if (r == 1) {
        b ^= 1u;
        ssize_t w = syscall(SYS_pwrite64, fd, &b, (size_t)1, (off_t)off);
        ok = (w == 1);
    }
    syscall(SYS_close, fd);
    errno = saved;
    return ok;
}

static long long do_lseek(int fd, long long off, int whence) {
    const char *mode = getenv("FAULT_MODE");
    const char *archive = getenv("FAULT_ARCHIVE");
    if (mode && archive && !fired && whence == SEEK_SET) {
        char path[4096];
        if (path_of(fd, path, sizeof path) > 0 && strcmp(path, archive) == 0) {
            if (off == 0) {
                seen_seek_zero += 1;
                if (strcmp(mode, "seek-zero-flip") == 0) {
                    const char *os = getenv("FAULT_OFFSET");
                    long long target = os ? strtoll(os, NULL, 10) : 0;
                    if (flip_byte(path, target)) {
                        fired = 1;
                        record_fired(mode, path, target);
                    }
                }
            } else if (strcmp(mode, "seek-member-flip") == 0 && seen_seek_zero > 0) {
                const char *ss = getenv("FAULT_SEEK_AT");
                long long seek_at = ss ? strtoll(ss, NULL, 10) : -1;
                if (off == seek_at) {
                    const char *os = getenv("FAULT_OFFSET");
                    long long target = os ? strtoll(os, NULL, 10) : seek_at;
                    if (flip_byte(path, target)) {
                        fired = 1;
                        record_fired(mode, path, target);
                    }
                }
            }
        }
    }
    return (long long)syscall(SYS_lseek, fd, (off_t)off, whence);
}

off_t lseek(int fd, off_t off, int whence) {
    return (off_t)do_lseek(fd, (long long)off, whence);
}

off64_t lseek64(int fd, off64_t off, int whence) {
    return (off64_t)do_lseek(fd, (long long)off, whence);
}

int close(int fd) {
    const char *mode = getenv("FAULT_MODE");
    const char *suffix = getenv("FAULT_STAGE_SUFFIX");
    char path[4096];
    int match = 0;
    if (mode && suffix && !fired &&
        (strcmp(mode, "stage-close-flip") == 0 || strcmp(mode, "stage-close-crash") == 0)) {
        if (path_of(fd, path, sizeof path) > 0 && ends_with(path, suffix)) {
            match = 1;
        }
    }
    int rc = (int)syscall(SYS_close, fd);
    if (match && rc == 0) {
        if (strcmp(mode, "stage-close-flip") == 0) {
            const char *os = getenv("FAULT_OFFSET");
            long long target = os ? strtoll(os, NULL, 10) : 0;
            if (flip_byte(path, target)) {
                fired = 1;
                record_fired(mode, path, target);
            }
        } else if (strcmp(mode, "stage-close-crash") == 0) {
            fired = 1;
            record_fired(mode, path, 0);
            _exit(134);
        }
    }
    return rc;
}

ssize_t write(int fd, const void *buf, size_t count) {
    if (fd > 2 && !fired) {
        const char *mode = getenv("FAULT_MODE");
        const char *substr = getenv("FAULT_WRITE_SUBSTR");
        if (mode && substr && *substr && strcmp(mode, "write-fail") == 0) {
            char path[4096];
            if (path_of(fd, path, sizeof path) > 0 && strstr(path, substr) != NULL) {
                const char *es = getenv("FAULT_ERRNO");
                int err = es ? (int)strtol(es, NULL, 10) : EIO;
                if (err <= 0) err = EIO;
                fired = 1;
                record_fired(mode, path, err);
                errno = err;
                return -1;
            }
        }
    }
    return (ssize_t)syscall(SYS_write, fd, buf, count);
}

static int needs_mode(int flags) {
#ifdef O_TMPFILE
    return (flags & O_CREAT) != 0 || (flags & O_TMPFILE) == O_TMPFILE;
#else
    return (flags & O_CREAT) != 0;
#endif
}

static int do_openat(int dirfd, const char *pathname, int flags, mode_t mode) {
    const char *mode_env = getenv("FAULT_MODE");
    if (mode_env && strcmp(mode_env, "second-open-swap") == 0 && pathname) {
        const char *target = getenv("FAULT_TARGET_PATH");
        const char *alt = getenv("FAULT_ALT_PATH");
        if (target && alt && strcmp(pathname, target) == 0) {
            if (seen_target_open >= 1 && !fired) {
                fired = 1;
                seen_target_open += 1;
                record_fired(mode_env, pathname, seen_target_open);
                return (int)syscall(SYS_openat, dirfd, alt, flags, mode);
            }
            int fd = (int)syscall(SYS_openat, dirfd, pathname, flags, mode);
            if (fd >= 0) {
                seen_target_open += 1;
            }
            return fd;
        }
    }
    return (int)syscall(SYS_openat, dirfd, pathname, flags, mode);
}

int open(const char *pathname, int flags, ...) {
    mode_t mode = 0;
    if (needs_mode(flags)) {
        va_list ap;
        va_start(ap, flags);
        mode = (mode_t)va_arg(ap, unsigned int);
        va_end(ap);
    }
    return do_openat(AT_FDCWD, pathname, flags, mode);
}

int open64(const char *pathname, int flags, ...) {
    mode_t mode = 0;
    if (needs_mode(flags)) {
        va_list ap;
        va_start(ap, flags);
        mode = (mode_t)va_arg(ap, unsigned int);
        va_end(ap);
    }
    return do_openat(AT_FDCWD, pathname, flags, mode);
}

int openat(int dirfd, const char *pathname, int flags, ...) {
    mode_t mode = 0;
    if (needs_mode(flags)) {
        va_list ap;
        va_start(ap, flags);
        mode = (mode_t)va_arg(ap, unsigned int);
        va_end(ap);
    }
    return do_openat(dirfd, pathname, flags, mode);
}

int openat64(int dirfd, const char *pathname, int flags, ...) {
    mode_t mode = 0;
    if (needs_mode(flags)) {
        va_list ap;
        va_start(ap, flags);
        mode = (mode_t)va_arg(ap, unsigned int);
        va_end(ap);
    }
    return do_openat(dirfd, pathname, flags, mode);
}
