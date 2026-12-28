/*
 * Copyright (C) 2012 The Android Open Source Project
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *      http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 */
// Adapted from AOSP FrameTracker::updateStatsLocked via LineageOS
// cff66a74a4940821634fa4a07b3e6da550a41076. V98 uses scanout submissions,
// not fence completion. Bin intervals in refresh periods, separate long gaps.
#pragma once
struct DadaFrameIntervals {
    uint64_t last;
    uint32_t bins[6];
    uint32_t gaps;

    void sample(uint64_t now, uint64_t period) {
        uint64_t prev = last;
        last = now;
        if (!period || !prev || now <= prev) return;
        uint64_t delta = now - prev;
        if (delta / period >= 64) {
            ++gaps;
            return;
        }
        uint64_t periods = delta / period;
        if (delta % period >= period - period / 2) ++periods;
        unsigned i = 0;
        while (i < 5 && periods >= (2u << i)) ++i;
        ++bins[i];
    }
};
