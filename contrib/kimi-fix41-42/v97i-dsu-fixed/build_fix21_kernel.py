"""Build fix21 kernel (xnu-dada-v97i-cell-en3f-fix21.macho + kernel-stage-cell-en3f-fix21.xnup).

Builds directly on fix20 (keeping ALL fast cold-launch CPU scheduling + 78/72/88 C thermal cap
+ GPU 900 MHz cap + fix15 flicker-free display path + NO dadascan_zc_all3) and ports:
1. `govern_held()` sustained-peak backoff from pandora-ios/drivers/board/scmi_perf.c:563-595
   into `bsd/dev/hakios_dada_cpu.c`:
   - Cold app launches burst freely to 3.07 GHz Perf / 3.53 GHz Prime!
   - Sustained heavy load above sustained thresholds (Perf 2.40 GHz / Prime 2.65 GHz) for
     `gov_sustain_ms` (default 2000 ms; boot-arg `dadagov_sustain_ms=`) pulls the cap back
     to sustained until quiet (< 30% busy), keeping passive thermals & battery cool.
2. `necp_signid=1` + local-network negation fix from pandora-ios/kernel/patches/0008-bsd-net.patch
   into `bsd/net/necp.c` + `bsd/net/necp.h` (default ON with `necp_signid=0` opt-out, 0 cmdline bytes):
   - Fixes upstream typo `NECP_POLICY_CONDITION_LOCAL_NETWORKS` -> `NECP_KERNEL_CONDITION_LOCAL_NETWORKS`.
   - Enables Darwin 27 `CHECK_SIGNING_IDENTIFIER` (0x08) drop-triggered session retry.
3. Read-only rear-wide camera baseline probe (`dadacam_probe=1`, 03-camera):
   - Zero writes to RPMh/GCC/camcc/TLMM; logs real SM8750 pin & clock state for OVX9100 bring-up.
   - Cmdline stays 930 < 933 bytes. (Front camera stock blobs not yet staged in workspace.)
"""
from hashlib import sha256
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
OUT = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76'

sys.path.insert(0, str(HERE))
import build_fix4_kernel as f4  # noqa: E402
import build_fix5_kernel as f5  # noqa: E402
import build_fix6_kernel as f6  # noqa: E402
import build_fix8_kernel as f8  # noqa: E402
import build_fix9_kernel as f9  # noqa: E402
import build_fix11_kernel as f11  # noqa: E402
import build_fix13_kernel as f13  # noqa: E402
import build_fix15_kernel as f15  # noqa: E402
import build_fix19_kernel as f19  # noqa: E402
import build_fix20_kernel as f20  # noqa: E402

r1 = f4.r1

KERNEL_OUT = OUT / 'xnu-dada-v97i-cell-en3f-fix21.macho'
XNUP_OUT = OUT / 'kernel-stage-cell-en3f-fix21.xnup'


