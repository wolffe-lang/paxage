/* First program of tests/live/target_lock.py's guests. It does what /script says, a line at a time, and prints one line
 * an answer. Test only, on disposable disks. Words are split at blanks; there is no quoting.
 *
 *   mount DEVICE DIR TYPE | umount DIR
 *   phase WORD | nophase              PID 1's phase record for the running root, as PAX's init writes it, or none
 *   ask ROW PROGRAM [WORD...]         SAID ROW: LINE for each line of its output, then EXIT ROW: STATUS
 *   stop ROW POINT PROGRAM [WORD...]  the test-only client until it says PAUSED POINT: STOP ROW: yes or no
 *   resume ROW go|crash               lets that one go on or die, then SAID and EXIT as for ask
 *   beside ROW PROGRAM [WORD...]      as ask, while the stopped one waits
 *   catch ROW NAME WORD PROGRAM [WORD...]  starts PROGRAM and stops the first process of a program NAME that has WORD
 *                                     among its arguments, as PROGRAM's writing child does: CAUGHT ROW: yes or no
 *   release ROW                       lets that one go on, then SAID and EXIT of PROGRAM
 *   kill ROW                          kills PROGRAM alone: SAID and EXIT of it, and ORPHAN ROW: the stopped one's state
 *   letgo ROW ROOT                    lets the stopped one go on and waits: LETGO ROW: lock=X claim=X
 *   race ROW N FILE COUNT PROGRAM... PROGRAM...  N times: FILE removed, both programs started, each first in turn and with
 *                                     a lead that grows by 10 ms every second time (the first has COUNT words):
 *                                     RACE ROW: how often each ended 0, 7 or otherwise, and how often neither 0
 *   hold ROW ROOT lock|claim shared|exclusive    HELD ROW: ANSWER; kept until `drop`
 *   probe ROW ROOT                    PROBE ROW: lock=X/S claim=X/S own=X/S, each tried on a new handle and let go
 *   sum ROW PATH...                   SUM ROW: a digest of names, kinds, modes, owners, link counts and contents
 *   show ROW PATH                     SHOW ROW: absent, or kind, mode, owner, links, length and a digest
 *   copy FROM TO                      TO becomes a new 0755 file with FROM's bytes, by rename
 *   write PATH                        a new 0644 file that holds the word `damaged`
 *   remove PATH                       gone afterwards, whether it was there or not
 */
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/file.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#define FIFO "/run/resume"
#define PHASE "/run/pxg/phase"

static int kept = -1, out = -1;
static pid_t paused, caught;
static char text[262144];
static size_t used;

static pid_t start(char **w, int to, const char *point) {
    pid_t p = fork();
    if (p) return p;
    char spec[128];
    dup2(open("/dev/null", O_RDONLY), 0);
    dup2(to, 1);
    dup2(to, 2);
    if (point) {
        snprintf(spec, sizeof spec, "%s:pause", point);
        setenv("PAXAGE_FAILPOINT", spec, 1);
        setenv("PAXAGE_FAILPOINT_FIFO", FIFO, 1);
    }
    execv(w[0], w);
    _exit(126);
}

static ssize_t more(void) {
    if (used >= sizeof text - 1) return 0;
    ssize_t n = read(out, text + used, sizeof text - 1 - used);
    if (n > 0) used += (size_t)n;
    text[used] = 0;
    return n;
}

static void finish(const char *row, pid_t child) {
    int st = -1;
    while (more() > 0) ;
    close(out);
    waitpid(child, &st, 0);
    for (char *s = strtok(text, "\n"); s; s = strtok(NULL, "\n")) printf("SAID %s: %s\n", row, s);
    printf("EXIT %s: %d\n", row, WIFEXITED(st) ? WEXITSTATUS(st) : 256 + WTERMSIG(st));
}

static pid_t begin(char **w, const char *point) {
    int p[2];
    used = 0;
    text[0] = 0;
    if (pipe2(p, O_CLOEXEC)) return -1;
    pid_t child = start(w, p[1], point);
    close(p[1]);
    out = p[0];
    return child;
}

static const char *place(const char *root, const char *what) {
    static char path[512];
    const char *under = !strcmp(root, "/") ? "" : root;
    if (!strcmp(what, "claim")) return root;
    snprintf(path, sizeof path, "%s/%s", under, !strcmp(what, "own") ? "var/lib/paxage/lock" : "var/lib/pax-update/lock");
    return path;
}

static const char *take(const char *path, int how, int *fd) {
    *fd = open(path, O_RDONLY | O_NOFOLLOW | O_CLOEXEC);
    if (*fd < 0) return errno == ENOENT ? "none" : "unopened";
    if (!flock(*fd, how | LOCK_NB)) return "free";
    return errno == EWOULDBLOCK ? "busy" : "refused";
}

