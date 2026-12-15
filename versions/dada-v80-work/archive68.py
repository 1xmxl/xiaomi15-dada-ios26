#!/usr/bin/env python3
"""Patch and rebuild Turnip v68 incrementally from mesa-v67 on the Linux build VM."""

from pathlib import Path
import shutil
import subprocess

ROOT = Path("/mnt/ios26-build/mesa-v67")
SRC = ROOT / "src"
ORIG = ROOT / "v67-orig"
IOS_BUILD = ROOT / "ios"

FILES = [
    "src/vulkan/runtime/vk_sync_timeline.c",
    "src/freedreno/vulkan/tu_knl_darwin.cc",
    "src/freedreno/vulkan/tu_knl_darwin_redwood.h",
]


def replace_once(text: str, old: str, new: str, label: str) -> str:
    n = text.count(old)
    if n != 1:
        raise RuntimeError(f"Expected 1 match for {label}, found {n}")
    return text.replace(old, new, 1)


def backup_and_load(rel: str) -> tuple[Path, str]:
    dst = SRC / rel
    bak = ORIG / rel
    if not bak.exists():
        bak.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(dst, bak)
    return dst, bak.read_text()


def patch_vk_sync_timeline(text: str) -> str:
    # 1. Add shared wake state for WAIT_ANY across multiple timeline semaphores.
    old_inc = '#include "vk_log.h"\n'
    new_inc = (
        '#include "vk_log.h"\n'
        '#include "util/u_atomic.h"\n'
        '\n'
        '/* v68: shared wakeup notifier so VK_SYNC_WAIT_ANY across timeline semaphores\n'
        ' * (e.g. RedwoodMetal completion thread [progress, wake]) never busy-spins.\n'
        ' */\n'
        'static once_flag g_tl_any_once = ONCE_FLAG_INIT;\n'
        'static mtx_t g_tl_any_mtx;\n'
        'static struct u_cnd_monotonic g_tl_any_cond;\n'
        'static uint32_t g_tl_any_seq;\n'
        'static int32_t g_tl_any_waiters;\n'
        '\n'
        'static void\n'
        'vk_sync_timeline_any_init_once(void)\n'
        '{\n'
        '   mtx_init(&g_tl_any_mtx, mtx_plain);\n'
        '   u_cnd_monotonic_init(&g_tl_any_cond);\n'
        '}\n'
        '\n'
        'static inline void\n'
        'vk_sync_timeline_any_notify(void)\n'
        '{\n'
        '   p_atomic_inc(&g_tl_any_seq);\n'
        '   if (p_atomic_read(&g_tl_any_waiters) > 0) {\n'
        '      call_once(&g_tl_any_once, vk_sync_timeline_any_init_once);\n'
        '      mtx_lock(&g_tl_any_mtx);\n'
        '      u_cnd_monotonic_broadcast(&g_tl_any_cond);\n'
        '      mtx_unlock(&g_tl_any_mtx);\n'
        '   }\n'
        '}\n'
    )
    text = replace_once(text, old_inc, new_inc, "vk_sync_timeline any_notify helpers")

    # 2. Notify on point_install (new GPU submission on a timeline).
    old_inst = (
        '   int ret = u_cnd_monotonic_broadcast(&state->cond);\n'
        '\n'
        '   mtx_unlock(&state->mutex);\n'
    )
    new_inst = (
        '   int ret = u_cnd_monotonic_broadcast(&state->cond);\n'
        '\n'
        '   mtx_unlock(&state->mutex);\n'
        '   vk_sync_timeline_any_notify();\n'
    )
    text = replace_once(text, old_inst, new_inst, "vk_sync_timeline_point_install notify")

    # 3. Notify on CPU timeline signal (e.g. done.wake).
    old_sig = (
        '   mtx_lock(&state->mutex);\n'
        '   VkResult result = vk_sync_timeline_signal_locked(device, state, value);\n'
        '   mtx_unlock(&state->mutex);\n'
    )
    new_sig = (
        '   mtx_lock(&state->mutex);\n'
        '   VkResult result = vk_sync_timeline_signal_locked(device, state, value);\n'
        '   mtx_unlock(&state->mutex);\n'
        '   if (result == VK_SUCCESS)\n'
        '      vk_sync_timeline_any_notify();\n'
    )
    text = replace_once(text, old_sig, new_sig, "vk_sync_timeline_signal notify")

    # 4. Implement vk_sync_timeline_wait_many and wire it into vk_sync_timeline_get_type.
    old_type = (
        '   return result;\n'
        '}\n'
        '\n'
        'struct vk_sync_timeline_type\n'
        'vk_sync_timeline_get_type(const struct vk_sync_type *point_sync_type)\n'
        '{\n'
        '   return (struct vk_sync_timeline_type) {\n'
        '      .sync = {\n'
        '         .size = sizeof(struct vk_sync_timeline),\n'
        '         .features = VK_SYNC_FEATURE_TIMELINE |\n'
        '                     VK_SYNC_FEATURE_GPU_WAIT |\n'
        '                     VK_SYNC_FEATURE_CPU_WAIT |\n'
        '                     VK_SYNC_FEATURE_CPU_SIGNAL |\n'
        '                     VK_SYNC_FEATURE_WAIT_ANY |\n'
        '                     VK_SYNC_FEATURE_WAIT_PENDING,\n'
        '         .init = vk_sync_timeline_init,\n'
        '         .finish = vk_sync_timeline_finish,\n'
        '         .signal = vk_sync_timeline_signal,\n'
        '         .get_value = vk_sync_timeline_get_value,\n'
        '         .wait = vk_sync_timeline_wait,\n'
        '      },\n'
    )
    new_type = (
        '   return result;\n'
        '}\n'
        '\n'
        'static VkResult\n'
        'vk_sync_timeline_wait_many(struct vk_device *device,\n'
        '                           uint32_t wait_count,\n'
        '                           const struct vk_sync_wait *waits,\n'
        '                           enum vk_sync_wait_flags wait_flags,\n'
        '                           uint64_t abs_timeout_ns)\n'
        '{\n'
        '   if (wait_count == 0)\n'
        '      return VK_SUCCESS;\n'
        '\n'
        '   if (!(wait_flags & VK_SYNC_WAIT_ANY)) {\n'
        '      for (uint32_t i = 0; i < wait_count; i++) {\n'
        '         VkResult r = vk_sync_timeline_wait(device, waits[i].sync,\n'
        '                                            waits[i].wait_value,\n'
        '                                            wait_flags, abs_timeout_ns);\n'
        '         if (r != VK_SUCCESS)\n'
        '            return r;\n'
        '      }\n'
        '      return VK_SUCCESS;\n'
        '   }\n'
        '\n'
        '   call_once(&g_tl_any_once, vk_sync_timeline_any_init_once);\n'
        '   uint32_t iter = 0;\n'
        '\n'
        '   for (;;) {\n'
        '      uint32_t seq = p_atomic_read(&g_tl_any_seq);\n'
        '      struct vk_sync_timeline_state *cand_state = NULL;\n'
        '      struct vk_sync_timeline_point *cand_point = NULL;\n'
        '      uint64_t cand_value = 0;\n'
        '\n'
        '      for (uint32_t i = 0; i < wait_count; i++) {\n'
        '         uint64_t wait_value = waits[i].wait_value;\n'
        '         if (wait_value == 0) {\n'
        '            if (cand_point) {\n'
        '               mtx_lock(&cand_state->mutex);\n'
        '               vk_sync_timeline_unref_point_locked(device, cand_state, cand_point);\n'
        '               mtx_unlock(&cand_state->mutex);\n'
        '            }\n'
        '            return VK_SUCCESS;\n'
        '         }\n'
        '         struct vk_sync_timeline_state *state = to_vk_sync_timeline_state(waits[i].sync);\n'
        '         mtx_lock(&state->mutex);\n'
        '         if (state->highest_pending >= wait_value) {\n'
        '            if (wait_flags & VK_SYNC_WAIT_PENDING) {\n'
        '               mtx_unlock(&state->mutex);\n'
        '               if (cand_point) {\n'
        '                  mtx_lock(&cand_state->mutex);\n'
        '                  vk_sync_timeline_unref_point_locked(device, cand_state, cand_point);\n'
        '                  mtx_unlock(&cand_state->mutex);\n'
        '               }\n'
        '               return VK_SUCCESS;\n'
        '            }\n'
        '            VkResult gc = vk_sync_timeline_gc_locked(device, state, false);\n'
        '            if (gc != VK_SUCCESS) {\n'
        '               mtx_unlock(&state->mutex);\n'
        '               if (cand_point) {\n'
        '                  mtx_lock(&cand_state->mutex);\n'
        '                  vk_sync_timeline_unref_point_locked(device, cand_state, cand_point);\n'
        '                  mtx_unlock(&cand_state->mutex);\n'
        '               }\n'
        '               return gc;\n'
        '            }\n'
        '            if (state->highest_past >= wait_value) {\n'
        '               mtx_unlock(&state->mutex);\n'
        '               if (cand_point) {\n'
        '                  mtx_lock(&cand_state->mutex);\n'
        '                  vk_sync_timeline_unref_point_locked(device, cand_state, cand_point);\n'
        '                  mtx_unlock(&cand_state->mutex);\n'
        '               }\n'
        '               return VK_SUCCESS;\n'
        '            }\n'
        '            if (!cand_point && !list_is_empty(&state->pending_points)) {\n'
        '               struct vk_sync_timeline_point *pt = vk_sync_timeline_first_point(state);\n'
        '               vk_sync_timeline_ref_point_locked(pt);\n'
        '               cand_state = state;\n'
        '               cand_point = pt;\n'
        '               cand_value = wait_value;\n'
        '            }\n'
        '         }\n'
        '         mtx_unlock(&state->mutex);\n'
        '      }\n'
        '\n'
        '      uint64_t now = os_time_get_nano();\n'
        '      if (now >= abs_timeout_ns) {\n'
        '         if (cand_point) {\n'
        '            mtx_lock(&cand_state->mutex);\n'
        '            vk_sync_timeline_unref_point_locked(device, cand_state, cand_point);\n'
        '            mtx_unlock(&cand_state->mutex);\n'
        '         }\n'
        '         return VK_TIMEOUT;\n'
        '      }\n'
        '\n'
        '      if (cand_point) {\n'
        '         /* Wait on the pending GPU point with IRQ-backed kernel wait in bounded slices so\n'
        '          * GPU completions wake in ~3-5 us at 0% CPU while CPU-signaled timelines (done.wake)\n'
        '          * are still re-checked promptly.\n'
        '          */\n'
        '         uint64_t slice_ns = (iter == 0) ? 500000ull : 2000000ull;\n'
        '         uint64_t rem_ns = abs_timeout_ns - now;\n'
        '         uint64_t wait_until = now + (rem_ns < slice_ns ? rem_ns : slice_ns);\n'
        '         VkResult r = vk_sync_wait(device, &cand_point->sync, 0,\n'
        '                                   VK_SYNC_WAIT_COMPLETE, wait_until);\n'
        '         mtx_lock(&cand_state->mutex);\n'
        '         bool reached = false;\n'
        '         if (r == VK_SUCCESS) {\n'
        '            vk_sync_timeline_unref_point_locked(device, cand_state, cand_point);\n'
        '            r = vk_sync_timeline_gc_locked(device, cand_state, false);\n'
        '            reached = (r == VK_SUCCESS && cand_state->highest_past >= cand_value);\n'
        '         } else {\n'
        '            vk_sync_timeline_unref_point_locked(device, cand_state, cand_point);\n'
        '         }\n'
        '         mtx_unlock(&cand_state->mutex);\n'
        '         if (reached)\n'
        '            return VK_SUCCESS;\n'
        '         if (r != VK_SUCCESS && r != VK_TIMEOUT)\n'
        '            return r;\n'
        '         iter++;\n'
        '         continue;\n'
        '      }\n'
        '\n'
        '      /* No pending GPU point yet: sleep cleanly until any timeline signals or submits. */\n'
        '      uint64_t rem_ns = abs_timeout_ns - now;\n'
        '      uint64_t sleep_until = now + (rem_ns < 5000000ull ? rem_ns : 5000000ull);\n'
        '      struct timespec ts;\n'
        '      timespec_from_nsec(&ts, sleep_until);\n'
        '      p_atomic_inc(&g_tl_any_waiters);\n'
        '      mtx_lock(&g_tl_any_mtx);\n'
        '      if (p_atomic_read(&g_tl_any_seq) == seq) {\n'
        '         u_cnd_monotonic_timedwait(&g_tl_any_cond, &g_tl_any_mtx, &ts);\n'
        '      }\n'
        '      mtx_unlock(&g_tl_any_mtx);\n'
        '      p_atomic_dec(&g_tl_any_waiters);\n'
        '      iter++;\n'
        '   }\n'
        '}\n'
        '\n'
        'struct vk_sync_timeline_type\n'
        'vk_sync_timeline_get_type(const struct vk_sync_type *point_sync_type)\n'
        '{\n'
        '   return (struct vk_sync_timeline_type) {\n'
        '      .sync = {\n'
        '         .size = sizeof(struct vk_sync_timeline),\n'
        '         .features = VK_SYNC_FEATURE_TIMELINE |\n'
        '                     VK_SYNC_FEATURE_GPU_WAIT |\n'
        '                     VK_SYNC_FEATURE_CPU_WAIT |\n'
        '                     VK_SYNC_FEATURE_CPU_SIGNAL |\n'
        '                     VK_SYNC_FEATURE_WAIT_ANY |\n'
        '                     VK_SYNC_FEATURE_WAIT_PENDING,\n'
        '         .init = vk_sync_timeline_init,\n'
        '         .finish = vk_sync_timeline_finish,\n'
        '         .signal = vk_sync_timeline_signal,\n'
        '         .get_value = vk_sync_timeline_get_value,\n'
        '         .wait = vk_sync_timeline_wait,\n'
        '         .wait_many = vk_sync_timeline_wait_many,\n'
        '      },\n'
    )
    return replace_once(text, old_type, new_type, "vk_sync_timeline_wait_many")


