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

CACHE = Path('.sampp-cache')
STRUCTS = {}  # name -> [field, ...]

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
    mov al, [rbx + rcx]
    test al, al
    jz .Lsc_b_start
    mov [r13 + rcx], al
    inc rcx
    jmp .Lsc_a
.Lsc_b_start:
    xor edx, edx
.Lsc_b:
    mov al, [r12 + rdx]
    mov [r13 + rcx], al
    test al, al
    jz .Lsc_done
    inc rcx
    inc rdx
    jmp .Lsc_b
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
panic_write:
    mov rax, 1
    mov rdi, 2
    syscall
    mov rax, 60
    mov rdi, 1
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
.text

# print_float_nl(rdi = double bits)
print_float_nl:
    push rbp
    mov rbp, rsp
    push rbx
    push r12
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
    mov rdx, 65535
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
.section .bss
rand_state: .skip 8
file_buf: .skip 65536

heap_ptr: .skip 8

concat_buf: .skip 8192
.section .note.GNU-stack,"",@progbits
'''


RUNTIME_C = '#include <stdio.h>\n#include <stdlib.h>\n#include <string.h>\n#include <ctype.h>\nlong long vec_push(long long,long long);\nlong long append_file_c(const char*p,const char*t){FILE*f=fopen(p,"a");if(!f)return 1;fputs(t,f);fclose(f);return 0;}\nstatic char inbuf[4096]; const char*input_str_c(void){if(!fgets(inbuf,sizeof inbuf,stdin))inbuf[0]=0;inbuf[strcspn(inbuf,"\\n")]=0;return inbuf;}\nlong long str_eq_c(const char*a,const char*b){return strcmp(a,b)==0;}\nlong long char_at_c(const char*s,long long i){return (unsigned char)s[i];}\nstatic char subbuf[4096]; const char*substr_c(const char*s,long long a,long long n){snprintf(subbuf,sizeof subbuf,"%.*s",(int)n,s+a);return subbuf;}\nstatic char casebuf[4096]; const char*to_upper_c(const char*s){int i;for(i=0;s[i]&&i<4095;i++)casebuf[i]=toupper((unsigned char)s[i]);casebuf[i]=0;return casebuf;}\nconst char*to_lower_c(const char*s){int i;for(i=0;s[i]&&i<4095;i++)casebuf[i]=tolower((unsigned char)s[i]);casebuf[i]=0;return casebuf;}\nstatic char numbuf[32]; const char*to_str_c(long long n){snprintf(numbuf,sizeof numbuf,"%lld",n);return numbuf;}\nlong long to_int_c(const char*s){return atoll(s);}\nstatic int cmp_ll(const void*a,const void*b){long long x=*(long long*)a,y=*(long long*)b;return (x>y)-(x<y);}\nlong long vec_sort_c(long long v){long long*d=(long long*)v;qsort(d+2,d[0],8,cmp_ll);return v;}\nlong long vec_reverse_c(long long v){long long*d=(long long*)v;for(long long i=0,j=d[0]-1;i<j;i++,j--){long long t=d[2+i];d[2+i]=d[2+j];d[2+j]=t;}return v;}\nlong long math_gcd_c(long long a,long long b){while(b){long long t=a%b;a=b;b=t;}return a;}\nlong long math_min_c(long long a,long long b){return a<b?a:b;}\nlong long math_max_c(long long a,long long b){return a>b?a:b;}\nlong long is_prime_c(long long n){if(n<2)return 0;for(long long i=2;i*i<=n;i++)if(n%i==0)return 0;return 1;}\nlong long vec_new(void); long long map_new_c(void){return vec_new();}\nlong long map_set_c(long long m,const char*k,long long val){long long*d=(long long*)m;for(long long i=0;i<d[0];i+=2)if(strcmp((char*)d[2+i],k)==0){d[3+i]=val;return m;}m=vec_push(m,(long long)k);return vec_push(m,val);}\nlong long map_get_c(long long m,const char*k){long long*d=(long long*)m;for(long long i=0;i<d[0];i+=2)if(strcmp((char*)d[2+i],k)==0)return d[3+i];return 0;}\nlong long map_has_c(long long m,const char*k){long long*d=(long long*)m;for(long long i=0;i<d[0];i+=2)if(strcmp((char*)d[2+i],k)==0)return 1;return 0;}\n\n#include <math.h>\ntypedef struct{ long long len,cap,data[]; } DVec;\nlong long vec_new(void); long long vec_push(long long,long long);\nstatic DVec*dv(long long v){ return (DVec*)v; }\nlong long vec_sum_c(long long v){ long long s=0; for(long long i=0;i<dv(v)->len;i++)s+=dv(v)->data[i]; return s; }\ndouble vec_mean_c(long long v){ return dv(v)->len? (double)vec_sum_c(v)/dv(v)->len:0; }\ndouble vec_var_c(long long v){ double m=vec_mean_c(v),s=0; for(long long i=0;i<dv(v)->len;i++){ double d=dv(v)->data[i]-m; s+=d*d; } return dv(v)->len? s/dv(v)->len:0; }\ndouble vec_std_c(long long v){ return sqrt(vec_var_c(v)); }\nlong long vec_min_c(long long v){ long long m=dv(v)->data[0]; for(long long i=1;i<dv(v)->len;i++) if(dv(v)->data[i]<m)m=dv(v)->data[i]; return m; }\nlong long vec_max_c(long long v){ long long m=dv(v)->data[0]; for(long long i=1;i<dv(v)->len;i++) if(dv(v)->data[i]>m)m=dv(v)->data[i]; return m; }\nlong long dot_c(long long a,long long b){ long long s=0,n=dv(a)->len<dv(b)->len?dv(a)->len:dv(b)->len; for(long long i=0;i<n;i++)s+=dv(a)->data[i]*dv(b)->data[i]; return s; }\nlong long linspace_c(long long a,long long b,long long n){ long long v=vec_new(); for(long long i=0;i<n;i++) v=vec_push(v, n>1? a+(b-a)*i/(n-1):a); return v; }\nlong long csv_column_c(const char*path,long long col){ FILE*f=fopen(path,"r"); long long v=vec_new(); if(!f)return v; char line[4096]; int first=1; while(fgets(line,sizeof line,f)){ if(first){first=0; continue;} char*p=line; for(long long i=0;i<col;i++){ p=strchr(p,\',\'); if(!p)break; p++; } if(p) v=vec_push(v,atoll(p)); } fclose(f); return v; }\nlong long plot_ascii_c(long long v){ long long mx=vec_max_c(v); for(long long i=0;i<dv(v)->len;i++){ printf("%4lld |",dv(v)->data[i]); int bars=mx? (int)(dv(v)->data[i]*40/mx):0; for(int j=0;j<bars;j++)putchar(\'#\'); putchar(\'\\n\'); } return 0; }\nlong long svg_plot_c(const char*path,long long v){ FILE*f=fopen(path,"w"); if(!f)return 1; long long mx=vec_max_c(v); fprintf(f,"<svg xmlns=\'http://www.w3.org/2000/svg\' width=\'640\' height=\'400\'><rect width=\'640\' height=\'400\' fill=\'#111\'/><polyline fill=\'none\' stroke=\'#4ade80\' stroke-width=\'3\' points=\'"); for(long long i=0;i<dv(v)->len;i++){ double x=dv(v)->len>1? 20+600.0*i/(dv(v)->len-1):320; double y=mx? 380-340.0*dv(v)->data[i]/mx:380; fprintf(f,"%.1f,%.1f ",x,y); } fprintf(f,"\'/></svg>"); fclose(f); return 0; }\n/* Linear regression y = slope*x + intercept, values x1000 as int */\nstatic double lr_slope, lr_intercept;\nlong long linreg_fit_c(long long xs,long long ys){ double mx=vec_mean_c(xs),my=vec_mean_c(ys),num=0,den=0; long long n=dv(xs)->len<dv(ys)->len?dv(xs)->len:dv(ys)->len; for(long long i=0;i<n;i++){ num+=(dv(xs)->data[i]-mx)*(dv(ys)->data[i]-my); den+=(dv(xs)->data[i]-mx)*(dv(xs)->data[i]-mx); } lr_slope=den?num/den:0; lr_intercept=my-lr_slope*mx; return 0; }\ndouble linreg_slope_c(void){ return lr_slope; }\ndouble linreg_intercept_c(void){ return lr_intercept; }\ndouble linreg_predict_c(long long x){ return lr_slope*x+lr_intercept; }\n/* K-means 1D, returns labels vec */\nlong long kmeans_c(long long v,long long k){ long long n=dv(v)->len; double*c=malloc(k*8); for(long long i=0;i<k;i++)c[i]=dv(v)->data[n*i/k]; long long labels=vec_new(); for(long long i=0;i<n;i++)labels=vec_push(labels,0); for(int it=0;it<100;it++){ double*sum=calloc(k,8); long long*cnt=calloc(k,8); for(long long i=0;i<n;i++){ long long best=0; double bd=1e300; for(long long j=0;j<k;j++){ double d=fabs(dv(v)->data[i]-c[j]); if(d<bd){bd=d;best=j;} } dv(labels)->data[i]=best; sum[best]+=dv(v)->data[i]; cnt[best]++; } for(long long j=0;j<k;j++) if(cnt[j])c[j]=sum[j]/cnt[j]; free(sum); free(cnt); } free(c); return labels; }\n/* Tiny MLP 2-8-1 trained on XOR-style data given as vecs, returns accuracy x100 */\nstatic double sig(double x){ return 1/(1+exp(-x)); }\nlong long mlp_xor_c(long long epochs){ double w1[2][8],b1[8],w2[8],b2=0; unsigned long long s=12345; for(int i=0;i<2;i++)for(int j=0;j<8;j++){ s=s*6364136223846793005ULL+1; w1[i][j]=((s>>33)%2000)/1000.0-1; } for(int j=0;j<8;j++){ b1[j]=0; s=s*6364136223846793005ULL+1; w2[j]=((s>>33)%2000)/1000.0-1; } double X[4][2]={{0,0},{0,1},{1,0},{1,1}},Y[4]={0,1,1,0}; for(long long e=0;e<epochs;e++)for(int n=0;n<4;n++){ double h[8]; for(int j=0;j<8;j++)h[j]=sig(X[n][0]*w1[0][j]+X[n][1]*w1[1][j]+b1[j]); double z=b2; for(int j=0;j<8;j++)z+=h[j]*w2[j]; double o=sig(z),d=(o-Y[n])*o*(1-o); for(int j=0;j<8;j++){ double dh=d*w2[j]*h[j]*(1-h[j]); w2[j]-=0.5*d*h[j]; w1[0][j]-=0.5*dh*X[n][0]; w1[1][j]-=0.5*dh*X[n][1]; b1[j]-=0.5*dh; } b2-=0.5*d; } int ok=0; for(int n=0;n<4;n++){ double h[8]; for(int j=0;j<8;j++)h[j]=sig(X[n][0]*w1[0][j]+X[n][1]*w1[1][j]+b1[j]); double z=b2; for(int j=0;j<8;j++)z+=h[j]*w2[j]; if((sig(z)>0.5)==(Y[n]>0.5))ok++; } return ok*25; }\n'


VERSION = '1.1.0'
UPDATE_REPO = 'samf12-cyber/Sampp'
WINDOWS_RUNTIME_C = '#include <stdio.h>\n#include <stdlib.h>\n#include <string.h>\n#include <ctype.h>\n#include <math.h>\n#include <time.h>\n#ifdef _WIN32\n#include <windows.h>\n#else\n#include <unistd.h>\n#endif\nstatic char *heap; static size_t heap_off;\nvoid *mem_alloc_c(long long n){ if(!heap) heap=malloc(1<<30); void*p=heap+heap_off; heap_off+=(n+15)&~15LL; return p; }\nlong long print_int_c(long long n){ printf("%lld",n); return 0; }\nlong long print_int_nl_c(long long n){ printf("%lld\\n",n); return 0; }\nlong long print_str_c(const char*s){ fputs(s,stdout); return 0; }\nlong long print_str_nl_c(const char*s){ puts(s); return 0; }\nlong long print_newline_c(void){ putchar(\'\\n\'); return 0; }\nlong long print_float_nl_c(double x){ printf("%g\\n",x); return 0; }\nlong long str_len_c(const char*s){ return strlen(s); }\nstatic char concat_buf[8192];\nconst char*str_concat_c(const char*a,const char*b){ snprintf(concat_buf,sizeof concat_buf,"%s%s",a,b); return concat_buf; }\nlong long read_int_c(void){ long long n=0; if(scanf("%lld",&n)!=1) return 0; int c; while((c=getchar())!=\'\\n\'&&c!=EOF); return n; }\nvoid panic_bounds_c(void){ fprintf(stderr,"Sam++ panic: index out of bounds\\n"); exit(1); }\nvoid panic_divzero_c(void){ fprintf(stderr,"Sam++ panic: division by zero\\n"); exit(1); }\ntypedef struct{ long long len,cap,data[]; } Vec;\nlong long vec_new_c(void){ Vec*v=mem_alloc_c(sizeof(Vec)+8*8); v->len=0; v->cap=8; return (long long)v; }\nlong long vec_push_c(long long vv,long long x){ Vec*v=(Vec*)vv; if(v->len>=v->cap){ Vec*n=mem_alloc_c(sizeof(Vec)+v->cap*16); n->len=v->len; n->cap=v->cap*2; memcpy(n->data,v->data,v->len*8); v=n; } v->data[v->len++]=x; return (long long)v; }\nlong long vec_get_c(long long vv,long long i){ Vec*v=(Vec*)vv; if(i<0||i>=v->len) panic_bounds_c(); return v->data[i]; }\nlong long vec_set_c(long long vv,long long i,long long x){ Vec*v=(Vec*)vv; if(i<0||i>=v->len) panic_bounds_c(); v->data[i]=x; return vv; }\nlong long vec_len_c(long long vv){ return ((Vec*)vv)->len; }\nlong long vec_pop_c(long long vv){ Vec*v=(Vec*)vv; if(!v->len) panic_bounds_c(); return v->data[--v->len]; }\ndouble math_sqrt_c(double x){ return sqrt(x); }\nlong long math_pow_c(long long a,long long b){ long long r=1; while(b-->0)r*=a; return r; }\nlong long math_abs_c(long long a){ return llabs(a); }\nstatic unsigned long long rs=88172645463325252ULL;\nlong long rand_int_c(long long n){ rs^=rs<<13; rs^=rs>>7; rs^=rs<<17; return n? (long long)(rs%(unsigned long long)n):0; }\nlong long now_ms_c(void){\n#ifdef _WIN32\n return GetTickCount64();\n#else\n struct timespec ts; clock_gettime(CLOCK_MONOTONIC,&ts); return ts.tv_sec*1000LL+ts.tv_nsec/1000000;\n#endif\n}\nlong long sleep_ms_c(long long ms){\n#ifdef _WIN32\n Sleep((DWORD)ms);\n#else\n usleep(ms*1000);\n#endif\n return 0; }\nlong long write_file_c(const char*p,const char*t){ FILE*f=fopen(p,"w"); if(!f)return 1; fputs(t,f); fclose(f); return 0; }\nstatic char file_buf[65536];\nconst char*read_file_c(const char*p){ FILE*f=fopen(p,"r"); if(!f){file_buf[0]=0;return file_buf;} size_t n=fread(file_buf,1,sizeof file_buf-1,f); file_buf[n]=0; fclose(f); return file_buf; }\nlong long append_file_c(const char*p,const char*t){ FILE*f=fopen(p,"a"); if(!f)return 1; fputs(t,f); fclose(f); return 0; }\nstatic char inbuf[4096]; const char*input_str_c(void){ if(!fgets(inbuf,sizeof inbuf,stdin))inbuf[0]=0; inbuf[strcspn(inbuf,"\\r\\n")]=0; return inbuf; }\nlong long str_eq_c(const char*a,const char*b){ return strcmp(a,b)==0; }\nlong long char_at_c(const char*s,long long i){ return (unsigned char)s[i]; }\nstatic char subbuf[4096]; const char*substr_c(const char*s,long long a,long long n){ snprintf(subbuf,sizeof subbuf,"%.*s",(int)n,s+a); return subbuf; }\nstatic char casebuf[4096];\nconst char*to_upper_c(const char*s){ int i; for(i=0;s[i]&&i<4095;i++)casebuf[i]=toupper((unsigned char)s[i]); casebuf[i]=0; return casebuf; }\nconst char*to_lower_c(const char*s){ int i; for(i=0;s[i]&&i<4095;i++)casebuf[i]=tolower((unsigned char)s[i]); casebuf[i]=0; return casebuf; }\nstatic char numbuf[32]; const char*to_str_c(long long n){ snprintf(numbuf,sizeof numbuf,"%lld",n); return numbuf; }\nlong long to_int_c(const char*s){ return atoll(s); }\nstatic int cmp_ll(const void*a,const void*b){ long long x=*(long long*)a,y=*(long long*)b; return (x>y)-(x<y); }\nlong long vec_sort_c(long long vv){ Vec*v=(Vec*)vv; qsort(v->data,v->len,8,cmp_ll); return vv; }\nlong long vec_reverse_c(long long vv){ Vec*v=(Vec*)vv; for(long long i=0,j=v->len-1;i<j;i++,j--){ long long t=v->data[i]; v->data[i]=v->data[j]; v->data[j]=t; } return vv; }\nlong long math_gcd_c(long long a,long long b){ while(b){ long long t=a%b; a=b; b=t; } return a; }\nlong long math_min_c(long long a,long long b){ return a<b?a:b; }\nlong long math_max_c(long long a,long long b){ return a>b?a:b; }\nlong long is_prime_c(long long n){ if(n<2)return 0; for(long long i=2;i*i<=n;i++) if(n%i==0)return 0; return 1; }\nlong long map_new_c(void){ return vec_new_c(); }\nlong long map_set_c(long long m,const char*k,long long val){ Vec*v=(Vec*)m; for(long long i=0;i<v->len;i+=2) if(strcmp((char*)v->data[i],k)==0){ v->data[i+1]=val; return m; } m=vec_push_c(m,(long long)k); return vec_push_c(m,val); }\nlong long map_get_c(long long m,const char*k){ Vec*v=(Vec*)m; for(long long i=0;i<v->len;i+=2) if(strcmp((char*)v->data[i],k)==0) return v->data[i+1]; return 0; }\nlong long map_has_c(long long m,const char*k){ Vec*v=(Vec*)m; for(long long i=0;i<v->len;i+=2) if(strcmp((char*)v->data[i],k)==0) return 1; return 0; }\n\n#include <math.h>\ntypedef struct{ long long len,cap,data[]; } DVec;\nlong long vec_new(void); long long vec_push_c(long long,long long);\nstatic DVec*dv(long long v){ return (DVec*)v; }\nlong long vec_sum_c(long long v){ long long s=0; for(long long i=0;i<dv(v)->len;i++)s+=dv(v)->data[i]; return s; }\ndouble vec_mean_c(long long v){ return dv(v)->len? (double)vec_sum_c(v)/dv(v)->len:0; }\ndouble vec_var_c(long long v){ double m=vec_mean_c(v),s=0; for(long long i=0;i<dv(v)->len;i++){ double d=dv(v)->data[i]-m; s+=d*d; } return dv(v)->len? s/dv(v)->len:0; }\ndouble vec_std_c(long long v){ return sqrt(vec_var_c(v)); }\nlong long vec_min_c(long long v){ long long m=dv(v)->data[0]; for(long long i=1;i<dv(v)->len;i++) if(dv(v)->data[i]<m)m=dv(v)->data[i]; return m; }\nlong long vec_max_c(long long v){ long long m=dv(v)->data[0]; for(long long i=1;i<dv(v)->len;i++) if(dv(v)->data[i]>m)m=dv(v)->data[i]; return m; }\nlong long dot_c(long long a,long long b){ long long s=0,n=dv(a)->len<dv(b)->len?dv(a)->len:dv(b)->len; for(long long i=0;i<n;i++)s+=dv(a)->data[i]*dv(b)->data[i]; return s; }\nlong long linspace_c(long long a,long long b,long long n){ long long v=vec_new_c(); for(long long i=0;i<n;i++) v=vec_push_c(v, n>1? a+(b-a)*i/(n-1):a); return v; }\nlong long csv_column_c(const char*path,long long col){ FILE*f=fopen(path,"r"); long long v=vec_new_c(); if(!f)return v; char line[4096]; int first=1; while(fgets(line,sizeof line,f)){ if(first){first=0; continue;} char*p=line; for(long long i=0;i<col;i++){ p=strchr(p,\',\'); if(!p)break; p++; } if(p) v=vec_push_c(v,atoll(p)); } fclose(f); return v; }\nlong long plot_ascii_c(long long v){ long long mx=vec_max_c(v); for(long long i=0;i<dv(v)->len;i++){ printf("%4lld |",dv(v)->data[i]); int bars=mx? (int)(dv(v)->data[i]*40/mx):0; for(int j=0;j<bars;j++)putchar(\'#\'); putchar(\'\\n\'); } return 0; }\nlong long svg_plot_c(const char*path,long long v){ FILE*f=fopen(path,"w"); if(!f)return 1; long long mx=vec_max_c(v); fprintf(f,"<svg xmlns=\'http://www.w3.org/2000/svg\' width=\'640\' height=\'400\'><rect width=\'640\' height=\'400\' fill=\'#111\'/><polyline fill=\'none\' stroke=\'#4ade80\' stroke-width=\'3\' points=\'"); for(long long i=0;i<dv(v)->len;i++){ double x=dv(v)->len>1? 20+600.0*i/(dv(v)->len-1):320; double y=mx? 380-340.0*dv(v)->data[i]/mx:380; fprintf(f,"%.1f,%.1f ",x,y); } fprintf(f,"\'/></svg>"); fclose(f); return 0; }\n/* Linear regression y = slope*x + intercept, values x1000 as int */\nstatic double lr_slope, lr_intercept;\nlong long linreg_fit_c(long long xs,long long ys){ double mx=vec_mean_c(xs),my=vec_mean_c(ys),num=0,den=0; long long n=dv(xs)->len<dv(ys)->len?dv(xs)->len:dv(ys)->len; for(long long i=0;i<n;i++){ num+=(dv(xs)->data[i]-mx)*(dv(ys)->data[i]-my); den+=(dv(xs)->data[i]-mx)*(dv(xs)->data[i]-mx); } lr_slope=den?num/den:0; lr_intercept=my-lr_slope*mx; return 0; }\ndouble linreg_slope_c(void){ return lr_slope; }\ndouble linreg_intercept_c(void){ return lr_intercept; }\ndouble linreg_predict_c(long long x){ return lr_slope*x+lr_intercept; }\n/* K-means 1D, returns labels vec */\nlong long kmeans_c(long long v,long long k){ long long n=dv(v)->len; double*c=malloc(k*8); for(long long i=0;i<k;i++)c[i]=dv(v)->data[n*i/k]; long long labels=vec_new_c(); for(long long i=0;i<n;i++)labels=vec_push_c(labels,0); for(int it=0;it<100;it++){ double*sum=calloc(k,8); long long*cnt=calloc(k,8); for(long long i=0;i<n;i++){ long long best=0; double bd=1e300; for(long long j=0;j<k;j++){ double d=fabs(dv(v)->data[i]-c[j]); if(d<bd){bd=d;best=j;} } dv(labels)->data[i]=best; sum[best]+=dv(v)->data[i]; cnt[best]++; } for(long long j=0;j<k;j++) if(cnt[j])c[j]=sum[j]/cnt[j]; free(sum); free(cnt); } free(c); return labels; }\n/* Tiny MLP 2-8-1 trained on XOR-style data given as vecs, returns accuracy x100 */\nstatic double sig(double x){ return 1/(1+exp(-x)); }\nlong long mlp_xor_c(long long epochs){ double w1[2][8],b1[8],w2[8],b2=0; unsigned long long s=12345; for(int i=0;i<2;i++)for(int j=0;j<8;j++){ s=s*6364136223846793005ULL+1; w1[i][j]=((s>>33)%2000)/1000.0-1; } for(int j=0;j<8;j++){ b1[j]=0; s=s*6364136223846793005ULL+1; w2[j]=((s>>33)%2000)/1000.0-1; } double X[4][2]={{0,0},{0,1},{1,0},{1,1}},Y[4]={0,1,1,0}; for(long long e=0;e<epochs;e++)for(int n=0;n<4;n++){ double h[8]; for(int j=0;j<8;j++)h[j]=sig(X[n][0]*w1[0][j]+X[n][1]*w1[1][j]+b1[j]); double z=b2; for(int j=0;j<8;j++)z+=h[j]*w2[j]; double o=sig(z),d=(o-Y[n])*o*(1-o); for(int j=0;j<8;j++){ double dh=d*w2[j]*h[j]*(1-h[j]); w2[j]-=0.5*d*h[j]; w1[0][j]-=0.5*dh*X[n][0]; w1[1][j]-=0.5*dh*X[n][1]; b1[j]-=0.5*dh; } b2-=0.5*d; } int ok=0; for(int n=0;n<4;n++){ double h[8]; for(int j=0;j<8;j++)h[j]=sig(X[n][0]*w1[0][j]+X[n][1]*w1[1][j]+b1[j]); double z=b2; for(int j=0;j<8;j++)z+=h[j]*w2[j]; if((sig(z)>0.5)==(Y[n]>0.5))ok++; } return ok*25; }\n'
WINDOWS_THUNKS = '.intel_syntax noprefix\n.text\n.globl mem_alloc\nmem_alloc:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call mem_alloc_c\n    leave\n    ret\n.globl print_int\nprint_int:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call print_int_c\n    leave\n    ret\n.globl print_int_nl\nprint_int_nl:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call print_int_nl_c\n    leave\n    ret\n.globl print_str\nprint_str:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call print_str_c\n    leave\n    ret\n.globl print_str_nl\nprint_str_nl:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call print_str_nl_c\n    leave\n    ret\n.globl print_newline\nprint_newline:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call print_newline_c\n    leave\n    ret\n.globl print_float_nl\nprint_float_nl:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call print_float_nl_c\n    leave\n    ret\n.globl str_len\nstr_len:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call str_len_c\n    leave\n    ret\n.globl str_concat\nstr_concat:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call str_concat_c\n    leave\n    ret\n.globl read_int\nread_int:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call read_int_c\n    leave\n    ret\n.globl panic_bounds\npanic_bounds:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call panic_bounds_c\n    leave\n    ret\n.globl panic_divzero\npanic_divzero:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call panic_divzero_c\n    leave\n    ret\n.globl vec_new\nvec_new:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call vec_new_c\n    leave\n    ret\n.globl vec_push\nvec_push:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call vec_push_c\n    leave\n    ret\n.globl vec_get\nvec_get:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call vec_get_c\n    leave\n    ret\n.globl vec_set\nvec_set:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call vec_set_c\n    leave\n    ret\n.globl vec_len\nvec_len:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call vec_len_c\n    leave\n    ret\n.globl vec_pop\nvec_pop:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call vec_pop_c\n    leave\n    ret\n.globl math_sqrt\nmath_sqrt:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call math_sqrt_c\n    leave\n    ret\n.globl math_pow\nmath_pow:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call math_pow_c\n    leave\n    ret\n.globl math_abs\nmath_abs:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call math_abs_c\n    leave\n    ret\n.globl rand_int\nrand_int:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call rand_int_c\n    leave\n    ret\n.globl now_ms\nnow_ms:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call now_ms_c\n    leave\n    ret\n.globl sleep_ms\nsleep_ms:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call sleep_ms_c\n    leave\n    ret\n.globl write_file\nwrite_file:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call write_file_c\n    leave\n    ret\n.globl read_file\nread_file:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call read_file_c\n    leave\n    ret\n.globl append_file\nappend_file:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call append_file_c\n    leave\n    ret\n.globl input_str\ninput_str:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call input_str_c\n    leave\n    ret\n.globl str_eq\nstr_eq:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call str_eq_c\n    leave\n    ret\n.globl char_at\nchar_at:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call char_at_c\n    leave\n    ret\n.globl substr\nsubstr:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call substr_c\n    leave\n    ret\n.globl to_upper\nto_upper:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call to_upper_c\n    leave\n    ret\n.globl to_lower\nto_lower:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call to_lower_c\n    leave\n    ret\n.globl to_str\nto_str:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call to_str_c\n    leave\n    ret\n.globl to_int\nto_int:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call to_int_c\n    leave\n    ret\n.globl vec_sort\nvec_sort:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call vec_sort_c\n    leave\n    ret\n.globl vec_reverse\nvec_reverse:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call vec_reverse_c\n    leave\n    ret\n.globl math_gcd\nmath_gcd:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call math_gcd_c\n    leave\n    ret\n.globl math_min\nmath_min:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call math_min_c\n    leave\n    ret\n.globl math_max\nmath_max:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call math_max_c\n    leave\n    ret\n.globl is_prime\nis_prime:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call is_prime_c\n    leave\n    ret\n.globl map_new\nmap_new:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call map_new_c\n    leave\n    ret\n.globl map_set\nmap_set:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call map_set_c\n    leave\n    ret\n.globl map_get\nmap_get:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call map_get_c\n    leave\n    ret\n.globl map_has\nmap_has:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call map_has_c\n    leave\n    ret\n.globl vec_sum\nvec_sum:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call vec_sum_c\n    leave\n    ret\n.globl vec_mean\nvec_mean:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call vec_mean_c\n    leave\n    ret\n.globl vec_var\nvec_var:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call vec_var_c\n    leave\n    ret\n.globl vec_std\nvec_std:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call vec_std_c\n    leave\n    ret\n.globl vec_min\nvec_min:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call vec_min_c\n    leave\n    ret\n.globl vec_max\nvec_max:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call vec_max_c\n    leave\n    ret\n.globl dot\ndot:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call dot_c\n    leave\n    ret\n.globl linspace\nlinspace:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call linspace_c\n    leave\n    ret\n.globl csv_column\ncsv_column:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call csv_column_c\n    leave\n    ret\n.globl plot_ascii\nplot_ascii:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call plot_ascii_c\n    leave\n    ret\n.globl svg_plot\nsvg_plot:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call svg_plot_c\n    leave\n    ret\n.globl linreg_fit\nlinreg_fit:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call linreg_fit_c\n    leave\n    ret\n.globl linreg_slope\nlinreg_slope:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call linreg_slope_c\n    leave\n    ret\n.globl linreg_intercept\nlinreg_intercept:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call linreg_intercept_c\n    leave\n    ret\n.globl linreg_predict\nlinreg_predict:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call linreg_predict_c\n    leave\n    ret\n.globl kmeans\nkmeans:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call kmeans_c\n    leave\n    ret\n.globl mlp_xor\nmlp_xor:\n    push rbp\n    mov rbp, rsp\n    and rsp, -16\n    sub rsp, 32\n    mov r9, rcx\n    mov r8, rdx\n    mov rdx, rsi\n    mov rcx, rdi\n    call mlp_xor_c\n    leave\n    ret\n'


class CompileError(Exception):
    pass


TOKEN_RE = re.compile(r'''
    (?P<STRING>"[^"]*")
  | (?P<NUMBER>\d+\.\d+|\d+)
  | (?P<NAME>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<OP>&&|\|\||==|!=|>=|<=|[+\-*/%<>()\,\[\]!?:\.])
  | (?P<SKIP>[ \t]+)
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
            return [f'    {ins} {self.regs[name]}']
        return [f'    {ins} {self.regs[name]}, {operand}']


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


    def simple_operand(self):
        """If next tokens are a single number/variable, return its asm operand."""
        kind, val = self.peek()
        nxt = self.tokens[self.i + 1][1] if self.i + 1 < len(self.tokens) else ''
        if nxt not in ('+', '-', '*', '/', '%', '==', '!=', '>', '<', '>=', '<=', ')', ''):
            return None
        if kind == 'NUMBER':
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
                    'len': ('vec_len', 'int', 1), 'pop': ('vec_pop', 'int', 1), 'sqrt': ('math_sqrt', 'float', 1), 'pow': ('math_pow', 'int', 2), 'abs': ('math_abs', 'int', 1), 'random': ('rand_int', 'int', 1), 'now': ('now_ms', 'int', 0), 'sleep': ('sleep_ms', 'int', 1), 'slen': ('str_len', 'int', 1), 'write_file': ('write_file', 'int', 2), 'read_file': ('read_file', 'str', 1), 'append_file': ('append_file', 'int', 2), 'str_eq': ('str_eq', 'int', 2), 'char_at': ('char_at', 'int', 2), 'substr': ('substr', 'str', 3), 'upper': ('to_upper', 'str', 1), 'lower': ('to_lower', 'str', 1), 'to_str': ('to_str', 'str', 1), 'to_int': ('to_int', 'int', 1), 'sort': ('vec_sort', 'vec', 1), 'reverse': ('vec_reverse', 'vec', 1), 'gcd': ('math_gcd', 'int', 2), 'min': ('math_min', 'int', 2), 'max': ('math_max', 'int', 2), 'is_prime': ('is_prime', 'int', 1), 'map': ('map_new', 'vec', 0), 'map_set': ('map_set', 'vec', 3), 'map_get': ('map_get', 'int', 2), 'map_has': ('map_has', 'int', 2), 'vec_sum': ('vec_sum', 'int', 1), 'vec_mean': ('vec_mean', 'float', 1), 'vec_var': ('vec_var', 'float', 1), 'vec_std': ('vec_std', 'float', 1), 'vec_min': ('vec_min', 'int', 1), 'vec_max': ('vec_max', 'int', 1), 'dot': ('dot', 'int', 2), 'linspace': ('linspace', 'vec', 3), 'csv_column': ('csv_column', 'vec', 2), 'plot_ascii': ('plot_ascii', 'int', 1), 'svg_plot': ('svg_plot', 'int', 2), 'linreg_fit': ('linreg_fit', 'int', 2), 'linreg_slope': ('linreg_slope', 'float', 0), 'linreg_intercept': ('linreg_intercept', 'float', 0), 'linreg_predict': ('linreg_predict', 'float', 1), 'kmeans': ('kmeans', 'vec', 2), 'mlp_xor': ('mlp_xor', 'int', 1)}
        if name in builtins and len(args) != builtins[name][2]:
            raise CompileError(f'{name} needs {builtins[name][2]} arguments, got {len(args)}')
        code = []
        for acode, _ in args:
            code += acode + ['    push rax']
        arg_regs = ['rdi', 'rsi', 'rdx', 'rcx', 'r8', 'r9']
        for i in reversed(range(len(args))):
            code.append(f'    pop {arg_regs[i]}')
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
        code.append(f'    call fn_{name}')
        return code, 'int'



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
            simple = self.simple_operand() if typ == 'int' else None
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
            if typ == 'vec':
                raise CompileError('cannot do arithmetic on a vector')
            simple = self.simple_operand() if typ == 'int' else None
            if simple and simple[1] == 'int':
                ins = 'add' if op == '+' else 'sub'
                code += [f'    {ins} rax, {simple[0]}']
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
                typ = 'int'
        return code, typ

    def multiplicative(self):
        code, typ = self.unary()
        while self.peek()[1] in ('*', '/', '%'):
            op = self.next()[1]
            simple = self.simple_operand() if typ == 'int' else None
            if simple and op == '*':
                if simple[0].isdigit() and int(simple[0]) > 0 and (int(simple[0]) & (int(simple[0]) - 1)) == 0:
                    code += [f'    shl rax, {int(simple[0]).bit_length() - 1}']
                else:
                    code += [f'    imul rax, {simple[0]}']
                typ = 'int'
                continue
            if simple and op in ('/', '%'):
                if simple[0] == '0':
                    raise CompileError('division by zero')
                code += [f'    mov rcx, {simple[0]}', '    test rcx, rcx',
                         '    je panic_divzero', '    cqo', '    idiv rcx']
                if op == '%':
                    code.append('    mov rax, rdx')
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
            elif op == '/':
                code += ['    push rax'] + rcode + [
                    '    mov rcx, rax', '    pop rax', '    test rcx, rcx',
                    '    je panic_divzero', '    cqo', '    idiv rcx']
            else:
                code += ['    push rax'] + rcode + [
                    '    mov rcx, rax', '    pop rax', '    test rcx, rcx',
                    '    je panic_divzero', '    cqo', '    idiv rcx',
                    '    mov rax, rdx']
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
            return code + ['    neg rax'], typ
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
            return code, typ
        raise CompileError(f'unexpected {val!r}')


