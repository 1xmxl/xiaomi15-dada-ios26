/* Write-only stderr destinations for the two telephony jobs in the test
 * RAM disk. Only fixed vocabulary and bounded error codes reach the log. */
#include <kern/clock.h>
#include <miscfs/devfs/devfs.h>
#include <sys/uio.h>

extern void loader_log_line(const char *line);

/* 23G90 reports a failure for each connection in a PDP group. Keep its
 * typed fields together. Never copy the rendered connection name or APN. */
static void
dada_pdp_failure(const char *input, size_t length)
{
	static const char prefix[] = "activate failed ----- { fpdpid=";
	static const char error_key[] = ", errcode=";
	static const char mask_key[] = ", connectionmask=";
	const char *record = strnstr(input, prefix, length);
	if (!record || (record != input && record[-1] != ' ')) return;
	const char *limit = input + length;
	const char *id = record + sizeof(prefix) - 1U;
	char *end = NULL;
	long pdp = strtol(id, &end, 10);
	if (end == id || pdp < -1 || pdp > 10 || strncmp(end, error_key, sizeof(error_key) - 1U)) return;
	const char *code = end + sizeof(error_key) - 1U;
	long error = strtol(code, &end, 10);
	if (end == code || error < -9999 || error > 9999 || strncmp(end, mask_key, sizeof(mask_key) - 1U)) return;
	const char *name = end + sizeof(mask_key) - 1U;
	const char *hex = strnstr(name, "(0x", (size_t)(limit - name));
	size_t name_len = (size_t)((hex ? hex : limit) - name);
	bool ims = strnstr(name, "ims", name_len) != NULL;
	bool internet = strnstr(name, "internet", name_len) != NULL;
	char mask[24] = "unknown";
	if (hex) {
		const char *digits = hex + 3;
		unsigned long long value = strtouq(digits, &end, 16);
		if (end > digits && end - digits <= 16 && *end == ')' &&
		    ((*digits >= '0' && *digits <= '9') || (*digits >= 'a' && *digits <= 'f'))) {
			snprintf(mask, sizeof(mask), "0x%llx", value);
		}
	}
	char line[112];
	snprintf(line, sizeof(line), "D107 cc pdp=%ld error=%ld mask=%s ims_label=%u internet_label=%u\n",
	    pdp, error, mask, ims, internet);
	loader_log_line(line);
}

/* The reason and error description in DataActivationFailureEvent are
 * separate fields. Do not forward app names or any other field values. */
static void
dada_activation_fields(const char *input, size_t length)
{
	static const char *const starts[] = {
		"err_code=-3 (", "err.str=", "reason: ", "data bearer data mode is: ",
		"datamode = ", "data mode=", "dataallowed = ", "isinhomecountry = ",
		"celldatastate=", "fcellulardatasetting=", "fcellulardatasettinginternal=",
		"failurefromdataplan = ", "finternetactive = ", "cellulardataon=", "neconfigurationstarted: "
	};
	bool failure = strnstr(input, "err_code=", length) != NULL;
	if (!failure && !strnstr(input, "data", length) && !strnstr(input, "neconfigurationstarted", length)) return;
	char line[256];
	unsigned pos = (unsigned)snprintf(line, sizeof(line), "D104 cc");
	unsigned prefix = pos;
	for (unsigned i = failure ? 0U : 3U; i < sizeof(starts) / sizeof(starts[0]); i++) {
		const char *value = strnstr(input, starts[i], length);
		if (!value) continue;
		value += strlen(starts[i]);
		if (i < 3U && !strnstr(input, "err_code=-3", length)) continue;
		/* Fixed OS status strings and enumerations only. Reject digits,
		 * addresses and identifiers outside the known radio mode tokens. */
		static const char *const choices[] = {
			"true", "false", "yes", "no", "<private>", "unknown", "none", "lte", "nr", "nr5g",
			"kctregistrationradioaccesstechnologylte", "klte", "knr", "kunknown", "knochange",
			"data network is not available", "data is not allowed", "data is not provisioned",
			"no data bearer", "no settings", "context is not assigned", "no apn for context",
			"canactivate check failed", "temporarily unavailable", "network unavailable",
			"not allowed", "not registered", "not attached", "activation failed", "no service",
			"kdatanotsupported", "kdatatemporarilyunavailable", "kdataunavailable",
			"kdataactivationpostponed", "activationstatus failed in datasettings",
			"currently is not allowed on the sim", "incompatible data mode", "nesession not started yet"
		};
		const char *status = NULL;
		for (unsigned j = 0; j < sizeof(choices) / sizeof(choices[0]); j++) {
			size_t size = strlen(choices[j]);
			if (strncmp(value, choices[j], size) != 0) continue;
			char end = value[size];
			if ((end >= 'a' && end <= 'z') || (end >= '0' && end <= '9')) continue;
			status = choices[j];
			break;
		}
		if (!status && i >= 3U) continue;
		if (pos >= sizeof(line) - 76U) break;
		pos += (unsigned)snprintf(line + pos, sizeof(line) - pos, " %s%s", starts[i], status ? status : "other");
	}
	if (pos == prefix) return;
	static uint32_t seen[256];
	uint32_t hash = 0;
	for (unsigned i = 0; i < pos; ++i) hash = hash * 33U + (uint8_t)line[i];
	uint32_t n = __atomic_add_fetch(&seen[hash & 255], 1U, __ATOMIC_RELAXED);
	if (n > 3 && (n & 127U)) return;
	line[pos++] = '\n';
	line[pos] = 0;
	loader_log_line(line);
}

