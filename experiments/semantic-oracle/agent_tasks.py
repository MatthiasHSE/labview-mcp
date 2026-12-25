"""Fixed tasks for an AGENT: a description in words, a reference in Python, two input sets each.

    agent_tasks.py spec <file>                 the task texts, to hand to an agent
    agent_tasks.py build <docs dir> <out dir>  documents x input sets + expected.json, for compose.py and run.ps1
    agent_tasks.py score <docs dir> <out dir>  right, wrong, broken or refused, per task

agent-drafts/ holds 48 first drafts, written from the texts and the served documentation alone, nothing built
or checked. They use the SHORT form: let the server complete them first (lvai_check_aixml fix=true, or
lvai_generate_vi). b18 calls the Match Regular Expression XNode, which only lvai_generate_vi places."""
import json,os,re,sys,xml.etree.ElementTree as ET,collections
D,I,S,B="double","int32","string","bool"; A=lambda t:"array{%s}"%t
T=[]
def task(n,text,inp,out,fn,*sets): T.append((n,text,inp,out,fn,sets))
rnd=lambda x:round(x,10)
def stats(x,t): return min(x),max(x),sum(x)/len(x),sum(v>t for v in x)
task("a01","Statistics of `Samples`: `Minimum`, `Maximum`, `Mean`, and `Above`, the number of samples strictly greater than `Threshold`.",[("Samples",A(D)),("Threshold",D)],[("Minimum",D),("Maximum",D),("Mean",D),("Above",I)],stats,([1.5,-2.0,4.25,4.0,0.0],1.5),([7.0],8.0))
task("a02","Moving average: `Smoothed` holds the mean of every run of `Window` consecutive samples, so it has (number of samples - Window + 1) elements. When there are fewer samples than `Window`, it is empty.",[("Samples",A(D)),("Window",I)],[("Smoothed",A(D))],lambda x,w:([sum(x[i:i+w])/w for i in range(len(x)-w+1)],),([1.0,2.0,3.0,4.0,8.0],2),([1.0,2.0],3))
def kv(c,k):
    for p in c.split(";"):
        a,s,b=p.partition("=")
        if s and a.strip()==k: return b.strip(),True
    return "",False
task("a03","`Config` is a list of entries `name=value` separated by semicolons; blanks around names and values do not count. Give the `Value` of the entry whose name is exactly `Key` and set `Found`. With several such entries the first counts; without one `Value` is empty and `Found` is false.",[("Config",S),("Key",S)],[("Value",S),("Found",B)],kv,("rate = 100; port=COM3 ;name= Pump A","port"),("rate=100;portal=x","port"))
def words(t):
    w=t.split(); return len(w),max(w,key=len) if w else ""
task("a04","`Text` holds words separated by one or more blanks, possibly with blanks at both ends. Give the number of words, `Words`, and the longest one, `Longest`; the first of equally long ones. For an empty text: 0 and an empty string.",[("Text",S)],[("Words",I),("Longest",S)],words,("  the quick  brown fox ",),("",))
def rot(t,n): return "".join(chr((ord(c)-b+n)%26+b) if c.isalpha() else c for c in t for b in [65 if c.isupper() else 97]),
task("a05","Caesar cipher: shift every letter A-Z and a-z of `Text` by `Shift` places within its alphabet, wrapping around, keeping upper and lower case. `Shift` may be negative. Everything else stays. Result in `Cipher`.",[("Text",S),("Shift",I)],[("Cipher",S)],rot,("Hello World xyz",3),("Abc-7",-1))
def sm(c):
    s,n="Idle",0
    for x in c:
        if x=="start" and s=="Idle": s="Running"
        elif x=="stop": s="Idle"
        elif x=="fault": s="Error"
        elif x=="reset" and s=="Error": s,n="Idle",0
        elif x=="tick" and s=="Running": n+=1
    return s,n
