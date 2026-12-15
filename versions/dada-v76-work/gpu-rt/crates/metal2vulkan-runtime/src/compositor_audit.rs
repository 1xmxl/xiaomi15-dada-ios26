//! Optional pass accounting for desktop compositor experiments.
use std::fs::{File, OpenOptions};
use std::io::Write;
use std::sync::{Mutex, OnceLock};

use ash::vk;

use crate::pass::Pass;

const DIRECTORY: &str = "/private/var/tmp/dada-compositor-audit";
const HEADER: &str = "DADA_COMPOSITOR_PASS_AUDIT_V1";
const INTERRUPTION_HEADER: &str = "DADA_COMPOSITOR_INTERRUPTS_V1";

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum CompositorMode {
    #[default]
    Off,
    Specialized,
    PreparePlain,
    Audit,
    SpecializedAudit,
    SpecializedSysmem,
    PreferGmem,
    PreferGmemAudit,
    LocalFeedback,
    LocalFeedbackAudit,
    PredictFeedback,
    PredictFeedbackAudit,
}

impl CompositorMode {
    pub(crate) fn specialized(self) -> bool {
        matches!(self, Self::Specialized | Self::PreparePlain | Self::SpecializedAudit | Self::SpecializedSysmem | Self::PreferGmem | Self::PreferGmemAudit)
    }

    pub(crate) fn predicts_feedback(self) -> bool {
        matches!(self, Self::PredictFeedback | Self::PredictFeedbackAudit)
    }
}

#[cfg(any(target_os = "ios", test))]
fn parse(args: &[u8]) -> CompositorMode {
    let mut modes = args.split(|byte| byte.is_ascii_whitespace())
        .filter_map(|arg| arg.strip_prefix(b"dada_compositor="));
    let first = modes.next();
    if modes.next().is_some() {
        return CompositorMode::Off;
    }
    match first {
        Some(b"1") => CompositorMode::Specialized,
        Some(b"2") => CompositorMode::PreparePlain,
        Some(b"3") => CompositorMode::Audit,
        Some(b"4") => CompositorMode::SpecializedAudit,
        Some(b"5") => CompositorMode::SpecializedSysmem,
        Some(b"6") => CompositorMode::PreferGmem,
        Some(b"7") => CompositorMode::PreferGmemAudit,
        Some(b"8") => CompositorMode::LocalFeedback,
        Some(b"9") => CompositorMode::LocalFeedbackAudit,
        Some(b"10") => CompositorMode::PredictFeedback,
        Some(b"11") => CompositorMode::PredictFeedbackAudit,
        _ => CompositorMode::Off,
    }
}

pub fn compositor_mode() -> CompositorMode {
    static MODE: OnceLock<CompositorMode> = OnceLock::new();
    *MODE.get_or_init(|| {
        #[cfg(all(test, not(target_os = "ios")))]
        if let Some(args) = std::env::var_os("DADA_COMPOSITOR_TEST_BOOTARGS") {
            return parse(args.as_encoded_bytes());
        }
        #[cfg(target_os = "ios")]
        {
            use std::ffi::CStr;
            // SAFETY: Darwin supplies a process-lifetime executable name and copies boot
            // arguments into the array of the specified size.
            unsafe {
                let name = libc::getprogname();
                if !name.is_null() && CStr::from_ptr(name).to_bytes() == b"backboardd" {
                    let mut args = [0u8; 1024];
                    let mut size = args.len();
                    let status = libc::sysctlbyname(c"kern.bootargs".as_ptr(), args.as_mut_ptr().cast(), &mut size,
                        std::ptr::null_mut(), 0);
                    if let (0, Some(slice)) = (status, args.get(..size)) {
                        let end = slice.iter().position(|&byte| byte == 0).unwrap_or(slice.len());
                        return parse(&slice[..end]);
                    }
                }
            }
        }
        CompositorMode::Off
    })
}