/* Fixed 23G90 data controller reasons. Preserve the actual reason even if
 * the surrounding os_log text is split or other D100 entries are suppressed. */
static void
dada_data_reason(const char *input, size_t length)
{
	static const char *const reasons[] = {
		"kdadmissing", "dad missing", "dadcomplete", "ipv6configtimer",
		"no apn for context", "not all of pdpactivators are ready", "radio is not ready",
		"roaming info has not settled", "no reconnection allowed", "data is disabled",
		"data network is not available", "datamode is not ready", "inhomecountry is not known",
		"data is not provisioned", "data is not attached (raw)", "roaming is not allowed",
		"we are in throttling mode", "no data bearer", "sim slot to be reconfigured",
		"airplane mode on", "no settings", "currently is not allowed on the sim",
		"temporary unavailable due to dataconnectionstate", "context is not assigned",
		"default in canactivatewithoutoverrides", "nesession not started yet", "nesession started",
		"incompatible data mode", "canactivate check failed", "not allowed by dataplan",
		"not allowed by data plan manager", "cannot activate over not provisioned baseband",
		"datasettings does not want us to proceed", "cannot activate on bb",
		"kdataactivationresultfaileddonotpost", "pdpmanager is not initialized",
		"not initialized", "no data connection", "no valid apn", "no pdp context",
		"datacontext blocked", "postponement", "kdataactivationpostponed",
		"activationstatus failed in datasettings", "can not activate with current baseband activated state",
		"ffatalactivationblocker=1", "kdatanotsupported", "not allowed on satellite system",
		"no internet connection configured", "no protocol available", "throttling the activation",
		"attached to pdp", "using pdp", "activation with empty settings", "no techdatadriver",
		"fcellulardatasetting=false", "fcellulardatasetting=true",
		"fcellulardatasettinginitialized=false", "fcellulardatasettinginitialized=true",
		"fcellulardatasettinginternal=false", "fcellulardatasettinginternal=true",
		"cellulardataon=false", "cellulardataon=true", "neconfigurationstarted:",
		"netavailable=true", "networkstatevalid = false", "networkstatevalid = true",
		"kdataactivation", "activationblocker", "kdataconnection", "not ready for context type",
		"ferrorcode=-3", "errcode=-3", "err_code=-3", "errorcode=-3", "pdpid=0,", "pdpid=1,"
	};
	static uint32_t repeats[sizeof(reasons) / sizeof(reasons[0])];
	for (unsigned i = 0; i < sizeof(reasons) / sizeof(reasons[0]); ++i) {
		if (!strnstr(input, reasons[i], length)) continue;
		uint32_t n = __atomic_add_fetch(&repeats[i], 1U, __ATOMIC_RELAXED);
		if (n > 4 && n % 32) continue;
		char line[112];
		snprintf(line, sizeof(line), "D103 cc %s n=%u\n", reasons[i], n);
		loader_log_line(line);
	}
}

