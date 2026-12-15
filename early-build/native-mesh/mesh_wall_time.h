/* Wall-clock accounting shared by the Metal and Vulkan mesh probes. */
#ifndef MESH_WALL_TIME_H
#define MESH_WALL_TIME_H

#include <inttypes.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <time.h>

enum mesh_profile {
    MESH_PROFILE_NONE,
    MESH_PROFILE_TIMESTAMPS,
    MESH_PROFILE_NO_TIMESTAMPS,
};

struct mesh_wall_time {
    uint64_t render_ns, query_ns, readback_ns, verify_ns;
    unsigned checks;
};

struct mesh_frame_time {
    uint64_t encode_ns, commit_ns, wait_ns;
    uint64_t gpu_ns, gpu_host_ns;
    uint64_t sampled_encode_ns, thread_cpu_ns;
    unsigned gpu_samples, cpu_samples;
};

static inline uint64_t mesh_thread_ns(void)
{
#if defined(__APPLE__) || defined(__ANDROID__)
    struct timespec now;
    if (clock_gettime(CLOCK_THREAD_CPUTIME_ID, &now) == 0)
        return (uint64_t)now.tv_sec * UINT64_C(1000000000) + (uint64_t)now.tv_nsec;
#endif
    return 0;
}

static inline void record_mesh_frame(struct mesh_frame_time *window,
    uint64_t begin, uint64_t encoded, uint64_t submitted, uint64_t done,
    double gpu_us, uint64_t cpu_start, uint64_t cpu_end)
{
    const uint64_t encode = encoded - begin;
    window->encode_ns += encode;
    window->commit_ns += submitted - encoded;
    window->wait_ns += done - submitted;
    if (gpu_us > 0 && gpu_us < 1.0e9) {
        window->gpu_ns += (uint64_t)(gpu_us * 1000 + 0.5);
        window->gpu_host_ns += done - encoded;
        ++window->gpu_samples;
    }
    if (cpu_start && cpu_end >= cpu_start) {
        window->sampled_encode_ns += encode;
        window->thread_cpu_ns += cpu_end - cpu_start;
        ++window->cpu_samples;
    }
}

static inline void report_mesh_frame_time(const struct mesh_frame_time *time, unsigned draws,
    unsigned window, unsigned frames)
{
    printf("MESH_FRAME_DETAIL draws=%u window=%u frames=%u encode_ns=%" PRIu64
        " commit_ns=%" PRIu64 " wait_ns=%" PRIu64 " gpu_samples=%u gpu_ns=%" PRIu64
        " gpu_host_ns=%" PRIu64 " cpu_samples=%u sampled_encode_ns=%" PRIu64
        " thread_cpu_ns=%" PRIu64 "\n", draws, window, frames, time->encode_ns,
        time->commit_ns, time->wait_ns, time->gpu_samples, time->gpu_ns, time->gpu_host_ns,
        time->cpu_samples, time->sampled_encode_ns, time->thread_cpu_ns);
}

static inline void report_mesh_pixels(const uint32_t *pixels, unsigned width, unsigned height,
    unsigned draws)
{
    unsigned counts[4] = {0};
    uint64_t hash = UINT64_C(14695981039346656037);
    for (size_t index = 0; index < (size_t)width * height; ++index) {
        const uint32_t pixel = pixels[index];
        switch (pixel) {
        case 0xff000000: ++counts[0]; break;
        case 0xff1858b0: ++counts[1]; break;
        case 0xffb0d830: ++counts[2]; break;
        default: ++counts[3]; break;
        }
        hash = (hash ^ pixel) * UINT64_C(1099511628211);
    }
    printf("MESH_FRAME_PIXELS draws=%u width=%u height=%u black=%u dark=%u bright=%u other=%u hash=%016"
        PRIx64 "\n", draws, width, height, counts[0], counts[1], counts[2], counts[3], hash);
}

static inline void report_mesh_wall_time(const struct mesh_wall_time *wall, unsigned draws,
    unsigned window, unsigned frames, uint64_t elapsed_ns, bool timestamps)
{
    uint64_t accounted = wall->render_ns + wall->query_ns + wall->readback_ns + wall->verify_ns;
    printf("MESH_WALL draws=%u window=%u frames=%u timestamps=%u checks=%u "
        "elapsed_ns=%" PRIu64 " render_ns=%" PRIu64 " query_ns=%" PRIu64 " readback_ns=%" PRIu64
        " verify_ns=%" PRIu64 " other_ns=%" PRIu64 " accounted=%u\n",
        draws, window, frames, (unsigned)timestamps, wall->checks, elapsed_ns,
        wall->render_ns, wall->query_ns, wall->readback_ns, wall->verify_ns,
        accounted <= elapsed_ns ? elapsed_ns - accounted : 0, (unsigned)(accounted <= elapsed_ns));
}

#endif
