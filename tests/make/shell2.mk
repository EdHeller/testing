HASH := $(shell echo hello | md5sum | cut -d' ' -f1)
all:
	@for f in a b c; do echo item $$f; done
	@for f in -x -y; do if [ "$$f" = -y ]; then echo found $$f; break; fi; done
	@x=5; y=$$((x * 3 + 1)); echo y=$$y
	@echo "$${UNSET_VAR:-fallback} $${HOME:+set}"
	@v=$$(echo one two | tr ' ' '_'); echo $$v
	@printf 'line1\nline2\n' | sed -n 's/line\([0-9]\)/N\1/p'
	@printf 'a 1\nb 2\nc 3\n' | grep -v b | sed 's/ /=/'
	@printf '%s-%d\n' x 5 y 6
	@i=0; while [ $$i -lt 3 ]; do echo w$$i; i=$$((i+1)); done
	@if test -n "$(HASH)"; then echo hash=$(HASH); else echo nohash; fi
	@d=$$(mktemp -d) && [ -n "$$d" ] && echo made && rm -r -f "$$d"
	@echo $$(basename /a/b/c.txt .txt) $$(dirname /a/b/c.txt)
	@printf 'b\na\nb\n' | sort | uniq | head -n 1
	@{ echo grouped; echo twice; } | wc -l
	@(echo sub; false) || echo after-sub
	@echo err >&2