#[derive(Default)]
struct Counts {
    passes: u64,
    resumes: u64,
    full_size: u64,
    load_samples: u64,
    clear_samples: u64,
    store_samples: u64,
    resolve_pixels: u64,
    draws_plain: u64,
    draws_other: u64,
    interrupts: [[u64; 2]; InterruptReason::COUNT],
    local_barriers: u64,
    early_feedback: u64,
    feedback_first_read: [u64; 7],
}

#[derive(Clone, Copy)]
#[repr(usize)]
pub(crate) enum InterruptReason {
    Visibility,
    Ordering,
    FeedbackMove,
    ShadowCopy,
    IndirectCount,
    ManagedCopy,
    Aliasing,
}

impl InterruptReason {
    const COUNT: usize = Self::Aliasing as usize + 1;
}

pub(crate) fn interrupt(reason: InterruptReason, before_first_draw: bool) {
    if enabled() {
        crate::device::lock(counters()).interrupts[reason as usize][usize::from(before_first_draw)] += 1;
    }
}

pub(crate) fn local_barrier() {
    if enabled() {
        crate::device::lock(counters()).local_barriers += 1;
    }
}

pub(crate) fn preselected_feedback() {
    if enabled() {
        crate::device::lock(counters()).early_feedback += 1;
    }
}

#[derive(Clone, Copy)]
pub(crate) enum FeedbackFirstRead {
    DifferentPixel,
    Draw,
    Shape,
    Colors,
    Heap,
    Image,
    Learned,
}

pub(crate) fn feedback_first_read(reason: FeedbackFirstRead) {
    if compositor_mode() == CompositorMode::PredictFeedbackAudit {
        crate::device::lock(counters()).feedback_first_read[reason as usize] += 1;
    }
}

fn enabled() -> bool {
    cfg!(target_os = "ios")
        && matches!(compositor_mode(), CompositorMode::Audit | CompositorMode::SpecializedAudit
            | CompositorMode::PreferGmemAudit | CompositorMode::LocalFeedbackAudit
            | CompositorMode::PredictFeedbackAudit)
}

fn counters() -> &'static Mutex<Counts> {
    static COUNTERS: OnceLock<Mutex<Counts>> = OnceLock::new();
    COUNTERS.get_or_init(Mutex::default)
}

fn output() -> Option<File> {
    // Each RAM boot has fresh /private/var. A new process uses its own file.
    std::fs::create_dir_all(DIRECTORY).ok()?;
    let path = format!("{DIRECTORY}/passes-{}.tsv", std::process::id());
    let mut options = OpenOptions::new();
    options.create_new(true).write(true);
    #[cfg(unix)]
    {
        use std::os::unix::fs::OpenOptionsExt;
        options.mode(0o600);
    }
    options.open(path).ok()
}

#[cfg(target_os = "ios")]
fn driver_modes() -> Option<[u64; 8]> {
    type RenderModes = unsafe extern "C" fn(*mut u64);
    static READ: OnceLock<Option<RenderModes>> = OnceLock::new();
    let read = READ.get_or_init(|| {
        // SAFETY: the pinned bundle driver exports this C function. Keep the handle alive.
        unsafe {
            let handle = libc::dlopen(
                c"/redwood/lib/RedwoodMetal.bundle/libvulkan_freedreno.dylib".as_ptr(),
                libc::RTLD_NOW | libc::RTLD_NOLOAD,
            );
            if handle.is_null() {
                return None;
            }
            let symbol = libc::dlsym(handle, c"tu_render_mode_stats".as_ptr());
            if symbol.is_null() {
                libc::dlclose(handle);
                return None;
            }
            Some(std::mem::transmute::<*mut libc::c_void, RenderModes>(symbol))
        }
    });
    let mut modes = [0; 8];
    // SAFETY: the driver writes eight cumulative counters into the supplied array.
    unsafe { (*read)?(modes.as_mut_ptr()) };
    Some(modes)
}

