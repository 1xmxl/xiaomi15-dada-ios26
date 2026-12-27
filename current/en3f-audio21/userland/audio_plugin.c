/*
 * RedwoodAudio.driver: the output device of iOS on this machine.
 *
 * Audio devices reach the audio server's hardware layer (the "HAL" of CoreAudio, inside
 * mediaserverd) in two ways: kernel drivers through IOAudio2 -- that is how an iPhone's own
 * speaker, codec and microphones arrive, and none of it exists here -- and plug-ins in
 * /System/Library/Audio/Plug-Ins/HAL, which is how Bluetooth, AirPlay, CarPlay and USB audio
 * arrive. This is such a plug-in. Its interface is the one macOS documents for user-space
 * audio drivers (AudioServerPlugIn: a CFPlugIn with one COM-style table of functions; the HAL
 * asks for objects and their properties, then runs the I/O); the iOS SDK has no header for it,
 * so what is needed of it is declared below.
 *
 * Above the HAL sits the virtual audio device (/Library/Audio/Plug-Ins/HAL/VirtualAudio.plugin),
 * through which everything in iOS is routed. It knows an iPhone's own devices by their names
 * (their UIDs) and makes a port of each: "Speaker" becomes the speaker port, the route an iPhone
 * with nothing plugged in plays through, with a volume, the volume display and the place in
 * Control Center that go with it. So this presents four devices under those names:
 *
 *   "Speaker"   a stereo output whose samples are written to /dev/redwood-audio, where the
 *               kernel takes them to whatever can play them (see sys/redwood_audio.h), and a
 *               stereo input that is always silent (on an iPhone: what the amplifiers measure)
 *   "Receiver"  the mono earpiece, routed to the top amplifier by the Dada feeder.
 *   "Hawking"   one silent input and nothing else. The virtual audio device will not build the
 *               speaker route without a second virtual device of its own (its type 'vhaw', a
 *               mandatory companion of the default one in the iPhone X's routing tables) whose
 *               only port is this input; without it everything stays on the null port.
 *   "Actuator"  one output of two channels (downmixed to the louder one for the motor): the
 *               iPhone's Taptic Engine, on which iOS plays its haptics as waveforms (through the
 *               chain 'd22_actuator_general'); its samples go to the kernel's motor driver,
 *               /dev/redwood-haptic (see actuator_write()). Two channels and the HAL properties
 *               below are what VirtualAudio's ActuatorSettingsFactory_Aspen (V53 / AID8021) needs
 *               before it routes Haptic 2.0 to this device.
 *   "Codec"     four logical input channels for VirtualAudio's play-and-record routes. Dada's
 *               /dev/redwood-mic supplies the main analog microphone (dadamic=3) while open.
 *
 * CoreAudio's own null device ("Null_Device", described in the framework's Info.plist, playing
 * into nowhere) stays as it is: it is the only device the virtual audio device takes while it
 * starts, and ours are taken a moment later, when it says it allows all devices.
 *
 * What is played through the speaker port passes the iPhone X's chain of effects for its own
 * speakers first ('d22_speaker_general', from /Library/Audio/Tunings/D22: equalisers,
 * compressors, speaker protection), at the volume iOS has set.
 *
 * The device has no clock but the system's: it claims to play exactly REDWOOD_AUDIO_RATE frames
 * a second of mach_absolute_time(), and the HAL's I/O thread paces itself by that.
 *
 * The speaker's output has a volume control, as the iPhone's own speaker has: what is set on it
 * goes to the kernel (ioctl REDWOOD_AUDIO_SET_VOLUME), which sets the amplifiers' level by it -- on
 * the phone, so far under the loudest it allows. Its scale is 48 dB in a straight line of
 * decibels, 3 dB for each of iOS's sixteen steps; 0 is silence. What iOS does with it (the phone,
 * 15 October): the virtual audio device sets it once, to its top (0 dB), when it takes the
 * device, and leaves it there -- its routing tables keep the iPhone X's speaker in software volume
 * mode, so the volume buttons and Control Center scale the samples themselves, and at 0 what is
 * written is silence (on which the kernel keeps the amplifiers off).
 */
#include <CoreFoundation/CoreFoundation.h>
#include <CoreFoundation/CFPlugInCOM.h>
#include <CoreAudioTypes/CoreAudioTypes.h>
#include <dlfcn.h>
#include <errno.h>
#include <execinfo.h>
#include <fcntl.h>
#include <stdint.h>
#include <math.h>
#include <sys/ioctl.h>
#include <mach/mach_time.h>
#include <pthread.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

#include "redwood_audio.h"
#include "dada_audio_route.h"
#include "dada_echo.h"

/* ---- the AudioServerPlugIn interface (macOS: CoreAudio/AudioServerPlugIn.h, AudioHardwareBase.h) ---- */

typedef UInt32 AudioObjectID;
typedef struct {
	UInt32 mSelector, mScope, mElement;
} AudioObjectPropertyAddress;
typedef struct {
	AudioStreamBasicDescription mFormat;
	AudioValueRange mSampleRateRange;
} AudioStreamRangedDescription;
typedef struct {
	UInt32 mClientID;
	pid_t mProcessID;
	Boolean mIsNativeEndian;
	CFStringRef mBundleID;
} AudioServerPlugInClientInfo;
typedef struct {
	UInt64 mIOCycleCounter;
	UInt32 mNominalIOBufferFrameSize;
	AudioTimeStamp mCurrentTime, mInputTime, mOutputTime;
	Float64 mMasterHostTicksPerFrame, mDeviceHostTicksPerFrame;
} AudioServerPlugInIOCycleInfo;

typedef struct AudioServerPlugInHostInterface AudioServerPlugInHostInterface;
typedef const AudioServerPlugInHostInterface *AudioServerPlugInHostRef;
struct AudioServerPlugInHostInterface {
	OSStatus (*PropertiesChanged)(AudioServerPlugInHostRef, AudioObjectID, UInt32, const AudioObjectPropertyAddress *);
	OSStatus (*CopyFromStorage)(AudioServerPlugInHostRef, CFStringRef, CFPropertyListRef *);
	OSStatus (*WriteToStorage)(AudioServerPlugInHostRef, CFStringRef, CFPropertyListRef);
	OSStatus (*DeleteFromStorage)(AudioServerPlugInHostRef, CFStringRef);
	OSStatus (*RequestDeviceConfigurationChange)(AudioServerPlugInHostRef, AudioObjectID, UInt64, void *);
};

typedef struct AudioServerPlugInDriverInterface AudioServerPlugInDriverInterface;
typedef AudioServerPlugInDriverInterface **AudioServerPlugInDriverRef;
struct AudioServerPlugInDriverInterface {
	void *_reserved;
	HRESULT (*QueryInterface)(void *, REFIID, LPVOID *);
	ULONG (*AddRef)(void *);
	ULONG (*Release)(void *);
	OSStatus (*Initialize)(AudioServerPlugInDriverRef, AudioServerPlugInHostRef);
	OSStatus (*CreateDevice)(AudioServerPlugInDriverRef, CFDictionaryRef, const AudioServerPlugInClientInfo *, AudioObjectID *);
	OSStatus (*DestroyDevice)(AudioServerPlugInDriverRef, AudioObjectID);
	OSStatus (*AddDeviceClient)(AudioServerPlugInDriverRef, AudioObjectID, const AudioServerPlugInClientInfo *);
	OSStatus (*RemoveDeviceClient)(AudioServerPlugInDriverRef, AudioObjectID, const AudioServerPlugInClientInfo *);
	OSStatus (*PerformDeviceConfigurationChange)(AudioServerPlugInDriverRef, AudioObjectID, UInt64, void *);
	OSStatus (*AbortDeviceConfigurationChange)(AudioServerPlugInDriverRef, AudioObjectID, UInt64, void *);
	Boolean (*HasProperty)(AudioServerPlugInDriverRef, AudioObjectID, pid_t, const AudioObjectPropertyAddress *);
	OSStatus (*IsPropertySettable)(AudioServerPlugInDriverRef, AudioObjectID, pid_t, const AudioObjectPropertyAddress *, Boolean *);
	OSStatus (*GetPropertyDataSize)(AudioServerPlugInDriverRef, AudioObjectID, pid_t, const AudioObjectPropertyAddress *, UInt32,
	    const void *, UInt32 *);
	OSStatus (*GetPropertyData)(AudioServerPlugInDriverRef, AudioObjectID, pid_t, const AudioObjectPropertyAddress *, UInt32,
	    const void *, UInt32, UInt32 *, void *);
	OSStatus (*SetPropertyData)(AudioServerPlugInDriverRef, AudioObjectID, pid_t, const AudioObjectPropertyAddress *, UInt32,
	    const void *, UInt32, const void *);
	OSStatus (*StartIO)(AudioServerPlugInDriverRef, AudioObjectID, UInt32);
	OSStatus (*StopIO)(AudioServerPlugInDriverRef, AudioObjectID, UInt32);
	OSStatus (*GetZeroTimeStamp)(AudioServerPlugInDriverRef, AudioObjectID, UInt32, Float64 *, UInt64 *, UInt64 *);
	OSStatus (*WillDoIOOperation)(AudioServerPlugInDriverRef, AudioObjectID, UInt32, UInt32, Boolean *, Boolean *);
	OSStatus (*BeginIOOperation)(AudioServerPlugInDriverRef, AudioObjectID, UInt32, UInt32, UInt32,
	    const AudioServerPlugInIOCycleInfo *);
	OSStatus (*DoIOOperation)(AudioServerPlugInDriverRef, AudioObjectID, AudioObjectID, UInt32, UInt32, UInt32,
	    const AudioServerPlugInIOCycleInfo *, void *, void *);
	OSStatus (*EndIOOperation)(AudioServerPlugInDriverRef, AudioObjectID, UInt32, UInt32, UInt32,
	    const AudioServerPlugInIOCycleInfo *);
};

