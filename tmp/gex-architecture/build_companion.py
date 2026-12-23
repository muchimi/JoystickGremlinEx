from pathlib import Path
from win32com.client import DispatchEx
from math import pi,cos,sin
folder=Path(__file__).resolve().parent
app=DispatchEx('Visio.InvisibleApp')
app.AlertResponse=7
doc=app.Documents.Add('')
pg=doc.Pages.Item(1)
pg.Name='Architecture'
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
    txt(2.33,.18,10.9,.75,'GremlinEx architecture',31,white,True)
    txt(2.35,.92,10.9,.42,'How inputs drive virtual devices, overlays, web panels and Bitfocus feedback',14,'D2E4F1')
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
    heading(.55,3.94,'01','Input sources',blue)
    heading(5.20,4.00,'02','Profile processing',purple)
    heading(9.92,2.98,'03','Outputs',teal)
    heading(13.61,2.88,'04','Applications',slate)
    t=start()
    box(.55,2.76,3.94,6.87,white,line,.12)
    for y,title,rows in [
        (2.94,'DEVICES', [('HID devices','DirectInput / XInput'),('Joysticks','Gamepads'),('Keyboard','Mouse'),('MIDI','')]),
        (5.20,'OSC AND TOUCH', [('OSC',''),('Stream Deck',''),('Loupedeck',''),('Bitfocus-supported devices','via Companion'),('Touchscreen','OSC or overlay/web panels')]),
        (7.85,'CUSTOM SOURCES',[('Custom telemetry',''),('GEX',''),('Custom inputs','Telemetry or special inputs')])]:
        txt(.78,y,3.48,.32,title,10,blue,True)
        ln(.78,y+.4,4.26,y+.4,'C7DEED',.85)
        for j,(left,right) in enumerate(rows):
            yy=y+.45+j*.401
            circle(.856,yy+.18,.042,blue)
            txt(1.01,yy,3.27,.355,left,11.5,ink,True)
            if right:
                if right in ('Gamepads','Mouse'):
                    circle(2.62,yy+.18,.042,blue)
                    txt(2.77,yy,1.48,.355,right,11.5,ink,True)
                else:txt(2.19,yy,2.10,.355,right,10.0,muted,False,2)
    source=group(t,'Input sources')
    t=start()
    box(5.20,2.76,4,1.19,'EFEDFC','D5CFF2',.10)
    txt(5.43,2.88,3.54,.39,'Profile',16,purple,True)
    txt(5.43,3.35,3.60,.37,'Stores mappings and settings.',11.4)
    profile=group(t,'Profile')
    t=start()
    box(5.20,4.62,4,1.71,purple,None,.11)
    icon('chip',5.87,5.47,white)
    txt(6.51,4.85,2.57,.55,'GremlinEx',20,white,True)
    txt(6.52,5.43,2.48,.59,'Evaluates inputs and\nruns mapped actions.',11.6,white)
    core=group(t,'GremlinEx runtime')
    t=start()
    box(5.20,7.00,4,2.63,white,line,.11)
    for i,(k,v) in enumerate([('Modes','Select the active mappings'),('States','Track shared values'),('Containers','Organize action execution'),('Actions','Define what happens'),('Conditions','Decide when actions run'),('Custom plugins','Extend GremlinEx')]):
        y=7.045+i*.425
        txt(5.39,y,1.42,.405,k,10.9,purple,True)
        txt(6.85,y,2.28,.405,v,10.15,ink)
        if i!=5:ln(5.39,y+.416,9.00,y+.416,line,.68)
    logic=group(t,'Mapping components')
    t=start()
    box(9.92,2.76,6.57,1.19,'FFEFDA','E8C99B',.1)
    icon('lock',10.41,3.33,gold)
    txt(10.84,2.85,5.51,.40,'HidHide   /   Device firewall',14.3,gold,True)
    txt(10.84,3.30,5.50,.43,'Controls which applications can see physical controllers.',11,ink)
    hide=group(t,'HidHide device visibility')
    parts=[]
    for x,w,col,label,sublabel in [
        (9.92,2.98,teal,'GEX Bridge','Virtual drivers\nController, keyboard and mouse'),
        (13.61,2.88,slate,'Target applications','Games and simulators')]:
        t=start()
        box(x,4.62,w,1.71,col,None,.11)
        txt(x+.08,4.89,w-.16,.54,label,16 if col==slate else 18,white,True,1)
        txt(x+.08,5.39,w-.16,.68,sublabel,11.6,white,False,1)
        parts.append(group(t,label))
    surfaces=[]
    cyan='006B80'
    for i,(y,title,description) in enumerate([
        (6.59,'Overlays','Show live indicators and controls on top of a game window.'),
        (7.65,'Web panels','Interactive surfaces on any browser-enabled device.\nDisplay live data and send user input back to GremlinEx.'),
        (8.71,'Bitfocus devices','Send live values and button feedback through Companion\nto Stream Deck and other supported devices.')]):
        t=start()
        box(9.92,y,6.57,.92,white,line,.10)
        box(10.08,y+.08,1.08,.76,'E1F4F7',None,.09)
        y-=.16
        if i==0:
            box(10.26,y+.37,.65,.45,None,cyan,.035)
            ln(10.26,y+.47,10.91,y+.47,cyan,1)
            box(10.48,y+.55,.51,.33,cyan,None,.035)
            for j,h in enumerate([.08,.18,.12,.21]):
                box(10.55+j*.1,y+.82-h,.048,h,white)
        elif i==1:
            box(10.24,y+.36,.67,.48,None,cyan,.042)
            ln(10.24,y+.465,10.91,y+.465,cyan,1)
            for j in range(3):circle(10.315+j*.06,y+.415,.014,cyan)
            for j in range(2):box(10.31+j*.16,y+.55,.115,.20,cyan,None,.025)
            box(10.73,y+.515,.255,.427,white,cyan,.04)
            ln(10.80,y+.87,10.91,y+.87,cyan,1)
        else:
            box(10.24,y+.36,.76,.52,cyan,None,.06)
            for col in range(4):
                for row in range(3):
                    box(10.305+.165*col,y+.42+.145*row,.128,.113,white if (col+row)%3 else '70DECE',None,.018)
        txt(11.37,y+.20,4.99,.33,title,13.5,cyan,True)
        txt(11.37,y+.54,4.98,.45,description,11,ink)
        surfaces.append(group(t,title))
    def connect(a,b,x,y,X,Y,color,dashed=False,ra=(1,.5),rb=(0,.5)):
        sh=ln(x,y,X,Y,color,1.8 if dashed else 2.2,dashed,True)
        sh.CellsU('BeginX').GlueToPos(a,*ra)
        sh.CellsU('EndX').GlueToPos(b,*rb)
        return sh
    for a,b,x,X in [(source,core,4.49,5.2),(core,parts[0],9.2,9.92),(parts[0],parts[1],12.90,13.61)]:
        connect(a,b,x,5.475,X,5.475,navy,False,(1,(9.63-5.475)/6.87) if a is source else (1,.5))
    connect(profile,core,7.2,3.95,7.2,4.62,purple,True,(.5,0),(.5,1))
    connect(logic,core,7.2,7,7.2,6.33,purple,True,(.5,1),(.5,0))
    connect(hide,parts[1],15.05,3.95,15.05,4.62,gold,True,((15.05-9.92)/6.57,0),(.5,1))
    # Route display paths directly from GremlinEx, clear of the driver path.
    for i,(target,y,Y,ratio) in enumerate([(surfaces[0],5.75,7.05,.74),(surfaces[1],5.97,8.11,.49),(surfaces[2],6.18,9.17,.24)]):
        sh=connect(core,target,9.2,y,9.92,Y,cyan,False,(1,(6.33-y)/1.71),(0,.5))
        sh.Name=['Overlay output','Web panel updates and input','Bitfocus feedback'][i]
        setc(sh,BeginArrow=4 if i==1 else 0,BeginArrowSize=2,LineWeight='1.65 pt')
        for _ in range(2):sh.AddRow(10,-1,139)
        for row,dx,dy in [(2,ratio,0),(3,ratio,1),(4,1,1)]:
            a=f'(EndX-BeginX)*{dx}'
            b=f'(EndY-BeginY)*{dy}'
            sh.CellsSRC(10,row,0).FormulaU=f'{a}*COS(Angle)+{b}*SIN(Angle)'
            sh.CellsSRC(10,row,1).FormulaU=f'{b}*COS(Angle)-{a}*SIN(Angle)'
    t=start()
    ln(.55,10.01,16.49,10.01,'BDCEDA',1)
    for x,c,ds,cap in [(.56,navy,False,'Input and output flow'),(3.75,purple,True,'Profile and mapping logic'),(7.54,gold,True,'Device visibility')]:
        ln(x,10.46,x+.57,10.46,c,1.6,ds,True)
        txt(x+.71,10.26,3.05,.4,cap,10.5,muted,True)
    s=ln(10.67,10.46,11.35,10.46,cyan,1.6,False,True)
    setc(s,BeginArrow=4,BeginArrowSize=2)
    txt(11.52,10.26,4.95,.4,'Web panel updates and user input',10.5,muted,True)
    group(t,'Connector legend')
    app.ActiveWindow.ViewFit=1
    doc.SaveAs(str(folder/'GremlinEx Bitfocus.vsdx'))
    pg.Export(str(folder/'bitfocus.png'))
    print('Saved',pg.Shapes.Count)
try:make()
finally:
    doc.Saved=True
    doc.Close()
    app.Quit()