def patch_cpu_fix21(s):
    s = f20.patch_cpu_fix20(s)

    helper = '''/*
 * hakios (fix21, ported from pandora-ios drivers/board/scmi_perf.c:563-595):
 * Tracks ms spent above `sustain_khz` while busy (>= 30%). Once `budget_ms` is spent,
 * holds the domain cap back at `sustain_khz` until quiet drains the bucket.
 * Short cold-launch bursts still hit full 3.07 / 3.53 GHz!
 */
struct gov_burst_f21 {
\tuint32_t spent;
\tbool held;
};
static uint32_t g_gov_sustain_ms_f21 = 2000u;
static uint64_t g_stat_gov_held_f21;

static bool
govern_held_f21(struct gov_burst_f21 *b, uint32_t khz, uint32_t sustain_khz,
    uint32_t busy_permille, uint32_t dt_ms, uint32_t budget_ms)
{
\tif (budget_ms == 0u || sustain_khz == 0u) {
\t\treturn false;
\t}
\tif (dt_ms == 0u) {
\t\tdt_ms = 20u;
\t}
\tif (busy_permille < 300u) {
\t\tuint32_t drain = 2u * dt_ms;
\t\tb->spent = b->spent > drain ? b->spent - drain : 0u;
\t\tif (b->spent == 0u) {
\t\t\tb->held = false;
\t\t}
\t} else if (khz > sustain_khz) {
\t\tuint32_t next = b->spent + dt_ms;
\t\tb->spent = next < budget_ms ? next : budget_ms;
\t\tif (b->spent >= budget_ms) {
\t\t\tb->held = true;
\t\t}
\t}
\treturn b->held;
}

static inline int
dada_cpu_default_boot_profile('''

    s = r1(s, 'static inline int\ndada_cpu_default_boot_profile(', helper)

    # Declare per-domain burst buckets and optional boot-arg inside governor_thread.
    s = r1(
        s,
        '\tuint32_t main_least_busy = 1000u;',
        '\tstruct gov_burst_f21 gburst_f21[4] = { { 0u, false } };\n'
        '\tuint32_t main_least_busy = 1000u;',
    )
    s = r1(
        s,
        '\t(void)PE_parse_boot_argn("gov_ease", &g_waveb_gov_ease_mode, sizeof(g_waveb_gov_ease_mode));',
        '\t(void)PE_parse_boot_argn("gov_ease", &g_waveb_gov_ease_mode, sizeof(g_waveb_gov_ease_mode));\n'
        '\t(void)PE_parse_boot_argn("dadagov_sustain_ms", &g_gov_sustain_ms_f21, sizeof(g_gov_sustain_ms_f21));',
    )
    # Apply sustained-peak backoff right after dark cap.
    s = r1(
        s,
        '\t\t\teff_cap[d] = dada_cpu_dark_cap_lvl_w49(g_dark_cap_en != 0, eff_mode, g_cpu_profile, d,\n'
        '\t\t\t    panel_dark, eff_cap[d], dom[d].levels, dom[d].khz);',
        '\t\t\teff_cap[d] = dada_cpu_dark_cap_lvl_w49(g_dark_cap_en != 0, eff_mode, g_cpu_profile, d,\n'
        '\t\t\t    panel_dark, eff_cap[d], dom[d].levels, dom[d].khz);\n'
        '\t\t\tif (d <= 1u && !panel_dark && g_cpu_profile != 2) {\n'
        '\t\t\t\tuint32_t sus_khz = (d == 1u) ? 2649600u : 2400000u;\n'
        '\t\t\t\tif (govern_held_f21(&gburst_f21[d], dom[d].khz[level[d]], sus_khz, busy[d], window_ms, g_gov_sustain_ms_f21)) {\n'
        '\t\t\t\t\tuint32_t sus_lvl = dada_cpu_level_for_max_khz(dom[d].khz, dom[d].levels, dom[d].top_sustained, sus_khz);\n'
        '\t\t\t\t\tif (sus_lvl < eff_cap[d]) {\n'
        '\t\t\t\t\t\teff_cap[d] = sus_lvl;\n'
        '\t\t\t\t\t\t__atomic_add_fetch(&g_stat_gov_held_f21, 1ull, __ATOMIC_RELAXED);\n'
        '\t\t\t\t\t}\n'
        '\t\t\t\t}\n'
        '\t\t\t}',
    )
    return s


def patch_necp_h_fix21(s):
    s = r1(
        s,
        '#define NECP_POLICY_DROP_FLAG_SUPPRESS_ALERTS           0x02',
        '#define NECP_POLICY_DROP_FLAG_SUPPRESS_ALERTS           0x02\n'
        '/* hakios (fix21, pandora-ios 0008-bsd-net.patch): Darwin 27 signing-id retry flag. */\n'
        '#define NECP_POLICY_DROP_FLAG_CHECK_SIGNING_IDENTIFIER  0x08',
    )
    s = r1(
        s,
        '#define NECP_KERNEL_POLICY_DROP_FLAG_SUPPRESS_ALERTS            NECP_POLICY_DROP_FLAG_SUPPRESS_ALERTS',
        '#define NECP_KERNEL_POLICY_DROP_FLAG_SUPPRESS_ALERTS            NECP_POLICY_DROP_FLAG_SUPPRESS_ALERTS\n'
        '#define NECP_KERNEL_POLICY_DROP_FLAG_CHECK_SIGNING_IDENTIFIER   NECP_POLICY_DROP_FLAG_CHECK_SIGNING_IDENTIFIER',
    )
    return s


