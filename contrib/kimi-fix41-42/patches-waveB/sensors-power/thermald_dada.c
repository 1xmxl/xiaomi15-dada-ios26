/*
 * thermald (Wave B, dada/SM8750): forwards kernel thermal pressure level to Darwin
 * via com.apple.system.thermalpressurelevel (adapted from pandora-ios/userland/userland/src/thermald.c).
 *
 * Unlike pandora-ios (kern.hakios.thermal*), dada's hakios_dada_cpu.c exports:
 *   - kern.redwood.thermal_running  (RW, default 0: opt-in to avoid 1 Hz dark standby wakeup)
 *   - kern.redwood.thermal_pressure (RD, 0..4: nominal..sleeping)
 *   - kern.redwood.thermal          (RD, string summary for `thermald show`)
 * This build checks kern.redwood.* first and falls back to kern.hakios.*.
 */
#include <notify.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/sysctl.h>
#include <unistd.h>

#define PRESSURE_NAME   "com.apple.system.thermalpressurelevel"
#define POLL_US         1000000

static const char *const level_names[] = { "nominal", "moderate", "heavy", "trapping", "sleeping" };

static int
sysctl_int_pair(const char *primary, const char *fallback, int *out)
{
	size_t len = sizeof(*out);
	if (sysctlbyname(primary, out, &len, NULL, 0) == 0 && len == sizeof(*out)) {
		return 0;
	}
	len = sizeof(*out);
	if (sysctlbyname(fallback, out, &len, NULL, 0) == 0 && len == sizeof(*out)) {
		return 0;
	}
	return -1;
}

static int
kernel_level(void)
{
	int level = -1, running = 0;

	if (sysctl_int_pair("kern.redwood.thermal_running", "kern.hakios.thermal_running", &running) != 0 || !running) {
		return -1;
	}
	if (sysctl_int_pair("kern.redwood.thermal_pressure", "kern.hakios.thermal_pressure", &level) != 0) {
		return -1;
	}
	return level;
}

static int
show(void)
{
	static char text[4096];
	size_t len = sizeof(text);

	if (sysctlbyname("kern.redwood.thermal", text, &len, NULL, 0) != 0) {
		len = sizeof(text);
		if (sysctlbyname("kern.hakios.thermal", text, &len, NULL, 0) != 0) {
			printf("thermald: this kernel has no thermal service\n");
			return 1;
		}
	}
	fputs(text, stdout);
	return 0;
}

static void
post(int token, int level)
{
	uint32_t status = notify_set_state(token, (uint64_t)level);

	if (status != NOTIFY_STATUS_OK) {
		printf("thermald: notify_set_state: %u\n", status);
	}
	status = notify_post(PRESSURE_NAME);
	if (status != NOTIFY_STATUS_OK) {
		printf("thermald: notify_post: %u\n", status);
	}
}

static int
serve(void)
{
	int token, last = -1, level = kernel_level();

	if (level < 0) {
		printf("thermald: thermal forwarding disabled (kern.redwood.thermal_running=0 or missing)\n");
		return 0;
	}
	if (notify_register_check(PRESSURE_NAME, &token) != NOTIFY_STATUS_OK) {
		printf("thermald: cannot register %s\n", PRESSURE_NAME);
		return 1;
	}
	printf("thermald: passing kernel thermal pressure to Darwin (%s)\n", PRESSURE_NAME);
	for (;;) {
		level = kernel_level();
		if (level >= 0 && level != last) {
			post(token, level);
			printf("thermald: pressure %s (%d)%s\n", level <= 4 ? level_names[level] : "?", level,
			    level >= 2 ? ": the cores are being slowed down" : "");
			fflush(stdout);
			last = level;
		}
		usleep(POLL_US);
	}
}

int
main(int argc, char **argv)
{
	if (argc > 1 && strcmp(argv[1], "show") == 0) {
		return show();
	}
	if (argc > 1 && strcmp(argv[1], "level") == 0) {
		int level = kernel_level();
		printf("%d %s\n", level, level >= 0 && level <= 4 ? level_names[level] : "disabled/no thermal service");
		return level < 0;
	}
	return serve();
}
