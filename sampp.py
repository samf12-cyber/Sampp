#!/usr/bin/env python3
"""Sam++ compiler v2.

- Backend: direct x86-64 assembly (Intel syntax), assembled with gcc/as.
- Incremental: the program is split into top-level chunks. Each chunk is
  compiled to its own object file and cached by a hash of its source plus
  the hashes of chunks it depends on (chunks that define variables it uses).
  On recompile, only changed chunks and their dependents are recompiled;
  the rest are reused from .sampp-cache/.

Syntax (C++ style: semicolons and braces, no indentation rules):
    let x = 5;
    print x + 3;
    print "hello " + name;
    if x > 3 {
        print "big";
    }
    loopwhile i = 0; i < 3; i = i + 1 {
        print i;
    }
"""
import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path
import pathlib

CACHE = Path('.sampp-cache')
STRUCTS = {}  # name -> [field, ...]
CONST_NAMES = set()  # filled from source in main(); const cannot be reassigned
FN_NAMES = set()
CHUNK_LINES = []  # start line of each top-level chunk (for error messages)
CLASSES = {}  # name -> {fields, methods, init_params, method_returns, parent}
INTERFACES = {}  # name -> {method: (params, return_type)}
FN_RETURNS = {}  # fn name -> 'int'|'str'|'float'
FN_PARAM_TYPES = {}  # fn name -> [type, ...]
CURRENT_RET = 'int'  # return type of fn chunk being generated
CHECKED = False  # --checked: panic on int64 overflow in + - *
LAMBDA_RETURNS = {}  # lambda id -> return type
LAMBDA_ARITY = {}  # lambda id -> parameter count

RUNTIME_ASM = r'''
.intel_syntax noprefix
.text
.globl print_int
.globl print_str
.globl print_newline
.globl str_concat
.globl str_len
.globl vec_new
.globl vec_push
.globl vec_get
.globl vec_set
.globl vec_len
.globl vec_pop
.globl read_int
.globl panic_bounds
.globl panic_divzero
.globl print_int_nl
.globl print_str_nl
.globl print_float_nl
.globl math_sqrt
.globl math_pow
.globl math_abs
.globl rand_int
.globl now_ms
.globl sleep_ms
.globl write_file
.globl read_file
.globl append_file
.globl input_str
.globl str_eq
.globl char_at
.globl substr
.globl to_upper
.globl to_lower
.globl to_str
.globl to_int
.globl vec_sort
.globl vec_reverse
.globl math_gcd
.globl math_min
.globl math_max
.globl is_prime
.globl map_new
.globl map_set
.globl map_get
.globl map_has
.globl vec_sum
.globl vec_mean
.globl vec_var
.globl vec_std
.globl vec_min
.globl vec_max
.globl dot
.globl linspace
.globl csv_column
.globl plot_ascii
.globl svg_plot
.globl linreg_fit
.globl linreg_slope
.globl linreg_intercept
.globl linreg_predict
.globl kmeans
.globl mlp_xor
.globl panic_stack
.globl checked_add
.globl checked_sub
.globl checked_mul
.globl panic_overflow
.globl math_sin
.globl math_cos
.globl math_tan
.globl math_log
.globl math_exp
.globl lerp
.globl dist
.globl circle_hit
.globl rect_hit
.globl noise1d
.globl bit_and
.globl bit_or
.globl bit_xor
.globl bit_not
.globl shift_left
.globl shift_right
.globl lcm
.globl pow_mod
.globl chess_knight_moves
.globl clamp
.globl sign
.globl factorial
.globl fib_fast
.globl sieve_count
.globl binary_search
.globl hash_str
.globl rand_range
.globl ok_val
.globl err_val
.globl is_ok
.globl unwrap
.globl try_div
.globl assert_eq
.globl date_now
.globl env_get
.globl http_get
.globl base64_encode
.globl url_encode
.globl parallel_sum
.globl group_count
.globl vec_median
.globl vec_mode
.globl vec_percentile
.globl correlation
.globl vec_normalize
.globl mat_mul
.globl mat_transpose
.globl mat_vec_mul
.globl knn_predict
.globl stump_fit
.globl stump_predict
.globl accuracy
.globl grad_descent
.globl logistic_fit
.globl logistic_predict
.globl shuffle_vec
.globl vec_contains
.globl vec_index
.globl vec_count
.globl vec_slice
.globl vec_concat
.globl range_vec
.globl set_from
.globl set_union
.globl set_intersect
.globl set_diff
.globl vec_map
.globl vec_filter
.globl vec_reduce
.globl str_contains
.globl starts_with
.globl ends_with
.globl str_replace
.globl str_trim
.globl str_repeat
.globl split_count
.globl split_get
.globl join_vec
.globl map_to_json
.globl json_get_int
.globl regex_match
.globl mem_alloc

# print_int(rdi = signed integer)
print_int:
    push rbp
    mov rbp, rsp
    sub rsp, 40
    lea rsi, [rbp - 1]
    mov byte ptr [rsi], 0
    mov rax, rdi
    xor r8d, r8d
    cmp rax, 0
    jge .Lpi_pos
    neg rax
    mov r8d, 1
.Lpi_pos:
    mov rcx, 10
.Lpi_loop:
    xor edx, edx
    div rcx
    add dl, 48
    dec rsi
    mov [rsi], dl
    test rax, rax
    jnz .Lpi_loop
    test r8d, r8d
    jz .Lpi_write
    dec rsi
    mov byte ptr [rsi], 45
.Lpi_write:
    lea rdx, [rbp - 1]
    sub rdx, rsi
    mov rax, 1
    mov rdi, 1
    syscall
    add rsp, 40
    pop rbp
    ret

# print_str(rdi = char*)
print_str:
    push rbp
    mov rbp, rsp
    push rbx
    mov rbx, rdi
    call str_len
    mov rdx, rax
    mov rsi, rbx
    mov rax, 1
    mov rdi, 1
    syscall
    pop rbx
    pop rbp
    ret

print_newline:
    push rbp
    mov rbp, rsp
    sub rsp, 16
    mov byte ptr [rsp], 10
    mov rax, 1
    mov rdi, 1
    mov rsi, rsp
    mov rdx, 1
    syscall
    add rsp, 16
    pop rbp
    ret

# str_len(rdi = char*) -> rax
str_len:
    xor eax, eax
.Lsl_loop:
    cmp byte ptr [rdi + rax], 0
    je .Lsl_done
    inc rax
    jmp .Lsl_loop
.Lsl_done:
    ret

# str_concat(rdi = a, rsi = b) -> rax = buffer with a+b
str_concat:
    push rbp
    mov rbp, rsp
    push rbx
    push r12
    push r13
    mov rbx, rdi
    mov r12, rsi
    lea r13, [rip + concat_buf]
    xor ecx, ecx
.Lsc_a:
    cmp rcx, 262140
    jae .Lsc_trunc
    mov al, [rbx + rcx]
    test al, al
    jz .Lsc_b_start
    mov [r13 + rcx], al
    inc rcx
    jmp .Lsc_a
.Lsc_b_start:
    xor edx, edx
.Lsc_b:
    cmp rcx, 262140
    jae .Lsc_trunc
    mov al, [r12 + rdx]
    mov [r13 + rcx], al
    test al, al
    jz .Lsc_done
    inc rcx
    inc rdx
    jmp .Lsc_b
.Lsc_trunc:
    mov byte ptr [r13 + rcx], 0
.Lsc_done:
    mov rax, r13
    pop r13
    pop r12
    pop rbx
    pop rbp
    ret

# mem_alloc(rdi = bytes) -> rax = ptr (bump allocator over one mmap)
mem_alloc:
    push rbx
    push r12
    mov r12, rdi
    mov rax, [rip + heap_ptr]
    test rax, rax
    jnz .Lma_have
    mov rax, 9
    xor edi, edi
    mov rsi, 1073741824
    mov rdx, 3
    mov r10, 0x22
    mov r8, -1
    xor r9d, r9d
    syscall
    mov [rip + heap_ptr], rax
.Lma_have:
    mov rbx, [rip + heap_ptr]
    mov rax, rbx
    add rbx, r12
    add rbx, 15
    and rbx, -16
    mov [rip + heap_ptr], rbx
    pop r12
    pop rbx
    ret

# vec layout: [len][cap][data...]  elements are int64
vec_new:
    push rbp
    mov rbp, rsp
    mov rdi, 16 + 8*16
    call mem_alloc
    mov qword ptr [rax], 0
    mov qword ptr [rax + 8], 16
    pop rbp
    ret

# vec_push(rdi = vec, rsi = value) -> rax = vec (may move on grow)
vec_push:
    push rbp
    mov rbp, rsp
    push rbx
    push r12
    push r13
    mov rbx, rdi
    mov r12, rsi
    mov rax, [rbx]
    cmp rax, [rbx + 8]
    jl .Lvp_room
    mov r13, [rbx + 8]
    shl r13, 1
    lea rdi, [r13*8 + 16]
    call mem_alloc
    mov rcx, [rbx]
    mov [rax], rcx
    mov [rax + 8], r13
    xor ecx, ecx
.Lvp_copy:
    cmp rcx, [rbx]
    jge .Lvp_copied
    mov rdx, [rbx + 16 + rcx*8]
    mov [rax + 16 + rcx*8], rdx
    inc rcx
    jmp .Lvp_copy
.Lvp_copied:
    mov rbx, rax
.Lvp_room:
    mov rax, [rbx]
    mov [rbx + 16 + rax*8], r12
    inc qword ptr [rbx]
    mov rax, rbx
    pop r13
    pop r12
    pop rbx
    pop rbp
    ret

# vec_get(rdi = vec, rsi = index) -> rax
vec_get:
    cmp rsi, 0
    jl panic_bounds
    cmp rsi, [rdi]
    jge panic_bounds
    mov rax, [rdi + 16 + rsi*8]
    ret

# vec_set(rdi = vec, rsi = index, rdx = value) -> rax = vec
vec_set:
    cmp rsi, 0
    jl panic_bounds
    cmp rsi, [rdi]
    jge panic_bounds
    mov [rdi + 16 + rsi*8], rdx
    mov rax, rdi
    ret

vec_len:
    mov rax, [rdi]
    ret

# vec_pop(rdi = vec) -> rax = last element
vec_pop:
    cmp qword ptr [rdi], 0
    je panic_bounds
    dec qword ptr [rdi]
    mov rax, [rdi]
    mov rax, [rdi + 16 + rax*8]
    ret

# read_int() -> rax : read a signed integer from stdin
read_int:
    push rbp
    mov rbp, rsp
    push rbx
    push r12
    xor ebx, ebx
    xor r12d, r12d
.Lri_loop:
    sub rsp, 16
    mov rax, 0
    mov rdi, 0
    mov rsi, rsp
    mov rdx, 1
    syscall
    cmp rax, 0
    jle .Lri_done_pop
    movzx eax, byte ptr [rsp]
    add rsp, 16
    cmp al, 45
    jne .Lri_digit
    mov r12d, 1
    jmp .Lri_loop
.Lri_digit:
    cmp al, 48
    jl .Lri_done
    cmp al, 57
    jg .Lri_done
    imul rbx, rbx, 10
    movzx eax, al
    sub rax, 48
    add rbx, rax
    jmp .Lri_loop
.Lri_done_pop:
    add rsp, 16
.Lri_done:
    mov rax, rbx
    test r12d, r12d
    jz .Lri_ret
    neg rax
.Lri_ret:
    pop r12
    pop rbx
    pop rbp
    ret

panic_bounds:
    lea rsi, [rip + msg_bounds]
    mov rdx, 33
    jmp panic_write
panic_divzero:
    lea rsi, [rip + msg_divzero]
    mov rdx, 30
    jmp panic_write
panic_overflow:
    lea rsi, [rip + msg_overflow]
    mov rdx, 30
panic_write:
    mov rax, 1
    mov rdi, 2
    syscall
    mov rax, 60
    mov rdi, 1
    syscall

.globl exit_prog
exit_prog:
    mov rax, 60
    xor edi, edi
    syscall

print_int_nl:
    push rbp
    mov rbp, rsp
    call print_int
    call print_newline
    pop rbp
    ret
print_str_nl:
    push rbp
    mov rbp, rsp
    call print_str
    call print_newline
    pop rbp
    ret

.section .rodata
msg_bounds: .ascii "Sam++ panic: index out of bounds\n"
msg_divzero: .ascii "Sam++ panic: division by zero\n"
msg_overflow: .ascii "Sam++ panic: integer overflow\n"
msg_inf: .ascii "inf\n"
msg_ninf: .ascii "-inf\n"
msg_nan: .ascii "nan\n"
.text

# print_float_nl(rdi = double bits)
print_float_nl:
    push rbp
    mov rbp, rsp
    push rbx
    push r12
    mov rax, rdi
    mov rcx, rax
    shr rcx, 52
    and rcx, 0x7ff
    cmp rcx, 0x7ff
    jne .Lpf_normal
    mov rcx, rax
    shl rcx, 12
    lea rsi, [rip + msg_nan]
    mov rdx, 4
    test rcx, rcx
    jnz .Lpf_special
    lea rsi, [rip + msg_inf]
    mov rdx, 4
    test rax, rax
    jns .Lpf_special
    lea rsi, [rip + msg_ninf]
    mov rdx, 5
.Lpf_special:
    mov rax, 1
    mov rdi, 1
    syscall
    jmp .Lpf_done
.Lpf_normal:
    movq xmm0, rdi
    xorpd xmm1, xmm1
    comisd xmm0, xmm1
    jae .Lpf_pos
    push rax
    sub rsp, 8
    mov byte ptr [rsp], 45
    mov rax, 1
    mov rdi, 1
    mov rsi, rsp
    mov rdx, 1
    syscall
    add rsp, 8
    pop rax
    mov rax, 0x8000000000000000
    movq xmm1, rax
    xorpd xmm0, xmm1
.Lpf_pos:
    cvttsd2si rbx, xmm0
    cvtsi2sd xmm1, rbx
    subsd xmm0, xmm1
    mov rax, 1000000
    cvtsi2sd xmm1, rax
    mulsd xmm0, xmm1
    cvttsd2si r12, xmm0
    mov rdi, rbx
    call print_int
    test r12, r12
    jz .Lpf_nl
    sub rsp, 16
    mov byte ptr [rsp], 46
    mov rax, 1
    mov rdi, 1
    mov rsi, rsp
    mov rdx, 1
    syscall
    add rsp, 16
    # print fraction with leading zeros, trim trailing zeros
    mov rax, r12
    sub rsp, 16
    lea rsi, [rsp]
    mov byte ptr [rsi + 6], 0
    mov rcx, 10
    mov r8, 6
.Lpf_frac:
    xor edx, edx
    div rcx
    add dl, 48
    dec r8
    mov [rsi + r8], dl
    test r8, r8
    jnz .Lpf_frac
    mov r8, 6
.Lpf_trim:
    cmp byte ptr [rsi + r8 - 1], 48
    jne .Lpf_write
    dec r8
    jmp .Lpf_trim
.Lpf_write:
    mov rdx, r8
    mov rax, 1
    mov rdi, 1
    syscall
    add rsp, 16
.Lpf_nl:
    call print_newline
.Lpf_done:
    pop r12
    pop rbx
    pop rbp
    ret

math_sqrt:
    movq xmm0, rdi
    sqrtsd xmm0, xmm0
    movq rax, xmm0
    ret
math_pow:
    push rbx
    push r12
    mov rbx, 1
    mov r12, rsi
.Lmp_loop:
    test r12, r12
    jle .Lmp_done
    imul rbx, rdi
    dec r12
    jmp .Lmp_loop
.Lmp_done:
    mov rax, rbx
    pop r12
    pop rbx
    ret
math_abs:
    mov rax, rdi
    cmp rax, 0
    jge .Lma_done
    neg rax
.Lma_done:
    ret
rand_int:
    push rbx
    mov rbx, rdi
    test rbx, rbx
    jg .Lrnd_ok
    xor eax, eax
    pop rbx
    ret
.Lrnd_ok:
    mov rax, [rip + rand_state]
    test rax, rax
    jnz .Lrnd_have
    mov rax, 88172645463325252
.Lrnd_have:
    mov rcx, rax
    shl rcx, 13
    xor rax, rcx
    mov rcx, rax
    shr rcx, 7
    xor rax, rcx
    mov rcx, rax
    shl rcx, 17
    xor rax, rcx
    mov [rip + rand_state], rax
    xor edx, edx
    div rbx
    mov rax, rdx
    pop rbx
    ret
now_ms:
    sub rsp, 32
    mov rax, 228
    xor edi, edi
    mov rsi, rsp
    syscall
    mov rax, [rsp]
    imul rax, rax, 1000
    mov rcx, [rsp + 8]
    mov rdx, rcx
    shr rdx, 20
    add rax, rdx
    add rsp, 32
    ret
sleep_ms:
    test rdi, rdi
    jg .Lsleep_ok
    xor eax, eax
    ret
.Lsleep_ok:
    sub rsp, 32
    mov rax, rdi
    xor edx, edx
    mov rcx, 1000
    div rcx
    mov [rsp], rax
    imul rdx, rdx, 1000000
    mov [rsp + 8], rdx
    mov rax, 35
    mov rdi, rsp
    xor esi, esi
    syscall
    add rsp, 32
    xor eax, eax
    ret
# write_file(rdi = path, rsi = text) -> rax 0
write_file:
    push rbx
    push r12
    mov r12, rsi
    mov rax, 2
    mov rsi, 0x241
    mov rdx, 0x1a4
    syscall
    mov rbx, rax
    mov rdi, r12
    call str_len
    mov rdx, rax
    mov rsi, r12
    mov rdi, rbx
    mov rax, 1
    syscall
    mov rax, 3
    mov rdi, rbx
    syscall
    xor eax, eax
    pop r12
    pop rbx
    ret
# read_file(rdi = path) -> rax = text buffer
read_file:
    push rbx
    mov rax, 2
    xor esi, esi
    xor edx, edx
    syscall
    mov rbx, rax
    lea rsi, [rip + file_buf]
    mov rdx, 1048575
    mov rdi, rbx
    xor eax, eax
    syscall
    lea rcx, [rip + file_buf]
    mov byte ptr [rcx + rax], 0
    mov rax, 3
    mov rdi, rbx
    syscall
    lea rax, [rip + file_buf]
    pop rbx
    ret

.text
append_file:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call append_file_c
    leave
    ret
input_str:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call input_str_c
    leave
    ret
str_eq:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call str_eq_c
    leave
    ret
char_at:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call char_at_c
    leave
    ret
substr:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call substr_c
    leave
    ret
to_upper:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call to_upper_c
    leave
    ret
to_lower:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call to_lower_c
    leave
    ret
to_str:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call to_str_c
    leave
    ret
to_int:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call to_int_c
    leave
    ret
vec_sort:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call vec_sort_c
    leave
    ret
vec_reverse:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call vec_reverse_c
    leave
    ret
math_gcd:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call math_gcd_c
    leave
    ret
math_min:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call math_min_c
    leave
    ret
math_max:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call math_max_c
    leave
    ret
is_prime:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call is_prime_c
    leave
    ret
map_new:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call map_new_c
    leave
    ret
map_set:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call map_set_c
    leave
    ret
map_get:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call map_get_c
    leave
    ret
map_has:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call map_has_c
    leave
    ret
.text
vec_sum:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call vec_sum_c
    leave
    ret
vec_mean:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call vec_mean_c
    movq rax, xmm0
    leave
    ret
vec_var:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call vec_var_c
    movq rax, xmm0
    leave
    ret
vec_std:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call vec_std_c
    movq rax, xmm0
    leave
    ret
vec_min:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call vec_min_c
    leave
    ret
vec_max:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call vec_max_c
    leave
    ret
dot:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call dot_c
    leave
    ret
linspace:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call linspace_c
    leave
    ret
csv_column:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call csv_column_c
    leave
    ret
plot_ascii:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call plot_ascii_c
    leave
    ret
svg_plot:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call svg_plot_c
    leave
    ret
linreg_fit:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call linreg_fit_c
    leave
    ret
linreg_slope:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call linreg_slope_c
    movq rax, xmm0
    leave
    ret
linreg_intercept:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call linreg_intercept_c
    movq rax, xmm0
    leave
    ret
linreg_predict:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call linreg_predict_c
    movq rax, xmm0
    leave
    ret
kmeans:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call kmeans_c
    leave
    ret
mlp_xor:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call mlp_xor_c
    leave
    ret
.text
vec_contains:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call vec_contains_c
    leave
    ret
vec_index:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call vec_index_c
    leave
    ret
vec_count:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call vec_count_c
    leave
    ret
vec_slice:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call vec_slice_c
    leave
    ret
vec_concat:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call vec_concat_c
    leave
    ret
range_vec:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call range_vec_c
    leave
    ret
set_from:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call set_from_c
    leave
    ret
set_union:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call set_union_c
    leave
    ret
set_intersect:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call set_intersect_c
    leave
    ret
set_diff:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call set_diff_c
    leave
    ret
vec_map:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call vec_map_c
    leave
    ret
vec_filter:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call vec_filter_c
    leave
    ret
vec_reduce:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call vec_reduce_c
    leave
    ret
str_contains:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call str_contains_c
    leave
    ret
starts_with:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call starts_with_c
    leave
    ret
ends_with:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call ends_with_c
    leave
    ret
str_replace:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call str_replace_c
    leave
    ret
str_trim:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call str_trim_c
    leave
    ret
str_repeat:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call str_repeat_c
    leave
    ret
split_count:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call split_count_c
    leave
    ret
split_get:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call split_get_c
    leave
    ret
join_vec:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call join_vec_c
    leave
    ret
map_to_json:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call map_to_json_c
    leave
    ret
json_get_int:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call json_get_int_c
    leave
    ret
regex_match:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call regex_match_c
    leave
    ret
.text
vec_median:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call vec_median_c
    movq rax, xmm0
    leave
    ret
vec_mode:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call vec_mode_c
    leave
    ret
vec_percentile:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call vec_percentile_c
    movq rax, xmm0
    leave
    ret
correlation:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call correlation_c
    movq rax, xmm0
    leave
    ret
vec_normalize:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call vec_normalize_c
    leave
    ret
mat_mul:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call mat_mul_c
    leave
    ret
mat_transpose:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call mat_transpose_c
    leave
    ret
mat_vec_mul:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call mat_vec_mul_c
    leave
    ret
knn_predict:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call knn_predict_c
    leave
    ret
stump_fit:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call stump_fit_c
    leave
    ret
stump_predict:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call stump_predict_c
    leave
    ret
accuracy:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call accuracy_c
    movq rax, xmm0
    leave
    ret
grad_descent:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call grad_descent_c
    movq rax, xmm0
    leave
    ret
logistic_fit:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call logistic_fit_c
    leave
    ret
logistic_predict:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call logistic_predict_c
    movq rax, xmm0
    leave
    ret
shuffle_vec:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call shuffle_vec_c
    leave
    ret
.text
clamp:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call clamp_c
    leave
    ret
sign:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call sign_c
    leave
    ret
factorial:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call factorial_c
    leave
    ret
fib_fast:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call fib_fast_c
    leave
    ret
sieve_count:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call sieve_count_c
    leave
    ret
binary_search:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call binary_search_c
    leave
    ret
hash_str:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call hash_str_c
    leave
    ret
rand_range:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call rand_range_c
    leave
    ret
ok_val:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call ok_val_c
    leave
    ret
err_val:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call err_val_c
    leave
    ret
is_ok:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call is_ok_c
    leave
    ret
unwrap:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call unwrap_c
    leave
    ret
try_div:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call try_div_c
    leave
    ret
assert_eq:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call assert_eq_c
    leave
    ret
date_now:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call date_now_c
    leave
    ret
env_get:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call env_get_c
    leave
    ret
http_get:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call http_get_c
    leave
    ret
base64_encode:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call base64_encode_c
    leave
    ret
url_encode:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call url_encode_c
    leave
    ret
parallel_sum:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call parallel_sum_c
    leave
    ret
group_count:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call group_count_c
    leave
    ret
.text
math_sin:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call math_sin_c
    movq rax, xmm0
    leave
    ret
math_cos:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call math_cos_c
    movq rax, xmm0
    leave
    ret
math_tan:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call math_tan_c
    movq rax, xmm0
    leave
    ret
math_log:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call math_log_c
    movq rax, xmm0
    leave
    ret
math_exp:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call math_exp_c
    movq rax, xmm0
    leave
    ret
lerp:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call lerp_c
    leave
    ret
dist:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call dist_c
    movq rax, xmm0
    leave
    ret
circle_hit:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call circle_hit_c
    leave
    ret
rect_hit:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call rect_hit_c
    leave
    ret
noise1d:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call noise1d_c
    movq rax, xmm0
    leave
    ret
bit_and:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call bit_and_c
    leave
    ret
bit_or:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call bit_or_c
    leave
    ret
bit_xor:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call bit_xor_c
    leave
    ret
bit_not:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call bit_not_c
    leave
    ret
shift_left:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call shift_left_c
    leave
    ret
shift_right:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call shift_right_c
    leave
    ret
lcm:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call lcm_c
    leave
    ret
pow_mod:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call pow_mod_c
    leave
    ret
chess_knight_moves:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call chess_knight_moves_c
    leave
    ret
.text
panic_stack:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call panic_stack_c
    leave
    ret
checked_add:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call checked_add_c
    leave
    ret
checked_sub:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call checked_sub_c
    leave
    ret
checked_mul:
    push rbp
    mov rbp, rsp
    and rsp, -16
    call checked_mul_c
    leave
    ret
.section .bss
rand_state: .skip 8
file_buf: .skip 1048576

heap_ptr: .skip 8

concat_buf: .skip 262144
.section .note.GNU-stack,"",@progbits
'''


