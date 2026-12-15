#import <UIKit/UIKit.h>
#import <QuartzCore/CAMetalLayer.h>
#import <Metal/Metal.h>
#import <os/log.h>
#include <stdlib.h>
#include <fcntl.h>
#include <stdio.h>
#include <unistd.h>
#include <time.h>

#import "scene.h"

#ifdef MESH_STRESS_TRIAL
#define MESH_ASYNC_TRIAL
#import "stress_scene.h"
enum { PHASE_COUNT = 4, MAX_IN_FLIGHT = 2 };
#ifdef MESH_SUSTAINED_TRIAL
enum { PHASE_SECONDS = 90, MAX_SAMPLES = 12000 };
#else
enum { PHASE_SECONDS = 20, MAX_SAMPLES = 4096 };
#endif
#else
enum { PHASE_SECONDS = 12, MAX_SAMPLES = 2048 };
#ifdef MESH_ASYNC_TRIAL
enum { PHASE_COUNT = 4, MAX_IN_FLIGHT = 3 };
#else
enum { PHASE_COUNT = 2 };
#endif
#endif

#ifdef MESH_THREAD_CPU_PROFILE
#ifndef MESH_STRESS_TRIAL
#error MESH_THREAD_CPU_PROFILE requires MESH_STRESS_TRIAL
#endif
enum { THREAD_SAMPLE_STRIDE = 16, MAX_THREAD_SAMPLES = (MAX_SAMPLES + THREAD_SAMPLE_STRIDE - 1) / THREAD_SAMPLE_STRIDE };
#endif

struct metrics {
    unsigned frames, missing, presented, without_timestamp, in_flight_skips;
    unsigned waits, intervals, completion_intervals;
    double previous_present, previous_completion;
    double wait_ms[MAX_SAMPLES], interval_ms[MAX_SAMPLES], completion_ms[MAX_SAMPLES];
#ifdef MESH_STRESS_TRIAL
    unsigned gpu_samples;
    unsigned cpu_samples;
    double gpu_ms[MAX_SAMPLES], drawable_ms[MAX_SAMPLES], encode_ms[MAX_SAMPLES];
#endif
#ifdef MESH_THREAD_CPU_PROFILE
    unsigned thread_samples, thread_clock_errors;
    double encode_thread_ms[MAX_THREAD_SAMPLES], encode_thread_wall_ms[MAX_THREAD_SAMPLES];
    double encode_off_cpu_ms[MAX_THREAD_SAMPLES];
    double drawable_thread_ms[MAX_THREAD_SAMPLES], drawable_thread_wall_ms[MAX_THREAD_SAMPLES];
    double drawable_off_cpu_ms[MAX_THREAD_SAMPLES];
#endif
};

static int compare_double(const void *a, const void *b)
{
    double first = *(const double *)a, second = *(const double *)b;
    return (first > second) - (first < second);
}

static double p95(double *values, unsigned count)
{
    if (!count)
        return 0;
    qsort(values, count, sizeof(*values), compare_double);
    return values[(95 * count + 99) / 100 - 1];
}

static uint64_t now_ns(void)
{
    return clock_gettime_nsec_np(CLOCK_UPTIME_RAW);
}

static unsigned drawCount(unsigned phase)
{
#if defined(MESH_STRESS_TRIAL)
    (void)phase;
    return STRESS_COLUMNS * STRESS_ROWS * STRESS_REPETITIONS;
#elif defined(MESH_ASYNC_TRIAL)
    return phase >= 2 ? 256 : 64;
#else
    return phase == 0 ? 64 : 256;
#endif
}

static BOOL asynchronous(unsigned phase)
{
#ifdef MESH_ASYNC_TRIAL
    return phase == 1 || phase == 2;
#else
    (void)phase;
    return NO;
#endif
}

@interface MeshDrawableView : UIView
@end

@implementation MeshDrawableView
+ (Class)layerClass
{
    return [CAMetalLayer class];
}
@end

@interface MeshController : UIViewController
@end

