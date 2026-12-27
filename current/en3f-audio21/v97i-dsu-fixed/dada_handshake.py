"""Wave 29 (en1o): MPSS cold-boot handshake diagnostics + retry tuning.

Patches (applied after --cold-boot-retry and --cell-en1):

hakios_nx789j_modem.c
  * D97e step timestamps around the boot attempt (loop start, AOP off/on,
    pre-auth, after IPA, after ADSP notify, post-auth, timeout).
  * D97f read-only SMEM directory listing (item id @ offset + size) at
    pre-auth / post-auth / ready|timeout, so we can see whether the MPSS wrote
    anything at all to SMEM.
  * IPA SMMU fault bracketing during the boot #0 wait (wait 0/40/120/250/500/1000 ms).
  * AOP QMP mailbox state dumps around load_state off/on and on timeout.
  * Pre-auth load_state=on kick right before modem PAS_AUTH_AND_RESET.
  * Retry tuning: 6 cold retries (was 4), 1200 ms backoff (was 800), longer
    AOP off/on settle on retries (800/600 ms vs 200/300 ms on boot #0).

redwood_adsp.c
  * hakios_aop_debug_dump(): prints the QMP header words and the current
    message box words.
"""
from hashlib import sha256

import dada_cell_en1 as ce

HS_MARKER = b'D97e t=%u boot #%u start'
HS_ITEMS_MARKER = b'D97f items %s n=%u'
HS_AOP_MARKER = b'aop_dump(%s):'
HS_KICK_MARKER = b'D97e pre-auth kick: load_state=on resend %s'


def apply_adsp(source, replace_once):
    old = (
        'bool\n'
        'hakios_aop_send(const char *text)\n'
        '{\n'
        '\treturn mailbox_send(text);\n'
        '}\n'
    )
    new = old + (
        '\n'
        '/* Wave 29 diagnostics: read the AOP QMP mailbox header and message box into a global\n'
        ' * array (printed by the modem side with its own say(), which is not quiet-filtered). */\n'
        'uint32_t hakios_aop_dump_regs[40];\n'
        '\n'
        'bool\n'
        'hakios_aop_debug_dump(const char *tag)\n'
        '{\n'
        '\tconst char *t = tag != NULL ? tag : "?";\n'
        '\tuint32_t tbsz, tbox;\n'
        '\n'
        '\tfor (unsigned i = 0; i < 40u; i++) {\n'
        '\t\thakios_aop_dump_regs[i] = 0u;\n'
        '\t}\n'
        '\tif (aoss.base == 0 || our_box == 0) {\n'
        '\t\tprintf("adsp: FAIL aop_dump(%s): mailbox not open (aoss=0x%llx box=0x%x)\\n", t,\n'
        '\t\t    (unsigned long long)aoss.base, our_box);\n'
        '\t\treturn false;\n'
        '\t}\n'
        '\thakios_aop_dump_regs[0] = rd(aoss.base + QMP_MAGIC);\n'
        '\thakios_aop_dump_regs[1] = rd(aoss.base + QMP_VERSION);\n'
        '\thakios_aop_dump_regs[2] = rd(aoss.base + QMP_THEIR_LINK);\n'
        '\thakios_aop_dump_regs[3] = rd(aoss.base + QMP_THEIR_LINK_ACK);\n'
        '\thakios_aop_dump_regs[4] = rd(aoss.base + QMP_THEIR_CHANNEL);\n'
        '\thakios_aop_dump_regs[5] = rd(aoss.base + QMP_THEIR_CHANNEL_ACK);\n'
        '\thakios_aop_dump_regs[6] = rd(aoss.base + QMP_OUR_LINK);\n'
        '\thakios_aop_dump_regs[7] = rd(aoss.base + QMP_OUR_LINK_ACK);\n'
        '\thakios_aop_dump_regs[8] = rd(aoss.base + QMP_OUR_CHANNEL);\n'
        '\thakios_aop_dump_regs[9] = rd(aoss.base + QMP_OUR_CHANNEL_ACK);\n'
        '\thakios_aop_dump_regs[10] = rd(aoss.base + QMP_OUR_BOX_SIZE);\n'
        '\thakios_aop_dump_regs[11] = our_box;\n'
        '\tfor (unsigned i = 0; i < 12u; i++) {\n'
        '\t\thakios_aop_dump_regs[12u + i] = rd(aoss.base + our_box + 4u * i);\n'
        '\t}\n'
        '\t/* AOP -> AP box (theirs): size at 0x1c, offset at 0x20 */\n'
        '\ttbsz = rd(aoss.base + 0x1cu);\n'
        '\ttbox = rd(aoss.base + 0x20u);\n'
        '\thakios_aop_dump_regs[24] = tbsz;\n'
        '\thakios_aop_dump_regs[25] = tbox;\n'
        '\tif (tbox >= 0x3cu && tbsz >= 68u && tbox + tbsz <= aoss.size) {\n'
        '\t\tfor (unsigned i = 0; i < 12u; i++) {\n'
        '\t\t\thakios_aop_dump_regs[26u + i] = rd(aoss.base + tbox + 4u * i);\n'
        '\t\t}\n'
        '\t}\n'
        '\treturn true;\n'
        '}\n'
    )
    return replace_once(source, old, new)


