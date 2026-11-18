#!/bin/bash
# Review 41: 3 lượt đầy đủ + 2 lượt nhanh, mỗi lượt giới hạn 900 s, rồi thử ngược bản sửa treo T7.1.
cd /d/InternViettel/Emu5G
export PYTHONIOENCODING=utf-8
PY=review/.venv/Scripts/python.exe
OUT=review/out/r41_pytest.txt; : > $OUT
for i in 1 2 3; do
  echo "=== FULL $i start $(date +%T) ===" >> $OUT
  timeout 900 $PY -u -m pytest tests -q -p no:cacheprovider -rf --tb=line > review/out/r41_full$i.txt 2>&1; rc=$?
  tail -12 review/out/r41_full$i.txt >> $OUT; echo "=== FULL $i end $(date +%T) rc=$rc ===" >> $OUT
done
for i in 1 2; do
  echo "=== FAST $i start $(date +%T) ===" >> $OUT
  timeout 900 $PY -u -m pytest tests -m "not slow" -q -p no:cacheprovider -W error::RuntimeWarning -rf --tb=line > review/out/r41_fast$i.txt 2>&1; rc=$?
  tail -10 review/out/r41_fast$i.txt >> $OUT; echo "=== FAST $i end $(date +%T) rc=$rc ===" >> $OUT
done
# Thử ngược: mã epc của 1b9ffbb (trước sửa) + test HEAD
D=$(mktemp -d); git archive HEAD | tar -x -C $D; git archive 1b9ffbb emu5g/epc | tar -x -C $D
echo "=== REVERT epc start $(date +%T) ===" >> $OUT
(cd $D && timeout 300 /d/InternViettel/Emu5G/$PY -u -m pytest tests/test_t7_1_4g_init.py -v -p no:cacheprovider --tb=line) > review/out/r41_revert.txt 2>&1; rc=$?
tail -8 review/out/r41_revert.txt >> $OUT; echo "=== REVERT end $(date +%T) rc=$rc ===" >> $OUT
rm -rf $D
# T7.1 riêng 5 lần ở HEAD
for i in 1 2 3 4 5; do
  timeout 120 $PY -m pytest tests/test_t7_1_4g_init.py -q -p no:cacheprovider 2>&1 | tail -1 | sed "s/^/T7.1 lan $i: /" >> $OUT
done
echo "=== ALL DONE $(date +%T) ===" >> $OUT