@implementation MeshController {
    CADisplayLink *_link;
    id<MTLCommandQueue> _queue;
    id<MTLRenderPipelineState> _pipeline;
    id<MTLDepthStencilState> _depthState;
    id<MTLBuffer> _vertices, _index;
    id<MTLTexture> _depth, _patterns[3];
    MTLRenderPassDescriptor *_pass;
    struct metrics _metrics[PHASE_COUNT];
    uint64_t _start;
#ifdef MESH_ASYNC_TRIAL
    unsigned _inFlight;
#endif
#ifdef MESH_STRESS_TRIAL
    id<MTLBuffer> _stressVertices[STRESS_MODELS], _stressIndices[STRESS_MODELS];
    id<MTLTexture> _stressDepth[MAX_IN_FLIGHT];
    NSUInteger _stressWidth, _stressHeight;
    unsigned _phasePrinted, _depthBusy;
    uint64_t _phaseStartedUs[PHASE_COUNT], _finishedUs;
#ifdef MESH_HEAVY_TRIAL
    id<MTLRenderPipelineState> _blendPipeline;
    id<MTLDepthStencilState> _blendDepth;
    id<MTLBuffer> _fullscreen;
#endif
#endif
}

- (void)loadView
{
    self.view = [MeshDrawableView new];
}

- (BOOL)prefersStatusBarHidden
{
    return YES;
}

