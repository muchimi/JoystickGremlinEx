from pathlib import Path
from win32com.client import DispatchEx
from math import pi,cos,sin
folder=Path(__file__).resolve().parent
app=DispatchEx('Visio.InvisibleApp')
app.AlertResponse=7
doc=app.Documents.Add('')
pg=doc.Pages.Item(1)
pg.Name='Bitfocus Companion'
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
    txt(2.33,.18,10.9,.75,'GEX and Bitfocus Companion   ·   m77',28,white,True)
    txt(2.35,.92,10.9,.42,'Recommended for Stream Deck, Loupedeck and other Companion button panels',14,'D2E4F1')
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


    heading(.55,4.7,'01','GremlinEx',purple)
    heading(6.65,4.1,'02','Bitfocus Companion',teal)
    heading(12.30,4.25,'03','Supported surfaces',blue)
    t=start()
    box(.55,2.82,4.46,2.44,white,line,.1)
    box(.55,2.82,4.46,.66,purple,None,.09)
    txt(.77,2.84,4.1,.60,'GEX page editor',16,white,True)
    txt(.80,3.57,4,.43,'Tools → Bitfocus manager',13,purple,True)
    txt(.80,4.07,4.07,.4,'Lay out keys, dials and readouts.',12,ink)
    txt(.80,4.54,4.1,.4,'Bind gestures and feedback sources.',12,ink)
    group(t,'Bitfocus manager in GEX')
    t=start()
    box(.55,5.62,4.46,2.50,white,line,.10)
    box(.55,5.62,4.46,.66,purple,None,.09)
    txt(.77,5.64,4.11,.6,'Active GEX profile',16,white,True)
    txt(.80,6.38,4.06,.4,'OSC inputs run mapped actions.',12,ink)
    txt(.80,6.90,4.1,.4,'Game telemetry or OSC supplies',12,ink)
    txt(.80,7.29,4.09,.4,'the values shown on the keys.',12,ink)
    group(t,'Profile mappings and feedback')
    t=start()
    box(6.65,2.82,4,5.30,white,line,.10)
    box(6.65,2.82,4,.66,teal,None,.09)
    txt(6.88,2.84,3.67,.60,'Companion',16,white,True)
    txt(6.91,3.59,3.56,.36,'Published pages',13,teal,True)
    for i,(a,b,c) in enumerate([('GEAR','DOWN','087865'),('ALT','3200',blue),('FUEL','76%',purple)]):
        x=6.92+i*1.18
        box(x,4.12,1.07,.95,c,None,.08)
        txt(x,4.18,1.07,.32,a,10,white,True,1)
        txt(x,4.52,1.07,.4,b,13,white,True,1)
    for i,(a,b) in enumerate([('Surfaces','Show pages on each panel.'),('Generic OSC','Send key and dial events.'),('HTTP location API','Update labels and artwork.')]):
        y=5.29+.9*i
        txt(6.91,y,3.56,.39,a,13,teal,True)
        txt(6.91,y+.4,3.6,.36,b,11.8,ink)
    group(t,'Companion pages and connections')
    for i,(a,b) in enumerate([('Stream Deck','Keys and supported dials'),('Loupedeck Live','Touch keys and encoders'),('Other button panels','Any supported Companion surface')]):
        t=start()
        y=2.82+i*1.83
        box(12.30,y,4.15,1.64,white,line,.11)
        x=12.52
        box(x,y+.25,1.32,1.1,navy,None,.1)
        if i==1:
            for j in range(3):
                for k in [0,1]:circle(x+.14+k*1.04,y+.48+.32*j,.085,'92B3CC')
        cols=[5,3,3][i]
        for j in range(cols):
            for k in range(3 if i!=2 else 2):
                w=[.24,.26,.39][i]
                h=.31 if i!=2 else .44
                xx=x+[.08,.29,.10][i]+j*w
                yy=y+.36+k*h
                c=[teal,blue,purple,'335580'][(j+2*k)%4]
                box(xx,yy,w-.045,h-.045,c,None,.04)
                ln(xx+.046,yy+h/2,xx+w-.093,yy+h/2,'A5E9F5',.9)
        txt(14.03,y+.23,2.32,.56,a,12.4,blue,True)
        txt(14.03,y+.74,2.22,.68,b,11.4,muted)
        group(t,a)
    for x,X,y,cap,c,rev in [(5.01,6.65,4.34,'Publish',purple,False),(5.01,6.65,6.36,'OSC input',blue,True),(5.01,6.65,7.60,'Feedback',teal,False),(10.65,11.53,4.82,'',blue,True),(10.65,11.53,6.08,'',teal,False)]:
        ln(X if rev else x,y,x if rev else X,y,c,2.2,False,True)
        if cap:txt(x,y-.53,X-x,.4,cap,11.4,c,True,1)
    ln(11.53,3.64,11.53,7.30,slate,1.5)
    for y in [3.64,5.47,7.30]:
        e=ln(11.53,y,12.30,y,slate,1.6,False,True)
        setc(e,BeginArrow=4,BeginArrowSize=2)
    txt(10.65,4.25,.9,.4,'Input',10,blue,True,1)
    txt(10.65,6.17,.9,.4,'Data',10,teal,True,1)
    for i,(a,b,c,shade) in enumerate([('1   Design','Choose the panel and place a GEAR key.',purple,'EDEAFB'),('2   Map and publish','Assign the command and publish the page.',blue,'E4F2FA'),('3   Show live feedback','Light the key when the gear locks down.',teal,'E2F4F0')]):
        x=.55+i*5.40
        t=start()
        box(x,8.53,5.11,1.35,shade,None,.11)
        txt(x+.20,8.61,4.76,.45,a,14,c,True)
        txt(x+.20,9.09,4.76,.57,b,11.75,ink)
        group(t,'Step '+str(i+1))
    txt(.55,10.12,15.9,.56,'Each panel can show a different page. Companion routes gestures to GEX and displays the values GEX sends back.',12.5,slate,True,1)
    app.ActiveWindow.ViewFit=1
    doc.SaveAs(str(folder/'bitfocus-route.vsdx'))
    pg.Export(str(folder/'bitfocus-route.png'))
    print('Saved',pg.Shapes.Count)
try:make()
finally:
    doc.Saved=True
    doc.Close()
    app.Quit()