task("a06","A state machine works through `Commands` one after another, starting in state `Idle` with a count of 0. `start`: from Idle to Running (ignored otherwise). `stop`: to Idle from every state. `fault`: to Error from every state. `reset`: only in Error, to Idle and the count back to 0. `tick`: in Running the count goes up by one, otherwise ignored. Unknown commands are ignored. Give the final `State` (Idle, Running or Error) and `Count`.",[("Commands",A(S))],[("State",S),("Count",I)],sm,(["tick","start","tick","tick","bogus","stop","tick"],),(["start","tick","fault","start","tick","reset","start","tick"],))
def scale(r,g,o,lo,hi):
    y=[v*g+o for v in r]; return [min(max(v,lo),hi) for v in y],sum(v<lo or v>hi for v in y)
task("a07","Scale each element of `Raw`: raw * `Gain` + `Offset`, then limit it to the range from `Low` to `High`. Results in `Scaled`; `Limited` counts the elements that were outside the range.",[("Raw",A(I)),("Gain",D),("Offset",D),("Low",D),("High",D)],[("Scaled",A(D)),("Limited",I)],scale,([0,10,-10,100],0.5,1.0,-2.0,20.0),([],1.0,0.0,0.0,1.0))
task("a08","`Unique` holds each different string of `Names` once, in ascending order as LabVIEW's Sort 1D Array puts them.",[("Names",A(S))],[("Unique",A(S))],lambda x:(sorted(set(x)),),(["Pump","Valve","Pump","Fan","Valve"],),([],))
def grid(m):
    b=max(v for r in m for v in r); p=next((i,r.index(b)) for i,r in enumerate(m) if b in r); return [sum(r)/len(r) for r in m],b,p[0],p[1]
task("a09","`Log` has one row per channel. Give the mean of every row in `Row Means`, the largest value of the whole table in `Peak`, and the zero-based position of its first occurrence, row by row, in `Peak Row` and `Peak Column`.",[("Log","array.2{double}")],[("Row Means",A(D)),("Peak",D),("Peak Row",I),("Peak Column",I)],grid,([[1.0,2.0,3.0],[4.0,9.0,-1.0]],),([[5.0,5.0]],))
def crc(b):
    c=0xFFFF
    for x in b:
        c^=x
        for _ in range(8): c=c>>1^0xA001 if c&1 else c>>1
    x=0
    for v in b: x^=v
    return x,sum(b)%256,c
task("a10","Checksums of `Bytes`: `Xor` is the XOR of all bytes, `Sum` their sum modulo 256, `Crc` the CRC-16/MODBUS (start value 0xFFFF, polynomial 0xA001 in the reflected form, no final XOR). All three as int32.",[("Bytes",A("uint8"))],[("Xor",I),("Sum",I),("Crc",I)],crc,([1,3,0,0,0,10],),([255,255,2],))
task("a11","`Primes` lists all prime numbers up to and including `Limit` in ascending order; empty for a limit below 2.",[("Limit",I)],[("Primes",A(I))],lambda n:([p for p in range(2,n+1) if all(p%q for q in range(2,int(p**.5)+1))],),(30,),(1,))
C="cluster{string.Name,double.Score,bool.Active}"
def best(r):
    a=[x for x in r if x[2]]; 
    if not a: return "",0.0,0
    m=max(a,key=lambda x:x[1]); return m[0],sum(x[1] for x in a)/len(a),len(a)
