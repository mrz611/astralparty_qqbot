"""异变图书馆 v1.0 综合模型。输入口径对应评分_v1/src/features.py。"""
from functools import lru_cache
from pathlib import Path
from .base_scale import Scale

ROOT=Path(__file__).parent/'base10'
HEROES=frozenset(int(d.name) for d in ROOT.iterdir() if d.is_dir() and d.name.isdigit())
GOLD={101:'状态《1011101》',102:'状态《1021101》',108:'状态《1081101》',
      114:'状态《虚弱印记》',118:'技能《强者怜悯》',127:'技能《隐匿行动》',305:'状态《人偶制作》'}
DAMAGE={109:{10901,10902,10903},113:{11314},115:{11501,11502,11503},
        119:{11901,11902,11903},121:{20031},122:{12201,12202,12203}}
CAST={128:'阻拦冲撞',129:'魔域转化'}
BUFF={117:1170102,123:1230201,128:1280201,302:3020101}

@lru_cache(maxsize=27)
def model(h):
    return Scale(ROOT/str(h))

def calculate(report,p):
    h=int(p['HeroId'])
    uid=int(p['Id'])
    players=report['Players']
    allies={int(a['Id']) for a in players}
    if len(players)!=4 or len(allies)!=4 or len({a['HeroId'] for a in players})!=4:
        raise ValueError('需要完整四人阵容')
    events=report['Timeline']['Events']
    own=[e for e in events if int(e.get('PlayerId') or 0)==uid]
    if not own:
        raise ValueError('缺少玩家时间轴')
    def title(e):
        return e.get('Title') or ''
    cards=[e for e in own if title(e).startswith(('打出效果卡《','进攻出牌《','防守出牌《'))]
    x=dict(hero_id=h,round_count=report['RoundCount'],dmg=p['EffectiveDamage'],move=p['MovePoints'],
           transfer=p['TransferGold'],cards=len(cards),deaths=p['Deaths'],injured=p['Injured'])
    if h in GOLD:
        x['income']=sum(max(0,e.get('GoldDelta') or 0) for e in own
                        if e.get('Category')=='gold' and GOLD[h] in title(e))
    if h in DAMAGE or h==124:
        def amount(e):
            return max(0,e.get('EffectiveDamageDealt') or 0)
        if h==124:
            special=x['dmg']-sum(amount(e) for e in own)
        else:
            key='CardId' if h==121 else 'SkillId'
            special=sum(amount(e) for e in own if e.get(key) in DAMAGE[h])
        x.update(special_dmg=special,other_dmg=x['dmg']-special)
    if h in (104,123):
        special=sum(title(e).startswith('打出效果卡《') and (h==104 or e.get('CardId')==20027) for e in cards)
        x.update(special_card=special,other_card=len(cards)-special)
    if h in CAST:
        x['cast']=sum(title(e)==f'发动技能《{CAST[h]}》' and (e.get('SkillId') or 0)//100==h for e in own)
    if h in BUFF:
        targets={uid}
        if h==123:
            targets=allies-{uid}
        elif h==128:
            targets={int(a['Id']) for a in report['Monsters']}-allies
        x['status']=sum(e.get('BuffId')==BUFF[h] and title(e).startswith('获得状态《')
                        and int(e.get('PlayerId') or 0) in targets for e in events)
    return model(h).score(x)