/* Generic keyword matching collapses "registered" and "de-registered".
 * Compare the 23G90 messages literally and pair both clocks at the event. */
static void
dada_ims_event(const char *input, size_t length)
{
	static const struct {
		const char *pattern;
		const char *event;
	} events[] = {
		{ "imsregchange: voice is registered on ", "voice_up" },
		{ "imsregchange: voice is de-registered", "voice_down" },
		{ "startimsregistrationuaccheck", "registration_check" },
		{ "calldeny:", "dial_denied" },
		{ "ims registration failed", "registration_failed" },
		{ "mediaerror", "media_error" },
		{ "rtpmanager::stackerror", "rtp_error" },
		{ "ims rtp interface unavailable", "rtp_unavailable" },
		{ "ims rtp ap controller selected", "rtp_ap_selected" },
		{ "ims voice socket path selected", "voice_socket_selected" },
		{ "dada sip request bye", "sip_bye" },
		{ "dada sip request cancel", "sip_cancel" },
		{ "dada sip cseq bye", "sip_bye_cseq" },
		{ "dada sip cseq cancel", "sip_cancel_cseq" },
		{ "dada sip early sendrecv", "early_sendrecv" },
		{ "dada sip early sendonly", "early_sendonly" },
		{ "dada sip early recvonly", "early_recvonly" },
		{ "dada sip early inactive", "early_inactive" },
		{ "dada sip audio sendrecv", "sdp_audio_sendrecv" },
		{ "dada sip audio sendonly", "sdp_audio_sendonly" },
		{ "dada sip audio recvonly", "sdp_audio_recvonly" },
		{ "dada sip audio inactive", "sdp_audio_inactive" },
		{ "dada sip audio disabled", "sdp_audio_disabled" },
		{ "ims rtp controller check enabled", "rtp_check_ready" },
		{ "ims rtp layout mismatch", "rtp_layout_mismatch" },
		{ "fromipt(trying)", "trying" },
		{ "fromipt(sessionprogress)", "session_progress" },
		{ "fromipt(mediainitialized)", "media_initialized" },
		{ "fromipt(audiostreamtoken)", "audio_stream" },
		{ "fromipt(ringbacktone)", "ringback" },
		{ "fromipt(alerting)", "alerting" },
		{ "fromipt(active)", "active" },
		{ "fromipt(acknowledged)", "acknowledged" },
		{ "fromipt(disconnected)", "ipt_disconnected" },
		{ "invite timed out", "invite_timeout" },
		{ "invitetimeout", "invite_timeout" },
		{ "mediatimeout", "media_timeout" },
		{ "media hold heartbeat timeout", "media_heartbeat_timeout" },
		{ "mediaheartbeattimeout", "media_heartbeat_timeout" },
		{ "precondition failed", "precondition_failed" },
		{ "sending cancel", "sending_cancel" },
		{ "received cancel", "received_cancel" },
		{ "sending bye", "sending_bye" },
		{ "received bye", "received_bye" },
		{ "media start failure", "media_start_failed" },
		{ "localsocketerror", "local_socket_error" },
		{ "avconferencedcrash", "avconference_crash" },
		{ "rejection from the network", "network_rejected" },
		{ "notifydedicatedbearer failed", "bearer_notify_failed" },
		{ "appleipappenderinterface not ready", "bearer_interface_missing" },
		{ "qosflowadded: bearerid=", "bearer_added" },
		{ "qosflowremoved: bearerid=", "bearer_removed" },
		{ "call end:", "call_end" },
	};
	for (unsigned i = 0; i < sizeof(events) / sizeof(events[0]); ++i) {
		if (!strnstr(input, events[i].pattern, length)) continue;
		clock_sec_t sec;
		clock_usec_t usec;
		uint64_t ticks, ns;
		clock_get_calendar_absolute_and_microtime(&sec, &usec, &ticks);
		absolutetime_to_nanoseconds(ticks, &ns);
		/* FromIpT(Disconnected) ends in 'reason: <text> (<enum>)'. */
		char cause[64] = "";
		if (!strcmp(events[i].event, "ringback")) {
			const char *state = strrchr(input, ':');
			if (state) {
				++state;
				while (*state == ' ' || *state == '\t') ++state;
				if (!strcmp(state, "on") || !strcmp(state, "start") || !strcmp(state, "true"))
					snprintf(cause, sizeof(cause), " tone=on");
				else if (!strcmp(state, "off") || !strcmp(state, "stop") || !strcmp(state, "false"))
					snprintf(cause, sizeof(cause), " tone=off");
			}
		}
		if (!strcmp(events[i].event, "ipt_disconnected")) {
			const char *reason = strnstr(input, " reason: ", length);
			const char *value = reason ? strrchr(reason, '(') : NULL;
			if (value && value[1] >= '0' && value[1] <= '9') {
				char *end = NULL;
				long code = strtol(value + 1, &end, 10);
				if (end - value <= 5 && *end == ')' && (!end[1] || end[1] == '\r')) {
					static const char *const labels[] = {
						"networkerror", "forbidden", "localsocketerror", "invitetimeout",
						"mediatimeout", "mediaheartbeattimeout", "mediaerror", "remotebusy",
						"audiounit", "requirescsfb", "requiresredial", "unknownerror"
					};
					const char *label = "other";
					for (unsigned j = 0; j < sizeof(labels) / sizeof(labels[0]); j++) {
						if (strnstr(reason, labels[j], (size_t)(value - reason))) {
							label = labels[j];
							break;
						}
					}
					snprintf(cause, sizeof(cause), " reason=%ld class=%s", code, label);
				}
			}
		}
		char line[176];
		snprintf(line, sizeof(line), "D110 cc event=%s up_ms=%llu wall=%llu.%03u%s\n",
		    events[i].event, (unsigned long long)(ns / 1000000U),
		    (unsigned long long)sec, (unsigned)(usec / 1000U), cause);
		loader_log_line(line);
		return;
	}
}