task("a12","`Records` is an array of clusters Name (string), Score (double), Active (boolean). Among the active records only, give the name of the one with the highest score (the first of equal ones) in `Best`, the mean score in `Average` and their number in `Active Count`. Without an active record: empty string, 0 and 0.",[("Records","array{%s}"%C)],[("Best",S),("Average",D),("Active Count",I)],best,([["Ann",3.5,True],["Bob",9.0,False],["Cem",4.5,True]],),([["Ann",3.5,False]],))
def rep(n,v,u,l): return "%s: %.2f %s [%s]"%(n,v,u,"PASS" if abs(v)<=l else "FAIL"),
task("a13","Build the text `Line` of the form `<Name>: <Value with two decimals> <Unit> [PASS]`, for example `Voltage: 3.14 V [PASS]`. It says FAIL instead of PASS when the absolute value of `Value` is greater than `Limit`. The decimal separator is always a point, whatever the computer's regional settings are.",[("Name",S),("Value",D),("Unit",S),("Limit",D)],[("Line",S)],rep,("Voltage",3.14159,"V",5.0),("Offset",-12.5,"mV",10.0))
def rle(t): return "".join("%d%s"%(len(m.group(0)),m.group(1)) for m in re.finditer(r"(.)\1*",t)),
task("a14","Run-length encoding: replace every run of equal characters in `Text` by its length and the character, so `aaabcc` becomes `3a1b2c`. Upper and lower case differ. An empty text stays empty.",[("Text",S)],[("Encoded",S)],rle,("aaabccA",),("zzzzzzzzzzzz",))
def edges(x):
    e=sum(b and not a for a,b in zip([False]+x,x)); m=n=0
    for v in x: n=n+1 if v else 0; m=max(m,n)
    return e,m
task("a15","For the digital signal `Signal`: `Rising` counts the changes from false to true (a true first sample counts as one), `Longest` is the length of the longest run of consecutive true samples.",[("Signal",A(B))],[("Rising",I),("Longest",I)],edges,([True,True,False,True,False,True,True,True],),([False,False],))
def hist(x,n,lo,hi):
    h=[0]*n; o=0
    for v in x:
        if v<lo or v>hi: o+=1
        else: h[min(int((v-lo)/(hi-lo)*n),n-1)]+=1
    return h,o
