// The program entry point for Mach-O programs that start through LC_UNIXTHREAD (OS X 10.6 and 10.7, which do not read
// LC_MAIN): dyld jumps here with the stack the kernel made, argc at (%rsp), then argv[], NULL, envp[], NULL, apple[], NULL.
// Calls main(argc, argv, envp, apple) and exit() with its result. Written for this project; it does what Apple's
// crt1.10.6.o does (the Csu project), without its code.
// It also defines the globals a main program has on OS X (NXArgc, NXArgv, environ, __progname) and the ProgramVars
// record (__DATA,__program_vars: the mach header, &NXArgc, &NXArgv, &environ, &__progname) through which libSystem's
// initializer, run by dyld before start, fills them in.
	.text
	.globl	start
	.p2align 2
start:
	pushq	$0			// end of the frame chain for debuggers
	movq	%rsp, %rbp
	andq	$-16, %rsp		// the ABI's 16-byte stack alignment at calls
	movq	8(%rbp), %rdi		// argc
	leaq	16(%rbp), %rsi		// argv
	leal	1(%rdi), %edx
	leaq	(%rsi,%rdx,8), %rdx	// envp = argv + argc + 1
	movq	%rdx, %rcx
1:	cmpq	$0, (%rcx)		// apple = after the NULL that ends envp
	leaq	8(%rcx), %rcx
	jne	1b
	call	_main
	movl	%eax, %edi
	call	_exit
	hlt

	.section __DATA,__data
	.globl	_NXArgv, _environ, ___progname, _NXArgc
	.p2align 3
_NXArgv:	.quad	0
_environ:	.quad	0
___progname:	.quad	0
_NXArgc:	.long	0

	.section __DATA,__program_vars
	.p2align 3
_program_vars:
	.quad	___dso_handle, _NXArgc, _NXArgv, _environ, ___progname
	.no_dead_strip _program_vars

	.subsections_via_symbols