#define kAudioServerPlugInTypeUUID CFUUIDGetConstantUUIDWithBytes(NULL, 0x44, 0x3A, 0xBA, 0xB8, 0xE7, 0xB3, 0x49, 0x1A, \
	    0xB9, 0x85, 0xBE, 0xB9, 0x18, 0x70, 0x30, 0xDB)
#define kAudioServerPlugInDriverInterfaceUUID CFUUIDGetConstantUUIDWithBytes(NULL, 0xEE, 0xA5, 0x77, 0x3D, 0xCC, 0x43, \
	    0x49, 0xF1, 0x8E, 0x00, 0x8F, 0x96, 0xE7, 0xD2, 0x3B, 0x17)

enum {
	kAudioHardwareUnknownPropertyError = 'who?', kAudioHardwareBadPropertySizeError = '!siz',
	kAudioHardwareIllegalOperationError = 'nope', kAudioHardwareBadObjectError = '!obj',
	kAudioHardwareUnsupportedOperationError = 'unop', kAudioDeviceUnsupportedFormatError = '!dat',

	kAudioObjectPropertyScopeGlobal = 'glob', kAudioObjectPropertyScopeInput = 'inpt', kAudioObjectPropertyScopeOutput = 'outp',

	kAudioObjectClassID = 'aobj', kAudioPlugInClassID = 'aplg', kAudioDeviceClassID = 'adev', kAudioStreamClassID = 'astr',

	kAudioObjectPropertyBaseClass = 'bcls', kAudioObjectPropertyClass = 'clas', kAudioObjectPropertyOwner = 'stdv',
	kAudioObjectPropertyName = 'lnam', kAudioObjectPropertyManufacturer = 'lmak', kAudioObjectPropertyOwnedObjects = 'ownd',

	kAudioPlugInPropertyBoxList = 'box#', kAudioPlugInPropertyTranslateUIDToBox = 'uidb',
	kAudioPlugInPropertyDeviceList = 'dev#', kAudioPlugInPropertyTranslateUIDToDevice = 'uidd',
	kAudioPlugInPropertyResourceBundle = 'rsrc',

	kAudioDevicePropertyDeviceUID = 'uid ', kAudioDevicePropertyModelUID = 'muid', kAudioDevicePropertyTransportType = 'tran',
	kAudioDevicePropertyRelatedDevices = 'akin', kAudioDevicePropertyClockDomain = 'clkd',
	kAudioDevicePropertyDeviceIsAlive = 'livn', kAudioDevicePropertyDeviceIsRunning = 'goin',
	kAudioDevicePropertyDeviceCanBeDefaultDevice = 'dflt', kAudioDevicePropertyDeviceCanBeDefaultSystemDevice = 'sflt',
	kAudioDevicePropertyLatency = 'ltnc', kAudioDevicePropertyStreams = 'stm#', kAudioObjectPropertyControlList = 'ctrl',
	kAudioDevicePropertySafetyOffset = 'saft', kAudioDevicePropertyNominalSampleRate = 'nsrt',
	kAudioDevicePropertyAvailableNominalSampleRates = 'nsr#', kAudioDevicePropertyIsHidden = 'hidn',
	kAudioDevicePropertyPreferredChannelsForStereo = 'dch2', kAudioDevicePropertyZeroTimeStampPeriod = 'ring',
	kAudioDevicePropertyDataSource = 'ssrc', kAudioDevicePropertyDataSources = 'ssc#',
	kAudioDevicePropertyMute = 'mute', kAudioDevicePropertyVolumeDecibels = 'vold',
	kAudioDevicePropertyClockAlgorithm = 'clok', kAudioDevicePropertyClockIsStable = 'cstb',
	kAudioDeviceClockAlgorithmRaw = 'raww', PORT_TYPE_ACTUATOR = 'pact',
	PROP_DEVICE_SISO = 'siso', PROP_DEVICE_ACCS = 'accs', PROP_DEVICE_EXSM = 'exsm',
	PROP_DEVICE_DRTE = 'drte', PROP_DEVICE_AUTO = 'auto',
	kAudioSelectorControlClassID = 'slct', kAudioDataSourceControlClassID = 'dsrc',
	kAudioSelectorControlPropertyCurrentItem = 'scci', kAudioSelectorControlPropertyAvailableItems = 'scai',
	kAudioSelectorControlPropertyItemName = 'scin', kAudioSelectorControlPropertyItemKind = 'clkk',

	kAudioStreamPropertyIsActive = 'sact', kAudioStreamPropertyDirection = 'sdir', kAudioStreamPropertyTerminalType = 'term',
	kAudioStreamPropertyStartingChannel = 'schn', kAudioStreamPropertyLatency = 'ltnc',
	kAudioStreamPropertyVirtualFormat = 'sfmt', kAudioStreamPropertyAvailableVirtualFormats = 'sfma',
	kAudioStreamPropertyPhysicalFormat = 'pft ', kAudioStreamPropertyAvailablePhysicalFormats = 'pfta',

	kAudioStreamTerminalTypeSpeaker = 'spkr', kAudioStreamTerminalTypeMicrophone = 'micr',

	kAudioServerPlugInIOOperationReadInput = 'read', kAudioServerPlugInIOOperationWriteMix = 'rite',

	kAudioLevelControlClassID = 'levl', kAudioVolumeControlClassID = 'vlme',
	kAudioControlPropertyScope = 'cscp', kAudioControlPropertyElement = 'celm',
	kAudioLevelControlPropertyScalarValue = 'lcsv', kAudioLevelControlPropertyDecibelValue = 'lcdv',
	kAudioLevelControlPropertyDecibelRange = 'lcdr', kAudioLevelControlPropertyConvertScalarToDecibels = 'lcsd',
	kAudioLevelControlPropertyConvertDecibelsToScalar = 'lcds',
};

/* ---- the devices ---------------------------------------------------------------------------------- */

/*
 * Object numbers are ours to choose. A device's streams follow it: its output (if it has one),
 * then its input.
 */
enum {
	OBJECT_PLUGIN = 1,
	OBJECT_SPEAKER, OBJECT_SPEAKER_OUTPUT, OBJECT_SPEAKER_INPUT,
	OBJECT_HAWKING, OBJECT_HAWKING_INPUT,
	OBJECT_ACTUATOR, OBJECT_ACTUATOR_OUTPUT,
	OBJECT_CODEC, OBJECT_CODEC_INPUT,
	OBJECT_SPEAKER_VOLUME,          /* the speaker output's volume control */
	OBJECT_CODEC_SOURCE,            /* the codec input's data source control: its microphones */
	OBJECT_RECEIVER, OBJECT_RECEIVER_OUTPUT, OBJECT_RECEIVER_INPUT,
	OBJECT_RECEIVER_VOLUME,
	OBJECT_LAST = OBJECT_RECEIVER_VOLUME
};

#define VOLUME_RANGE_DB         48.0    /* from the loudest the kernel allows down to the quietest step above 0 */

#define CODEC_CHANNELS          4

struct device {
	AudioObjectID object;
	CFStringRef uid;                /* the name the virtual audio device knows it by */
	AudioObjectID output, input;    /* its streams; 0 = none */
	UInt32 output_channels, input_channels;
	/* its clock, running while anybody does I/O */
	unsigned running;               /* how many clients have started I/O */
	UInt64 anchor;                  /* mach_absolute_time() when the first of them did */
	UInt64 periods;                 /* whole timestamp periods since */
	UInt64 zts_calls, zts_gap_last, zts_gap_sum, zts_gap_max;
};

static struct device devices[] = {
	{ .object = OBJECT_SPEAKER, .uid = CFSTR("Speaker"), .output = OBJECT_SPEAKER_OUTPUT, .input = OBJECT_SPEAKER_INPUT,
	  .output_channels = REDWOOD_AUDIO_CHANNELS, .input_channels = 2 },
	{ .object = OBJECT_HAWKING, .uid = CFSTR("Hawking"), .input = OBJECT_HAWKING_INPUT, .input_channels = 1 },
	{ .object = OBJECT_ACTUATOR, .uid = CFSTR("Actuator"), .output = OBJECT_ACTUATOR_OUTPUT, .output_channels = 2 },
	{ .object = OBJECT_CODEC, .uid = CFSTR("Codec"), .input = OBJECT_CODEC_INPUT, .input_channels = CODEC_CHANNELS },
	{ .object = OBJECT_RECEIVER, .uid = CFSTR("Receiver"), .output = OBJECT_RECEIVER_OUTPUT, .input = OBJECT_RECEIVER_INPUT,
	  .output_channels = 1, .input_channels = 1 },
};
#define DEVICES                 (sizeof(devices) / sizeof(devices[0]))

#define TRANSPORT_BUILT_IN      'bltn'
#define MANUFACTURER            CFSTR("redwood")
/* how often a device says where its clock is, in frames: also the largest I/O buffer the HAL will use */
#define TIMESTAMP_PERIOD        16384

static AudioServerPlugInHostRef host;
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static int sink = -1;                   /* /dev/redwood-audio */
static pthread_mutex_t output_lock = PTHREAD_MUTEX_INITIALIZER;
static AudioObjectID active_output;
static struct dada_echo speaker_echo;
static Float32 receiver_volume = 1.0f;
static int32_t receiver_scale = 32768;
static Float64 ticks_per_frame;
static UInt64 written, refused;         /* frames since the speaker's I/O started */
static UInt64 io_first, io_last, io_frames, io_calls;   /* the speaker's I/O: when it began and ended, frames, calls */
static UInt32 io_min, io_max, io_eq, io_more, io_less;   /* frame sizes seen in the calls */
static UInt64 io_gap_last, io_gap_sum, io_gap_max;       /* ticks between calls */
#define IO_TRACE 600
static UInt32 io_trace_frames[IO_TRACE];
static UInt64 io_trace_gaps[IO_TRACE];   /* ticks since the previous call */
static UInt64 io_wr_sum, io_wr_max;      /* ticks spent inside write() */
static int trace_full_done;