def strip_comments(source):
    return re.sub(r'(#|//)[^\n]*', '', source)


def split_chunks(source):
    """Split into top-level statements. A chunk ends at a top-level ';'
    or at the closing '}' of a top-level block."""
    source = strip_comments(source)
    chunks, current, depth, in_str = [], [], 0, False
    header_semis = 0
    pos = 0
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
                        chunks.append(''.join(current).strip())
                        current = []
                        header_semis = 0
            elif ch == ';' and depth == 0:
                # loopwhile header has two ';' before its '{'
                if ''.join(current).strip().startswith('loopwhile') and header_semis < 2:
                    header_semis += 1
                else:
                    chunks.append(''.join(current).strip())
                    current = []
                    header_semis = 0
    tail = ''.join(current).strip()
    if tail:
        raise CompileError(f'missing ; or }} after: {tail!r}')
    return [c for c in chunks if c]


def chunk_defs_uses(chunk):
    defs = set(re.findall(r'\b(?:let|const)\s+([A-Za-z_]\w*)\s*=', chunk))
    defs |= set(re.findall(r'\bforeach\s+([A-Za-z_]\w*)\s+in\b', chunk))
    defs |= set(re.findall(r'\bloopwhile\s+([A-Za-z_]\w*)\s*=', chunk))
    defs |= set(re.findall(r'\bfn\s+([A-Za-z_]\w*)\s*\(', chunk))
    defs |= set(re.findall(r'\binput(?:_str)?\s+([A-Za-z_]\w*)', chunk))
    uses = {n for n in re.findall(r'[A-Za-z_]\w*', chunk)
            if n not in ('let', 'print', 'if', 'else', 'loopwhile', 'while', 'fn', 'return', 'input', 'vec', 'push', 'get', 'set', 'len', 'pop', 'sqrt', 'pow', 'abs', 'random', 'now', 'sleep', 'slen', 'write_file', 'read_file', 'foreach', 'in', 'break', 'continue', 'const', 'end', 'exit', 'end', 'exit', 'true', 'false')}
    return defs, uses - defs


