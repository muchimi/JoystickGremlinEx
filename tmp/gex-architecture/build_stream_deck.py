from pathlib import Path
from win32com.client import DispatchEx
from math import pi,cos,sin
folder=Path(__file__).resolve().parent
app=DispatchEx('Visio.InvisibleApp')
app.AlertResponse=7
doc=app.Documents.Add('')
pg=doc.Pages.Item(1)
pg.Name='Stream Deck'
def setc(s,**cells):
    for k,v in cells.items():s.CellsU(k.replace('__','.')).FormulaU=str(v)
setc(pg.PageSheet,PageWidth='17 in',PageHeight='11 in',DrawingSizeType=0,PageScale='1 in',DrawingScale='1 in',ShdwOffsetX=0,ShdwOffsetY=0)
pg.AutoSize=False
navy='102942'; ink='142F48'; muted='465E74'; line='D3E0EA'; white='FFFFFF'
blue='12659C'; purple='5543A6'; teal='027668'; gold='995309'; slate='244E71'
def rgb(h):return 'RGB('+','.join(str(int(h[j:j+2],16)) for j in (0,2,4))+')'
font=doc.Fonts.Item('Segoe UI').ID
def style(s,fill=None,edge=None,weight=1):
    setc(s,FillPattern=int(bool(fill)),LinePattern=int(bool(edge)),ShdwPattern=0)
    if fill:setc(s,FillForegnd=rgb(fill))
    if edge:setc(s,LineColor=rgb(edge),LineWeight=f'{weight} pt')
    return s
def box(x,y,w,h,fill,edge=None,r=0):
    s=style(pg.DrawRectangle(x,11-y-h,x+w,11-y),fill,edge)
    if r:setc(s,Rounding=f'{r} in')
    return s
def circle(x,y,r,fill,edge=None,weight=1):
    return style(pg.DrawOval(x-r,11-y-r,x+r,11-y+r),fill,edge,weight)
def txt(x,y,w,h,t,sz=11,c=ink,b=False,align=0):
    s=box(x,y,w,h,None)
    s.Text=t
    setc(s,Char__Font=font,Char__Size=f'{sz} pt',Char__Color=rgb(c),Char__Style=int(b),Para__HorzAlign=align,VerticalAlign=1,LeftMargin=0,RightMargin=0,TopMargin=0,BottomMargin=0)
    return s
def ln(x,y,X,Y,c=ink,wt=1.2,dash=False,arrow=False):
    s=style(pg.DrawLine(x,11-y,X,11-Y),None,c,wt)
    setc(s,LinePattern=2 if dash else 1,BeginArrow=0,EndArrow=4 if arrow else 0,EndArrowSize=2)
    return s
def group(start,name):
    selection=pg.CreateSelection(0,0,0)
    for j in range(start+1,pg.Shapes.Count+1):selection.Select(pg.Shapes.Item(j),2)
    g=selection.Group()
    g.Name=name
    return g
def start():return pg.Shapes.Count
def heading(x,w,n,title,col):
    t=start()
    box(x,2.06,.42,.36,col,None,.06)
    txt(x,2.06,.42,.36,n,11,white,True,1)
    txt(x+.56,2.00,w-.56,.47,title,15,col,True)
    group(t,'Section '+n)
def icon(kind,x,y,c):
    def l(a,b,u,v):ln(x+a,y+b,x+u,y+v,c,1.9)
    if kind=='chip':
        box(x-.26,y-.26,.52,.52,None,c,.06)
        box(x-.13,y-.13,.26,.26,c,None,.02)
        for i in (-.16,0,.16):
            for j in (-1,1):
                l(i,.26*j,i,.36*j);l(.26*j,i,.36*j,i)
    if kind=='driver':
        for i in (-.21,0,.21):
            box(x-.37,y+i-.077,.74,.154,None,c,.035)
            circle(x-.245,y+i,.027,c)
            l(.065,i,.26,i)
    if kind=='screen':
        box(x-.38,y-.29,.76,.49,None,c,.04)
        l(0,.2,0,.32);l(-.22,.32,.22,.32);l(-.22,-.06,-.1,.035);l(-.1,.035,.08,-.13);l(.08,-.13,.21,-.02)
    if kind=='lock':
        circle(x,y-.10,.135,None,c,1.7)
        box(x-.20,y-.08,.40,.31,c,None,.045)
        circle(x,y+.04,.037,white)
        ln(x,y+.05,x,y+.125,white,1.4)