RUNTIME_C = '#include <stdio.h>\n#include <stdlib.h>\n#include <string.h>\n#include <ctype.h>\nlong long vec_push(long long,long long);\nlong long append_file_c(const char*p,const char*t){FILE*f=fopen(p,"a");if(!f)return 1;fputs(t,f);fclose(f);return 0;}\nstatic char inbuf[131072]; const char*input_str_c(void){if(!fgets(inbuf,sizeof inbuf,stdin))inbuf[0]=0;inbuf[strcspn(inbuf,"\\n")]=0;return inbuf;}\nlong long str_eq_c(const char*a,const char*b){return strcmp(a,b)==0;}\nlong long char_at_c(const char*s,long long i){if(i<0||i>=(long long)strlen(s))return -1;return (unsigned char)s[i];}\nstatic char subbuf[131072]; const char*substr_c(const char*s,long long a,long long n){if(a<0)a=0; if(a>(long long)strlen(s))a=strlen(s); if(n<0)n=0; if(a<0)a=0;if(a>(long long)strlen(s))a=strlen(s);if(n<0)n=0;snprintf(subbuf,sizeof subbuf,"%.*s",(int)n,s+a);return subbuf;}\nstatic char casebuf[131072]; const char*to_upper_c(const char*s){int i;for(i=0;s[i]&&i<131071;i++)casebuf[i]=toupper((unsigned char)s[i]);casebuf[i]=0;return casebuf;}\nconst char*to_lower_c(const char*s){int i;for(i=0;s[i]&&i<131071;i++)casebuf[i]=tolower((unsigned char)s[i]);casebuf[i]=0;return casebuf;}\nstatic char numbuf[32]; const char*to_str_c(long long n){snprintf(numbuf,sizeof numbuf,"%lld",n);return numbuf;}\nlong long to_int_c(const char*s){return atoll(s);}\nstatic int cmp_ll(const void*a,const void*b){long long x=*(long long*)a,y=*(long long*)b;return (x>y)-(x<y);}\nlong long vec_sort_c(long long v){long long*d=(long long*)v;qsort(d+2,d[0],8,cmp_ll);return v;}\nlong long vec_reverse_c(long long v){long long*d=(long long*)v;for(long long i=0,j=d[0]-1;i<j;i++,j--){long long t=d[2+i];d[2+i]=d[2+j];d[2+j]=t;}return v;}\nlong long math_gcd_c(long long a,long long b){if(a<0)a=-a;if(b<0)b=-b;while(b){long long t=a%b;a=b;b=t;}return a;}\nlong long math_min_c(long long a,long long b){return a<b?a:b;}\nlong long math_max_c(long long a,long long b){return a>b?a:b;}\nlong long is_prime_c(long long n){if(n<2)return 0;for(long long i=2;i*i<=n;i++)if(n%i==0)return 0;return 1;}\nlong long vec_new(void); long long map_new_c(void){return vec_new();}\nlong long map_set_c(long long m,const char*k,long long val){long long*d=(long long*)m;for(long long i=0;i<d[0];i+=2)if(strcmp((char*)d[2+i],k)==0){d[3+i]=val;return m;}m=vec_push(m,(long long)k);return vec_push(m,val);}\nlong long map_get_c(long long m,const char*k){long long*d=(long long*)m;for(long long i=0;i<d[0];i+=2)if(strcmp((char*)d[2+i],k)==0)return d[3+i];return 0;}\nlong long map_has_c(long long m,const char*k){long long*d=(long long*)m;for(long long i=0;i<d[0];i+=2)if(strcmp((char*)d[2+i],k)==0)return 1;return 0;}\n\n#include <math.h>\ntypedef struct{ long long len,cap,data[]; } DVec;\nlong long vec_new(void); long long vec_push(long long,long long);\nstatic DVec*dv(long long v){ return (DVec*)v; }\nlong long vec_sum_c(long long v){ long long s=0; for(long long i=0;i<dv(v)->len;i++)s+=dv(v)->data[i]; return s; }\ndouble vec_mean_c(long long v){ return dv(v)->len? (double)vec_sum_c(v)/dv(v)->len:0; }\ndouble vec_var_c(long long v){ double m=vec_mean_c(v),s=0; for(long long i=0;i<dv(v)->len;i++){ double d=dv(v)->data[i]-m; s+=d*d; } return dv(v)->len? s/dv(v)->len:0; }\ndouble vec_std_c(long long v){ return sqrt(vec_var_c(v)); }\nlong long vec_min_c(long long v){ if(!dv(v)->len)return 0; long long m=dv(v)->data[0]; for(long long i=1;i<dv(v)->len;i++) if(dv(v)->data[i]<m)m=dv(v)->data[i]; return m; }\nlong long vec_max_c(long long v){ if(!dv(v)->len)return 0; long long m=dv(v)->data[0]; for(long long i=1;i<dv(v)->len;i++) if(dv(v)->data[i]>m)m=dv(v)->data[i]; return m; }\nlong long dot_c(long long a,long long b){ long long s=0,n=dv(a)->len<dv(b)->len?dv(a)->len:dv(b)->len; for(long long i=0;i<n;i++)s+=dv(a)->data[i]*dv(b)->data[i]; return s; }\nlong long linspace_c(long long a,long long b,long long n){ long long v=vec_new(); for(long long i=0;i<n;i++) v=vec_push(v, n>1? a+(b-a)*i/(n-1):a); return v; }\nlong long csv_column_c(const char*path,long long col){ FILE*f=fopen(path,"r"); long long v=vec_new(); if(!f)return v; char line[131072]; int first=1; while(fgets(line,sizeof line,f)){ if(first){first=0; continue;} char*p=line; for(long long i=0;i<col;i++){ p=strchr(p,\',\'); if(!p)break; p++; } if(p) v=vec_push(v,atoll(p)); } fclose(f); return v; }\nlong long plot_ascii_c(long long v){ long long mx=vec_max_c(v); for(long long i=0;i<dv(v)->len;i++){ printf("%4lld |",dv(v)->data[i]); int bars=mx? (int)(dv(v)->data[i]*40/mx):0; for(int j=0;j<bars;j++)putchar(\'#\'); putchar(\'\\n\'); } return 0; }\nlong long svg_plot_c(const char*path,long long v){ FILE*f=fopen(path,"w"); if(!f)return 1; long long mx=vec_max_c(v); fprintf(f,"<svg xmlns=\'http://www.w3.org/2000/svg\' width=\'640\' height=\'400\'><rect width=\'640\' height=\'400\' fill=\'#111\'/><polyline fill=\'none\' stroke=\'#4ade80\' stroke-width=\'3\' points=\'"); for(long long i=0;i<dv(v)->len;i++){ double x=dv(v)->len>1? 20+600.0*i/(dv(v)->len-1):320; double y=mx? 380-340.0*dv(v)->data[i]/mx:380; fprintf(f,"%.1f,%.1f ",x,y); } fprintf(f,"\'/></svg>"); fclose(f); return 0; }\n/* Linear regression y = slope*x + intercept, values x1000 as int */\nstatic double lr_slope, lr_intercept;\nlong long linreg_fit_c(long long xs,long long ys){ double mx=vec_mean_c(xs),my=vec_mean_c(ys),num=0,den=0; long long n=dv(xs)->len<dv(ys)->len?dv(xs)->len:dv(ys)->len; for(long long i=0;i<n;i++){ num+=(dv(xs)->data[i]-mx)*(dv(ys)->data[i]-my); den+=(dv(xs)->data[i]-mx)*(dv(xs)->data[i]-mx); } lr_slope=den?num/den:0; lr_intercept=my-lr_slope*mx; return 0; }\ndouble linreg_slope_c(void){ return lr_slope; }\ndouble linreg_intercept_c(void){ return lr_intercept; }\ndouble linreg_predict_c(long long x){ return lr_slope*x+lr_intercept; }\n/* K-means 1D, returns labels vec */\nlong long kmeans_c(long long v,long long k){ if(k<=0||!dv(v)->len)return vec_new(); long long n=dv(v)->len; double*c=malloc(k*8); for(long long i=0;i<k;i++)c[i]=dv(v)->data[n*i/k]; long long labels=vec_new(); for(long long i=0;i<n;i++)labels=vec_push(labels,0); for(int it=0;it<100;it++){ double*sum=calloc(k,8); long long*cnt=calloc(k,8); for(long long i=0;i<n;i++){ long long best=0; double bd=1e300; for(long long j=0;j<k;j++){ double d=fabs(dv(v)->data[i]-c[j]); if(d<bd){bd=d;best=j;} } dv(labels)->data[i]=best; sum[best]+=dv(v)->data[i]; cnt[best]++; } for(long long j=0;j<k;j++) if(cnt[j])c[j]=sum[j]/cnt[j]; free(sum); free(cnt); } free(c); return labels; }\n/* Tiny MLP 2-8-1 trained on XOR-style data given as vecs, returns accuracy x100 */\nstatic double sig(double x){ return 1/(1+exp(-x)); }\nlong long mlp_xor_c(long long epochs){ double w1[2][8],b1[8],w2[8],b2=0; unsigned long long s=12345; for(int i=0;i<2;i++)for(int j=0;j<8;j++){ s=s*6364136223846793005ULL+1; w1[i][j]=((s>>33)%2000)/1000.0-1; } for(int j=0;j<8;j++){ b1[j]=0; s=s*6364136223846793005ULL+1; w2[j]=((s>>33)%2000)/1000.0-1; } double X[4][2]={{0,0},{0,1},{1,0},{1,1}},Y[4]={0,1,1,0}; for(long long e=0;e<epochs;e++)for(int n=0;n<4;n++){ double h[8]; for(int j=0;j<8;j++)h[j]=sig(X[n][0]*w1[0][j]+X[n][1]*w1[1][j]+b1[j]); double z=b2; for(int j=0;j<8;j++)z+=h[j]*w2[j]; double o=sig(z),d=(o-Y[n])*o*(1-o); for(int j=0;j<8;j++){ double dh=d*w2[j]*h[j]*(1-h[j]); w2[j]-=0.5*d*h[j]; w1[0][j]-=0.5*dh*X[n][0]; w1[1][j]-=0.5*dh*X[n][1]; b1[j]-=0.5*dh; } b2-=0.5*d; } int ok=0; for(int n=0;n<4;n++){ double h[8]; for(int j=0;j<8;j++)h[j]=sig(X[n][0]*w1[0][j]+X[n][1]*w1[1][j]+b1[j]); double z=b2; for(int j=0;j<8;j++)z+=h[j]*w2[j]; if((sig(z)>0.5)==(Y[n]>0.5))ok++; } return ok*25; }\n\n/* Batch1: Python/Haskell/C# style collections + strings */\nlong long vec_contains_c(long long v,long long x){ for(long long i=0;i<dv(v)->len;i++) if(dv(v)->data[i]==x) return 1; return 0; }\nlong long vec_index_c(long long v,long long x){ for(long long i=0;i<dv(v)->len;i++) if(dv(v)->data[i]==x) return i; return -1; }\nlong long vec_count_c(long long v,long long x){ long long c=0; for(long long i=0;i<dv(v)->len;i++) if(dv(v)->data[i]==x)c++; return c; }\nlong long vec_slice_c(long long v,long long a,long long b){ if(a<0)a=0; if(b>dv(v)->len)b=dv(v)->len; long long r=vec_new(); for(long long i=a;i<b;i++) r=vec_push(r,dv(v)->data[i]); return r; }\nlong long vec_concat_c(long long a,long long b){ long long r=vec_new(); for(long long i=0;i<dv(a)->len;i++)r=vec_push(r,dv(a)->data[i]); for(long long i=0;i<dv(b)->len;i++)r=vec_push(r,dv(b)->data[i]); return r; }\nlong long range_vec_c(long long a,long long b){ long long r=vec_new(); for(long long i=a;i<b;i++)r=vec_push(r,i); return r; }\nlong long set_from_c(long long v){ long long r=vec_new(); for(long long i=0;i<dv(v)->len;i++) if(!vec_contains_c(r,dv(v)->data[i])) r=vec_push(r,dv(v)->data[i]); return r; }\nlong long set_union_c(long long a,long long b){ return set_from_c(vec_concat_c(a,b)); }\nlong long set_intersect_c(long long a,long long b){ long long r=vec_new(); for(long long i=0;i<dv(a)->len;i++) if(vec_contains_c(b,dv(a)->data[i])&&!vec_contains_c(r,dv(a)->data[i])) r=vec_push(r,dv(a)->data[i]); return r; }\nlong long set_diff_c(long long a,long long b){ long long r=vec_new(); for(long long i=0;i<dv(a)->len;i++) if(!vec_contains_c(b,dv(a)->data[i])) r=vec_push(r,dv(a)->data[i]); return r; }\nstatic long long apply_op(long long x,long long op){ switch(op){case 1:return x*x;case 2:return x*2;case 3:return -x;case 4:return x+1;case 5:return x<0?-x:x;case 6:return x*x*x;default:return x;} }\nlong long vec_map_c(long long v,long long op){ long long r=vec_new(); for(long long i=0;i<dv(v)->len;i++)r=vec_push(r,apply_op(dv(v)->data[i],op)); return r; }\nlong long vec_filter_c(long long v,long long op,long long x){ long long r=vec_new(); for(long long i=0;i<dv(v)->len;i++){ long long e=dv(v)->data[i],keep=0; switch(op){case 1:keep=e>x;break;case 2:keep=e<x;break;case 3:keep=e%2==0;break;case 4:keep=e%2!=0;break;case 5:keep=e!=x;break;case 6:keep=e==x;break;} if(keep)r=vec_push(r,e);} return r; }\nlong long vec_reduce_c(long long v,long long op){ if(op==2){ long long p=1; for(long long i=0;i<dv(v)->len;i++)p*=dv(v)->data[i]; return p; } return vec_sum_c(v); }\nlong long str_contains_c(const char*s,const char*sub){ return strstr(s,sub)!=NULL; }\nlong long starts_with_c(const char*s,const char*pre){ return strncmp(s,pre,strlen(pre))==0; }\nlong long ends_with_c(const char*s,const char*suf){ size_t a=strlen(s),b=strlen(suf); return a>=b&&strcmp(s+a-b,suf)==0; }\nstatic char rep_buf[131072];\nconst char*str_replace_c(const char*s,const char*from,const char*to){ rep_buf[0]=0; const char*p=s; size_t fl=strlen(from); if(!fl){ snprintf(rep_buf,sizeof rep_buf,"%s",s); return rep_buf; } while(1){ const char*q=strstr(p,from); if(!q){ strncat(rep_buf,p,sizeof rep_buf-strlen(rep_buf)-1); break; } strncat(rep_buf,p,q-p); strncat(rep_buf,to,sizeof rep_buf-strlen(rep_buf)-1); p=q+fl; } return rep_buf; }\nstatic char trim_buf[131072];\nconst char*str_trim_c(const char*s){ while(*s==\' \'||*s==\'\\t\'||*s==\'\\n\')s++; snprintf(trim_buf,sizeof trim_buf,"%s",s); size_t n=strlen(trim_buf); while(n&&(trim_buf[n-1]==\' \'||trim_buf[n-1]==\'\\t\'||trim_buf[n-1]==\'\\n\'))trim_buf[--n]=0; return trim_buf; }\nstatic char repeat_buf[131072];\nconst char*str_repeat_c(const char*s,long long n){ repeat_buf[0]=0; for(long long i=0;i<n;i++) strncat(repeat_buf,s,sizeof repeat_buf-strlen(repeat_buf)-1); return repeat_buf; }\nlong long split_count_c(const char*s,const char*sep){ if(!*s||!*sep)return 0; long long c=1; const char*p=s; while((p=strstr(p,sep))){c++;p+=strlen(sep);} return c; }\nstatic char split_buf[131072];\nconst char*split_get_c(const char*s,const char*sep,long long idx){ if(!*sep||idx<0){split_buf[0]=0;return split_buf;} const char*p=s; for(long long i=0;i<idx;i++){ p=strstr(p,sep); if(!p){split_buf[0]=0;return split_buf;} p+=strlen(sep);} const char*q=strstr(p,sep); snprintf(split_buf,sizeof split_buf,"%.*s",(int)(q?q-p:(long long)strlen(p)),p); return split_buf; }\nstatic char join_buf[131072];\nconst char*join_vec_c(long long v,const char*sep){ join_buf[0]=0; for(long long i=0;i<dv(v)->len;i++){ char tmp[32]; snprintf(tmp,sizeof tmp,"%lld",dv(v)->data[i]); if(i)strncat(join_buf,sep,sizeof join_buf-strlen(join_buf)-1); strncat(join_buf,tmp,sizeof join_buf-strlen(join_buf)-1);} return join_buf; }\nstatic char json_buf[131072];\nconst char*map_to_json_c(long long m){ strcpy(json_buf,"{"); for(long long i=0;i<dv(m)->len;i+=2){ char tmp[512]; snprintf(tmp,sizeof tmp,"%s\\"%s\\": %lld",i?", ":"",(char*)dv(m)->data[i],dv(m)->data[i+1]); strncat(json_buf,tmp,sizeof json_buf-strlen(json_buf)-1);} strncat(json_buf,"}",sizeof json_buf-strlen(json_buf)-1); return json_buf; }\nlong long json_get_int_c(const char*json,const char*key){ char pat[256]; snprintf(pat,sizeof pat,"\\"%s\\"",key); const char*p=strstr(json,pat); if(!p)return 0; p=strchr(p,\':\'); return p?atoll(p+1):0; }\nstatic int match_here(const char*s,const char*p){ if(!*p)return !*s; if(p[1]==\'*\'){ for(long long i=0;;i++){ if(match_here(s+i,p+2))return 1; if(s[i]!=p[0]&&p[0]!=\'.\')return 0; if(!s[i])return 0; } } if(*s&&(*p==\'.\'||*p==*s))return match_here(s+1,p+1); return 0; }\nlong long regex_match_c(const char*s,const char*pat){ return match_here(s,pat); }\n\n/* Batch2: R/Julia stats + matrix + more ML */\nstatic int cmp_d(const void*a,const void*b){ long long x=*(long long*)a,y=*(long long*)b; return (x>y)-(x<y); }\nstatic long long*sorted_copy(long long v){ long long n=dv(v)->len; long long*c=malloc(n*8); memcpy(c,dv(v)->data,n*8); qsort(c,n,8,cmp_d); return c; }\ndouble vec_median_c(long long v){ long long n=dv(v)->len; if(!n)return 0; long long*c=sorted_copy(v); double r=n%2?c[n/2]:(c[n/2-1]+c[n/2])/2.0; free(c); return r; }\nlong long vec_mode_c(long long v){ if(!dv(v)->len)return 0; long long best=dv(v)->data[0],bc=0; for(long long i=0;i<dv(v)->len;i++){ long long c=vec_count_c(v,dv(v)->data[i]); if(c>bc){bc=c;best=dv(v)->data[i];} } return best; }\ndouble vec_percentile_c(long long v,long long p){ if(p<0)p=0; if(p>100)p=100; long long n=dv(v)->len; if(!n)return 0; long long*c=sorted_copy(v); double idx=(n-1)*p/100.0; long long lo=(long long)idx; double r=lo+1<n?c[lo]+(idx-lo)*(c[lo+1]-c[lo]):c[lo]; free(c); return r; }\ndouble correlation_c(long long a,long long b){ double ma=vec_mean_c(a),mb=vec_mean_c(b),num=0,da=0,db=0; long long n=dv(a)->len<dv(b)->len?dv(a)->len:dv(b)->len; for(long long i=0;i<n;i++){ num+=(dv(a)->data[i]-ma)*(dv(b)->data[i]-mb); da+=(dv(a)->data[i]-ma)*(dv(a)->data[i]-ma); db+=(dv(b)->data[i]-mb)*(dv(b)->data[i]-mb);} return da&&db?num/sqrt(da*db):0; }\nlong long vec_normalize_c(long long v){ long long mn=vec_min_c(v),mx=vec_max_c(v); long long r=vec_new(); for(long long i=0;i<dv(v)->len;i++) r=vec_push(r,mx>mn?(dv(v)->data[i]-mn)*1000/(mx-mn):0); return r; }\nlong long mat_mul_c(long long a,long long b,long long n){ while(n>0&&(n*n>dv(a)->len||n*n>dv(b)->len))n--; long long r=vec_new(); for(long long i=0;i<n;i++)for(long long j=0;j<n;j++){ long long s=0; for(long long k=0;k<n;k++)s+=dv(a)->data[i*n+k]*dv(b)->data[k*n+j]; r=vec_push(r,s);} return r; }\nlong long mat_transpose_c(long long a,long long n){ while(n>0&&n*n>dv(a)->len)n--; long long r=vec_new(); for(long long i=0;i<n;i++)for(long long j=0;j<n;j++)r=vec_push(r,dv(a)->data[j*n+i]); return r; }\nlong long mat_vec_mul_c(long long a,long long x,long long n){ while(n>0&&(n*n>dv(a)->len||n>dv(x)->len))n--; long long r=vec_new(); for(long long i=0;i<n;i++){ long long s=0; for(long long j=0;j<n;j++)s+=dv(a)->data[i*n+j]*dv(x)->data[j]; r=vec_push(r,s);} return r; }\nlong long knn_predict_c(long long xs,long long ys,long long x,long long k){ long long n=dv(xs)->len; long long*idx=malloc(n*8); for(long long i=0;i<n;i++)idx[i]=i; for(long long i=0;i<n;i++)for(long long j=i+1;j<n;j++) if(llabs(dv(xs)->data[idx[j]]-x)<llabs(dv(xs)->data[idx[i]]-x)){ long long t=idx[i];idx[i]=idx[j];idx[j]=t; } long long votes0=0,votes1=0; for(long long i=0;i<k&&i<n;i++){ if(dv(ys)->data[idx[i]])votes1++; else votes0++; } free(idx); return votes1>votes0?1:0; }\nstatic long long stump_t; static long long stump_dir;\nlong long stump_fit_c(long long xs,long long ys){ long long best=-1; for(long long i=0;i<dv(xs)->len;i++){ for(int dir=0;dir<2;dir++){ long long ok=0; for(long long j=0;j<dv(xs)->len;j++){ long long pred=dir?(dv(xs)->data[j]>dv(xs)->data[i]):(dv(xs)->data[j]<=dv(xs)->data[i]); if(pred==dv(ys)->data[j])ok++; } if(ok>best){best=ok;stump_t=dv(xs)->data[i];stump_dir=dir;} } } return best*100/dv(xs)->len; }\nlong long stump_predict_c(long long x){ return stump_dir?(x>stump_t):(x<=stump_t); }\ndouble accuracy_c(long long pred,long long actual){ long long n=dv(pred)->len<dv(actual)->len?dv(pred)->len:dv(actual)->len,ok=0; for(long long i=0;i<n;i++) if(dv(pred)->data[i]==dv(actual)->data[i])ok++; return n?100.0*ok/n:0; }\ndouble grad_descent_c(long long epochs){ double x=10; for(long long i=0;i<epochs;i++) x-=0.1*2*(x-3); return x; }\nstatic double log_w,log_b;\nlong long logistic_fit_c(long long xs,long long ys){ log_w=0;log_b=0; for(int e=0;e<1000;e++)for(long long i=0;i<dv(xs)->len;i++){ double p=1/(1+exp(-(log_w*dv(xs)->data[i]+log_b))); double d=p-dv(ys)->data[i]; log_w-=0.01*d*dv(xs)->data[i]; log_b-=0.01*d; } return 0; }\ndouble logistic_predict_c(long long x){ return 1/(1+exp(-(log_w*x+log_b))); }\nlong long shuffle_vec_c(long long v,long long seed){ long long r=vec_new(); for(long long i=0;i<dv(v)->len;i++)r=vec_push(r,dv(v)->data[i]); unsigned long long s=seed+1; for(long long i=dv(r)->len-1;i>0;i--){ s=s*6364136223846793005ULL+1; long long j=(s>>33)%(i+1); long long t=dv(r)->data[i];dv(r)->data[i]=dv(r)->data[j];dv(r)->data[j]=t; } return r; }\n\n/* Batch3: Rust Result, Go defer-ish helpers, JS JSON/time/http, SQL-ish, threads */\n#include <pthread.h>\nlong long clamp_c(long long x,long long lo,long long hi){ return x<lo?lo:x>hi?hi:x; }\nlong long sign_c(long long x){ return (x>0)-(x<0); }\nlong long factorial_c(long long n){ long long r=1; for(long long i=2;i<=n;i++)r*=i; return r; }\nlong long fib_fast_c(long long n){ long long a=0,b=1; for(long long i=0;i<n;i++){ long long t=a+b;a=b;b=t; } return a; }\nlong long sieve_count_c(long long n){ char*c=calloc(n+1,1); long long cnt=0; for(long long i=2;i<=n;i++) if(!c[i]){cnt++; for(long long j=i*i;j<=n;j+=i)c[j]=1;} free(c); return cnt; }\nlong long binary_search_c(long long v,long long x){ long long lo=0,hi=dv(v)->len-1; while(lo<=hi){ long long mid=(lo+hi)/2; if(dv(v)->data[mid]==x)return mid; if(dv(v)->data[mid]<x)lo=mid+1; else hi=mid-1; } return -1; }\nlong long hash_str_c(const char*s){ unsigned long long h=1469598103934665603ULL; while(*s){ h^=(unsigned char)*s++; h*=1099511628211ULL; } return (long long)(h%1000000007); }\nlong long rand_range_c(long long lo,long long hi){ static unsigned long long s=88172645463325252ULL; s^=s<<13;s^=s>>7;s^=s<<17; return hi>lo?lo+(long long)(s%(unsigned long long)(hi-lo)):lo; }\n/* Result encoded: ok = value*2, err = value*2+1 (small ints) */\nlong long ok_val_c(long long x){ return x*2; }\nlong long err_val_c(long long x){ return x*2+1; }\nlong long is_ok_c(long long r){ return (r&1)==0; }\nlong long unwrap_c(long long r){ return r/2; }\nlong long try_div_c(long long a,long long b){ return b==0?err_val_c(1):ok_val_c(a/b); }\nlong long assert_eq_c(long long a,long long b){ if(a!=b){ fprintf(stderr,"Sam++ assert failed: %lld != %lld\\n",a,b); exit(1);} return 1; }\nstatic char date_buf[64];\nconst char*date_now_c(void){ time_t t=time(NULL); struct tm*tm=localtime(&t); strftime(date_buf,sizeof date_buf,"%Y-%m-%d %H:%M:%S",tm); return date_buf; }\nconst char*env_get_c(const char*name){ const char*v=getenv(name); return v?v:""; }\nstatic char http_buf[1048576];\nconst char*http_get_c(const char*url){ if(strncmp(url,"http://",7)&&strncmp(url,"https://",8)){http_buf[0]=0;return http_buf;} for(const char*p=url;*p;p++) if(*p<33||*p==59||*p==96||*p==36||*p==34||*p==39){http_buf[0]=0;return http_buf;} char cmd[1024];\n#ifdef _WIN32\n snprintf(cmd,sizeof cmd,"curl -s %s",url); FILE*f=_popen(cmd,"r");\n#else\n snprintf(cmd,sizeof cmd,"curl -s %s",url); FILE*f=popen(cmd,"r");\n#endif\n if(!f){http_buf[0]=0;return http_buf;} size_t n=fread(http_buf,1,sizeof http_buf-1,f); http_buf[n]=0;\n#ifdef _WIN32\n _pclose(f);\n#else\n pclose(f);\n#endif\n return http_buf; }\nstatic char b64_buf[131072];\nconst char*base64_encode_c(const char*s){ static const char*T="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"; size_t n=strlen(s); size_t o=0; for(size_t i=0;i<n;i+=3){ int a=s[i],b=i+1<n?s[i+1]:0,c=i+2<n?s[i+2]:0; b64_buf[o++]=T[a>>2]; b64_buf[o++]=T[((a&3)<<4)|(b>>4)]; b64_buf[o++]=i+1<n?T[((b&15)<<2)|(c>>6)]:\'=\'; b64_buf[o++]=i+2<n?T[c&63]:\'=\'; } b64_buf[o]=0; return b64_buf; }\nstatic char url_buf[131072];\nconst char*url_encode_c(const char*s){ size_t o=0; for(size_t i=0;s[i]&&o<sizeof url_buf-4;i++){ unsigned char c=s[i]; if(isalnum(c)||c==\'-\'||c==\'_\'||c==\'.\')url_buf[o++]=c; else o+=snprintf(url_buf+o,4,"%%%02X",c); } url_buf[o]=0; return url_buf; }\ntypedef struct{ long long v; long long lo,hi,sum; } PSum;\nstatic void*psum_run(void*arg){ PSum*p=arg; long long s=0; for(long long i=p->lo;i<p->hi;i++)s+=dv(p->v)->data[i]; p->sum=s; return NULL; }\nlong long parallel_sum_c(long long v,long long threads){ if(threads<1)threads=1; if(threads>16)threads=16; pthread_t th[16]; PSum parts[16]; long long n=dv(v)->len; for(long long i=0;i<threads;i++){ parts[i].v=v; parts[i].lo=n*i/threads; parts[i].hi=n*(i+1)/threads; parts[i].sum=0; pthread_create(&th[i],NULL,psum_run,&parts[i]); } long long total=0; for(long long i=0;i<threads;i++){ pthread_join(th[i],NULL); total+=parts[i].sum; } return total; }\nlong long group_count_c(long long v,long long x){ return vec_count_c(v,x); }\n\n/* Batch4: game/math (Unity/Julia style) */\ndouble math_sin_c(long long deg){ return sin(deg*3.141592653589793/180.0); }\ndouble math_cos_c(long long deg){ return cos(deg*3.141592653589793/180.0); }\ndouble math_tan_c(long long deg){ return tan(deg*3.141592653589793/180.0); }\ndouble math_log_c(long long x){ return log((double)x); }\ndouble math_exp_c(long long x){ return exp((double)x); }\nlong long lerp_c(long long a,long long b,long long t){ return a+(b-a)*t/1000; }\ndouble dist_c(long long x1,long long y1,long long x2,long long y2){ double dx=x2-x1,dy=y2-y1; return sqrt(dx*dx+dy*dy); }\nlong long circle_hit_c(long long x1,long long y1,long long r1,long long x2,long long y2,long long r2){ return dist_c(x1,y1,x2,y2)<=r1+r2; }\nlong long rect_hit_c(long long x1,long long y1,long long w1,long long h1,long long x2,long long y2){ return x2>=x1&&x2<x1+w1&&y2>=y1&&y2<y1+h1; }\nstatic double hash01(long long n){ unsigned long long h=(unsigned long long)n*2654435761ULL; h^=h>>33; return (h%10000)/10000.0; }\ndouble noise1d_c(long long x){ long long i=x/100; double f=(x%100)/100.0; double u=f*f*(3-2*f); return hash01(i)+(hash01(i+1)-hash01(i))*u; }\nlong long bit_and_c(long long a,long long b){ return a&b; }\nlong long bit_or_c(long long a,long long b){ return a|b; }\nlong long bit_xor_c(long long a,long long b){ return a^b; }\nlong long bit_not_c(long long a){ return ~a; }\nlong long shift_left_c(long long a,long long b){ return (b<0||b>=64)?0:a<<b; }\nlong long shift_right_c(long long a,long long b){ return b<0?(a<0?-1:0):b>=64?(a<0?-1:0):a>>b; }\nlong long lcm_c(long long a,long long b){ long long g=math_gcd_c(a,b); return g?a/g*b:0; }\nlong long pow_mod_c(long long a,long long e,long long m){ if(m<=0||e<0)return 0; long long r=1%m; a=((a%m)+m)%m; while(e){ if(e&1)r=r*a%m; a=a*a%m; e>>=1; } return r; }\nlong long chess_knight_moves_c(long long x,long long y){ int dx[8]={1,2,2,1,-1,-2,-2,-1},dy[8]={2,1,-1,-2,-2,-1,1,2},c=0; for(int i=0;i<8;i++){ int nx=x+dx[i],ny=y+dy[i]; if(nx>=0&&nx<8&&ny>=0&&ny<8)c++; } return c; }\n\nlong long panic_stack_c(void){ fprintf(stderr,"Sam++ panic: stack overflow (recursion too deep)\\n"); exit(1); return 0; }\nlong long panic_overflow_c(void){ fprintf(stderr,"Sam++ panic: integer overflow\\n"); exit(1); return 0; }\nlong long checked_add_c(long long a,long long b){ long long r; if(__builtin_add_overflow(a,b,&r)) return panic_overflow_c(); return r; }\nlong long checked_sub_c(long long a,long long b){ long long r; if(__builtin_sub_overflow(a,b,&r)) return panic_overflow_c(); return r; }\nlong long checked_mul_c(long long a,long long b){ long long r; if(__builtin_mul_overflow(a,b,&r)) return panic_overflow_c(); return r; }\n'


