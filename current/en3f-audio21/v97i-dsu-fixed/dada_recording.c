/* 23G90: Dada has one physical mic. Prefer the regular recording engine
 * in Voice Memos and trace a bounded set of audio session transitions. */
#include <dlfcn.h>
#include <fcntl.h>
#include <os/log.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

typedef struct os_log_message_s *message_t;
typedef void (^observer_t)(os_log_type_t, message_t);
typedef observer_t (*install_observer_t)(os_log_type_t, observer_t);
static observer_t previous;
static char *(*copy_message)(message_t);
static int console_fd = -1;
static const char *source;

static void
report_event(const char *event)
{
	char line[96];
	int n = snprintf(line, sizeof(line), "D122 %s event=%s\n", source, event);
	if (n > 0 && (size_t)n < sizeof(line)) (void)write(console_fd, line, (size_t)n);
}

static void
recording_event(const char *text)
{
	static const struct { const char *match, *name; } events[] = {
		{ "could not get input device", "input_missing" },
		{ "Routing is not supported", "route_failed" },
		{ "failed to start recording error", "start_failed" },
		{ "Failed to create recording with error", "create_failed" },
		{ "Failed to move recording into Recordings directory", "save_failed" },
		{ "Capture session recorder failed", "capture_failed" },
		{ "Failed to create converter", "converter_failed" },
		{ "AVAudioEngine inputNode threw exception", "input_node_failed" },
		{ "error setting preferred input orientation", "orientation_failed" },
		{ "Recording engine started", "engine_started" },
		{ "recording started at time", "started" },
		{ "Recording Stopped", "stopped" },
		{ "Setting input data sources on device", "input_select" },
		{ "Recording permission denied", "permission_denied" },
		{ "microphone access denied", "permission_denied" },
		{ "Spatial capture preferred", "spatial_requested" },
	};
	static unsigned counts[sizeof(events) / sizeof(events[0])];
	for (size_t i = 0; i < sizeof(events) / sizeof(events[0]); ++i) {
		if (!strcasestr(text, events[i].match)) continue;
		if (__atomic_fetch_add(&counts[i], 1, __ATOMIC_RELAXED) < 12) report_event(events[i].name);
		break;
	}
}

static int
prefer_standard_recording(void)
{
	const char *old = getenv("FEATUREFLAGS_DISABLED");
	const char *flag = "VoiceMemos/SpatialAudioCapture";
	if (!old || !*old) return setenv("FEATUREFLAGS_DISABLED", flag, 1);
	if (strstr(old, flag)) return 0;
	char *updated = NULL;
	if (asprintf(&updated, "%s:%s", old, flag) < 0) return -1;
	int status = setenv("FEATUREFLAGS_DISABLED", updated, 1);
	free(updated);
	return status;
}

__attribute__((constructor)) static void
recording_setup(void)
{
	const char *name = getprogname();
	if (!name) return;
	int status = 0;
	if (!strcmp(name, "VoiceMemos")) {
		source = "memos";
		status = prefer_standard_recording();
	} else if (!strcmp(name, "audiomxd")) {
		source = "mixer";
	} else return;
	console_fd = open("/dev/console", O_WRONLY | O_NONBLOCK | O_CLOEXEC);
	if (console_fd < 0) return;
	report_event(status ? "preference_failed" : "loaded");
	install_observer_t install = dlsym(RTLD_DEFAULT, "os_log_set_hook");
	copy_message = dlsym(RTLD_DEFAULT, "os_log_copy_message_string");
	if (!install || !copy_message) return;
	os_log_type_t level = !strcmp(name, "audiomxd") ? OS_LOG_TYPE_ERROR : OS_LOG_TYPE_DEFAULT;
	previous = install(level, ^(os_log_type_t type, message_t message) {
		if (previous) previous(type, message);
		char *text = copy_message(message);
		if (text) {
			recording_event(text);
			free(text);
		}
	});
}
