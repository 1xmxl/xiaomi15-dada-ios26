/* Diagnostic output is optional. A missing log device must not fail posix_spawn. */
#include <dlfcn.h>
#include <fcntl.h>
#include <os/log.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <unistd.h>

/* 23G90 libtrace, as used by Annibale's oslogwatch. Keep the system's
 * default redaction. D100 extracts only vocabulary and short error codes. */
typedef struct os_log_message_s *dada_log_message_t;
typedef void (^dada_log_hook_t)(os_log_type_t, dada_log_message_t);
typedef dada_log_hook_t (*dada_set_hook_t)(os_log_type_t, dada_log_hook_t);
static dada_log_hook_t previous;
static char *(*copy_message)(dada_log_message_t);

/* os_log can put the start line and CSeq in one multi-line message. Match
 * them here, before the log device splits writes at newlines and 767 bytes.
 * Only pass fixed verbs and status codes, never the URI or header contents. */
static const char *const sip_methods[] = {
	"INVITE", "PRACK", "UPDATE", "CANCEL", "BYE", "ACK", "REGISTER",
	"SUBSCRIBE", "NOTIFY", "OPTIONS", "INFO", "REFER", "MESSAGE"
};

static const char *
find_cseq_method(const char *message)
{
	const char *field = strcasestr(message, "CSeq:");
	if (!field) return NULL;
	const char *end = strstr(message, "\r\n\r\n");
	if (end && field >= end) return NULL;
	const char *p = field + 5;
	p += strspn(p, " \t");
	if (!strncmp(p, "<private>", 9)) p += 9;
	else {
		size_t digits = strspn(p, "0123456789");
		if (!digits || digits > 10) return NULL;
		p += digits;
	}
	if (*p != ' ' && *p != '\t') return NULL;
	p += strspn(p, " \t");
	for (size_t i = 0; i < sizeof(sip_methods) / sizeof(sip_methods[0]); ++i) {
		size_t n = strlen(sip_methods[i]);
		if (!strncasecmp(p, sip_methods[i], n) && (!p[n] || strchr(" \t\r\n,)]", p[n])))
			return sip_methods[i];
	}
	return NULL;
}

static bool
forward_sip(const char *message)
{
	const char *version = strcasestr(message, "SIP/2.0");
	if (!version && !strcasestr(message, "CSeq:")) return false;
	const char *method = find_cseq_method(version ? version : message);
	char line[80];
	if (version && version[7] == ' ' && version[8] >= '1' && version[8] <= '6' &&
	    strspn(version + 8, "0123456789") == 3 && (!version[11] || strchr(" \t\r\n,)]", version[11]))) {
		snprintf(line, sizeof(line), "dada sip response %s SIP/2.0 %.3s\n",
		    method ? method : "unknown", version + 8);
	} else {
		/* CSeq alone might belong to a response. A request needs its own
		 * start line, including the request URI before the SIP version. */
		const char *request = NULL;
		if (version) {
			const char *start = version;
			while (start > message && start[-1] != '\n' && start[-1] != '\r') --start;
			for (size_t i = 0; i < sizeof(sip_methods) / sizeof(sip_methods[0]); ++i) {
				const char *verb = strcasestr(start, sip_methods[i]);
				if (!verb || verb >= version || (verb != start && !strchr(" \t:>]", verb[-1]))) continue;
				const char *uri = verb + strlen(sip_methods[i]);
				if (*uri++ != ' ' || uri >= version) continue;
				if (!strncasecmp(uri, "sip:", 4) || !strncasecmp(uri, "tel:", 4) ||
				    !strncasecmp(uri, "sips:", 5) || !strncmp(uri, "<private>", 9)) {
					request = sip_methods[i];
					break;
				}
			}
		}
		if (!request && !method) return false;
		snprintf(line, sizeof(line), "dada sip %s %s\n", request ? "request" : "cseq",
		    request ? request : method);
	}
	(void)write(STDERR_FILENO, line, strlen(line));
	return true;
}

static void
forward_sip_reason(const char *message)
{
    const char *reason = strcasestr(message, "Reason:");
    if (!reason) return;
    reason += 7;
    reason += strspn(reason, " \t");
    const char *protocol = NULL;
    if (!strncasecmp(reason, "Q.850;", 6)) protocol = "q850";
    if (!strncasecmp(reason, "SIP;", 4)) protocol = "sip";
    if (!protocol) return;
    const char *end = reason + strcspn(reason, "\r\n");
    const char *cause = strcasestr(reason, "cause=");
    if (!cause || cause >= end || !strchr("; \t", cause[-1])) return;
    cause += 6;
    size_t digits = strspn(cause, "0123456789");
    if (!digits || digits > 3 || (cause + digits < end && !strchr("; \t,", cause[digits]))) return;
    char line[64];
    snprintf(line, sizeof(line), "dada sip cause %s %.*s\n", protocol, (int)digits, cause);
    (void)write(STDERR_FILENO, line, strlen(line));
}

/* A direction in P-Early-Media describes authorization. The SDP direction
 * belongs to its own media section. Never infer either from RTP silence. */