- (void)viewDidAppear:(BOOL)animated
{
    [super viewDidAppear:animated];
    if (_link || _start)
        return;

    id<MTLDevice> device = MTLCreateSystemDefaultDevice();
    if (![device.name containsString:@"Adreno"]) {
        os_log_error(OS_LOG_DEFAULT, "MESH_PRESENT_FAIL device=%{public}@", device.name);
        return;
    }

    NSURL *url = [NSBundle.mainBundle URLForResource:@"mesh" withExtension:@"metallib"];
    NSData *bytes = url ? [NSData dataWithContentsOfURL:url] : nil;
    if (!bytes.length) {
        os_log_error(OS_LOG_DEFAULT, "MESH_PRESENT_FAIL shader resource");
        return;
    }
    dispatch_data_t data = dispatch_data_create(bytes.bytes, bytes.length, NULL, DISPATCH_DATA_DESTRUCTOR_DEFAULT);
    NSError *error = nil;
    id<MTLLibrary> library = [device newLibraryWithData:data error:&error];
    _pipeline = library ? make_pipeline(device, library, &error, NO) : nil;
    if (!_pipeline) {
        os_log_error(OS_LOG_DEFAULT, "MESH_PRESENT_FAIL pipeline=%{public}@", error);
        return;
    }

#ifndef MESH_STRESS_TRIAL
    struct vertex mesh[2][CUBES][VERTICES];
    make_mesh(mesh);
    _vertices = [device newBufferWithBytes:mesh length:sizeof(mesh) options:MTLResourceStorageModeShared];
    _index = [device newBufferWithBytes:indices length:sizeof(indices) options:MTLResourceStorageModeShared];
    _depth = make_texture(device, MTLPixelFormatDepth32Float, WIDTH, HEIGHT, MTLTextureUsageRenderTarget);
#endif
    _patterns[0] = make_pattern(device, NO, 0);
    _patterns[1] = make_pattern(device, NO, 1);
    _patterns[2] = make_pattern(device, YES, 0);
    MTLDepthStencilDescriptor *descriptor = [MTLDepthStencilDescriptor new];
#ifdef MESH_STRESS_TRIAL
    CGSize pixels = self.view.window.windowScene.screen.nativeBounds.size;
    _stressWidth = (NSUInteger)pixels.width;
    _stressHeight = (NSUInteger)pixels.height;
    if (!_stressWidth || !_stressHeight || _stressWidth > 3000 || _stressHeight > 3000) {
        printf("MESH_PRESENT_FAIL unsupported screen dimensions %.0fx%.0f\n", pixels.width, pixels.height);
        return;
    }
    double aspect = (_stressWidth / (double)STRESS_COLUMNS) / (_stressHeight / (double)STRESS_ROWS);
    unsigned triangles = 0;
    for (unsigned i = 0; i < STRESS_MODELS; i++) {
        const struct stress_geometry *geometry = &stressGeometry[i];
        _stressVertices[i] = make_stress_vertices(device, geometry, aspect);
        _stressIndices[i] = [device newBufferWithBytes:geometry->indices length:geometry->index_count * sizeof(uint16_t)
                                             options:MTLResourceStorageModeShared];
        if (!_stressVertices[i] || !_stressIndices[i]) {
            printf("MESH_PRESENT_FAIL geometry allocation model=%u\n", i);
            return;
        }
        triangles += (unsigned)(geometry->index_count / 3);
    }
    for (unsigned i = 0; i < MAX_IN_FLIGHT; i++) {
        _stressDepth[i] = make_texture(device, MTLPixelFormatDepth32Float, _stressWidth, _stressHeight, MTLTextureUsageRenderTarget);
        if (!_stressDepth[i]) {
            printf("MESH_PRESENT_FAIL depth allocation slot=%u\n", i);
            return;
        }
    }
    // The three meshes appear once per row. Equal depth keeps repeat draws active.
    printf("MESH_STRESS_SCENE size=%lux%lu draws=%u triangles=%u\n", (unsigned long)_stressWidth,
        (unsigned long)_stressHeight, drawCount(0), triangles * STRESS_ROWS * STRESS_REPETITIONS);
    descriptor.depthCompareFunction = MTLCompareFunctionLessEqual;
#else
    descriptor.depthCompareFunction = MTLCompareFunctionLess;
#endif
#ifdef MESH_HEAVY_TRIAL
    _blendPipeline = make_pipeline(device, library, &error, YES);
    _fullscreen = [device newBufferWithBytes:stress_fullscreen length:sizeof(stress_fullscreen)
                                     options:MTLResourceStorageModeShared];
    MTLDepthStencilDescriptor *blendDepth = [MTLDepthStencilDescriptor new];
    blendDepth.depthCompareFunction = MTLCompareFunctionAlways;
    blendDepth.depthWriteEnabled = NO;
    _blendDepth = [device newDepthStencilStateWithDescriptor:blendDepth];
    if (!_blendPipeline || !_fullscreen || !_blendDepth) {
        printf("MESH_PRESENT_FAIL blend resources\n");
        os_log_error(OS_LOG_DEFAULT, "MESH_PRESENT_FAIL blend pipeline=%{public}@", error);
        return;
    }
    printf("MESH_STRESS_BLEND passes=%u\n", STRESS_BLEND_PASSES);
#endif
    descriptor.depthWriteEnabled = YES;
    _depthState = [device newDepthStencilStateWithDescriptor:descriptor];
    _queue = [device newCommandQueue];
    if (!_patterns[0] || !_patterns[1] || !_patterns[2] || !_depthState || !_queue
#ifndef MESH_STRESS_TRIAL
        || !_vertices || !_index || !_depth
#endif
    ) {
        os_log_error(OS_LOG_DEFAULT, "MESH_PRESENT_FAIL render resources");
        return;
    }

    CAMetalLayer *layer = (CAMetalLayer *)self.view.layer;
    layer.device = device;
    layer.pixelFormat = MTLPixelFormatBGRA8Unorm;
#ifdef MESH_STRESS_TRIAL
    layer.drawableSize = CGSizeMake(_stressWidth, _stressHeight);
#else
    layer.drawableSize = CGSizeMake(WIDTH, HEIGHT);
#endif
    layer.framebufferOnly = YES;
    _pass = [MTLRenderPassDescriptor renderPassDescriptor];
    _pass.colorAttachments[0].loadAction = MTLLoadActionClear;
    _pass.colorAttachments[0].storeAction = MTLStoreActionStore;
#ifndef MESH_STRESS_TRIAL
    _pass.depthAttachment.texture = _depth;
#endif
    _pass.depthAttachment.loadAction = MTLLoadActionClear;
    _pass.depthAttachment.storeAction = MTLStoreActionDontCare;
    _pass.depthAttachment.clearDepth = 1;

    CGSize drawableSize = layer.drawableSize;
    os_log(OS_LOG_DEFAULT, "MESH_PRESENT_BEGIN device=%{public}@ size=%.0fx%.0f", device.name, drawableSize.width, drawableSize.height);
    printf("MESH_PRESENT_BEGIN size=%.0fx%.0f\n", drawableSize.width, drawableSize.height);
    _start = now_ns();
    _link = [CADisplayLink displayLinkWithTarget:self selector:@selector(draw:)];
    _link.preferredFrameRateRange = CAFrameRateRangeMake(60, 120, 120);
    [_link addToRunLoop:NSRunLoop.mainRunLoop forMode:NSRunLoopCommonModes];
}

