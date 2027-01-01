// Finder starts with a minimal PATH. Keep Studio and detached workers on one interpreter.
#import <AppKit/AppKit.h>
#include <unistd.h>

static int failure(NSString *reason, BOOL check) {
    fprintf(stderr, "%s\n", reason.UTF8String);
    if (!check) {
        [NSApplication sharedApplication];
        NSAlert *alert = [[NSAlert alloc] init];
        alert.messageText = @"Biosphere Studio could not start";
        alert.informativeText = reason;
        [alert runModal];
    }
    return 1;
}

int main(int argc, char **argv) {
    @autoreleasepool {
        BOOL check = argc == 2 && strcmp(argv[1], "--check") == 0;
        NSString *home = NSProcessInfo.processInfo.environment[@"HOME"] ?: NSHomeDirectory();
        NSString *bin = [home stringByAppendingPathComponent:
            @"Library/Application Support/Biosphere/studio-env/bin"];
        NSString *python = [bin stringByAppendingPathComponent:@"python3"];
        NSString *cli = [NSBundle.mainBundle.resourcePath
            stringByAppendingPathComponent:@"kit/payload/bin/biosphere"];
        if (![[NSFileManager defaultManager] isExecutableFileAtPath:cli])
            return failure(@"Missing Biosphere executable. Reinstall the application.", check);
        NSString *path = [bin stringByAppendingString:@":/usr/bin:/bin:/usr/sbin:/sbin"];
        if ([bin containsString:@":"] || setenv("PATH", path.fileSystemRepresentation, 1))
            return failure(@"Cannot configure the Studio environment path.", check);

        NSTask *probe = [[NSTask alloc] init];
        probe.executableURL = [NSURL fileURLWithPath:python];
        probe.arguments = @[@"-I", @"-B", @"-c",
            (@"import sys, PySide6\n"
             "from PySide6 import QtWidgets\n"
             "sys.exit(0 if sys.version_info >= (3,10) and PySide6.__version__ == '6.12.1' else 1)")];
        if ([probe launchAndReturnError:NULL])
            [probe waitUntilExit];
        if (!probe.processIdentifier || probe.terminationStatus != 0)
            return failure([NSString stringWithFormat:
                @"Install Python 3.10+ with PySide6-Essentials 6.12.1 at %@. "
                 "See the macOS setup instructions in docs/release.md.", python], check);

        const char *exe = cli.fileSystemRepresentation;
        if (argc == 3 && strcmp(argv[1], "--library") == 0)
            execl(exe, exe, "studio", "--library", argv[2], (char *)NULL);
        else
            execl(exe, exe, "studio", check ? "--help" : NULL, (char *)NULL);
        return failure(@"Could not execute the installed CLI. Check its permissions.", check);
    }
}
