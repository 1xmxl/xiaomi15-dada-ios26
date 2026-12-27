#pragma once

/* iPhone18,3 display canvas, in UIKit points. Both scanout grids are
 * sampled from the same 3x canvas by MiniFramebufferIsland. */
#define DADA_STATUS_LIFT_PT 8
#define DADA_SENSOR_NATIVE_TOP_PT 14
#define DADA_SENSOR_TOP_PT (DADA_SENSOR_NATIVE_TOP_PT - DADA_STATUS_LIFT_PT)
#define DADA_DISPLAY_SCALE 3
