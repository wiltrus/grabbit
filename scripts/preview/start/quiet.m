// Put into Grabbit by scripts/check-start.sh, so the real app can start on a Mac someone is using without being noticed.
// What would show, sound, take keys, or reach other programs is written down in a log instead. All the rest is the app's own.
#import <AppKit/AppKit.h>
#import <Carbon/Carbon.h>
#import <ServiceManagement/ServiceManagement.h>
#import <UserNotifications/UserNotifications.h>
#import <execinfo.h>
#import <objc/runtime.h>
#import <sys/xattr.h>

static int logFile = -1;
static void note(NSString *text) {
    NSData *line = [[[text stringByReplacingOccurrencesOfString:@"\n" withString:@" "] stringByAppendingString:@"\n"] dataUsingEncoding:NSUTF8StringEncoding];
    write(logFile, line.bytes, line.length);
}

// MARK: Keys and sounds

static OSStatus quietRegister(UInt32 code, UInt32 modifiers, EventHotKeyID which, EventTargetRef target, OptionBits options, EventHotKeyRef *key) {
    note([NSString stringWithFormat:@"key %u", which.id]);
    *key = (EventHotKeyRef)(uintptr_t)(0x1000 + which.id);
    return noErr;
}
static OSStatus quietUnregister(EventHotKeyRef key) { return noErr; }
static void quietBeep(void) { note(@"beep"); }
/// A copy that really has the mark can't be started here: macOS would put a question about it on the screen.
static ssize_t markedAsDownloaded(const char *path, const char *name, void *value, size_t size, u_int32_t position, int options) {
    if (getenv("GRABBIT_START_DOWNLOADED") && !strcmp(name, "com.apple.quarantine")) { note(@"downloaded"); return 0; }
    return getxattr(path, name, value, size, position, options);
}
#define INSTEAD(new, old) __attribute__((used, section("__DATA,__interpose"))) static struct { const void *a, *b; } swap_##old = { (const void *)new, (const void *)old }
INSTEAD(quietRegister, RegisterEventHotKey);
INSTEAD(quietUnregister, UnregisterEventHotKey);
INSTEAD(quietBeep, NSBeep);
INSTEAD(markedAsDownloaded, getxattr);

// MARK: The menu bar and the notifications

/// Has a button, but no place in the menu bar.
@interface QuietItem : NSObject
@property (strong) NSStatusBarButton *button;
@property (strong) NSMenu *menu;
@property CGFloat length;
@property (getter=isVisible) BOOL visible;
@end
@implementation QuietItem
@end

@interface QuietCenter : NSObject
@property (weak) id delegate;
@end
@implementation QuietCenter
- (void)setNotificationCategories:(NSSet *)all {}
- (void)requestAuthorizationWithOptions:(UNAuthorizationOptions)options completionHandler:(void (^)(BOOL, NSError *))done {
    note(@"asks for notifications");
    done(NO, nil);
}
- (void)getNotificationSettingsWithCompletionHandler:(void (^)(UNNotificationSettings *))done {
    dispatch_async(dispatch_get_global_queue(0, 0), ^{ done(class_createInstance(UNNotificationSettings.class, 0)); });
}
- (void)addNotificationRequest:(UNNotificationRequest *)request withCompletionHandler:(void (^)(NSError *))done {
    note([@"notification: " stringByAppendingString:request.content.title]);
    if (done) done(nil);
}
@end

// MARK: Everything else

static void instead(Class type, SEL name, id block) {
    Method method = class_getInstanceMethod(type, name);
    if (!method) { note([NSString stringWithFormat:@"CRASH no %@ to keep quiet", NSStringFromSelector(name)]); _exit(98); }
    method_setImplementation(method, imp_implementationWithBlock(block));
}

/// macOS would put up a window about it.
static void crashed(int signal) {
    char text[40];
    write(logFile, text, snprintf(text, sizeof text, "CRASH signal %d\n", signal));
    void *calls[40];
    backtrace_symbols_fd(calls, backtrace(calls, 40), logFile);
    _exit(99);
}
static void raised(NSException *error) { note([NSString stringWithFormat:@"CRASH %@ %@", error.name, error.reason]); }

/// A busy Mac can be late with what look() does, and "alive" is the end.
static BOOL looking;
static void alive(void) {
    if (looking) dispatch_after(dispatch_time(DISPATCH_TIME_NOW, NSEC_PER_SEC / 5), dispatch_get_main_queue(), ^{ alive(); });
    else note(@"alive");
}

/// The ones Grabbit fills when they open.
static NSMutableArray<NSMenu *> *menus;