static void
io_record(UInt32 frames)
{
	UInt64 now = mach_absolute_time();

	if (io_first == 0) {
		io_first = now;
	}
	if (io_gap_last != 0) {
		UInt64 gap = now - io_gap_last;

		io_gap_sum += gap;
		if (gap > io_gap_max) {
			io_gap_max = gap;
		}
	}
	if (io_calls < IO_TRACE) {
		io_trace_frames[io_calls] = frames;
		io_trace_gaps[io_calls] = io_gap_last != 0 ? now - io_gap_last : 0;
	}
	io_gap_last = now;
	io_last = now;
	io_frames += frames;
	if (io_calls == 0 || frames < io_min) {
		io_min = frames;
	}
	if (frames > io_max) {
		io_max = frames;
	}
	if (frames == 1024) {
		io_eq++;
	} else if (frames > 1024) {
		io_more++;
	} else {
		io_less++;
	}
	io_calls++;
}
static Boolean inactive[OBJECT_LAST + 1];       /* streams the HAL has switched off */
static Float32 volume = 1.0f;           /* the speaker's volume control, 0 to 1 (iOS sets it once it routes there) */

static void
say(const char *format, ...)
{
	char line[256];
	va_list ap;
	int n;

	va_start(ap, format);
	n = vsnprintf(line, sizeof(line), format, ap);
	va_end(ap);
	if (n > (int)sizeof(line) - 1) {
		n = sizeof(line) - 1;
	}
	write(2, line, (size_t)n);
	/* also to the console, where the kernel's log (and so the boot log) keeps it */
	static int console = -2;
	if (console == -2) {
		console = open("/dev/console", O_WRONLY | O_NONBLOCK);
	}
	if (console >= 0) {
		write(console, line, (size_t)n);
	}
}

/* Who calls into this plug-in: the HAL lives in another image of the same process. */
static void
say_backtrace(const char *tag)
{
	static int seen_zts, seen_write;
	void *bt[10];
	int n = backtrace(bt, 10);
	int i;

	if (tag[0] == 'z') {
		if (seen_zts) {
			return;
		}
		seen_zts = 1;
	} else {
		if (seen_write) {
			return;
		}
		seen_write = 1;
	}

	for (i = 0; i < n; i++) {
		uintptr_t a = (uintptr_t)bt[i] & (uintptr_t)0x0000FFFFFFFFFFFFULL;
		Dl_info info;

		if (dladdr((void *)a, &info) && info.dli_fname != NULL) {
			say("redwood: audio: %s bt%d %s + %#llx %s\n", tag, i, info.dli_fname,
			    (unsigned long long)(a - (uintptr_t)info.dli_fbase),
			    info.dli_sname != NULL ? info.dli_sname : "-");
		} else {
			say("redwood: audio: %s bt%d %#llx ?\n", tag, i, (unsigned long long)a);
		}
	}
}

/*
 * CoreAudio takes the host clock as 24 MHz: AudioGetHostClockFrequency() returns that double, and
 * AMCP::IO_Clock divides it by the sample rate for the host ticks a frame. This machine's mach
 * clock runs at the timebase's rate (19.2 MHz), so ask the kernel to put the real rate in its place.
 */
static void
patch_host_clock(void)
{
	struct redwood_host_clock_patch req;
	void *sym = dlsym(RTLD_DEFAULT, "AudioGetHostClockFrequency");
	Dl_info info;

	if (sym == NULL) {
		void *handle = dlopen("/System/Library/Frameworks/CoreAudio.framework/CoreAudio", RTLD_LAZY);

		if (handle != NULL) {
			sym = dlsym(handle, "AudioGetHostClockFrequency");
		}
	}
	if (sym == NULL || dladdr(sym, &info) == 0 || info.dli_fbase == NULL) {
		say("redwood: audio: host clock: CoreAudio not found (symbol %p)\n", sym);
		return;
	}
	req.address = (uint64_t)(uintptr_t)info.dli_fbase + 0x565e68ULL;
	req.expected = 0x4176E36000000000ULL;    /* 24000000.0 */
	req.replacement = 0x41724F8000000000ULL; /* 19200000.0 */
	req.status = 0;
	req.reserved = 0;
	if (sink < 0) {
		say("redwood: audio: host clock: no speaker device to ask\n");
		return;
	}
	if (ioctl(sink, REDWOOD_AUDIO_PATCH_HOST_CLOCK, &req) < 0) {
		say("redwood: audio: host clock: not patched (CoreAudio base %p, address %#llx, status %u, errno %d)\n",
		    info.dli_fbase, (unsigned long long)req.address, req.status, errno);
		return;
	}
	say("redwood: audio: host clock: patched (CoreAudio base %p, address %#llx, status %u)\n",
	    info.dli_fbase, (unsigned long long)req.address, req.status);
}

/* The volume control's scale: a straight line of decibels over VOLUME_RANGE_DB. */
static Float32
scalar_to_db(Float32 scalar)
{
	scalar = scalar < 0 ? 0 : scalar > 1 ? 1 : scalar;
	return (Float32)(-VOLUME_RANGE_DB * (1.0 - scalar));
}

static Float32
db_to_scalar(Float32 db)
{
	Float32 scalar = (Float32)(1.0 + db / VOLUME_RANGE_DB);

	return scalar < 0 ? 0 : scalar > 1 ? 1 : scalar;
}

/* The volume, to the kernel. With the lock held. */
static void
volume_to_kernel(void)
{
	struct redwood_audio_volume v = { (uint32_t)lround(-scalar_to_db(volume) * 8), volume <= 0 };

	if (sink < 0 || ioctl(sink, REDWOOD_AUDIO_SET_VOLUME, &v) < 0) {
		say("redwood: audio: the volume %.3f could not be given to the kernel (%s)\n", volume, strerror(errno));
		return;
	}
	say("redwood: audio: the volume is %.3f: %s%.1f dB under the loudest\n", volume, v.muted ? "silence, " : "",
	    v.below / 8.0);
}

/* The device with this object number, or the one this stream belongs to; NULL = neither. */
static struct device *
device_of(AudioObjectID object)
{
	for (unsigned i = 0; i < DEVICES; i++) {
		if (object == devices[i].object || (object != 0 && (object == devices[i].output || object == devices[i].input))) {
			return &devices[i];
		}
	}
	return NULL;
}

static void
report_echo(void)
{
	if (speaker_echo.blocks) {
		say("D131 AEC blocks=%u resync=%u input=%llu output=%llu\n", speaker_echo.blocks,
		    speaker_echo.resyncs, speaker_echo.input_energy, speaker_echo.output_energy);
	}
}

static bool
volume_control(AudioObjectID object)
{
	return object == OBJECT_SPEAKER_VOLUME || object == OBJECT_RECEIVER_VOLUME;
}

/* Called under lock when HAL starts, stops, or changes stream activity. The
 * receiver takes precedence during overlap. Only one stream writes the DSP. */
static void
select_output(void)
{
	struct device *receiver = device_of(OBJECT_RECEIVER);
	struct device *speaker = device_of(OBJECT_SPEAKER);
	AudioObjectID next = 0;
	if (receiver->running && !inactive[receiver->output]) next = receiver->output;
	else if (speaker->running && !inactive[speaker->output]) next = speaker->output;
	pthread_mutex_lock(&output_lock);
	if (next != active_output) {
		report_echo();
		echo_reset(&speaker_echo);
		uint32_t route = next == OBJECT_RECEIVER_OUTPUT ? DADA_AUDIO_RECEIVER : DADA_AUDIO_SPEAKER;
		if (!next) route = DADA_AUDIO_IDLE;
		if (sink < 0 || ioctl(sink, DADA_AUDIO_SET_ROUTE, &route) < 0) {
			say("D128 HAL route failed stream=%u errno=%d\n", (unsigned)next, errno);
			if (route == DADA_AUDIO_RECEIVER) next = 0;
		}
		active_output = next;
		say("D128 HAL output=%u route=%u\n", (unsigned)next, (unsigned)route);
	}
	pthread_mutex_unlock(&output_lock);
}

/* The one format of a stream: 16-bit samples at REDWOOD_AUDIO_RATE, so many channels. */
static AudioStreamBasicDescription
format_of(AudioObjectID stream)
{
	const struct device *d = device_of(stream);
	UInt32 channels = stream == d->output ? d->output_channels : d->input_channels;

	return (AudioStreamBasicDescription) {
		       .mSampleRate = REDWOOD_AUDIO_RATE, .mFormatID = kAudioFormatLinearPCM,
		       .mFormatFlags = kAudioFormatFlagIsSignedInteger | kAudioFormatFlagIsPacked,
		       .mBytesPerPacket = 2 * channels, .mFramesPerPacket = 1, .mBytesPerFrame = 2 * channels,
		       .mChannelsPerFrame = channels, .mBitsPerChannel = 16,
	};
}

static HRESULT
query_interface(void *driver, REFIID uuid, LPVOID *interface)
{
	CFUUIDRef requested = CFUUIDCreateFromUUIDBytes(NULL, uuid);
	Boolean ours = CFEqual(requested, IUnknownUUID) || CFEqual(requested, kAudioServerPlugInDriverInterfaceUUID);

	CFRelease(requested);
	if (interface == NULL || !ours) {
		return E_NOINTERFACE;
	}
	*interface = driver;            /* one driver, never freed: no counting */
	return S_OK;
}

static ULONG
add_ref(__unused void *driver)
{
	return 1;
}

static ULONG
release(__unused void *driver)
{
	return 1;
}

static void actuator_initialize(void);
static void codec_initialize(void);

static OSStatus
initialize(__unused AudioServerPlugInDriverRef driver, AudioServerPlugInHostRef the_host)
{
	mach_timebase_info_data_t timebase;

	host = the_host;
	mach_timebase_info(&timebase);
	ticks_per_frame = 1e9 * timebase.denom / timebase.numer / REDWOOD_AUDIO_RATE;
	say("redwood: audio: timebase numer %u denom %u, %.4f ticks a frame, mach now %llu\n", (unsigned)timebase.numer,
	    (unsigned)timebase.denom, ticks_per_frame, mach_absolute_time());
	sink = open(REDWOOD_AUDIO_DEVICE, O_WRONLY);
	say("redwood: audio: the speaker is with the HAL (%s: %s)\n", REDWOOD_AUDIO_DEVICE, sink < 0 ? strerror(errno) : "open");
	patch_host_clock();
	actuator_initialize();
	codec_initialize();
	return 0;
}