- (void)recordPresent:(double)shown phase:(unsigned)phase
{
    struct metrics *m = &_metrics[phase];
    if (shown <= 0) {
        m->without_timestamp++;
        return;
    }
    m->presented++;
    if (shown > m->previous_present && m->previous_present > 0 && m->intervals < MAX_SAMPLES)
        m->interval_ms[m->intervals++] = (shown - m->previous_present) * 1000;
    if (shown > m->previous_present)
        m->previous_present = shown;
}

- (void)report
{
#ifdef MESH_STRESS_TRIAL
    // Repeat the exact boundary markers with the results so a live log
    // snapshot is not needed at every phase transition.
    for (unsigned phase = 0; phase < PHASE_COUNT; phase++) {
        if (_phaseStartedUs[phase]) {
            printf("MESH_STRESS_PHASE phase=%u mode=%s at_us=%llu\n", phase + 1,
                asynchronous(phase) ? "async" : "sync", (unsigned long long)_phaseStartedUs[phase]);
        }
    }
    printf("MESH_STRESS_END at_us=%llu\n", (unsigned long long)_finishedUs);
#endif
    for (unsigned phase = 0; phase < PHASE_COUNT; phase++) {
        struct metrics *m = &_metrics[phase];
        double wait_p95 = p95(m->wait_ms, m->waits);
        double completion_p95 = p95(m->completion_ms, m->completion_intervals);
        double display_p95 = p95(m->interval_ms, m->intervals);
        const char *mode = asynchronous(phase) ? "async" : "sync";
        printf("MESH_PRESENT_RESULT draws=%u mode=%s completed=%u missing=%u in_flight_skips=%u presented=%u callback_no_timestamp=%u wait_p95_ms=%.3f completion_p95_ms=%.3f completion_intervals=%u display_p95_ms=%.3f display_intervals=%u\n",
            drawCount(phase), mode, m->frames, m->missing, m->in_flight_skips, m->presented, m->without_timestamp,
            wait_p95, completion_p95, m->completion_intervals, display_p95, m->intervals);
        os_log(OS_LOG_DEFAULT, "MESH_PRESENT_RESULT draws=%u mode=%{public}s completed=%u missing=%u in_flight_skips=%u presented=%u callback_no_timestamp=%u wait_p95_ms=%.3f completion_p95_ms=%.3f completion_intervals=%u display_p95_ms=%.3f display_intervals=%u",
            drawCount(phase), mode, m->frames, m->missing, m->in_flight_skips, m->presented, m->without_timestamp,
            wait_p95, completion_p95, m->completion_intervals, display_p95, m->intervals);
#ifdef MESH_STRESS_TRIAL
        printf("MESH_STRESS_GPU phase=%u mode=%s completed=%u gpu_p95_ms=%.3f gpu_samples=%u\n",
            phase + 1, mode, m->frames, p95(m->gpu_ms, m->gpu_samples), m->gpu_samples);
        printf("MESH_STRESS_CPU phase=%u drawable_p95_ms=%.3f encode_p95_ms=%.3f samples=%u\n",
            phase + 1, p95(m->drawable_ms, m->cpu_samples), p95(m->encode_ms, m->cpu_samples), m->cpu_samples);
#endif
#ifdef MESH_THREAD_CPU_PROFILE
        printf("MESH_THREAD_CPU phase=%u samples=%u errors=%u wall_p95_ms=%.3f cpu_p95_ms=%.3f off_cpu_p95_ms=%.3f\n",
            phase + 1, m->thread_samples, m->thread_clock_errors,
            p95(m->encode_thread_wall_ms, m->thread_samples), p95(m->encode_thread_ms, m->thread_samples),
            p95(m->encode_off_cpu_ms, m->thread_samples));
        printf("MESH_DRAWABLE_CPU phase=%u samples=%u wall_p95_ms=%.3f cpu_p95_ms=%.3f off_cpu_p95_ms=%.3f\n",
            phase + 1, m->thread_samples, p95(m->drawable_thread_wall_ms, m->thread_samples),
            p95(m->drawable_thread_ms, m->thread_samples),
            p95(m->drawable_off_cpu_ms, m->thread_samples));
#endif
    }
}

