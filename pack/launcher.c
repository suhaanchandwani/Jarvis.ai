#include <ApplicationServices/ApplicationServices.h>
#import <AppKit/AppKit.h>
#include <dispatch/dispatch.h>
#include <errno.h>
#include <glob.h>
#include <libgen.h>
#include <limits.h>
#include <mach-o/dyld.h>
#include <signal.h>
#include <spawn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/select.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <sys/wait.h>
#include <unistd.h>

extern char **environ;

@interface JarvisLauncherDelegate : NSObject <NSApplicationDelegate>
@property (nonatomic) pid_t jarvisProcess;
@end

@implementation JarvisLauncherDelegate
- (NSApplicationTerminateReply)applicationShouldTerminate:(NSApplication *)sender {
    kill(self.jarvisProcess, SIGTERM);
    return NSTerminateLater;
}
@end

static void die(const char *msg) {
    fprintf(stderr, "Jarvis: %s\n", msg);
    exit(1);
}

static void rewrite_tts_home(const char *root) {
    char cfg[PATH_MAX];
    snprintf(cfg, sizeof(cfg), "%s/venv-tts/pyvenv.cfg", root);
    if (access(cfg, F_OK) != 0) {
        return;
    }
    char pattern[PATH_MAX];
    snprintf(pattern, sizeof(pattern), "%s/tools/python/cpython-3.12*-macos-aarch64-none/bin", root);
    glob_t g;
    if (glob(pattern, 0, NULL, &g) != 0 || g.gl_pathc == 0) {
        globfree(&g);
        return;
    }
    FILE *in = fopen(cfg, "r");
    if (!in) {
        globfree(&g);
        return;
    }
    char tmp[PATH_MAX];
    snprintf(tmp, sizeof(tmp), "%s.tmp", cfg);
    FILE *out = fopen(tmp, "w");
    if (!out) {
        fclose(in);
        globfree(&g);
        return;
    }
    char line[1024];
    int wrote = 0;
    while (fgets(line, sizeof(line), in)) {
        if (strncmp(line, "home =", 6) == 0) {
            fprintf(out, "home = %s\n", g.gl_pathv[0]);
            wrote = 1;
        } else {
            fputs(line, out);
        }
    }
    if (!wrote) {
        fprintf(out, "home = %s\n", g.gl_pathv[0]);
    }
    fclose(in);
    fclose(out);
    globfree(&g);
    rename(tmp, cfg);
}

static int trusted(int prompt) {
    if (!prompt) {
        return AXIsProcessTrusted();
    }
    const void *key = kAXTrustedCheckOptionPrompt;
    const void *val = kCFBooleanTrue;
    CFDictionaryRef opts = CFDictionaryCreate(
        NULL, &key, &val, 1,
        &kCFTypeDictionaryKeyCallBacks, &kCFTypeDictionaryValueCallBacks);
    int ok = AXIsProcessTrustedWithOptions(opts);
    CFRelease(opts);
    return ok;
}

static int post_key(pid_t pid, CGKeyCode code, int cmd) {
    CGEventSourceRef src = CGEventSourceCreate(kCGEventSourceStateHIDSystemState);
    CGEventRef down = CGEventCreateKeyboardEvent(src, code, true);
    CGEventRef up = CGEventCreateKeyboardEvent(src, code, false);
    if (!down || !up) {
        if (down) CFRelease(down);
        if (up) CFRelease(up);
        if (src) CFRelease(src);
        return 0;
    }
    if (cmd) {
        CGEventSetFlags(down, kCGEventFlagMaskCommand);
        CGEventSetFlags(up, kCGEventFlagMaskCommand);
    }
    CGEventPostToPid(pid, down);
    CGEventPostToPid(pid, up);
    CFRelease(down);
    CFRelease(up);
    if (src) {
        CFRelease(src);
    }
    return 1;
}

static void handle_key(int fd) {
    char buf[160];
    ssize_t n = read(fd, buf, sizeof(buf) - 1);
    if (n <= 0) {
        return;
    }
    buf[n] = 0;
    char *nl = strchr(buf, '\n');
    if (nl) {
        *nl = 0;
    }
    int prompt = strcmp(buf, "prompt") == 0;
    if (!trusted(prompt)) {
        write(fd, "denied\n", 7);
        return;
    }
    if (strcmp(buf, "ping") == 0 || prompt) {
        write(fd, "ok\n", 3);
        return;
    }
    int pid, code, modifier;
    if (sscanf(buf, "pid-key %d %d %d", &pid, &code, &modifier) != 3 ||
        pid <= 0 || code < 0 || code > 127 || (modifier != 0 && modifier != 1)) {
        write(fd, "no\n", 3);
        return;
    }
    if (!post_key(pid, (CGKeyCode)code, modifier)) {
        write(fd, "no\n", 3);
        return;
    }
    usleep(20000);
    write(fd, "ok\n", 3);
}