static OSStatus
create_device(__unused AudioServerPlugInDriverRef driver, __unused CFDictionaryRef description,
    __unused const AudioServerPlugInClientInfo *client, __unused AudioObjectID *object)
{
	return kAudioHardwareUnsupportedOperationError;
}

static OSStatus
destroy_device(__unused AudioServerPlugInDriverRef driver, __unused AudioObjectID object)
{
	return kAudioHardwareUnsupportedOperationError;
}

static OSStatus
device_client(__unused AudioServerPlugInDriverRef driver, __unused AudioObjectID object,
    __unused const AudioServerPlugInClientInfo *client)
{
	return 0;
}

static OSStatus
configuration_change(__unused AudioServerPlugInDriverRef driver, __unused AudioObjectID object, __unused UInt64 action,
    __unused void *info)
{
	return 0;
}

/* A property's value: `size` bytes of it, or a list with nothing in it, or (neither) no such property. */
struct value {
	UInt32 size;
	bool empty;
	bool cf;                        /* the caller owns a reference to the returned CF object */
	union {
		UInt32 words[CODEC_CHANNELS + 1];
		Float64 number;
		Float32 decimal;
		CFTypeRef cf;
		AudioValueRange range;
		AudioStreamBasicDescription format;
		AudioStreamRangedDescription ranged;
	} u;
};

/*
 * Actuator properties required by VirtualAudio's Device_Actuator_Aspen (V53AP / AID8021):
 * VirtualAudio constructs the 'pact' port and routes Haptic 2.0 to "Actuator" once the device
 * presents 2 output channels and answers 'ssrc'/'ssc#'/'mute'/'vold'/'clok'/'cstb'/'siso'/'accs'/
 * 'exsm'/'drte'/'auto'.  (Ported from haotian-hakios kernel-0085; the HAL here is the same
 * VirtualAudio plugin, only the device names stay redwood's.)
 */
static UInt32 actuator_muted = 0;
static Float32 actuator_volume_db = 0.0f;
static UInt32 actuator_source = PORT_TYPE_ACTUATOR;
static CFArrayRef actuator_empty_array = NULL;

static void
actuator_initialize(void)
{
	pthread_mutex_lock(&lock);
	if (actuator_empty_array == NULL) {
		actuator_empty_array = CFArrayCreate(kCFAllocatorDefault, NULL, 0, &kCFTypeArrayCallBacks);
	}
	pthread_mutex_unlock(&lock);
}

static inline bool
actuator_output_scope(UInt32 scope)
{
	return scope == kAudioObjectPropertyScopeOutput || scope == kAudioObjectPropertyScopeGlobal;
}

static bool
actuator_device_property(const AudioObjectPropertyAddress *address, struct value *v)
{
	UInt32 selector = address->mSelector, scope = address->mScope;

	switch (selector) {
	case kAudioDevicePropertyDataSource:
		v->u.words[0] = actuator_source;
		v->size = sizeof(UInt32);
		return true;
	case kAudioDevicePropertyDataSources:
		v->u.words[0] = PORT_TYPE_ACTUATOR;
		v->size = sizeof(UInt32);
		return true;
	case kAudioDevicePropertyMute:
		if (actuator_output_scope(scope)) {
			v->u.words[0] = actuator_muted;
			v->size = sizeof(UInt32);
			return true;
		}
		return false;
	case kAudioDevicePropertyVolumeDecibels:
		if (actuator_output_scope(scope)) {
			v->u.decimal = actuator_volume_db;
			v->size = sizeof(Float32);
			return true;
		}
		return false;
	case PROP_DEVICE_SISO:
	case PROP_DEVICE_EXSM:
	case PROP_DEVICE_DRTE:
	case PROP_DEVICE_AUTO:
		if (scope == kAudioObjectPropertyScopeGlobal) {
			v->u.words[0] = 0;
			v->size = sizeof(UInt32);
			return true;
		}
		return false;
	case PROP_DEVICE_ACCS:
		if (scope == kAudioObjectPropertyScopeGlobal && actuator_empty_array != NULL) {
			v->u.cf = actuator_empty_array;
			v->cf = true;
			v->size = sizeof(CFArrayRef);
			return true;
		}
		return false;
	default:
		return false;
	}
}

static bool
actuator_is_property_settable(AudioObjectID object, const AudioObjectPropertyAddress *address, Boolean *settable)
{
	if (object != OBJECT_ACTUATOR) {
		return false;
	}
	if (address->mSelector == kAudioDevicePropertyDataSource ||
	    (actuator_output_scope(address->mScope) &&
	    (address->mSelector == kAudioDevicePropertyMute ||
	    address->mSelector == kAudioDevicePropertyVolumeDecibels))) {
		*settable = true;
		return true;
	}
	return false;
}

static OSStatus
actuator_set_property_data(AudioObjectID object, const AudioObjectPropertyAddress *address, UInt32 size, const void *data,
    bool *handled)
{
	*handled = false;
	if (object != OBJECT_ACTUATOR) {
		return 0;
	}
	if (address->mSelector == kAudioDevicePropertyDataSource) {
		*handled = true;
		if (size != sizeof(UInt32)) {
			return kAudioHardwareBadPropertySizeError;
		}
		UInt32 src = *(const UInt32 *)data;
		if (src != PORT_TYPE_ACTUATOR) {
			return kAudioHardwareIllegalOperationError;
		}
		pthread_mutex_lock(&lock);
		actuator_source = src;
		pthread_mutex_unlock(&lock);
		return 0;
	}
	if (address->mSelector == kAudioDevicePropertyMute && actuator_output_scope(address->mScope)) {
		*handled = true;
		if (size != sizeof(UInt32)) {
			return kAudioHardwareBadPropertySizeError;
		}
		pthread_mutex_lock(&lock);
		actuator_muted = *(const UInt32 *)data != 0 ? 1u : 0u;
		pthread_mutex_unlock(&lock);
		return 0;
	}
	if (address->mSelector == kAudioDevicePropertyVolumeDecibels && actuator_output_scope(address->mScope)) {
		*handled = true;
		if (size != sizeof(Float32)) {
			return kAudioHardwareBadPropertySizeError;
		}
		pthread_mutex_lock(&lock);
		actuator_volume_db = *(const Float32 *)data;
		pthread_mutex_unlock(&lock);
		return 0;
	}
	return 0;
}

/* K90 VirtualAudio compatibility. Device_Codec_Aspen asks for the custom
 * channel limit before it chooses a route, then writes the source array
 * through either the device or the input selector control. */
static const UInt32 codec_sources[] = { 'imic', 'smic', 'fmic', 'lmic', 'emic' };
static UInt32 codec_selected[CODEC_CHANNELS] = { 'imic' };
static UInt32 codec_count = 1;
static CFDictionaryRef codec_limits;

static void
codec_initialize(void)
{
	int count = CODEC_CHANNELS;
	CFNumberRef value = CFNumberCreate(NULL, kCFNumberIntType, &count);
	if (!value) return;
	const void *keys[] = { CFSTR("MaxInputChannelCount") };
	const void *values[] = { value };
	pthread_mutex_lock(&lock);
	if (!codec_limits) {
		codec_limits = CFDictionaryCreate(NULL, keys, values, 1, &kCFTypeDictionaryKeyCallBacks,
		    &kCFTypeDictionaryValueCallBacks);
	}
	pthread_mutex_unlock(&lock);
	CFRelease(value);
}

static bool
codec_has_source(UInt32 source)
{
	for (size_t i = 0; i < sizeof(codec_sources) / sizeof(codec_sources[0]); i++) {
		if (source == codec_sources[i]) return true;
	}
	return false;
}

static OSStatus
codec_select(UInt32 size, const void *data)
{
	UInt32 sources[CODEC_CHANNELS];
	if (!size || size > sizeof(sources) || size % sizeof(UInt32)) return kAudioHardwareBadPropertySizeError;
	memcpy(sources, data, size);
	UInt32 count = size / sizeof(UInt32);
	for (UInt32 i = 0; i < count; i++) {
		if (!codec_has_source(sources[i])) return kAudioHardwareIllegalOperationError;
	}
	pthread_mutex_lock(&lock);
	bool changed = codec_count != count || memcmp(codec_selected, sources, size) != 0;
	memcpy(codec_selected, sources, size);
	codec_count = count;
	pthread_mutex_unlock(&lock);
	if (changed && host) {
		AudioObjectPropertyAddress device = { kAudioDevicePropertyDataSource, kAudioObjectPropertyScopeInput, 0 };
		AudioObjectPropertyAddress control = { kAudioSelectorControlPropertyCurrentItem, kAudioObjectPropertyScopeGlobal, 0 };
		say("redwood: audio: Codec selected %u input sources\n", (unsigned)count);
		host->PropertiesChanged(host, OBJECT_CODEC, 1, &device);
		host->PropertiesChanged(host, OBJECT_CODEC_SOURCE, 1, &control);
	}
	return 0;
}

