from pathlib import Path
from win32com.client import DispatchEx
from math import pi,cos,sin
folder=Path(__file__).resolve().parent
app=DispatchEx('Visio.InvisibleApp')
app.AlertResponse=7
doc=app.Documents.Add('')
pg=doc.Pages.Item(1)
pg.Name='On-screen overlays'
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
    txt(2.33,.18,10.9,.75,'GremlinEx overlays   ·   m77',31,white,True)
    txt(2.35,.92,10.9,.42,'How live inputs become a transparent heads-up display over a game window',14,'D2E4F1')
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

    heading(.55,3.38,'01','Live inputs',blue)
    heading(4.48,4.07,'02','Overlay/Web designer',purple)
    heading(9.16,7.23,'03','On-screen HUD on the selected monitor',teal)
    for i,(title,detail) in enumerate([('Controllers','Stick, throttle and pedals'),('Game telemetry','Airspeed and gear status'),('Profile data','Modes, states and Loopback'),('Other sources','OSC and Python modules')]):
        t=start()
        y=2.84+1.31*i
        box(.55,y,3.31,1.15,white,line,.095)
        box(.55,y,.075,1.15,blue,None,.03)
        txt(.80,y+.105,3.02,.42,title,14,blue,True)
        txt(.80,y+.57,3.01,.4,detail,11.7,ink)
        group(t,'Input '+str(i+1))
    t=start()
    box(4.48,2.84,4.01,5.08,white,line,.115)
    box(4.48,2.84,4.01,1.07,purple,None,.105)
    icon('chip',5.05,3.38,white)
    txt(5.63,2.99,2.78,.73,'On-screen page',16,white,True)
    for i,(title,detail) in enumerate([('Choose a monitor','Match the game display.'),('Place widgets','Arrange gauges, lights and bars.'),('Bind inputs','Select a source for each widget.'),('Show Overlay/Web','Preview or show at profile start.')]):
        y=4.01+i*.955
        txt(4.75,y,3.58,.39,title,13.5,purple,True)
        txt(4.75,y+.404,3.63,.36,detail,11.65,ink)
        if i<3:ln(4.75,y+.854,8.22,y+.854,line,.8)
    group(t,'Page and widget configuration')
    ln(3.86,5.38,4.48,5.38,blue,2.2,False,True)
    ln(8.49,5.38,9.16,5.38,purple,2.2,False,True)
    from win32com.client import VARIANT
    import pythoncom
    def poly(points,color):
        coords=[v for x,y in points+[points[0]] for v in (x,11-y)]
        return style(pg.DrawPolyline(coords,0),color)
    t=start()
    box(9.16,2.84,7.29,4.32,navy,None,.14)
    box(9.32,3,6.97,4,'82BDE0')
    circle(14.43,4.28,.31,'FFF4CD')
    for x,y,w in [(10.05,4.35,.62),(11.85,3.92,.70),(15.11,4.48,.64)]:
        box(x,y,w,.055,'DFEFF6',None,.025)
        box(x+.17,y-.068,w*.55,.09,'DFEFF6',None,.04)
    poly([(9.32,4.87),(10.28,4.43),(11.08,4.96),(11.79,4.61),(12.73,5.17),(13.48,4.83),(14.11,4.96),(15.25,4.5),(16.29,4.97),(16.29,5.4),(9.32,5.4)],'5C8DA4')
    poly([(9.32,4.94),(10.38,5.16),(11.42,4.87),(12.67,5.33),(14.06,5.05),(14.96,5.13),(16.29,4.75),(16.29,5.45),(9.32,5.45)],'386573')
    box(9.32,5.32,6.97,1.68,'48786C')
    poly([(9.32,5.62),(12.2,5.36),(10.25,7),(9.32,7)],'39665C')
    poly([(16.29,5.51),(13.27,5.36),(15.27,7),(16.29,7)],'39665C')
    poly([(12.64,5.34),(12.97,5.34),(14.67,7),(10.94,7)],'465669')
    for sign in (-1,1):
        ln(12.805+sign*.14,5.36,12.805+sign*1.72,7,'F8F7D7',1.3)
        for d in (.3,.53,.85,1.23):
            circle(12.805+sign*(.24+d),5.34+d,.025,'FFDB89')
    for y,h,w in [(5.42,.055,.018),(5.54,.1,.03),(5.76,.17,.045),(6.13,.27,.066),(6.72,.28,.09)]:
        box(12.805-w/2,y,w,h,white)
    box(12.38,7.16,.85,.36,slate)
    box(11.62,7.5,2.37,.10,navy,None,.04)
    group(t,'Game window and monitor')
    t=start()
    mint='74F2CD'
    box(9.51,3.2,1.87,.89,navy,None,.08)
    txt(9.51,3.24,1.87,.31,'AIRSPEED',10,'BFD9E9',True,1)
    txt(9.51,3.54,1.87,.44,'135 kt',19,mint,True,1)
    box(14.15,3.2,1.93,.71,navy,None,.08)
    circle(14.45,3.555,.097,'54E2A9')
    txt(14.63,3.23,1.36,.63,'GEAR DOWN',11.5,mint,True)
    box(9.51,5.68,.88,1.13,navy,None,.07)
    txt(9.51,5.72,.88,.29,'THR',10,white,True,1)
    box(9.65,6.09,.60,.15,'385A70',None,.03)
    box(9.65,6.09,.39,.15,mint,None,.03)
    txt(9.51,6.29,.88,.38,'65%',13,mint,True,1)
    box(14.54,6.12,1.54,.66,teal,mint,.08)
    txt(14.54,6.12,1.54,.66,'LIGHTS',13.5,white,True,1)
    group(t,'Transparent HUD widgets')
    txt(9.16,7.64,7.29,.43,'The game stays visible between widgets.',12,teal,True,1)
    for x,cap,a,b,shade,c in [(.55,'Interactive off   /   Display only','Clicks pass through the HUD to the game.','Use this for gauges, warnings and input displays.','E2F4F0',teal),(8.66,'Interactive on   /   Mapped controls','Click LIGHTS to trigger a mapped action.','Clicks in empty areas still reach the game.','EDEAFB',purple)]:
        t=start()
        box(x,8.34,7.79,1.54,shade,None,.11)
        txt(x+.29,8.42,7.22,.46,cap,14,c,True)
        txt(x+.29,8.92,7.22,.39,a,12.5,ink)
        txt(x+.29,9.32,7.22,.39,b,12.5,ink)
        group(t,cap.split('   ')[0])
    txt(.55,10.09,15.9,.65,'Example     •     Lower the landing gear     →     The simulator reports gear down     →     GEX lights the green indicator over the game.',12.5,slate,True,1)
    app.ActiveWindow.ViewFit=1
    doc.SaveAs(str(folder/'onscreen.vsdx'))
    pg.Export(str(folder/'onscreen.png'))
    print('Saved',pg.Shapes.Count)
try:make()
finally:
    doc.Saved=True
    doc.Close()
    app.Quit()

