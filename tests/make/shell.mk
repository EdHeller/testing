V := `echo 4.9`
all:
	@expr 5 ">=" 3
	@expr 10 + 5
	@expr "$(V)" ">=" "4.9"
	@sh -c 'echo from sh'
	@echo "$(AR) $(ARFLAGS)"
	@echo `echo sub` done
	@(echo grouped || true)
