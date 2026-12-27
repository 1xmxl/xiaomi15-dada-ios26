#pragma once

#include <speex/speex_echo.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>

/* 10 ms blocks at the HAL's 48 kHz. The render queue, DSP and microphone
 * have independent periods. Give the adaptive filter 260 ms of history. */
#define ECHO_BLOCK 480u
#define ECHO_RING 16384u

struct dada_echo {
	SpeexEchoState *filter;
	int16_t history[ECHO_RING], input[ECHO_BLOCK], output[ECHO_BLOCK];
	unsigned written, read, pending, blocks, resyncs;
	uint64_t input_energy, output_energy;
	bool aligned;
};

static void
echo_reset(struct dada_echo *echo)
{
	SpeexEchoState *filter = echo->filter;
	memset(echo, 0, sizeof(*echo));
	echo->filter = filter;
	if (filter) speex_echo_state_reset(filter);
}

static void
echo_open(struct dada_echo *echo)
{
	int rate = 48000;
	echo->filter = speex_echo_state_init(ECHO_BLOCK, 26 * ECHO_BLOCK);
	if (echo->filter) speex_echo_ctl(echo->filter, SPEEX_ECHO_SET_SAMPLING_RATE, &rate);
	echo_reset(echo);
}

static void
echo_close(struct dada_echo *echo)
{
	if (echo->filter) speex_echo_state_destroy(echo->filter);
	memset(echo, 0, sizeof(*echo));
}

/* Only the speaker callback publishes samples. HAL control changes hold
 * both locks, while the two real-time callbacks never wait for each other. */
static void
echo_render(struct dada_echo *echo, const int16_t *stereo, unsigned frames)
{
	if (!echo->filter) return;
	unsigned head = __atomic_load_n(&echo->written, __ATOMIC_RELAXED);
	for (unsigned i = 0; i < frames; i++) {
		int16_t mono = ((int32_t)stereo[2*i] + stereo[2*i+1]) / 2;
		__atomic_store_n(&echo->history[head++ % ECHO_RING], mono, __ATOMIC_RELAXED);
	}
	__atomic_store_n(&echo->written, head, __ATOMIC_RELEASE);
}

static void
echo_block(struct dada_echo *echo)
{
	int16_t ref[ECHO_BLOCK];
	unsigned head = __atomic_load_n(&echo->written, __ATOMIC_ACQUIRE);
	unsigned available = head - echo->read;
	if (!echo->aligned || available > ECHO_RING / 2) {
		if (available < 4 * ECHO_BLOCK) {
			memcpy(echo->output, echo->input, sizeof(echo->input));
			return;
		}
		if (echo->aligned) {
			speex_echo_state_reset(echo->filter);
			echo->resyncs++;
		}
		echo->aligned = true;
		echo->read = head - 4 * ECHO_BLOCK;
	} else if (available < ECHO_BLOCK) {
		echo->aligned = false;
		echo->resyncs++;
		speex_echo_state_reset(echo->filter);
		memcpy(echo->output, echo->input, sizeof(echo->input));
		return;
	}
	for (unsigned i = 0; i < ECHO_BLOCK; i++) {
		ref[i] = __atomic_load_n(&echo->history[echo->read++ % ECHO_RING], __ATOMIC_RELAXED);
	}
	speex_echo_cancellation(echo->filter, echo->input, ref, echo->output);
	for (unsigned i = 0; i < ECHO_BLOCK; i++) {
		echo->input_energy += (uint32_t)(echo->input[i] * echo->input[i]);
		echo->output_energy += (uint32_t)(echo->output[i] * echo->output[i]);
	}
	echo->blocks++;
}

/* One block of latency, independent of the size of a HAL callback. */
static void
echo_capture(struct dada_echo *echo, int16_t *mono, unsigned frames)
{
	if (!echo->filter) return;
	for (unsigned i = 0; i < frames; i++) {
		echo->input[echo->pending] = mono[i];
		mono[i] = echo->output[echo->pending++];
		if (echo->pending == ECHO_BLOCK) {
			echo_block(echo);
			echo->pending = 0;
		}
	}
}
