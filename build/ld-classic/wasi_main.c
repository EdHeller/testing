/* main for the WebAssembly (WASI) build of the classic ld and cctools' as: their main(argc, argv, envp) is renamed
 * wasi_port_main (wasi_port.h), as WASI's start code calls main(argc, argv) or main(void). Built with -DWASI_PORT_C. */
extern char **environ;
int wasi_port_main(int argc, char **argv, char **envp);
int main(int argc, char **argv) { return wasi_port_main(argc, argv, environ); }
