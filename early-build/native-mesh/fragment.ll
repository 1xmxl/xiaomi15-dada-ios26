source_filename = "dada_metal_mesh_fragment"
target datalayout = "e-p:64:64:64-i1:8:8-i8:8:8-i16:16:16-i32:32:32-i64:64:64-f32:32:32-f64:64:64-v16:16:16-v24:32:32-v32:32:32-v48:64:64-v64:64:64-v96:128:128-v128:128:128-v192:256:256-v256:256:256-v512:512:512-v1024:1024:1024-n8:16:32"
target triple = "air64-apple-ios16.5.0"

declare { <4 x float>, i8 } @air.read_texture_2d.v4f32(i8 addrspace(1)*, <2 x i32>, i32, i32)

define <{ <4 x float> }> @meshFragment(i8 addrspace(1)* %texture, <4 x float> %position) local_unnamed_addr {
  %xy = shufflevector <4 x float> %position, <4 x float> undef, <2 x i32> <i32 0, i32 1>
  %pixels = fptoui <2 x float> %xy to <2 x i32>
  %coord = and <2 x i32> %pixels, <i32 63, i32 63>
  %texel = call { <4 x float>, i8 } @air.read_texture_2d.v4f32(i8 addrspace(1)* %texture, <2 x i32> %coord, i32 0, i32 0)
  %color = extractvalue { <4 x float>, i8 } %texel, 0
  %out = insertvalue <{ <4 x float> }> undef, <4 x float> %color, 0
  ret <{ <4 x float> }> %out
}

!air.version = !{!0}
!air.language_version = !{!1}
!air.fragment = !{!2}
!0 = !{i32 2, i32 5, i32 0}
!1 = !{!"Metal", i32 3, i32 0, i32 0}
!2 = !{<{ <4 x float> }> (i8 addrspace(1)*, <4 x float>)* @meshFragment, !3, !5}
!3 = !{!4}
!4 = !{!"air.render_target", i32 0, i32 0, !"air.arg_type_name", !"float4", !"air.arg_name", !"out"}
!5 = !{!6, !7}
!6 = !{i32 0, !"air.texture", !"air.location_index", i32 0, i32 1, !"air.read", !"air.arg_type_name", !"texture2d<float, access::read>", !"air.arg_name", !"pattern"}
!7 = !{i32 1, !"air.position", !"air.arg_type_name", !"float4", !"air.arg_name", !"position"}