static struct value
property(AudioObjectID object, const AudioObjectPropertyAddress *address, UInt32 qualifier_size, const void *qualifier)
{
	UInt32 selector = address->mSelector, scope = address->mScope;
	const struct device *d = device_of(object);
	struct value v;

	memset(&v, 0, sizeof(v));
#define WORD(x)         (v.u.words[0] = (x), v.size = sizeof(UInt32))
#define LIST(x)         (v.u.words[v.size / sizeof(UInt32)] = (x), v.size += sizeof(UInt32))
#define CF_VALUE(x)     (v.u.cf = (x), v.cf = true, v.size = sizeof(CFTypeRef))
#define FLOAT(x)        (v.u.decimal = (x), v.size = sizeof(Float32))
	if (volume_control(object)) {
		bool receiver = object == OBJECT_RECEIVER_VOLUME;
		Float32 level = receiver ? receiver_volume : volume;
		switch (selector) {
		case kAudioObjectPropertyBaseClass:
			WORD(kAudioLevelControlClassID);
			break;
		case kAudioObjectPropertyClass:
			WORD(kAudioVolumeControlClassID);
			break;
		case kAudioObjectPropertyOwner:
			WORD(receiver ? OBJECT_RECEIVER : OBJECT_SPEAKER);
			break;
		case kAudioObjectPropertyOwnedObjects:
			v.empty = true;
			break;
		case kAudioControlPropertyScope:
			WORD(kAudioObjectPropertyScopeOutput);
			break;
		case kAudioControlPropertyElement:
			WORD(0);
			break;
		case kAudioLevelControlPropertyScalarValue:
			FLOAT(level);
			break;
		case kAudioLevelControlPropertyDecibelValue:
			FLOAT(scalar_to_db(level));
			break;
		case kAudioLevelControlPropertyDecibelRange:
			v.u.range.mMinimum = -VOLUME_RANGE_DB;
			v.u.range.mMaximum = 0;
			v.size = sizeof(AudioValueRange);
			break;
		case kAudioLevelControlPropertyConvertScalarToDecibels:
		case kAudioLevelControlPropertyConvertDecibelsToScalar:
			FLOAT(0);       /* (converts what it is given: get_property_data()) */
			break;
		}
		return v;
	}
	if (object == OBJECT_CODEC || object == OBJECT_CODEC_SOURCE) {
		bool device = object == OBJECT_CODEC;
		if (selector == (device ? kAudioDevicePropertyDataSource : kAudioSelectorControlPropertyCurrentItem)) {
			v.size = codec_count * sizeof(UInt32);
			memcpy(v.u.words, codec_selected, v.size);
			return v;
		}
		if (selector == (device ? kAudioDevicePropertyDataSources : kAudioSelectorControlPropertyAvailableItems)) {
			v.size = sizeof(codec_sources);
			memcpy(v.u.words, codec_sources, v.size);
			return v;
		}
		if (device && selector == 'cust' && codec_limits) {
			/* AudioServerPlugInCustomPropertyInfo: selector, property type, qualifier type. */
			LIST('MCCs');
			LIST('plst');
			LIST(0);
			return v;
		}
		if (device && selector == 'MCCs' && codec_limits) {
			CF_VALUE(codec_limits);
			return v;
		}
	}
	if (object == OBJECT_CODEC_SOURCE) {
		switch (selector) {
		case kAudioObjectPropertyBaseClass:
			WORD(kAudioSelectorControlClassID);
			break;
		case kAudioObjectPropertyClass:
			WORD(kAudioDataSourceControlClassID);
			break;
		case kAudioObjectPropertyOwner:
			WORD(OBJECT_CODEC);
			break;
		case kAudioObjectPropertyOwnedObjects:
			v.empty = true;
			break;
		case kAudioControlPropertyScope:
			WORD(kAudioObjectPropertyScopeInput);
			break;
		case kAudioControlPropertyElement:
			WORD(0);
			break;
		case kAudioSelectorControlPropertyItemName: {
			UInt32 item = 0;
			if (qualifier && qualifier_size == sizeof(item)) memcpy(&item, qualifier, sizeof(item));
			CF_VALUE(item == 'emic' ? CFSTR("MicrophoneBuiltIn") : codec_has_source(item) ? CFSTR("Bottom") : CFSTR(""));
			break;
		}
		}
		return v;
	}
	if (object != OBJECT_PLUGIN && d == NULL) {
		return v;
	}
	switch (selector) {
	case kAudioObjectPropertyBaseClass:
		WORD(kAudioObjectClassID);
		return v;
	case kAudioObjectPropertyClass:
		WORD(object == OBJECT_PLUGIN ? kAudioPlugInClassID : object == d->object ? kAudioDeviceClassID : kAudioStreamClassID);
		return v;
	case kAudioObjectPropertyOwner:
		WORD(object == OBJECT_PLUGIN ? 0 : object == d->object ? OBJECT_PLUGIN : d->object);
		return v;
	}
	if (object == OBJECT_PLUGIN) {
		switch (selector) {
		case kAudioObjectPropertyManufacturer:
			CF_VALUE(MANUFACTURER);
			break;
		case kAudioObjectPropertyOwnedObjects:
		case kAudioPlugInPropertyDeviceList:
			for (unsigned i = 0; i < DEVICES; i++) {
				LIST(devices[i].object);
			}
			break;
		case kAudioPlugInPropertyBoxList:
			v.empty = true;
			break;
		case kAudioPlugInPropertyTranslateUIDToBox:
			WORD(0);
			break;
		case kAudioPlugInPropertyTranslateUIDToDevice:
			WORD(0);
			for (unsigned i = 0; i < DEVICES; i++) {
				if (qualifier_size == sizeof(CFStringRef) && qualifier != NULL && *(const CFStringRef *)qualifier != NULL &&
				    CFEqual(*(const CFStringRef *)qualifier, devices[i].uid)) {
					WORD(devices[i].object);
				}
			}
			break;
		case kAudioPlugInPropertyResourceBundle:
			CF_VALUE(CFSTR(""));
			break;
		}
	} else if (object == d->object) {
		switch (selector) {
		case kAudioObjectPropertyManufacturer:
			CF_VALUE(MANUFACTURER);
			break;
		case kAudioObjectPropertyName:
		case kAudioDevicePropertyDeviceUID:
		case kAudioDevicePropertyModelUID:
			CF_VALUE(d->uid);
			break;
		case kAudioDevicePropertyTransportType:
			WORD(TRANSPORT_BUILT_IN);
			break;
		case kAudioDevicePropertyRelatedDevices:
			WORD(d->object);
			break;
		case kAudioDevicePropertyClockDomain:
		case kAudioDevicePropertyLatency:
		case kAudioDevicePropertySafetyOffset:
		case kAudioDevicePropertyIsHidden:
			WORD(0);
			break;
		case kAudioDevicePropertyDeviceIsAlive:
			WORD(1);
			break;
		case kAudioDevicePropertyDeviceCanBeDefaultDevice:
		case kAudioDevicePropertyDeviceCanBeDefaultSystemDevice:
			WORD(d->output != 0 && d->object != OBJECT_RECEIVER);
			break;
		case kAudioDevicePropertyDeviceIsRunning:
			WORD(d->running != 0);
			break;
		case kAudioObjectPropertyOwnedObjects:
		case kAudioDevicePropertyStreams:
			/* the streams of one direction, or of both (and the speaker's volume control, which it owns) */
			if (scope != kAudioObjectPropertyScopeInput && d->output != 0) {
				LIST(d->output);
			}
			if (scope != kAudioObjectPropertyScopeOutput && d->input != 0) {
				LIST(d->input);
			}
			if (selector == kAudioObjectPropertyOwnedObjects && d->object == OBJECT_SPEAKER) {
				LIST(OBJECT_SPEAKER_VOLUME);
			}
			if (selector == kAudioObjectPropertyOwnedObjects && d->object == OBJECT_RECEIVER && scope != kAudioObjectPropertyScopeInput) {
				LIST(OBJECT_RECEIVER_VOLUME);
			}
			if (selector == kAudioObjectPropertyOwnedObjects && d->object == OBJECT_CODEC && scope != kAudioObjectPropertyScopeOutput) {
				LIST(OBJECT_CODEC_SOURCE);
			}
			v.empty = v.size == 0;
			break;
		case kAudioObjectPropertyControlList:
			if (d->object == OBJECT_SPEAKER) {
				LIST(OBJECT_SPEAKER_VOLUME);
			}
			if (d->object == OBJECT_RECEIVER) LIST(OBJECT_RECEIVER_VOLUME);
			if (d->object == OBJECT_CODEC) {
				LIST(OBJECT_CODEC_SOURCE);
			}
			v.empty = v.size == 0;
			break;
		case kAudioDevicePropertyNominalSampleRate:
			v.u.number = REDWOOD_AUDIO_RATE;
			v.size = sizeof(Float64);
			break;
		case kAudioDevicePropertyAvailableNominalSampleRates:
			v.u.range.mMinimum = v.u.range.mMaximum = REDWOOD_AUDIO_RATE;
			v.size = sizeof(AudioValueRange);
			break;
		case kAudioDevicePropertyPreferredChannelsForStereo:
			if (d->object == OBJECT_RECEIVER) break;
			v.u.words[0] = 1;
			v.u.words[1] = 2;
			v.size = 2 * sizeof(UInt32);
			break;
		case kAudioDevicePropertyZeroTimeStampPeriod:
			WORD(TIMESTAMP_PERIOD);
			break;
		case kAudioDevicePropertyClockAlgorithm:
			if (scope == kAudioObjectPropertyScopeGlobal) {
				WORD(kAudioDeviceClockAlgorithmRaw);
			}
			break;
		case kAudioDevicePropertyClockIsStable:
			if (scope == kAudioObjectPropertyScopeGlobal) {
				WORD(1);
			}
			break;
		}
		if (v.size == 0 && !v.empty && d->object == OBJECT_ACTUATOR) {
			(void)actuator_device_property(address, &v);
		}
	} else {
		switch (selector) {
		case kAudioStreamPropertyIsActive:
			WORD(!inactive[object]);
			break;
		case kAudioStreamPropertyDirection:
			WORD(object == d->input);
			break;
		case kAudioStreamPropertyTerminalType:
			WORD(object == d->input ? kAudioStreamTerminalTypeMicrophone : kAudioStreamTerminalTypeSpeaker);
			break;
		case kAudioStreamPropertyStartingChannel:
			WORD(1);
			break;
		case kAudioStreamPropertyLatency:
			WORD(0);
			break;
		case kAudioStreamPropertyVirtualFormat:
		case kAudioStreamPropertyPhysicalFormat:
			v.u.format = format_of(object);
			v.size = sizeof(AudioStreamBasicDescription);
			break;
		case kAudioStreamPropertyAvailableVirtualFormats:
		case kAudioStreamPropertyAvailablePhysicalFormats:
			v.u.ranged.mFormat = format_of(object);
			v.u.ranged.mSampleRateRange.mMinimum = v.u.ranged.mSampleRateRange.mMaximum = REDWOOD_AUDIO_RATE;
			v.size = sizeof(AudioStreamRangedDescription);
			break;
		}
	}
#undef WORD
#undef LIST
#undef CF_VALUE
#undef FLOAT
	return v;
}