#[cfg(not(target_os = "ios"))]
fn driver_modes() -> Option<[u64; 8]> {
    None
}

pub(crate) fn pass(pass: &Pass, resumed: bool) {
    if !enabled() {
        return;
    }
    let mut stats = crate::device::lock(counters());
    stats.passes += 1;
    stats.resumes += u64::from(resumed);
    let [width, height] = pass.reach;
    let pixels = u64::from(width) * u64::from(height) * u64::from(pass.layers);
    let samples = pixels * u64::from(pass.samples.as_raw());
    stats.full_size += u64::from(width.min(height) >= 1206 && width.max(height) >= 2622);
    // Count colour attachments only. Depth and stencil can share the same storage.
    for target in pass.colors.iter().flatten() {
        let info = target.info(resumed);
        if info.load_op == vk::AttachmentLoadOp::LOAD {
            stats.load_samples += samples;
        } else if info.load_op == vk::AttachmentLoadOp::CLEAR {
            stats.clear_samples += samples;
        }
        if info.store_op == vk::AttachmentStoreOp::STORE {
            stats.store_samples += samples;
        }
        if !info.resolve_mode.is_empty() {
            stats.resolve_pixels += pixels;
        }
    }
    if stats.passes.is_multiple_of(128) && stats.passes <= 128 * 4096 {
        static OUTPUT: OnceLock<Mutex<Option<File>>> = OnceLock::new();
        let mut file = crate::device::lock(OUTPUT.get_or_init(|| Mutex::new(output())));
        if let Some(file) = file.as_mut() {
            let mode = driver_modes();
            let at_ns = crate::times::host_time();
            let [gmem, gmem_kpx, auto_sysmem, auto_sysmem_kpx, other_sysmem, other_sysmem_kpx, unpadded_gmem, _] =
                mode.unwrap_or_default();
            let _ = writeln!(file,
                "{HEADER} pid={} at_ns={} passes={} resumes={} full_size={} load_samples={} \
                 clear_samples={} store_samples={} resolve_pixels={} draws_plain={} draws_other={} \
                 route_valid={} gmem={} gmem_kpx={} auto_sysmem={} auto_sysmem_kpx={} \
                 other_sysmem={} other_sysmem_kpx={} unpadded_gmem={}",
                std::process::id(), at_ns, stats.passes, stats.resumes,
                stats.full_size, stats.load_samples, stats.clear_samples, stats.store_samples,
                stats.resolve_pixels, stats.draws_plain, stats.draws_other, u32::from(mode.is_some()),
                gmem, gmem_kpx, auto_sysmem, auto_sysmem_kpx, other_sysmem, other_sysmem_kpx, unpadded_gmem);
            let [[v, v0], [o, o0], [f, f0], [s, s0], [i, i0], [m, m0], [a, a0]] = stats.interrupts;
            let _ = writeln!(file, "{INTERRUPTION_HEADER} at_ns={at_ns} \
                visibility={v}/{v0} ordering={o}/{o0} feedback_move={f}/{f0} shadow_copy={s}/{s0} \
                indirect_count={i}/{i0} managed_copy={m}/{m0} aliasing={a}/{a0} local={} early_feedback={}",
                stats.local_barriers, stats.early_feedback);
            if compositor_mode() == CompositorMode::PredictFeedbackAudit {
                let [different_pixel, unsafe_draw, shape, colors, heap, image, learned] =
                    stats.feedback_first_read;
                let _ = writeln!(file, "DADA_FEEDBACK_ELIGIBILITY_V1 at_ns={at_ns} \
                    different_pixel={different_pixel} unsafe_draw={unsafe_draw} shape={shape} \
                    colors={colors} heap={heap} image={image} learned={learned}");
            }
        }
    }
}

pub(crate) fn draw(ordinary: bool) {
    if !enabled() {
        return;
    }
    let mut stats = crate::device::lock(counters());
    stats.draws_plain += u64::from(ordinary);
    stats.draws_other += u64::from(!ordinary);
}
