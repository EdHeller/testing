import sys
# the two command lines, written once; the .cmd is generated from them and the test below runs the same strings
CC_COMMON = "-cc1 -triple wasm32-unknown-wasip1 -emit-obj -D_WASI_EMULATED_MMAN -D_WASI_EMULATED_SIGNAL -D_WASI_EMULATED_PROCESS_CLOCKS -D_WASI_EMULATED_GETPID -I / -I /work -disable-free -isysroot /"
CC_C   = "-std=gnu23 -internal-isystem /lib/clang/23/include -internal-isystem /include/wasm32-wasip1 -internal-isystem /include"
CC_CPP = "-std=gnu++23 -D_LIBCPP_HARDENING_MODE=_LIBCPP_HARDENING_MODE_FAST -internal-isystem /include/wasm32-wasip1/noeh/c++/v1 -internal-isystem /lib/clang/23/include -internal-isystem /include/wasm32-wasip1 -internal-isystem /include"
LD_COMMON = "-m wasm32 --export-dynamic -z stack-size=1048576 -L/lib/wasm32-wasip1/noeh -L/lib/wasm32-wasip1 /lib/wasm32-wasip1/crt1-command.o"
LD_LIBS_C   = "-lwasi-emulated-mman -lwasi-emulated-signal -lwasi-emulated-process-clocks -lwasi-emulated-getpid -lc-printscan-long-double -lc /lib/clang/23/lib/wasm32-unknown-wasip1/libclang_rt.builtins.a"
LD_LIBS_CPP = "-lc++ -lc++abi " + LD_LIBS_C
if __name__ == "__main__":
    cmd = r'''@echo off
setlocal
rem wasmcc: compile C or C++ to a WASI .wasm program with the playground's clang and lld, run by wasmtime. No Node needed.
rem   wasmcc hello.c                 compile to hello.wasm        wasmcc hello.cpp --run   compile and run
rem   wasmcc run hello.wasm args     run a WASI program           (the source file must be in the current folder)
set "HERE=%~dp0"
set "WT=%HERE%wasmtime.exe"
set "SYS=%HERE%sysroot"
if "%~1"=="" goto usage
if /i "%~1"=="run" goto runonly
set "SRC=%~nx1"
set "BASE=%~n1"
set "EXT=%~x1"
if not exist "%SRC%" (echo wasmcc: cannot find %SRC% in the current folder & exit /b 1)
set "RUN="
set "OUT=%BASE%.wasm"
:opts
shift /1
if "%~1"=="" goto build
if /i "%~1"=="--run" goto optrun
if /i "%~1"=="-o" goto opto
goto opts
:optrun
set "RUN=1"
goto opts
:opto
shift /1
set "OUT=%~1"
goto opts
:build
if /i "%EXT%"==".c" (set "CCARGS=@@CC_C@@" & set "LIBS=@@LD_LIBS_C@@" & set "CL=c") else (set "CCARGS=@@CC_CPP@@" & set "LIBS=@@LD_LIBS_CPP@@" & set "CL=c++")
"%WT%" run --dir "%SYS%"::/ --dir .::/work "%HERE%clang.wasm" @@CC_COMMON@@ %CCARGS% -O2 -o /work/_wasmcc.o -x %CL% /work/%SRC%
if errorlevel 1 (del _wasmcc.o 2>nul & exit /b 1)
"%WT%" run --dir "%SYS%"::/ --dir .::/work "%HERE%wasm-ld.wasm" @@LD_COMMON@@ /work/_wasmcc.o %LIBS% -o /work/%OUT%
set "RC=%errorlevel%"
del _wasmcc.o 2>nul
if not "%RC%"=="0" exit /b %RC%
echo %OUT% built
if not defined RUN exit /b 0
"%WT%" run --dir .::/ "%OUT%"
exit /b %errorlevel%
:runonly
for /f "tokens=1,* delims= " %%a in ("%*") do set "REST=%%b"
"%WT%" run --dir .::/ %REST%
exit /b %errorlevel%
:usage
echo usage: wasmcc file.c ^| file.cpp [-o out.wasm] [--run]      or      wasmcc run program.wasm [args]
exit /b 2
'''
    for k in ("CC_C","CC_CPP","LD_COMMON","LD_LIBS_C","LD_LIBS_CPP","CC_COMMON"):
        cmd = cmd.replace("@@%s@@" % k, globals()[k])
    open("wasmcc.cmd","w",newline="").write(cmd.replace("\n","\r\n"))
