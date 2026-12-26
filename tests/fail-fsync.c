/* Test-only preload for tools/check-transactions on Linux: the first fsync(2) of the directory whose path ends with
 * FAIL_FSYNC answers EIO once and leaves a receipt at FAIL_FSYNC_RECEIPT; every other call goes to the kernel. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/syscall.h>
#include <unistd.h>

int fsync(int fd) {
    static int done;
    const char *want = getenv("FAIL_FSYNC"), *receipt = getenv("FAIL_FSYNC_RECEIPT");
    char name[64], path[4096];
    if (!done && want && receipt) {
        snprintf(name, sizeof name, "/proc/self/fd/%d", fd);
        ssize_t n = readlink(name, path, sizeof path);
        size_t w = strlen(want);
        if (n > 0 && (size_t)n >= w && !memcmp(path + n - w, want, w)) {
            int out = open(receipt, O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC, 0600);
            done = 1;
            if (out >= 0) close(out);
            errno = EIO;
            return -1;
        }
    }
    return (int)syscall(SYS_fsync, fd);
}
