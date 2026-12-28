/* Test-only preload for tools/check-transactions on Linux. It writes one line a call to WATCH_CALLS, in order:
 *   open PATH          the path the kernel gave the new descriptor, whatever name the program used
 *   flock KIND PATH    before the call goes on
 *   fork               before the call goes on
 * FAIL_FLOCK=PATH with FAIL_FLOCK_ERRNO=NUMBER makes every flock(2) of exactly that path fail so.
 * FAIL_OPEN=PATH makes every open of exactly that path answer EIO, as a bad sector under it can. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/file.h>
#include <sys/syscall.h>
#include <unistd.h>

static ssize_t path_of(int fd, char *out, size_t size) {
    char name[64];
    snprintf(name, sizeof name, "/proc/self/fd/%d", fd);
    ssize_t n = readlink(name, out, size - 1);
    out[n > 0 ? n : 0] = 0;
    return n;
}

static void note(const char *what, int fd) {
    const char *log = getenv("WATCH_CALLS");
    char path[4096], line[4200];
    int saved = errno;
    if (log && path_of(fd, path, sizeof path) > 0) {
        int n = snprintf(line, sizeof line, "%s %s\n", what, path);
        int out = (int)syscall(SYS_openat, AT_FDCWD, log, O_WRONLY | O_CREAT | O_APPEND | O_CLOEXEC, 0600);
        if (out >= 0) { ssize_t w = write(out, line, (size_t)n); (void)w; syscall(SYS_close, out); }
    }
    errno = saved;
}

static void say(const char *line) {
    const char *log = getenv("WATCH_CALLS");
    int saved = errno;
    int out = log ? (int)syscall(SYS_openat, AT_FDCWD, log, O_WRONLY | O_CREAT | O_APPEND | O_CLOEXEC, 0600) : -1;
    if (out >= 0) { ssize_t w = write(out, line, strlen(line)); (void)w; syscall(SYS_close, out); }
    errno = saved;
}

pid_t fork(void) {
    pid_t (*real)(void) = (pid_t (*)(void))dlsym(RTLD_NEXT, "fork");
    say("fork\n");
    return real();
}

static int opened(int dir, const char *name, int flags, mode_t mode) {
    int fd = (int)syscall(SYS_openat, dir, name, flags, mode);
    const char *want = getenv("FAIL_OPEN");
    char path[4096];
    if (fd >= 0 && want && path_of(fd, path, sizeof path) > 0 && !strcmp(path, want)) {
        syscall(SYS_close, fd);
        errno = EIO;
        return -1;
    }
    if (fd >= 0) note("open", fd);
    return fd;
}

#define MODE(last) mode_t mode = 0; if (flags & (O_CREAT | O_TMPFILE)) { va_list a; va_start(a, last); mode = va_arg(a, mode_t); va_end(a); }
int open(const char *name, int flags, ...) { MODE(flags) return opened(AT_FDCWD, name, flags, mode); }
int open64(const char *name, int flags, ...) { MODE(flags) return opened(AT_FDCWD, name, flags, mode); }
int openat(int dir, const char *name, int flags, ...) { MODE(flags) return opened(dir, name, flags, mode); }
int openat64(int dir, const char *name, int flags, ...) { MODE(flags) return opened(dir, name, flags, mode); }

int flock(int fd, int kind) {
    const char *want = getenv("FAIL_FLOCK"), *number = getenv("FAIL_FLOCK_ERRNO");
    char path[4096];
    note((kind & LOCK_SH) ? "flock shared" : (kind & LOCK_EX) ? "flock exclusive" : "flock other", fd);
    if (want && number && path_of(fd, path, sizeof path) > 0 && !strcmp(path, want)) {
        errno = atoi(number);
        return -1;
    }
    return (int)syscall(SYS_flock, fd, kind);
}