VERSION = '1.6.0'
UPDATE_REPO = 'samf12-cyber/Sampp'
WINDOWS_RUNTIME_C = '#include <stdio.h>\n#include <stdlib.h>\n#include <string.h>\n#include <ctype.h>\n#include <math.h>\n#include <time.h>\n#ifdef _WIN32\n#include <windows.h>\n#else\n#include <unistd.h>\n#endif\nstatic char *heap; static size_t heap_off;\nvoid *mem_alloc_c(long long n){ if(!heap) heap=malloc(1<<30); void*p=heap+heap_off; heap_off+=(n+15)&~15LL; return p; }\nlong long print_int_c(long long n){ printf("%lld",n); return 0; }\nlong long print_int_nl_c(long long n){ printf("%lld\\n",n); return 0; }\nlong long print_str_c(const char*s){ fputs(s,stdout); return 0; }\nlong long print_str_nl_c(const char*s){ puts(s); return 0; }\nlong long print_newline_c(void){ putchar(\'\\n\'); return 0; }\nlong long print_float_nl_c(double x){ printf("%g\\n",x); return 0; }\nlong long str_len_c(const char*s){ return strlen(s); }\nstatic char concat_buf[262144];\nconst char*str_concat_c(const char*a,const char*b){ snprintf(concat_buf,sizeof concat_buf,"%s%s",a,b); return concat_buf; }\nlong long read_int_c(void){ long long n=0; if(scanf("%lld",&n)!=1) return 0; int c; while((c=getchar())!=\'\\n\'&&c!=EOF){} return n; }\nvoid panic_bounds_c(void){ fprintf(stderr,"Sam++ panic: index out of bounds\\n"); exit(1); }\nvoid panic_divzero_c(void){ fprintf(stderr,"Sam++ panic: division by zero\\n"); exit(1); }\nvoid exit_prog_c(void){ fflush(stdout); exit(0); }\ntypedef struct{ long long len,cap,data[]; } Vec;\nlong long vec_new_c(void){ Vec*v=mem_alloc_c(sizeof(Vec)+8*8); v->len=0; v->cap=8; return (long long)v; }\nlong long vec_push_c(long long vv,long long x){ Vec*v=(Vec*)vv; if(v->len>=v->cap){ Vec*n=mem_alloc_c(sizeof(Vec)+v->cap*16); n->len=v->len; n->cap=v->cap*2; memcpy(n->data,v->data,v->len*8); v=n; } v->data[v->len++]=x; return (long long)v; }\nlong long vec_get_c(long long vv,long long i){ Vec*v=(Vec*)vv; if(i<0||i>=v->len) panic_bounds_c(); return v->data[i]; }\nlong long vec_set_c(long long vv,long long i,long long x){ Vec*v=(Vec*)vv; if(i<0||i>=v->len) panic_bounds_c(); v->data[i]=x; return vv; }\nlong long vec_len_c(long long vv){ return ((Vec*)vv)->len; }\nlong long vec_pop_c(long long vv){ Vec*v=(Vec*)vv; if(!v->len) panic_bounds_c(); return v->data[--v->len]; }\ndouble math_sqrt_c(double x){ return sqrt(x); }\nlong long math_pow_c(long long a,long long b){ long long r=1; while(b-->0)r*=a; return r; }\nlong long math_abs_c(long long a){ return llabs(a); }\nstatic unsigned long long rs=88172645463325252ULL;\nlong long rand_int_c(long long n){ rs^=rs<<13; rs^=rs>>7; rs^=rs<<17; return n>0? (long long)(rs%(unsigned long long)n):0; }\nlong long now_ms_c(void){\n#ifdef _WIN32\n return GetTickCount64();\n#else\n struct timespec ts; clock_gettime(CLOCK_MONOTONIC,&ts); return ts.tv_sec*1000LL+ts.tv_nsec/1000000;\n#endif\n}\nlong long sleep_ms_c(long long ms){ if(ms<=0)return 0;\n#ifdef _WIN32\n Sleep((DWORD)ms);\n#else\n usleep(ms*1000);\n#endif\n return 0; }\nlong long write_file_c(const char*p,const char*t){ FILE*f=fopen(p,"w"); if(!f)return 1; fputs(t,f); fclose(f); return 0; }\nstatic char file_buf[1048576];\nconst char*read_file_c(const char*p){ FILE*f=fopen(p,"r"); if(!f){file_buf[0]=0;return file_buf;} size_t n=fread(file_buf,1,sizeof file_buf-1,f); file_buf[n]=0; fclose(f); return file_buf; }\nlong long append_file_c(const char*p,const char*t){ FILE*f=fopen(p,"a"); if(!f)return 1; fputs(t,f); fclose(f); return 0; }\nstatic char inbuf[131072]; const char*input_str_c(void){ if(!fgets(inbuf,sizeof inbuf,stdin))inbuf[0]=0; inbuf[strcspn(inbuf,"\\r\\n")]=0; return inbuf; }\nlong long str_eq_c(const char*a,const char*b){ return strcmp(a,b)==0; }\nlong long char_at_c(const char*s,long long i){ if(i<0||i>=(long long)strlen(s))return -1; return (unsigned char)s[i]; }\nstatic char subbuf[131072]; const char*substr_c(const char*s,long long a,long long n){ if(a<0)a=0; if(a>(long long)strlen(s))a=strlen(s); if(n<0)n=0; snprintf(subbuf,sizeof subbuf,"%.*s",(int)n,s+a); return subbuf; }\nstatic char casebuf[131072];\nconst char*to_upper_c(const char*s){ int i; for(i=0;s[i]&&i<131071;i++)casebuf[i]=toupper((unsigned char)s[i]); casebuf[i]=0; return casebuf; }\nconst char*to_lower_c(const char*s){ int i; for(i=0;s[i]&&i<131071;i++)casebuf[i]=tolower((unsigned char)s[i]); casebuf[i]=0; return casebuf; }\nstatic char numbuf[32]; const char*to_str_c(long long n){ snprintf(numbuf,sizeof numbuf,"%lld",n); return numbuf; }\nlong long to_int_c(const char*s){ return atoll(s); }\nstatic int cmp_ll(const void*a,const void*b){ long long x=*(long long*)a,y=*(long long*)b; return (x>y)-(x<y); }\nlong long vec_sort_c(long long vv){ Vec*v=(Vec*)vv; qsort(v->data,v->len,8,cmp_ll); return vv; }\nlong long vec_reverse_c(long long vv){ Vec*v=(Vec*)vv; for(long long i=0,j=v->len-1;i<j;i++,j--){ long long t=v->data[i]; v->data[i]=v->data[j]; v->data[j]=t; } return vv; }\nlong long math_gcd_c(long long a,long long b){ while(b){ long long t=a%b; a=b; b=t; } return a; }\nlong long math_min_c(long long a,long long b){ return a<b?a:b; }\nlong long math_max_c(long long a,long long b){ return a>b?a:b; }\nlong long is_prime_c(long long n){ if(n<2)return 0; for(long long i=2;i*i<=n;i++) if(n%i==0)return 0; return 1; }\nlong long map_new_c(void){ return vec_new_c(); }\nlong long map_set_c(long long m,const char*k,long long val){ Vec*v=(Vec*)m; for(long long i=0;i<v->len;i+=2) if(strcmp((char*)v->data[i],k)==0){ v->data[i+1]=val; return m; } m=vec_push_c(m,(long long)k); return vec_push_c(m,val); }\nlong long map_get_c(long long m,const char*k){ Vec*v=(Vec*)m; for(long long i=0;i<v->len;i+=2) if(strcmp((char*)v->data[i],k)==0) return v->data[i+1]; return 0; }\nlong long map_has_c(long long m,const char*k){ Vec*v=(Vec*)m; for(long long i=0;i<v->len;i+=2) if(strcmp((char*)v->data[i],k)==0) return 1; return 0; }\n\n#include <math.h>\ntypedef struct{ long long len,cap,data[]; } DVec;\nlong long vec_new(void); long long vec_push_c(long long,long long);\nstatic DVec*dv(long long v){ return (DVec*)v; }\nlong long vec_sum_c(long long v){ long long s=0; for(long long i=0;i<dv(v)->len;i++)s+=dv(v)->data[i]; return s; }\ndouble vec_mean_c(long long v){ return dv(v)->len? (double)vec_sum_c(v)/dv(v)->len:0; }\ndouble vec_var_c(long long v){ double m=vec_mean_c(v),s=0; for(long long i=0;i<dv(v)->len;i++){ double d=dv(v)->data[i]-m; s+=d*d; } return dv(v)->len? s/dv(v)->len:0; }\ndouble vec_std_c(long long v){ return sqrt(vec_var_c(v)); }\nlong long vec_min_c(long long v){ if(!dv(v)->len)return 0; long long m=dv(v)->data[0]; for(long long i=1;i<dv(v)->len;i++) if(dv(v)->data[i]<m)m=dv(v)->data[i]; return m; }\nlong long vec_max_c(long long v){ if(!dv(v)->len)return 0; long long m=dv(v)->data[0]; for(long long i=1;i<dv(v)->len;i++) if(dv(v)->data[i]>m)m=dv(v)->data[i]; return m; }\nlong long dot_c(long long a,long long b){ long long s=0,n=dv(a)->len<dv(b)->len?dv(a)->len:dv(b)->len; for(long long i=0;i<n;i++)s+=dv(a)->data[i]*dv(b)->data[i]; return s; }\nlong long linspace_c(long long a,long long b,long long n){ long long v=vec_new_c(); for(long long i=0;i<n;i++) v=vec_push_c(v, n>1? a+(b-a)*i/(n-1):a); return v; }\nlong long csv_column_c(const char*path,long long col){ FILE*f=fopen(path,"r"); long long v=vec_new_c(); if(!f)return v; char line[131072]; int first=1; while(fgets(line,sizeof line,f)){ if(first){first=0; continue;} char*p=line; for(long long i=0;i<col;i++){ p=strchr(p,\',\'); if(!p)break; p++; } if(p) v=vec_push_c(v,atoll(p)); } fclose(f); return v; }\nlong long plot_ascii_c(long long v){ long long mx=vec_max_c(v); for(long long i=0;i<dv(v)->len;i++){ printf("%4lld |",dv(v)->data[i]); int bars=mx? (int)(dv(v)->data[i]*40/mx):0; for(int j=0;j<bars;j++)putchar(\'#\'); putchar(\'\\n\'); } return 0; }\nlong long svg_plot_c(const char*path,long long v){ FILE*f=fopen(path,"w"); if(!f)return 1; long long mx=vec_max_c(v); fprintf(f,"<svg xmlns=\'http://www.w3.org/2000/svg\' width=\'640\' height=\'400\'><rect width=\'640\' height=\'400\' fill=\'#111\'/><polyline fill=\'none\' stroke=\'#4ade80\' stroke-width=\'3\' points=\'"); for(long long i=0;i<dv(v)->len;i++){ double x=dv(v)->len>1? 20+600.0*i/(dv(v)->len-1):320; double y=mx? 380-340.0*dv(v)->data[i]/mx:380; fprintf(f,"%.1f,%.1f ",x,y); } fprintf(f,"\'/></svg>"); fclose(f); return 0; }\n/* Linear regression y = slope*x + intercept, values x1000 as int */\nstatic double lr_slope, lr_intercept;\nlong long linreg_fit_c(long long xs,long long ys){ double mx=vec_mean_c(xs),my=vec_mean_c(ys),num=0,den=0; long long n=dv(xs)->len<dv(ys)->len?dv(xs)->len:dv(ys)->len; for(long long i=0;i<n;i++){ num+=(dv(xs)->data[i]-mx)*(dv(ys)->data[i]-my); den+=(dv(xs)->data[i]-mx)*(dv(xs)->data[i]-mx); } lr_slope=den?num/den:0; lr_intercept=my-lr_slope*mx; return 0; }\ndouble linreg_slope_c(void){ return lr_slope; }\ndouble linreg_intercept_c(void){ return lr_intercept; }\ndouble linreg_predict_c(long long x){ return lr_slope*x+lr_intercept; }\n/* K-means 1D, returns labels vec */\nlong long kmeans_c(long long v,long long k){ if(k<=0||!dv(v)->len)return vec_new(); long long n=dv(v)->len; double*c=malloc(k*8); for(long long i=0;i<k;i++)c[i]=dv(v)->data[n*i/k]; long long labels=vec_new_c(); for(long long i=0;i<n;i++)labels=vec_push_c(labels,0); for(int it=0;it<100;it++){ double*sum=calloc(k,8); long long*cnt=calloc(k,8); for(long long i=0;i<n;i++){ long long best=0; double bd=1e300; for(long long j=0;j<k;j++){ double d=fabs(dv(v)->data[i]-c[j]); if(d<bd){bd=d;best=j;} } dv(labels)->data[i]=best; sum[best]+=dv(v)->data[i]; cnt[best]++; } for(long long j=0;j<k;j++) if(cnt[j])c[j]=sum[j]/cnt[j]; free(sum); free(cnt); } free(c); return labels; }\n/* Tiny MLP 2-8-1 trained on XOR-style data given as vecs, returns accuracy x100 */\nstatic double sig(double x){ return 1/(1+exp(-x)); }\nlong long mlp_xor_c(long long epochs){ double w1[2][8],b1[8],w2[8],b2=0; unsigned long long s=12345; for(int i=0;i<2;i++)for(int j=0;j<8;j++){ s=s*6364136223846793005ULL+1; w1[i][j]=((s>>33)%2000)/1000.0-1; } for(int j=0;j<8;j++){ b1[j]=0; s=s*6364136223846793005ULL+1; w2[j]=((s>>33)%2000)/1000.0-1; } double X[4][2]={{0,0},{0,1},{1,0},{1,1}},Y[4]={0,1,1,0}; for(long long e=0;e<epochs;e++)for(int n=0;n<4;n++){ double h[8]; for(int j=0;j<8;j++)h[j]=sig(X[n][0]*w1[0][j]+X[n][1]*w1[1][j]+b1[j]); double z=b2; for(int j=0;j<8;j++)z+=h[j]*w2[j]; double o=sig(z),d=(o-Y[n])*o*(1-o); for(int j=0;j<8;j++){ double dh=d*w2[j]*h[j]*(1-h[j]); w2[j]-=0.5*d*h[j]; w1[0][j]-=0.5*dh*X[n][0]; w1[1][j]-=0.5*dh*X[n][1]; b1[j]-=0.5*dh; } b2-=0.5*d; } int ok=0; for(int n=0;n<4;n++){ double h[8]; for(int j=0;j<8;j++)h[j]=sig(X[n][0]*w1[0][j]+X[n][1]*w1[1][j]+b1[j]); double z=b2; for(int j=0;j<8;j++)z+=h[j]*w2[j]; if((sig(z)>0.5)==(Y[n]>0.5))ok++; } return ok*25; }\n\n/* Batch1: Python/Haskell/C# style collections + strings */\nlong long vec_contains_c(long long v,long long x){ for(long long i=0;i<dv(v)->len;i++) if(dv(v)->data[i]==x) return 1; return 0; }\nlong long vec_index_c(long long v,long long x){ for(long long i=0;i<dv(v)->len;i++) if(dv(v)->data[i]==x) return i; return -1; }\nlong long vec_count_c(long long v,long long x){ long long c=0; for(long long i=0;i<dv(v)->len;i++) if(dv(v)->data[i]==x)c++; return c; }\nlong long vec_slice_c(long long v,long long a,long long b){ if(a<0)a=0; if(b>dv(v)->len)b=dv(v)->len; long long r=vec_new_c(); for(long long i=a;i<b;i++) r=vec_push_c(r,dv(v)->data[i]); return r; }\nlong long vec_concat_c(long long a,long long b){ long long r=vec_new_c(); for(long long i=0;i<dv(a)->len;i++)r=vec_push_c(r,dv(a)->data[i]); for(long long i=0;i<dv(b)->len;i++)r=vec_push_c(r,dv(b)->data[i]); return r; }\nlong long range_vec_c(long long a,long long b){ long long r=vec_new_c(); for(long long i=a;i<b;i++)r=vec_push_c(r,i); return r; }\nlong long set_from_c(long long v){ long long r=vec_new_c(); for(long long i=0;i<dv(v)->len;i++) if(!vec_contains_c(r,dv(v)->data[i])) r=vec_push_c(r,dv(v)->data[i]); return r; }\nlong long set_union_c(long long a,long long b){ return set_from_c(vec_concat_c(a,b)); }\nlong long set_intersect_c(long long a,long long b){ long long r=vec_new_c(); for(long long i=0;i<dv(a)->len;i++) if(vec_contains_c(b,dv(a)->data[i])&&!vec_contains_c(r,dv(a)->data[i])) r=vec_push_c(r,dv(a)->data[i]); return r; }\nlong long set_diff_c(long long a,long long b){ long long r=vec_new_c(); for(long long i=0;i<dv(a)->len;i++) if(!vec_contains_c(b,dv(a)->data[i])) r=vec_push_c(r,dv(a)->data[i]); return r; }\nstatic long long apply_op(long long x,long long op){ switch(op){case 1:return x*x;case 2:return x*2;case 3:return -x;case 4:return x+1;case 5:return x<0?-x:x;case 6:return x*x*x;default:return x;} }\nlong long vec_map_c(long long v,long long op){ long long r=vec_new_c(); for(long long i=0;i<dv(v)->len;i++)r=vec_push_c(r,apply_op(dv(v)->data[i],op)); return r; }\nlong long vec_filter_c(long long v,long long op,long long x){ long long r=vec_new_c(); for(long long i=0;i<dv(v)->len;i++){ long long e=dv(v)->data[i],keep=0; switch(op){case 1:keep=e>x;break;case 2:keep=e<x;break;case 3:keep=e%2==0;break;case 4:keep=e%2!=0;break;case 5:keep=e!=x;break;case 6:keep=e==x;break;} if(keep)r=vec_push_c(r,e);} return r; }\nlong long vec_reduce_c(long long v,long long op){ if(op==2){ long long p=1; for(long long i=0;i<dv(v)->len;i++)p*=dv(v)->data[i]; return p; } return vec_sum_c(v); }\nlong long str_contains_c(const char*s,const char*sub){ return strstr(s,sub)!=NULL; }\nlong long starts_with_c(const char*s,const char*pre){ return strncmp(s,pre,strlen(pre))==0; }\nlong long ends_with_c(const char*s,const char*suf){ size_t a=strlen(s),b=strlen(suf); return a>=b&&strcmp(s+a-b,suf)==0; }\nstatic char rep_buf[131072];\nconst char*str_replace_c(const char*s,const char*from,const char*to){ rep_buf[0]=0; const char*p=s; size_t fl=strlen(from); if(!fl){ snprintf(rep_buf,sizeof rep_buf,"%s",s); return rep_buf; } while(1){ const char*q=strstr(p,from); if(!q){ strncat(rep_buf,p,sizeof rep_buf-strlen(rep_buf)-1); break; } strncat(rep_buf,p,q-p); strncat(rep_buf,to,sizeof rep_buf-strlen(rep_buf)-1); p=q+fl; } return rep_buf; }\nstatic char trim_buf[131072];\nconst char*str_trim_c(const char*s){ while(*s==\' \'||*s==\'\\t\'||*s==\'\\n\')s++; snprintf(trim_buf,sizeof trim_buf,"%s",s); size_t n=strlen(trim_buf); while(n&&(trim_buf[n-1]==\' \'||trim_buf[n-1]==\'\\t\'||trim_buf[n-1]==\'\\n\'))trim_buf[--n]=0; return trim_buf; }\nstatic char repeat_buf[131072];\nconst char*str_repeat_c(const char*s,long long n){ repeat_buf[0]=0; for(long long i=0;i<n;i++) strncat(repeat_buf,s,sizeof repeat_buf-strlen(repeat_buf)-1); return repeat_buf; }\nlong long split_count_c(const char*s,const char*sep){ if(!*s||!*sep)return 0; long long c=1; const char*p=s; while((p=strstr(p,sep))){c++;p+=strlen(sep);} return c; }\nstatic char split_buf[131072];\nconst char*split_get_c(const char*s,const char*sep,long long idx){ if(!*sep||idx<0){split_buf[0]=0;return split_buf;} const char*p=s; for(long long i=0;i<idx;i++){ p=strstr(p,sep); if(!p){split_buf[0]=0;return split_buf;} p+=strlen(sep);} const char*q=strstr(p,sep); snprintf(split_buf,sizeof split_buf,"%.*s",(int)(q?q-p:(long long)strlen(p)),p); return split_buf; }\nstatic char join_buf[131072];\nconst char*join_vec_c(long long v,const char*sep){ join_buf[0]=0; for(long long i=0;i<dv(v)->len;i++){ char tmp[32]; snprintf(tmp,sizeof tmp,"%lld",dv(v)->data[i]); if(i)strncat(join_buf,sep,sizeof join_buf-strlen(join_buf)-1); strncat(join_buf,tmp,sizeof join_buf-strlen(join_buf)-1);} return join_buf; }\nstatic char json_buf[131072];\nconst char*map_to_json_c(long long m){ strcpy(json_buf,"{"); for(long long i=0;i<dv(m)->len;i+=2){ char tmp[512]; snprintf(tmp,sizeof tmp,"%s\\"%s\\": %lld",i?", ":"",(char*)dv(m)->data[i],dv(m)->data[i+1]); strncat(json_buf,tmp,sizeof json_buf-strlen(json_buf)-1);} strncat(json_buf,"}",sizeof json_buf-strlen(json_buf)-1); return json_buf; }\nlong long json_get_int_c(const char*json,const char*key){ char pat[256]; snprintf(pat,sizeof pat,"\\"%s\\"",key); const char*p=strstr(json,pat); if(!p)return 0; p=strchr(p,\':\'); return p?atoll(p+1):0; }\nstatic int match_here(const char*s,const char*p){ if(!*p)return !*s; if(p[1]==\'*\'){ for(long long i=0;;i++){ if(match_here(s+i,p+2))return 1; if(s[i]!=p[0]&&p[0]!=\'.\')return 0; if(!s[i])return 0; } } if(*s&&(*p==\'.\'||*p==*s))return match_here(s+1,p+1); return 0; }\nlong long regex_match_c(const char*s,const char*pat){ return match_here(s,pat); }\n\n/* Batch2: R/Julia stats + matrix + more ML */\nstatic int cmp_d(const void*a,const void*b){ long long x=*(long long*)a,y=*(long long*)b; return (x>y)-(x<y); }\nstatic long long*sorted_copy(long long v){ long long n=dv(v)->len; long long*c=malloc(n*8); memcpy(c,dv(v)->data,n*8); qsort(c,n,8,cmp_d); return c; }\ndouble vec_median_c(long long v){ long long n=dv(v)->len; if(!n)return 0; long long*c=sorted_copy(v); double r=n%2?c[n/2]:(c[n/2-1]+c[n/2])/2.0; free(c); return r; }\nlong long vec_mode_c(long long v){ if(!dv(v)->len)return 0; long long best=dv(v)->data[0],bc=0; for(long long i=0;i<dv(v)->len;i++){ long long c=vec_count_c(v,dv(v)->data[i]); if(c>bc){bc=c;best=dv(v)->data[i];} } return best; }\ndouble vec_percentile_c(long long v,long long p){ if(p<0)p=0; if(p>100)p=100; long long n=dv(v)->len; if(!n)return 0; long long*c=sorted_copy(v); double idx=(n-1)*p/100.0; long long lo=(long long)idx; double r=lo+1<n?c[lo]+(idx-lo)*(c[lo+1]-c[lo]):c[lo]; free(c); return r; }\ndouble correlation_c(long long a,long long b){ double ma=vec_mean_c(a),mb=vec_mean_c(b),num=0,da=0,db=0; long long n=dv(a)->len<dv(b)->len?dv(a)->len:dv(b)->len; for(long long i=0;i<n;i++){ num+=(dv(a)->data[i]-ma)*(dv(b)->data[i]-mb); da+=(dv(a)->data[i]-ma)*(dv(a)->data[i]-ma); db+=(dv(b)->data[i]-mb)*(dv(b)->data[i]-mb);} return da&&db?num/sqrt(da*db):0; }\nlong long vec_normalize_c(long long v){ long long mn=vec_min_c(v),mx=vec_max_c(v); long long r=vec_new_c(); for(long long i=0;i<dv(v)->len;i++) r=vec_push_c(r,mx>mn?(dv(v)->data[i]-mn)*1000/(mx-mn):0); return r; }\nlong long mat_mul_c(long long a,long long b,long long n){ while(n>0&&(n*n>dv(a)->len||n*n>dv(b)->len))n--; long long r=vec_new_c(); for(long long i=0;i<n;i++)for(long long j=0;j<n;j++){ long long s=0; for(long long k=0;k<n;k++)s+=dv(a)->data[i*n+k]*dv(b)->data[k*n+j]; r=vec_push_c(r,s);} return r; }\nlong long mat_transpose_c(long long a,long long n){ while(n>0&&n*n>dv(a)->len)n--; long long r=vec_new_c(); for(long long i=0;i<n;i++)for(long long j=0;j<n;j++)r=vec_push_c(r,dv(a)->data[j*n+i]); return r; }\nlong long mat_vec_mul_c(long long a,long long x,long long n){ while(n>0&&(n*n>dv(a)->len||n>dv(x)->len))n--; long long r=vec_new_c(); for(long long i=0;i<n;i++){ long long s=0; for(long long j=0;j<n;j++)s+=dv(a)->data[i*n+j]*dv(x)->data[j]; r=vec_push_c(r,s);} return r; }\nlong long knn_predict_c(long long xs,long long ys,long long x,long long k){ long long n=dv(xs)->len; long long*idx=malloc(n*8); for(long long i=0;i<n;i++)idx[i]=i; for(long long i=0;i<n;i++)for(long long j=i+1;j<n;j++) if(llabs(dv(xs)->data[idx[j]]-x)<llabs(dv(xs)->data[idx[i]]-x)){ long long t=idx[i];idx[i]=idx[j];idx[j]=t; } long long votes0=0,votes1=0; for(long long i=0;i<k&&i<n;i++){ if(dv(ys)->data[idx[i]])votes1++; else votes0++; } free(idx); return votes1>votes0?1:0; }\nstatic long long stump_t; static long long stump_dir;\nlong long stump_fit_c(long long xs,long long ys){ long long best=-1; for(long long i=0;i<dv(xs)->len;i++){ for(int dir=0;dir<2;dir++){ long long ok=0; for(long long j=0;j<dv(xs)->len;j++){ long long pred=dir?(dv(xs)->data[j]>dv(xs)->data[i]):(dv(xs)->data[j]<=dv(xs)->data[i]); if(pred==dv(ys)->data[j])ok++; } if(ok>best){best=ok;stump_t=dv(xs)->data[i];stump_dir=dir;} } } return best*100/dv(xs)->len; }\nlong long stump_predict_c(long long x){ return stump_dir?(x>stump_t):(x<=stump_t); }\ndouble accuracy_c(long long pred,long long actual){ long long n=dv(pred)->len<dv(actual)->len?dv(pred)->len:dv(actual)->len,ok=0; for(long long i=0;i<n;i++) if(dv(pred)->data[i]==dv(actual)->data[i])ok++; return n?100.0*ok/n:0; }\ndouble grad_descent_c(long long epochs){ double x=10; for(long long i=0;i<epochs;i++) x-=0.1*2*(x-3); return x; }\nstatic double log_w,log_b;\nlong long logistic_fit_c(long long xs,long long ys){ log_w=0;log_b=0; for(int e=0;e<1000;e++)for(long long i=0;i<dv(xs)->len;i++){ double p=1/(1+exp(-(log_w*dv(xs)->data[i]+log_b))); double d=p-dv(ys)->data[i]; log_w-=0.01*d*dv(xs)->data[i]; log_b-=0.01*d; } return 0; }\ndouble logistic_predict_c(long long x){ return 1/(1+exp(-(log_w*x+log_b))); }\nlong long shuffle_vec_c(long long v,long long seed){ long long r=vec_new_c(); for(long long i=0;i<dv(v)->len;i++)r=vec_push_c(r,dv(v)->data[i]); unsigned long long s=seed+1; for(long long i=dv(r)->len-1;i>0;i--){ s=s*6364136223846793005ULL+1; long long j=(s>>33)%(i+1); long long t=dv(r)->data[i];dv(r)->data[i]=dv(r)->data[j];dv(r)->data[j]=t; } return r; }\n\n/* Batch3: Rust Result, Go defer-ish helpers, JS JSON/time/http, SQL-ish, threads */\n#include <pthread.h>\nlong long clamp_c(long long x,long long lo,long long hi){ return x<lo?lo:x>hi?hi:x; }\nlong long sign_c(long long x){ return (x>0)-(x<0); }\nlong long factorial_c(long long n){ long long r=1; for(long long i=2;i<=n;i++)r*=i; return r; }\nlong long fib_fast_c(long long n){ long long a=0,b=1; for(long long i=0;i<n;i++){ long long t=a+b;a=b;b=t; } return a; }\nlong long sieve_count_c(long long n){ char*c=calloc(n+1,1); long long cnt=0; for(long long i=2;i<=n;i++) if(!c[i]){cnt++; for(long long j=i*i;j<=n;j+=i)c[j]=1;} free(c); return cnt; }\nlong long binary_search_c(long long v,long long x){ long long lo=0,hi=dv(v)->len-1; while(lo<=hi){ long long mid=(lo+hi)/2; if(dv(v)->data[mid]==x)return mid; if(dv(v)->data[mid]<x)lo=mid+1; else hi=mid-1; } return -1; }\nlong long hash_str_c(const char*s){ unsigned long long h=1469598103934665603ULL; while(*s){ h^=(unsigned char)*s++; h*=1099511628211ULL; } return (long long)(h%1000000007); }\nlong long rand_range_c(long long lo,long long hi){ static unsigned long long s=88172645463325252ULL; s^=s<<13;s^=s>>7;s^=s<<17; return hi>lo?lo+(long long)(s%(unsigned long long)(hi-lo)):lo; }\n/* Result encoded: ok = value*2, err = value*2+1 (small ints) */\nlong long ok_val_c(long long x){ return x*2; }\nlong long err_val_c(long long x){ return x*2+1; }\nlong long is_ok_c(long long r){ return (r&1)==0; }\nlong long unwrap_c(long long r){ return r/2; }\nlong long try_div_c(long long a,long long b){ return b==0?err_val_c(1):ok_val_c(a/b); }\nlong long assert_eq_c(long long a,long long b){ if(a!=b){ fprintf(stderr,"Sam++ assert failed: %lld != %lld\\n",a,b); exit(1);} return 1; }\nstatic char date_buf[64];\nconst char*date_now_c(void){ time_t t=time(NULL); struct tm*tm=localtime(&t); strftime(date_buf,sizeof date_buf,"%Y-%m-%d %H:%M:%S",tm); return date_buf; }\nconst char*env_get_c(const char*name){ const char*v=getenv(name); return v?v:""; }\nstatic char http_buf[1048576];\nconst char*http_get_c(const char*url){ if(strncmp(url,"http://",7)&&strncmp(url,"https://",8)){http_buf[0]=0;return http_buf;} for(const char*p=url;*p;p++) if(*p<33||*p==59||*p==96||*p==36||*p==34||*p==39){http_buf[0]=0;return http_buf;} char cmd[1024];\n#ifdef _WIN32\n snprintf(cmd,sizeof cmd,"curl -s %s",url); FILE*f=_popen(cmd,"r");\n#else\n snprintf(cmd,sizeof cmd,"curl -s %s",url); FILE*f=popen(cmd,"r");\n#endif\n if(!f){http_buf[0]=0;return http_buf;} size_t n=fread(http_buf,1,sizeof http_buf-1,f); http_buf[n]=0;\n#ifdef _WIN32\n _pclose(f);\n#else\n pclose(f);\n#endif\n return http_buf; }\nstatic char b64_buf[131072];\nconst char*base64_encode_c(const char*s){ static const char*T="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"; size_t n=strlen(s); size_t o=0; for(size_t i=0;i<n;i+=3){ int a=s[i],b=i+1<n?s[i+1]:0,c=i+2<n?s[i+2]:0; b64_buf[o++]=T[a>>2]; b64_buf[o++]=T[((a&3)<<4)|(b>>4)]; b64_buf[o++]=i+1<n?T[((b&15)<<2)|(c>>6)]:\'=\'; b64_buf[o++]=i+2<n?T[c&63]:\'=\'; } b64_buf[o]=0; return b64_buf; }\nstatic char url_buf[131072];\nconst char*url_encode_c(const char*s){ size_t o=0; for(size_t i=0;s[i]&&o<sizeof url_buf-4;i++){ unsigned char c=s[i]; if(isalnum(c)||c==\'-\'||c==\'_\'||c==\'.\')url_buf[o++]=c; else o+=snprintf(url_buf+o,4,"%%%02X",c); } url_buf[o]=0; return url_buf; }\ntypedef struct{ long long v; long long lo,hi,sum; } PSum;\nstatic void*psum_run(void*arg){ PSum*p=arg; long long s=0; for(long long i=p->lo;i<p->hi;i++)s+=dv(p->v)->data[i]; p->sum=s; return NULL; }\nlong long parallel_sum_c(long long v,long long threads){ if(threads<1)threads=1; if(threads>16)threads=16; pthread_t th[16]; PSum parts[16]; long long n=dv(v)->len; for(long long i=0;i<threads;i++){ parts[i].v=v; parts[i].lo=n*i/threads; parts[i].hi=n*(i+1)/threads; parts[i].sum=0; pthread_create(&th[i],NULL,psum_run,&parts[i]); } long long total=0; for(long long i=0;i<threads;i++){ pthread_join(th[i],NULL); total+=parts[i].sum; } return total; }\nlong long group_count_c(long long v,long long x){ return vec_count_c(v,x); }\n\n/* Batch4: game/math (Unity/Julia style) */\ndouble math_sin_c(long long deg){ return sin(deg*3.141592653589793/180.0); }\ndouble math_cos_c(long long deg){ return cos(deg*3.141592653589793/180.0); }\ndouble math_tan_c(long long deg){ return tan(deg*3.141592653589793/180.0); }\ndouble math_log_c(long long x){ return log((double)x); }\ndouble math_exp_c(long long x){ return exp((double)x); }\nlong long lerp_c(long long a,long long b,long long t){ return a+(b-a)*t/1000; }\ndouble dist_c(long long x1,long long y1,long long x2,long long y2){ double dx=x2-x1,dy=y2-y1; return sqrt(dx*dx+dy*dy); }\nlong long circle_hit_c(long long x1,long long y1,long long r1,long long x2,long long y2,long long r2){ return dist_c(x1,y1,x2,y2)<=r1+r2; }\nlong long rect_hit_c(long long x1,long long y1,long long w1,long long h1,long long x2,long long y2){ return x2>=x1&&x2<x1+w1&&y2>=y1&&y2<y1+h1; }\nstatic double hash01(long long n){ unsigned long long h=(unsigned long long)n*2654435761ULL; h^=h>>33; return (h%10000)/10000.0; }\ndouble noise1d_c(long long x){ long long i=x/100; double f=(x%100)/100.0; double u=f*f*(3-2*f); return hash01(i)+(hash01(i+1)-hash01(i))*u; }\nlong long bit_and_c(long long a,long long b){ return a&b; }\nlong long bit_or_c(long long a,long long b){ return a|b; }\nlong long bit_xor_c(long long a,long long b){ return a^b; }\nlong long bit_not_c(long long a){ return ~a; }\nlong long shift_left_c(long long a,long long b){ return (b<0||b>=64)?0:a<<b; }\nlong long shift_right_c(long long a,long long b){ return b<0?(a<0?-1:0):b>=64?(a<0?-1:0):a>>b; }\nlong long lcm_c(long long a,long long b){ long long g=math_gcd_c(a,b); return g?a/g*b:0; }\nlong long pow_mod_c(long long a,long long e,long long m){ if(m<=0||e<0)return 0; long long r=1%m; a=((a%m)+m)%m; while(e){ if(e&1)r=r*a%m; a=a*a%m; e>>=1; } return r; }\nlong long chess_knight_moves_c(long long x,long long y){ int dx[8]={1,2,2,1,-1,-2,-2,-1},dy[8]={2,1,-1,-2,-2,-1,1,2},c=0; for(int i=0;i<8;i++){ int nx=x+dx[i],ny=y+dy[i]; if(nx>=0&&nx<8&&ny>=0&&ny<8)c++; } return c; }\n\nlong long panic_stack_c(void){ fprintf(stderr,"Sam++ panic: stack overflow (recursion too deep)\\n"); exit(1); return 0; }\nlong long panic_overflow_c(void){ fprintf(stderr,"Sam++ panic: integer overflow\\n"); exit(1); return 0; }\nlong long checked_add_c(long long a,long long b){ long long r; if(__builtin_add_overflow(a,b,&r)) return panic_overflow_c(); return r; }\nlong long checked_sub_c(long long a,long long b){ long long r; if(__builtin_sub_overflow(a,b,&r)) return panic_overflow_c(); return r; }\nlong long checked_mul_c(long long a,long long b){ long long r; if(__builtin_mul_overflow(a,b,&r)) return panic_overflow_c(); return r; }\n'
WINDOWS_THUNKS = '.intel_syntax noprefix\n.text\n.globl mem_alloc\nmem_alloc:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call mem_alloc_c\n    leave\n    ret\n.globl print_int\nprint_int:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call print_int_c\n    leave\n    ret\n.globl print_int_nl\nprint_int_nl:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call print_int_nl_c\n    leave\n    ret\n.globl print_str\nprint_str:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call print_str_c\n    leave\n    ret\n.globl print_str_nl\nprint_str_nl:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call print_str_nl_c\n    leave\n    ret\n.globl print_newline\nprint_newline:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call print_newline_c\n    leave\n    ret\n.globl print_float_nl\nprint_float_nl:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call print_float_nl_c\n    leave\n    ret\n.globl str_len\nstr_len:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call str_len_c\n    leave\n    ret\n.globl str_concat\nstr_concat:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call str_concat_c\n    leave\n    ret\n.globl read_int\nread_int:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call read_int_c\n    leave\n    ret\n.globl panic_bounds\npanic_bounds:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call panic_bounds_c\n    leave\n    ret\n.globl panic_divzero\npanic_divzero:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call panic_divzero_c\n    leave\n    ret\n.globl vec_new\nvec_new:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call vec_new_c\n    leave\n    ret\n.globl vec_push\nvec_push:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call vec_push_c\n    leave\n    ret\n.globl vec_get\nvec_get:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call vec_get_c\n    leave\n    ret\n.globl vec_set\nvec_set:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call vec_set_c\n    leave\n    ret\n.globl vec_len\nvec_len:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call vec_len_c\n    leave\n    ret\n.globl vec_pop\nvec_pop:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call vec_pop_c\n    leave\n    ret\n.globl math_sqrt\nmath_sqrt:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call math_sqrt_c\n    leave\n    ret\n.globl math_pow\nmath_pow:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call math_pow_c\n    leave\n    ret\n.globl math_abs\nmath_abs:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call math_abs_c\n    leave\n    ret\n.globl rand_int\nrand_int:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call rand_int_c\n    leave\n    ret\n.globl now_ms\nnow_ms:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call now_ms_c\n    leave\n    ret\n.globl sleep_ms\nsleep_ms:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call sleep_ms_c\n    leave\n    ret\n.globl write_file\nwrite_file:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call write_file_c\n    leave\n    ret\n.globl read_file\nread_file:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call read_file_c\n    leave\n    ret\n.globl append_file\nappend_file:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call append_file_c\n    leave\n    ret\n.globl input_str\ninput_str:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call input_str_c\n    leave\n    ret\n.globl str_eq\nstr_eq:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call str_eq_c\n    leave\n    ret\n.globl char_at\nchar_at:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call char_at_c\n    leave\n    ret\n.globl substr\nsubstr:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call substr_c\n    leave\n    ret\n.globl to_upper\nto_upper:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call to_upper_c\n    leave\n    ret\n.globl to_lower\nto_lower:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call to_lower_c\n    leave\n    ret\n.globl to_str\nto_str:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call to_str_c\n    leave\n    ret\n.globl to_int\nto_int:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call to_int_c\n    leave\n    ret\n.globl vec_sort\nvec_sort:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call vec_sort_c\n    leave\n    ret\n.globl vec_reverse\nvec_reverse:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call vec_reverse_c\n    leave\n    ret\n.globl math_gcd\nmath_gcd:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call math_gcd_c\n    leave\n    ret\n.globl math_min\nmath_min:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call math_min_c\n    leave\n    ret\n.globl math_max\nmath_max:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call math_max_c\n    leave\n    ret\n.globl is_prime\nis_prime:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call is_prime_c\n    leave\n    ret\n.globl map_new\nmap_new:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call map_new_c\n    leave\n    ret\n.globl map_set\nmap_set:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call map_set_c\n    leave\n    ret\n.globl map_get\nmap_get:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call map_get_c\n    leave\n    ret\n.globl map_has\nmap_has:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call map_has_c\n    leave\n    ret\n.globl vec_sum\nvec_sum:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call vec_sum_c\n    leave\n    ret\n.globl vec_mean\nvec_mean:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call vec_mean_c\n    leave\n    ret\n.globl vec_var\nvec_var:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call vec_var_c\n    leave\n    ret\n.globl vec_std\nvec_std:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call vec_std_c\n    leave\n    ret\n.globl vec_min\nvec_min:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call vec_min_c\n    leave\n    ret\n.globl vec_max\nvec_max:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call vec_max_c\n    leave\n    ret\n.globl dot\ndot:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call dot_c\n    leave\n    ret\n.globl linspace\nlinspace:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call linspace_c\n    leave\n    ret\n.globl csv_column\ncsv_column:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call csv_column_c\n    leave\n    ret\n.globl plot_ascii\nplot_ascii:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call plot_ascii_c\n    leave\n    ret\n.globl svg_plot\nsvg_plot:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call svg_plot_c\n    leave\n    ret\n.globl linreg_fit\nlinreg_fit:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call linreg_fit_c\n    leave\n    ret\n.globl linreg_slope\nlinreg_slope:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call linreg_slope_c\n    leave\n    ret\n.globl linreg_intercept\nlinreg_intercept:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call linreg_intercept_c\n    leave\n    ret\n.globl linreg_predict\nlinreg_predict:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call linreg_predict_c\n    leave\n    ret\n.globl kmeans\nkmeans:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call kmeans_c\n    leave\n    ret\n.globl mlp_xor\nmlp_xor:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call mlp_xor_c\n    leave\n    ret\n.globl vec_contains\nvec_contains:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call vec_contains_c\n    leave\n    ret\n.globl vec_index\nvec_index:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call vec_index_c\n    leave\n    ret\n.globl vec_count\nvec_count:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call vec_count_c\n    leave\n    ret\n.globl vec_slice\nvec_slice:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call vec_slice_c\n    leave\n    ret\n.globl vec_concat\nvec_concat:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call vec_concat_c\n    leave\n    ret\n.globl range_vec\nrange_vec:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call range_vec_c\n    leave\n    ret\n.globl set_from\nset_from:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call set_from_c\n    leave\n    ret\n.globl set_union\nset_union:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call set_union_c\n    leave\n    ret\n.globl set_intersect\nset_intersect:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call set_intersect_c\n    leave\n    ret\n.globl set_diff\nset_diff:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call set_diff_c\n    leave\n    ret\n.globl vec_map\nvec_map:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call vec_map_c\n    leave\n    ret\n.globl vec_filter\nvec_filter:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call vec_filter_c\n    leave\n    ret\n.globl vec_reduce\nvec_reduce:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call vec_reduce_c\n    leave\n    ret\n.globl str_contains\nstr_contains:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call str_contains_c\n    leave\n    ret\n.globl starts_with\nstarts_with:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call starts_with_c\n    leave\n    ret\n.globl ends_with\nends_with:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call ends_with_c\n    leave\n    ret\n.globl str_replace\nstr_replace:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call str_replace_c\n    leave\n    ret\n.globl str_trim\nstr_trim:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call str_trim_c\n    leave\n    ret\n.globl str_repeat\nstr_repeat:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call str_repeat_c\n    leave\n    ret\n.globl split_count\nsplit_count:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call split_count_c\n    leave\n    ret\n.globl split_get\nsplit_get:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call split_get_c\n    leave\n    ret\n.globl join_vec\njoin_vec:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call join_vec_c\n    leave\n    ret\n.globl map_to_json\nmap_to_json:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call map_to_json_c\n    leave\n    ret\n.globl json_get_int\njson_get_int:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call json_get_int_c\n    leave\n    ret\n.globl regex_match\nregex_match:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call regex_match_c\n    leave\n    ret\n.globl vec_median\nvec_median:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call vec_median_c\n    movq rax, xmm0\n    leave\n    ret\n.globl vec_mode\nvec_mode:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call vec_mode_c\n    leave\n    ret\n.globl vec_percentile\nvec_percentile:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call vec_percentile_c\n    movq rax, xmm0\n    leave\n    ret\n.globl correlation\ncorrelation:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call correlation_c\n    movq rax, xmm0\n    leave\n    ret\n.globl vec_normalize\nvec_normalize:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call vec_normalize_c\n    leave\n    ret\n.globl mat_mul\nmat_mul:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call mat_mul_c\n    leave\n    ret\n.globl mat_transpose\nmat_transpose:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call mat_transpose_c\n    leave\n    ret\n.globl mat_vec_mul\nmat_vec_mul:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call mat_vec_mul_c\n    leave\n    ret\n.globl knn_predict\nknn_predict:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call knn_predict_c\n    leave\n    ret\n.globl stump_fit\nstump_fit:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call stump_fit_c\n    leave\n    ret\n.globl stump_predict\nstump_predict:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call stump_predict_c\n    leave\n    ret\n.globl accuracy\naccuracy:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call accuracy_c\n    movq rax, xmm0\n    leave\n    ret\n.globl grad_descent\ngrad_descent:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call grad_descent_c\n    movq rax, xmm0\n    leave\n    ret\n.globl logistic_fit\nlogistic_fit:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call logistic_fit_c\n    leave\n    ret\n.globl logistic_predict\nlogistic_predict:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call logistic_predict_c\n    movq rax, xmm0\n    leave\n    ret\n.globl shuffle_vec\nshuffle_vec:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call shuffle_vec_c\n    leave\n    ret\n.globl clamp\nclamp:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call clamp_c\n    leave\n    ret\n.globl sign\nsign:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call sign_c\n    leave\n    ret\n.globl factorial\nfactorial:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call factorial_c\n    leave\n    ret\n.globl fib_fast\nfib_fast:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call fib_fast_c\n    leave\n    ret\n.globl sieve_count\nsieve_count:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call sieve_count_c\n    leave\n    ret\n.globl binary_search\nbinary_search:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call binary_search_c\n    leave\n    ret\n.globl hash_str\nhash_str:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call hash_str_c\n    leave\n    ret\n.globl rand_range\nrand_range:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call rand_range_c\n    leave\n    ret\n.globl ok_val\nok_val:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call ok_val_c\n    leave\n    ret\n.globl err_val\nerr_val:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call err_val_c\n    leave\n    ret\n.globl is_ok\nis_ok:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call is_ok_c\n    leave\n    ret\n.globl unwrap\nunwrap:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call unwrap_c\n    leave\n    ret\n.globl try_div\ntry_div:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call try_div_c\n    leave\n    ret\n.globl assert_eq\nassert_eq:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call assert_eq_c\n    leave\n    ret\n.globl date_now\ndate_now:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call date_now_c\n    leave\n    ret\n.globl env_get\nenv_get:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call env_get_c\n    leave\n    ret\n.globl http_get\nhttp_get:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call http_get_c\n    leave\n    ret\n.globl base64_encode\nbase64_encode:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call base64_encode_c\n    leave\n    ret\n.globl url_encode\nurl_encode:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call url_encode_c\n    leave\n    ret\n.globl parallel_sum\nparallel_sum:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call parallel_sum_c\n    leave\n    ret\n.globl group_count\ngroup_count:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call group_count_c\n    leave\n    ret\n.globl math_sin\nmath_sin:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call math_sin_c\n    movq rax, xmm0\n    leave\n    ret\n.globl math_cos\nmath_cos:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call math_cos_c\n    movq rax, xmm0\n    leave\n    ret\n.globl math_tan\nmath_tan:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call math_tan_c\n    movq rax, xmm0\n    leave\n    ret\n.globl math_log\nmath_log:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call math_log_c\n    movq rax, xmm0\n    leave\n    ret\n.globl math_exp\nmath_exp:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call math_exp_c\n    movq rax, xmm0\n    leave\n    ret\n.globl lerp\nlerp:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call lerp_c\n    leave\n    ret\n.globl dist\ndist:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call dist_c\n    movq rax, xmm0\n    leave\n    ret\n.globl circle_hit\ncircle_hit:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call circle_hit_c\n    leave\n    ret\n.globl rect_hit\nrect_hit:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call rect_hit_c\n    leave\n    ret\n.globl noise1d\nnoise1d:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call noise1d_c\n    movq rax, xmm0\n    leave\n    ret\n.globl bit_and\nbit_and:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call bit_and_c\n    leave\n    ret\n.globl bit_or\nbit_or:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call bit_or_c\n    leave\n    ret\n.globl bit_xor\nbit_xor:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call bit_xor_c\n    leave\n    ret\n.globl bit_not\nbit_not:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call bit_not_c\n    leave\n    ret\n.globl shift_left\nshift_left:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call shift_left_c\n    leave\n    ret\n.globl shift_right\nshift_right:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call shift_right_c\n    leave\n    ret\n.globl lcm\nlcm:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call lcm_c\n    leave\n    ret\n.globl pow_mod\npow_mod:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call pow_mod_c\n    leave\n    ret\n.globl chess_knight_moves\nchess_knight_moves:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call chess_knight_moves_c\n    leave\n    ret\n.globl panic_stack\npanic_stack:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call panic_stack_c\n    leave\n    ret\n.globl checked_add\nchecked_add:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call checked_add_c\n    leave\n    ret\n.globl checked_sub\nchecked_sub:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call checked_sub_c\n    leave\n    ret\n.globl checked_mul\nchecked_mul:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call checked_mul_c\n    leave\n    ret\n.globl panic_overflow\npanic_overflow:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call panic_overflow_c\n    leave\n    ret\n.globl exit_prog\nexit_prog:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    call exit_prog_c\n    leave\n    ret\n'


