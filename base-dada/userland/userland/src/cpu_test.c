/*
 * How many processors the kernel has, and whether they really work at the same time: a fixed
 * amount of arithmetic on one thread, then the same on each of as many threads as there are
 * processors (two at least), and how much processor time the threads were given between
 * them while that took: with one processor never more than the time that passed, with
 * several of them free several times as much.
 *
 * usage: cpu_test [SECONDS [THREADS]]    without an argument only the numbers; with one, wait that long
 *                             (for a moment when the system is quiet) and then do the work
 */
#ifdef __ANDROID__
#define _GNU_SOURCE
#else
#include <mach/mach_time.h>
#endif
#include <pthread.h>
#include <stdint.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/resource.h>
#ifdef __ANDROID__
#include <sched.h>
#include <time.h>
#else
#include <sys/sysctl.h>
#endif
#include <unistd.h>

#define ROUNDS  60000000ULL
#define MOST    16

static int
number(const char *name)
{
#ifdef __ANDROID__
	return (int)sysconf(strcmp(name, "hw.activecpu") == 0 ? _SC_NPROCESSORS_ONLN : _SC_NPROCESSORS_CONF);
#else
	int value = -1;
	size_t size = sizeof(value);

	sysctlbyname(name, &value, &size, NULL, 0);
	return value;
#endif
}

static uint64_t
milliseconds(void)
{
#ifdef __ANDROID__
	struct timespec now;
	clock_gettime(CLOCK_MONOTONIC, &now);
	return (uint64_t)now.tv_sec * 1000 + now.tv_nsec / 1000000;
#else
	static mach_timebase_info_data_t timebase;

	if (timebase.denom == 0) {
		mach_timebase_info(&timebase);
	}
	return mach_absolute_time() * timebase.numer / timebase.denom / 1000000;
#endif
}

/* The processor time this process has used so far, in milliseconds. */
static uint64_t
used(void)
{
	struct rusage usage;

	getrusage(RUSAGE_SELF, &usage);
	return (uint64_t)(usage.ru_utime.tv_sec + usage.ru_stime.tv_sec) * 1000 +
	       (uint64_t)(usage.ru_utime.tv_usec + usage.ru_stime.tv_usec) / 1000;
}

/* The work; says which processor it found itself on at the end. */
static void *
work(void *arg)
{
	volatile uint64_t sum = 0;

	for (uint64_t i = 0; i < ROUNDS; i++) {
		sum += i * i;
	}
#ifdef __ANDROID__
	*(int *)arg = sched_getcpu();
#else
	size_t cpu = 0;
	pthread_cpu_number_np(&cpu);
	*(int *)arg = (int)cpu;
#endif
	return NULL;
}

int
main(int argc, char **argv)
{
	int active = number("hw.activecpu"), threads = active < 2 ? 2 : active > MOST ? MOST : active;
	int where[MOST];
	uint32_t seen = 0;
	pthread_t thread[MOST];
	uint64_t start, alone, together, spent;

	if (argc > 3) {
		fprintf(stderr, "usage: %s [SECONDS [THREADS]]\n", argv[0]);
		return 2;
	}
	if (argc == 3) {
		char *end;
		long requested = strtol(argv[2], &end, 10);
		if (*end || requested < 2 || requested > MOST) {
			fprintf(stderr, "THREADS must be between 2 and %d\n", MOST);
			return 2;
		}
		threads = (int)requested;
	}
	if (argc > 1) {
		sleep((unsigned)atoi(argv[1]));
	}
	printf("cpu_test: hw.ncpu %d, hw.activecpu %d, hw.physicalcpu %d, hw.logicalcpu %d\n", number("hw.ncpu"),
	    number("hw.activecpu"), number("hw.physicalcpu"), number("hw.logicalcpu"));
	if (argc < 2) {
		return 0;
	}

	start = milliseconds();
	work(&where[0]);
	alone = milliseconds() - start;

	start = milliseconds();
	spent = used();
	for (int i = 0; i < threads; i++) {
		if (pthread_create(&thread[i], NULL, work, &where[i]) != 0) {
			fprintf(stderr, "failed creating thread %d\n", i);
			return 2;
		}
	}
	for (int i = 0; i < threads; i++) {
		pthread_join(thread[i], NULL);
		if (where[i] >= 0 && where[i] < 32)
			seen |= UINT32_C(1) << where[i];
	}
	spent = used() - spent;
	together = milliseconds() - start;
	if (together == 0) {
		together = 1;
	}

	printf("cpu_test: one thread took %" PRIu64 " ms; %d threads at once took %" PRIu64 " ms and were given %" PRIu64 " ms of processor time: "
	    "%" PRIu64 ".%" PRIu64 " processors at work, seen on", alone, threads, together, spent, spent / together, spent * 10 / together % 10);
	for (int cpu = 0; cpu < 32; cpu++) {
		if (seen & (UINT32_C(1) << cpu)) {
			printf(" %d", cpu);
		}
	}
	printf("\n");
	return 0;
}
