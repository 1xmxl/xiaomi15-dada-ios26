source_filename = "dada_sponza_vertex"
target datalayout = "e-p:64:64:64-i1:8:8-i8:8:8-i16:16:16-i32:32:32-i64:64:64-f32:32:32-f64:64:64-v16:16:16-v24:32:32-v32:32:32-v48:64:64-v64:64:64-v96:128:128-v128:128:128-v192:256:256-v256:256:256-v512:512:512-v1024:1024:1024-n8:16:32"
target triple = "air64-apple-ios16.5.0"

%Camera = type { <4 x float>, <4 x float>, <4 x float>, <4 x float> }

define <{ <4 x float>, <4 x float> }> @meshVertex(<3 x float> %xyz, <3 x float> %normal, <2 x float> %uv, %Camera addrspace(1)* %camera) local_unnamed_addr {
  %p0 = getelementptr %Camera, %Camera addrspace(1)* %camera, i32 0, i32 0
  %p1 = getelementptr %Camera, %Camera addrspace(1)* %camera, i32 0, i32 1
  %p2 = getelementptr %Camera, %Camera addrspace(1)* %camera, i32 0, i32 2
  %p3 = getelementptr %Camera, %Camera addrspace(1)* %camera, i32 0, i32 3
  %c0 = load <4 x float>, <4 x float> addrspace(1)* %p0, align 16
  %c1 = load <4 x float>, <4 x float> addrspace(1)* %p1, align 16
  %c2 = load <4 x float>, <4 x float> addrspace(1)* %p2, align 16
  %c3 = load <4 x float>, <4 x float> addrspace(1)* %p3, align 16
  %x = shufflevector <3 x float> %xyz, <3 x float> undef, <4 x i32> zeroinitializer
  %y = shufflevector <3 x float> %xyz, <3 x float> undef, <4 x i32> <i32 1, i32 1, i32 1, i32 1>
  %z = shufflevector <3 x float> %xyz, <3 x float> undef, <4 x i32> <i32 2, i32 2, i32 2, i32 2>
  %mx = fmul <4 x float> %x, %c0
  %my = fmul <4 x float> %y, %c1
  %mz = fmul <4 x float> %z, %c2
  %ab = fadd <4 x float> %mx, %my
  %cd = fadd <4 x float> %mz, %c3
  %projected = fadd <4 x float> %ab, %cd
  %ny = extractelement <3 x float> %normal, i32 1
  %nz = extractelement <3 x float> %normal, i32 2
  %lighting1 = fmul float %ny, 5.000000e-01
  %lighting2 = fmul float %nz, 1.250000e-01
  %lighting = fadd float %lighting1, %lighting2
  %tx = extractelement <2 x float> %uv, i32 0
  %ty = extractelement <2 x float> %uv, i32 1
  %v0 = insertelement <4 x float> zeroinitializer, float %tx, i32 0
  %v1 = insertelement <4 x float> %v0, float %ty, i32 1
  %v2 = insertelement <4 x float> %v1, float %lighting, i32 2
  %out0 = insertvalue <{ <4 x float>, <4 x float> }> undef, <4 x float> %projected, 0
  %out1 = insertvalue <{ <4 x float>, <4 x float> }> %out0, <4 x float> %v2, 1
  ret <{ <4 x float>, <4 x float> }> %out1
}

!air.version = !{!0}
!air.language_version = !{!1}
!air.vertex = !{!2}
!0 = !{i32 2, i32 5, i32 0}
!1 = !{!"Metal", i32 3, i32 0, i32 0}
!2 = !{<{ <4 x float>, <4 x float> }> (<3 x float>, <3 x float>, <2 x float>, %Camera addrspace(1)*)* @meshVertex, !3, !6}
!3 = !{!4, !5}
!4 = !{!"air.position", !"air.arg_type_name", !"float4", !"air.arg_name", !"position"}
!5 = !{!"air.vertex_output", !"user(sponza_varying)", !"air.arg_type_name", !"float4", !"air.arg_name", !"surface"}
!6 = !{!7, !8, !9, !10}
!7 = !{i32 0, !"air.vertex_input", !"air.location_index", i32 0, i32 1, !"air.arg_type_name", !"float3", !"air.arg_name", !"xyz"}
!8 = !{i32 1, !"air.vertex_input", !"air.location_index", i32 1, i32 1, !"air.arg_type_name", !"float3", !"air.arg_name", !"normal"}
!9 = !{i32 2, !"air.vertex_input", !"air.location_index", i32 2, i32 1, !"air.arg_type_name", !"float2", !"air.arg_name", !"uv"}
!10 = !{i32 3, !"air.buffer", !"air.buffer_size", i32 64, !"air.location_index", i32 1, i32 1, !"air.read", !"air.address_space", i32 1, !"air.arg_type_size", i32 64, !"air.arg_type_align_size", i32 16, !"air.arg_type_name", !"float4x4", !"air.arg_name", !"camera"}

