# features of make that the page's make has to get the same as GNU make
NAME := hello
LIST = a.c b.cc c.h d.c
SRCS := $(filter %.c,$(LIST))
OBJS := $(patsubst %.c,%.o,$(SRCS))
LATE = $(NAME)-late
NAME += world
ifdef NAME
  HAVE := yes
endif
ifndef NOPE
  NOPE_SET := no
endif
ifeq "$(HAVE)" "yes"
  Q := dq
else
  Q := bad
endif
ifneq ($(HAVE),yes)
  R := bad
else ifeq ($(NOPE_SET),no)
  R := elseif
else
  R := bad
endif
X ?= first
X ?= second
Y := $(X)
Y += more
Z = $(Y) and $(subst a,A,banana)
FE := $(foreach w,x y z,[$(w)])
IF1 := $(if $(HAVE),then,else)
IF2 := $(if ,then,else)
W := $(word 2,$(LIST)) $(words $(LIST)) $(firstword $(LIST)) $(lastword $(LIST))
D := $(dir src/a.c b.c) $(notdir src/a.c) $(basename src/a.c) $(suffix src/a.c) $(addprefix x/,a b) $(addsuffix .o,a b)
SR := $(LIST:.c=.o)
S := $(sort c a b a) $(strip   a   b  ) $(findstring b,abc) $(filter-out %.c,$(LIST))
OR := $(or ,,third,fourth) $(and a,b)
SH := $(shell echo one two)
ESC := a$$b
all: show x.o other
show:
	@echo NAME=$(NAME) LATE=$(LATE) SRCS=$(SRCS) OBJS=$(OBJS)
	@echo HAVE=$(HAVE) Q=$(Q) R=$(R) NOPE_SET=$(NOPE_SET) X=$(X)
	@echo Y=$(Y) Z=$(Z) FE=$(FE) IF1=$(IF1) IF2=$(IF2)
	@echo W=$(W)
	@echo D=$(D)
	@echo SR=$(SR) S=$(S) OR=$(OR) SH=$(SH) ESC=$(ESC)
	@echo auto $@ $< $^ [$(@D)] [$(@F)]
%.o: %.c
	@echo pattern $@ from $< stem $*
	@echo made > $@
other: FORCE | order
	-@false
	@echo ignored the failure && echo and || echo not
	@echo a | cmp -s - nothing || echo differs
	@echo "dq $$HOME" 'single $$x' \(paren\)
order:
	@echo order only
FORCE:
.PHONY: all show other order FORCE
