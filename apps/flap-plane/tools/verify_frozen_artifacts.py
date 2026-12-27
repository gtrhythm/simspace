#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verify_frozen_artifacts.py —— 冻结副本哈希守卫核对(制造产物)。

用法:python3 apps/flap-plane/tools/verify_frozen_artifacts.py
退出码:0 = 全部在册文件现算一致;1 = 有漂移。
"""
import hashlib, json, os, sys
HERE=os.path.dirname(os.path.abspath(__file__)); APP=os.path.dirname(HERE)
man=json.load(open(os.path.join(APP,'catalog','artifact-provenance.json'),encoding='utf-8'))
def sha(p):
    h=hashlib.sha256()
    with open(p,'rb') as f:
        for b in iter(lambda:f.read(1<<20),b''): h.update(b)
    return h.hexdigest()
bad=0; n=0
for setname, rows in man['sets'].items():
    if setname.startswith('catalog/') and setname.endswith('.json'):
        rows=[rows] if isinstance(rows,dict) else rows
    for r in rows:
        n+=1
        p=os.path.join(APP,r['path'])
        if not os.path.exists(p) or sha(p)!=r['sha256']:
            bad+=1; print('[FAIL]',r['path'])
print('== 冻结副本守卫: %d 文件核对, %d 漂移'%(n,bad))
sys.exit(1 if bad else 0)