task("a16","Histogram of `Values` with `Bins` bins of equal width between `Low` and `High`. A value on the border of two bins belongs to the upper one, a value equal to `High` to the last bin. `Counts` holds the number per bin, `Outside` the number of values below Low or above High.",[("Values",A(D)),("Bins",I),("Low",D),("High",D)],[("Counts",A(I)),("Outside",I)],hist,([0.0,0.5,1.0,2.5,4.0,4.5,-1.0],4,0.0,4.0),([],3,0.0,1.0))
task("a17","Product of the matrix `M` (rows by columns) and the vector `V`: `Product` has one element per row of `M`. Do not use the linear algebra library, only loops or array functions.",[("M","array.2{double}"),("V",A(D))],[("Product",A(D))],lambda m,v:([sum(a*b for a,b in zip(r,v)) for r in m],),([[1.0,2.0],[3.0,4.0],[5.0,6.0]],[10.0,-1.0]),([[2.0]],[0.5]))
def dur(s): return "%02d:%02d:%02d"%(s%86400//3600,s%3600//60,s%60),s//86400
task("a18","Split the duration `Seconds` (never negative) into whole `Days` and the rest as text `Time` in the form HH:MM:SS, each part with two digits.",[("Seconds",I)],[("Time",S),("Days",I)],dur,(93784,),(59,))
def interp(xs,ys,x):
    if x<=xs[0]: return ys[0],
    if x>=xs[-1]: return ys[-1],
    i=max(k for k,v in enumerate(xs) if v<=x); return ys[i]+(ys[i+1]-ys[i])*(x-xs[i])/(xs[i+1]-xs[i]),
task("a19","Linear interpolation in a calibration table: `X` is ascending without duplicates and has at least two points, `Y` holds the values belonging to it. Give `Result` for `Input`; below the first point the first Y, above the last point the last Y.",[("X",A(D)),("Y",A(D)),("Input",D)],[("Result",D)],interp,([0.0,10.0,20.0],[1.0,3.0,-1.0],12.5),([0.0,10.0],[1.0,3.0],99.0))
def bank(s,t):
    r=0
    for x in t:
        if s+x<0: r+=1
        else: s+=x
    return s,r,r>0
task("a20","An account starts with `Start` cents. Work through `Transactions` in order (positive: deposit, negative: withdrawal). A withdrawal that would make the balance negative is refused and changes nothing. Give the final `Balance`, the number `Refused`, and `Any Refused`.",[("Start",I),("Transactions",A(I))],[("Balance",I),("Refused",I),("Any Refused",B)],bank,(100,[-50,-60,20,-70,5]),(0,[]))
def div(a,b): return (0.0,True,5001,"Divide.vi") if b==0 else (a/b,False,0,"")
task("a21","Divide `Numerator` by `Denominator` into `Quotient`. When the denominator is 0, the quotient is 0 and the VI raises error 5001 with the source text `Divide.vi`. Besides `error out`, show the error's parts in the indicators `Status`, `Code` and `Source`. No error comes in, so `error in` can be left out or stays at no error.",[("Numerator",D),("Denominator",D)],[("Quotient",D),("Status",B),("Code",I),("Source",S)],div,(7.0,2.0),(1.0,0.0))
def pid(sp,kp,ki,dt,n):
    y=i=0.0; o=[]
    for _ in range(n): e=sp-y; i+=e*dt; u=kp*e+ki*i; y+=(u-y)*dt; o.append(y)
    return o,
task("a22","Simulate a PI controller with a first-order plant for `Steps` steps. y and the integral start at 0. In each step, in this order: e = `Setpoint` - y; integral = integral + e * `dt`; u = `Kp` * e + `Ki` * integral; y = y + (u - y) * `dt`. `Response` holds y after each step.",[("Setpoint",D),("Kp",D),("Ki",D),("dt",D),("Steps",I)],[("Response",A(D))],pid,(1.0,2.0,0.5,0.1,6),(1.0,1.0,1.0,0.1,0))
def roman(n):
    o=""
    for v,t in zip([1000,900,500,400,100,90,50,40,10,9,5,4,1],"M CM D CD C XC L XL X IX V IV I".split()):
        while n>=v: o+=t; n-=v
    return o,
task("a23","Write `Number` (1 to 3999) as a Roman numeral with the usual subtraction forms (4 is IV, 90 is XC) in `Roman`.",[("Number",I)],[("Roman",S)],roman,(1994,),(3888,))
def par(t):
    o=[]
    for p in t.split("\n"):
        f=p.split(",")
        if len(f)==3 and f[0]=="DATA": o.append((f[1],float(f[2])))
    return [a for a,_ in o],[b for _,b in o],sum(b for _,b in o)
task("a24","`Message` holds lines separated by a line feed. Lines of the form `DATA,<channel>,<number>` carry a reading (decimal point always `.`); all other lines are to be skipped. Give the channels in `Channels`, the numbers in `Readings`, both in order, and the sum in `Total`.",[("Message",S)],[("Channels",A(S)),("Readings",A(D)),("Total",D)],par,("HELLO\nDATA,AI0,1.5\nDATA,AI1,-0.25\nEND",),("",))

# the second set: constructs of LabVIEW, not only computations
import struct,cmath,math,datetime,zlib
F="Use %s for it; that is part of the task. "
task("b01",F%"a queue of a cluster (string Command, double Value) with a producer loop and a parallel consumer loop"+"The producer sends one element per entry of `Commands` with the value of the same index in `Values`, then one with the command `exit`. The consumer adds the value for `add`, subtracts it for `sub`, ignores others, and ends on `exit`. Give the `Result` (starts at 0) and `Handled`, the number of elements the consumer took from the queue including `exit`. Release the queue only after both loops are done.",[("Commands",A(S)),("Values",A(D))],[("Result",D),("Handled",I)],lambda c,v:(sum(x if k=="add" else -x if k=="sub" else 0 for k,x in zip(c,v)),len(c)+1),(["add","sub","nop","add"],[5.0,1.5,9.0,2.0]),([],[]))
task("b02",F%"LabVIEW's map data type (string to int32)"+"Count how often each string occurs in `Names`. `Keys` lists the different strings in the order of the map, `Counts` how often each occurs.",[("Names",A(S))],[("Keys",A(S)),("Counts",A(I))],lambda x:(sorted(set(x)),[x.count(k) for k in sorted(set(x))]),(["b","a","b","c","b","a"],),([],))
task("b03",F%"LabVIEW's set data type"+"`Common` holds the numbers occurring in both `A` and `B`, ascending and once each. `Only A` holds those in `A` but not in `B`, likewise.",[("A",A(I)),("B",A(I))],[("Common",A(I)),("Only A",A(I))],lambda a,b:(sorted(set(a)&set(b)),sorted(set(a)-set(b))),([5,1,3,3,9],[3,9,7]),([2,2],[]))
task("b04",F%"variant attributes"+"Store each `Values` element as an attribute named by the `Names` element of the same index on one variant (a later equal name overwrites). Then look up `Wanted`: `Value` is its value and `Found` true; 0 and false when missing. `Attributes` is the number of attributes stored.",[("Names",A(S)),("Values",A(D)),("Wanted",S)],[("Value",D),("Found",B),("Attributes",I)],lambda n,v,w:(dict(zip(n,v)).get(w,0.0),w in n,len(set(n))),(["x","y","x"],[1.0,2.0,3.0],"x"),(["x"],[1.5],"z"))
task("b05",F%"a text file in LabVIEW's temporary directory"+"Write the elements of `Lines` as lines to a new file (replacing one that exists), read it back line by line, delete the file. `Read Back` holds the lines without line ends, `Longest` the length of the longest one, `Exists After` tells whether the file is still there after deleting.",[("Lines",A(S))],[("Read Back",A(S)),("Longest",I),("Exists After",B)],lambda x:(x,max(map(len,x)),False),(["alpha","be","gamma ray"],),(["one"],))
task("b06",F%"a binary file in LabVIEW's temporary directory"+"Write `Samples` as double values in big-endian order without a prepended array size, read the whole file back, delete it. `Read Back` holds the values, `Bytes` the size of the file.",[("Samples",A(D))],[("Read Back",A(D)),("Bytes",I)],lambda x:(x,8*len(x)),([1.5,-2.25,1e10],),([3.0],))
task("b07",F%"the configuration file VIs of vi.lib"+"In an INI file in LabVIEW's temporary directory write section `Motor` with key `Speed` = `Speed` and key `Name` = `Name`, close it, open it again and read both keys and also the missing key `Gear` of the same section with the default 7. Delete the file at the end.",[("Speed",D),("Name",S)],[("Speed Read",D),("Name Read",S),("Gear",I)],lambda a,b:(a,b,7),(12.5,"Axis 1"),(-3.0,"Z"))
task("b08",F%"Flatten To JSON and Unflatten From JSON"+"Turn `Json`, an object with the members `id` (int32), `name` (string) and `limits` (array of doubles), into the outputs. An invalid text gives 0, an empty string, an empty array and `Valid` false.",[("Json",S)],[("Id",I),("Name",S),("Limits",A(D)),("Valid",B)],lambda t:(7,"Pump",[1.5,-2.0],True) if t[0]=="{" else (0,"",[],False),('{"id":7,"name":"Pump","limits":[1.5,-2]}',),("nonsense",))
task("b09",F%"an event structure with a dynamically registered user event carrying an int32"+"A first loop generates the event once per element of `Data`, in order, then a second user event `stop`. The loop with the event structure adds up the data and ends on `stop`. Give the `Sum` and `Events`, the number of data events handled. Register before generating.",[("Data",A(I))],[("Sum",I),("Events",I)],lambda x:(sum(x),len(x)),([4,-1,10],),([],))
task("b10",F%"a state machine in a While Loop whose state is an enum of the items Init, Work, Done (a shift register and a case structure)"+"Init sets the accumulator to `Start`. Work halves it when even, else computes 3*n+1, and counts the step, staying in Work until the accumulator is 1. Done ends the loop. Give `Steps` and `Peak`, the largest value the accumulator had.",[("Start",I)],[("Steps",I),("Peak",I)],lambda n:(lambda q:(len(q)-1,max(q)))((lambda f:f(f,n))(lambda f,k:[k] if k==1 else [k]+f(f,k//2 if k%2==0 else 3*k+1))),(6,),(1,))
task("b11",F%"a feedback node"+"First-order low-pass over `Input`: y = y_before + `Alpha` * (x - y_before), y starts at 0 at every run of the VI. `Output` holds all y.",[("Input",A(D)),("Alpha",D)],[("Output",A(D))],lambda x,a:((lambda r:[r.append(r[-1]+a*(v-r[-1])) or r[-1] for v in x])([0.0]),),([1.0,1.0,0.0,4.0],0.5),([2.0],0.25))
task("b12",F%"In Place Element structures"+"In the array of clusters `Channels` (string Name, double Gain, int32 Count) multiply Gain of the element at `Index` by `Factor` and add 1 to its Count. Everything else stays. `Result` is the array flattened into three arrays `Names`, `Gains`, `Counts`.",[("Channels","array{cluster{string.Name,double.Gain,int32.Count}}"),("Index",I),("Factor",D)],[("Names",A(S)),("Gains",A(D)),("Counts",A(I))],lambda c,i,f:([x[0] for x in c],[x[1]*(f if k==i else 1) for k,x in enumerate(c)],[x[2]+(k==i) for k,x in enumerate(c)]),([["a",1.5,0],["b",2.0,4]],1,3.0),([["q",1.0,1]],0,-1.0))
task("b13",F%"a data value reference"+"Create one for the double array `Data`, reverse the array in place through an In Place Element structure, add `Offset` to every element through a second one, then delete the reference. `Result` is the data at the end.",[("Data",A(D)),("Offset",D)],[("Result",A(D))],lambda x,o:([v+o for v in x[::-1]],),([1.0,2.0,3.5],10.0),([],1.0))
def tele(b):
    if len(b)<4 or b[0]!=0xAA or sum(b[:-1])%256!=b[-1]: return 0,0.0,False
    p=bytes(b[1:-1]); return struct.unpack(">H",p[:2])[0],struct.unpack(">f",p[2:6])[0],True
_t=[0xAA,1,2]+list(struct.pack(">f",2.5)); _t.append(sum(_t)%256)
task("b14",F%"Unflatten From String or Type Cast"+"A telegram in `Bytes`: 0xAA, uint16 id (big-endian), single value (big-endian), checksum = sum of all bytes before it modulo 256; 8 bytes in total. When length, first byte and checksum are right give `Id`, `Value` and `Ok` true, else 0, 0 and false.",[("Bytes",A("uint8"))],[("Id",I),("Value",D),("Ok",B)],tele,(_t,),(_t[:-1]+[0],))
task("b15",F%"timestamps"+"`Seconds` counts from 1904-01-01 00:00:00 UTC. Give `Iso`, that moment in UTC as YYYY-MM-DDTHH:MM:SSZ whatever the computer's time zone, and `Day Of Week` with 1 for Sunday to 7 for Saturday.",[("Seconds",D)],[("Iso",S),("Day Of Week",I)],lambda s:(lambda d:(d.strftime("%Y-%m-%dT%H:%M:%SZ"),(d.weekday()+1)%7+1))(datetime.datetime(1904,1,1)+datetime.timedelta(seconds=s)),(3900000000.0,),(0.0,))
task("b16",F%"complex numbers"+"Series circuit of `R` (ohm), `L` (henry), `C` (farad) at `Frequency` (hertz): Z = R + j(wL - 1/(wC)), w = 2*pi*f. Give `Magnitude` and `Phase` of Z, the phase in degrees.",[("R",D),("L",D),("C",D),("Frequency",D)],[("Magnitude",D),("Phase",D)],lambda r,l,c,f:(lambda z:(abs(z),math.degrees(cmath.phase(z))))(complex(r,2*math.pi*f*l-1/(2*math.pi*f*c))),(10.0,0.01,1e-5,1000.0),(5.0,0.001,1e-6,100.0))
task("b17",F%"a waveform"+"Build a waveform from `Samples` with `dt`, t0 at its default. Then take the part starting at sample `Start` with `Length` samples as a new waveform and get its components: `Part`, the time step `Step`, and `T0 Shift`, by how many seconds the t0 of the part is later than that of the whole one (it has to be Start * dt).",[("Samples",A(D)),("dt",D),("Start",I),("Length",I)],[("Part",A(D)),("Step",D),("T0 Shift",D)],lambda x,d,s,n:(x[s:s+n],d,s*d),([0.0,1.0,4.0,9.0,16.0],0.5,2,2),([5.0,6.0],0.25,0,2))
task("b18",F%"Search and Replace Pattern or Match Regular Expression"+"In `Text` replace every number (digits, no sign, no decimals) by the number multiplied by `Factor`; the rest stays. Give the `Result` and `Replaced`, how many numbers there were.",[("Text",S),("Factor",I)],[("Result",S),("Replaced",I)],lambda t,f:(re.sub(r"\d+",lambda m:str(int(m.group())*f),t),len(re.findall(r"\d+",t))),("a10b 7; x",3),("none",2))
def errs(c):
    n=next((x for x in c if x),0); return n!=0,n,sum(x!=0 for x in c)
task("b19",F%"Merge Errors and error clusters in a loop"+"For each code in `Codes` make an error cluster (status true when the code is not 0). `Status` and `Code` are those of the first error in order, `Failed` counts the codes other than 0. The loop goes through all codes.",[("Codes",A(I))],[("Status",B),("Code",I),("Failed",I)],errs,([0,0,5003,0,7],),([0],))
task("b20",F%"property nodes on control references"+"The VI has an additional string control `Field`. Set through its reference the property Disabled to 2 (disabled and grayed), read it back into `State Before`, then to 0 and read again into `State After`; also read its label text into `Label`, and write `New Text` into it through its Value property and read the value from the control terminal or reference into `Field Value`.",[("New Text",S)],[("State Before",I),("State After",I),("Label",S),("Field Value",S)],lambda t:(2,0,"Field",t),("hello",),("",))
def runs(x):
    r=sorted(x,key=lambda c:(c[1],c[0])); return [c[0] for c in r],[c[1] for c in r]
task("b21",F%"an array of clusters sorted with Sort 1D Array"+"Sort `Items` (string Name, int32 Priority) by Priority ascending, those with equal priority by Name. Give `Names` and `Priorities` in that order.",[("Items","array{cluster{string.Name,int32.Priority}}")],[("Names",A(S)),("Priorities",A(I))],runs,([["z",2],["b",1],["a",2]],),([["only",-5]],))
task("b22",F%"a notifier or a semaphore between two parallel loops"+"The first loop sends the running sum of `Data` element by element but the second one only needs the last: after the first loop is done, wait for the notification with a timeout and give its value in `Last`; `Timed Out` tells whether none came (100 ms), then `Last` is 0.",[("Data",A(D))],[("Last",D),("Timed Out",B)],lambda x:(sum(x),not x),([1.0,2.5,3.0],),([],))
task("b23",F%"the analysis VIs (Linear Fit) or a closed form of your own"+"Least squares line through the points `X`, `Y`: `Slope`, `Intercept` and `Max Residual`, the largest absolute difference between Y and the line.",[("X",A(D)),("Y",A(D))],[("Slope",D),("Intercept",D),("Max Residual",D)],lambda x,y:(lambda n,mx,my:(lambda m:(m,my-m*mx,max(abs(b-(my+m*(a-mx))) for a,b in zip(x,y))))(sum((a-mx)*(b-my) for a,b in zip(x,y))/sum((a-mx)**2 for a in x)))(len(x),sum(x)/len(x),sum(y)/len(y)),([0.0,1.0,2.0,3.0],[1.0,3.0,4.0,8.0]),([1.0,2.0],[5.0,3.0]))
def tr(m): return [list(c) for c in zip(*m)],[c[-1]-c[0] for c in zip(*m)]
task("b24",F%"conditional and concatenating output tunnels"+"`Blocks` has one row per block, 0 marks an unused element. `Flat` holds all elements other than 0, row by row; `Row Sizes` how many each row has, but only for rows that have any.",[("Blocks","array.2{int32}")],[("Flat",A(I)),("Row Sizes",A(I))],lambda m:([v for r in m for v in r if v],[n for n in (sum(v!=0 for v in r) for r in m) if n]),([[1,0,2],[0,0,0],[3,4,5]],),([[0]],))

enc=lambda s:"".join("\\%02X"%ord(c) if c in "\\,:[]{}" else c for c in s)
def lit(v):
    if isinstance(v,bool): return "true" if v else "false"
    if isinstance(v,(list,tuple)): return "[%s]"%",".join(map(lit,v))
    return enc(v) if isinstance(v,str) else repr(v)
def spec():
    o=[]
    for n,x,i,u,_,_s in T: o.append("### %s\n\n%s\n\nControls: %s\nIndicators: %s\n"%(n,x,"; ".join("`%s` (%s)"%p for p in i),"; ".join("`%s` (%s)"%p for p in u)))
    return "\n".join(o)
def build(docs,out):
    os.makedirs(out,exist_ok=True); exp={}; bad={}
    for n,x,i,u,fn,sets in T:
        p=os.path.join(docs,n+".xml")
        if not os.path.exists(p): bad[n]="no document"; continue
        raw=open(p,encoding="utf-8-sig").read()
        try: r=ET.fromstring(raw)
        except ET.ParseError as e: bad[n]="not XML: %s"%e; continue
        c={e.get("_name"):e for e in r.iter("Control")}; d={e.get("_name"):e for e in r.iter("Indicator")}
        m=[k for k,_ in i if k not in c]+[k for k,_ in u if k not in d]
        if m: bad[n]="lacks %s"%m; continue
        for k,vals in enumerate(sets,1):
            for (nm,_),v in zip(i,vals): c[nm].set("value",lit(v))
            tail="\n".join(re.findall(r"<\?lvmcp.*?\?>",raw[raw.rfind("</VI>"):])); q="s%s_%d"%(n,k); r.set("_name",q+".vi")
            open(os.path.join(out,q+".xml"),"w",encoding="utf-8").write(ET.tostring(r,encoding="unicode")+"\n"+tail)
            exp[q]={"outputs":{a:{"value":w,"type":t,"from":n} for (a,t),w in zip(u,fn(*vals))},"used":[n]}
    json.dump(exp,open(os.path.join(out,"expected.json"),"w")); json.dump(bad,open(os.path.join(out,"bad.json"),"w")); print(len(exp),"VIs from",len(exp)//2,"documents;",bad)
def near(a,b):
    if isinstance(b,(list,tuple)): return isinstance(a,list) and len(a)==len(b) and all(map(near,a,b))
    if isinstance(b,(str,bool)): return type(a)==type(b) and a==b
    return isinstance(a,(int,float)) and not isinstance(a,bool) and abs(a-b)<=1e-9*max(1,abs(b))
def score(docs,out):
    J=lambda f:json.load(open(os.path.join(out,f))) if os.path.exists(os.path.join(out,f)) else {}
    e,a,b,c=J("expected.json"),J("actual.json"),J("bad.json"),J("composed.json").get("refused",{}); tot=collections.Counter()
    for n,*_ in T:
        v=[]
        if n in b: v=[b[n]]; k="no document"
        elif any(q.startswith("s"+n+"_") for q in c): v=[str(next(c[q] for q in c if q.startswith("s"+n+"_")))]; k="refused"
        else:
            st=[a.get("s%s_%d"%(n,i),{}) for i in (1,2)]
            if any(s.get("state")!="ran" for s in st): k=str([s.get("state") for s in st]) if {s.get("state") for s in st}!={"broken"} else "broken"
            else:
                for i,s in enumerate(st,1):
                    for o,w in e["s%s_%d"%(n,i)]["outputs"].items():
                        if not near(s["outputs"].get(o),w["value"]): v.append("set %d %s: wanted %r, got %r"%(i,o,w["value"],s["outputs"].get(o)))
                k="wrong" if v else "right"
        if b.get(n)=="no document": continue
        tot[k]+=1; print(n,k,"| "+" | ".join(v)[:420] if v else "")
    print(dict(tot))
if __name__=="__main__":
    a=sys.argv
    if a[1]=="spec": open(a[2],"w",encoding="utf-8").write(spec())
    else: {"build":build,"score":score}[a[1]](a[2],a[3])