- (void)recordCompletion:(id<MTLCommandBuffer>)command phase:(unsigned)phase began:(uint64_t)began at:(uint64_t)completed
{
    if (command.status != MTLCommandBufferStatusCompleted || command.error) {
        [_link invalidate];
        _link = nil;
        printf("MESH_PRESENT_FAIL command status=%lu\n", (unsigned long)command.status);
        os_log_error(OS_LOG_DEFAULT, "MESH_PRESENT_FAIL command=%{public}@", command.error);
        return;
    }
    struct metrics *m = &_metrics[phase];
    m->frames++;
    if (m->waits < MAX_SAMPLES)
        m->wait_ms[m->waits++] = (completed - began) / 1000000.0;
#ifdef MESH_STRESS_TRIAL
    double gpu_start = command.GPUStartTime, gpu_end = command.GPUEndTime;
    if (gpu_start > 0 && gpu_end > gpu_start && m->gpu_samples < MAX_SAMPLES)
        m->gpu_ms[m->gpu_samples++] = (gpu_end - gpu_start) * 1000;
#endif
    double completion_ms = completed / 1000000.0;
    if (completion_ms > m->previous_completion && m->previous_completion > 0 && m->completion_intervals < MAX_SAMPLES)
        m->completion_ms[m->completion_intervals++] = completion_ms - m->previous_completion;
    if (completion_ms > m->previous_completion)
        m->previous_completion = completion_ms;
}