/* Keep the SIP transaction and status, excluding the request URI, any
 * headers and the reason phrase. A partial or redacted status is unknown. */
static void
dada_sip_status(const char *input, size_t length)
{
	static const char *const methods[] = { "register", "invite", "prack", "update", "cancel", "bye", "ack",
	    "subscribe", "notify", "options", "info", "refer", "message" };
	static const char *const prefixes[] = { "sip/2.0 ", "sip response code=", "sip status code: ", "sipcode=" };
	uint64_t ns;
	absolutetime_to_nanoseconds(mach_absolute_time(), &ns);
	unsigned long long ms = ns / 1000000U;
	const char *kind = NULL;
	const char *verb = NULL;
	if (!strncmp(input, "dada sip request ", 17)) {
		kind = "request";
		verb = input + 17;
	} else if (!strncmp(input, "dada sip cseq ", 14)) {
		kind = "cseq";
		verb = input + 14;
	}
	char line[96];
	if (!strncmp(input, "dada sip cause ", 15)) {
		const char *protocol = input + 15;
		const char *tag = !strncmp(protocol, "q850 ", 5) ? "q850" : "sip";
		if (!strcmp(tag, "sip") && strncmp(protocol, "sip ", 4)) return;
		const char *number = protocol + strlen(tag) + 1;
		if (!*number || strlen(number) > 3) return;
		for (const char *p = number; *p; ++p) if (*p < '0' || *p > '9') return;
		snprintf(line, sizeof(line), "D112 SIP reason=%s cause=%s up_ms=%llu\n", tag, number, ms);
		loader_log_line(line);
		return;
	}
	if (verb) {
		for (unsigned i = 0; i < sizeof(methods) / sizeof(methods[0]); ++i) {
			if (strcmp(verb, methods[i])) continue;
			snprintf(line, sizeof(line), "D112 SIP method=%s kind=%s up_ms=%llu\n", methods[i], kind, ms);
			loader_log_line(line);
			break;
		}
		return;
	}
	const char *digits = NULL;
	for (unsigned i = 0; i < sizeof(prefixes) / sizeof(prefixes[0]); ++i) {
		const char *p = strnstr(input, prefixes[i], length);
		if (p) {
			digits = p + strlen(prefixes[i]);
			break;
		}
	}
	if (!digits || input + length - digits < 3 || digits[0] < '1' || digits[0] > '6' ||
	    digits[1] < '0' || digits[1] > '9' || digits[2] < '0' || digits[2] > '9') return;
	if (digits[3] && digits[3] != ' ' && digits[3] != ',' && digits[3] != '\r' &&
	    digits[3] != ']' && digits[3] != ')') return;
	const char *method = "unknown";
	for (unsigned i = 0; i < sizeof(methods) / sizeof(methods[0]); ++i) {
		const char *p = strnstr(input, methods[i], length);
		if (!p || (p != input && p[-1] >= 'a' && p[-1] <= 'z')) continue;
		char after = p[strlen(methods[i])];
		if (after >= 'a' && after <= 'z') continue;
		method = methods[i];
		break;
	}
	snprintf(line, sizeof(line), "D112 SIP method=%s status=%c%c%c up_ms=%llu\n", method, digits[0], digits[1], digits[2], ms);
	loader_log_line(line);
}