class CompileError(Exception):
    pass


TOKEN_RE = re.compile(r'''
    (?P<STRING>"[^"]*")
  | (?P<NUMBER>\d+\.\d+|\d+)
  | (?P<NAME>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<OP>&&|\|\||==|!=|>=|<=|[+\-*/%<>()\,\[\]!?:\.])
  | (?P<SKIP>[ \t\r\n]+)
''', re.VERBOSE)


def tokenize(text):
    tokens, pos = [], 0
    while pos < len(text):
        m = TOKEN_RE.match(text, pos)
        if not m:
            raise CompileError(f'bad character {text[pos]!r}')
        pos = m.end()
        if m.lastgroup != 'SKIP':
            tokens.append((m.lastgroup, m.group()))
    tokens.append(('EOF', ''))
    return tokens


class CodeGen:
    """Expression codegen: result in rax, type is 'int' or 'str'."""

    def __init__(self, var_types, strings, regs=None):
        self.var_types = var_types
        self.strings = strings  # list of (label, value)
        self.regs = regs or {}
        self.label_id = 0

    def new_label(self, prefix):
        self.label_id += 1
        return f'.L{prefix}_{self.label_id}'


    def try_self_op(self, name, expr):
        """x = x + y  ->  add reg_x, y   (no rax round-trip)"""
        if name not in self.regs:
            return None
        m = re.fullmatch(rf'{name}\s*([+\-])\s*(\d+|[A-Za-z_]\w*)', expr.strip())
        if not m:
            return None
        op, rhs = m.group(1), m.group(2)
        if not rhs.isdigit() and rhs not in self.regs:
            return None
        operand = rhs if rhs.isdigit() else self.regs[rhs]
        ins = 'add' if op == '+' else 'sub'
        if operand == '1':
            ins = 'inc' if op == '+' else 'dec'
            code = [f'    {ins} {self.regs[name]}']
        else:
            code = [f'    {ins} {self.regs[name]}, {operand}']
        if CHECKED:
            code.append('    jo panic_overflow')
        return code


    def gen_jump_if_false(self, expr, label):
        """Direct conditional jump for simple comparisons: no bool materialization."""
        m = re.fullmatch(r'(.+?)\s*(==|!=|>=|<=|>|<)\s*(\d+|[A-Za-z_]\w*)', expr.strip())
        if not m:
            code, _ = self.gen_expr(expr)
            return code + ['    test rax, rax', f'    je {label}']
        lhs, op, rhs = m.group(1), m.group(2), m.group(3)
        code, _ = self.gen_expr(lhs)
        operand = rhs if rhs.isdigit() else self.regs.get(rhs, f'[rip + var_{rhs}]')
        inv = {'==': 'jne', '!=': 'je', '>': 'jle', '<': 'jge', '>=': 'jl', '<=': 'jg'}[op]
        return code + [f'    cmp rax, {operand}', f'    {inv} {label}']

    def gen_expr(self, expr):
        if re.fullmatch(r'[0-9+\-*/%() ]+', expr):
            try:
                value = eval(expr, {'__builtins__': {}}, {})
                if isinstance(value, int):
                    if CHECKED and not (-2**63 <= value < 2**63):
                        raise CompileError('integer overflow in constant expression')
                    return [f'    mov rax, {value}'], 'int'
            except Exception:
                pass
        self.tokens = tokenize(expr)
        self.i = 0
        code, typ = self.ternary()
        if self.peek()[0] != 'EOF':
            raise CompileError(f'unexpected {self.peek()[1]!r} in {expr!r}')
        return code, typ

    def peek(self):
        return self.tokens[self.i]

    def next(self):
        tok = self.tokens[self.i]
        self.i += 1
        return tok


    def simple_operand(self, allowed=None):
        """If next tokens are a single number/variable, return its asm operand.
        allowed = operators that may follow it at this precedence level;
        a higher-precedence operator after it (e.g. % in a + b % c) means
        it is NOT simple, or the % would be left unconsumed."""
        kind, val = self.peek()
        nxt = self.tokens[self.i + 1][1] if self.i + 1 < len(self.tokens) else ''
        if allowed is None:
            allowed = ('+', '-', '*', '/', '%', '==', '!=', '>', '<', '>=', '<=', ')', '', ',', '?', ':', '&&', '||', ']')
        if nxt not in allowed:
            return None
        if kind == 'NUMBER':
            if '.' in val:
                return None
            self.next()
            return val, 'int'
        if kind == 'NAME' and val in self.var_types:
            self.next()
            operand = self.regs.get(val, f'[rip + var_{val}]')
            return operand, self.var_types[val]
        return None


    def call(self, name):
        self.next()  # (
        args = []
        if self.peek()[1] != ')':
            while True:
                args.append(self.ternary())
                if self.peek()[1] == ',':
                    self.next()
                    continue
                break
        if self.next()[1] != ')':
            raise CompileError('expected ) in call')
        builtins = {'vec': ('vec_new', 'vec', 0), 'push': ('vec_push', 'vec', 2),
                    'get': ('vec_get', 'int', 2), 'set': ('vec_set', 'vec', 3),
                    'len': ('vec_len', 'int', 1), 'pop': ('vec_pop', 'int', 1), 'sqrt': ('math_sqrt', 'float', 1), 'pow': ('math_pow', 'int', 2), 'abs': ('math_abs', 'int', 1), 'random': ('rand_int', 'int', 1), 'now': ('now_ms', 'int', 0), 'sleep': ('sleep_ms', 'int', 1), 'slen': ('str_len', 'int', 1), 'write_file': ('write_file', 'int', 2), 'read_file': ('read_file', 'str', 1), 'append_file': ('append_file', 'int', 2), 'str_eq': ('str_eq', 'int', 2), 'char_at': ('char_at', 'int', 2), 'substr': ('substr', 'str', 3), 'upper': ('to_upper', 'str', 1), 'lower': ('to_lower', 'str', 1), 'to_str': ('to_str', 'str', 1), 'to_int': ('to_int', 'int', 1), 'sort': ('vec_sort', 'vec', 1), 'reverse': ('vec_reverse', 'vec', 1), 'gcd': ('math_gcd', 'int', 2), 'min': ('math_min', 'int', 2), 'max': ('math_max', 'int', 2), 'is_prime': ('is_prime', 'int', 1), 'map': ('map_new', 'vec', 0), 'map_set': ('map_set', 'vec', 3), 'map_get': ('map_get', 'int', 2), 'map_has': ('map_has', 'int', 2), 'vec_sum': ('vec_sum', 'int', 1), 'vec_mean': ('vec_mean', 'float', 1), 'vec_var': ('vec_var', 'float', 1), 'vec_std': ('vec_std', 'float', 1), 'vec_min': ('vec_min', 'int', 1), 'vec_max': ('vec_max', 'int', 1), 'dot': ('dot', 'int', 2), 'linspace': ('linspace', 'vec', 3), 'csv_column': ('csv_column', 'vec', 2), 'plot_ascii': ('plot_ascii', 'int', 1), 'svg_plot': ('svg_plot', 'int', 2), 'linreg_fit': ('linreg_fit', 'int', 2), 'linreg_slope': ('linreg_slope', 'float', 0), 'linreg_intercept': ('linreg_intercept', 'float', 0), 'linreg_predict': ('linreg_predict', 'float', 1), 'kmeans': ('kmeans', 'vec', 2), 'mlp_xor': ('mlp_xor', 'int', 1), 'vec_contains': ('vec_contains', 'int', 2), 'vec_index': ('vec_index', 'int', 2), 'vec_count': ('vec_count', 'int', 2), 'vec_slice': ('vec_slice', 'vec', 3), 'vec_concat': ('vec_concat', 'vec', 2), 'range_vec': ('range_vec', 'vec', 2), 'set_from': ('set_from', 'vec', 1), 'set_union': ('set_union', 'vec', 2), 'set_intersect': ('set_intersect', 'vec', 2), 'set_diff': ('set_diff', 'vec', 2), 'vec_map': ('vec_map', 'vec', 2), 'vec_filter': ('vec_filter', 'vec', 3), 'vec_reduce': ('vec_reduce', 'int', 2), 'str_contains': ('str_contains', 'int', 2), 'starts_with': ('starts_with', 'int', 2), 'ends_with': ('ends_with', 'int', 2), 'str_replace': ('str_replace', 'str', 3), 'str_trim': ('str_trim', 'str', 1), 'str_repeat': ('str_repeat', 'str', 2), 'split_count': ('split_count', 'int', 2), 'split_get': ('split_get', 'str', 3), 'join_vec': ('join_vec', 'str', 2), 'map_to_json': ('map_to_json', 'str', 1), 'json_get_int': ('json_get_int', 'int', 2), 'regex_match': ('regex_match', 'int', 2), 'vec_median': ('vec_median', 'float', 1), 'vec_mode': ('vec_mode', 'int', 1), 'vec_percentile': ('vec_percentile', 'float', 2), 'correlation': ('correlation', 'float', 2), 'vec_normalize': ('vec_normalize', 'vec', 1), 'mat_mul': ('mat_mul', 'vec', 3), 'mat_transpose': ('mat_transpose', 'vec', 2), 'mat_vec_mul': ('mat_vec_mul', 'vec', 3), 'knn_predict': ('knn_predict', 'int', 4), 'stump_fit': ('stump_fit', 'int', 2), 'stump_predict': ('stump_predict', 'int', 1), 'accuracy': ('accuracy', 'float', 2), 'grad_descent': ('grad_descent', 'float', 1), 'logistic_fit': ('logistic_fit', 'int', 2), 'logistic_predict': ('logistic_predict', 'float', 1), 'shuffle_vec': ('shuffle_vec', 'vec', 2), 'clamp': ('clamp', 'int', 3), 'sign': ('sign', 'int', 1), 'factorial': ('factorial', 'int', 1), 'fib_fast': ('fib_fast', 'int', 1), 'sieve_count': ('sieve_count', 'int', 1), 'binary_search': ('binary_search', 'int', 2), 'hash_str': ('hash_str', 'int', 1), 'rand_range': ('rand_range', 'int', 2), 'ok_val': ('ok_val', 'int', 1), 'err_val': ('err_val', 'int', 1), 'is_ok': ('is_ok', 'int', 1), 'unwrap': ('unwrap', 'int', 1), 'try_div': ('try_div', 'int', 2), 'assert_eq': ('assert_eq', 'int', 2), 'date_now': ('date_now', 'str', 0), 'env_get': ('env_get', 'str', 1), 'http_get': ('http_get', 'str', 1), 'base64_encode': ('base64_encode', 'str', 1), 'url_encode': ('url_encode', 'str', 1), 'parallel_sum': ('parallel_sum', 'int', 2), 'group_count': ('group_count', 'int', 2), 'math_sin': ('math_sin', 'float', 1), 'math_cos': ('math_cos', 'float', 1), 'math_tan': ('math_tan', 'float', 1), 'math_log': ('math_log', 'float', 1), 'math_exp': ('math_exp', 'float', 1), 'lerp': ('lerp', 'int', 3), 'dist': ('dist', 'float', 4), 'circle_hit': ('circle_hit', 'int', 6), 'rect_hit': ('rect_hit', 'int', 6), 'noise1d': ('noise1d', 'float', 1), 'bit_and': ('bit_and', 'int', 2), 'bit_or': ('bit_or', 'int', 2), 'bit_xor': ('bit_xor', 'int', 2), 'bit_not': ('bit_not', 'int', 1), 'shift_left': ('shift_left', 'int', 2), 'shift_right': ('shift_right', 'int', 2), 'lcm': ('lcm', 'int', 2), 'pow_mod': ('pow_mod', 'int', 3), 'chess_knight_moves': ('chess_knight_moves', 'int', 2), 'panic_stack': ('panic_stack', 'int', 0),
                    'str_vec': ('vec_new', 'vec_str', 0), 'push_str': ('vec_push', 'vec_str', 2),
                    'get_str': ('vec_get', 'str', 2), 'set_str': ('vec_set', 'vec_str', 3),
                    'float_vec': ('vec_new', 'vec_float', 0), 'push_f': ('vec_push', 'vec_float', 2),
                    'get_f': ('vec_get', 'float', 2), 'set_f': ('vec_set', 'vec_float', 3),
                    'checked_add': ('checked_add', 'int', 2), 'checked_sub': ('checked_sub', 'int', 2),
                    'checked_mul': ('checked_mul', 'int', 2)}
        # --- lambdas / closures (v1.6) ---
        if name.startswith('__make_closure_'):
            lid = int(name.rsplit('_', 1)[1])
            code = ['    call vec_new', '    push rax',
                    f'    lea rsi, [rip + fn___lambda_{lid}]',
                    '    pop rdi', '    call vec_push', '    push rax']
            for acode, _ in args:
                code += acode + ['    mov rsi, rax', '    pop rdi',
                                 '    call vec_push', '    push rax']
            code.append('    pop rax')
            return code, 'fn:' + LAMBDA_RETURNS.get(lid, 'int')
        if name in ('vec_map', 'vec_filter', 'vec_reduce') and len(args) >= 2 and args[-1][1].startswith('fn'):
            return self.vec_fn_call(name, args)
        if name in self.var_types and name not in builtins and name not in FN_NAMES and name not in STRUCTS and name not in CLASSES:
            # calling a function value: f(x) where f is a closure
            base = self.regs.get(name, f'[rip + var_{name}]')
            code = [f'    mov rax, {base}', '    push rax']
            for acode, _ in args:
                code += acode + ['    push rax']
            arg_regs = ['rsi', 'rdx', 'rcx', 'r8', 'r9']
            if len(args) > 5:
                raise CompileError('lambda calls support at most 5 arguments')
            for i in reversed(range(len(args))):
                code.append(f'    pop {arg_regs[i]}')
            code += ['    pop rdi', '    mov rax, [rdi + 16]', '    call rax']
            typ = self.var_types[name]
            return code, typ.split(':', 1)[1] if typ.startswith('fn:') else 'int'
        if name == 'vec_reduce' and len(args) == 3 and not args[-1][1].startswith('fn'):
            raise CompileError(f'{name} with 3 arguments needs a lambda as last argument')
        if name in builtins and len(args) != builtins[name][2]:
            raise CompileError(f'{name} needs {builtins[name][2]} arguments, got {len(args)}')
        code = []
        for ai, (acode, atype) in enumerate(args):
            if name in ('push_f',) and ai == 1 and atype == 'int':
                acode = acode + ['    cvtsi2sd xmm0, rax', '    movq rax, xmm0']
            if name in ('set_f',) and ai == 2 and atype == 'int':
                acode = acode + ['    cvtsi2sd xmm0, rax', '    movq rax, xmm0']
            if name in ('sqrt',) and atype == 'int':
                acode = acode + ['    cvtsi2sd xmm0, rax', '    movq rax, xmm0']
            code += acode + ['    push rax']
        arg_regs = ['rdi', 'rsi', 'rdx', 'rcx', 'r8', 'r9']
        for i in reversed(range(len(args))):
            code.append(f'    pop {arg_regs[i]}')
        if name in CLASSES and CLASSES[name]['init_params'] is not None:
            fields = CLASSES[name]['fields']
            want = len(CLASSES[name]['init_params'])
            if len(args) != want:
                raise CompileError(f'{name} constructor needs {want} arguments, got {len(args)}')
            code = [f'    mov rdi, {max(len(fields), 1) * 8}', '    call mem_alloc']
            code += [f'    mov qword ptr [rax + {i * 8}], 0' for i in range(len(fields))]
            code.append('    push rax')
            for acode, _ in args:
                code += acode + ['    push rax']
            for i in reversed(range(len(args))):
                code.append(f'    pop {arg_regs[i + 1]}')
            code += ['    mov rdi, [rsp]', f'    call fn_{name}__init', '    pop rax']
            return code, f'struct:{name}'
        if name in STRUCTS:
            fields = STRUCTS[name]
            if len(args) != len(fields):
                raise CompileError(f'{name} needs {len(fields)} fields, got {len(args)}')
            code = [f'    mov rdi, {len(fields) * 8}', '    call mem_alloc', '    push rax']
            for i, (acode, _) in enumerate(args):
                code += acode + ['    mov rcx, [rsp]', f'    mov [rcx + {i * 8}], rax']
            code.append('    pop rax')
            return code, f'struct:{name}'
        if name in builtins:
            target, typ, _ = builtins[name]
            code.append(f'    call {target}')
            return code, typ
        if name not in FN_NAMES:
            raise CompileError(f'unknown function {name}')
        code.append(f'    call fn_{name}')
        return code, FN_RETURNS.get(name, 'int')



    def vec_fn_call(self, name, args):
        """vec_map(v, f) / vec_filter(v, f) / vec_reduce(v, init, f)
        with a closure f: inline loop, closure called SysV-style
        (env in rdi) so it works on Linux and Windows alike."""
        if name == 'vec_reduce':
            if len(args) == 2:
                vec_code, init_code, fn_code = args[0][0], ['    xor eax, eax'], args[1][0]
            elif len(args) == 3:
                vec_code, init_code, fn_code = args[0][0], args[1][0], args[2][0]
            else:
                raise CompileError('vec_reduce needs (vec, lambda) or (vec, init, lambda)')
        else:
            if len(args) != 2:
                raise CompileError(f'{name} needs (vec, lambda)')
            vec_code, fn_code = args[0][0], args[1][0]
            init_code = None
        loop = self.new_label('vecfn')
        end = self.new_label('vecfnend')
        # stack: [rsp]=index/acc, [rsp+8]=result, [rsp+16]=closure, [rsp+24]=vec
        code = vec_code + ['    push rax'] + fn_code + ['    push rax']
        if name == 'vec_reduce':
            code += init_code + ['    push rax', '    push 0']
            # [rsp]=index [rsp+8]=acc [rsp+16]=closure [rsp+24]=vec
            code += [f'{loop}:',
                     '    mov rax, [rsp + 24]', '    mov rcx, [rsp]',
                     '    cmp rcx, [rax]', f'    jge {end}',
                     '    mov rdx, [rax + 16 + rcx*8]',
                     '    mov rsi, [rsp + 8]',
                     '    mov rdi, [rsp + 16]', '    mov rax, [rdi + 16]',
                     '    call rax', '    mov [rsp + 8], rax',
                     '    inc qword ptr [rsp]', f'    jmp {loop}',
                     f'{end}:', '    mov rax, [rsp + 8]', '    add rsp, 32']
            return code, 'int'
        code += ['    call vec_new', '    push rax', '    push 0']
        code += [f'{loop}:',
                 '    mov rax, [rsp + 24]', '    mov rcx, [rsp]',
                 '    cmp rcx, [rax]', f'    jge {end}',
                 '    mov rsi, [rax + 16 + rcx*8]']
        if name == 'vec_filter':
            code += ['    push rsi',
                     '    mov rdi, [rsp + 24]', '    mov rax, [rdi + 16]',
                     '    call rax', '    mov rcx, rax', '    pop rsi',
                     '    test rcx, rcx', f'    je {loop}_skip',
                     '    mov rdi, [rsp + 8]', '    call vec_push',
                     '    mov [rsp + 8], rax', f'{loop}_skip:']
        else:  # vec_map
            code += ['    mov rdi, [rsp + 16]', '    mov rax, [rdi + 16]',
                     '    call rax', '    mov rsi, rax',
                     '    mov rdi, [rsp + 8]', '    call vec_push',
                     '    mov [rsp + 8], rax']
        code += ['    inc qword ptr [rsp]', f'    jmp {loop}',
                 f'{end}:', '    mov rax, [rsp + 8]', '    add rsp, 32']
        return code, 'vec'

    def ternary(self):
        code, typ = self.logical_or()
        if self.peek()[1] == '?':
            self.next()
            tcode, ttyp = self.ternary()
            if self.next()[1] != ':':
                raise CompileError('expected : in ternary')
            fcode, _ = self.ternary()
            else_l = self.new_label('ternelse')
            end_l = self.new_label('ternend')
            code += ['    test rax, rax', f'    je {else_l}'] + tcode + [
                f'    jmp {end_l}', f'{else_l}:'] + fcode + [f'{end_l}:']
            typ = ttyp
        return code, typ

    def logical_or(self):
        code, typ = self.logical_and()
        while self.peek()[1] == '||':
            self.next()
            rcode, _ = self.logical_and()
            true_l = self.new_label('ortrue')
            end_l = self.new_label('orend')
            code += ['    test rax, rax', f'    jne {true_l}'] + rcode + [
                '    test rax, rax', f'    jne {true_l}',
                '    xor eax, eax', f'    jmp {end_l}',
                f'{true_l}:', '    mov rax, 1', f'{end_l}:']
            typ = 'int'
        return code, typ

    def logical_and(self):
        code, typ = self.comparison()
        while self.peek()[1] == '&&':
            self.next()
            rcode, _ = self.comparison()
            false_l = self.new_label('andfalse')
            end_l = self.new_label('andend')
            code += ['    test rax, rax', f'    je {false_l}'] + rcode + [
                '    test rax, rax', f'    je {false_l}',
                '    mov rax, 1', f'    jmp {end_l}',
                f'{false_l}:', '    xor eax, eax', f'{end_l}:']
            typ = 'int'
        return code, typ


    def float_binop(self, code, typ, rcode, rtyp, op):
        ins = {'+': 'addsd', '-': 'subsd', '*': 'mulsd', '/': 'divsd'}[op]
        conv_l = ['    movq xmm0, rax'] if typ == 'float' else ['    cvtsi2sd xmm0, rax']
        conv_r = ['    movq xmm1, rcx'] if rtyp == 'float' else ['    cvtsi2sd xmm1, rcx']
        return code + ['    push rax'] + rcode + ['    mov rcx, rax', '    pop rax'] + conv_l + conv_r + [f'    {ins} xmm0, xmm1', '    movq rax, xmm0']

    def comparison(self):
        code, typ = self.additive()
        while self.peek()[1] in ('==', '!=', '>', '<', '>=', '<='):
            op = self.next()[1]
            cc = {'==': 'e', '!=': 'ne', '>': 'g', '<': 'l', '>=': 'ge', '<=': 'le'}[op]
            simple = self.simple_operand(('==', '!=', '>', '<', '>=', '<=', ')', '', ',', '?', ':', '&&', '||', ']')) if typ == 'int' else None
            if simple and simple[1] == 'int':
                code += [f'    cmp rax, {simple[0]}',
                         f'    set{cc} al', '    movzx rax, al']
            else:
                if simple:  # float variable operand: reload as expr
                    rcode, rtyp = [f'    mov rax, {simple[0]}'], simple[1]
                else:
                    rcode, rtyp = self.additive()
                if typ == 'float' or rtyp == 'float':
                    conv_l = ['    movq xmm0, rax'] if typ == 'float' else ['    cvtsi2sd xmm0, rax']
                    conv_r = ['    movq xmm1, rcx'] if rtyp == 'float' else ['    cvtsi2sd xmm1, rcx']
                    fcc = {'==': 'e', '!=': 'ne', '>': 'a', '<': 'b', '>=': 'ae', '<=': 'be'}[op]
                    code += ['    push rax'] + rcode + ['    mov rcx, rax', '    pop rax'] + conv_l + conv_r + [
                        '    comisd xmm0, xmm1', f'    set{fcc} al', '    movzx rax, al']
                else:
                    code += ['    push rax'] + rcode + [
                        '    mov rcx, rax',
                        '    pop rax',
                        '    cmp rax, rcx',
                        f'    set{cc} al',
                        '    movzx rax, al',
                    ]
            typ = 'int'
        return code, typ

    def additive(self):
        code, typ = self.multiplicative()
        while self.peek()[1] in ('+', '-'):
            op = self.next()[1]
            if typ.startswith('vec'):
                raise CompileError('cannot do arithmetic on a vector')
            simple = self.simple_operand(('+', '-', '==', '!=', '>', '<', '>=', '<=', ')', '', ',', '?', ':', '&&', '||', ']')) if typ == 'int' else None
            if simple and simple[1] == 'int':
                ins = 'add' if op == '+' else 'sub'
                code += [f'    {ins} rax, {simple[0]}']
                if CHECKED:
                    code.append('    jo panic_overflow')
                continue
            rcode, rtyp = self.multiplicative()
            if typ == 'float' or rtyp == 'float':
                code = self.float_binop(code, typ, rcode, rtyp, op)
                typ = 'float'
            elif op == '+' and (typ == 'str' or rtyp == 'str'):
                code += ['    push rax'] + rcode + [
                    '    mov rsi, rax',
                    '    pop rdi',
                    '    call str_concat',
                ]
                typ = 'str'
            else:
                ins = 'add' if op == '+' else 'sub'
                code += ['    push rax'] + rcode + [
                    '    mov rcx, rax',
                    '    pop rax',
                    f'    {ins} rax, rcx',
                ]
                if CHECKED:
                    code.append('    jo panic_overflow')
                typ = 'int'
        return code, typ

    def divmod_code(self, op):
        """idiv with guards: divisor 0 panics; divisor -1 negates instead
        of idiv, so INT_MIN / -1 wraps (documented) instead of SIGFPE."""
        done = self.new_label('divdone')
        code = ['    test rcx, rcx', '    je panic_divzero',
                '    cmp rcx, -1', f'    jne {done}_idiv',
                '    neg rax', '    xor edx, edx', f'    jmp {done}',
                f'{done}_idiv:', '    cqo', '    idiv rcx', f'{done}:']
        if op == '%':
            code.append('    mov rax, rdx')
        return code

    def multiplicative(self):
        code, typ = self.unary()
        while self.peek()[1] in ('*', '/', '%'):
            op = self.next()[1]
            simple = self.simple_operand() if typ == 'int' else None
            if simple and op == '*':
                if not CHECKED and simple[0].isdigit() and int(simple[0]) > 0 and (int(simple[0]) & (int(simple[0]) - 1)) == 0:
                    code += [f'    shl rax, {int(simple[0]).bit_length() - 1}']
                else:
                    code += [f'    imul rax, {simple[0]}']
                if CHECKED:
                    code.append('    jo panic_overflow')
                typ = 'int'
                continue
            if simple and op in ('/', '%'):
                if simple[0] == '0':
                    raise CompileError('division by zero')
                code += [f'    mov rcx, {simple[0]}'] + self.divmod_code(op)
                typ = 'int'
                continue
            rcode, rtyp = self.unary()
            if typ == 'float' or rtyp == 'float':
                if op == '%':
                    raise CompileError('% does not work on floats')
                code = self.float_binop(code, typ, rcode, rtyp, op)
                typ = 'float'
                continue
            if op == '*':
                code += ['    push rax'] + rcode + [
                    '    mov rcx, rax', '    pop rax', '    imul rax, rcx']
                if CHECKED:
                    code.append('    jo panic_overflow')
            elif op in ('/', '%'):
                code += ['    push rax'] + rcode + [
                    '    mov rcx, rax', '    pop rax'] + self.divmod_code(op)
            typ = 'int'
        return code, typ

    def unary(self):
        if self.peek()[1] == '!':
            self.next()
            code, typ = self.unary()
            return code + ['    test rax, rax', '    sete al', '    movzx rax, al'], 'int'
        if self.peek()[1] == '-':
            self.next()
            code, typ = self.unary()
            if typ == 'float':
                return code + ['    mov rcx, 0x8000000000000000', '    xor rax, rcx'], typ
            return code + ['    neg rax'] + (['    jo panic_overflow'] if CHECKED else []), typ
        return self.atom()

    def atom(self):
        kind, val = self.next()
        if kind == 'NUMBER':
            if '.' in val:
                import struct as _st
                bits = _st.unpack('<Q', _st.pack('<d', float(val)))[0]
                return [f'    mov rax, {bits}'], 'float'
            return [f'    mov rax, {val}'], 'int'
        if kind == 'STRING':
            label = f'str_{len(self.strings)}'
            self.strings.append((label, val[1:-1].replace('\\n', '\n').replace('\\t', '\t').replace('\\\\', '\\')))
            return [f'    lea rax, [rip + {label}]'], 'str'
        if kind == 'NAME':
            if val == 'true':
                return ['    mov rax, 1'], 'int'
            if val == 'false':
                return ['    xor eax, eax'], 'int'
            if self.peek()[1] == '(':
                return self.call(val)
            if self.peek()[1] == '.' and self.i + 2 < len(self.tokens) and self.tokens[self.i + 2][1] == '(':
                self.next()  # .
                method = self.next()[1]
                typ = self.var_types.get(val, '')
                if not typ.startswith('struct:'):
                    raise CompileError(f'{val} is not an object, cannot call .{method}()')
                cname = typ.split(':')[1]
                if cname not in CLASSES or method not in CLASSES[cname]['methods']:
                    raise CompileError(f'class {cname} has no method {method}')
                self.next()  # (
                margs = []
                if self.peek()[1] != ')':
                    while True:
                        margs.append(self.ternary())
                        if self.peek()[1] == ',':
                            self.next()
                            continue
                        break
                if self.next()[1] != ')':
                    raise CompileError('expected ) in method call')
                want = len(CLASSES[cname]['methods'][method])
                if len(margs) != want:
                    raise CompileError(f'{cname}.{method} needs {want} arguments, got {len(margs)}')
                base = self.regs.get(val, f'[rip + var_{val}]')
                code = [f'    mov rax, {base}', '    push rax']
                for acode, _ in margs:
                    code += acode + ['    push rax']
                arg_regs = ['rdi', 'rsi', 'rdx', 'rcx', 'r8', 'r9']
                for i in reversed(range(len(margs))):
                    code.append(f'    pop {arg_regs[i + 1]}')
                code += ['    pop rdi', f'    call fn_{cname}__{method}']
                return code, CLASSES[cname].get('method_returns', {}).get(method, 'int')
            if self.peek()[1] == '.':
                self.next()
                field = self.next()[1]
                typ = self.var_types.get(val, '')
                if not typ.startswith('struct:'):
                    raise CompileError(f'{val} is not a struct')
                fields = STRUCTS[typ.split(':')[1]]
                if field not in fields:
                    raise CompileError(f'no field {field} in {typ}')
                base = self.regs.get(val, f'[rip + var_{val}]')
                if val in self.regs:
                    return [f'    mov rax, [{base} + {fields.index(field) * 8}]'], 'int'
                return [f'    mov rax, {base}', f'    mov rax, [rax + {fields.index(field) * 8}]'], 'int'
            if self.peek()[1] == '[':
                self.next()
                icode, _ = self.ternary()
                if self.next()[1] != ']':
                    raise CompileError('expected ]')
                base = self.regs.get(val, f'[rip + var_{val}]')
                load = [f'    mov rdi, {base}']
                etype = {'vec_str': 'str', 'vec_float': 'float'}.get(self.var_types.get(val, ''), 'int')
                return icode + ['    mov rsi, rax'] + load + ['    call vec_get'], etype
            if val not in self.var_types:
                raise CompileError(f'unknown variable {val}')
            if val in self.regs:
                return [f'    mov rax, {self.regs[val]}'], self.var_types[val]
            return [f'    mov rax, [rip + var_{val}]'], self.var_types[val]
        if val == '[':
            code = ['    call vec_new', '    push rax']
            if self.peek()[1] != ']':
                while True:
                    ecode, _ = self.comparison()
                    code += ecode + ['    mov rsi, rax', '    pop rdi',
                                     '    call vec_push', '    push rax']
                    if self.peek()[1] == ',':
                        self.next()
                        continue
                    break
            if self.next()[1] != ']':
                raise CompileError('expected ]')
            code.append('    pop rax')
            return code, 'vec'
        if val == '(':
            code, typ = self.ternary()
            if self.next()[1] != ')':
                raise CompileError('expected )')
            if self.peek()[1] == '(' and typ.startswith('fn'):
                self.next()
                iargs = []
                if self.peek()[1] != ')':
                    while True:
                        iargs.append(self.ternary())
                        if self.peek()[1] == ',':
                            self.next(); continue
                        break
                if self.next()[1] != ')':
                    raise CompileError('expected ) in lambda call')
                code = code + ['    push rax']
                for acode, _ in iargs:
                    code += acode + ['    push rax']
                for i in reversed(range(len(iargs))):
                    code.append(f'    pop {["rsi","rdx","rcx","r8","r9"][i]}')
                code += ['    pop rdi', '    mov rax, [rdi + 16]', '    call rax']
                return code, typ.split(':', 1)[1] if ':' in typ else 'int'
            return code, typ
        raise CompileError(f'unexpected {val!r}')


