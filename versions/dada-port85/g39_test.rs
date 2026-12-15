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
