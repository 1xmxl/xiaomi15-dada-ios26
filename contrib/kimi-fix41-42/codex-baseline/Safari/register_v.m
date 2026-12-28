#import <Foundation/Foundation.h>
#include <dlfcn.h>
#include <unistd.h>
#include <fcntl.h>

@interface NSObject (Dada23G90)
- (id)initWithBundleIdentifier:(NSString *)bid error:(NSError **)e;
- (id)initWithURL:(NSURL *)url error:(NSError **)e;
- (NSString *)bundleIdentifier;
+ (id)defaultWorkspace;
- (BOOL)enumerateCryptexContentWithBlock:(void (^)(id))handler error:(NSError **)error;
- (NSURL *)bundleURL;
+ (id)sharedInstance;
- (NSSet *)cryptexExtensionKitExtensionsDirectories;
+ (id)bundleForURL:(NSURL *)url error:(NSError **)err;
- (id)initWithScanOptions:(unsigned long long)options personaUniqueString:(id)persona;
- (BOOL)_scanExtensionKitLocations:(id)urls withError:(NSError **)err;
@end
static void reportError(NSError *e);
@interface ScanObserver:NSObject
@property(atomic) NSUInteger seen;
@end
@implementation ScanObserver
- (void)errorOccurred:(NSError *)e {reportError(e);}

- (BOOL)scanExecutableBundle:(id)b inContainer:(id)c forPersona:(id)p withError:(NSError **)e {
    self.seen++;
    return YES;
}
@end

static void report(NSString *bid,NSString *step,NSError *e) {
    int fd=open("/dev/console",O_WRONLY|O_NOCTTY|O_NONBLOCK|O_CLOEXEC);
    if(fd<0)return;
    NSString *s=[NSString stringWithFormat:@"DADA_WK_V %@ %@ %@ %ld\n",bid,step,e.domain?:@"-", (long)e.code];
    write(fd,s.UTF8String,strlen(s.UTF8String));
    close(fd);
}
static void check(NSString *name) {
    NSString *bid=[@"com.apple.WebKit." stringByAppendingString:name];
    @try {
        Class ls=NSClassFromString(@"LSApplicationExtensionRecord");
        NSError *e=nil;
        id current=[[ls alloc] initWithBundleIdentifier:bid error:&e];
        report(bid,current?@"found":@"missing",e);
        NSString *path=[NSString stringWithFormat:@"/System/Cryptexes/OS/System/Library/ExtensionKit/Extensions/%@Extension.appex",name];
        e=nil;
        id rec=[[ls alloc] initWithURL:[NSURL fileURLWithPath:path isDirectory:YES] error:&e];
        report(bid,[[rec bundleIdentifier] isEqual:bid]?@"url-ok":@"url-failed",e);
    } @catch(NSException *ex){report(bid,ex.name,nil);}
}
static void reportError(NSError *e){report(@"observer",@"error",e);}
static void inspectFolders(void) {
    @try {
        id cfg=[NSClassFromString(@"MIDaemonConfiguration") sharedInstance];
        NSSet *dirs=[cfg cryptexExtensionKitExtensionsDirectories];
        report(@"folders",[NSString stringWithFormat:@"count=%lu",(unsigned long)dirs.count],nil);
        for(NSURL *url in dirs){
            NSError *e=nil;
            NSArray *list=[[NSFileManager defaultManager] contentsOfDirectoryAtURL:url includingPropertiesForKeys:nil options:0 error:&e];
            report(@"folder",[NSString stringWithFormat:@"%@ count=%lu",url.path,(unsigned long)list.count],e);
            for(NSURL *ext in list){
                if(![ext.pathExtension isEqual:@"appex"])continue;
                e=nil;
                id b=[NSClassFromString(@"MIExtensionKitBundle") bundleForURL:ext error:&e];
                report(ext.lastPathComponent,b?NSStringFromClass([b class]):@"init-failed",e);
            }
        }
        if(!dirs.count)return;
        id scanner=[[NSClassFromString(@"MIFilesystemScanner") alloc] initWithScanOptions:0x300 personaUniqueString:nil];
        ScanObserver *observer=[ScanObserver new];
        [scanner setDelegate:(id)observer];
        NSError *err=nil;
        BOOL ok=[scanner _scanExtensionKitLocations:dirs withError:&err];
        report(@"observer",[NSString stringWithFormat:@"ok=%d callbacks=%lu",ok,(unsigned long)observer.seen],err);
    } @catch(NSException *ex){report(@"observer",ex.name,nil);}
}
static void scan(void) {
 @try {
    dlopen("/System/Library/PrivateFrameworks/InstalledContentLibrary.framework/InstalledContentLibrary",RTLD_NOW);
    inspectFolders();
    id ws=[NSClassFromString(@"ICLWorkspace") defaultWorkspace];
    if(![ws respondsToSelector:@selector(enumerateCryptexContentWithBlock:error:)]){report(@"scan",@"unavailable",nil);return;}
    NSMutableArray *items=[NSMutableArray array];
    NSError *e=nil;
    report(@"scan",@"begin",nil);
    BOOL ok=[ws enumerateCryptexContentWithBlock:^(id r){
        @synchronized(items){
            if(r)[items addObject:r];
        }
    } error:&e];
    report(@"scan",[NSString stringWithFormat:@"ok=%d count=%lu",ok,(unsigned long)items.count],e);
    NSUInteger i=0;
    for(id r in [items copy]){
        NSString *bid=[r respondsToSelector:@selector(bundleIdentifier)]?[r bundleIdentifier]:nil;
        if([r isKindOfClass:NSDictionary.class])bid=r[@"CFBundleIdentifier"];
        if(i++<4 || [bid hasPrefix:@"com.apple.WebKit"] || [r isKindOfClass:NSClassFromString(@"ICLAppExtensionRecord")])
            report(@"scan",[NSString stringWithFormat:@"%@ %@",NSStringFromClass([r class]),bid?:@"unknown"],nil);
    }
 } @catch(NSException *ex){report(@"scan",ex.name,nil);}
}
int main(void) {
    @autoreleasepool {
        alarm(110);
        sleep(49);
        dlopen("/System/Library/Frameworks/CoreServices.framework/CoreServices",RTLD_NOW);
        report(@"installd",access("/usr/libexec/installd",X_OK)==0?@"executable":@"unavailable",nil);
        for(int i=0;i<3;i++){
            if(i)sleep(10);
            for(NSString *s in @[@"Networking",@"WebContent",@"GPU"])check(s);
            if(!i)scan();
        }
    }
    return 0;
}