def strip_comments(source):
    """Remove # and // comments, but never inside a string literal,
    so print "http://x"; and print "a#b"; keep their text."""
    out, i, in_str = [], 0, False
    while i < len(source):
        ch = source[i]
        if in_str:
            out.append(ch)
            if ch == '\\' and i + 1 < len(source):
                out.append(source[i + 1]); i += 2; continue
            if ch == '"':
                in_str = False
            i += 1; continue
        if ch == '"':
            in_str = True; out.append(ch); i += 1; continue
        if ch == '#' or source.startswith('//', i):
            while i < len(source) and source[i] != '\n':
                i += 1
            continue
        out.append(ch); i += 1
    return ''.join(out)


def split_chunks(source):
    """Split into top-level statements. A chunk ends at a top-level ';'
    or at the closing '}' of a top-level block."""
    source = strip_comments(source)
    chunks, current, depth, in_str = [], [], 0, False
    header_semis = 0
    pos = 0
    chunk_start = 0
    CHUNK_LINES.clear()
    def emit():
        text = ''.join(current)
        lead = len(text) - len(text.lstrip())
        CHUNK_LINES.append(source.count('\n', 0, chunk_start + lead) + 1)
        chunks.append(text.strip())
    while pos < len(source):
        ch = source[pos]
        pos += 1
        current.append(ch)
        if ch == '"':
            in_str = not in_str
        elif not in_str:
            if ch == '{':
                depth += 1
            elif ch == '}':
                depth -= 1
                if depth == 0:
                    # keep '} else {' in the same chunk
                    if re.match(r'\s*(else|while)\b', source[pos:]) and ''.join(current).strip().startswith(('if', 'do')):
                        pass
                    else:
                        emit()
                        current = []
                        chunk_start = pos
                        header_semis = 0
            elif ch == ';' and depth == 0:
                # loopwhile header has two ';' before its '{'
                if ''.join(current).strip().startswith('loopwhile') and header_semis < 2:
                    header_semis += 1
                else:
                    emit()
                    current = []
                    chunk_start = pos
                    header_semis = 0
    tail = ''.join(current).strip()
    if tail:
        lead = len(''.join(current)) - len(''.join(current).lstrip())
        line = source.count('\n', 0, chunk_start + lead) + 1
        raise CompileError(f'missing ; or }} after: {tail!r} (line {line})')
    pairs = [(c, l) for c, l in zip(chunks, CHUNK_LINES) if c]
    CHUNK_LINES[:] = [l for _, l in pairs]
    return [c for c, _ in pairs]