static const char *try(const char *path, int how) {
    int fd;
    const char *a = take(path, how, &fd);
    if (fd >= 0) close(fd);
    return a;
}

static void probe(const char *row, const char *root) {
    static const char *const names[] = {"lock", "claim", "own"};
    printf("PROBE %s:", row);
    for (int i = 0; i < 3; i++) {
        const char *path = place(root, names[i]), *x = try(path, LOCK_EX);
        printf(" %s=%s/%s", names[i], x, try(path, LOCK_SH));
    }
    printf("\n");
}

static uint64_t mix(uint64_t h, const void *data, size_t n) {
    const unsigned char *b = data;
    while (n--) h = (h ^ *b++) * 1099511628211u;
    return h;
}

static int trouble;

/* Names come in the directory's own order, which does not change unless something in it does. */
static uint64_t walk(uint64_t h, const char *path) {
    struct stat st;
    char data[8192];
    if (lstat(path, &st)) { trouble++; return h; }
    h = mix(h, path, strlen(path) + 1);
    uint64_t facts[] = {st.st_mode, st.st_uid, st.st_gid, st.st_nlink, S_ISDIR(st.st_mode) ? 0 : (uint64_t)st.st_size,
                        st.st_ino};
    h = mix(h, facts, sizeof facts);
    if (S_ISLNK(st.st_mode)) {
        ssize_t n = readlink(path, data, sizeof data);
        if (n < 0) trouble++;
        else h = mix(h, data, (size_t)n);
    } else if (S_ISREG(st.st_mode)) {
        int fd = open(path, O_RDONLY | O_NOFOLLOW);
        ssize_t n = -1;
        while (fd >= 0 && (n = read(fd, data, sizeof data)) > 0) h = mix(h, data, (size_t)n);
        if (n < 0) trouble++;
        if (fd >= 0) close(fd);
    } else if (S_ISDIR(st.st_mode)) {
        DIR *d = opendir(path);
        struct dirent *e;
        if (!d) { trouble++; return h; }
        while ((e = readdir(d))) {
            char below[1024];
            if (!strcmp(e->d_name, ".") || !strcmp(e->d_name, "..")) continue;
            snprintf(below, sizeof below, "%s/%s", strcmp(path, "/") ? path : "", e->d_name);
            h = walk(h, below);
        }
        closedir(d);
    }
    return h;
}

static void show(const char *row, const char *path) {
    struct stat st;
    char data[4096];
    if (lstat(path, &st)) { printf("SHOW %s: %s\n", row, errno == ENOENT ? "absent" : "unknown"); return; }
    uint64_t h = 14695981039346656037u;
    if (S_ISREG(st.st_mode)) {
        int fd = open(path, O_RDONLY | O_NOFOLLOW);
        ssize_t n;
        while (fd >= 0 && (n = read(fd, data, sizeof data)) > 0) h = mix(h, data, (size_t)n);
        if (fd >= 0) close(fd);
    }
    printf("SHOW %s: %s %04o %u:%u %lu %lld %016llx\n", row, S_ISREG(st.st_mode) ? "file" : "other",
           (unsigned)st.st_mode & 07777, st.st_uid, st.st_gid, (unsigned long)st.st_nlink, (long long)st.st_size,
           (unsigned long long)h);
}

/* A process of the program NAME that has WORD among its arguments. */
static pid_t find(const char *name, const char *word) {
    DIR *d = opendir("/proc");
    struct dirent *e;
    pid_t found = 0;
    while (d && !found && (e = readdir(d))) {
        char path[300], line[1024];
        if (e->d_name[0] < '1' || e->d_name[0] > '9') continue;
        snprintf(path, sizeof path, "/proc/%s/cmdline", e->d_name);
        int fd = open(path, O_RDONLY | O_CLOEXEC);
        ssize_t n = fd < 0 ? 0 : read(fd, line, sizeof line - 1);
        if (fd >= 0) close(fd);
        if (n <= 0) continue;
        line[n] = 0;
        size_t a = strlen(line), b = strlen(name);
        if (a < b || strcmp(line + a - b, name)) continue;
        for (char *x = line + a + 1; x < line + n; x += strlen(x) + 1)
            if (!strcmp(x, word)) found = atoi(e->d_name);
    }
    if (d) closedir(d);
    return found;
}

static char state(pid_t pid) {
    char path[64], line[512];
    snprintf(path, sizeof path, "/proc/%d/stat", (int)pid);
    int fd = open(path, O_RDONLY | O_CLOEXEC);
    ssize_t n = fd < 0 ? 0 : read(fd, line, sizeof line - 1);
    if (fd >= 0) close(fd);
    if (n <= 0) return '-';
    line[n] = 0;
    char *s = strrchr(line, ')');
    return s && s[1] ? s[2] : '-';
}

