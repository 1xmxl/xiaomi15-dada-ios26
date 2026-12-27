#pragma once

#define DADA_AUDIO_SPEAKER  0u
#define DADA_AUDIO_RECEIVER 1u
#define DADA_AUDIO_IDLE     2u
#define DADA_AUDIO_SET_ROUTE _IOW('r', 6, uint32_t)
