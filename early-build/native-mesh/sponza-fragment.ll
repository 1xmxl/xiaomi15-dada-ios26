source_filename = "dada_sponza_fragment"
target datalayout = "e-p:64:64:64-i1:8:8-i8:8-i16:16:16-i32:32:32-i64:64:64-f32:32:32-f64:64:64-v16:16:16-v24:32:32-v32:32:32-v48:64:64-v64:64:64-v96:128:128-v128:128:128-v192:256:256-v256:256:256-v512:512:512-v1024:1024:1024-n8:16:32"
target triple = "air64-apple-ios16.5.0"

declare { <4 x float>, i8 } @air.read_texture_2d.v4f32(i8 addrspace(1)*, <2 x i32>, i32, i32)

define <{ <4 x float> }> @meshFragment(i8 addrspace(1)* %texture, <4 x float> %surface, <4 x i32> addrspace(1)* %size) local_unnamed_addr {
  %sizes = load <4 x i32>, <4 x i32> addrspace(1)* %size, align 16
  %dims = shufflevector <4 x i32> %sizes, <4 x i32> undef, <2 x i32> <i32 0, i32 1>
  %lod = extractelement <4 x i32> %sizes, i32 2
  %masks = sub <2 x i32> %dims, <i32 1, i32 1>
  %dimf = uitofp <2 x i32> %dims to <2 x float>
  %uv = shufflevector <4 x float> %surface, <4 x float> undef, <2 x i32> <i32 0, i32 1>
  %pixel = fmul <2 x float> %uv, %dimf
  %origin = fptosi <2 x float> %pixel to <2 x i32>
  %coord = and <2 x i32> %origin, %masks
  %texel = call { <4 x float>, i8 } @air.read_texture_2d.v4f32(i8 addrspace(1)* %texture, <2 x i32> %coord, i32 %lod, i32 0)
  %color = extractvalue { <4 x float>, i8 } %texel, 0
  %shade = extractelement <4 x float> %surface, i32 2
  %light = fadd float %shade, 6.250000e-01
  %light0 = insertelement <4 x float> undef, float %light, i32 0
  %light4 = shufflevector <4 x float> %light0, <4 x float> undef, <4 x i32> zeroinitializer
  %lit = fmul <4 x float> %color, %light4
  %opaque = insertelement <4 x float> %lit, float 1.000000e+00, i32 3
  %out = insertvalue <{ <4 x float> }> undef, <4 x float> %opaque, 0
  ret <{ <4 x float> }> %out
}

!air.version = !{!0}
!air.language_version = !{!1}
!air.fragment = !{!2}
!0 = !{i32 2, i32 5, i32 0}
!1 = !{!"Metal", i32 3, i32 0, i32 0}
!2 = !{<{ <4 x float> }> (i8 addrspace(1)*, <4 x float>, <4 x i32> addrspace(1)*)* @meshFragment, !3, !5}
!3 = !{!4}
!4 = !{!"air.render_target", i32 0, i32 0, !"air.arg_type_name", !"float4", !"air.arg_name", !"out"}
!5 = !{!6, !7, !8}
!6 = !{i32 0, !"air.texture", !"air.location_index", i32 0, i32 1, !"air.read", !"air.arg_type_name", !"texture2d<float, access::read>", !"air.arg_name", !"pattern"}
!7 = !{i32 1, !"air.fragment_input", !"user(sponza_varying)", !"air.center", !"air.perspective", !"air.arg_type_name", !"float4", !"air.arg_name", !"surface"}
!8 = !{i32 2, !"air.buffer", !"air.buffer_size", i32 16, !"air.location_index", i32 0, i32 1, !"air.read", !"air.address_space", i32 1, !"air.arg_type_size", i32 16, !"air.arg_type_align_size", i32 16, !"air.arg_type_name", !"int4", !"air.arg_name", !"size"}

