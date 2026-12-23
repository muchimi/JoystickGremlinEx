from pathlib import Path
from win32com.client import DispatchEx
from math import pi,cos,sin
folder=Path(__file__).resolve().parent
app=DispatchEx('Visio.InvisibleApp')
app.AlertResponse=7
doc=app.Documents.Add('')
pg=doc.Pages.Item(1)
pg.Name='Web panels'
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
    txt(2.33,.18,10.9,.75,'GremlinEx web panels   ·   m77',31,white,True)
    txt(2.35,.92,10.9,.42,'How a browser sends commands and displays live feedback on your local network',14,'D2E4F1')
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
    heading(.55,4.35,'01','Browser devices',blue)
    heading(6.2,4.8,'02','GremlinEx on Windows',purple)
    heading(12.55,4.1,'03','Game or simulator',teal)
    t=start()
    box(.55,2.77,15.9,.83,'E4F2FA','C2DDEB',.11)
    txt(.82,2.78,3.18,.8,'Wi-Fi or Ethernet',15,blue,True)
    txt(3.80,2.78,7.68,.8,'Open the GEX computer’s LAN address in a browser',14,ink)
    box(11.54,2.92,4.6,.52,white,None,.08)
    txt(11.54,2.92,4.6,.52,'http://192.168.1.95:9100/',14,blue,True,1)
    group(t,'Local network and example address')
    for i,(label,detail,w,h) in enumerate([('Phone','Tap a switch',.43,.78),('iPad','Turn a knob',.91,.69),('Android tablet','Drag a fader',1,.64),('Touchscreen PC or laptop','Use touch or a mouse',1.04,.61)]):
        t=start()
        y=3.89+1.16*i
        box(.55,y,4.3,1.04,white,line,.11)
        x=1.34-w/2
        a=y+.51-h/2-(.05 if i==3 else 0)
        box(x,a,w,h,navy,None,.065)
        box(x+.045,a+.05,w-.09,h-.1,'D8F0FA',None,.032)
        if i==0:
            for j in range(3):box(x+.09,a+.12+j*.19,.25,.14,[blue,teal,blue][j],None,.025)
        else:
            for j in range(3):
                box(x+.10+j*(w-.16)/3,a+.115,(w-.25)/3,h-.23,[blue,teal,purple][j],None,.025)
                circle(x+.10+j*(w-.16)/3+(w-.25)/6,a+.20,.034,white)
        if i==3:box(x-.09,a+h+.02,w+.18,.075,slate,None,.03)
        txt(2.09,y+.095,2.73,.42,label,13,blue,True)
        txt(2.09,y+.515,2.7,.35,detail,12,muted)
        group(t,label)
    t=start()
    box(6.2,3.89,4.95,4.52,white,line,.12)
    box(6.2,3.89,4.95,1.12,purple,None,.12)
    icon('chip',6.83,4.45,white)
    txt(7.42,3.99,3.6,.47,'GEX web server',17,white,True)
    txt(7.42,4.49,3.65,.33,'One port for all Web pages',12,'EEEAFE')
    for j,(a,b) in enumerate([('Page chooser','Select a panel or use a direct link.'),('Output mappings','Send a button press or axis value.'),('Input bindings','Update lamps, gauges and labels.')]):
        y=5.11+1.07*j
        txt(6.49,y,4.5,.45,a,14,purple,True)
        txt(6.49,y+.45,4.5,.39,b,12,ink)
        if j<2:ln(6.49,y+.96,10.86,y+.96,line,.8)
    group(t,'Web service and bindings')
    for i,(cap,lines,shade,c) in enumerate([('Commands',['Virtual controller','Keyboard or mouse','Simulator commands'],'E7F2FC',blue),('Live feedback',['Game telemetry','Aircraft systems','Instrument readings'],'E0F5F0',teal)]):
        t=start()
        y=3.89+2.38*i
        box(12.55,y,3.9,2.14,shade,None,.12)
        txt(12.85,y+.09,3.35,.5,cap,16,c,True)
        for j,z in enumerate(lines):
            circle(12.92,y+.84+.45*j,.044,c)
            txt(13.12,y+.63+.45*j,3.22,.41,z,12.5,ink)
        group(t,cap)
    for x,X,a,b in [(4.85,6.2,'Touch','Display'),(11.15,12.55,'Action','Data')]:
        t=start()
        txt(x,4.66,X-x,.39,a,11.5,blue,True,1)
        ln(x,5.12,X,5.12,blue,2.4,False,True)
        txt(x,6.88,X-x,.4,b,11.5,teal,True,1)
        ln(X,7.35,x,7.35,teal,2.4,False,True)
        group(t,'Two way flow '+a)
    for x,cap,detail,shade,c in [(.55,'Design mode   /   Profile stopped','Preview the layout and test page navigation.','FFF0D9',gold),(8.66,'Runtime mode   /   Profile active','Run mapped actions and show live feedback.','EDEAFB',purple)]:
        t=start()
        box(x,8.75,7.79,1.27,shade,None,.11)
        txt(x+.27,8.86,7.28,.45,cap,14,c,True)
        txt(x+.27,9.37,7.28,.4,detail,12.5,ink)
        group(t,cap.split('   ')[0])
    txt(.55,10.19,15.9,.57,'Example     •     Tap GEAR on the tablet     →     GEX sends the gear command     →     Simulator reports gear down     →     The panel lights the green lamp',12,slate,True,1)
    app.ActiveWindow.ViewFit=1
    doc.SaveAs(str(folder/'web-panels.vsdx'))
    pg.Export(str(folder/'web-panels.png'))
    print('Saved',pg.Shapes.Count)
try:make()
finally:
    doc.Saved=True
    doc.Close()
    app.Quit()
