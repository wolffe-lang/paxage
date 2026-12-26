/* Holds one of a target's two locks and nothing else, so that a refusal can only be about that one. Test only. One
 * source for every project that takes the lock: compare its digest with the other's copy.
 *
 *     holder ROOT lock|claim shared|exclusive
 *
 * `lock` is ROOT/var/lib/pax-update/lock, `claim` the directory ROOT itself. It opens both, takes the named one, and
 * prints "held". For every line it reads it then shows that the other one is free, by taking it exclusively on a new
 * handle and closing that, and prints "free", "taken" when somebody
 * has it, or "none" when the root has no lock file: a check that follows "free" cannot have
 * met the wrong lock. At the end of its input it exits, which lets go. It writes nothing under ROOT and waits for no
 * lock. Exit 0; 1 with a reason on standard error.
 */
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/file.h>
#include <unistd.h>

static int root = -1;

/* A new handle on the directory (claim) or on the lock file, both reached from the root that is held open. */
static int handle(int claim) {
    return openat(root, claim ? "." : "var/lib/pax-update/lock",
                  O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC | (claim ? O_DIRECTORY : 0));
}

static int fail(const char *what) {
    fprintf(stderr, "holder: %s: %s\n", what, strerror(errno));
    return 1;
}

int main(int argc, char **argv) {
    char line[256];
    int claim, how, fd;
    if (argc != 4 || (strcmp(argv[2], "lock") && strcmp(argv[2], "claim")) ||
        (strcmp(argv[3], "shared") && strcmp(argv[3], "exclusive"))) {
        fprintf(stderr, "usage: holder ROOT lock|claim shared|exclusive\n");
        return 1;
    }
    claim = !strcmp(argv[2], "claim");
    how = strcmp(argv[3], "shared") ? LOCK_EX : LOCK_SH;
    root = open(argv[1], O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    if (root < 0) return fail(argv[1]);
    fd = handle(claim);
    if (fd < 0) return fail(argv[2]);
    if (flock(fd, how | LOCK_NB)) return fail("the lock to hold");
    puts("held");
    fflush(stdout);
    while (fgets(line, sizeof line, stdin)) {
        int other = handle(!claim);
        if (other < 0 && errno == ENOENT) {
            puts("none");
            fflush(stdout);
            continue;
        }
        if (other < 0) return fail("the other lock");
        if (flock(other, LOCK_EX | LOCK_NB)) {
            if (errno != EWOULDBLOCK) return fail("the other lock");
            puts("taken");
        } else {
            puts("free");
        }
        close(other); /* before the answer is seen, so that this program is never what the next check meets */
        fflush(stdout);
    }
    return 0;
}
