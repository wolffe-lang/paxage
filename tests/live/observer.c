/* First boot service in a disposable PAX fixture. No calls into the client. */
#include <dirent.h>
#include <errno.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>

#define STATE "/var/lib/paxage"

static int absent(const char *path) {
    struct stat st;
    return lstat(path, &st) < 0 && errno == ENOENT;
}

static int empty(const char *path) {
    DIR *dir = opendir(path);
    if (!dir) return 0;
    int ok = 1;
    struct dirent *item;
    errno = 0;
    while ((item = readdir(dir))) {
        if (strcmp(item->d_name, ".") && strcmp(item->d_name, "..")) ok = 0;
    }
    if (errno) ok = 0;
    return !closedir(dir) && ok;
}

static int same(const char *path, const char *want) {
    FILE *a = fopen(path, "rb"), *b = fopen(want, "rb");
    if (!a || !b) return 0;
    int x, y;
    do {
        x = fgetc(a);
        y = fgetc(b);
    } while (x != EOF && x == y);
    int ok = x == y && !ferror(a) && !ferror(b);
    fclose(a);
    fclose(b);
    return ok;
}

/* After a kernel reconciliation case: the kernel file the image expects, and no other kernel directory. */
static int line(const char *path, char *out, size_t size) {
    FILE *f = fopen(path, "r");
    if (!f) return 0;
    int ok = fgets(out, (int)size, f) != NULL && !strchr(out, '\n');
    return !fclose(f) && ok;
}

static const char *kernel(void) {
    char path[64] = {0}, gone[64] = {0};
    if (!line("/checks/kernel-path", path, sizeof path) || !line("/checks/kernel-gone", gone, sizeof gone)) return NULL;
    if (!empty(STATE "/transactions") || !same(path, "/checks/kernel") || !absent(gone)) return NULL;
    return "kernel";
}

static const char *observe(void) {
    if (!absent("/run/pxg/phase")) return NULL;
    if (absent(STATE) && absent("/checks/side")) return "fresh";
    if (!absent("/checks/kernel-path")) return kernel();
    if (!same(STATE "/current", "/checks/current") || !empty(STATE "/transactions") ||
        !absent(STATE "/current.t2") || !absent("/.paxage-t2-0") || !absent("/.paxage-t2-u0")) return NULL;
    char side[8] = {0};
    FILE *expected = fopen("/checks/side", "r");
    if (!expected || !fgets(side, sizeof side, expected)) return NULL;
    fclose(expected);
    if (!strcmp(side, "new")) {
        return absent("/paper.txt") && same(STATE "/generations/2/db.pxg", "/checks/database") ? "new" : NULL;
    }
    struct stat st;
    if (strcmp(side, "old") || !same(STATE "/generations/1/db.pxg", "/checks/database") ||
        !absent(STATE "/generations/2") || lstat("/paper.txt", &st) || !S_ISREG(st.st_mode) ||
        (st.st_mode & 07777) != 0644 || st.st_uid || st.st_gid || st.st_nlink != 1) return NULL;
    FILE *f = fopen("/paper.txt", "rb");
    char data[16];
    if (!f || fread(data, 1, sizeof data, f) != 10 || memcmp(data, "sheet one\n", 10)) return NULL;
    fclose(f);
    return "old";
}

int main(void) {
    const char *verdict = observe();
    printf("STATE %s\n", verdict ? verdict : "invalid");
    return verdict ? 0 : 1;
}