def apply_modem(source, replace_once):
    # --- 1. helpers: D97f SMEM directory listing + externs --------------------------------
    helper = (
        'extern bool hakios_aop_debug_dump(const char *tag);\n'
        'extern uint32_t hakios_aop_dump_regs[40];\n'
        '\n'
        '/* Wave 29: read the AOP QMP mailbox through adsp.c and print the captured words here\n'
        ' * (the adsp side printf is quiet-filtered and never reached the kernel log). */\n'
        'static void\n'
        'd97a_aop(const char *tag)\n'
        '{\n'
        '\tbool ok = hakios_aop_debug_dump(tag);\n'
        '\tuint32_t *r = hakios_aop_dump_regs;\n'
        '\tsay("D97a aop %s ok=%u: magic=0x%x ver=0x%x tl=0x%x tla=0x%x tc=0x%x tca=0x%x ol=0x%x ola=0x%x oc=0x%x oca=0x%x bsz=%u box=0x%x b0=0x%x b1=0x%x b2=0x%x b3=0x%x\\n",\n'
        '\t    tag, ok ? 1U : 0U, r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7], r[8], r[9], r[10], r[11],\n'
        '\t    r[12], r[13], r[14], r[15]);\n'
        '\tsay("D97a aop2 %s: tbsz=%u tbox=0x%x t0=0x%x t1=0x%x t2=0x%x t3=0x%x\\n",\n'
        '\t    tag, r[24], r[25], r[26], r[27], r[28], r[29]);\n'
        '}\n'
        '\n'
        '/* Wave 29 read-only SMEM directory listing: item id@offset+size. */\n'
        'static void\n'
        'd96h_items(const volatile uint8_t *base, uint32_t bytes, const char *phase)\n'
        '{\n'
        '\tstruct mpss_smem_item items[24];\n'
        '\tuint32_t cl = 0, size = 0, free_b = 0;\n'
        '\tuint32_t p = smem_find_partition_ro(base, bytes, SMEM_HOST_APPS, SMEM_HOST_MPSS, &cl, &size);\n'
        '\tunsigned n = smem_scan_items_ro(base, bytes, p, cl, items, 24U, &free_b);\n'
        '\tchar line[360];\n'
        '\tint at = snprintf(line, sizeof(line), "D97f items %s n=%u:", phase, n);\n'
        '\tfor (unsigned i = 0; i < n && i < 24U; i++) {\n'
        '\t\tif (at > (int)sizeof(line) - 28) {\n'
        '\t\t\tbreak;\n'
        '\t\t}\n'
        '\t\tat += snprintf(line + at, sizeof(line) - (size_t)at, " %u@%u+%u",\n'
        '\t\t    items[i].item, items[i].offset, items[i].size);\n'
        '\t}\n'
        '\tsay("%s\\n", line);\n'
        '}\n'
        '\n'
    )
    anchor = '/* Metadata only. Never consume IPCC_RECEIVED or log SMEM payloads. */\nstatic void\nd96h_directory('
    source = replace_once(source, anchor, helper + anchor)

    # --- 2. per-attempt timing variables --------------------------------------------------
    source = replace_once(
        source,
        '\t\tuint64_t t_boot = 0ULL, t_sess_start = 0ULL;\n',
        '\t\tuint64_t t_boot = 0ULL, t_sess_start = 0ULL;\n'
        '\t\tuint64_t t_loop0 = now_ms(), t_aop_on = 0ULL, t_pas = 0ULL;\n',
    )

    # --- 3. AOP off -> on cycle with diagnostics and per-attempt settle plan --------------
    # Wave 29b: in the one successful round (audio7) the AOP took ~1.2 s to consume the
    # load_state messages, while failed rounds consumed them instantly.  Try different
    # off/on settle plans across attempts so one boot can test several hypotheses:
    #   #0 off 1500 -> on 1000      #1 no-off -> on 1000      #2 no-off -> on 2000
    #   #3 off 3000 -> on 2000      #4 off 1500 -> on 1500    #5 no-off -> on 1500
    # The CommCenter-owned PDP build starts with the stock AOP sequence.
    old_aop = ce.MODEM_AOP_NEW if ce.MODEM_AOP_NEW in source else ce.MODEM_AOP_OLD
    new_aop = (
        '\t\t/* Wave 29b: per-attempt AOP settle plan */\n'
        '\t\t{\n'
        '\t\t\tuint32_t pre_ms = 1500U, on_ms = 1000U;\n'
        '\t\t\tbool do_off = true;\n'
        '\t\t\tif (attempt == 1U) { do_off = false; on_ms = 1000U; }\n'
        '\t\t\telse if (attempt == 2U) { do_off = false; on_ms = 2000U; }\n'
        '\t\t\telse if (attempt == 3U) { pre_ms = 3000U; on_ms = 2000U; }\n'
        '\t\t\telse if (attempt == 4U) { pre_ms = 1500U; on_ms = 1500U; }\n'
        '\t\t\telse if (attempt >= 5U) { do_off = false; on_ms = 1500U; }\n'
        '\t\t\tsay("D97e t=%u boot #%u start (aop_prev=%u out=%u ipa=%u off=%u pre=%u on=%u)\\n",\n'
        '\t\t\t    (uint32_t)(now_ms() - t_loop0), attempt, aop_on ? 1U : 0U,\n'
        '\t\t\t    smp2p_out_off != 0U ? 1U : 0U, ipa_en ? 1U : 0U, do_off ? 1U : 0U, pre_ms, on_ms);\n'
        '\t\t\tif (do_off) {\n'
        '\t\t\t\tbool aop_pre_off = hakios_aop_send("{class: image, res: load_state, name: modem, val: off}");\n'
        '\t\t\t\tsay("mpss-m1:   boot #%u: AOP pre load_state=off=%s\\n", attempt, aop_pre_off ? "OK" : "FAIL");\n'
        '\t\t\t\td97a_aop("after-off");\n'
        '\t\t\t\tsleep_ms(pre_ms);\n'
        '\t\t\t} else {\n'
        '\t\t\t\tsay("mpss-m1:   boot #%u: AOP pre off skipped\\n", attempt);\n'
        '\t\t\t}\n'
        '\t\t\td97a_aop("before-on");\n'
        '\t\t\taop_on = hakios_aop_send("{class: image, res: load_state, name: modem, val: on}");\n'
        '\t\t\tsay("mpss-m1:   boot #%u: AOP load_state=on=%s\\n", attempt, aop_on ? "OK" : "FAIL");\n'
        '\t\t\tif (aop_on) {\n'
        '\t\t\t\tsleep_ms(on_ms);\n'
        '\t\t\t}\n'
        '\t\t\td97a_aop("after-on");\n'
        '\t\t\tt_aop_on = now_ms();\n'
        '\t\t}\n'
    )
    source = replace_once(source, old_aop, new_aop)

    # --- 4. pre-auth timestamp + item listing ---------------------------------------------
    source = replace_once(
        source,
        '\t\td96h_directory((const volatile uint8_t *)smem_va, smem_sz, "pre-auth");\n',
        '\t\tsay("D97e t=%u pre-auth (aop_on+%u ms)\\n", (uint32_t)(now_ms() - t_loop0),\n'
        '\t\t    t_aop_on != 0ULL ? (uint32_t)(now_ms() - t_aop_on) : 0U);\n'
        '\t\td96h_directory((const volatile uint8_t *)smem_va, smem_sz, "pre-auth");\n'
        '\t\td96h_items((const volatile uint8_t *)smem_va, smem_sz, "pre-auth");\n',
    )

    # --- 5. after IPA hw_start ------------------------------------------------------------
    old_ipa = (
        '\t\t} else if (ipa_en && ctx->ipa_hw_started && attempt > 0U) {\n'
        '\t\t\thakios_ipa_ssr_before_powerup();\n'
        '\t\t}\n'
    )
    source = replace_once(
        source,
        old_ipa,
        old_ipa +
        '\t\tsay("D97e t=%u after-ipa (aop_on+%u ms)\\n", (uint32_t)(now_ms() - t_loop0),\n'
        '\t\t    t_aop_on != 0ULL ? (uint32_t)(now_ms() - t_aop_on) : 0U);\n',
    )

    # --- 6. after ADSP notify -------------------------------------------------------------
    source = replace_once(
        source,
        '\t\tmpss_m1_notify_adsp_ssr(MPSS_SSCTL_EVT_BEFORE_POWERUP, true, 100U, &adsp_ssctl_used);\n',
        '\t\tmpss_m1_notify_adsp_ssr(MPSS_SSCTL_EVT_BEFORE_POWERUP, true, 100U, &adsp_ssctl_used);\n'
        '\t\tsay("D97e t=%u after-notify-adsp (aop_on+%u ms)\\n", (uint32_t)(now_ms() - t_loop0),\n'
        '\t\t    t_aop_on != 0ULL ? (uint32_t)(now_ms() - t_aop_on) : 0U);\n',
    )

    # --- 7. pre-auth load_state=on kick inside mpss_pas_load_stream_ex --------------------
    old_auth = (
        '\tans = ~0ULL;\n'
        '\trc = scm_raw(SCM_PAS_AUTH_AND_RESET, SCM_ONE_VALUE, pas_id, 0, 0, 0, &ans);\n'
        '\t*auth_rc_out = (rc == 0 && ans == 0) ? 0 : (rc != 0 ? rc : (int32_t)ans);\n'
    )
    new_auth = (
        '\tif (pas_id == MPSS_PAS_CORE) {\n'
        '\t\tbool rok = hakios_aop_send("{class: image, res: load_state, name: modem, val: on}");\n'
        '\t\tsay("D97e pre-auth kick: load_state=on resend %s\\n", rok ? "OK" : "FAIL");\n'
        '\t}\n'
    ) + old_auth
    source = replace_once(source, old_auth, new_auth)

    # --- 8. post-auth timestamp + item listing --------------------------------------------
    source = replace_once(
        source,
        '\t\td96h_directory((const volatile uint8_t *)smem_va, smem_sz, "post-auth");\n',
        '\t\tt_pas = now_ms();\n'
        '\t\tsay("D97e t=%u post-auth (aop_on+%u ms)\\n", (uint32_t)(t_pas - t_loop0),\n'
        '\t\t    t_aop_on != 0ULL ? (uint32_t)(t_pas - t_aop_on) : 0U);\n'
        '\t\td96h_directory((const volatile uint8_t *)smem_va, smem_sz, "post-auth");\n'
        '\t\td96h_items((const volatile uint8_t *)smem_va, smem_sz, "post-auth");\n',
    )

    # --- 9. IPA SMMU fault bracketing during the boot #0 wait -----------------------------
    source = replace_once(
        source,
        '\t\tuint32_t diag_last = ~0U, diag_count = 0U;\n',
        '\t\tuint32_t diag_last = ~0U, diag_count = 0U;\n'
        '\t\tuint32_t probe_mask = 0U;\n',
    )
    old_first = (
        '\t\t\tuint64_t elapsed = now_ms() - t_boot;\n'
        '\t\t\t++polls97;\n'
        '\t\t\tif (smp2p_in_off && first97 == ~0U) first97 = (uint32_t)elapsed;\n'
    )
    new_first = old_first + (
        '\t\t\tif (attempt == 0U && smp2p_in_off == 0U) {\n'
        '\t\t\t\tstatic const uint32_t probe_ms[] = { 0U, 40U, 120U, 250U, 500U, 1000U };\n'
        '\t\t\t\tfor (unsigned pi = 0; pi < sizeof(probe_ms) / sizeof(probe_ms[0]); pi++) {\n'
        '\t\t\t\t\tif (elapsed >= probe_ms[pi] && (probe_mask & (1U << pi)) == 0U) {\n'
        '\t\t\t\t\t\tchar ptag[16];\n'
        '\t\t\t\t\t\tprobe_mask |= 1U << pi;\n'
        '\t\t\t\t\t\tsnprintf(ptag, sizeof(ptag), "w%ums", probe_ms[pi]);\n'
        '\t\t\t\t\t\thakios_ipa_dump_fault_regs(ptag);\n'
        '\t\t\t\t\t}\n'
        '\t\t\t\t}\n'
        '\t\t\t}\n'
    )
    source = replace_once(source, old_first, new_first)

    # --- 10. ready/timeout item listing ---------------------------------------------------
    old_dir = '\t\td96h_directory((const volatile uint8_t *)smem_va, smem_sz, ready_ms < 0 ? "timeout" : "ready");\n'
    source = replace_once(
        source,
        old_dir,
        old_dir + '\t\td96h_items((const volatile uint8_t *)smem_va, smem_sz, ready_ms < 0 ? "timeout" : "ready");\n',
    )

    # --- 11. timeout extra dump -----------------------------------------------------------
    old_to = (
        '\t\t\tsay("mpss-m1:   boot #%u MPSS READY timeout (crash=\\"%s\\")\\n",\n'
        '\t\t\t    attempt, crash_buf[0] ? crash_buf : "(none)");\n'
    )
    new_to = old_to + (
        '\t\t\td97a_aop("timeout");\n'
        '\t\t\tsay("D97e t=%u timeout: tcsr_lock_owner=%u out_off=0x%x in_off=0x%x\\n",\n'
        '\t\t\t    (uint32_t)(now_ms() - t_loop0), tcsr_va ? rd32(tcsr_va) : 0U,\n'
        '\t\t\t    smp2p_out_off, smp2p_in_off);\n'
    )
    source = replace_once(source, old_to, new_to)

    # --- 12. cold-boot retry: 6 tries, 1200 ms backoff -----------------------------------
    old_retry = (
        '\t\t} else if (ready_ms < 0 && last_ready_ms < 0 && cold_retries < 4U &&\n'
        '\t\t    __atomic_load_n(&mpss_m1_stop_req, __ATOMIC_ACQUIRE) == 0U &&\n'
        '\t\t    shut_core == 0 && shut_dtb == 0 && pas_core_dtb_clear && dsm_unassigned_ok) {\n'
        '\t\t\tcold_retries++;\n'
        '\t\t\tsay("mpss-m1:   cold-boot READY timeout retry %u/4 (shut=%d/%d -> retrying in 800ms)\\n",\n'
        '\t\t\t    cold_retries, shut_core, shut_dtb);\n'
        '\t\t\t(void)mpss_m1_wait_ms_leeway(800U, 0U);\n'
        '\t\t\tcontinue;\n'
        '\t\t}\n'
    )
    new_retry = (
        '\t\t} else if (ready_ms < 0 && last_ready_ms < 0 && cold_retries < 6U &&\n'
        '\t\t    __atomic_load_n(&mpss_m1_stop_req, __ATOMIC_ACQUIRE) == 0U &&\n'
        '\t\t    shut_core == 0 && shut_dtb == 0 && pas_core_dtb_clear && dsm_unassigned_ok) {\n'
        '\t\t\tcold_retries++;\n'
        '\t\t\tsay("mpss-m1:   cold-boot READY timeout retry %u/6 (shut=%d/%d -> retrying in 1200ms)\\n",\n'
        '\t\t\t    cold_retries, shut_core, shut_dtb);\n'
        '\t\t\t(void)mpss_m1_wait_ms_leeway(1200U, 0U);\n'
        '\t\t\tcontinue;\n'
        '\t\t}\n'
    )
    source = replace_once(source, old_retry, new_retry)

    return source
