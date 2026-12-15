#version 450
layout(set = 0, binding = 0) uniform sampler2D pattern;
layout(location = 0) out vec4 color;
void main() { color = texelFetch(pattern, ivec2(gl_FragCoord.xy) & ivec2(63), 0); }