static void nap(void) {
    struct timespec t = {0, 2000000};
    nanosleep(&t, NULL);
}

static void catch(const char *row, const char *name, const char *word, char **w) {
    int st;
    paused = begin(w, NULL);
    caught = 0;
    while (!(caught = find(name, word)) && waitpid(paused, &st, WNOHANG) == 0) ;
    if (caught) kill(caught, SIGSTOP);
    for (int i = 0; caught && i < 500 && state(caught) != 'T'; i++) nap();
    printf("CAUGHT %s: %s\n", row, caught && state(caught) == 'T' ? "yes" : "no");
}

static void orphan(const char *row) {
    kill(paused, SIGKILL);
    fcntl(out, F_SETFL, O_NONBLOCK); /* the stopped one may hold the other end */
    int st = -1;
    waitpid(paused, &st, 0);
    while (more() > 0) ;
    close(out);
    for (char *s = strtok(text, "\n"); s; s = strtok(NULL, "\n")) printf("SAID %s: %s\n", row, s);
    printf("EXIT %s: %d\n", row, WIFEXITED(st) ? WEXITSTATUS(st) : 256 + WTERMSIG(st));
    for (int i = 0; i < 100; i++) nap();
    printf("ORPHAN %s: %c\n", row, caught ? state(caught) : '-');
    paused = 0;
}

static void letgo(const char *row, const char *root) {
    if (caught) kill(caught, SIGCONT);
    for (int i = 0; i < 30000; i++) {
        while (waitpid(-1, NULL, WNOHANG) > 0) ;
        if (strcmp(try(place(root, "lock"), LOCK_EX), "busy") && strcmp(try(place(root, "claim"), LOCK_EX), "busy")) break;
        nap();
    }
    printf("LETGO %s: lock=%s", row, try(place(root, "lock"), LOCK_EX));
    printf(" claim=%s\n", try(place(root, "claim"), LOCK_EX));
    caught = 0;
}

static void race(const char *row, int rounds, const char *file, char **a, char **b) {
    int count[2][3] = {{0}}, neither = 0, other = 0, null = open("/dev/null", O_WRONLY | O_CLOEXEC);
    for (int i = 0; i < rounds; i++) {
        pid_t p[2];
        int zero = 0;
        unlink(file);
        p[i & 1] = start(i & 1 ? b : a, null, NULL);
        for (int k = 0; k < i / 2 * 5; k++) nap();
        p[!(i & 1)] = start(i & 1 ? a : b, null, NULL);
        for (int k = 0; k < 2; k++) {
            int st = -1;
            waitpid(p[k], &st, 0);
            int code = WIFEXITED(st) ? WEXITSTATUS(st) : 256 + WTERMSIG(st);
            count[k][code == 0 ? 0 : code == 7 ? 1 : 2]++;
            zero += code == 0;
            if (code && code != 7) other = code;
        }
        neither += !zero;
    }
    close(null);
    printf("RACE %s: first %d/%d/%d second %d/%d/%d neither %d last-other %d\n", row, count[0][0], count[0][1], count[0][2],
           count[1][0], count[1][1], count[1][2], neither, other);
}

static int copy(const char *from, const char *to) {
    char fresh[512], data[65536];
    ssize_t n = -1;
    snprintf(fresh, sizeof fresh, "%s.new", to);
    int a = open(from, O_RDONLY), b = open(fresh, O_WRONLY | O_CREAT | O_EXCL, 0755);
    if (a < 0 || b < 0) return -1;
    while ((n = read(a, data, sizeof data)) > 0)
        if (write(b, data, (size_t)n) != n) return -1;
    if (n || fchmod(b, 0755) || fsync(b) || close(b) || close(a)) return -1;
    return rename(fresh, to);
}

static int publish(const char *word) {
    struct stat st;
    char line[128];
    unlink(PHASE);
    if ((mkdir("/run/pxg", 0700) && errno != EEXIST) || lstat("/", &st)) return -1;
    int n = snprintf(line, sizeof line, "%s %llu %llu\n", word, (unsigned long long)st.st_dev, (unsigned long long)st.st_ino);
    int fd = open(PHASE, O_WRONLY | O_CREAT | O_EXCL, 0600);
    return fd < 0 || write(fd, line, (size_t)n) != n || close(fd) ? -1 : 0;
}

