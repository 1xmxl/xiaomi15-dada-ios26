#import <Foundation/Foundation.h>
#include <dlfcn.h>
#include <unistd.h>
#include <fcntl.h>

@interface NSObject (Dada23G90)
+ (id)defaultWorkspace;
- (id)initWithBundleURL:(NSURL *)url error:(NSError **)e;
- (id)initWithBundleIdentifier:(NSString *)bid error:(NSError **)e;
- (id)initWithURL:(NSURL *)url error:(NSError **)e;
+ (id)bundleForURL:(NSURL *)url error:(NSError **)e;
- (id)initWithAppExtensionBundle:(id)b inBundleIdentifier:(NSString *)owner dataContainers:(NSArray *)c;
- (id)bundleRecordWithError:(NSError **)e;
- (NSURL *)bundleURL;
- (NSString *)bundleIdentifier;
- (NSDictionary *)legacyRecordDictionary;
- (BOOL)registerBuiltinStandaloneExtension:(id)r personaUniqueStrings:(id)p operationUUID:(NSUUID *)uuid requestContext:(id)c saveObserver:(id)s registrationError:(NSError **)e;
@end

static NSMutableArray *events;
static void report(NSString *bid,NSString *step,NSError *e) {
    int fd=open("/dev/console",O_WRONLY|O_NOCTTY|O_NONBLOCK|O_CLOEXEC);
    if(fd<0)return;
    NSString *s=[NSString stringWithFormat:@"DADA_WK_S %@ %@ %@ %ld\n",bid,step,e.domain?:@"-", (long)e.code];
    [events addObject:s];
    write(fd,s.UTF8String,strlen(s.UTF8String));
    close(fd);
}
static void check(NSString *name, BOOL attempt) {
    NSString *bid=[@"com.apple.WebKit." stringByAppendingString:name];
    @try {
        Class ls=NSClassFromString(@"LSApplicationExtensionRecord");
        NSError *e=nil;
        id current=[[ls alloc] initWithBundleIdentifier:bid error:&e];
        report(bid,attempt?@"before":@"after",e);
        if(current || !attempt || e.code!=-10814 || ![e.domain isEqual:NSOSStatusErrorDomain]){
            report(bid,current?@"found":@"missing",e); return;
        }
        NSString *path=[NSString stringWithFormat:@"/System/Cryptexes/OS/System/Library/ExtensionKit/Extensions/%@Extension.appex",name];
        NSURL *url=[NSURL fileURLWithPath:path isDirectory:YES];
        e=nil;
        id byURL=[[ls alloc] initWithURL:url error:&e];
        if(![[byURL bundleIdentifier] isEqual:bid]){report(bid,@"url-failed",e);return;}
        e=nil;
        id b=[NSClassFromString(@"MIBundle") bundleForURL:url error:&e];
        if(![b isKindOfClass:NSClassFromString(@"MIExtensionKitBundle")]){
            report(bid,b?NSStringFromClass([b class]):@"bundle-failed",e);
            e=nil;
            b=[[NSClassFromString(@"MIExtensionKitBundle") alloc] initWithBundleURL:url error:&e];
            if(![b isKindOfClass:NSClassFromString(@"MIExtensionKitBundle")]){report(bid,@"direct-failed",e);return;}
        }
        report(bid,NSStringFromClass([b class]),nil);
        id g=[[NSClassFromString(@"MIInstalledInfoGatherer") alloc] initWithAppExtensionBundle:b inBundleIdentifier:nil dataContainers:@[]];
        e=nil;
        report(bid,g?@"gatherer":@"no-gatherer",nil);
        id r=[g bundleRecordWithError:&e];
        report(bid,r?NSStringFromClass([r class]):@"nil-record",e);
        if(![r isKindOfClass:NSClassFromString(@"ICLAppExtensionRecord")] ||
           ![[r bundleIdentifier] isEqual:bid] ||
           ![[[r bundleURL] URLByResolvingSymlinksInPath].path isEqual:url.URLByResolvingSymlinksInPath.path] ||
           ![r legacyRecordDictionary].count){report(bid,@"record-failed",e);return;}
        id ws=[NSClassFromString(@"LSApplicationWorkspace") defaultWorkspace];
        SEL sel=@selector(registerBuiltinStandaloneExtension:personaUniqueStrings:operationUUID:requestContext:saveObserver:registrationError:);
        if(![ws respondsToSelector:sel]){report(bid,@"unsupported",nil);return;}
        report(bid,@"submitting",nil);
        e=nil;
        BOOL ok=[ws registerBuiltinStandaloneExtension:r personaUniqueStrings:nil operationUUID:[NSUUID UUID] requestContext:nil saveObserver:nil registrationError:&e];
        report(bid,ok?@"accepted":@"rejected",e);
    } @catch(NSException *ex){report(bid,[NSString stringWithFormat:@"%@ %.140s",ex.name,ex.reason.UTF8String?:""],nil);}
}
int main(void) {
    @autoreleasepool {
        events=[NSMutableArray array];
        alarm(110);
        sleep(51);
        dlopen("/System/Library/Frameworks/CoreServices.framework/CoreServices",RTLD_NOW);
        dlopen("/System/Library/PrivateFrameworks/InstalledContentLibrary.framework/InstalledContentLibrary",RTLD_NOW);
        for(int pass=0;pass<2;pass++){
            if(pass)sleep(5);
            for(NSString *s in @[@"Networking",@"WebContent",@"GPU"])check(s,pass==0);
        }
        sleep(9);
        int fd=open("/dev/console",O_WRONLY|O_NOCTTY|O_NONBLOCK|O_CLOEXEC);
        if(fd>=0){
            for(NSString *s in events){
                NSString *line=[@"replay " stringByAppendingString:s];
                write(fd,line.UTF8String,strlen(line.UTF8String));
            }
            close(fd);
        }
    }
    return 0;
}