/// What someone would open first. Only with a Grabbit that is up.
static void look(void) {
    looking = YES;
    id actions = NSApp.delegate;
    for (NSMenu *menu in menus) {
        if (![@[@"Save To", @"Recent"] containsObject:menu.title]) continue;
        [menu.delegate menuNeedsUpdate:menu];
        note([NSString stringWithFormat:@"%@: %@", menu.title, [[menu.itemArray valueForKey:@"title"] componentsJoinedByString:@" | "]]);
        // Finder and the folder are only opened on a drive that doesn't answer.
        if (!getenv("DEAD_DRIVE")) continue;
        NSMenuItem *item = [menu.title isEqual:@"Recent"] ? menu.itemArray.firstObject : [menu itemWithTitle:@"Open in Finder"];
        [NSApp sendAction:item.action to:item.target from:item];
    }
    for (NSString *name in @[@"showHistory", @"openSettings", @"showNews"]) {
        // It runs the download tools too.
        if (getenv("GRABBIT_START_NO_SETTINGS") && [name isEqual:@"openSettings"]) continue;
        SEL action = NSSelectorFromString(name);
        // Earlier versions don't have them all.
        if ([actions respondsToSelector:action]) ((void (*)(id, SEL))[actions methodForSelector:action])(actions, action);
    }
    note(@"looked");
    // Someone came from Finder, and has had the Mac locked since. Then they close the last window.
    for (NSString *name in @[@"com.apple.finder", @"com.apple.loginwindow"]) {
        NSRunningApplication *one = [NSRunningApplication runningApplicationsWithBundleIdentifier:name].firstObject;
        if (one) [NSWorkspace.sharedWorkspace.notificationCenter postNotificationName:NSWorkspaceDidActivateApplicationNotification
                                                                               object:NSWorkspace.sharedWorkspace userInfo:@{NSWorkspaceApplicationKey: one}];
    }
    instead(NSApplication.class, @selector(isActive), ^(id app) { return YES; });
    for (NSWindow *window in NSApp.windows) if ([window.title isEqual:@"Grabbit Settings"]) [window close];
    // A message goes away without being closed.
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, NSEC_PER_SEC / 2), dispatch_get_main_queue(), ^{
        note(@"a message is gone");
        NSWindow *message = [[NSPanel alloc] initWithContentRect:NSMakeRect(0, 0, 9, 9) styleMask:NSWindowStyleMaskTitled backing:NSBackingStoreBuffered defer:YES];
        [NSNotificationCenter.defaultCenter postNotificationName:NSWindowDidResignKeyNotification object:message];
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW, NSEC_PER_SEC / 2), dispatch_get_main_queue(), ^{ looking = NO; });
    });
}

__attribute__((constructor)) static void begin(void) {
    logFile = open(getenv("GRABBIT_START_LOG"), O_WRONLY | O_CREAT | O_APPEND | O_CLOEXEC, 0600);
    // Not in the programs Grabbit starts.
    unsetenv("DYLD_INSERT_LIBRARIES");
    for (NSNumber *kind in @[@SIGILL, @SIGTRAP, @SIGABRT, @SIGBUS, @SIGSEGV, @SIGFPE, @SIGSYS]) signal(kind.intValue, crashed);
    NSSetUncaughtExceptionHandler(raised);

    instead(NSStatusBar.class, @selector(statusItemWithLength:), ^(id bar, CGFloat length) {
        QuietItem *item = [QuietItem new];
        item.button = [[NSStatusBarButton alloc] initWithFrame:NSMakeRect(0, 0, 23, 22)];
        note(@"icon");
        return (id)CFBridgingRelease(CFBridgingRetain(item));
    });
    static QuietCenter *center;
    center = [QuietCenter new];
    instead(object_getClass(UNUserNotificationCenter.class), @selector(currentNotificationCenter), ^(id type) { return center; });

    void (^shown)(NSWindow *) = ^(NSWindow *window) { note([@"window: " stringByAppendingString:window.title]); };
    instead(NSWindow.class, @selector(orderWindow:relativeTo:), ^(NSWindow *window, NSWindowOrderingMode mode, NSInteger other) { if (mode != NSWindowOut) shown(window); });
    instead(NSWindow.class, @selector(orderFront:), ^(NSWindow *window, id sender) { shown(window); });
    instead(NSWindow.class, @selector(orderFrontRegardless), ^(NSWindow *window) { shown(window); });
    instead(NSWindow.class, @selector(makeKeyAndOrderFront:), ^(NSWindow *window, id sender) { shown(window); });
    instead(NSWindow.class, @selector(makeKeyWindow), ^(NSWindow *window) {});
    instead(NSAlert.class, @selector(runModal), ^(NSAlert *alert) { note([@"question: " stringByAppendingString:alert.messageText]); return (NSModalResponse)NSAlertSecondButtonReturn; });
    instead(NSApplication.class, @selector(activateIgnoringOtherApps:), ^(id app, BOOL all) {});

    instead(NSRunningApplication.class, @selector(activateWithOptions:), ^(NSRunningApplication *one, NSApplicationActivationOptions how) {
        note([@"in front: " stringByAppendingString:one.bundleIdentifier ?: @"?"]);
        return YES;
    });

    // The Grabbit and the browsers that are open on this Mac listen to the same names.
    instead(object_getClass(NSDistributedNotificationCenter.defaultCenter), @selector(postNotificationName:object:userInfo:deliverImmediately:),
            ^(id center, NSString *name, id object, id info, BOOL now) {});
    instead(NSWorkspace.class, @selector(openURL:), ^(id space, NSURL *url) { note(@"opens something"); return YES; });
    instead(NSWorkspace.class, @selector(activateFileViewerSelectingURLs:), ^(id space, id urls) { note(@"opens something"); });
    instead(SMAppService.class, @selector(registerAndReturnError:), ^(id service, NSError **error) { note(@"starts at login"); return YES; });

    menus = [NSMutableArray new];
    Method set = class_getInstanceMethod(NSMenu.class, @selector(setDelegate:));
    void (*usual)(id, SEL, id) = (void (*)(id, SEL, id))method_getImplementation(set);
    instead(NSMenu.class, @selector(setDelegate:), ^(NSMenu *menu, id delegate) {
        usual(menu, @selector(setDelegate:), delegate);
        if (delegate) [menus addObject:menu];
    });

    double seconds = atof(getenv("GRABBIT_START_SECONDS") ?: "10");
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, seconds / 2 * NSEC_PER_SEC), dispatch_get_main_queue(), ^{ if (getenv("GRABBIT_START_LOOK")) look(); });
    // From the main queue, so one that hangs doesn't say it.
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, seconds * NSEC_PER_SEC), dispatch_get_main_queue(), ^{ alive(); });
}
