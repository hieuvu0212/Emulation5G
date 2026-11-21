#!/bin/bash
# Review 43: 3 lượt đầy đủ + 2 lượt nhanh, mỗi lượt giới hạn 900 s, rồi thử ngược bản sửa treo T7.1.
cd /d/InternViettel/Emu5G
export PYTHONIOENCODING=utf-8
PY=review/.venv/Scripts/python.exe
OUT=review/out/r43_pytest.txt; : > $OUT
for i in 1 2 3; do
  echo "=== FULL $i start $(date +%T) ===" >> $OUT
  timeout 900 $PY -u -m pytest tests -q -p no:cacheprovider -rf --tb=line > review/out/r43_full$i.txt 2>&1; rc=$?
  tail -12 review/out/r43_full$i.txt >> $OUT; echo "=== FULL $i end $(date +%T) rc=$rc ===" >> $OUT
done
for i in 1 2; do
  echo "=== FAST $i start $(date +%T) ===" >> $OUT
  timeout 900 $PY -u -m pytest tests -m "not slow" -q -p no:cacheprovider -W error::RuntimeWarning -rf --tb=line > review/out/r43_fast$i.txt 2>&1; rc=$?
  tail -10 review/out/r43_fast$i.txt >> $OUT; echo "=== FAST $i end $(date +%T) rc=$rc ===" >> $OUT
done
# Thử ngược: mã epc của 1b9ffbb (trước sửa) + test HEAD
git status --short >> $OUT
echo "=== ALL DONE $(date +%T) ===" >> $OUT
