#!/bin/sh
export COROPATA_EXE=/tmp/claude-0/s/331336060302/scratchpad/src_pc/COROPATA/coropata.exe
export CORO_STAGE_DIR=/tmp/claude-0/s/331336060302/scratchpad/extracted_pc/00/data/stage
OUT=/tmp/claude-0/s/331336060302/scratchpad/gp/gt
mkdir -p $OUT
for i in $(seq $1 $2); do
  n=$(printf %03d $i)
  [ -f $OUT/stage$n.gtrace ] && continue
  timeout 600 python3 /home/user/coropata_port/tools/golden/game_trace.py $i 300 $OUT/stage$n.tmp > $OUT/stage$n.log 2>&1 && mv $OUT/stage$n.tmp $OUT/stage$n.gtrace
done