def make():
    t=start()
    box(0,0,17,11,'F5F8FB')
    box(0,0,17,1.64,navy)
    logo=pg.Import(str(Path('icons/gex_active.png').resolve()))
    logo.Name='GEX logo'
    setc(logo,Width='1.43 in',Height='1.43 in',PinX='1.10 in',PinY='10.18 in')
    box(2.03,.34,.065,.94,'56D6C3')
    txt(2.33,.18,10.9,.75,'GremlinEx and Stream Deck   ·   m77',28,white,True)
    txt(2.35,.92,10.9,.42,'How one Elgato layout displays multiple GEX pages and sends key presses back',14,'D2E4F1')
    # A small signal path in the title band.
    for i in range(3):
        y=.50+.31*i
        ln(13.43,y,14.00,y,'83B7D7',1.5)
        ln(14,y,14.35,.81,'83B7D7',1.5)
        circle(13.4,y,.069,'83B7D7')
    ln(14.35,.81,16.17,.81,'83B7D7',1.5)
    for x,c in ((14.49,'B9ACFF'),(15.34,'56D6C3'),(16.16,'F3BD72')):
        circle(x,.81,.15,navy,c,2);circle(x,.81,.065,c)
    group(t,'Title and page background')

    heading(.55,4.10,'01','Physical Stream Deck',blue)
    heading(5.89,4.95,'02','Elgato Stream Deck software',purple)
    heading(12.08,4.6,'03','GremlinEx profile',teal)
    def grid(x,y,w,h,small=False):
        gap=.066
        a=(w-6*gap)/5
        b=(h-4*gap)/3
        labels=['GEAR','FLAPS','TRIM','AP','NAV','PUMP','BAT','FUEL','ICE','AUX','MAP','COM','OBS','CAM','LIGHTS']
        box(x,y,w,h,navy,None,.13)
        for i,label in enumerate(labels):
            xx=x+gap+(i%5)*(a+gap)
            yy=y+gap+(i//5)*(b+gap)
            col='12659C' if i<5 else '244E71' if i<10 else '354564'
            if i==0:col=teal
            if i==14:col=purple
            box(xx,yy,a,b,col,'6AE9CB' if i==0 else None,.06)
            txt(xx,yy,a,b,label,8.5 if small else 9.3,white,True,1)
    t=start()
    box(.55,2.82,3.92,2.49,'263C54',None,.19)
    grid(.68,2.95,3.66,2.23,True)
    txt(.53,5.35,4,.43,'Example  •  15 keys on the Flight page',11,muted,True,1)
    group(t,'Physical deck with active keys')
    for x,w,c,cap,rows in [(5.89,4.42,purple,'JG Ex plugin',[('USB connection','Elgato manages the hardware.'),('One Elgato profile page','Place JG Ex Button on each key.'),('Stream Deck +','Add JG Ex Dial for each dial.')]),(12.08,4.37,teal,'Active GEX page',[('Find the mapping','Match the deck, page and slot.'),('Run the action','Send a shortcut or game command.'),('Refresh the keys','Update titles, icons and colors.')])]:
        t=start()
        box(x,2.82,w,2.93,white,line,.12)
        box(x,2.82,w,.65,c,None,.09)
        txt(x+.23,2.84,w-.38,.58,cap,15,white,True)
        for i,(a,b) in enumerate(rows):
            y=3.53+i*.72
            txt(x+.23,y,w-.35,.32,a,12.2,c,True)
            txt(x+.23,y+.315,w-.32,.33,b,11.7,ink)
        group(t,cap)
    for x,X,a,b in [(4.47,5.89,'Press','Display'),(10.31,12.08,'Input','Feedback')]:
        t=start()
        txt(x,3.14,X-x,.4,a,11,blue,True,1)
        ln(x,3.64,X,3.64,blue,2.2,False,True)
        txt(x,4.31,X-x,.4,b,11,teal,True,1)
        ln(X,4.79,x,4.79,teal,2.2,False,True)
        group(t,'Two way '+a)
    txt(4.47,3.82,1.42,.4,'USB',10,muted,True,1)
    txt(10.31,3.73,1.77,.58,'Local WebSocket',10.2,muted,True,1)
    txt(10.29,4.94,1.8,.53,'Port 9020',10,muted,False,1)
    ln(.55,6.01,16.45,6.01,line,1)
    txt(.55,6.13,9.3,.51,'Design a virtual page in the GEX device tab',17,navy,True)
    txt(9.73,6.13,6.72,.51,'Example  •  Select GEAR on the Flight page',12,muted,True,2)
    t=start()
    box(.55,6.82,3.74,3.04,white,line,.12)
    txt(.78,6.93,3.4,.4,'1   Choose a page',14,blue,True)
    for i,name in enumerate(['01    Flight','02    Lights','03    Radios']):
        y=7.49+i*.57
        box(.8,y,3.24,.46,blue if not i else 'EDF3F8',None,.055)
        txt(1.01,y,2.8,.46,name,12,white if not i else ink,True)
    txt(.77,9.24,3.37,.44,'Add pages for other tasks.',11.7,muted)
    group(t,'Designer page list')
    t=start()
    box(4.63,6.82,5.32,3.04,white,line,.12)
    txt(4.88,6.93,4.94,.4,'2   Select a key on the grid',14,purple,True)
    grid(4.91,7.46,4.76,2.16)
    group(t,'Designer key grid')
    t=start()
    box(10.29,6.82,6.16,3.04,white,line,.12)
    txt(10.56,6.93,5.75,.4,'3   Assign an action and appearance',14,teal,True)
    txt(10.56,7.44,5.72,.4,'Map GEAR to the simulator’s gear command.',12,ink)
    txt(10.56,7.90,5.72,.4,'Choose Press / Release to show a key press.',12,ink)
    for x,fill,caption in [(10.56,slate,'Released'),(13.38,teal,'Pressed')]:
        box(x,8.57,1.07,.88,fill,None,.1)
        txt(x,8.57,1.07,.88,'GEAR',12,white,True,1)
        txt(x+1.2,8.57,1.53,.88,caption,11.8,muted,True)
    group(t,'Action and appearance')
    ln(4.29,8.31,4.63,8.31,navy,1.6,False,True)
    ln(9.95,8.31,10.29,8.31,navy,1.6,False,True)
    txt(.55,10.08,15.9,.63,'Page navigation     •     Press LIGHTS     →     Map to Stream Deck changes to page 2     →     GEX updates the same physical keys with the Lights layout.',12.2,slate,True,1)
    app.ActiveWindow.ViewFit=1
    doc.SaveAs(str(Path('diagram-sources/gremlinex-stream-deck.vsdx').resolve()))
    pg.Export(str(folder/'stream-deck.png'))
    print('Saved',pg.Shapes.Count)
try:make()
finally:
    doc.Saved=True
    doc.Close()
    app.Quit()