static void serve_keys(const char *path) {
    int fd = socket(AF_UNIX, SOCK_STREAM, 0);
    if (fd < 0) {
        return;
    }
    struct sockaddr_un addr;
    memset(&addr, 0, sizeof(addr));
    addr.sun_family = AF_UNIX;
    strncpy(addr.sun_path, path, sizeof(addr.sun_path) - 1);
    unlink(path);
    if (bind(fd, (struct sockaddr *)&addr, sizeof(addr)) != 0) {
        close(fd);
        return;
    }
    chmod(path, 0600);
    listen(fd, 8);
    int ok = trusted(0);
    fprintf(stdout, "Keys: %s\n", ok ? "ready" : "Accessibility still off for Jarvis");
    fflush(stdout);
    while (getppid() != 1) {
        fd_set set;
        FD_ZERO(&set);
        FD_SET(fd, &set);
        struct timeval tv;
        tv.tv_sec = 0;
        tv.tv_usec = 200000;
        if (select(fd + 1, &set, NULL, NULL, &tv) > 0) {
            int client = accept(fd, NULL, NULL);
            if (client >= 0) {
                handle_key(client);
                close(client);
            }
        }
    }
    close(fd);
    unlink(path);
}

int main(int argc, char **argv) {
    (void)argc;
    (void)argv;
    setenv("MallocStackLogging", "0", 1);
    setenv("MallocNanoZone", "0", 1);
    setenv("PYTHONUNBUFFERED", "1", 1);

    char exe[PATH_MAX];
    uint32_t n = sizeof(exe);
    if (_NSGetExecutablePath(exe, &n) != 0) {
        die("could not find executable path");
    }
    char real[PATH_MAX];
    if (!realpath(exe, real)) {
        die("could not resolve executable path");
    }
    char *slash = strrchr(real, '/');
    if (!slash) {
        die("bad executable path");
    }
    *slash = 0; /* .../Contents/MacOS */
    char *contents = strrchr(real, '/');
    if (!contents) {
        die("bad bundle layout");
    }
    *contents = 0; /* .../Contents */
    char root[PATH_MAX];
    snprintf(root, sizeof(root), "%s/Resources/App", real);
    if (chdir(root) != 0) {
        die("could not open bundled app folder");
    }

    char logdir[PATH_MAX];
    const char *home = getenv("HOME");
    if (home && home[0]) {
        snprintf(logdir, sizeof(logdir), "%s/Library/Logs", home);
        mkdir(logdir, 0755);
        char log[PATH_MAX];
        snprintf(log, sizeof(log), "%s/Jarvis.log", logdir);
        FILE *lf = fopen(log, "a");
        if (lf) {
            dup2(fileno(lf), STDOUT_FILENO);
            dup2(fileno(lf), STDERR_FILENO);
            fclose(lf);
        }
    }

    char py[PATH_MAX];
    snprintf(py, sizeof(py), "%s/runtime-venv/bin/Jarvis Engine", root);
    if (access(py, X_OK) != 0) {
        rewrite_tts_home(root);
        snprintf(py, sizeof(py), "%s/venv/bin/python", root);
    }
    char script[PATH_MAX];
    snprintf(script, sizeof(script), "%s/main.py", root);
    if (access(py, X_OK) != 0) {
        die("missing bundled Python");
    }
    char sock[PATH_MAX];
    if (home && home[0]) {
        snprintf(sock, sizeof(sock), "%s/Library/Application Support/Jarvis/keys.sock", home);
        char support[PATH_MAX];
        snprintf(support, sizeof(support), "%s/Library/Application Support/Jarvis", home);
        mkdir(support, 0700);
    } else {
        snprintf(sock, sizeof(sock), "/tmp/jarvis-keys.sock");
    }
    setenv("JARVIS_KEYS_SOCK", sock, 1);
    char launcher_pid[32];
    snprintf(launcher_pid, sizeof(launcher_pid), "%ld", (long)getpid());
    setenv("JARVIS_LAUNCHER_PID", launcher_pid, 1);

    pid_t keys = fork();
    if (keys == 0) {
        serve_keys(sock);
        _exit(0);
    }

    char *args[] = {py, script, NULL};
    pid_t child = 0;
    int rc = posix_spawn(&child, py, NULL, NULL, args, environ);
    if (rc != 0) {
        if (keys > 0) {
            kill(keys, SIGTERM);
        }
        die("could not start Python");
    }
    @autoreleasepool {
        NSApplication *app = [NSApplication sharedApplication];
        __attribute__((objc_precise_lifetime))
        JarvisLauncherDelegate *delegate = [JarvisLauncherDelegate new];
        delegate.jarvisProcess = child;
        app.delegate = delegate;
        [app setActivationPolicy:NSApplicationActivationPolicyRegular];

        const char *socketPath = sock;
        dispatch_async(dispatch_get_global_queue(QOS_CLASS_UTILITY, 0), ^{
            int status = 0;
            pid_t result;
            do {
                result = waitpid(child, &status, 0);
            } while (result < 0 && errno == EINTR);
            if (keys > 0) {
                kill(keys, SIGTERM);
                while (waitpid(keys, NULL, 0) < 0 && errno == EINTR) {}
            }
            unlink(socketPath);
            exit(result == child && WIFEXITED(status) ? WEXITSTATUS(status) : 1);
        });
        [app run];
    }
    return 0;
}
