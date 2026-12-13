all:
	@f=/a/b/c.tar.gz; echo $${f%%.*} $${f%.*} $${f#*/} $${f##*/} $${f%/*}
	@c="gcc -O2 -x"; echo $${c%% *}