/* Extract literal states, never identifiers or arbitrary substrings. */
static void
dada_call_state(unsigned source, const char *input, size_t length)
{
	static const char *const states[] = {
		"kcardprovisionedstateprovisioned", "kcardprovisionedstatenotprovisioned",
		"kcardprovisionedstateunknown", "knotprovisioned", "kprovisioned", "kactivated",
		"baseband activated: true", "baseband activated: false",
		"data is not provisioned", "data is not allowed", "data is disabled",
		"data is not attached", "ims datacontext blocked", "volte blocked by network",
		"ims voice registered:", "ims registered for voice:", "imsregchange:",
		"callfail:", "calldeny:", "call end:", "dialcallresp", "blockcscall",
		"no ims reg", "not registered", "unregistered", "kimsnotregistered",
		"no service", "radio not available", "preferred driver", "unable to make calls",
		"kdataactivationpostponed", "data activation postponed", "network not ready",
		"voipappinfo", "ims registration failed", "ims is not registered",
		"ims is registered", "netavailable=", "data attached event", "dataattachedraw",
		"data bearer data mode is:", "activationstatus failed in datasettings", "postponement: current:"
	};
	static const char *const keys[] = {
		"allowed=", "blocked=", "netavailable=", "home=", "registered:",
		"registered=", "enabled=", "dataattachedraw", "blocked:", "allowed:", "active=",
		"available:", "factivationenabled = "
	};
	static const char *const values[] = { "true", "false", "yes", "no", "1", "0", "<private>" };
	char line[256];
	unsigned pos = (unsigned)snprintf(line, sizeof(line), "D102 %s", source ? "calls" : "cc");
	unsigned prefix = pos;
	for (unsigned i = 0; i < sizeof(states) / sizeof(states[0]); ++i) {
		if (pos < sizeof(line) - 48 && strnstr(input, states[i], length)) {
			pos += (unsigned)snprintf(line + pos, sizeof(line) - pos, " %s", states[i]);
		}
	}
	if (pos == prefix && !strnstr(input, "blocked", length)) return;
	for (unsigned i = 0; i < sizeof(keys) / sizeof(keys[0]); ++i) {
		const char *field = strnstr(input, keys[i], length);
		if (!field || pos >= sizeof(line) - 32) continue;
		if (field != input && field[-1] >= 'a' && field[-1] <= 'z') continue;
		field += strlen(keys[i]);
		while (*field == ' ') ++field;
		for (unsigned j = 0; j < sizeof(values) / sizeof(values[0]); ++j) {
			size_t n = strlen(values[j]);
			if (strncmp(field, values[j], n) != 0) continue;
			char next = field[n];
			if (next && next != ',' && next != ' ' && next != ']' && next != ')' && next != '}') continue;
			pos += (unsigned)snprintf(line + pos, sizeof(line) - pos, " %s%s", keys[i], values[j]);
			break;
		}
	}
	if (pos == prefix) return;
	static uint32_t repeats[2][256];
	uint32_t hash = 0;
	for (unsigned i = 0; i < pos; ++i) hash = hash * 33U + (uint8_t)line[i];
	uint32_t count = __atomic_add_fetch(&repeats[source][hash & 255], 1U, __ATOMIC_RELAXED);
	if (count > 4 && (count & 63) && !strnstr(input, "dial", length) &&
	    !strnstr(input, "netavailable=", length) && !strnstr(input, "data attached event", length)) return;
	line[pos++] = '\n';
	line[pos] = 0;
	loader_log_line(line);
}