/*
 * What the HAL (or the virtual audio device through it) asks of an object that it does not have,
 * the first times for each object, selector and scope: what a device it will not take may lack.
 */
#define UNKNOWN_TOLD            64
static UInt32 unknown_told[UNKNOWN_TOLD][3];
static unsigned unknown_count;

static void
unknown(AudioObjectID object, const AudioObjectPropertyAddress *address)
{
	UInt32 s = address->mSelector, c = address->mScope;

	for (unsigned i = 0; i < unknown_count; i++) {
		if (unknown_told[i][0] == object && unknown_told[i][1] == s && unknown_told[i][2] == c) {
			return;
		}
	}
	if (unknown_count >= UNKNOWN_TOLD) {
		return;
	}
	unknown_told[unknown_count][0] = object;
	unknown_told[unknown_count][1] = s;
	unknown_told[unknown_count][2] = c;
	unknown_count++;
	say("redwood: audio: asked of object %u (%s) what it does not have: '%c%c%c%c' (%#x), scope '%c%c%c%c', element %u\n",
	    (unsigned)object, device_of(object) ? CFStringGetCStringPtr(device_of(object)->uid, kCFStringEncodingUTF8) : "-",
	    (int)(s >> 24 & 0xff), (int)(s >> 16 & 0xff), (int)(s >> 8 & 0xff), (int)(s & 0xff), (unsigned)s,
	    (int)(c >> 24 & 0xff), (int)(c >> 16 & 0xff), (int)(c >> 8 & 0xff), (int)(c & 0xff), (unsigned)address->mElement);
}

static Boolean
has_property(__unused AudioServerPlugInDriverRef driver, AudioObjectID object, __unused pid_t client,
    const AudioObjectPropertyAddress *address)
{
	struct value v;

	if (address == NULL) {
		return false;
	}
	pthread_mutex_lock(&lock);
	v = property(object, address, 0, NULL);
	pthread_mutex_unlock(&lock);
	if (v.size == 0 && !v.empty) {
		unknown(object, address);
	}
	return v.size != 0 || v.empty;
}

static OSStatus
is_property_settable(AudioServerPlugInDriverRef driver, AudioObjectID object, pid_t client,
    const AudioObjectPropertyAddress *address, Boolean *settable)
{
	const struct device *d = device_of(object);

	if (address == NULL || settable == NULL || !has_property(driver, object, client, address)) {
		return kAudioHardwareUnknownPropertyError;
	}
	/* the rate and the formats can be "set", to the ones there are; the volume can be set */
	if (volume_control(object)) {
		*settable = address->mSelector == kAudioLevelControlPropertyScalarValue ||
		    address->mSelector == kAudioLevelControlPropertyDecibelValue;
	} else if (object == OBJECT_CODEC_SOURCE) {
		*settable = address->mSelector == kAudioSelectorControlPropertyCurrentItem;
	} else if (object == OBJECT_PLUGIN) {
		*settable = false;
	} else if (object == d->object) {
		if (!actuator_is_property_settable(object, address, settable)) {
			*settable = address->mSelector == kAudioDevicePropertyNominalSampleRate ||
			    (object == OBJECT_CODEC && address->mSelector == kAudioDevicePropertyDataSource);
		}
	} else {
		*settable = address->mSelector == kAudioStreamPropertyIsActive ||
		    address->mSelector == kAudioStreamPropertyVirtualFormat || address->mSelector == kAudioStreamPropertyPhysicalFormat;
	}
	return 0;
}

static OSStatus
get_property_data_size(AudioServerPlugInDriverRef driver, AudioObjectID object, pid_t client,
    const AudioObjectPropertyAddress *address, UInt32 qualifier_size, const void *qualifier, UInt32 *size)
{
	if (address == NULL || size == NULL || !has_property(driver, object, client, address)) {
		return object < OBJECT_PLUGIN || object > OBJECT_LAST ? kAudioHardwareBadObjectError : kAudioHardwareUnknownPropertyError;
	}
	pthread_mutex_lock(&lock);
	*size = property(object, address, qualifier_size, qualifier).size;
	pthread_mutex_unlock(&lock);
	return 0;
}

static OSStatus
get_property_data(AudioServerPlugInDriverRef driver, AudioObjectID object, pid_t client,
    const AudioObjectPropertyAddress *address, UInt32 qualifier_size, const void *qualifier, UInt32 room, UInt32 *size,
    void *data)
{
	struct value v;

	if (address == NULL || size == NULL || data == NULL || !has_property(driver, object, client, address)) {
		return object < OBJECT_PLUGIN || object > OBJECT_LAST ? kAudioHardwareBadObjectError : kAudioHardwareUnknownPropertyError;
	}
	if (volume_control(object) && (address->mSelector == kAudioLevelControlPropertyConvertScalarToDecibels ||
	    address->mSelector == kAudioLevelControlPropertyConvertDecibelsToScalar)) {
		/* what is in the buffer, converted where it is */
		if (room < sizeof(Float32)) {
			return kAudioHardwareBadPropertySizeError;
		}
		*(Float32 *)data = address->mSelector == kAudioLevelControlPropertyConvertScalarToDecibels ?
		    scalar_to_db(*(Float32 *)data) : db_to_scalar(*(Float32 *)data);
		*size = sizeof(Float32);
		return 0;
	}
	pthread_mutex_lock(&lock);
	v = property(object, address, qualifier_size, qualifier);
	pthread_mutex_unlock(&lock);
	if (v.size > room) {
		/* a list may be asked for in part; anything else must fit */
		if (address->mSelector != kAudioObjectPropertyOwnedObjects && address->mSelector != kAudioDevicePropertyStreams &&
		    address->mSelector != kAudioPlugInPropertyDeviceList) {
			return kAudioHardwareBadPropertySizeError;
		}
		v.size = room - room % sizeof(UInt32);
	}
	memcpy(data, &v.u, v.size);
	if (v.cf) {
		CFRetain(v.u.cf);
	}
	*size = v.size;
	return 0;
}

static OSStatus
set_property_data(AudioServerPlugInDriverRef driver, AudioObjectID object, pid_t client,
    const AudioObjectPropertyAddress *address, __unused UInt32 qualifier_size, __unused const void *qualifier, UInt32 size,
    const void *data)
{
	Boolean settable = false;

	if (address == NULL || data == NULL || is_property_settable(driver, object, client, address, &settable) != 0) {
		return kAudioHardwareUnknownPropertyError;
	}
	if (!settable) {
		return kAudioHardwareIllegalOperationError;
	}
	{
		bool actuator_handled = false;
		OSStatus actuator_status = actuator_set_property_data(object, address, size, data, &actuator_handled);

		if (actuator_handled) {
			return actuator_status;
		}
	}
	if (volume_control(object)) {
		AudioObjectPropertyAddress changed[2] = {
			{ kAudioLevelControlPropertyScalarValue, kAudioObjectPropertyScopeGlobal, 0 },
			{ kAudioLevelControlPropertyDecibelValue, kAudioObjectPropertyScopeGlobal, 0 },
		};
		Float32 wanted;

		if (size != sizeof(Float32)) {
			return kAudioHardwareBadPropertySizeError;
		}
		wanted = *(const Float32 *)data;
		if (!isfinite(wanted)) return kAudioHardwareIllegalOperationError;
		wanted = address->mSelector == kAudioLevelControlPropertyDecibelValue ? db_to_scalar(wanted) :
		    wanted < 0 ? 0 : wanted > 1 ? 1 : wanted;
		pthread_mutex_lock(&lock);
		if (object == OBJECT_RECEIVER_VOLUME) {
			receiver_volume = wanted;
			int32_t scale = wanted > 0 ? (int32_t)lroundf(32768.0f * powf(10.0f, scalar_to_db(wanted) / 20.0f)) : 0;
			__atomic_store_n(&receiver_scale, scale, __ATOMIC_RELEASE);
		} else {
			volume = wanted;
			volume_to_kernel();
		}
		pthread_mutex_unlock(&lock);
		if (host != NULL) {
			host->PropertiesChanged(host, object, 2, changed);
		}
		return 0;
	}
	if (object == OBJECT_CODEC_SOURCE ||
	    (object == OBJECT_CODEC && address->mSelector == kAudioDevicePropertyDataSource)) {
		return codec_select(size, data);
	}
	if (address->mSelector == kAudioStreamPropertyIsActive) {
		if (size != sizeof(UInt32)) {
			return kAudioHardwareBadPropertySizeError;
		}
		pthread_mutex_lock(&lock);
		inactive[object] = *(const UInt32 *)data == 0;
		if (object == OBJECT_SPEAKER_OUTPUT || object == OBJECT_RECEIVER_OUTPUT) select_output();
		pthread_mutex_unlock(&lock);
		return 0;
	}
	if (address->mSelector == kAudioDevicePropertyNominalSampleRate) {
		return size == sizeof(Float64) && *(const Float64 *)data == REDWOOD_AUDIO_RATE ? 0 : kAudioDeviceUnsupportedFormatError;
	}
	/* a format: the one we have, or nothing */
	if (size != sizeof(AudioStreamBasicDescription)) {
		return kAudioHardwareBadPropertySizeError;
	} else {
		const AudioStreamBasicDescription *wanted = data, format = format_of(object);

		return wanted->mSampleRate == format.mSampleRate && wanted->mFormatID == format.mFormatID &&
		       wanted->mChannelsPerFrame == format.mChannelsPerFrame && wanted->mBitsPerChannel == format.mBitsPerChannel &&
		       (wanted->mFormatFlags & kAudioFormatFlagIsSignedInteger) ? 0 : kAudioDeviceUnsupportedFormatError;
	}
}