def chunk_defs_uses(chunk):
    defs = set(re.findall(r'\b(?:let|const)\s+([A-Za-z_]\w*)\s*=', chunk))
    defs |= set(re.findall(r'\bforeach\s+([A-Za-z_]\w*)\s+in\b', chunk))
    defs |= set(re.findall(r'\bloopwhile\s+([A-Za-z_]\w*)\s*=', chunk))
    defs |= set(re.findall(r'\bfn\s+([A-Za-z_]\w*)\s*\(', chunk))
    defs |= set(re.findall(r'\binput(?:_str)?\s+([A-Za-z_]\w*)', chunk))
    uses = {n for n in re.findall(r'[A-Za-z_]\w*', chunk)
            if n not in ('let', 'print', 'if', 'else', 'loopwhile', 'while', 'fn', 'return', 'input', 'vec', 'push', 'get', 'set', 'len', 'pop', 'sqrt', 'pow', 'abs', 'random', 'now', 'sleep', 'slen', 'write_file', 'read_file', 'foreach', 'in', 'break', 'continue', 'const', 'end', 'exit', 'end', 'exit', 'true', 'false')}
    return defs, uses - defs


def parse_params(text):
    """'a, b: str, float c' -> (['a','b','c'], ['int','str','float'])"""
    params, types = [], []
    for part in text.split(','):
        part = part.strip()
        if not part:
            continue
        m = re.fullmatch(r'([A-Za-z_]\w*)\s*:\s*(int|str|float)', part)
        if m:
            params.append(m.group(1)); types.append(m.group(2)); continue
        m = re.fullmatch(r'(int|str|float)\s+([A-Za-z_]\w*)', part)
        if m:
            params.append(m.group(2)); types.append(m.group(1)); continue
        if not re.fullmatch(r'[A-Za-z_]\w*', part):
            raise CompileError(f'bad parameter {part!r}')
        params.append(part); types.append('int')
    return params, types


def infer_return_types(source):
    """fn greet() { return "hi"; } -> str; return 1.5; -> float.
    Explicit -> type wins. Also fills FN_PARAM_TYPES."""
    for m in re.finditer(r'\bfn\s+([A-Za-z_]\w*)\s*\(([^)]*)\)\s*(?:->\s*(int|str|float))?\s*\{', source):
        name = m.group(1)
        try:
            params, ptypes = parse_params(m.group(2))
        except CompileError:
            continue
        if any(t != 'int' for t in ptypes):
            FN_PARAM_TYPES.setdefault(name, ptypes)
        if m.group(3):
            FN_RETURNS[name] = m.group(3)
            continue
        if name in FN_RETURNS:
            continue
        try:
            end = _match_brace(source, m.end() - 1)
        except Exception:
            continue
        body = source[m.end():end - 1]
        for rm in re.finditer(r'\breturn\s+([^;]+);', body):
            expr = rm.group(1).strip()
            if expr.startswith('"') or expr.startswith('f"'):
                FN_RETURNS[name] = 'str'; break
            if re.search(r'\d+\.\d+', expr) and '"' not in expr:
                FN_RETURNS[name] = 'float'; break
            if expr.startswith('__make_closure_'):
                FN_RETURNS[name] = 'fn:int'; break
            cm = re.match(r'([A-Za-z_]\w*)\s*\(', expr)
            if cm and FN_RETURNS.get(cm.group(1)) in ('str', 'float'):
                FN_RETURNS[name] = FN_RETURNS[cm.group(1)]; break
            if ' + ' in expr and '"' in expr:
                FN_RETURNS[name] = 'str'; break