def patch_necp_c_fix21(s):
    # 1. Include pexpert.h + default necp_signid_retry=1 (opt-out via necp_signid=0).
    s = r1(
        s,
        '#include <net/trie_utility.h>',
        '#include <net/trie_utility.h>\n'
        '#include <pexpert/pexpert.h>\n\n'
        '/* hakios (fix21, pandora-ios 0008-bsd-net.patch): Darwin 27 CHECK_SIGNING_IDENTIFIER retry. */\n'
        'static uint32_t necp_signid_retry = 1;',
    )
    s = r1(
        s,
        '\tnecp_data_trace_log_handle = os_log_create("com.apple.xnu.net.necp", "necp-data-trace");\n\n\tnecp_client_init();',
        '\tnecp_data_trace_log_handle = os_log_create("com.apple.xnu.net.necp", "necp-data-trace");\n'
        '\tPE_parse_boot_argn("necp_signid", &necp_signid_retry, sizeof(necp_signid_retry));\n'
        '\tif (necp_signid_retry) {\n'
        '\t\tprintf("necp: necp_signid=1: Darwin 27 CHECK_SIGNING_IDENTIFIER session retry enabled\\n");\n'
        '\t}\n\n\tnecp_client_init();',
    )
    # 2. Fix local-network negation typo.
    s = r1(
        s,
        '\t\t\t\tmaster_condition_negated_mask |= NECP_POLICY_CONDITION_LOCAL_NETWORKS;',
        '\t\t\t\t/* Fix upstream typo (was NECP_POLICY_CONDITION_LOCAL_NETWORKS = 0x18). */\n'
        '\t\t\t\tmaster_condition_negated_mask |= NECP_KERNEL_CONDITION_LOCAL_NETWORKS;',
    )
    # 3. Preserve signing-identifier-only policy in necp_kernel_socket_policy_is_unnecessary().
    s = r1(
        s,
        '\t\tif (compared_policy->condition_mask & NECP_KERNEL_CONDITION_PID &&',
        '\t\tif (necp_signid_retry && (compared_policy->condition_mask & NECP_KERNEL_CONDITION_SIGNING_IDENTIFIER)) {\n'
        '\t\t\tif (!(compared_policy->condition_mask & NECP_KERNEL_CONDITION_APP_ID) &&\n'
        '\t\t\t    (policy->condition_mask & NECP_KERNEL_CONDITION_APP_ID)) {\n'
        '\t\t\t\tcontinue;\n'
        '\t\t\t}\n'
        '\t\t\tif (compared_policy->cond_signing_identifier == NULL ||\n'
        '\t\t\t    policy->cond_signing_identifier == NULL ||\n'
        '\t\t\t    strcmp(compared_policy->cond_signing_identifier, policy->cond_signing_identifier) != 0) {\n'
        '\t\t\t\tcontinue;\n'
        '\t\t\t}\n'
        '\t\t}\n\n'
        '\t\tif (compared_policy->condition_mask & NECP_KERNEL_CONDITION_PID &&',
    )
    # 4. Extend necp_socket_check_policy() signature + signing-id-only evaluation.
    s = r1(
        s,
        '    bool is_delegated,\n    struct socket *socket)\n{',
        '    bool is_delegated,\n    struct socket *socket,\n'
        '    bool check_signing_id_without_app_id,\n'
        '    bool *skipped_signing_id_only_policy)\n{',
    )
    s = r1(
        s,
        '\t\t// Check signing identifier only after APP ID matched\n'
        '\t\tif (kernel_policy->condition_negated_mask & NECP_KERNEL_CONDITION_SIGNING_IDENTIFIER ||\n'
        '\t\t    kernel_policy->condition_mask & NECP_KERNEL_CONDITION_SIGNING_IDENTIFIER) {\n'
        '\t\t\tu_int8_t matched = necp_boolean_state_false;\n'
        '\t\t\tconst char *signing_id __null_terminated = cs_identity_get(proc ? proc : current_proc());\n'
        '\t\t\tNECP_DATA_TRACE_LOG_CONDITION_SOCKET_STR(debug, socket, "SOCKET", kernel_policy->condition_negated_mask & NECP_KERNEL_CONDITION_SIGNING_IDENTIFIER,\n'
        '\t\t\t    "NECP_KERNEL_CONDITION_SIGNING_IDENTIFIER",\n'
        '\t\t\t    kernel_policy->cond_signing_identifier ? kernel_policy->cond_signing_identifier : "<n/a>",\n'
        '\t\t\t    signing_id ? signing_id : "<n/a>");\n'
        '\t\t\tif (signing_id != NULL) {\n'
        '\t\t\t\tif (strcmp(signing_id, kernel_policy->cond_signing_identifier) == 0) {\n'
        '\t\t\t\t\tmatched = necp_boolean_state_true;\n'
        '\t\t\t\t}\n'
        '\t\t\t}\n\n'
        '\t\t\tif (kernel_policy->condition_negated_mask & NECP_KERNEL_CONDITION_SIGNING_IDENTIFIER) {\n'
        '\t\t\t\tif (matched == necp_boolean_state_true) {\n'
        '\t\t\t\t\treturn FALSE;\n'
        '\t\t\t\t}\n'
        '\t\t\t} else {\n'
        '\t\t\t\tif (matched != necp_boolean_state_true) {\n'
        '\t\t\t\t\treturn FALSE;\n'
        '\t\t\t\t}\n'
        '\t\t\t}\n'
        '\t\t}\n'
        '\t}',
        '\t}\n\n'
        '\tif ((kernel_policy->condition_negated_mask & NECP_KERNEL_CONDITION_SIGNING_IDENTIFIER) ||\n'
        '\t    (kernel_policy->condition_mask & NECP_KERNEL_CONDITION_SIGNING_IDENTIFIER)) {\n'
        '\t\tbool has_app_id = (kernel_policy->condition_mask & NECP_KERNEL_CONDITION_APP_ID) != 0;\n'
        '\t\tif (!has_app_id && !necp_signid_retry) {\n'
        '\t\t\tgoto skip_signing_id_check;\n'
        '\t\t}\n'
        '\t\tif (!has_app_id && !check_signing_id_without_app_id) {\n'
        '\t\t\tif (skipped_signing_id_only_policy != NULL) {\n'
        '\t\t\t\t*skipped_signing_id_only_policy = true;\n'
        '\t\t\t}\n'
        '\t\t\treturn FALSE;\n'
        '\t\t}\n'
        '\t\tu_int8_t matched = necp_boolean_state_false;\n'
        '\t\tconst char *signing_id __null_terminated = cs_identity_get(proc ? proc : current_proc());\n'
        '\t\tNECP_DATA_TRACE_LOG_CONDITION_SOCKET_STR(debug, socket, "SOCKET", kernel_policy->condition_negated_mask & NECP_KERNEL_CONDITION_SIGNING_IDENTIFIER,\n'
        '\t\t    "NECP_KERNEL_CONDITION_SIGNING_IDENTIFIER",\n'
        '\t\t    kernel_policy->cond_signing_identifier ? kernel_policy->cond_signing_identifier : "<n/a>",\n'
        '\t\t    signing_id ? signing_id : "<n/a>");\n'
        '\t\tif (signing_id != NULL && kernel_policy->cond_signing_identifier != NULL) {\n'
        '\t\t\tif (strcmp(signing_id, kernel_policy->cond_signing_identifier) == 0) {\n'
        '\t\t\t\tmatched = necp_boolean_state_true;\n'
        '\t\t\t}\n'
        '\t\t}\n'
        '\t\tif (kernel_policy->condition_negated_mask & NECP_KERNEL_CONDITION_SIGNING_IDENTIFIER) {\n'
        '\t\t\tif (matched == necp_boolean_state_true) {\n'
        '\t\t\t\treturn FALSE;\n'
        '\t\t\t}\n'
        '\t\t} else {\n'
        '\t\t\tif (matched != necp_boolean_state_true) {\n'
        '\t\t\t\treturn FALSE;\n'
        '\t\t\t}\n'
        '\t\t}\n'
        '\t}\n'
        'skip_signing_id_check:',
    )
    # 5. Session checkpoint + retry in necp_socket_find_policy_match_with_info_locked().
    s = r1(
        s,
        '\tbool skipped_ip_result = false;\n'
        '\tsize_t route_rule_id_count = 0;\n'
        '\tint i;\n'
        '\tu_int32_t netagent_ids[NECP_MAX_NETAGENTS];\n'
        '\tu_int32_t netagent_use_flags[NECP_MAX_NETAGENTS];\n'
        '\tmemset(&netagent_ids, 0, sizeof(netagent_ids));\n'
        '\tmemset(&netagent_use_flags, 0, sizeof(netagent_use_flags));\n'
        '\tsize_t netagent_cursor = 0;',
        '\tbool skipped_ip_result = false;\n'
        '\tsize_t route_rule_id_count = 0;\n'
        '\tint i;\n'
        '\tu_int32_t netagent_ids[NECP_MAX_NETAGENTS];\n'
        '\tu_int32_t netagent_use_flags[NECP_MAX_NETAGENTS];\n'
        '\tmemset(&netagent_ids, 0, sizeof(netagent_ids));\n'
        '\tmemset(&netagent_use_flags, 0, sizeof(netagent_use_flags));\n'
        '\tsize_t netagent_cursor = 0;\n'
        '\tu_int32_t saved_netagent_ids[NECP_MAX_NETAGENTS];\n'
        '\tu_int32_t saved_netagent_use_flags[NECP_MAX_NETAGENTS];\n'
        '\tmemset(&saved_netagent_ids, 0, sizeof(saved_netagent_ids));\n'
        '\tmemset(&saved_netagent_use_flags, 0, sizeof(saved_netagent_use_flags));\n'
        '\tsize_t saved_netagent_cursor = 0;\n'
        '\tsize_t saved_route_rule_id_count = 0;\n'
        '\tnecp_kernel_policy_filter saved_filter_control_unit = 0;\n'
        '\tnecp_kernel_policy_id saved_skip_policy_id = NECP_KERNEL_POLICY_ID_NONE;\n'
        '\tu_int32_t saved_flow_divert_aggregate_unit = 0;\n'
        '\tu_int32_t saved_drop_order = info->drop_order;\n'
        '\tbool has_current_session = false;\n'
        '\tu_int32_t current_session_order = 0;\n'
        '\tint session_start_index = 0;\n'
        '\tbool check_signing_id_without_app_id = false;\n'
        '\tbool skipped_signing_id_only_policy = false;',
    )
    s = r1(
        s,
        '\t\t\t\t\tNECP_DATA_TRACE_LOG_POLICY_SOCKET(debug, so, "SOCKET", "SKIP (cleared saved skip)");\n'
        '\t\t\t\t}\n'
        '\t\t\t}\n'
        '\t\t\tif (skip_order) {',
        '\t\t\t\t\tNECP_DATA_TRACE_LOG_POLICY_SOCKET(debug, so, "SOCKET", "SKIP (cleared saved skip)");\n'
        '\t\t\t\t}\n'
        '\t\t\t}\n'
        '\t\t\tif (necp_signid_retry && (!has_current_session || policy_search_array[i]->session_order != current_session_order)) {\n'
        '\t\t\t\thas_current_session = true;\n'
        '\t\t\t\tcurrent_session_order = policy_search_array[i]->session_order;\n'
        '\t\t\t\tsession_start_index = i;\n'
        '\t\t\t\tcheck_signing_id_without_app_id = false;\n'
        '\t\t\t\tskipped_signing_id_only_policy = false;\n'
        '\t\t\t\tmemcpy(&saved_netagent_ids, &netagent_ids, sizeof(saved_netagent_ids));\n'
        '\t\t\t\tmemcpy(&saved_netagent_use_flags, &netagent_use_flags, sizeof(saved_netagent_use_flags));\n'
        '\t\t\t\tsaved_netagent_cursor = netagent_cursor;\n'
        '\t\t\t\tsaved_route_rule_id_count = route_rule_id_count;\n'
        '\t\t\t\tsaved_filter_control_unit = return_filter ? *return_filter : 0;\n'
        '\t\t\t\tsaved_skip_policy_id = skip_policy_id ? *skip_policy_id : NECP_KERNEL_POLICY_ID_NONE;\n'
        '\t\t\t\tsaved_flow_divert_aggregate_unit = return_flow_divert_aggregate_unit ? *return_flow_divert_aggregate_unit : 0;\n'
        '\t\t\t\tsaved_drop_order = info->drop_order;\n'
        '\t\t\t}\n'
        '\t\t\tif (skip_order) {',
    )
    s = r1(
        s,
        '\t\t\t    info->is_delegated,\n\t\t\t    so)) {',
        '\t\t\t    info->is_delegated,\n\t\t\t    so,\n'
        '\t\t\t    check_signing_id_without_app_id,\n'
        '\t\t\t    &skipped_signing_id_only_policy)) {',
    )
    s = r1(
        s,
        '\t\t\t\t// Passed all tests, found a match\n'
        '\t\t\t\tmatched_policy = policy_search_array[i];\n'
        '\t\t\t\tNECP_DATA_TRACE_LOG_SOCKET_RESULT(debug, so, "SOCKET", "RESULT - MATCHED POLICY");\n'
        '\t\t\t\tbreak;',
        '\t\t\t\tif (necp_signid_retry &&\n'
        '\t\t\t\t    policy_search_array[i]->result == NECP_KERNEL_POLICY_RESULT_DROP &&\n'
        '\t\t\t\t    skipped_signing_id_only_policy &&\n'
        '\t\t\t\t    (policy_search_array[i]->result_parameter.drop_flags & NECP_KERNEL_POLICY_DROP_FLAG_CHECK_SIGNING_IDENTIFIER)) {\n'
        '\t\t\t\t\tstatic bool logged_retry = false;\n'
        '\t\t\t\t\tif (!logged_retry) {\n'
        '\t\t\t\t\t\tlogged_retry = true;\n'
        '\t\t\t\t\t\tprintf("necp: necp_signid: retrying session %u for CHECK_SIGNING_IDENTIFIER\\n",\n'
        '\t\t\t\t\t\t    current_session_order);\n'
        '\t\t\t\t\t}\n'
        '\t\t\t\t\tskipped_signing_id_only_policy = false;\n'
        '\t\t\t\t\tcheck_signing_id_without_app_id = true;\n'
        '\t\t\t\t\tmemcpy(&netagent_ids, &saved_netagent_ids, sizeof(netagent_ids));\n'
        '\t\t\t\t\tmemcpy(&netagent_use_flags, &saved_netagent_use_flags, sizeof(saved_netagent_use_flags));\n'
        '\t\t\t\t\tnetagent_cursor = saved_netagent_cursor;\n'
        '\t\t\t\t\troute_rule_id_count = saved_route_rule_id_count;\n'
        '\t\t\t\t\tif (return_filter != NULL) *return_filter = saved_filter_control_unit;\n'
        '\t\t\t\t\tif (skip_policy_id != NULL) *skip_policy_id = saved_skip_policy_id;\n'
        '\t\t\t\t\tif (return_flow_divert_aggregate_unit != NULL) *return_flow_divert_aggregate_unit = saved_flow_divert_aggregate_unit;\n'
        '\t\t\t\t\tinfo->drop_order = saved_drop_order;\n'
        '\t\t\t\t\tskip_order = 0;\n'
        '\t\t\t\t\tskip_session_order = 0;\n'
        '\t\t\t\t\tskipped_ip_result = false;\n'
        '\t\t\t\t\tNECP_DATA_TRACE_LOG_POLICY_SOCKET(debug, so, "SOCKET", "RETRY SESSION (Signing Identifier Drop)");\n'
        '\t\t\t\t\ti = session_start_index - 1;\n'
        '\t\t\t\t\tcontinue;\n'
        '\t\t\t\t}\n\n'
        '\t\t\t\t// Passed all tests, found a match\n'
        '\t\t\t\tmatched_policy = policy_search_array[i];\n'
        '\t\t\t\tNECP_DATA_TRACE_LOG_SOCKET_RESULT(debug, so, "SOCKET", "RESULT - MATCHED POLICY");\n'
        '\t\t\t\tbreak;',
    )
    return s