/*
 * The microphone (the device "Codec"): /dev/redwood-mic is open while the input runs, and the kernel
 * listens only while it is open. A read gives what has come and never waits; what it does not
 * give is silence. Said when it starts and stops, with how much came.
 */
static int mic = -1;
static UInt64 mic_frames, mic_heard, mic_short;
static UInt64 mic_changes, mic_clipped, mic_nonzero;
static int16_t mic_last;
static int mic_peak;

static void
codec_open(void)
{
	mic = open("/dev/redwood-mic", O_RDONLY | O_NONBLOCK);
	pthread_mutex_lock(&output_lock);
	if (mic >= 0) echo_open(&speaker_echo);
	pthread_mutex_unlock(&output_lock);
	mic_frames = mic_heard = mic_short = 0;
	mic_changes = mic_clipped = mic_nonzero = 0;
	mic_last = 0;
	mic_peak = 0;
	say("redwood: audio: the microphone is listened to (/dev/redwood-mic: %s)\n", mic < 0 ? strerror(errno) : "open");
}

static void
codec_close(void)
{
	pthread_mutex_lock(&output_lock);
	report_echo();
	echo_close(&speaker_echo);
	pthread_mutex_unlock(&output_lock);
	say("D122 Codec samples=%llu changed=%llu nonzero=%llu clipped=%llu sources=%u\n",
	    mic_heard, mic_changes, mic_nonzero, mic_clipped, (unsigned)codec_count);
	say("redwood: audio: the microphone stops: %llu.%02llu s asked for, %llu.%02llu s of it from the kernel (peak %d of 32768), "
	    "%llu reads short\n", mic_frames / REDWOOD_AUDIO_RATE, mic_frames % REDWOOD_AUDIO_RATE * 100 / REDWOOD_AUDIO_RATE,
	    mic_heard / REDWOOD_AUDIO_RATE, mic_heard % REDWOOD_AUDIO_RATE * 100 / REDWOOD_AUDIO_RATE, mic_peak, mic_short);
	if (mic >= 0) {
		close(mic);
	}
	mic = -1;
}

static void
codec_read(int16_t *samples, UInt32 frames)
{
	pthread_mutex_lock(&lock);
	ssize_t got = mic >= 0 ? read(mic, samples, (size_t)frames * 2) : -1;
	UInt32 have = got > 0 ? (UInt32)got / 2 : 0;

	if (have > 0 && mic_heard == 0) {
		say("redwood: audio: the microphone's first samples, %llu.%02llu s after the input started\n",
		    mic_frames / REDWOOD_AUDIO_RATE, mic_frames % REDWOOD_AUDIO_RATE * 100 / REDWOOD_AUDIO_RATE);
	}
	for (UInt32 i = 0; i < have; i++) {
		int v = samples[i] < 0 ? -samples[i] : samples[i];

		mic_changes += (i || mic_heard) && samples[i] != mic_last;
		mic_last = samples[i];
		mic_nonzero += v != 0;
		mic_clipped += v >= 32767;
		mic_peak = v > mic_peak ? v : mic_peak;
	}
	if (have < frames) {
		memset(samples + have, 0, (size_t)(frames - have) * 2);
		mic_short += mic_heard > 0;
	}
	mic_frames += frames;
	mic_heard += have;
	if (active_output == OBJECT_SPEAKER_OUTPUT && have) {
		echo_capture(&speaker_echo, samples, have);
	}
	pthread_mutex_unlock(&lock);
	/* The kernel reads mono into the front of the interleaved HAL buffer. */
	for (UInt32 i = frames; i-- > 0;) {
		int16_t sample = samples[i];
		for (unsigned channel = 0; channel < CODEC_CHANNELS; channel++) {
			samples[(size_t)i * CODEC_CHANNELS + channel] = sample;
		}
	}
}

static OSStatus
start_io(__unused AudioServerPlugInDriverRef driver, AudioObjectID object, __unused UInt32 client)
{
	struct device *d = device_of(object);

	if (d == NULL || object != d->object) {
		return kAudioHardwareBadObjectError;
	}
	pthread_mutex_lock(&lock);
	if (d->running++ == 0) {
		if (object == OBJECT_SPEAKER || object == OBJECT_RECEIVER) select_output();
		if (d->anchor == 0) {
			d->anchor = mach_absolute_time();
		}
		d->zts_calls = d->zts_gap_last = d->zts_gap_sum = d->zts_gap_max = 0;
		if (d->object == OBJECT_SPEAKER) {
			written = refused = 0;
			io_first = io_last = io_frames = io_calls = 0;
			io_min = 0;
			io_max = io_eq = io_more = io_less = 0;
			io_gap_last = io_gap_sum = io_gap_max = 0;
			io_wr_sum = io_wr_max = 0;
		}
		if (d->output != 0) {
			say("redwood: audio: playing (object %u, anchor %llu, inactive %u, active %u, sink %d)\n",
			    (unsigned)d->object, (unsigned long long)d->anchor, (unsigned)inactive[d->output],
			    (unsigned)active_output, sink);
		}
		if (d->object == OBJECT_CODEC) {
			codec_open();
		}
	}
	pthread_mutex_unlock(&lock);
	return 0;
}

static OSStatus
stop_io(__unused AudioServerPlugInDriverRef driver, AudioObjectID object, __unused UInt32 client)
{
	struct device *d = device_of(object);

	if (d == NULL || object != d->object) {
		return kAudioHardwareBadObjectError;
	}
	pthread_mutex_lock(&lock);
	if (d->running != 0 && --d->running == 0) {
		if (object == OBJECT_SPEAKER || object == OBJECT_RECEIVER) select_output();
		if (d->object == OBJECT_CODEC) {
			codec_close();
		} else if (d->object == OBJECT_SPEAKER) {
			UInt64 ticks = io_last > io_first ? io_last - io_first : 0;
			UInt64 per_second = (UInt64)(ticks_per_frame * REDWOOD_AUDIO_RATE);
			UInt64 ms = per_second ? ticks * 1000 / per_second : 0;
			UInt64 rate = ms ? io_frames * 1000 / ms : 0;

			say("redwood: audio: stopped after %llu.%02llu s (%llu frames not taken by %s); %llu.%03llu s of I/O (%llu frames a second, %llu calls, %llu frames each)\n",
			    written / REDWOOD_AUDIO_RATE, written % REDWOOD_AUDIO_RATE * 100 / REDWOOD_AUDIO_RATE, refused,
			    REDWOOD_AUDIO_DEVICE, ms / 1000, ms % 1000, rate, io_calls, io_calls ? io_frames / io_calls : 0);
			{
				UInt64 tf = (UInt64)(ticks_per_frame * 48.0);   /* ticks in a millisecond */
				UInt64 n = io_calls > 1 ? io_calls - 1 : 1;
				UInt64 gap_avg = io_gap_sum / n;
				UInt64 zts_avg = d->zts_calls > 1 ? d->zts_gap_sum / (d->zts_calls - 1) : 0;
				unsigned i;

				say("redwood: audio: shape: frames %u..%u (1024: %u, more: %u, less: %u); gap avg %llu.%03llu ms max %llu.%03llu ms; zts %llu calls avg gap %llu.%03llu ms\n",
				    io_min, io_max, io_eq, io_more, io_less, tf ? gap_avg / tf : 0, tf ? gap_avg % tf * 1000 / tf : 0,
				    tf ? io_gap_max / tf : 0, tf ? io_gap_max % tf * 1000 / tf : 0, d->zts_calls,
				    tf ? zts_avg / tf : 0, tf ? zts_avg % tf * 1000 / tf : 0);
				for (i = 0; !trace_full_done && i < 12 && i < io_calls; i++) {
					UInt64 gap = io_trace_gaps[i];

					say("redwood: audio: call %u: %u frames after %llu.%03llu ms\n", i, io_trace_frames[i],
					    tf ? gap / tf : 0, tf ? gap % tf * 1000 / tf : 0);
				}
				say("redwood: audio: write: avg %llu.%03llu ms max %llu.%03llu ms\n",
				    tf && io_calls ? (io_wr_sum / io_calls) / tf : 0, tf && io_calls ? (io_wr_sum / io_calls) % tf * 1000 / tf : 0,
				    tf ? io_wr_max / tf : 0, tf ? io_wr_max % tf * 1000 / tf : 0);
				{
					char line[160];
					unsigned at = 0;
					UInt32 n = (!trace_full_done && io_calls < IO_TRACE) ? io_calls : IO_TRACE;

					if (trace_full_done) {
						n = 0;
					} else {
						trace_full_done = 1;
					}

					line[0] = 0;
					for (i = 0; i < n; i++) {
						char tok[40];
						int len = snprintf(tok, sizeof(tok), "%u/%llu ", io_trace_frames[i],
						    io_trace_gaps[i]);

						if (at + (unsigned)len >= sizeof(line) - 1) {
							say("redwood: audio: trace %u: %s\n", i, line);
							at = 0;
							line[0] = 0;
						}
						memcpy(line + at, tok, (size_t)len);
						at += (unsigned)len;
						line[at] = 0;
					}
					if (at > 0) {
						say("redwood: audio: trace end: %s\n", line);
					}
				}
			}
		} else if (d->output != 0) {
			UInt64 tf = (UInt64)(ticks_per_frame * 48.0);
			UInt64 zts_avg = d->zts_calls > 1 ? d->zts_gap_sum / (d->zts_calls - 1) : 0;

			say("redwood: audio: stopped (object %u, zts %llu calls avg gap %llu.%03llu ms)\n",
			    (unsigned)d->object, d->zts_calls, tf ? zts_avg / tf : 0, tf ? zts_avg % tf * 1000 / tf : 0);
		}
	}
	pthread_mutex_unlock(&lock);
	return 0;
}