static void
dada_call_line(unsigned source, char *input)
{
	static const char *const topics[] = {
		"dial", "call", "outgoing", "ims", "vonr", "volte", "vops", "mmtel",
		"voice", "telephonyprovider", "csfb", "circuit", "pdp", "apn", "lteservice",
		"activation", "postponed", "bb activated", "baseband activated", "camp only",
		"data-only attached", "cellular data", "personality", "provisioned"
	};
	static const char *const states[] = {
		"fail", "denied", "reason", "invalid", "cancel", "unavailable", "unregistered",
		"barred", "blocked", "reject", "not allowed", "no service", "unsupported",
		"missing", "disabled", "cannot", "not registered", "not ready", "not supported",
		"disconnect", "start", "place", "request", "routing", "selected", "enabled",
		"error", "action", "fallback", "exception", "abort", "timeout", "perform",
		"ended", "no route", "forbidden", "refused", "deferred",
		"not available", "not permitted", "not activated", "not active"
	};
	static const char *const fields[] = {
		"radio", "service", "provider", "subscription", "sim", "network", "carrier",
		"context", "capability", "policy", "configuration", "emergency",
		"registration", "registered", "domain", "transport", "data", "interface",
		"address", "account", "profile", "cellular", "connection", "mode", "status",
		"transaction", "entitlement", "allowed", "available", "preferred", "supported",
		"true", "false", "not ", " off", "line", "route", "gsm", "lte", "wifi", "sip",
		"media", "rtp", "log", "internet", "ipv4", "ipv6", "ready", "cause", "uac"
	};
	size_t length = strlen(input);
	for (char *p = input; *p; p++) {
		if (*p >= 'A' && *p <= 'Z') *p += 'a' - 'A';
	}
	if (!source) {
		dada_ims_event(input, length);
		if (strnstr(input, "sip", length)) dada_sip_status(input, length);
		dada_pdp_failure(input, length);
		dada_activation_fields(input, length);
		dada_data_reason(input, length);
	} else if (strnstr(input, "call", length) && strnstr(input, "disconnect", length)) {
		static uint64_t last_disconnect;
		uint64_t ns;
		absolutetime_to_nanoseconds(mach_absolute_time(), &ns);
		uint64_t last = __atomic_load_n(&last_disconnect, __ATOMIC_RELAXED);
		if ((!last || ns >= last + 100000000U) &&
		    __atomic_compare_exchange_n(&last_disconnect, &last, ns, false, __ATOMIC_RELAXED, __ATOMIC_RELAXED)) {
			char line[88];
			snprintf(line, sizeof(line), "D121 callservicesd disconnect up_ms=%llu\n",
			    (unsigned long long)(ns / 1000000U));
			loader_log_line(line);
		}
	}
	dada_call_state(source, input, length);
	char output[236];
	unsigned pos = (unsigned)snprintf(output, sizeof(output), "D100 %s", source ? "calls" : "cc");
	unsigned prefix = pos;
	for (unsigned i = 0; i < sizeof(topics) / sizeof(topics[0]); i++) {
		if (strnstr(input, topics[i], length) && pos < sizeof(output) - 24)
			pos += (unsigned)snprintf(output + pos, sizeof(output) - pos, " %s", topics[i]);
	}
	if (pos == prefix) return;
	unsigned topic_end = pos;
	for (unsigned i = 0; i < sizeof(states) / sizeof(states[0]); i++) {
		if (strnstr(input, states[i], length) && pos < sizeof(output) - 24)
			pos += (unsigned)snprintf(output + pos, sizeof(output) - pos, " %s", states[i]);
	}
	if (pos == topic_end) {
		static const char *const status_words[] = {
			"dial", "activated", "postponed", "provisioned", "registered", "camp only", "data-only attached"
		};
		bool report = false;
		for (unsigned i = 0; i < sizeof(status_words) / sizeof(status_words[0]); i++) {
			if (strnstr(input, status_words[i], length)) {
				report = true;
				break;
			}
		}
		if (!report) return;
	}
	for (unsigned i = 0; i < sizeof(fields) / sizeof(fields[0]); i++) {
		if (strnstr(input, fields[i], length) && pos < sizeof(output) - 24)
			pos += (unsigned)snprintf(output + pos, sizeof(output) - pos, " %s", fields[i]);
	}
	const char *code = strnstr(input, "code=", length);
	if (code && pos < sizeof(output) - 18) {
		code += 5;
		bool negative = *code == '-';
		if (negative) code++;
		unsigned digits = 0, value = 0;
		while (digits < 5 && code[digits] >= '0' && code[digits] <= '9') {
			value = value * 10 + (unsigned)(code[digits++] - '0');
		}
		if (digits && digits <= 4 && (!code[digits] || code[digits] == ' ' || code[digits] == ','))
			pos += (unsigned)snprintf(output + pos, sizeof(output) - pos, " code=%s%u", negative ? "-" : "", value);
	}
	/* Limit repetitive boot messages independently for each job. */
	static uint32_t seen[2][256];
	uint32_t hash = 0;
	for (unsigned i = 0; i < pos; i++) hash = hash * 33U + (uint8_t)output[i];
	uint32_t count = __atomic_add_fetch(&seen[source][hash & 255], 1U, __ATOMIC_RELAXED);
	if (count > 3 && (count & 127) && !strnstr(input, "dial", length) && !code) return;
	output[pos++] = '\n';
	output[pos] = 0;
	loader_log_line(output);
}

