// SPDX-License-Identifier: MIT
//! Consumer-owned sampler indices accompany public upstream pipeline handles.
use metal2vulkan::pipeline::{
    ComputePipelineDescriptor, NumberedSampler, RenderPipelineDescriptor,
};
use metal2vulkan_runtime as rt;

fn sampler_ids(
    device: &rt::Device,
    samplers: &[NumberedSampler],
    held: &mut Vec<crate::ownership::Reservation>,
    refused: &mut Option<String>,
) -> Result<Vec<u32>, rt::Error> {
    let mut ids = Vec::with_capacity(samplers.len());
    for sampler in samplers {
        match sampler {
            NumberedSampler::Read | NumberedSampler::Write => ids.push(0),
            NumberedSampler::Constexpr(_) => {
                match crate::ownership::reserve(device, rt::IndexClass::Sampler).ok() {
                    Some(index) => {
                        ids.push(index.index());
                        held.push(index);
                    }
                    None => {
                        *refused = Some("pipeline sampler index space exhausted".into());
                        break;
                    }
                }
            }
            _ => {
                *refused = Some("unknown upstream pipeline sampler kind".into());
                break;
            }
        }
    }
    if refused.is_some() {
        return Err(rt::Error::Refused(rt::Refusal::SamplerIds {
            numbered: samplers.len(),
            given: ids.len(),
        }));
    }
    Ok(ids)
}
pub fn compute(
    device: &rt::Device,
    descriptor: &ComputePipelineDescriptor,
) -> Result<ComputePipelineState, String> {
    crate::archive::Registry::for_device(device)?.prepare_compute(device, descriptor);
    let mut held = Vec::new();
    let mut refused = None;
    let raw = device
        .new_compute_pipeline_state(descriptor, |samplers| {
            sampler_ids(device, samplers, &mut held, &mut refused)
        })
        .map_err(|e| refused.unwrap_or_else(|| format!("compute pipeline: {e:?}")))?;
    raw.finish_pipeline()
        .map_err(|e| format!("compute pipeline finish: {e:?}"))?;
    let reported_execution_width = compute_reported_execution_width(device, &raw, raw.max_total_threads_per_threadgroup());
    Ok(ComputePipelineState {
        reported_execution_width,
        raw,
        ownership: crate::ownership::Ownership::new(held.iter().map(|r| r.owner()).collect()),
    })
}
pub fn render(
    device: &rt::Device,
    descriptor: &RenderPipelineDescriptor,
) -> Result<RenderPipelineState, String> {
    crate::archive::Registry::for_device(device)?.prepare_render(device, descriptor);
    let mut held = Vec::new();
    let mut refused = None;
    let raw = device
        .new_render_pipeline_state(descriptor, |samplers| {
            sampler_ids(device, samplers, &mut held, &mut refused)
        })
        .map_err(|e| refused.unwrap_or_else(|| format!("render pipeline: {e:?}")))?;
    raw.finish_pipeline()
        .map_err(|e| format!("render pipeline finish: {e:?}"))?;
    Ok(RenderPipelineState {
        raw,
        ownership: crate::ownership::Ownership::new(held.iter().map(|r| r.owner()).collect()),
    })
}

#[derive(Clone)]
pub struct ComputePipelineState {
    raw: rt::ComputePipelineState,
    reported_execution_width: u32,
    pub(crate) ownership: std::sync::Arc<crate::ownership::Ownership>,
}
impl std::ops::Deref for ComputePipelineState {
    type Target = rt::ComputePipelineState;
    fn deref(&self) -> &Self::Target {
        &self.raw
    }
}
#[derive(Clone)]
pub struct RenderPipelineState {
    raw: rt::RenderPipelineState,
    pub(crate) ownership: std::sync::Arc<crate::ownership::Ownership>,
}
impl std::ops::Deref for RenderPipelineState {
    type Target = rt::RenderPipelineState;
    fn deref(&self) -> &Self::Target {
        &self.raw
    }
}

fn parse_native_tew(val: Option<&str>) -> bool {
    let Some(s) = val.map(str::trim).filter(|s| !s.is_empty()) else {
        return true;
    };
    !matches!(s.to_ascii_lowercase().as_str(), "0" | "false" | "off" | "no")
}

