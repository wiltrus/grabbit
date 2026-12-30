// Put into Grabbit by scripts/check-start.sh and scripts/render-previews.sh: a drive that is there, but doesn't answer, like a
// network drive after the network has gone. DEAD_DRIVE is where it is, and with more than one, links to it, with a : between.
// Whoever asks about something on it waits for DEAD_SECONDS. The main thread doesn't, but what it asked is written in DEAD_LOG:
// a real drive like that would have stopped all of Grabbit.
#import <Foundation/Foundation.h>
#import <execinfo.h>
#import <fcntl.h>
#import <sys/attr.h>
#import <sys/mount.h>
#import <sys/stat.h>
#import <dirent.h>
#import <pthread.h>
#import <unistd.h>

static BOOL isDead(const char *path) {
    static const char *drives;
    static dispatch_once_t once;
    dispatch_once(&once, ^{ drives = getenv("DEAD_DRIVE") ? strdup(getenv("DEAD_DRIVE")) : ""; });
    if (!path) return NO;
    for (const char *drive = drives; *drive;) {
        size_t length = strcspn(drive, ":");
        // A link can be read without asking what it leads to.
        if (!strncmp(path, drive, length) && (path[length] == '/' || (!path[length] && drive == drives))) return YES;
        drive += length + (drive[length] == ':');
    }
    return NO;
}

static void ask(const char *how, const char *path) {
    if (!isDead(path)) return;
    if (!pthread_main_np()) { sleep(atoi(getenv("DEAD_SECONDS") ?: "60")); return; }
    int log = open(getenv("DEAD_LOG"), O_WRONLY | O_CREAT | O_APPEND | O_CLOEXEC, 0600);
    dprintf(log, "HANGS %s %s\n", how, path);
    if (getenv("DEAD_STACKS")) {
        void *calls[30];
        backtrace_symbols_fd(calls, backtrace(calls, 30), log);
    }
    close(log);
}

#define INSTEAD(name, result, takes, gives, path) \
    static result dead_##name takes { ask(#name, path); return name gives; } \
    __attribute__((used, section("__DATA,__interpose"))) static struct { const void *a, *b; } swap_##name = { (const void *)dead_##name, (const void *)name };
INSTEAD(stat, int, (const char *path, struct stat *about), (path, about), path)
INSTEAD(lstat, int, (const char *path, struct stat *about), (path, about), path)
INSTEAD(fstatat, int, (int from, const char *path, struct stat *about, int how), (from, path, about, how), path)
INSTEAD(access, int, (const char *path, int how), (path, how), path)
INSTEAD(faccessat, int, (int from, const char *path, int how, int more), (from, path, how, more), path)
INSTEAD(getattrlist, int, (const char *path, void *list, void *into, size_t size, unsigned int how), (path, list, into, size, how), path)
INSTEAD(statfs, int, (const char *path, struct statfs *about), (path, about), path)
INSTEAD(opendir, DIR *, (const char *path), (path), path)
INSTEAD(mkdir, int, (const char *path, mode_t mode), (path, mode), path)
INSTEAD(readlink, ssize_t, (const char *path, char *into, size_t size), (path, into, size), path)
static int dead_open(const char *path, int how, ...) {
    va_list more;
    va_start(more, how);
    int mode = how & O_CREAT ? va_arg(more, int) : 0;
    va_end(more);
    ask("open", path);
    return open(path, how, mode);
}
__attribute__((used, section("__DATA,__interpose"))) static struct { const void *a, *b; } swap_open = { (const void *)dead_open, (const void *)open };
