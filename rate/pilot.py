"""v1.2 inputs follow the four training feature specifications."""
import json
from functools import lru_cache
from pathlib import Path
from .pilot_scale import Scale

HEROES = {126,306,307,308}

@lru_cache(maxsize=4)
def model(hero):
    return Scale(Path(__file__).parent / 'pilot' / str(hero))

def grants(report, uid, events):
    allies = {int(p['Id']) for p in report['Players']} - {uid}
    seen = set()
    if not report.get('ActionLedger'):
        raise ValueError('缺少供牌动作记录')
    for a in report['ActionLedger']:
        if a.get('ActionId') != 5403 or int(a.get('PlayerId') or 0) != uid:
            continue
        if a.get('DecodeStatus') != 'decoded':
            raise ValueError('选牌记录无法核实')
        obj = json.loads(a['DecodedJson'])
        target = int(obj.get('targetPlayerId') or 0)
        if obj.get('skillId') != 30802 or target not in allies:
            continue
        start = int(a['FrameIndex'])
        block = [e for e in events if start <= e['FrameIndex'] <= start+20]
        picks = [e for e in block if e.get('CmdId')==5404 and int(e.get('PlayerId') or 0)==uid]
        if not picks:
            continue
        pick = picks[0]
        if not pick.get('CardId') or pick['CardId'] not in obj.get('cardIds',[]):
            continue
        if pick['FrameIndex'] > start+12:
            evidence = [e for e in block if int(e.get('PlayerId') or 0)==target
                        and e.get('BuffId') in (3080101,3080102)
                        and e['FrameIndex']>pick['FrameIndex'] and '来源：技能《可能性》' in (e.get('Detail') or '')]
            if len(picks)!=1 or len(evidence)!=1 or any((e.get('Title') or '').startswith('发动技能') for e in block):
                continue
        seen.add(start)
    return len(seen)

def calculate(report, p):
    h,uid=int(p['HeroId']),int(p['Id'])
    events=report['Timeline']['Events']
    if not events:
        raise ValueError('缺少时间轴')
    own=[e for e in events if int(e.get('PlayerId') or 0)==uid]
    if not own:
        raise ValueError('缺少玩家事件')
    cards=[e for e in own if (e.get('Title') or '').startswith(('打出效果卡《','进攻出牌《','防守出牌《'))]
    x=dict(hero_id=h,round_count=report['RoundCount'],dmg=p['EffectiveDamage'],move=p['MovePoints'],
           transfer=p['TransferGold'],cards=len(cards),deaths=p['Deaths'],injured=p['Injured'])
    if h==126:
        x.update(transformed=int(any(e.get('BuffId')==1261204 and (e.get('Title') or '').startswith('获得状态《') for e in own)),
                 cast=sum(e.get('Title')=='发动技能《连锁反应》' and (e.get('SkillId') or 0)//100==126 for e in own),
                 other_card=len(cards)-sum(e.get('CardId') in (10012,10013) and e['Title'].startswith('进攻出牌《') for e in cards))
    elif h in (306,307):
        special=sum(max(0,e.get('EffectiveDamageDealt') or 0) for e in own if e.get('SkillId')==h*100+2)
        x.update(special_dmg=special,other_dmg=x['dmg']-special)
    elif h==308:
        x['grant']=grants(report,uid,events)
    return model(h).score(x)

