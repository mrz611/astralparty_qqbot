"""Render live values over the static layers exported from scorecard.html."""
import io,re,threading
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont,ImageColor
from bot_viz import F

LOCK=threading.Lock()
BANDS=[(20,'#C0272F'),(40,'#B4520C'),(50,'#8F6A00'),(60,'#4E7A12'),(70,'#2D6A1F'),(80,'#0D6E86'),(90,'#7B42AA'),(95,'#4B2380')]
INK='#1F2328'
def rainbow(w,h):
    im=Image.new('RGB',(w,h))
    colors=[ImageColor.getrgb(c) for c in ('#E8A6CB','#BBA9E2','#85DCE4','#A8E39C')]
    draw=ImageDraw.Draw(im)
    for x in range(w):
        t=x/max(1,w-1)
        i=0 if t<.35 else 1 if t<.7 else 2
        r=(t-i*.35)/(.30 if i==2 else .35)
        draw.line((x,0,x,h),fill=tuple(round(a+(b-a)*r) for a,b in zip(colors[i],colors[i+1])))
    return im

def render_score_png(report,*,preview=False):
    with LOCK:
        return _draw(report)

def _draw(report):
    if report.difficulty!=3 or len(report.players)>4:
        raise ValueError('仅支持疯狂难度四人以内')
    with Image.open(Path(__file__).with_name(str(report.map_id)+'.png')) as base:
        im=base.convert('RGB')
    d=ImageDraw.Draw(im)
    def label(x,y,s,size,width,col=INK,b=True,align='l'):
        s=' '.join(str(s).split())[:100]
        font=F(size,b)
        while font.getlength(s)>width and size>28:
            size-=2
            font=F(size,b)
        if font.getlength(s)>width:
            while s and font.getlength(s+'…')>width:s=s[:-1]
            s+='…'
        l,t,r,bt=font.getbbox(s)
        x=round(x-(r if align=='r' else (r+l)/2 if align=='c' else l))
        y=round(y-(bt+t)/2)
        if col:
            d.text((x,y),s,font=font,fill=col)
        else:
            d.text((x,y),s,font=font,fill='#5E5668',stroke_width=2,stroke_fill='#5E5668')
            mask=Image.new('L',(r-l,bt-t))
            ImageDraw.Draw(mask).text((-l,-t),s,font=font,fill=255)
            im.paste(rainbow(*mask.size),(x+l,y+t),mask)
    valid=[a.score for a in report.players if a.score is not None]
    label(144,632,report.replay_id,56,620)
    label(862,632,f'{len(valid)} / {len(report.players)}',56,355)
    scale='36 角色 v0.3' if report.map_id==82017 else report.scale_name
    label(1318,632,scale,56,475)
    label(1896,632,f'{sum(valid)/len(valid):.2f}' if valid else '—',56,335)
    for i,p in enumerate(report.players):
        y=934+160*i
        nick=re.sub(r'\[/?(?:b|i|u|color|size)(?:=[^\]]*)?\]','',p.nick,flags=re.I)
        label(168,y,nick or '未知玩家',50,590)
        label(796,y,p.hero,44,276,'#3F4752',False)
        if p.score is None or p.percentile is None:
            label(1348,y,'—',50,230,'#B8BEC7',False,'r')
            label(1680,y,'无法评分',40,315,'#5B6472',False,'r')
            hint='数据不足' if '数据' in (p.error or '') else '暂无评分'
        else:
            pct=max(0,min(100,p.percentile))
            c=next((color for cutoff,color in BANDS if pct<cutoff),None)
            label(1348,y,f'{p.score:.2f}',72,239,c,True,'r')
            label(1680,y,f'{pct:.2f}%',72,300,c,True,'r')
            d.rounded_rectangle((1712,y-6,1951,y+5),6,fill='#E9ECF1')
            w=max(4,round(2.4*pct))
            if c and pct>0:
                d.rounded_rectangle((1712,y-8,1711+w,y+7),min(8,w//2),fill=c)
            elif not c:
                m=Image.new('L',(w,16))
                ImageDraw.Draw(m).rounded_rectangle((0,0,w-1,15),8,fill=255)
                im.paste(rainbow(w,16),(1712,y-8),m)
            d.rounded_rectangle((1830,y-16,1833,y+15),2,fill='#8A93A0')
            hint=p.usage
        if hint:
            width=min(244,round(F(36).getlength(hint))+48)
            plain=hint in ('v1.2','v1.0')
            d.rounded_rectangle((2108-width//2,y-34,2108+width//2,y+34),15,fill='#EEF1F6' if plain else '#FDEFDF')
            label(2108,y,hint,36,width-22,'#46576E' if plain else '#8F4308',False,'c')
        else:
            label(2108,y,'—',42,220,'#B8BEC7',False,'c')
    buf=io.BytesIO()
    im.save(buf,'PNG',compress_level=4)
    return buf.getvalue()

