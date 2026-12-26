/* The one independent holder of the target lock, for the tests of every program that must respect it. It shares no code
 * with them. Copies of this file in other repositories are compared by digest.
 *
 *   target-lock-holder probe shared|exclusive PATH   try the lock once and let go: exit 0 free, 7 held by another
 *   target-lock-holder hold  shared|exclusive FILE   take the lock on a regular FILE, print "held", keep it until end of input
 *   target-lock-holder claim shared|exclusive DIR    the same for a directory, in the enroller's place
 *
 * hold refuses anything but a regular file, so a test that holds the lock file can never hold the directory by mistake.
 * Before such a test, probe shows that the directory is free. Any error is exit 1 with its reason. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <unistd.h>

static int fail(const char *what, const char *path) {
    fprintf(stderr, "target-lock-holder: %s %s: %s\n", what, path, strerror(errno));
    return 1;
}

int main(int argc, char **argv) {
    struct stat st;
    char byte;
    if (argc != 4 || (strcmp(argv[1], "probe") && strcmp(argv[1], "hold") && strcmp(argv[1], "claim")) ||
        (strcmp(argv[2], "shared") && strcmp(argv[2], "exclusive"))) {
        fprintf(stderr, "usage: target-lock-holder probe|hold|claim shared|exclusive PATH\n");
        return 2;
    }
    int fd = open(argv[3], O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC);
    if (fd < 0) return fail("open", argv[3]);
    if (fstat(fd, &st)) return fail("stat", argv[3]);
    if (!strcmp(argv[1], "hold") && !S_ISREG(st.st_mode)) { errno = EINVAL; return fail("not a regular file", argv[3]); }
    if (!strcmp(argv[1], "claim") && !S_ISDIR(st.st_mode)) { errno = ENOTDIR; return fail("not a directory", argv[3]); }
    if (flock(fd, (strcmp(argv[2], "shared") ? LOCK_EX : LOCK_SH) | LOCK_NB)) {
        if (errno != EWOULDBLOCK) return fail("lock", argv[3]);
        puts("busy");
        return 7;
    }
    puts(strcmp(argv[1], "probe") ? "held" : "free");
    fflush(stdout);
    if (strcmp(argv[1], "probe")) while (read(0, &byte, 1) > 0) { }
    return 0;
}