fn native_tew_enabled() -> bool {
    static ENABLED: std::sync::OnceLock<bool> = std::sync::OnceLock::new();
    *ENABLED.get_or_init(|| {
        let env_val = std::env::var("NATIVE_METAL_NATIVE_TEW").ok();
        parse_native_tew(env_val.as_deref())
    })
}

/// On 64-lane wave GPUs (e.g. Adreno 830, `min_subgroup_size == 64`), reporting Apple's 32-wide
/// `threadExecutionWidth` causes Metal compute apps and auto-tuners to dispatch half-empty 32-thread
/// workgroups on partition-observing kernels (`threadgroup_barrier`), wasting 50% of SP ALU lanes.
/// When a kernel does not observe its SIMD/quad group (`!observes_simd`), has no static threadgroup
/// arrays (ruling out implicit 32-wide lockstep scratch assumptions), has no `reqd_work_group_size`,
/// and `reported_max_threads >= hw_min_subgroup`, report the true hardware wave width (`64`).
fn select_reported_execution_width(
    base_tew: u32,
    hw_min_subgroup: u32,
    reported_max_threads: u32,
    required: [u32; 3],
    static_tg_bytes: u32,
    observes_simd: bool,
    enabled: bool,
) -> u32 {
    if !enabled
        || hw_min_subgroup <= base_tew
        || !hw_min_subgroup.is_power_of_two()
        || observes_simd
        || static_tg_bytes > 0
        || required != [0, 0, 0]
        || reported_max_threads < hw_min_subgroup
    {
        return base_tew;
    }
    hw_min_subgroup
}

fn compute_reported_execution_width(
    device: &rt::Device,
    raw: &rt::ComputePipelineState,
    reported_max_threads: u32,
) -> u32 {
    let base_tew = raw.thread_execution_width();
    let hw_min = device.translator().profile().subgroups().kernel.sizes.min;
    select_reported_execution_width(
        base_tew,
        hw_min,
        reported_max_threads,
        raw.required_threads_per_threadgroup(),
        raw.static_threadgroup_memory_length(),
        raw.observes_simd(),
        native_tew_enabled(),
    )
}

impl ComputePipelineState {pub fn reported_execution_width(&self)->u32{self.reported_execution_width}}
#[cfg(test)] mod g39_tests {use super::*;
    #[test]
    fn native_tew_policy_covers_all_cases() {
        assert!(parse_native_tew(None));
        assert!(parse_native_tew(Some("1")));
        assert!(parse_native_tew(Some("true")));
        assert!(!parse_native_tew(Some("0")));
        assert!(!parse_native_tew(Some("false")));
        assert!(!parse_native_tew(Some("off")));

        // Adreno 830 happy path: 64-lane wave, no SIMD observation, no static TG, max >= 64
        assert_eq!(select_reported_execution_width(32, 64, 256, [0, 0, 0], 0, false, true), 64);
        assert_eq!(select_reported_execution_width(32, 64, 1024, [0, 0, 0], 0, false, true), 64);
        // Env kill-switch forces 32
        assert_eq!(select_reported_execution_width(32, 64, 256, [0, 0, 0], 0, false, false), 32);
        // Non-64-wide GPU (Lavapipe=8, Apple/NV=32) stays 32
        assert_eq!(select_reported_execution_width(32, 8, 1024, [0, 0, 0], 0, false, true), 32);
        assert_eq!(select_reported_execution_width(32, 32, 1024, [0, 0, 0], 0, false, true), 32);
        // SIMD-observing kernel MUST stay 32
        assert_eq!(select_reported_execution_width(32, 64, 256, [0, 0, 0], 0, true, true), 32);
        // Static threadgroup memory MUST stay 32
        assert_eq!(select_reported_execution_width(32, 64, 256, [0, 0, 0], 128, false, true), 32);
        // Explicit reqd_work_group_size MUST stay 32
        assert_eq!(select_reported_execution_width(32, 64, 256, [32, 1, 1], 0, false, true), 32);
        // max_threads < 64 MUST stay 32
        assert_eq!(select_reported_execution_width(32, 64, 32, [0, 0, 0], 0, false, true), 32);
 }
}
