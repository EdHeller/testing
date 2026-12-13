define greet
echo hi $(1)
endef
define multi =
echo one
echo two
endef
override X := 1
CFLAGS = -O0
all: CFLAGS += -Og
all: V := tv
all: sub
	@$(call greet,bob)
	@$(multi)
	@echo $(X) $(wordlist 2,3,a b c d) [$(MAKECMDGOALS)] $(flavor X) $(CFLAGS) $(V)
sub:
	@echo sub $(CFLAGS) $(V)
other:
	@echo other $(CFLAGS) [$(V)]