class StmtParser:
    """Parse statements: let/print/if/repeat/assignment, ; and { } style."""

    def __init__(self, text, base_line=1):
        self.text = text
        self.i = 0
        self.base_line = base_line
        self.lines = {}  # id(stmt tuple) -> exact source line

    def cur_line(self):
        return self.base_line + self.text.count('\n', 0, self.i)

    def skip(self):
        while self.i < len(self.text) and self.text[self.i].isspace():
            self.i += 1

    def peek_word(self):
        self.skip()
        m = re.match(r'[A-Za-z_]\w*', self.text[self.i:])
        return m.group(0) if m else ''

    def read_until(self, stops):
        """Read until a stop char at depth 0 (outside strings/parens)."""
        start, depth, in_str = self.i, 0, False
        while self.i < len(self.text):
            ch = self.text[self.i]
            if ch == '"':
                in_str = not in_str
            elif not in_str:
                if ch == '(':
                    depth += 1
                elif ch == ')':
                    depth -= 1
                elif depth == 0 and ch in stops:
                    text = self.text[start:self.i]
                    self.i += 1
                    return text.strip(), ch
            self.i += 1
        raise CompileError(f'expected one of {stops!r} in {self.text[start:]!r}')

    def parse_block(self):
        """Parse statements until } or end. Returns list of stmt tuples."""
        stmts = []
        while True:
            self.skip()
            if self.i >= len(self.text):
                return stmts
            if self.text[self.i] == '}':
                self.i += 1
                return stmts
            self.skip()
            line = self.cur_line()
            stmt = self.parse_stmt()
            self.lines[id(stmt)] = line
            stmts.append(stmt)

    def parse_stmt(self):
        word = self.peek_word()
        if word in ('break', 'continue', 'end', 'exit'):
            self.i += len(word)
            text, _ = self.read_until(';')
            return (word,)
        if word == 'struct':
            self.i += 6
            header, _ = self.read_until('{')
            fields = []
            while True:
                self.skip()
                if self.i < len(self.text) and self.text[self.i] == '}':
                    self.i += 1
                    break
                text, _ = self.read_until(';')
                fields.append(text.strip())
            return ('struct', header.strip(), fields)
        if word == 'switch':
            self.i += 6
            expr, _ = self.read_until('{')
            cases = []
            while True:
                self.skip()
                if self.i >= len(self.text) or self.text[self.i] == '}':
                    self.i += 1
                    break
                w = self.peek_word()
                if w == 'case':
                    self.i += 4
                    val, _ = self.read_until('{')
                    cases.append((val.strip(), self.parse_block()))
                elif w == 'default':
                    self.i += 7
                    self.skip()
                    self.i += 1
                    cases.append((None, self.parse_block()))
                else:
                    raise CompileError('switch needs case/default')
            return ('switch', expr.strip(), cases)
        if word == 'do':
            self.i += 2
            self.skip()
            if self.text[self.i] != '{':
                raise CompileError('expected { after do')
            self.i += 1
            block = self.parse_block()
            if self.peek_word() != 'while':
                raise CompileError('do block needs while after it')
            self.i += 5
            cond, _ = self.read_until(';')
            return ('do', cond.strip(), block)
        if word == 'input_str':
            self.i += 9
            text, _ = self.read_until(';')
            return ('input_str', text.strip())
        if word == 'foreach':
            self.i += 7
            header, _ = self.read_until('{')
            m = re.match(r'([A-Za-z_]\w*)\s+in\s+(.+)', header.strip())
            if not m:
                raise CompileError('foreach needs: foreach x in v { }')
            return ('foreach', m.group(1), m.group(2).strip(), self.parse_block())
        if word == 'const':
            self.i += 5
            text, _ = self.read_until(';')
            name, _, expr = text.partition('=')
            return ('const', name.strip(), expr.strip())
        if word == 'let':
            self.i += 3
            text, _ = self.read_until(';')
            name, _, expr = text.partition('=')
            return ('let', name.strip(), expr.strip())
        if word == 'print':
            self.i += 5
            text, _ = self.read_until(';')
            return ('print', text.strip())
        if word == 'fn':
            self.i += 2
            header, _ = self.read_until('{')
            m = re.match(r'([A-Za-z_]\w*)\s*\(([^)]*)\)\s*(?:->\s*(int|str|float))?', header.strip())
            if not m:
                raise CompileError(f'bad fn header {header!r}')
            params, ptypes = parse_params(m.group(2))
            if m.group(3):
                FN_RETURNS[m.group(1)] = m.group(3)
            if any(t != 'int' for t in ptypes):
                FN_PARAM_TYPES[m.group(1)] = ptypes
            return ('fn', m.group(1), params, self.parse_block())
        if word == 'return':
            self.i += 6
            text, _ = self.read_until(';')
            return ('return', text.strip())
        if word == 'input':
            self.i += 5
            text, _ = self.read_until(';')
            return ('input', text.strip())
        if word == 'while':
            self.i += 5
            cond, _ = self.read_until('{')
            return ('while', cond.strip(), self.parse_block())
        if word == 'if':
            self.i += 2
            cond, _ = self.read_until('{')
            then = self.parse_block()
            otherwise = []
            if self.peek_word() == 'else':
                self.i += 4
                self.skip()
                if self.peek_word() == 'if':
                    otherwise = [self.parse_stmt()]
                else:
                    if self.text[self.i] != '{':
                        raise CompileError('expected { after else')
                    self.i += 1
                    otherwise = self.parse_block()
            return ('if', cond.strip(), then, otherwise)
        if word == 'loopwhile':
            self.i += 9
            header, _ = self.read_until('{')
            parts = [part.strip() for part in header.split(';')]
            if len(parts) != 3:
                raise CompileError('loopwhile needs: loopwhile init; condition; step { }')
            return ('loopwhile', parts[0], parts[1], parts[2], self.parse_block())
        text, _ = self.read_until(';')
        text = text.strip()
        m = re.fullmatch(r'([A-Za-z_]\w*)\s*(\+\+|--)', text)
        if m:
            op = '+' if m.group(2) == '++' else '-'
            return ('assign', m.group(1), f'{m.group(1)} {op} 1')
        m = re.match(r'^([A-Za-z_]\w*)\s*(\+=|-=|\*=|/=|%=)\s*(.+)$', text)
        if m:
            return ('assign', m.group(1), f'{m.group(1)} {m.group(2)[0]} ({m.group(3)})')
        if re.match(r'^[A-Za-z_]\w*(\.[A-Za-z_]\w*)?\s*\(', text):
            return ('expr', text)
        m = re.match(r'^([A-Za-z_]\w*)\.([A-Za-z_]\w*)\s*(\+=|-=|\*=|/=|%=|=)\s*(.+)$', text)
        if m:
            expr = m.group(4).strip()
            if m.group(3) != '=':
                expr = f'{m.group(1)}.{m.group(2)} {m.group(3)[0]} ({expr})'
            return ('field_assign', m.group(1), m.group(2), expr)
        name, sep, expr = text.partition('=')
        if not sep:
            raise CompileError(f'unknown statement {text!r}')
        return ('assign', name.strip(), expr.strip())


def gen_chunk(chunk, index, var_types, chunk_line=1):
    """Generate assembly for one chunk. Returns (asm, new_var_types)."""
    strings = []
    # Register allocation: keep chunk variables in callee-saved registers
    # (preserved across print/concat calls), write back at chunk end.
    names = []
    for n in re.findall(r'[A-Za-z_]\w*', chunk):
        if n not in ('let', 'print', 'if', 'else', 'loopwhile', 'while', 'fn', 'return', 'input', 'vec', 'push', 'get', 'set', 'len', 'pop', 'sqrt', 'pow', 'abs', 'random', 'now', 'sleep', 'slen', 'write_file', 'read_file', 'foreach', 'in', 'break', 'continue', 'const', 'true', 'false') and n not in names:
            names.append(n)
    reg_pool = ['rbx', 'r12', 'r13', 'r14', 'r15']
    regs = {name: reg_pool[i] for i, name in enumerate(names[:len(reg_pool)])}
    cg = CodeGen(dict(var_types), strings, regs)
    body = []
    declared_here = {}
    return_label = f'.Lreturn_{index}'
    loop_stack = []  # (continue_label, break_label)

    def store_var(name):
        if name in regs:
            return [f'    mov {regs[name]}, rax']
        return [f'    mov [rip + var_{name}], rax']

    def check_const(name):
        if name in CONST_NAMES:
            raise CompileError(f'cannot assign to const {name}')

    stmt_lines = {}

    def gen_stmts(stmts):
        for stmt in stmts:
            try:
                gen_stmt(stmt)
            except CompileError as e:
                if '(line ' not in str(e) and id(stmt) in stmt_lines:
                    raise CompileError(f'{e} (line {stmt_lines[id(stmt)]})')
                raise

    def gen_stmt(stmt):
            kind = stmt[0]
            if kind in ('let', 'const'):
                if kind == 'let':
                    check_const(stmt[1])
                _, name, expr = stmt
                code, typ = cg.gen_expr(expr)
                cg.var_types[name] = typ
                declared_here[name] = typ
                body.extend(code)
                body.extend(store_var(name))
            elif kind == 'assign':
                _, name, expr = stmt
                check_const(name)
                if name not in cg.var_types:
                    raise CompileError(f'unknown variable {name} (use let first)')
                self_op = cg.try_self_op(name, expr)
                if self_op:
                    body.extend(self_op)
                    return
                push_m = re.fullmatch(rf'push\(\s*{name}\s*,\s*(.+)\)', expr.strip())
                if push_m and name in regs:
                    # Inline fast path: room in capacity -> store directly.
                    code, _ = cg.gen_expr(push_m.group(1))
                    slow = cg.new_label('pushslow')
                    done = cg.new_label('pushdone')
                    body.extend(code)
                    body.extend([
                        f'    mov rcx, [{regs[name]}]',
                        f'    cmp rcx, [{regs[name]} + 8]',
                        f'    jge {slow}',
                        f'    mov [{regs[name]} + 16 + rcx*8], rax',
                        f'    inc qword ptr [{regs[name]}]',
                        f'    jmp {done}',
                        f'{slow}:',
                        '    mov rsi, rax',
                        f'    mov rdi, {regs[name]}',
                        '    call vec_push',
                        f'    mov {regs[name]}, rax',
                        f'{done}:',
                    ])
                    return
                code, typ = cg.gen_expr(expr)
                cg.var_types[name] = typ
                body.extend(code)
                body.extend(store_var(name))
            elif kind == 'expr':
                if stmt[1].strip().startswith('push('):
                    raise CompileError('push must be assigned: v = push(v, x);')
                code, _ = cg.gen_expr(stmt[1])
                body.extend(code)
            elif kind == 'print':
                code, typ = cg.gen_expr(stmt[1])
                body.extend(code)
                body.append('    mov rdi, rax')
                if typ.startswith('vec'):
                    raise CompileError('cannot print a vector directly; use get(v, i) / get_str / get_f')
                body.append('    call print_str_nl' if typ == 'str' else '    call print_float_nl' if typ == 'float' else '    call print_int_nl')
            elif kind == 'if':
                end = cg.new_label('endif')
                otherwise = stmt[3] if len(stmt) > 3 else []
                if otherwise:
                    els = cg.new_label('else')
                    body.extend(cg.gen_jump_if_false(stmt[1], els))
                    gen_stmts(stmt[2])
                    body.append(f'    jmp {end}')
                    body.append(f'{els}:')
                    gen_stmts(otherwise)
                else:
                    body.extend(cg.gen_jump_if_false(stmt[1], end))
                    gen_stmts(stmt[2])
                body.append(f'{end}:')
            elif kind == 'while':
                loop = cg.new_label('while')
                end = cg.new_label('endwhile')
                body.append(f'{loop}:')
                body.extend(cg.gen_jump_if_false(stmt[1], end))
                loop_stack.append((loop, end))
                gen_stmts(stmt[2])
                loop_stack.pop()
                body.append(f'    jmp {loop}')
                body.append(f'{end}:')
            elif kind == 'struct':
                pass
            elif kind == 'field_assign':
                _, var, field, expr = stmt
                typ = cg.var_types.get(var, '')
                if not typ.startswith('struct:'):
                    raise CompileError(f'{var} is not a struct')
                fields = STRUCTS[typ.split(':')[1]]
                code, _ = cg.gen_expr(expr)
                body.extend(code)
                if var in regs:
                    body.append(f'    mov [{regs[var]} + {fields.index(field) * 8}], rax')
                else:
                    body.append(f'    mov rcx, [rip + var_{var}]')
                    body.append(f'    mov [rcx + {fields.index(field) * 8}], rax')
            elif kind == 'input_str':
                name = stmt[1]
                check_const(name)
                cg.var_types[name] = 'str'
                declared_here[name] = 'str'
                body.append('    call input_str')
                body.extend(store_var(name))
            elif kind == 'switch':
                code, _ = cg.gen_expr(stmt[1])
                body.extend(code)
                body.append('    push rax')
                end = cg.new_label('switchend')
                for val, block in stmt[2]:
                    if val is None:
                        gen_stmts(block)
                    else:
                        nxt = cg.new_label('casenext')
                        body.append('    mov rax, [rsp]')
                        body.append(f'    cmp rax, {val}')
                        body.append(f'    jne {nxt}')
                        gen_stmts(block)
                        body.append(f'    jmp {end}')
                        body.append(f'{nxt}:')
                body.append(f'{end}:')
                body.append('    add rsp, 8')
            elif kind == 'do':
                loop = cg.new_label('do')
                end = cg.new_label('enddo')
                body.append(f'{loop}:')
                loop_stack.append((loop, end))
                gen_stmts(stmt[2])
                loop_stack.pop()
                body.extend(cg.gen_jump_if_false(stmt[1], end))
                body.append(f'    jmp {loop}')
                body.append(f'{end}:')
            elif kind in ('end', 'exit'):
                body.append('    call exit_prog')
            elif kind in ('break', 'continue'):
                if not loop_stack:
                    raise CompileError(f'{kind} outside a loop')
                target = loop_stack[-1][1] if kind == 'break' else loop_stack[-1][0]
                body.append(f'    jmp {target}')
            elif kind == 'foreach':
                _, var, vec_expr, block = stmt
                check_const(var)
                code, _vtyp = cg.gen_expr(vec_expr)
                idx_var = f'_fe{cg.label_id}'
                _etype = {'vec_str': 'str', 'vec_float': 'float'}.get(_vtyp, 'int')
                cg.var_types[var] = _etype
                declared_here[var] = _etype
                loop = cg.new_label('foreach')
                end = cg.new_label('endforeach')
                step = cg.new_label('festep')
                body.extend(code)
                body.append('    push rax')   # vec ptr
                body.append('    push 0')     # index
                body.append(f'{loop}:')
                body.append('    mov rax, [rsp + 8]')
                body.append('    mov rcx, [rsp]')
                body.append('    cmp rcx, [rax]')
                body.append(f'    jge {end}')
                body.append('    mov rax, [rax + 16 + rcx*8]')
                body.extend(store_var(var))
                loop_stack.append((step, end))
                gen_stmts(block)
                loop_stack.pop()
                body.append(f'{step}:')
                body.append('    inc qword ptr [rsp]')
                body.append(f'    jmp {loop}')
                body.append(f'{end}:')
                body.append('    add rsp, 16')
            elif kind == 'return':
                code, rtyp = cg.gen_expr(stmt[1])
                if CURRENT_RET == 'float' and rtyp == 'int':
                    code = code + ['    cvtsi2sd xmm0, rax', '    movq rax, xmm0']
                elif rtyp != CURRENT_RET and not (CURRENT_RET == 'int' and rtyp == 'int') and not rtyp.startswith('fn'):
                    raise CompileError(f'return type mismatch: function returns {CURRENT_RET}, got {rtyp}')
                body.extend(code)
                body.append(f'    jmp {return_label}')
            elif kind == 'input':
                name = stmt[1]
                check_const(name)
                cg.var_types[name] = 'int'
                declared_here[name] = 'int'
                body.append('    call read_int')
                body.extend(store_var(name))
            elif kind == 'loopwhile':
                _, init, cond, step, block = stmt
                # init: "i = 0" (declares i if new)
                iname, _, iexpr = init.partition('=')
                iname = iname.strip()
                check_const(iname)
                code, typ = cg.gen_expr(iexpr.strip())
                cg.var_types[iname] = typ
                declared_here[iname] = typ
                body.extend(code)
                body.extend(store_var(iname))
                loop = cg.new_label('loop')
                end = cg.new_label('endloop')
                body.append(f'{loop}:')
                body.extend(cg.gen_jump_if_false(cond, end))
                step_label = cg.new_label('step')
                loop_stack.append((step_label, end))
                gen_stmts(block)
                loop_stack.pop()
                body.append(f'{step_label}:')
                step = step.strip()
                m = re.fullmatch(r'([A-Za-z_]\w*)\s*(\+\+|--)', step)
                if m:
                    step = f"{m.group(1)} = {m.group(1)} {'+' if m.group(2) == '++' else '-'} 1"
                m = re.match(r'^([A-Za-z_]\w*)\s*(\+=|-=|\*=|/=|%=)\s*(.+)$', step)
                if m:
                    step = f'{m.group(1)} = {m.group(1)} {m.group(2)[0]} ({m.group(3)})'
                sname, _, sexpr = step.partition('=')
                self_op = cg.try_self_op(sname.strip(), sexpr.strip())
                if self_op:
                    body.extend(self_op)
                    body.append(f'    jmp {loop}')
                    body.append(f'{end}:')
                    return
                code, typ = cg.gen_expr(sexpr.strip())
                cg.var_types[sname.strip()] = typ
                body.extend(code)
                body.extend(store_var(sname.strip()))
                body.append(f'    jmp {loop}')
                body.append(f'{end}:')

    parser = StmtParser(chunk, chunk_line)
    stmts = parser.parse_block()
    stmt_lines.update(parser.lines)
    is_fn = len(stmts) == 1 and stmts[0][0] == 'fn'
    if is_fn:
        _, fname, params, fbody = stmts[0]
        global CURRENT_RET
        CURRENT_RET = FN_RETURNS.get(fname, 'int')
        ptypes = FN_PARAM_TYPES.get(fname, [])
        for pi, param in enumerate(params):
            cg.var_types[param] = ptypes[pi] if pi < len(ptypes) else 'int'
        if '__' in fname and fname.split('__')[0] in CLASSES:
            cg.var_types['this'] = f"struct:{fname.split('__')[0]}" 
        gen_stmts(fbody)
        label = f'fn_{fname}'
    else:
        CURRENT_RET = 'int'
        gen_stmts(stmts)
        label = f'chunk_{index}'
    asm = ['.section .note.GNU-stack,"",@progbits', '.intel_syntax noprefix',
           '.text', f'.globl {label}', f'{label}:',
           '    push rbp', '    mov rbp, rsp']
    for reg in regs.values():
        asm.append(f'    push {reg}')
    if is_fn:
        asm += ['    inc qword ptr [rip + var___depth]',
                '    cmp qword ptr [rip + var___depth], 10000',
                '    jle 1f', '    call panic_stack', '1:']
        arg_regs = ['rdi', 'rsi', 'rdx', 'rcx', 'r8', 'r9']
        for param, areg in zip(params, arg_regs):
            if param in regs:
                asm.append(f'    mov {regs[param]}, {areg}')
    else:
        for name, reg in regs.items():
            if name in var_types:  # defined in an earlier chunk: load current value
                asm.append(f'    mov {reg}, [rip + var_{name}]')
    asm.extend(body)
    if is_fn:
        asm.append(f'{return_label}:')
        asm.append('    dec qword ptr [rip + var___depth]')
    else:
        for name, reg in regs.items():
            if name in cg.var_types:
                asm.append(f'    mov [rip + var_{name}], {reg}')
    for reg in reversed(list(regs.values())):
        asm.append(f'    pop {reg}')
    asm += ['    pop rbp', '    ret']
    if strings:
        asm.append('.section .rodata')
        for label, value in strings:
            escaped = value.replace('\\', '\\\\').replace('"', '\\"').replace('\n', '\\n').replace('\t', '\\t')
            asm.append(f'{label}: .asciz "{escaped}"')
    return '\n'.join(asm) + '\n', declared_here


def self_update():
    """Check GitHub Releases of the public repo and install a newer Sam++."""
    import json, os, shutil, tempfile, urllib.request, zipfile
    token = os.environ.get('SAMPP_GITHUB_TOKEN', '')
    headers = {'User-Agent': 'SamPlusPlus', 'Accept': 'application/vnd.github+json'}
    if token:
        headers['Authorization'] = f'Bearer {token}'
    url = f'https://api.github.com/repos/{UPDATE_REPO}/releases/latest'
    rel = None
    for attempt in range(2):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=15) as r:
                rel = json.load(r)
            break
        except Exception as e:
            if attempt == 1:
                print(f'Update check failed: {e}')
                print('Network problem or GitHub is unreachable. Check your internet and try again.')
                return 1
    if rel is None:
        return 1
    tag = rel.get('tag_name', '').lstrip('v')
    print(f'Installed: {VERSION} | Latest: {tag}')
    def _vt(v):
        return tuple(int(x) if x.isdigit() else 0 for x in v.split('.'))
    if _vt(tag) <= _vt(VERSION):
        print('Sam++ is up to date.')
        return 0
    asset = next((a for a in rel.get('assets', []) if a['name'].endswith('.zip')), None)
    if not asset:
        print('No update package in the latest release.')
        return 1
    headers['Accept'] = 'application/octet-stream'
    tmp = Path(tempfile.mkdtemp())
    pkg = tmp / asset['name']
    with urllib.request.urlopen(urllib.request.Request(asset['url'], headers=headers), timeout=120) as r:
        pkg.write_bytes(r.read())
    with zipfile.ZipFile(pkg) as z:
        z.extractall(tmp / 'new')
    src = next((tmp / 'new').rglob('sampp.py'), None)
    if src:
        shutil.copy(src, Path(__file__))
        print(f'Updated Sam++ to {tag}. Restart to use it.')
        return 0
    print('Update package had no sampp.py.')
    return 1


def _match_brace(text, i):
    """Index just past the } matching text[i] == { (string-aware)."""
    depth, in_str = 0, False
    while i < len(text):
        ch = text[i]
        if in_str:
            if ch == '\\':
                i += 1
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch == '{':
            depth += 1
        elif ch == '}':
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    raise CompileError('missing } in class definition')


def _parse_class_body(name, body):
    fields, methods, pos = [], [], 0
    while pos < len(body):
        while pos < len(body) and (body[pos].isspace() or body[pos] == ';'):
            pos += 1
        if pos >= len(body):
            break
        fm = re.match(r'fn\s+([A-Za-z_]\w*)\s*\(([^)]*)\)\s*(?:->\s*(int|str|float))?\s*\{', body[pos:])
        if fm:
            mbrace = pos + fm.end() - 1
            mend = _match_brace(body, mbrace)
            params, ptypes = parse_params(fm.group(2))
            methods.append({'name': fm.group(1), 'params': params, 'ptypes': ptypes,
                            'ret': fm.group(3), 'body': body[mbrace + 1:mend - 1]})
            pos = mend
        else:
            semi = body.find(';', pos)
            if semi < 0:
                raise CompileError(f'bad field in class {name}')
            field = body[pos:semi].strip()
            if not re.fullmatch(r'[A-Za-z_]\w*', field):
                raise CompileError(f'bad field {field!r} in class {name}')
            fields.append(field)
            pos = semi + 1
    return fields, methods


def transform_classes(source):
    """class Dog extends Animal implements Speaker { ... }
    interface Speaker { fn speak() -> str; }
    Inherited fields come first; own/overridden/inherited methods are all
    emitted as fn Dog__method(this, ...) for static dispatch.
    super.method(args) calls the parent implementation.
    Optional fn init(...) is the constructor (inherited if not overridden)."""
    while True:
        m = re.search(r'\binterface\s+([A-Za-z_]\w*)\s*\{', source)
        if not m:
            break
        brace = m.end() - 1
        end = _match_brace(source, brace)
        body = source[brace + 1:end - 1]
        sigs = {}
        for sm in re.finditer(r'fn\s+([A-Za-z_]\w*)\s*\(([^)]*)\)\s*(?:->\s*(int|str|float))?\s*;', body):
            params, _ = parse_params(sm.group(2))
            sigs[sm.group(1)] = (params, sm.group(3) or 'int')
        INTERFACES[m.group(1)] = sigs
        repl = '\n' * source[m.start():end].count('\n')
        source = source[:m.start()] + repl + source[end:]

    raw, spans = {}, []
    for m in re.finditer(r'\bclass\s+([A-Za-z_]\w*)(?:\s+extends\s+([A-Za-z_]\w*))?(?:\s+implements\s+([A-Za-z_][\w\s,]*?))?\s*\{', source):
        brace = m.end() - 1
        end = _match_brace(source, brace)
        fields, methods = _parse_class_body(m.group(1), source[brace + 1:end - 1])
        ifaces = [x.strip() for x in (m.group(3) or '').split(',') if x.strip()]
        raw[m.group(1)] = {'parent': m.group(2), 'ifaces': ifaces,
                           'fields': fields, 'methods': methods}
        spans.append((m.start(), end, m.group(1)))
    if not raw:
        return source

    def resolve(name, seen=()):
        if name in CLASSES:
            return CLASSES[name]
        if name not in raw:
            raise CompileError(f'unknown parent class {name}')
        if name in seen:
            raise CompileError(f'circular inheritance: {" -> ".join(seen + (name,))}')
        info = raw[name]
        fields, methods = [], {}
        if info['parent']:
            parent = resolve(info['parent'], seen + (name,))
            fields += parent['fields']
            for mn, md in parent['_method_defs'].items():
                methods[mn] = md
        for f in info['fields']:
            if f in fields:
                raise CompileError(f'class {name} redeclares inherited field {f}')
            fields.append(f)
        for md in info['methods']:
            methods[md['name']] = dict(md, defined_in=name)
        for iface in info['ifaces']:
            if iface not in INTERFACES:
                raise CompileError(f'class {name} implements unknown interface {iface}')
            for mn, (params, ret) in INTERFACES[iface].items():
                if mn not in methods:
                    raise CompileError(f'class {name} does not implement {iface}.{mn}()')
                if len(methods[mn]['params']) != len(params):
                    raise CompileError(f'{name}.{mn} must take {len(params)} arguments for interface {iface}')
        CLASSES[name] = {
            'fields': fields,
            'methods': {mn: md['params'] for mn, md in methods.items()},
            'method_returns': {mn: (md['ret'] or 'int') for mn, md in methods.items()},
            'init_params': methods['init']['params'] if 'init' in methods else None,
            'parent': info['parent'],
            '_method_defs': methods,
        }
        return CLASSES[name]

    for name in raw:
        resolve(name)

    def super_rewrite(body, defined_in):
        parent = raw[defined_in]['parent']
        if 'super.' in body and not parent:
            raise CompileError(f'class {defined_in} uses super but has no parent')
        if not parent:
            return body
        body = re.sub(r'\bsuper\.([A-Za-z_]\w*)\s*\(\s*\)', rf'{parent}__\1(this)', body)
        body = re.sub(r'\bsuper\.([A-Za-z_]\w*)\s*\(', rf'{parent}__\1(this, ', body)
        return body

    for start, end, name in reversed(spans):
        info = CLASSES[name]
        parts = [f"struct {name} {{ " + ''.join(f'{f}; ' for f in info['fields']) + '}']
        for mn, md in info['_method_defs'].items():
            params = ', '.join(['this'] + [f"{pn}: {pt}" if pt != 'int' else pn
                                           for pn, pt in zip(md['params'], md['ptypes'])])
            ret = f" -> {md['ret']}" if md['ret'] else ''
            body = super_rewrite(md['body'], md['defined_in'])
            parts.append(f'fn {name}__{mn}({params}){ret} {{{body}}}')
            if md['ret']:
                FN_RETURNS[f'{name}__{mn}'] = md['ret']
        repl = '\n'.join(parts)
        repl += '\n' * max(0, source[start:end].count('\n') - repl.count('\n'))
        source = source[:start] + repl + source[end:]
    return source