- (void)draw:(CADisplayLink *)link
{
    @autoreleasepool {
        double elapsed = (now_ns() - _start) / 1000000000.0;
        if (elapsed >= PHASE_SECONDS * PHASE_COUNT) {
            [link invalidate];
            _link = nil;
#ifdef MESH_STRESS_TRIAL
            _finishedUs = now_ns() / 1000;
            printf("MESH_STRESS_END at_us=%llu\n", (unsigned long long)_finishedUs);
#endif
            dispatch_after(dispatch_time(DISPATCH_TIME_NOW, NSEC_PER_SEC), dispatch_get_main_queue(), ^{
                [self report];
            });
            return;
        }

        unsigned phase = (unsigned)(elapsed / PHASE_SECONDS);
        struct metrics *m = &_metrics[phase];
#ifdef MESH_STRESS_TRIAL
        if (_phasePrinted != phase + 1) {
            if (_inFlight)
                return;
            _phasePrinted = phase + 1;
            _phaseStartedUs[phase] = now_ns() / 1000;
            printf("MESH_STRESS_PHASE phase=%u mode=%s at_us=%llu\n", _phasePrinted,
                asynchronous(phase) ? "async" : "sync", (unsigned long long)_phaseStartedUs[phase]);
        }
#endif
#ifdef MESH_ASYNC_TRIAL
        if (_inFlight >= MAX_IN_FLIGHT || (_inFlight && !asynchronous(phase))) {
            m->in_flight_skips++;
            return;
        }
#endif
        CAMetalLayer *layer = (CAMetalLayer *)self.view.layer;
#ifdef MESH_THREAD_CPU_PROFILE
        BOOL sampleThread = m->cpu_samples < MAX_SAMPLES && m->cpu_samples % THREAD_SAMPLE_STRIDE == 0;
        uint64_t drawableThreadStart = sampleThread ? clock_gettime_nsec_np(CLOCK_THREAD_CPUTIME_ID) : 0;
#endif
#ifdef MESH_STRESS_TRIAL
        uint64_t wanted = now_ns();
#endif
        id<CAMetalDrawable> drawable = [layer nextDrawable];
        if (!drawable) {
            m->missing++;
            if (m->missing == 1)
                os_log_error(OS_LOG_DEFAULT, "MESH_PRESENT_FAIL drawable unavailable");
            return;
        }

#ifdef MESH_STRESS_TRIAL
        uint64_t gotDrawable = now_ns();
#ifdef MESH_THREAD_CPU_PROFILE
        uint64_t drawableThreadEnd = sampleThread ? clock_gettime_nsec_np(CLOCK_THREAD_CPUTIME_ID) : 0;
#endif
        if (drawable.texture.width != _stressWidth || drawable.texture.height != _stressHeight) {
            printf("MESH_PRESENT_FAIL unexpected drawable size=%lux%lu\n",
                (unsigned long)drawable.texture.width, (unsigned long)drawable.texture.height);
            [link invalidate];
            _link = nil;
            return;
        }
        unsigned depthSlot = (_depthBusy & 1u) != 0;
        _pass.depthAttachment.texture = _stressDepth[depthSlot];
#endif
#ifdef MESH_THREAD_CPU_PROFILE
        uint64_t threadStart = 0, profileStart = 0;
        if (sampleThread) {
            threadStart = clock_gettime_nsec_np(CLOCK_THREAD_CPUTIME_ID);
            profileStart = now_ns();
        }
#endif
        _pass.colorAttachments[0].texture = drawable.texture;
        BOOL alternate = (unsigned)elapsed % 2 != 0;
        _pass.colorAttachments[0].clearColor = alternate ? MTLClearColorMake(0.1, 0.02, 0.16, 1)
                                                         : MTLClearColorMake(0.02, 0.09, 0.15, 1);
        id<MTLCommandBuffer> command = [_queue commandBuffer];
        id<MTLRenderCommandEncoder> encoder = [command renderCommandEncoderWithDescriptor:_pass];
        if (!encoder) {
            [link invalidate];
            _link = nil;
            _pass.colorAttachments[0].texture = nil;
            os_log_error(OS_LOG_DEFAULT, "MESH_PRESENT_FAIL encoder");
            return;
        }

#ifdef MESH_STRESS_TRIAL
        double phaseElapsed = elapsed - phase * PHASE_SECONDS;
        unsigned pose = (unsigned)(phaseElapsed * 120) % STRESS_POSES;
        encode_stress_scene(encoder, _pipeline, _depthState, _stressVertices, _stressIndices, _patterns,
            _stressWidth, _stressHeight, pose);
#ifdef MESH_HEAVY_TRIAL
        encode_stress_blend(encoder, _blendPipeline, _blendDepth, _fullscreen, _patterns,
            _stressWidth, _stressHeight, alternate);
#endif
#else
        encode_mesh(encoder, _pipeline, _depthState, _vertices, _index,
            _patterns[alternate], _patterns[2], drawCount(phase) == 256 ? CUBES : 4, 8);
#endif
        [encoder endEncoding];
        _pass.colorAttachments[0].texture = nil;
        __weak MeshController *weakSelf = self;
        if ([drawable respondsToSelector:@selector(addPresentedHandler:)]) {
            [drawable addPresentedHandler:^(id<MTLDrawable> ready) {
                double shown = ready.presentedTime;
                dispatch_async(dispatch_get_main_queue(), ^{
                    [weakSelf recordPresent:shown phase:phase];
                });
            }];
        }

        [command presentDrawable:drawable];
        uint64_t began = now_ns();
#ifdef MESH_THREAD_CPU_PROFILE
        if (sampleThread) {
            uint64_t threadEnd = clock_gettime_nsec_np(CLOCK_THREAD_CPUTIME_ID);
            if (drawableThreadStart && drawableThreadEnd >= drawableThreadStart && threadStart && threadEnd >= threadStart) {
                unsigned sample = m->thread_samples++;
                double wall = (began - profileStart) / 1000000.0, cpu = (threadEnd - threadStart) / 1000000.0;
                m->encode_thread_wall_ms[sample] = wall;
                m->encode_thread_ms[sample] = cpu;
                m->encode_off_cpu_ms[sample] = wall > cpu ? wall - cpu : 0;
                double drawableWall = (gotDrawable - wanted) / 1000000.0;
                double drawableCpu = (drawableThreadEnd - drawableThreadStart) / 1000000.0;
                m->drawable_thread_wall_ms[sample] = drawableWall;
                m->drawable_thread_ms[sample] = drawableCpu;
                m->drawable_off_cpu_ms[sample] = drawableWall > drawableCpu ? drawableWall - drawableCpu : 0;
            } else {
                m->thread_clock_errors++;
            }
        }
#endif
#ifdef MESH_STRESS_TRIAL
        if (m->cpu_samples < MAX_SAMPLES) {
            unsigned sample = m->cpu_samples++;
            m->drawable_ms[sample] = (gotDrawable - wanted) / 1000000.0;
            m->encode_ms[sample] = (began - gotDrawable) / 1000000.0;
        }
#endif
#ifdef MESH_ASYNC_TRIAL
        if (asynchronous(phase)) {
            _inFlight++;
#ifdef MESH_STRESS_TRIAL
            _depthBusy |= 1u << depthSlot;
#endif
            [command addCompletedHandler:^(id<MTLCommandBuffer> finished) {
                uint64_t completed = now_ns();
                dispatch_async(dispatch_get_main_queue(), ^{
                    MeshController *controller = weakSelf;
                    if (controller) {
                        controller->_inFlight--;
#ifdef MESH_STRESS_TRIAL
                        controller->_depthBusy &= ~(1u << depthSlot);
#endif
                        [controller recordCompletion:finished phase:phase began:began at:completed];
                    }
                });
            }];
            [command commit];
            return;
        }
#endif
        [command commit];
        [command waitUntilCompleted];
        [self recordCompletion:command phase:phase began:began at:now_ns()];
    }
}
@end

