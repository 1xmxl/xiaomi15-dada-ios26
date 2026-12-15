#import <UIKit/UIKit.h>
#import <WebKit/WebKit.h>
#include <fcntl.h>
#include <stdio.h>
#include <unistd.h>

@interface AquariumController : UIViewController <WKNavigationDelegate>
@end

@implementation AquariumController {
    WKWebView *_webView;
}

- (void)loadView
{
    WKWebViewConfiguration *configuration = [WKWebViewConfiguration new];
    configuration.websiteDataStore = WKWebsiteDataStore.nonPersistentDataStore;
    _webView = [[WKWebView alloc] initWithFrame:CGRectZero configuration:configuration];
    _webView.navigationDelegate = self;
    self.view = _webView;
}

- (void)loadFish:(unsigned)count
{
    NSString *address = [NSString stringWithFormat:@"http://127.0.0.1:8080/aquarium/aquarium.html?numFish=%u", count];
    printf("AQUARIUM_VIEW_REQUEST fish=%u\n", count);
    [_webView loadRequest:[NSURLRequest requestWithURL:[NSURL URLWithString:address]]];
}

- (void)viewDidLoad
{
    [super viewDidLoad];
    [self loadFish:100];
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 45 * NSEC_PER_SEC), dispatch_get_main_queue(), ^{
        [self loadFish:500];
    });
}

- (void)webView:(WKWebView *)webView didFinishNavigation:(WKNavigation *)navigation
{
    (void)navigation;
    printf("AQUARIUM_VIEW_PAGE url=%s\n", webView.URL.absoluteString.UTF8String ?: "-");
}

- (void)webView:(WKWebView *)webView didFailProvisionalNavigation:(WKNavigation *)navigation withError:(NSError *)error
{
    (void)webView;
    (void)navigation;
    printf("AQUARIUM_VIEW_ERROR domain=%s code=%ld reason=%s\n", error.domain.UTF8String,
        (long)error.code, error.localizedDescription.UTF8String ?: "-");
}

- (void)webViewWebContentProcessDidTerminate:(WKWebView *)webView
{
    printf("AQUARIUM_VIEW_CONTENT_EXIT url=%s\n", webView.URL.absoluteString.UTF8String ?: "-");
}
@end

@interface AquariumSceneDelegate : UIResponder <UIWindowSceneDelegate>
@property (strong, nonatomic) UIWindow *window;
@end

@implementation AquariumSceneDelegate
- (void)scene:(UIScene *)scene willConnectToSession:(UISceneSession *)session options:(UISceneConnectionOptions *)options
{
    (void)session;
    (void)options;
    self.window = [[UIWindow alloc] initWithWindowScene:(UIWindowScene *)scene];
    self.window.rootViewController = [AquariumController new];
    [self.window makeKeyAndVisible];
}
@end

@interface AquariumAppDelegate : UIResponder <UIApplicationDelegate>
@end

@implementation AquariumAppDelegate
- (UISceneConfiguration *)application:(UIApplication *)app configurationForConnectingSceneSession:(UISceneSession *)session options:(UISceneConnectionOptions *)options
{
    (void)app;
    (void)options;
    UISceneConfiguration *configuration = [[UISceneConfiguration alloc] initWithName:nil sessionRole:session.role];
    configuration.delegateClass = AquariumSceneDelegate.class;
    return configuration;
}
@end

int main(int argc, char **argv)
{
    @autoreleasepool {
        int console = open("/dev/console", O_WRONLY);
        if (console >= 0) {
            dup2(console, STDOUT_FILENO);
            close(console);
        }
        setvbuf(stdout, NULL, _IOLBF, 0);
        printf("AQUARIUM_VIEW_LAUNCHED pid=%d\n", getpid());
        return UIApplicationMain(argc, argv, nil, NSStringFromClass(AquariumAppDelegate.class));
    }
}