class StmtParser:
    """Parse statements: let/print/if/repeat/assignment, ; and { } style."""

    def __init__(self, text):
        self.text = text
        self.i = 0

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
            stmts.append(self.parse_stmt())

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
            return ('let', name.strip(), expr.strip())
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
            m = re.match(r'([A-Za-z_]\w*)\s*\(([^)]*)\)', header.strip())
            if not m:
                raise CompileError(f'bad fn header {header!r}')
            params = [x.strip() for x in m.group(2).split(',') if x.strip()]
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
        if re.match(r'^[A-Za-z_]\w*\s*\(', text):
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


def gen_chunk(chunk, index, var_types):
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

    def gen_stmts(stmts):
        for stmt in stmts:
            kind = stmt[0]
            if kind == 'let':
                _, name, expr = stmt
                code, typ = cg.gen_expr(expr)
                cg.var_types[name] = typ
                declared_here[name] = typ
                body.extend(code)
                body.extend(store_var(name))
            elif kind == 'assign':
                _, name, expr = stmt
                if name not in cg.var_types:
                    raise CompileError(f'unknown variable {name} (use let first)')
                self_op = cg.try_self_op(name, expr)
                if self_op:
                    body.extend(self_op)
                    continue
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
                    continue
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
                if typ == 'vec':
                    raise CompileError('cannot print a vector directly; use get(v, i)')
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
                body.append('    mov rax, 60')
                body.append('    xor edi, edi')
                body.append('    syscall')
            elif kind in ('break', 'continue'):
                if not loop_stack:
                    raise CompileError(f'{kind} outside a loop')
                target = loop_stack[-1][1] if kind == 'break' else loop_stack[-1][0]
                body.append(f'    jmp {target}')
            elif kind == 'foreach':
                _, var, vec_expr, block = stmt
                code, _ = cg.gen_expr(vec_expr)
                idx_var = f'_fe{cg.label_id}'
                cg.var_types[var] = 'int'
                declared_here[var] = 'int'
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
                code, _ = cg.gen_expr(stmt[1])
                body.extend(code)
                body.append(f'    jmp {return_label}')
            elif kind == 'input':
                name = stmt[1]
                cg.var_types[name] = 'int'
                declared_here[name] = 'int'
                body.append('    call read_int')
                body.extend(store_var(name))
            elif kind == 'loopwhile':
                _, init, cond, step, block = stmt
                # init: "i = 0" (declares i if new)
                iname, _, iexpr = init.partition('=')
                iname = iname.strip()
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
                    continue
                code, typ = cg.gen_expr(sexpr.strip())
                cg.var_types[sname.strip()] = typ
                body.extend(code)
                body.extend(store_var(sname.strip()))
                body.append(f'    jmp {loop}')
                body.append(f'{end}:')

    stmts = StmtParser(chunk).parse_block()
    is_fn = len(stmts) == 1 and stmts[0][0] == 'fn'
    if is_fn:
        _, fname, params, fbody = stmts[0]
        for param in params:
            cg.var_types[param] = 'int'
        gen_stmts(fbody)
        label = f'fn_{fname}'
    else:
        gen_stmts(stmts)
        label = f'chunk_{index}'
    asm = ['.section .note.GNU-stack,"",@progbits', '.intel_syntax noprefix',
           '.text', f'.globl {label}', f'{label}:',
           '    push rbp', '    mov rbp, rsp']
    for reg in regs.values():
        asm.append(f'    push {reg}')
    if is_fn:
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
    """Check GitHub Releases of the private repo and install a newer Sam++."""
    import json, os, shutil, tempfile, urllib.request, zipfile
    token = os.environ.get('SAMPP_GITHUB_TOKEN', '')
    headers = {'User-Agent': 'SamPlusPlus', 'Accept': 'application/vnd.github+json'}
    if token:
        headers['Authorization'] = f'Bearer {token}'
    url = f'https://api.github.com/repos/{UPDATE_REPO}/releases/latest'
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=20) as r:
            rel = json.load(r)
    except Exception as e:
        print(f'Update check failed: {e}')
        print('Private repo: set SAMPP_GITHUB_TOKEN or use the Sam++ app update button.')
        return 1
    tag = rel.get('tag_name', '').lstrip('v')
    print(f'Installed: {VERSION} | Latest: {tag}')
    if tag <= VERSION:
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


