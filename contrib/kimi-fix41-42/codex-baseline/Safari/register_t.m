#import <Foundation/Foundation.h>
#include <dlfcn.h>
#include <unistd.h>
#include <fcntl.h>

@interface NSObject (Dada23G90)
- (id)initWithBundleIdentifier:(NSString *)bid error:(NSError **)e;
- (id)initWithURL:(NSURL *)url error:(NSError **)e;
- (NSString *)bundleIdentifier;
@end

static void report(NSString *bid,NSString *step,NSError *e) {
    int fd=open("/dev/console",O_WRONLY|O_NOCTTY|O_NONBLOCK|O_CLOEXEC);
    if(fd<0)return;
    NSString *s=[NSString stringWithFormat:@"DADA_WK_T %@ %@ %@ %ld\n",bid,step,e.domain?:@"-", (long)e.code];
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
int main(void) {
    @autoreleasepool {
        alarm(110);
        sleep(49);
        dlopen("/System/Library/Frameworks/CoreServices.framework/CoreServices",RTLD_NOW);
        report(@"installd",access("/usr/libexec/installd",X_OK)==0?@"executable":@"unavailable",nil);
        for(int i=0;i<3;i++){
            if(i)sleep(13);
            for(NSString *s in @[@"Networking",@"WebContent",@"GPU"])check(s);
        }
    }
    return 0;
}
