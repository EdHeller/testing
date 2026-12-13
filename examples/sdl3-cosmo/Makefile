# make [SDL=static|dynamic] [CC=compiler] [SDL_DIR=folder with include/ and lib/] [APP=name]
# make CC=cosmocc SDL_DIR=sdl3      one program for Linux, macOS, Windows and the BSDs
# The target comes from the compiler: CC="clang --target=x86_64-w64-windows-gnu", CC=cosmocc, ...
APP     ?= program
SDL_DIR ?= /usr/local
CC      ?= cc
CFLAGS  ?= -O2 -Wall
SRC     ?= $(wildcard src/*.c)

TRIPLE := $(shell $(CC) -dumpmachine 2>/dev/null)
ifneq (,$(findstring cosmo,$(TRIPLE)$(CC)))
  OS := cosmo
else ifneq (,$(findstring wasm,$(TRIPLE)))
  OS := wasi
else ifneq (,$(findstring mingw,$(TRIPLE))$(findstring windows,$(TRIPLE)))
  OS := windows
else ifneq (,$(findstring apple,$(TRIPLE))$(findstring darwin,$(TRIPLE)))
  OS := macos
else ifneq (,$(findstring musl,$(TRIPLE)))
  OS := musl
else ifneq (,$(findstring linux,$(TRIPLE)))
  OS := glibc
else
  $(error cannot tell the target from "$(CC) -dumpmachine": $(TRIPLE))
endif

ifeq ($(OS),wasi)
  SDL ?= static
endif
SDL ?= dynamic

ifeq ($(SDL),static)
  ifeq ($(OS),cosmo)
    $(error SDL=static is not possible for Cosmopolitan: the program loads SDL3 when it starts)
  endif
else ifeq ($(SDL),dynamic)
  ifeq ($(OS),wasi)
    $(error SDL=dynamic is not possible for WebAssembly: SDL3 is built into the program)
  endif
else
  $(error SDL must be static or dynamic, not "$(SDL)")
endif

CPPFLAGS += -Iinclude -I$(SDL_DIR)/include
LDFLAGS  += -L$(SDL_DIR)/lib
SYSLIBS_WINDOWS := -lgdi32 -lwinmm -lole32 -loleaut32 -limm32 -lversion -lsetupapi -luuid -lcomdlg32 -lbcrypt
SYSLIBS_MACOS   := -framework Cocoa -framework IOKit -framework CoreAudio -framework AudioToolbox -framework Metal -framework CoreVideo -framework Carbon -framework ForceFeedback -framework GameController -framework CoreHaptics -lobjc

ifeq ($(OS),windows)
  EXE := .exe
  ifeq ($(SDL),static)
    LDLIBS := -static -lSDL3 $(SYSLIBS_WINDOWS)
  else
    LDLIBS := -lSDL3
  endif
else ifeq ($(OS),macos)
  ifeq ($(SDL),static)
    LDLIBS := $(SDL_DIR)/lib/libSDL3.a $(SYSLIBS_MACOS)
  else
    LDLIBS := -lSDL3 -Wl,-rpath,@executable_path
  endif
else ifeq ($(OS),cosmo)
  EXE := .com
  LDLIBS := -lSDL3
else ifeq ($(OS),wasi)
  EXE := .wasm
  LDLIBS := -lSDL3
else
  ifeq ($(SDL),static)
    LDLIBS := -Wl,-Bstatic sdl3.ld -Wl,-Bdynamic -lm -ldl -lpthread
  else
    LDLIBS := sdl3.ld -Wl,-rpath,'$$ORIGIN'
  endif
endif

all: $(APP)$(EXE)

$(APP)$(EXE): $(SRC) sdl3.ld Makefile .mode
	$(CC) $(CPPFLAGS) $(CFLAGS) $(SRC) -o $@ $(LDFLAGS) $(LDLIBS)

.mode: FORCE
	@echo "$(OS) $(SDL) $(CC) $(SDL_DIR)" | cmp -s - $@ || echo "$(OS) $(SDL) $(CC) $(SDL_DIR)" > $@

FORCE:

info:
	@echo target $(OS) \($(TRIPLE)\), SDL3 $(SDL)
	@echo $(CC) $(CPPFLAGS) $(CFLAGS) $(SRC) -o $(APP)$(EXE) $(LDFLAGS) $(LDLIBS)

clean:
	rm -f $(APP) $(APP).exe $(APP).com .mode

.PHONY: all info clean FORCE