def main():
    args = sys.argv[1:]
    if args and args[0] in ('--version', '-v'):
        print(f'Sam++ {VERSION}')
        return 0
    if args and args[0] == '--update':
        return self_update()
    if not args:
        print('usage: python sampp.py program.spp [-o program]')
        return 1
    src_path = Path(args[0])
    out_path = Path(args[args.index('-o') + 1]) if '-o' in args else src_path.with_suffix('')
    source = src_path.read_text(encoding='utf-8')
    for m in re.finditer(r'\bstruct\s+([A-Za-z_]\w*)\s*\{([^}]*)\}', source):
        STRUCTS[m.group(1)] = [f.strip().rstrip(';') for f in m.group(2).split(';') if f.strip()]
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
    hashes = []
    for idx, chunk in enumerate(chunks):
        h = hashlib.sha256(chunk.encode())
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
                var_types[m.group(1)] = 'str' if '"' in m.group(2) else 'float' if re.search(r'\d+\.\d+', m.group(2)) else 'vec' if 'vec()' in m.group(2) or m.group(2).strip().startswith('[') else 'int'
            for m in re.finditer(r'\binput\s+([A-Za-z_]\w*)', chunk):
                var_types[m.group(1)] = 'int'
            continue
        asm, declared = gen_chunk(chunk, idx, var_types)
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
                   + [str(o) for o in objects] + ['-o', str(out_path)] + ['-lm'], check=True)

    print(f'Sam++: {len(chunks)} chunks | compiled: {compiled or "none"} | cached: {cached or "none"}')
    print(f'binary: {out_path}')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except CompileError as e:
        print(f'Compile error: {e}', file=sys.stderr)
        sys.exit(1)
