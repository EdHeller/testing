	.text
	.macro fn name
	.globl \name
	.type \name,@function
\name:
	ret
	.endm
	fn dlopen
	fn dlsym
	fn dlclose
	fn dlerror
	fn fprintf
	fn strtol
	fn __libc_start_main
	.data
	.globl stderr
	.type stderr,@object
	.size stderr,8
stderr:
	.quad 0
