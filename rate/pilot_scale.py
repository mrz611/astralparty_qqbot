"""独立评分。只读本目录的模型，不需要原始回放和训练表。"""
from pathlib import Path
import numpy as np
import json,hashlib

def midrank(ref,x):
    a=np.asarray(x,dtype=float)
    if not np.isfinite(a).all(): raise ValueError('指标为空或非有限数')
    return (np.searchsorted(ref,a,'left')+np.searchsorted(ref,a,'right'))/(2.*len(ref))

class Scale:
    def __init__(self,folder):
        path=Path(folder)
        self.meta=json.loads((path/'weights.json').read_text('utf8'))
        if self.meta['status']!='fitted':raise ValueError('该角色无正式量表')
        fn=path/'reference_distributions.npz'
        if hashlib.sha256(fn.read_bytes()).hexdigest()!=self.meta['reference_sha256']:raise ValueError('参考表校验不符')
        with np.load(fn,allow_pickle=False) as data:self.ref={k:data[k] for k in data}
        for x in self.ref.values():
            if not len(x) or not np.isfinite(x).all() or np.any(np.diff(x)<0):raise ValueError('参考表无效')
            x.flags.writeable=False
        w=[f['weight'] for f in self.meta['features']]
        if min(w)<0 or abs(sum(w)-1)>1e-10: raise ValueError('权重错误')
    def score(self,row):
        """传入原始总量和 round_count。也可传同长度数组。"""
        parts={}; raw=0.
        if 'hero_id' in row and np.any(np.asarray(row['hero_id'],dtype=int)!=self.meta['hero_id']):raise ValueError('角色不匹配')
        for f in self.meta['features']:
            key=f['key']; base=key.removesuffix('_r')
            if base not in row:raise ValueError('缺少 '+base)
            a=np.asarray(row[base],dtype=float)
            if np.any(a<0):raise ValueError('负值 '+base)
            if key!=base:
                rounds=np.asarray(row.get('round_count'),dtype=float)
                if not np.isfinite(rounds).all() or np.any(rounds<=0):raise ValueError('回合数必须大于0')
                a=a/rounds
            if not np.isfinite(a).all():raise ValueError('非有限数 '+base)
            if base=='transformed' and not np.isin(a,[0,1]).all(): raise ValueError('变身状态只取0或1')
            if base=='deaths' and (a!=np.floor(a)).any():raise ValueError('倒地次数应为整数')
            rule=f.get('transform',{})
            if rule.get('method')=='linear_deaths':
                x=np.minimum(a,rule['limit'])/rule['limit']
            elif rule.get('method')=='saturation':
                x=a/(a+rule['median'])
            elif rule:raise ValueError('未识别的变换')
            else:x=midrank(self.ref[key],a)
            parts[key]=x if f['direction']==1 else 1.-x
            raw=raw+parts[key]*f['weight']
        return dict(raw_score=raw,final_score=100*raw,overall_percentile=midrank(self.ref['overall'],raw),components=parts)

if __name__=='__main__':
    import sys
    folder=next(Path(__file__).parent.glob(sys.argv[1]+'_*'))
    result=Scale(folder).score(json.loads(Path(sys.argv[2]).read_text('utf-8-sig')))
    print(json.dumps(result,ensure_ascii=False,indent=2))

