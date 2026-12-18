"""Emit the VI Scripting worker for a single verified library call."""
from native_wiring_graph import (
    ERROR, Graph, and_, boolean, cast, close, finish, first_error, index_named,
    invoke, member, no_error, not_, number, op, or_, path, read, require, string, valid,
)


def open_vi(g,s,app,vi_path):
    result=g.node("Open VI Reference",{"application reference (local)":app,"vi path":vi_path,"error in (no error)":s["error"]},
                  ["vi reference","error out"])
    s["error"]=first_error(g,s["error"],result["error out"])
    return result["vi reference"],s


def panel_terms(g,s,panel,names):
    info,s=read(g,s,"Panel",panel,["Controls[]"])
    state={"error":s["error"],"diagnostics":s["diagnostics"]}
    for i,_ in enumerate(names):
        state[f"terminal{i}"]=g.constant("ref{LV.Terminal}","")
        state[f"control{i}"]=g.constant("ref{LV.Control}","")
        state[f"count{i}"]=number(g,0)
    def scan(d,ref,row,_):
        p,row=read(d,row,"Control",ref,["Label.Text","Terminal"])
        for i,label in enumerate(names):
            def match(c,v,i=i):
                v[f"terminal{i}"]=p["Terminal"]
                v[f"control{i}"]=ref
                v[f"count{i}"]=c.add(v[f"count{i}"],number(c,1))
                return v
            row=d.branch(d.equal(p["Label.Text"],string(d,label)),row,match,lambda _,v:v)
        return row
    result=g.each(info["Controls[]"],state,scan)
    s.update(error=result["error"],diagnostics=result["diagnostics"])
    for i,label in enumerate(names):
        s=require(g,s,g.equal(result[f"count{i}"],number(g,1)),"Expected exactly one panel label "+label)
    return {label:(result[f"terminal{i}"],result[f"control{i}"]) for i,label in enumerate(names)},s


def caller_typedef(g,s,control):
    info,s=read(g,s,"Control",control,["Is Typedef?"])
    s["caller typedef path"]=string(g,"")
    def linked(child,row):
        props,row=read(child,row,"Control",control,["Typedef:Path"])
        row["caller typedef path"]=op(child,"Path To String",{"path":props["Typedef:Path"]},"string")
        return row
    kind=info["Is Typedef?"]
    return kind,g.branch(not_(g,g.equal(kind,number(g,0))),s,linked,lambda _,row:row)