@interface MeshSceneDelegate : UIResponder <UIWindowSceneDelegate>
@property (strong, nonatomic) UIWindow *window;
@end

@implementation MeshSceneDelegate
- (void)scene:(UIScene *)scene willConnectToSession:(UISceneSession *)session options:(UISceneConnectionOptions *)options
{
    self.window = [[UIWindow alloc] initWithWindowScene:(UIWindowScene *)scene];
    self.window.rootViewController = [MeshController new];
    [self.window makeKeyAndVisible];
}
@end

@interface MeshAppDelegate : UIResponder <UIApplicationDelegate>
@end

@implementation MeshAppDelegate
- (UISceneConfiguration *)application:(UIApplication *)app configurationForConnectingSceneSession:(UISceneSession *)session options:(UISceneConnectionOptions *)options
{
    UISceneConfiguration *configuration = [[UISceneConfiguration alloc] initWithName:nil sessionRole:session.role];
    configuration.delegateClass = [MeshSceneDelegate class];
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
        printf("MESH_PRESENT_LAUNCHED pid=%d\n", getpid());
        os_log(OS_LOG_DEFAULT, "MESH_PRESENT_LAUNCHED");
        return UIApplicationMain(argc, argv, nil, NSStringFromClass([MeshAppDelegate class]));
    }
}