int main(void) {
    static char line[4096];
    setbuf(stdout, NULL);
    signal(SIGPIPE, SIG_IGN);
    umask(022);
    /* As PAX's init does it: the kernel gives a new tmpfs mode 1777, and a phase record below that is not believed. */
    if (mount("tmpfs", "/run", "tmpfs", MS_NOSUID | MS_NODEV, "mode=755") || chmod("/run", 0755) || mkfifo(FIFO, 0600))
        printf("TROUBLE /run: errno %d\n", errno);
    FILE *f = fopen("/script", "re");
    while (f && fgets(line, sizeof line, f)) {
        char *w[64] = {0};
        int n = 0, bad = 0;
        for (char *s = strtok(line, " \n"); s && n < 63; s = strtok(NULL, " \n")) w[n++] = s;
        if (!n) continue;
        errno = 0;
        if (!strcmp(w[0], "mount")) { mkdir(w[2], 0755); bad = mount(w[1], w[2], w[3], 0, ""); }
        else if (!strcmp(w[0], "umount")) bad = umount(w[1]);
        else if (!strcmp(w[0], "phase")) bad = publish(w[1]);
        else if (!strcmp(w[0], "nophase")) bad = unlink(PHASE) && errno != ENOENT;
        else if (!strcmp(w[0], "ask")) {
            if (paused) { bad = 1; } else finish(w[1], begin(w + 2, NULL));
        } else if (!strcmp(w[0], "beside")) { /* ask, while another one is stopped: its own output is kept apart */
            int o = out;
            size_t u = used;
            char *was = malloc(u + 1);
            memcpy(was, text, u + 1);
            finish(w[1], begin(w + 2, NULL));
            out = o;
            used = u;
            memcpy(text, was, u + 1);
            free(was);
        } else if (!strcmp(w[0], "stop")) {
            char want[128];
            snprintf(want, sizeof want, "PAUSED %s\n", w[2]);
            pid_t child = begin(w + 3, w[2]);
            while (!strstr(text, want) && more() > 0) ;
            if (strstr(text, want)) { paused = child; printf("STOP %s: yes\n", w[1]); }
            else { printf("STOP %s: no\n", w[1]); finish(w[1], child); }
        } else if (!strcmp(w[0], "resume")) {
            if (!paused) { printf("RESUME %s: nothing was stopped\n", w[1]); continue; }
            int fd = open(FIFO, O_WRONLY);
            dprintf(fd, "%s\n", w[2]);
            close(fd);
            finish(w[1], paused);
            paused = 0;
        } else if (!strcmp(w[0], "catch")) catch(w[1], w[2], w[3], w + 4);
        else if (!strcmp(w[0], "release")) {
            if (caught) kill(caught, SIGCONT);
            finish(w[1], paused);
            paused = caught = 0;
        } else if (!strcmp(w[0], "kill")) orphan(w[1]);
        else if (!strcmp(w[0], "letgo")) letgo(w[1], w[2]);
        else if (!strcmp(w[0], "race")) {
            char *a[32] = {0};
            int k = atoi(w[4]);
            for (int i = 0; i < k && i < 31; i++) a[i] = w[5 + i];
            race(w[1], atoi(w[2]), w[3], a, w + 5 + k);
        } else if (!strcmp(w[0], "hold")) {
            printf("HELD %s: %s\n", w[1], take(place(w[2], w[3]), strcmp(w[4], "shared") ? LOCK_EX : LOCK_SH, &kept));
        } else if (!strcmp(w[0], "drop")) { bad = close(kept); kept = -1; }
        else if (!strcmp(w[0], "probe")) probe(w[1], w[2]);
        else if (!strcmp(w[0], "sum")) {
            uint64_t h = 14695981039346656037u;
            trouble = 0;
            for (int i = 2; i < n; i++) h = walk(h, w[i]);
            if (trouble) printf("SUM %s: %d unread\n", w[1], trouble);
            else printf("SUM %s: %016llx\n", w[1], (unsigned long long)h);
        } else if (!strcmp(w[0], "show")) show(w[1], w[2]);
        else if (!strcmp(w[0], "copy")) bad = copy(w[1], w[2]);
        else if (!strcmp(w[0], "write")) {
            int fd = open(w[1], O_WRONLY | O_CREAT | O_EXCL, 0644);
            bad = fd < 0 || write(fd, "damaged\n", 8) != 8 || close(fd);
        } else if (!strcmp(w[0], "remove")) bad = unlink(w[1]) && errno != ENOENT;
        else bad = 1;
        if (bad) printf("TROUBLE %s %s: errno %d\n", w[0], w[1] ? w[1] : "", errno);
    }
    printf("SCRIPT %s\n", f ? "end" : "missing");
    sync();
    reboot(RB_AUTOBOOT);
    for (;;) pause();
}