def emit(output, *, qualified_callee, ports, typedef_label, typedef_kind):
    g=Graph()
    s={"error":g.control("error in",ERROR,"[false,0,]"),"diagnostics":g.constant("array{string}","[]")}
    keys=("project","caller","callee","library","typedef")
    expected={key:path(g,g.control(key+" path","string","")) for key in keys}
    apply=g.control("place and wire","bool","false")
    p,s=read(g,s,"Application","",["Project:Active Project"])
    project=p["Project:Active Project"]
    active,s=read(g,s,"Project",project,["Path","Application"])
    app=active["Application"]
    s=require(g,s,g.equal(active["Path"],expected["project"]),"Expected exact active project")
    caller,s=open_vi(g,s,app,expected["caller"])
    callee,s=open_vi(g,s,app,expected["callee"])
    c,s=read(g,s,"VI",caller,["Path","OwningApp","Execution:State","Modifications:User Changes","Block Diagram","Front Panel"])
    d,s=read(g,s,"VI",callee,["Path","OwningApp","Name","Library","Front Panel"])
    s=require(g,s,and_(g,g.equal(c["Path"],expected["caller"]),g.equal(c["OwningApp"],app)),
              "Expected caller path and project Application")
    s=require(g,s,and_(g,g.equal(d["Path"],expected["callee"]),g.equal(d["OwningApp"],app)),
              "Expected callee path and project Application")
    s=require(g,s,g.equal(d["Name"],string(g,qualified_callee)),"Unexpected native qualified callee name")
    s=require(g,s,not_(g,and_(g,apply,c["Modifications:User Changes"])),"Caller has unsaved user changes")
    state=c["Execution:State"]
    s=require(g,s,or_(g,g.equal(state,number(g,0)),g.equal(state,number(g,1))),"Caller is running or reserved")
    lib,s=read(g,s,"Library",d["Library"],["Path"])
    s=require(g,s,g.equal(lib["Path"],expected["library"]),"Unexpected native owning library")
    setup,s=panel_terms(g,s,d["Front Panel"],[typedef_label])
    typedef,s=read(g,s,"Control",setup[typedef_label][1],["Is Typedef?","Typedef:Path"])
    s=require(g,s,and_(g,g.equal(typedef["Is Typedef?"],number(g,typedef_kind)),g.equal(typedef["Typedef:Path"],expected["typedef"])),
              "Expected exact linked typedef on "+typedef_label)
    for name,net in [("observed project path",active["Path"]),("observed caller path",c["Path"]),
                     ("resolved callee path",d["Path"]),("resolved library path",lib["Path"]),("resolved typedef path",typedef["Typedef:Path"])]:
        g.indicator(name,"string",op(g,"Path To String",{"path":net},"string"))
    g.indicator("qualified callee name","string",d["Name"])
    g.indicator("typedef kind","uint32",typedef["Is Typedef?"])

    bd=c["Block Diagram"]
    found,s=read(g,s,"Diagram",bd,["SubVIs[]"])
    initial=g.size(found["SubVIs[]"])
    g.indicator("initial subvi count","int32",initial)
    s=require(g,s,or_(g,and_(g,apply,g.equal(initial,number(g,0))),
                      and_(g,not_(g,apply),g.equal(initial,number(g,1)))),"Expected zero subVIs for place or one for inspect")
    def place(child,row):
        placed=child.node("New VI Object",{
            "owner refnum":bd,"style":child.constant("variant",""),
            "position/next to":child.constant("cluster{int16.Horizontal,int16.Vertical}","[180,85]"),
            "error in (no error)":row["error"],"vi object class":child.constant("ref{LV.SubVI}",""),
            "auto wire? (F)":boolean(child,False),"path":expected["callee"]},["object refnum","error out"])
        row["error"]=first_error(child,row["error"],placed["error out"])
        return row
    s=g.branch(and_(g,apply,no_error(g,s["error"])),s,place,lambda _,x:x)
    found,s=read(g,s,"Diagram",bd,["SubVIs[]"])
    count=g.size(found["SubVIs[]"])
    g.indicator("final subvi count","int32",count)
    s=require(g,s,g.equal(count,number(g,1)),"Expected exactly one native placed SubVI")
    call,s=cast(g,s,g.index(found["SubVIs[]"],number(g,0)),"SubVI")
    call_info,s=read(g,s,"SubVI",call,["VI Path","Terminals[]","Bad SubVI Linkage"])
    s=require(g,s,and_(g,g.equal(call_info["VI Path"],expected["callee"]),not_(g,call_info["Bad SubVI Linkage"])),
              "Placed SubVI has wrong path or broken linkage")

    callers,s=panel_terms(g,s,c["Front Panel"],[label for label,_ in ports])
    s=g.branch(and_(g,apply,no_error(g,s["error"])),s,
               lambda child,row:invoke(child,row,"Control","Replace",callers[typedef_label][1],{"Path":expected["typedef"]}),
               lambda _,row:row)
    callers,s=panel_terms(g,s,c["Front Panel"],[label for label,_ in ports])
    kind,s=caller_typedef(g,s,callers[typedef_label][1])
    g.indicator("caller typedef kind","uint32",kind)
    g.indicator("caller typedef path","string",s["caller typedef path"])
    same=g.equal(path(g,s["caller typedef path"]),expected["typedef"])
    linked=and_(g,g.equal(kind,number(g,typedef_kind)),same)
    s=require(g,s,linked,"Native caller must link the exact typedef on "+typedef_label)
    pairs=[]
    for label,is_input in ports:
        term,s=index_named(g,s,call_info["Terminals[]"],label)
        first,second=(callers[label][0],term) if is_input else (term,callers[label][0])
        src,s=read(g,s,"Terminal",first,["Is Source?"])
        sink,s=read(g,s,"Terminal",second,["Is Source?","Connected Wire"])
        s=require(g,s,and_(g,src["Is Source?"],not_(g,sink["Is Source?"])),"Invalid direction "+label)
        s=require(g,s,or_(g,not_(g,apply),not_(g,valid(g,sink["Connected Wire"]))),"Sink already wired "+label)
        pairs.append((label,first,second))
    def wire(child,row):
        for _,first,second in pairs:
            row=invoke(child,row,"Terminal","Connect Wire",second,{"Wire Source":first,"Auto Route? (F)":boolean(child,False)})
        return row
    s=g.branch(and_(g,apply,no_error(g,s["error"])),s,wire,lambda _,x:x)
    g.indicator("connect outcome",ERROR,s["error"])
    s["verified"]=number(g,0)
    for label,first,second in pairs:
        link,s=read(g,s,"Terminal",second,["Connected Wire","Coercion Dot?"])
        info,s=read(g,s,"Wire",link["Connected Wire"],["Terminals[]","Is Broken?"])
        endpoints=and_(g,member(g,info["Terminals[]"],first),member(g,info["Terminals[]"],second))
        if label==typedef_label:
            g.indicator("settings coercion", "bool",link["Coercion Dot?"])
            g.indicator("settings wire broken","bool",info["Is Broken?"])
            g.indicator("settings exact native endpoints","bool",endpoints)
        good=and_(g,and_(g,endpoints,not_(g,info["Is Broken?"])),not_(g,link["Coercion Dot?"]))
        s=require(g,s,good,"Expected intact native wire "+label)
        s["verified"]=g.add(s["verified"],op(g,"Select",{"s":good,"t":number(g,1),"f":number(g,0)},"s? t:f"))
    g.indicator("verified edges","int32",s["verified"])
    s=close(g,s,callee)
    s=close(g,s,d["Library"])
    s=close(g,s,c["OwningApp"])
    s["changed"]=apply
    data=finish(output.stem,g,s,caller,apply,(d["OwningApp"],app,project))
    with output.open("x",encoding="utf-8") as handle:
        handle.write(data)