static void
forward_media_direction(const char *message)
{
	static const char *const directions[] = { "sendrecv", "sendonly", "recvonly", "inactive" };
	bool audio = false;
	for (const char *p = message; *p; ) {
		p += strspn(p, " \t\r\n");
		const char *end = p + strcspn(p, "\r\n");
		const char *value = NULL;
		const char *kind = NULL;
		if (!strncasecmp(p, "P-Early-Media:", 14)) {
			kind = "early";
			value = p + 14;
			value += strspn(value, " \t");
		} else if (!strncasecmp(p, "m=", 2)) {
			audio = !strncasecmp(p, "m=audio ", 8);
			if (audio && p[8] == '0' && (p + 9 == end || p[9] == ' ')) {
				static const char disabled[] = "dada sip audio disabled\n";
				(void)write(STDERR_FILENO, disabled, sizeof(disabled) - 1);
				audio = false;
			}
		} else if (audio && !strncasecmp(p, "a=", 2)) {
			kind = "audio";
			value = p + 2;
		}
		if (value) {
			size_t length = strcspn(value, ",; \t\r\n");
			for (size_t i = 0; i < sizeof(directions) / sizeof(directions[0]); ++i) {
				if (length != strlen(directions[i]) || strncasecmp(value, directions[i], length)) continue;
				char line[48];
				snprintf(line, sizeof(line), "dada sip %s %s\n", kind, directions[i]);
				(void)write(STDERR_FILENO, line, strlen(line));
				break;
			}
		}
		p = end;
	}
}

static void
forward_call_event(const char *message)
{
	forward_sip_reason(message);
	if (strcasestr(message, "P-Early-Media:") || strcasestr(message, "m=audio "))
		forward_media_direction(message);
	if (forward_sip(message)) return;
	static const char *const keys[] = {
		"dial", "outgoing", "IMS", "VoLTE", "VoNR", "VoPS", "mmtel",
		"SIP/2.0 ", "SIP response code=", "SIP status code: ", "sipcode=",
		"FromIpT(", "Disconnected ", "CallRedial:", "MediaError", "RTPManager::stackError",
		"qosFlowAdded:", "qosFlowRemoved:", "qos status -----", "notifyDedicatedBearer",
		"INVITE timed out", "MediaTimeout", "Media Start Failure", "LocalSocketError",
		"InviteTimeout", "MediaHeartbeatTimeout", "Media hold heartbeat timeout", "AVConferencedCrash",
		"rejection from the network", "AppleIPAppenderInterface not ready", "precondition failed",
		"sending CANCEL", "received CANCEL", "sending BYE", "received BYE",
		"PDP", "APN", "call failed", "call ended", "call denied", "disconnect cause",
		"activation", "postpon", "bb activated", "baseband activated", "camp only",
		"data-only attached", "cellular data", "personality", "provisioned",
		"card provisioning", "service provisioning", "data attached", "data is not",
		"netAvailable=", "CallDeny", "CallFail", "Call end:", "call cause", "data disabled",
		"activat", "data network", "data mode", "datamode", "data bearer", "data plan",
		"data settings", "datasettings", "data connection", "dataconnection", "data context",
		"datacontext", "dataattached", "data service", "dataservice", "nesession",
		"neconfiguration", "data is", "inhomecountry", "roaming info", "connectionmask",
		"radio is not ready", "no settings", "context is not assigned", "errorcode=-3"
	};
	for (size_t i = 0; i < sizeof(keys) / sizeof(keys[0]); ++i) {
		if (strcasestr(message, keys[i])) {
			(void)write(STDERR_FILENO, message, strnlen(message, 3072));
			return;
		}
	}
}

static void
watch_telephony(void)
{
	dada_set_hook_t set_hook = dlsym(RTLD_DEFAULT, "os_log_set_hook");
	copy_message = dlsym(RTLD_DEFAULT, "os_log_copy_message_string");
	if (!set_hook || !copy_message) return;
	previous = set_hook(OS_LOG_TYPE_DEFAULT, ^(os_log_type_t type, dada_log_message_t message) {
		if (previous) previous(type, message);
		char *text = copy_message(message);
		if (text) {
			forward_call_event(text);
			free(text);
		}
	});
	static const char marker[] = "IMS log interface enabled\n";
	(void)write(STDERR_FILENO, marker, sizeof(marker) - 1);
}

__attribute__((constructor)) static void
dada_call_stderr(void)
{
	const char *name = getprogname();
	const char *path;
	if (name && !strcmp(name, "CommCenter")) {
		path = "/dev/dada-cc-log";
	} else if (name && !strcmp(name, "callservicesd")) {
		path = "/dev/dada-calls-log";
	} else {
		return;
	}

	int fd = open(path, O_WRONLY | O_NOFOLLOW | O_CLOEXEC);
	if (fd < 0) return;
	if (fd != STDERR_FILENO) {
		int result = dup2(fd, STDERR_FILENO);
		close(fd);
		if (result < 0) return;
	}
	(void)fcntl(STDERR_FILENO, F_SETFD, FD_CLOEXEC);
	static const char marker[] = "telephony log connected\n";
	(void)write(STDERR_FILENO, marker, sizeof(marker) - 1);
	watch_telephony();
}