/* Where the device's clock was last at a multiple of TIMESTAMP_PERIOD frames, and when. */
static OSStatus
get_zero_time_stamp(__unused AudioServerPlugInDriverRef driver, AudioObjectID object, __unused UInt32 client,
    Float64 *sample_time, UInt64 *host_time, UInt64 *seed)
{
	Float64 ticks_per_period = ticks_per_frame * TIMESTAMP_PERIOD;
	UInt64 now = mach_absolute_time();
	struct device *d = device_of(object);

	if (d == NULL) {
		return kAudioHardwareBadObjectError;
	}
	pthread_mutex_lock(&lock);
	if (d->zts_gap_last != 0) {
		UInt64 gap = now - d->zts_gap_last;

		d->zts_gap_sum += gap;
		if (gap > d->zts_gap_max) {
			d->zts_gap_max = gap;
		}
	}
	d->zts_gap_last = now;
	if (d->zts_calls == 0) {
		say_backtrace("zts");
	}
	d->zts_calls++;
	if (d->anchor == 0) {
		d->anchor = now;
	}
	/* the clock keeps running between I/O sessions: its sample time never goes back to zero */
	d->periods = now > d->anchor ? (UInt64)((Float64)(now - d->anchor) / ticks_per_period) : 0;
	*sample_time = (Float64)d->periods * TIMESTAMP_PERIOD;
	*host_time = d->anchor + (UInt64)((Float64)d->periods * ticks_per_period);
	*seed = d->anchor | 1;
	pthread_mutex_unlock(&lock);
	return 0;
}

static OSStatus
will_do_io_operation(__unused AudioServerPlugInDriverRef driver, __unused AudioObjectID object, __unused UInt32 client,
    UInt32 operation, Boolean *will_do, Boolean *in_place)
{
	*will_do = operation == kAudioServerPlugInIOOperationReadInput || operation == kAudioServerPlugInIOOperationWriteMix;
	*in_place = true;
	return 0;
}

static OSStatus
begin_end_io_operation(__unused AudioServerPlugInDriverRef driver, __unused AudioObjectID object, __unused UInt32 client,
    __unused UInt32 operation, __unused UInt32 frames, __unused const AudioServerPlugInIOCycleInfo *cycle)
{
	return 0;
}

/*
 * What iOS plays on the actuator -- the haptics: the system's feedbacks and the ringer's vibration,
 * CoreHaptics' patterns, UIKit's feedbacks, as 2-channel 48 kHz waveforms -- goes to the kernel's
 * motor driver (/dev/redwood-haptic, bsd/dev/redwood_haptic.c, haptic=5), which plays Android's own
 * waveforms on the phone's motor by it. (iOS plays on this device at all only because the device
 * tree says the phone's haptics are "closed-loop": see mkidentity.py.) The two channels are
 * downmixed to the louder one, scaled by the actuator's volume and silenced when muted. Said the
 * first times, with how loud.
 */
static int haptic = -1;          /* the motor driver; -1: not opened (yet) */
static unsigned haptic_said, haptic_open_said, actuator_calls;

#define ACTUATOR_MONO_FRAMES    4096
static int16_t actuator_mono[ACTUATOR_MONO_FRAMES];     /* the I/O thread's only */

static void
actuator_write(const int16_t *samples, UInt32 frames)
{
	int peaks[2] = { 0, 0 };
	UInt32 channel;
	int peak;
	Float32 gain = actuator_volume_db < 0.0f ? powf(10.0f, actuator_volume_db / 20.0f) : 1.0f;

	for (UInt32 i = 0; i < frames * 2; i++) {
		int s = samples[i];
		int v = s < 0 ? -s : s;

		peaks[i % 2] = v > peaks[i % 2] ? v : peaks[i % 2];
	}
	channel = peaks[1] > peaks[0] ? 1u : 0u;
	peak = peaks[channel];
	if (haptic < 0) {
		haptic = open("/dev/redwood-haptic", O_WRONLY | O_NONBLOCK);
		if (haptic_open_said++ < 3) {
			if (haptic >= 0) {
				say("redwood: audio: actuator opened /dev/redwood-haptic: haptics go to the motor driver\n");
			} else {
				say("redwood: audio: actuator opened without /dev/redwood-haptic (errno %d): haptics will not be felt\n",
				    errno);
			}
		}
	}
	for (UInt32 done = 0; haptic >= 0 && !actuator_muted && done < frames;) {
		UInt32 n = frames - done < ACTUATOR_MONO_FRAMES ? frames - done : ACTUATOR_MONO_FRAMES;

		for (UInt32 i = 0; i < n; i++) {
			long scaled = lrintf((Float32)samples[2 * (done + i) + channel] * gain);

			actuator_mono[i] = scaled < -32768 ? -32768 : scaled > 32767 ? 32767 : (int16_t)scaled;
		}
		(void)write(haptic, actuator_mono, (size_t)n * 2);
		done += n;
	}
	if (peak > 0 && haptic_said < 12) {
		haptic_said++;
		say("redwood: audio: the actuator plays: %u frames, peaks %d and %d of 32768 (ch %u)%s\n",
		    (unsigned)frames, peaks[0], peaks[1], (unsigned)channel,
		    haptic < 0 ? " (no /dev/redwood-haptic: not felt)" : actuator_muted ? " (muted: not felt)" : "");
	}
}

/* VirtualAudio supplies mono on Receiver. Redwood accepts signed stereo
 * frames, so expand in bounded chunks without allocating on the I/O thread. */
static void
write_receiver(const int16_t *samples, UInt32 frames)
{
	int16_t stereo[512 * REDWOOD_AUDIO_CHANNELS];
	int32_t scale = __atomic_load_n(&receiver_scale, __ATOMIC_ACQUIRE);
	while (frames) {
		UInt32 count = frames > 512 ? 512 : frames;
		for (UInt32 i = 0; i < count; i++) {
			int16_t mono = (int16_t)((samples[i] * scale) / 32768);
			stereo[2 * i] = stereo[2 * i + 1] = mono;
		}
		size_t bytes = (size_t)count * REDWOOD_AUDIO_FRAME;
		if (write(sink, stereo, bytes) != (ssize_t)bytes) break;
		samples += count;
		frames -= count;
	}
}

static OSStatus
do_io_operation(__unused AudioServerPlugInDriverRef driver, __unused AudioObjectID object, AudioObjectID stream,
    __unused UInt32 client, UInt32 operation, UInt32 frames, const AudioServerPlugInIOCycleInfo *cycle, void *buffer,
    __unused void *secondary)
{
	const struct device *d = device_of(stream);

	if (d == NULL) {
		return kAudioHardwareBadObjectError;
	}
	if (operation == kAudioServerPlugInIOOperationReadInput && stream == OBJECT_CODEC_INPUT) {
		codec_read(buffer, frames);
	} else if (operation == kAudioServerPlugInIOOperationReadInput) {
		/* Silent tap inputs. Physical microphone samples belong to Codec. */
		memset(buffer, 0, (size_t)frames * 2 * d->input_channels);
	} else if (operation == kAudioServerPlugInIOOperationWriteMix && stream == OBJECT_ACTUATOR_OUTPUT) {
		if (actuator_calls++ < 4) {
			const int16_t *s = buffer;
			int peak = 0;

			for (UInt32 i = 0; i < frames * 2; i++) {
				int v = s[i] < 0 ? -s[i] : s[i];
				peak = v > peak ? v : peak;
			}
			say("redwood: audio: actuator I/O %u: %u frames, peak %d\n", actuator_calls, (unsigned)frames, peak);
		}
		actuator_write(buffer, frames);
	} else if (operation == kAudioServerPlugInIOOperationWriteMix && stream == OBJECT_RECEIVER_OUTPUT) {
		if (pthread_mutex_trylock(&output_lock) != 0) return 0;
		if (active_output == stream && sink >= 0) write_receiver(buffer, frames);
		pthread_mutex_unlock(&output_lock);
	} else if (operation == kAudioServerPlugInIOOperationWriteMix && stream == OBJECT_SPEAKER_OUTPUT) {
		/* the kernel takes it all or leaves it: this thread must not wait */
		UInt64 w0 = mach_absolute_time(), wd;

		if (io_calls < 3 && cycle != NULL) {
			say("redwood: audio: cycle %llu: nominal %u frames, host ticks a frame master %.2f device %.2f, now %llu\n",
			    cycle->mIOCycleCounter, cycle->mNominalIOBufferFrameSize, cycle->mMasterHostTicksPerFrame,
			    cycle->mDeviceHostTicksPerFrame, w0);
			say("redwood: audio: cycle time: sample %.1f host %llu (mach now %llu, diff %lld)\n",
			    cycle->mCurrentTime.mSampleTime, (unsigned long long)cycle->mCurrentTime.mHostTime,
			    (unsigned long long)w0, (long long)(cycle->mCurrentTime.mHostTime - w0));
		}
		if (io_calls == 0) {
			say_backtrace("write");
		}
		if (pthread_mutex_trylock(&output_lock) != 0) return 0;
		if (active_output == stream) {
			size_t bytes = (size_t)frames * REDWOOD_AUDIO_FRAME;
			if (sink < 0 || write(sink, buffer, bytes) != (ssize_t)bytes) refused += frames;
			else echo_render(&speaker_echo, buffer, frames);
		}
		pthread_mutex_unlock(&output_lock);
		wd = mach_absolute_time() - w0;
		io_wr_sum += wd;
		if (wd > io_wr_max) {
			io_wr_max = wd;
		}
		written += frames;
		io_record(frames);
	}
	return 0;
}

static AudioServerPlugInDriverInterface interface = {
	NULL, query_interface, add_ref, release, initialize, create_device, destroy_device, device_client, device_client,
	configuration_change, configuration_change, has_property, is_property_settable, get_property_data_size,
	get_property_data, set_property_data, start_io, stop_io, get_zero_time_stamp, will_do_io_operation,
	begin_end_io_operation, do_io_operation, begin_end_io_operation,
};
static AudioServerPlugInDriverInterface *driver = &interface;

/* The factory named in the bundle's Info.plist. */
void *
RedwoodAudio_Create(__unused CFAllocatorRef allocator, CFUUIDRef type)
{
	return CFEqual(type, kAudioServerPlugInTypeUUID) ? &driver : NULL;
}
