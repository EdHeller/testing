# A DOS program in one file: the DJGPP program with CWSDSTUB.EXE in front of it.
#
# CWSDSTUB.EXE is the stub of the CWSDPMI DPMI host: it carries CWSDPMI inside itself, so the program needs no CWSDPMI.EXE next to it
# (and uses the DPMI host the system has, when there is one). DJGPP's own stub (the first 2048 bytes of what the linker writes, which
# would load CWSDPMI.EXE from disk) is cut off and CWSDSTUB.EXE goes there instead, which is what "copy /b cwsdstub.exe+program.coff
# program.exe" does on DOS.
#
#   make                         program.exe from all the .c files here
#   make CC=path/to/i586-pc-msdosdjgpp-gcc CWSDSTUB=path/to/CWSDSTUB.EXE
#   make APP=game SDL=1          the program "game.exe"; SDL=1 links SDL3 for DOS (SDL_DIR=folder with include/ and lib/)
#
#   make stub                    assembles the real-mode stub that lets DOS run an APE file by itself (apestub.bin, also embedded in ../../apestub.js)
#
# C only (C++ is not part of this target).
APP      ?= program
ifeq ($(origin CC),default)
CC       := i586-pc-msdosdjgpp-gcc
endif
CWSDSTUB ?= CWSDSTUB.EXE
SDL_DIR  ?= .
SRC      ?= $(wildcard *.c)
CFLAGS   ?= -O2 -Wall
LDLIBS   += $(if $(SDL),-lSDL3)
CPPFLAGS += $(if $(SDL),-I$(SDL_DIR)/include)
LDFLAGS  += $(if $(SDL),-L$(SDL_DIR)/lib)
# where the program proper starts in a linked file: the size of the stub, from its MZ header (bytes 2-5: bytes in the last page, pages)
stubsize = $$(od -An -tu2 -j2 -N4 $(1) | awk '{ print ($$2 - ($$1 ? 1 : 0)) * 512 + $$1 }')

all: $(APP).exe

$(APP).exe: $(APP).go32 $(CWSDSTUB)
	@n=$(call stubsize,$<); \
	tail -c +$$((n + 1)) $< > $(APP).coff; \
	cat $(CWSDSTUB) $(APP).coff > $@; \
	$(RM) $(APP).coff; \
	echo "$@: CWSDSTUB.EXE + program ($$(wc -c < $@) bytes)"

# the program on its own, with DJGPP's stub (needs CWSDPMI.EXE next to it)
$(APP).go32: $(SRC)
	$(CC) $(CPPFLAGS) $(CFLAGS) $(SRC) $(LDFLAGS) $(LDLIBS) -o $@

stub:
	../make_apestub.sh

clean:
	$(RM) $(APP).exe $(APP).go32 $(APP).coff
.PHONY: all clean stub
