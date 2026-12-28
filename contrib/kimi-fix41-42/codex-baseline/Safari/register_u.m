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
@end

static void report(NSString *bid,NSString *step,NSError *e) {
    int fd=open("/dev/console",O_WRONLY|O_NOCTTY|O_NONBLOCK|O_CLOEXEC);
    if(fd<0)return;
    NSString *s=[NSString stringWithFormat:@"DADA_WK_U %@ %@ %@ %ld\n",bid,step,e.domain?:@"-", (long)e.code];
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
static void scan(void) {
 @try {
    dlopen("/System/Library/PrivateFrameworks/InstalledContentLibrary.framework/InstalledContentLibrary",RTLD_NOW);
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