static int
dada_call_write(dev_t dev, struct uio *uio, __unused int ioflag)
{
	unsigned source = minor(dev);
	if (source > 1) return ENXIO;
	static uint32_t writes[2];
	uint32_t count = __atomic_add_fetch(&writes[source], 1U, __ATOMIC_RELAXED);
	if (count == 1) loader_log_line(source ? "D100 calls connected\n" : "D100 cc connected\n");
	char chunk[768];
	while (uio_resid(uio) > 0) {
		int n = (int)MIN(uio_resid(uio), (user_ssize_t)sizeof(chunk) - 1);
		int rc = uiomove(chunk, n, uio);
		if (rc) return rc;
		chunk[n] = 0;
		char *start = chunk;
		for (int i = 0; i <= n; i++) {
			if (chunk[i] == '\n' || !chunk[i]) {
				chunk[i] = 0;
				if (chunk + i > start) dada_call_line(source, start);
				start = chunk + i + 1;
			}
		}
	}
	return 0;
}

static int
dada_call_open_close(__unused dev_t dev, __unused int flags, __unused int type, __unused struct proc *p)
{
	return 0;
}

static void
dada_call_log_init(void)
{
	static const struct cdevsw call_log_ops = {
		.d_open = dada_call_open_close, .d_close = dada_call_open_close,
		.d_read = eno_rdwrt, .d_write = dada_call_write, .d_ioctl = eno_ioctl,
		.d_stop = eno_stop, .d_reset = eno_reset, .d_select = eno_select,
		.d_mmap = eno_mmap, .d_strategy = eno_strat
	};
	int major = cdevsw_add(-1, &call_log_ops);
	if (major < 0) return;
	if (devfs_make_node(makedev(major, 0), DEVFS_CHAR, UID_ROOT, GID_WHEEL, 0622, "dada-cc-log") &&
	    devfs_make_node(makedev(major, 1), DEVFS_CHAR, UID_ROOT, GID_WHEEL, 0622, "dada-calls-log"))
		loader_log_line("D100 telephony log ready\n");
}
