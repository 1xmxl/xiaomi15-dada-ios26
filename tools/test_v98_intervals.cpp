// Build with c++ -std=c++11 tools/test_v98_intervals.cpp -o test-intervals
#include <stdint.h>
#include "../current/v98/DadaFrameIntervals.h"

int main() {
    DadaFrameIntervals empty = {};
    empty.sample(100, 10);
    empty.sample(90, 10);
    empty.sample(90, 10);
    empty.sample(100, 0);
    empty.sample(UINT64_MAX, 10);
    empty.sample(1, 10);
    if (empty.gaps != 1) return 1;
    for (auto n : empty.bins) if (n) return 2;
    const uint64_t periods[] = {1, 9, 10, 1000000000 / 60, 1000000000 / 120, 1000000000 / 144};
    for (uint64_t period : periods) {
        for (unsigned count = 0; count <= 65; ++count) {
            const uint64_t offsets[] = {0, period / 2, (period + 1) / 2, period - 1};
            for (auto offset : offsets) {
                DadaFrameIntervals h = {};
                uint64_t delta = period * count + offset;
                h.sample(100, period);
                h.sample(100 + delta, period);
                if (h.gaps != (delta >= 64 * period)) return 3;
                const uint64_t rounded = (delta + period / 2) / period;
                const unsigned bin = rounded < 2 ? 0 : rounded < 4 ? 1 : rounded < 8 ? 2 :
                                     rounded < 16 ? 3 : rounded < 32 ? 4 : 5;
                for (unsigned i = 0; i < 6; ++i) {
                    if (h.bins[i] != (delta && !h.gaps && i == bin)) return 4;
                }
            }
        }
    }
    return 0;
}
