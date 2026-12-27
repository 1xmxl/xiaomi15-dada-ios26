DRIVER_SHA = 'ec84fc77485cc1a6902d574ab1489d8cd290aa49f8f7ff411185b618c6217592'
NOTIFIER_SHA = 'ded80c212a83451e68798d5892a419cb2ffb68dcbcf7f22959b3d8321decbe3a'


def driver_source(source, replace_once):
    def change(before, after):
        nonlocal source
        source = replace_once(source, before, after)

    change('static uint64_t written_frames, wrote_us, rest_until_us;',
           '''static uint64_t written_frames, wrote_us, rest_until_us;
static bool stream_online;
extern void MiniAHSFirmwareReadyNotifierStart(void);
extern void MiniAHSFirmwareReadyNotifierStop(void);''')
    change('int16_t samples[256];\n\tint error = 0;', '''int16_t samples[256];
	int error = 0;
	if (!__atomic_load_n(&stream_online, __ATOMIC_ACQUIRE)) {
		return ENXIO;
	}''')
    change('''	int major = cdevsw_add(-1, &haptic_cdevsw);

	if (major < 0 || devfs_make_node(makedev(major, 0), DEVFS_CHAR, UID_ROOT, GID_WHEEL, 0666, "redwood-haptic") == NULL) {
		say("haptic: /dev/redwood-haptic cannot be made\\n");
		return;
	}
	{
		extern void MiniAHSFirmwareReadyNotifierStart(void);
		MiniAHSFirmwareReadyNotifierStart();
	}
	stream_init(&stream, vmax_ios_mv);''', '''	int major = cdevsw_add(-1, &haptic_cdevsw);
	if (major < 0) {
		say("haptic: no character device slot\\n");
		return;
	}
	stream_init(&stream, vmax_ios_mv);
	__atomic_store_n(&stream_online, true, __ATOMIC_RELEASE);
	void *node = devfs_make_node(makedev(major, 0), DEVFS_CHAR, UID_ROOT, GID_WHEEL, 0666, "redwood-haptic");
	if (node == NULL) {
		__atomic_store_n(&stream_online, false, __ATOMIC_RELEASE);
		(void)cdevsw_remove(major, &haptic_cdevsw);
		say("haptic: /dev/redwood-haptic cannot be made\\n");
		return;
	}
	MiniAHSFirmwareReadyNotifierStart();''')
    change('next = now + LRA_PERIOD_US;', 'next = now + driving_us;')
    change('next = (waiting ? now : next) + LRA_PERIOD_US;', 'next = (waiting ? now : next) + driving_us;')
    change('stop = stop_asked || (state == QUIET && queued == 0 && !burst && stream.burst);',
           'stop = stop_asked || (state == QUIET && queued == 0 && !burst &&\n'
           '\t\t    (stream.burst || stream_queued(&stream) != 0));')
    change('''	say("haptic: the motor is given up on (%u streams played, %u cut at %u ms)\\n", streams, capped, HAPTIC_MAX_MS);''',
           '''	__atomic_store_n(&stream_online, false, __ATOMIC_RELEASE);
	devfs_remove(node);
	if (!leaving) {
		MiniAHSFirmwareReadyNotifierStop();
	}
	say("haptic: the motor is given up on (%u streams played, %u cut at %u ms)\\n", streams, capped, HAPTIC_MAX_MS);''')
    change('if (level != 4 || broken || !configured) {', 'if (!__atomic_load_n(&stream_online, __ATOMIC_ACQUIRE)) {')
    return source


def notifier_source(source, replace_once):
    source = replace_once(source, 'extern "C" void\nMiniAHSFirmwareReadyNotifierStart(void)',
                          'static AHSFirmwareReadyNotifier *haptic_notifier;\n\n'
                          'extern "C" void\nMiniAHSFirmwareReadyNotifierStart(void)')
    source = replace_once(source, '\tstatic bool started;\n\tif (started) {', '\tif (haptic_notifier != NULL) {')
    return replace_once(source, '''	if (notifier->start(resources)) {
		started = true;
	} else {
		notifier->detach(resources);
	}
	notifier->release();
}''', '''	if (notifier->start(resources)) {
		haptic_notifier = notifier;
		return;
	}
	notifier->detach(resources);
	notifier->release();
}

extern "C" void
MiniAHSFirmwareReadyNotifierStop(void)
{
	if (haptic_notifier != NULL) {
		haptic_notifier->terminate();
		OSSafeReleaseNULL(haptic_notifier);
		IOLog("AHSFirmwareReadyNotifier: withdrawn after haptic driver exit\\n");
	}
}''')
