source_filename = "gpu_integer_mix"
target datalayout = "e-p:64:64:64-i1:8:8-i8:8:8-i16:16:16-i32:32:32-i64:64:64-f32:32:32-f64:64:64-v16:16:16-v24:32:32-v32:32:32-v48:64:64-v96:128:128-v128:128:128-v192:256:256-v256:256:256-v512:512:512-v1024:1024:1024-n8:16:32"
target triple = "air64-apple-ios16.5.0"

define void @mixWords(i32 addrspace(1)* %input, i32 addrspace(1)* %output, i32 addrspace(1)* %config, i32 %index) {
entry:
  %src = getelementptr i32, i32 addrspace(1)* %input, i32 %index
  %dst = getelementptr i32, i32 addrspace(1)* %output, i32 %index
  %start = load i32, i32 addrspace(1)* %src, align 4
  %rounds = load i32, i32 addrspace(1)* %config, align 4
  br label %loop
loop:
  %word = phi i32 [ %start, %entry ], [ %next, %loop ]
  %round = phi i32 [ 0, %entry ], [ %counter, %loop ]
  %high = lshr i32 %word, 16
  %mix1 = xor i32 %high, %word
  %mix2 = mul i32 %mix1, 2146121005
  %low = lshr i32 %mix2, 15
  %mix3 = xor i32 %mix2, %low
  %next = add i32 %mix3, %round
  %counter = add i32 %round, 1
  %more = icmp ult i32 %counter, %rounds
  br i1 %more, label %loop, label %done
done:
  store i32 %next, i32 addrspace(1)* %dst, align 4
  ret void
}

!air.kernel = !{!0}
!air.version = !{!1}
!air.language_version = !{!2}
!0 = !{void (i32 addrspace(1)*, i32 addrspace(1)*, i32 addrspace(1)*, i32)* @mixWords, !3, !4}
!1 = !{i32 2, i32 5, i32 0}
!2 = !{!"Metal", i32 3, i32 0, i32 0}
!3 = !{}
!4 = !{!5, !6, !7, !8}
!5 = !{i32 0, !"air.buffer", !"air.location_index", i32 0, i32 1, !"air.read", !"air.address_space", i32 1, !"air.arg_type_size", i32 4, !"air.arg_type_align_size", i32 4, !"air.arg_type_name", !"uint", !"air.arg_name", !"input"}
!6 = !{i32 1, !"air.buffer", !"air.location_index", i32 1, i32 1, !"air.read_write", !"air.address_space", i32 1, !"air.arg_type_size", i32 4, !"air.arg_type_align_size", i32 4, !"air.arg_type_name", !"uint", !"air.arg_name", !"output"}
!7 = !{i32 2, !"air.buffer", !"air.buffer_size", i32 4, !"air.location_index", i32 2, i32 1, !"air.read", !"air.address_space", i32 1, !"air.arg_type_size", i32 4, !"air.arg_type_align_size", i32 4, !"air.arg_type_name", !"uint", !"air.arg_name", !"config"}
!8 = !{i32 3, !"air.thread_position_in_grid", !"air.arg_type_name", !"uint", !"air.arg_name", !"index"}