def patch_tu_knl_darwin(text: str) -> str:
    # 1. Improve vk_darwin_sync_wait_many for WAIT_ANY: avoid usleep(200) when waiting on a GPU fence.
    old_wait = (
        '   if (wait_flags & VK_SYNC_WAIT_ANY) {\n'
        '      /* Poll every sync in turn until one is done or the deadline passes. */\n'
        '      for (;;) {\n'
        '         for (uint32_t i = 0; i < wait_count; i++) {\n'
        '            struct vk_darwin_sync *s = container_of(waits[i].sync, struct vk_darwin_sync, vk);\n'
        '            /* A pending fence was already checked by darwin_sync_wait. Repeating\n'
        '             * that kernel poll only adds work and can hide an actual device error. */\n'
        '            VkResult result = darwin_sync_wait(device, s, 0);\n'
        '            if (result != VK_TIMEOUT)\n'
        '               return result;\n'
        '         }\n'
        '         if (abs_timeout_ns != UINT64_MAX && os_time_get_nano() >= abs_timeout_ns)\n'
        '            return VK_TIMEOUT;\n'
        '         usleep(200);\n'
        '      }\n'
        '   }\n'
    )
    new_wait = (
        '   if (wait_flags & VK_SYNC_WAIT_ANY) {\n'
        '      if (wait_count == 1) {\n'
        '         struct vk_darwin_sync *s = container_of(waits[0].sync, struct vk_darwin_sync, vk);\n'
        '         return darwin_sync_wait(device, s, abs_timeout_ns);\n'
        '      }\n'
        '      for (;;) {\n'
        '         struct vk_darwin_sync *fence_cand = NULL;\n'
        '         for (uint32_t i = 0; i < wait_count; i++) {\n'
        '            struct vk_darwin_sync *s = container_of(waits[i].sync, struct vk_darwin_sync, vk);\n'
        '            VkResult result = darwin_sync_wait(device, s, 0);\n'
        '            if (result != VK_TIMEOUT)\n'
        '               return result;\n'
        '            if (!fence_cand && s->state == DARWIN_SYNC_FENCE)\n'
        '               fence_cand = s;\n'
        '         }\n'
        '         uint64_t now = os_time_get_nano();\n'
        '         if (abs_timeout_ns != UINT64_MAX && now >= abs_timeout_ns)\n'
        '            return VK_TIMEOUT;\n'
        '         if (fence_cand) {\n'
        '            uint64_t slice = 500000ull;\n'
        '            uint64_t until = (abs_timeout_ns != UINT64_MAX && abs_timeout_ns - now < slice)\n'
        '               ? abs_timeout_ns : (now + slice);\n'
        '            VkResult r = dw_wait_fence_locked_free(device, fence_cand->fence, until);\n'
        '            if (r != VK_TIMEOUT)\n'
        '               return r;\n'
        '         } else {\n'
        '            usleep(200);\n'
        '         }\n'
        '      }\n'
        '   }\n'
    )
    text = replace_once(text, old_wait, new_wait, "vk_darwin_sync_wait_many IRQ-backed slice")

    # 2. In darwin_queue_submit: same-process single FIFO ring executes strictly in order,
    # so waiting on an already-submitted DARWIN_SYNC_FENCE on the CPU only stalls GPU pipelining.
    old_sub = (
        '   /* The kernel client has one ring and no GPU-side waits: wait on the CPU before submitting. */\n'
        '   for (uint32_t i = 0; i < wait_count; i++) {\n'
        '      struct vk_darwin_sync *s = container_of(waits[i].sync, struct vk_darwin_sync, vk);\n'
        '      VkResult result = darwin_sync_wait(dev, s, UINT64_MAX);\n'
        '      if (result != VK_SUCCESS)\n'
        '         return vk_device_set_lost(&dev->vk, "wait before submit failed");\n'
        '   }\n'
    )
    new_sub = (
        '   /* v68: this process uses one strictly-FIFO hardware ring. An already-submitted\n'
        '    * DARWIN_SYNC_FENCE is ordered ahead of this submission by the hardware ring itself;\n'
        '    * only unsignaled (wait-before-signal) syncs need a CPU wait before submit.\n'
        '    */\n'
        '   for (uint32_t i = 0; i < wait_count; i++) {\n'
        '      struct vk_darwin_sync *s = container_of(waits[i].sync, struct vk_darwin_sync, vk);\n'
        '      if (s->state == DARWIN_SYNC_FENCE)\n'
        '         continue;\n'
        '      VkResult result = darwin_sync_wait(dev, s, UINT64_MAX);\n'
        '      if (result != VK_SUCCESS)\n'
        '         return vk_device_set_lost(&dev->vk, "wait before submit failed");\n'
        '   }\n'
    )
    return replace_once(text, old_sub, new_sub, "darwin_queue_submit FIFO ring skip CPU wait")