LAMBDA_KEYWORDS = {'let','const','print','if','else','while','loopwhile','foreach','in','fn','return','input','input_str','break','continue','end','exit','true','false','struct','class','extends','implements','interface','super','this','switch','case','default','do','match','defer','import'}
LAMBDA_BUILTINS = {'vec','push','get','set','len','pop','sqrt','pow','abs','random','now','sleep','slen','write_file','read_file','append_file','str_eq','char_at','substr','upper','lower','to_str','to_int','sort','reverse','gcd','min','max','is_prime','map','map_set','map_get','map_has','vec_sum','vec_mean','vec_var','vec_std','vec_min','vec_max','dot','linspace','csv_column','plot_ascii','svg_plot','linreg_fit','linreg_slope','linreg_intercept','linreg_predict','kmeans','mlp_xor','vec_contains','vec_index','vec_count','vec_slice','vec_concat','range_vec','set_from','set_union','set_intersect','set_diff','vec_map','vec_filter','vec_reduce','str_contains','starts_with','ends_with','str_replace','str_trim','str_repeat','split_count','split_get','join_vec','map_to_json','json_get_int','regex_match','vec_median','vec_mode','vec_percentile','correlation','vec_normalize','mat_mul','mat_transpose','mat_vec_mul','knn_predict','stump_fit','stump_predict','accuracy','grad_descent','logistic_fit','logistic_predict','shuffle_vec','clamp','sign','factorial','fib_fast','sieve_count','binary_search','hash_str','rand_range','ok_val','err_val','is_ok','unwrap','try_div','assert_eq','date_now','env_get','http_get','base64_encode','url_encode','parallel_sum','group_count','math_sin','math_cos','math_tan','math_log','math_exp','lerp','dist','circle_hit','rect_hit','noise1d','bit_and','bit_or','bit_xor','bit_not','shift_left','shift_right','lcm','pow_mod','chess_knight_moves','str_vec','push_str','get_str','set_str','float_vec','push_f','get_f','set_f','checked_add','checked_sub','checked_mul'}

def transform_lambdas(source):
    """fn(x) { return x*x; } and fn(x) => x*x become closures:
    a generated fn __lambda_N(__env, x) plus __make_closure_N(captures...)
    which builds a vec [code_ptr, capture0, ...]. Captures are by value."""
    generated = []
    counter = [0]
    fn_names = set(re.findall(r'\bfn\s+([A-Za-z_]\w*)\s*\(', source))
    type_names = set(re.findall(r'\b(?:struct|class|interface)\s+([A-Za-z_]\w*)', source))

    def captures(body, params):
        clean = re.sub(r'"[^"]*"', '""', body)
        declared = set(params)
        declared |= set(re.findall(r'\b(?:let|const)\s+([A-Za-z_]\w*)', clean))
        declared |= set(re.findall(r'\bforeach\s+([A-Za-z_]\w*)\s+in\b', clean))
        declared |= set(re.findall(r'\bloopwhile\s+([A-Za-z_]\w*)\s*=', clean))
        declared |= set(re.findall(r'\binput(?:_str)?\s+([A-Za-z_]\w*)', clean))
        caps = []
        for m in re.finditer(r'[A-Za-z_]\w*', clean):
            n = m.group(0)
            if n in declared or n in LAMBDA_KEYWORDS or n in LAMBDA_BUILTINS:
                continue
            if n in fn_names or n in type_names or n.startswith('__lambda_') or n.startswith('__make_closure_'):
                continue
            if m.start() > 0 and clean[m.start()-1] == '.':
                continue
            if n not in caps:
                caps.append(n)
        return caps

    def convert(text):
        while True:
            m = re.search(r'\bfn\s*\(', text)
            if not m:
                return text
            # find matching ) for params
            i = text.index('(', m.start())
            depth, j, in_str = 0, i, False
            while j < len(text):
                ch = text[j]
                if ch == '"':
                    in_str = not in_str
                elif not in_str:
                    if ch == '(':
                        depth += 1
                    elif ch == ')':
                        depth -= 1
                        if depth == 0:
                            break
                j += 1
            if j >= len(text):
                raise CompileError('lambda: missing ) in parameter list')
            params_text = text[i+1:j]
            params, _pt = parse_params(params_text)
            rest = text[j+1:]
            arrow = re.match(r'\s*(?:->\s*(int|str|float)\s*)?=>', rest)
            brace = re.match(r'\s*(?:->\s*(int|str|float)\s*)?\{', rest)
            if arrow:
                ret = arrow.group(1)
                start = j + 1 + arrow.end()
                depth, k, in_str = 0, start, False
                while k < len(text):
                    ch = text[k]
                    if ch == '"':
                        in_str = not in_str
                    elif not in_str:
                        if ch in '([{':
                            depth += 1
                        elif ch in ')]}':
                            if depth == 0:
                                break
                            depth -= 1
                        elif depth == 0 and ch in ',;':
                            break
                    k += 1
                expr = text[start:k].strip()
                if not expr:
                    raise CompileError('lambda: empty => body')
                body = f'return {expr};'
                end = k
            elif brace:
                ret = brace.group(1)
                bstart = j + 1 + brace.end() - 1
                end = _match_brace(text, bstart)
                body = text[bstart+1:end-1]
            else:
                raise CompileError('lambda needs { ... } or => expression after fn(...)')
            body = convert(body)  # nested lambdas first
            lid = counter[0]; counter[0] += 1
            caps = captures(body, params)
            if ret:
                LAMBDA_RETURNS[lid] = ret
            else:
                rm = re.search(r'\breturn\s+([^;]+);', body)
                if rm and rm.group(1).strip().startswith('"'):
                    LAMBDA_RETURNS[lid] = 'str'
                elif rm and re.search(r'\d+\.\d+', rm.group(1)):
                    LAMBDA_RETURNS[lid] = 'float'
                else:
                    LAMBDA_RETURNS[lid] = 'int'
            LAMBDA_ARITY[lid] = len(params)
            cap_lets = ''.join(f'let {c} = get(__env, {idx+1}); ' for idx, c in enumerate(caps))
            all_params = ', '.join(['__env'] + params)
            ret_s = f' -> {LAMBDA_RETURNS[lid]}' if LAMBDA_RETURNS[lid] != 'int' else ''
            generated.append(f'fn __lambda_{lid}({all_params}){ret_s} {{ {cap_lets}{body} }}')
            repl = f"__make_closure_{lid}({', '.join(caps)})"
            text = text[:m.start()] + repl + text[end:]
    out = convert(source)
    if generated:
        out = out.rstrip() + '\n' + '\n'.join(generated) + '\n'
    return out

def preprocess_source(source, base_dir=None, _seen=None):
    # imports: import "lib.spp";  (inlined at compile time)
    if base_dir is not None:
        def isub(m):
            rel = m.group(1)
            compiler_dir = pathlib.Path(__file__).resolve().parent
            candidates = [pathlib.Path(base_dir) / rel,
                          compiler_dir / rel,
                          compiler_dir / 'std' / rel]
            if rel.startswith('pkg/'):
                pkg = rel[4:].removesuffix('.spp')
                candidates += [compiler_dir / 'std' / 'packages' / pkg / f'{pkg}.spp',
                               pathlib.Path(base_dir) / 'packages' / pkg / f'{pkg}.spp',
                               compiler_dir / 'std' / 'packages' / rel[4:]]
            path = next((c.resolve() for c in candidates if c.exists()), None)
            if path is None:
                line = source.count('\n', 0, m.start()) + 1
                raise CompileError(f'import not found: {rel} (line {line})')
            seen = _seen or set()
            if path in seen:
                raise CompileError(f'import cycle: {rel}')
            return preprocess_source(path.read_text(encoding='utf-8'), path.parent, seen | {path})
        source = re.sub(r'(?m)^\s*import\s+"([^"]+)"\s*;', isub, source)
    source = transform_classes(source)
    # match is switch with a Rust name
    source = re.sub(r'\bmatch\s+', 'switch ', source)
    # defer: run statement at end of program (Go style, LIFO)
    deferred = []
    def dsub(m):
        deferred.append(m.group(1))
        return ''
    source = re.sub(r'(?m)^\s*defer\s+(.+);\s*$', dsub, source)
    if deferred:
        source += '\n' + '\n'.join(f'{d};' for d in reversed(deferred)) + '\n'
    # f-strings: f"score={score} name={name}" -> concat with to_str for ints
    def fsub(m):
        body = m.group(1)
        parts = re.split(r'\{([A-Za-z_]\w*)\}', body)
        out = []
        for i, part in enumerate(parts):
            if i % 2 == 0:
                if part:
                    out.append(f'"{part}"')
            else:
                out.append(f'to_str({part})')
        return '(' + ' + '.join(out or ['""']) + ')'
    source = re.sub(r'(?<![A-Za-z0-9_])f"([^"]*)"', fsub, source)
    # comprehensions in let/assign: let v = [x*x for x in a if x > 0];
    def csub(m):
        indent, name, expr, var, vec, cond = m.group(1), m.group(2), m.group(3), m.group(4), m.group(5), m.group(6)
        push = f'{name} = push({name}, {expr});'
        if cond:
            push = f'if {cond} {{ {push} }}'
        return (f'{indent}let {name} = vec();\n{indent}foreach {var} in {vec} {{ {push} }}')
    source = re.sub(r'(?m)^(\s*)(?:let\s+)?([A-Za-z_]\w*)\s*=\s*\[([^\]]+?)\s+for\s+([A-Za-z_]\w*)\s+in\s+([^\]]+?)(?:\s+if\s+([^\]]+?))?\]\s*;',
                    csub, source)
    source = transform_lambdas(source)
    return source



# --- Package manager (v1.5): simple registry, no central server yet ---
# sampp install <name> [--registry <url-or-path>]   (default: $SAMPP_REGISTRY
#   or the Sampp repo registry.json (public repo, no token needed).
#   the repo to be public or a local registry file)
# sampp install <https://.../pkg.spp | ./local.spp>
# sampp list | sampp remove <name> | sampp search [text]
# Packages install to <compiler>/std/packages/<name>/<name>.spp and are used
# with: import "pkg/<name>.spp";
DEFAULT_REGISTRY = 'https://raw.githubusercontent.com/samf12-cyber/Sampp/main/registry.json'


def _packages_dir():
    return pathlib.Path(__file__).resolve().parent / 'std' / 'packages'


def _valid_pkg_name(name):
    return bool(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]*', name))


def _fetch_text(url):
    import urllib.request
    if url.startswith(('http://', 'https://')):
        req = urllib.request.Request(url, headers={'User-Agent': 'SamPlusPlus'})
        with urllib.request.urlopen(req, timeout=30) as r:
            data = r.read(5 * 1024 * 1024 + 1)
    else:
        path = pathlib.Path(url.removeprefix('file://')).expanduser()
        data = path.read_bytes()
    if len(data) > 5 * 1024 * 1024:
        raise ValueError('package larger than 5MB, refusing')
    return data.decode('utf-8')


def _load_registry(registry):
    import json, os
    registry = registry or os.environ.get('SAMPP_REGISTRY') or DEFAULT_REGISTRY
    data = json.loads(_fetch_text(registry))
    return data.get('packages', data)


def pkg_command(args):
    cmd = args[0]
    registry = args[args.index('--registry') + 1] if '--registry' in args else None
    rest = [a for a in args[1:] if a != '--registry' and a != registry]
    try:
        if cmd == 'list':
            base = _packages_dir()
            pkgs = sorted(d.name for d in base.iterdir() if d.is_dir()) if base.exists() else []
            print('\n'.join(pkgs) if pkgs else 'No packages installed.')
            return 0
        if cmd == 'search':
            pkgs = _load_registry(registry)
            q = rest[0].lower() if rest else ''
            for name, info in sorted(pkgs.items()):
                desc = info.get('description', '') if isinstance(info, dict) else ''
                if q in name.lower() or q in desc.lower():
                    print(f"{name} {info.get('version', '') if isinstance(info, dict) else ''} - {desc}")
            return 0
        if cmd == 'remove':
            if not rest or not _valid_pkg_name(rest[0]):
                print('usage: sampp remove <name>'); return 1
            import shutil
            target = _packages_dir() / rest[0]
            if not target.exists():
                print(f'Package {rest[0]} is not installed.'); return 1
            shutil.rmtree(target)
            print(f'Removed {rest[0]}.')
            return 0
        if cmd == 'install':
            if not rest:
                print('usage: sampp install <name|url|path.spp> [--registry <url-or-path>]'); return 1
            target = rest[0]
            if target.startswith(('http://', 'https://')) or target.endswith('.spp'):
                name = pathlib.Path(target.split('?')[0]).stem
                if not _valid_pkg_name(name):
                    print(f'Bad package name {name!r}'); return 1
                code = _fetch_text(target)
                version = 'local'
            else:
                name = target
                if not _valid_pkg_name(name):
                    print(f'Bad package name {name!r}'); return 1
                pkgs = _load_registry(registry)
                if name not in pkgs:
                    print(f'Package {name} not found in registry. Try: sampp search {name}'); return 1
                info = pkgs[name]
                url = info['url'] if isinstance(info, dict) else info
                version = info.get('version', '?') if isinstance(info, dict) else '?'
                code = _fetch_text(url)
            dest_dir = _packages_dir() / name
            dest_dir.mkdir(parents=True, exist_ok=True)
            (dest_dir / f'{name}.spp').write_text(code, encoding='utf-8')
            print(f'Installed {name} {version} -> {dest_dir / (name + ".spp")}')
            print(f'Use it with: import "pkg/{name}.spp";')
            return 0
    except Exception as e:
        print(f'Package error: {e}')
        print('Registry may be unreachable: check your internet, pass --registry <local registry.json>, or install a .spp URL/path directly.')
        return 1
    return 1


def main():
    args = sys.argv[1:]
    if args and args[0] in ('--version', '-v'):
        print(f'Sam++ {VERSION}')
        return 0
    if args and args[0] == '--update':
        return self_update()
    if args and args[0] in ('install', 'list', 'remove', 'search'):
        return pkg_command(args)
    if not args:
        print('usage: python sampp.py program.spp [-o program] [--run] [--check] | install|list|remove|search <pkg>')
        return 1
    if '--run' in args or '--check' in args:
        import tempfile, shutil
        mode = '--run' if '--run' in args else '--check'
        rest = [a for a in args if a not in ('--run', '--check')]
        if not rest:
            print(f'usage: sampp program.spp {mode}'); return 1
        src = rest[0]
        # drop any -o <path>: temp output only, never beside source
        if '-o' in rest:
            i = rest.index('-o'); rest = rest[:i] + rest[i+2:]
        if os.name == 'nt' and '--target' not in rest:
            rest += ['--target', 'windows']
        tmpdir = tempfile.mkdtemp(prefix='sampp-')
        try:
            exe = os.path.join(tmpdir, 'program.exe' if os.name == 'nt' or '--target' in rest else 'program')
            r = subprocess.run([sys.executable, os.path.abspath(__file__), src, '-o', exe] + rest[1:])
            if r.returncode != 0:
                return r.returncode
            if mode == '--check':
                print(f'check ok: {src}')
                return 0
            return subprocess.run([exe]).returncode
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)
    global CHECKED
    CHECKED = '--checked' in args
    src_path = Path(args[0])
    out_path = Path(args[args.index('-o') + 1]) if '-o' in args else src_path.with_suffix('')
    source = preprocess_source(src_path.read_text(encoding='utf-8'), src_path.parent)
    for m in re.finditer(r'\bstruct\s+([A-Za-z_]\w*)\s*\{([^}]*)\}', source):
        STRUCTS[m.group(1)] = [f.strip().rstrip(';') for f in m.group(2).split(';') if f.strip()]
    FN_NAMES.update(re.findall(r'\bfn\s+([A-Za-z_]\w*)\s*\(', source))
    infer_return_types(source)
    infer_return_types(source)  # second pass: return other_fn() chains
    CONST_NAMES.update(re.findall(r'\bconst\s+([A-Za-z_]\w*)\s*=', re.sub(r'"[^"]*"', '""', strip_comments(source))))
    chunks = split_chunks(source)
    target_windows = '--target' in args and args[args.index('--target') + 1] == 'windows'
    cc = os.environ.get('SAMPP_CC', 'x86_64-w64-mingw32-gcc' if target_windows else 'gcc')
    CACHE.mkdir(exist_ok=True)

    # Dependency graph: chunk depends on latest earlier chunk defining a var it uses.
    definer = {}
    deps = []
    for idx, chunk in enumerate(chunks):
        defs, uses = chunk_defs_uses(chunk)
        deps.append({definer[u] for u in uses if u in definer})
        for d in defs:
            definer[d] = idx

    # Hash includes dependency hashes -> editing a chunk invalidates dependents.
    # Cache key must change whenever the compiler itself changes, even
    # within the same VERSION (e.g. a hotfix replaced by --update):
    # hash the compiler file bytes + version + target + checked flag.
    try:
        compiler_hash = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:16]
    except Exception:
        compiler_hash = 'unknown'
    cache_seed = f"{VERSION}|{compiler_hash}|{'windows' if target_windows else 'linux'}|{'checked' if CHECKED else 'normal'}"
    hashes = []
    for idx, chunk in enumerate(chunks):
        h = hashlib.sha256((cache_seed + '\n' + chunk).encode())
        for d in sorted(deps[idx]):
            h.update(hashes[d].encode())
        hashes.append(h.hexdigest()[:16])

    # Variable types flow through chunks in order (for codegen of recompiled ones).
    var_types = {}
    objects = []
    compiled, cached = [], []
    all_vars = set()
    for idx, chunk in enumerate(chunks):
        obj = CACHE / f'chunk_{idx}_{hashes[idx]}{"_win" if target_windows else ""}.o'
        objects.append(obj)
        defs, _ = chunk_defs_uses(chunk)
        all_vars |= defs
        if obj.exists():
            cached.append(idx)
            # Still need types for later chunks: infer cheaply from let lines.
            for m in re.finditer(r'\b(?:let|const)\s+([A-Za-z_]\w*)\s*=\s*([^;}]*)', chunk):
                _ctor = re.match(r'\s*([A-Za-z_]\w*)\s*\(', m.group(2))
                var_types[m.group(1)] = ('fn:' + LAMBDA_RETURNS.get(int(_ctor.group(1).rsplit('_',1)[1]), 'int') if _ctor and _ctor.group(1).startswith('__make_closure_')
                    else FN_RETURNS[_ctor.group(1)] if _ctor and _ctor.group(1) in FN_RETURNS and _ctor.group(1) not in STRUCTS
                    else f'struct:{_ctor.group(1)}' if _ctor and _ctor.group(1) in STRUCTS
                    else 'str' if '"' in m.group(2) else 'float' if re.search(r'\d+\.\d+', m.group(2))
                    else 'vec_str' if 'str_vec()' in m.group(2) else 'vec_float' if 'float_vec()' in m.group(2) else 'vec' if 'vec()' in m.group(2) or m.group(2).strip().startswith('[') else 'int')
            for m in re.finditer(r'\binput\s+([A-Za-z_]\w*)', chunk):
                var_types[m.group(1)] = 'int'
            continue
        try:
            asm, declared = gen_chunk(chunk, idx, var_types, CHUNK_LINES[idx] if idx < len(CHUNK_LINES) else 1)
        except CompileError as e:
            if '(line ' not in str(e) and idx < len(CHUNK_LINES):
                raise CompileError(f'{e} (line {CHUNK_LINES[idx]})')
            raise
        var_types.update(declared)
        asm_path = CACHE / f'chunk_{idx}_{hashes[idx]}.s'
        asm_path.write_text('\n'.join(l for l in asm.splitlines() if 'GNU-stack' not in l) + '\n' if target_windows else asm, encoding='utf-8')
        subprocess.run([cc, '-c', str(asm_path), '-o', str(obj)], check=True)
        compiled.append(idx)

    # Runtime + main + globals (always regenerated, tiny).
    main_asm = ['.section .note.GNU-stack,"",@progbits', '.intel_syntax noprefix', '.text', '.globl main', 'main:',
                '    push rbp', '    mov rbp, rsp']
    for idx, chunk in enumerate(chunks):
        if not chunk.lstrip().startswith(('fn ', 'struct ')):
            main_asm.append(f'    call chunk_{idx}')
    main_asm += ['    xor eax, eax', '    pop rbp', '    ret', '.section .bss']
    fn_names = set(re.findall(r'\bfn\s+([A-Za-z_]\w*)\s*\(', source))
    all_vars.add('__depth')
    for var in sorted(all_vars - fn_names - set(STRUCTS)):
        main_asm.append(f'.globl var_{var}')
        main_asm.append(f'var_{var}: .skip 8')
    if target_windows:
        main_asm = [l for l in main_asm if 'GNU-stack' not in l]
    (CACHE / 'main.s').write_text('\n'.join(main_asm) + '\n', encoding='utf-8')
    subprocess.run([cc, '-c', str(CACHE / 'main.s'), '-o', str(CACHE / 'main.o')], check=True)
    if target_windows:
        (CACHE / 'thunks.s').write_text(WINDOWS_THUNKS, encoding='utf-8')
        (CACHE / 'windows_runtime.c').write_text(WINDOWS_RUNTIME_C, encoding='utf-8')
        subprocess.run([cc, '-c', str(CACHE / 'thunks.s'), '-o', str(CACHE / 'runtime.o')], check=True)
        subprocess.run([cc, '-O2', '-c', str(CACHE / 'windows_runtime.c'), '-o', str(CACHE / 'runtime_extra.o')], check=True)
        if out_path.suffix != '.exe':
            out_path = out_path.with_suffix('.exe')
    else:
        (CACHE / 'runtime.s').write_text(RUNTIME_ASM, encoding='utf-8')
        subprocess.run([cc, '-c', str(CACHE / 'runtime.s'), '-o', str(CACHE / 'runtime.o')], check=True)
        (CACHE / 'runtime_extra.c').write_text(RUNTIME_C, encoding='utf-8')
        subprocess.run([cc, '-O2', '-c', str(CACHE / 'runtime_extra.c'), '-o', str(CACHE / 'runtime_extra.o')], check=True)
    subprocess.run([cc, '-O2', '-s', str(CACHE / 'main.o'), str(CACHE / 'runtime.o'), str(CACHE / 'runtime_extra.o')]
                   + [str(o) for o in objects] + ['-o', str(out_path)] + (['-static', '-lm', '-pthread'] if target_windows else ['-lm', '-pthread']), check=True)

    # Prune stale cached chunks from older compiler builds.
    keep = {o.name for o in objects}
    for stale in CACHE.glob('chunk_*.o'):
        if stale.name not in keep:
            try: stale.unlink()
            except Exception: pass
    print(f'Sam++: {len(chunks)} chunks | compiled: {compiled or "none"} | cached: {cached or "none"}')
    print(f'binary: {out_path}')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except CompileError as e:
        print(f'Compile error: {e}', file=sys.stderr)
        sys.exit(1)