def main():
    f4.KERNEL_OUT = KERNEL_OUT
    f4.XNUP_OUT = XNUP_OUT
    f4.EXTRA_SOURCES_FIX4 = list(f4.EXTRA_SOURCES_FIX4) + [
        (Path('iokit/Kernel/IOPMrootDomain.cpp'), 'd04574b3d8c5dc5e611cc573c849532198dadcd334ec7112c083554805394e47'),
        (Path('bsd/dev/hakios_dada_touch.c'), 'b120dcab370e6e54577c6610b9d13bfcd6f2ae4e42beb75cd09214c3bd3ddadc'),
        (Path('osfmk/kern/sched_prim.c'), 'a53b0aed86d74abe95d07d88403c441303df18f336bad391ab7a462b3e47e5a0'),
        (Path('bsd/net/necp.c'), '6414ab599f4c60680e6c80670dab8da33af9f341e4ab4d35a3c0997b597fef06'),
    ]
    f4.PATCHERS[Path('bsd/kern/kern_xxx.c')] = f5.patch_kern_xxx_fix5
    f4.PATCHERS[Path('bsd/kern/kern_shutdown.c')] = f6.patch_kern_shutdown_fix6
    f4.PATCHERS[Path('iokit/Kernel/IOPMrootDomain.cpp')] = f5.patch_iopm_fix5
    f4.PATCHERS[Path('bsd/dev/hakios_dada_touch.c')] = f8.patch_touch_fix8
    f4.PATCHERS[Path('bsd/dev/redwood_haptic.c')] = f11.patch_haptic_fix11
    f4.PATCHERS[Path('bsd/dev/hakios_dada_dpu.c')] = f15.patch_dpu_fix15
    f4.PATCHERS[Path('iokit/Kernel/MiniIOMobileFramebuffer.cpp')] = f13.patch_fb_fix13
    f4.PATCHERS[Path('bsd/dev/hakios_dada_gpu.c')] = f9.patch_gpu_fix9
    f4.PATCHERS[Path('bsd/dev/hakios_dada_cpu.c')] = patch_cpu_fix21
    f4.PATCHERS[Path('osfmk/kern/sched_prim.c')] = f19.patch_sched_prim_fix19
    f4.PATCHERS[Path('bsd/net/necp.c')] = patch_necp_c_fix21
    if (WORKSPACE / 'patches-waveB/store-gps-widgets/out/redwood_gps.c').exists():
        f4.PATCHERS[Path('bsd/dev/redwood_gps.c')] = f9.patch_gps_fix9

    # Also temporarily patch necp.h? No — define NECP_*_DROP_FLAG_CHECK_SIGNING_IDENTIFIER
    # right inside necp.c instead of modifying shared cache/necp.h!
    orig_necp_c = patch_necp_c_fix21
    def patch_necp_c_self_contained(s):
        s = orig_necp_c(s)
        return r1(
            s,
            'static uint32_t necp_signid_retry = 1;',
            '#ifndef NECP_POLICY_DROP_FLAG_CHECK_SIGNING_IDENTIFIER\n'
            '#define NECP_POLICY_DROP_FLAG_CHECK_SIGNING_IDENTIFIER 0x08\n'
            '#endif\n'
            '#ifndef NECP_KERNEL_POLICY_DROP_FLAG_CHECK_SIGNING_IDENTIFIER\n'
            '#define NECP_KERNEL_POLICY_DROP_FLAG_CHECK_SIGNING_IDENTIFIER NECP_POLICY_DROP_FLAG_CHECK_SIGNING_IDENTIFIER\n'
            '#endif\n'
            'static uint32_t necp_signid_retry = 1;',
        )
    f4.PATCHERS[Path('bsd/net/necp.c')] = patch_necp_c_self_contained

    f4.main()

    # Repack XNUP cmdline with dadacpu_profile=1 + read-only dadacam_probe=1.
    entries = f4.unpack_payload(XNUP_OUT.read_bytes())
    flags, raw = entries['cmdline']
    text = raw.rstrip(b'\x00 ').decode('ascii')
    if 'dadacpu_profile=0' not in text:
        raise ValueError(f'expected dadacpu_profile=0 in cmdline: {text}')
    new_text = text.replace('dadacpu_profile=0', 'dadacpu_profile=1', 1)
    if 'dadacam_probe=' not in new_text:
        new_text = new_text + ' dadacam_probe=1'
    new_cmd = new_text.encode('ascii') + b'\x00'
    if len(new_cmd) >= 933:
        raise ValueError(f'cmdline too long: {len(new_cmd)} >= 933')
    entries['cmdline'] = (flags, new_cmd)
    payload = f4.pack_payload(entries)
    if len(payload) > f4.MAX_STAGE_SIZE:
        raise ValueError(f'Stage too large: {len(payload)}')
    XNUP_OUT.write_bytes(payload)

    kb = KERNEL_OUT.read_bytes()
    for m in (
        b'fast_pri',
        b'dadagov_sustain_ms',
        b'necp_signid=1: Darwin 27 CHECK_SIGNING_IDENTIFIER',
        b'dadacam_probe',
        b'hakios_dada_camera_quiesce',
        b'dadascan_wait_frame',
        b'wait_frame #%llu:',
        b'fb_paths: zc=%u cpu_single=%u',
    ):
        if m not in kb:
            raise ValueError(f'fix21 kernel missing marker {m!r}')
    if b'dadascan_zc_all3' in kb:
        raise ValueError('fix21 kernel must NOT contain dadascan_zc_all3')
    print(f'FIX21 cmdline ({len(new_cmd)}/933 B): dadacpu_profile=1 + dadacam_probe=1 verified')
    print(f'FIX21 ALL MARKERS OK: {XNUP_OUT} (sha256={sha256(XNUP_OUT.read_bytes()).hexdigest()})')


if __name__ == '__main__':
    main()
