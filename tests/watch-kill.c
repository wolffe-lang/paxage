/* Test-only preload for tools/check-transactions on Linux: every signal is reported as sent and none is. So a program that
 * should have been stopped goes on running, as one does that waits for a disk that no longer answers. */
#include <signal.h>
#include <sys/types.h>

int kill(pid_t pid, int sig) {
    (void)pid;
    (void)sig;
    return 0;
}