def patch_tu_knl_darwin_redwood(text: str) -> str:
    # Advertise NativeAdrenoDeviceCachedCoherent when kernel param 0x7f reports coherent copy-back GEM.
    old_flags = '      d->flags = 0;                         /* the kernel places buffers */\n'
    new_flags = (
        '      d->flags = rw_param(0x7f, 0) ? NativeAdrenoDeviceCachedCoherent : 0; /* v68: expose coherent cached GEM */\n'
    )
    return replace_once(text, old_flags, new_flags, "tu_knl_darwin_redwood NativeAdrenoDeviceCachedCoherent")


def main() -> None:
    p1, t1 = backup_and_load(FILES[0])
    p1.write_text(patch_vk_sync_timeline(t1))

    p2, t2 = backup_and_load(FILES[1])
    p2.write_text(patch_tu_knl_darwin(t2))

    p3, t3 = backup_and_load(FILES[2])
    p3.write_text(patch_tu_knl_darwin_redwood(t3))

    subprocess.run(
        ["/home/BUILD_USER/.local/bin/ninja", "-C", str(IOS_BUILD), "src/freedreno/vulkan/libvulkan_freedreno.dylib"],
        check=True,
    )
    subprocess.run(["python3", str(ROOT / "relink-turnip.py")], cwd=IOS_BUILD, check=True)
    out = ROOT / "libvulkan_freedreno.dylib"
    dst = Path("/mnt/ios26-build/dada-v68/libvulkan_freedreno.unsigned")
    shutil.copy2(out, dst)
    print(f"BUILT {dst} ({dst.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
