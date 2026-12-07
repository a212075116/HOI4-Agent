'use strict';
const checks={"title":{"rva":18926816,"bytes":"48895c24084889742410574883ec60498bf0488bda488bf933c03981c4030000"},"description":{"rva":18926080,"bytes":"48895c24084889742410574883ec60498bf0488bda488bf933c03981dc030000"},"option_text":{"rva":22892272,"bytes":"48895c2408574883ec50498bf8488bda488d917801000048837a180f7603488b"},"option_effects":{"rva":22892144,"bytes":"40534883ec50488bda4881c120010000488b014533c9488d542428ff50409048"},"option_check":{"rva":22892416,"bytes":"80b9f501000000740c443881f4010000740332c0c34881c198010000488b0148"},"window_choose":{"rva":19690880,"bytes":"48895c24084889742410574883ec30488bfa488bd9803dfd5a11020074544883"},"free":{"rva":35844192,"bytes":"e99bfb3900cccccccccccccccccccccc33c048890148894108488bc1c3cccccc"}};
const module=Process.getModuleByName('hoi4.exe');
const base=module.base;
const kernel=Process.getModuleByName('kernel32.dll');
const openMapping=new NativeFunction(kernel.getExportByName('OpenFileMappingW'),'pointer',['uint','int','pointer']);
const mapView=new NativeFunction(kernel.getExportByName('MapViewOfFile'),'pointer',['pointer','uint','uint','uint','size_t']);
const ticks=new NativeFunction(kernel.getExportByName('GetTickCount64'),'uint64',[]);
const mappingName=Memory.allocUtf16String('Local\\HOI4-Agent-Bridge-observation-v3-'+Process.id);
const mappingHandle=openMapping(4,0,mappingName);
if(mappingHandle.isNull())throw new Error('OBSERVATION_MAPPING_UNAVAILABLE');
const mapping=mapView(mappingHandle,4,0,0,120);
if(mapping.isNull())throw new Error('OBSERVATION_VIEW_UNAVAILABLE');
function hexAt(address,n){return Array.from(new Uint8Array(address.readByteArray(n))).map(x=>x.toString(16).padStart(2,'0')).join('');}
for(const item of Object.values(checks))if(hexAt(base.add(item.rva),32)!==item.bytes)throw new Error('NATIVE_FINGERPRINT_MISMATCH');
const title=new NativeFunction(base.add(checks.title.rva),'pointer',['pointer','pointer','pointer']);
const description=new NativeFunction(base.add(checks.description.rva),'pointer',['pointer','pointer','pointer']);
const optionText=new NativeFunction(base.add(checks.option_text.rva),'pointer',['pointer','pointer','pointer']);
const optionEffects=new NativeFunction(base.add(checks.option_effects.rva),'pointer',['pointer','pointer','pointer']);
const optionCheck=new NativeFunction(base.add(checks.option_check.rva),'uint8',['pointer','pointer','uint8']);
const chooseWindow=new NativeFunction(base.add(checks.window_choose.rva),'void',['pointer','pointer']);
const engineFree=new NativeFunction(base.add(checks.free.rva),'void',['pointer','uint64']);
function snapshot(req){
 const seq=mapping.readU32();if(seq&1)throw new Error('SNAPSHOT_BUSY');
 if(mapping.add(8).readU32()!==0x314f4148||mapping.add(12).readU32()!==3||mapping.add(16).readU32()!==112||mapping.add(20).readU32()!==Process.id)throw new Error('SNAPSHOT_PROTOCOL');
 const instance=mapping.add(24).readU64().toString(),published=mapping.add(40).readU64().toNumber();
 const tid=mapping.add(48).readU32(),flags=mapping.add(52).readU32(),raw=mapping.add(64).readS32(),country=mapping.add(84).readU32();
 const world=mapping.add(96).readU64().toString(),paused=mapping.add(104).readU32(),revision=mapping.add(112).readU64().toString();
 if(mapping.readU32()!==seq || ticks().toNumber()-published>2000)throw new Error('SNAPSHOT_STALE');
 if(instance!==req.instance||world!==req.world||revision!==req.revision||tid!==req.thread||tid!==Process.getCurrentThreadId())throw new Error('SESSION_WORLD_OR_REVISION_CHANGED');
 if((flags&62)!==62 || paused!==1 || !country)throw new Error('SINGLEPLAYER_PAUSED_CONTEXT_REQUIRED');
 const state=base.add(0x33dd6b0).readPointer(),app=base.add(0x33ddb08).readPointer();
 if(state.isNull()||app.isNull()||!state.readPointer().equals(base.add(0x279f168))||!app.readPointer().equals(base.add(0x29e58d8))||state.add(0x468).readS32()!==raw)throw new Error('LIVE_WORLD_CHANGED');
 return {instance,world,revision,raw,country,state,app};
}
function nativeText(fn,item,scope){
 const value=Memory.alloc(32);value.writeByteArray(new Uint8Array(32));fn(item,value,scope);
 const size=value.add(16).readU64().toNumber(),cap=value.add(24).readU64().toNumber();
 if(size>65536||cap<size||cap>1048576)throw new Error('NATIVE_TEXT_INVALID');
 let data=cap<=15?value:value.readPointer();if(size&&data.isNull())throw new Error('NATIVE_TEXT_NULL');
 let text=size?data.readUtf8String(size):'';
 if(cap>15){let bytes=cap+1;if(bytes>=0x1000){const allocation=data.sub(8).readPointer();const delta=data.sub(allocation).toInt32();if(delta<8||delta>0x27)throw new Error('NATIVE_TEXT_ALLOCATION_INVALID');data=allocation;bytes+=0x27;}engineFree(data,bytes);}
 return text;
}
function events(snap){
 const data=snap.state.add(0x560).readPointer(),cap=snap.state.add(0x568).readU32(),count=snap.state.add(0x56c).readU32();
 if(count>1024||cap<count||(count&&data.isNull()))throw new Error('EVENT_QUEUE_INVALID');
 const rows=[],ids=new Set();
 for(let i=0;i<count;i++){
  const at=data.add(i*0x38),id=at.readU32(),event=at.add(8).readPointer(),scope=at.add(16).readPointer();
  if(!id||ids.has(id)||event.isNull()||scope.isNull()||!event.readPointer().equals(base.add(0x2a16008)))throw new Error('EVENT_ROW_INVALID');ids.add(id);
  const country=scope.add(8).readU32();if(!country)throw new Error('EVENT_SCOPE_UNAVAILABLE');if(country!==snap.country)continue;
  const options=event.add(0x368).readPointer(),n=event.add(0x374).readU32();if(!n||n>128||options.isNull())throw new Error('EVENT_OPTIONS_INVALID');
  rows.push({id,event,scope,options,count:n});
 }
 return rows;
}
function readOption(row,index){
 if(index<0||index>=row.count)throw new Error('OPTION_INDEX_INVALID');
 const option=row.options.add(index*8).readPointer();
 if(option.isNull()||!option.readPointer().equals(base.add(0x2a15f68))||option.add(0x1f0).readU32()!==index)throw new Error('OPTION_IDENTITY_INVALID');
 const allowed=optionCheck(option,row.scope,1);if(allowed!==0&&allowed!==1)throw new Error('OPTION_ELIGIBILITY_INVALID');
 return {option,allowed:allowed===1};
}
function inspect(snap){
 const rows=events(snap),out=[];
 for(const row of rows){
  const item={id:row.id,requires_choice:true,title:nativeText(title,row.event,row.scope),description:nativeText(description,row.event,row.scope),option_scope:'original_ui_visible_only',options:[]};
  for(let i=0;i<row.count;i++){const o=readOption(row,i);if(!o.allowed)continue;item.options.push({index:i,can_select:true,text:nativeText(optionText,o.option,row.scope),effects_text:nativeText(optionEffects,o.option,row.scope)});}
  out.push(item);
 }
 return {available:true,complete:true,country_id:snap.country,pending_count:out.length,scope:'pending_native_direct_country_choices',events:out};
}
function choose(snap,id,index,deadline){
 if(!Number.isInteger(id)||id<=0||!Number.isInteger(index)||index<0||index>=128)throw new Error('EVENT_REQUEST_INVALID');
 const row=events(snap).find(x=>x.id===id);if(!row)throw new Error('EVENT_NOT_PENDING');
 const o=readOption(row,index);if(!o.allowed)throw new Error('OPTION_NOT_ALLOWED');
 const gui=snap.app.add(0x4f8).readPointer();if(gui.isNull()||!gui.readPointer().equals(base.add(0x29c7580)))throw new Error('GAME_GUI_INVALID');
 const items=gui.add(0xd48).readPointer(),cap=gui.add(0xd50).readU32(),count=gui.add(0xd54).readU32();
 if(count>4096||cap<count||(count&&items.isNull()))throw new Error('EVENT_WINDOWS_INVALID');
 let target=null;
 for(let i=0;i<count;i++){
  const observer=items.add(i*8).readPointer();if(observer.isNull()||!observer.readPointer().equals(base.add(0x2a20858)))continue;
  const w=observer.sub(0x28);if(!w.readPointer().equals(base.add(0x2a20830))||!w.add(0x58).readPointer().equals(snap.app))throw new Error('EVENT_WINDOW_INVALID');
  if(w.add(0x60).readU32()===id&&w.add(0x80).readU32()===snap.country&&w.add(0x68).readPointer().equals(row.event)&&w.add(0x338).readU8()===1){if(target!==null)throw new Error('EVENT_WINDOW_AMBIGUOUS');target=w;}
 }
 if(target===null)throw new Error('EVENT_WINDOW_NOT_FOUND');
 const again=snapshot({instance:snap.instance,world:snap.world,revision:snap.revision,thread:Process.getCurrentThreadId()});
 if(again.raw!==snap.raw)throw new Error('WORLD_CHANGED_BEFORE_CHOICE');
 if(ticks().toNumber()>deadline)throw new Error('REQUEST_EXPIRED');
 const payload=Memory.alloc(16);payload.writePointer(ptr(0));payload.add(8).writePointer(o.option);
 chooseWindow(target,payload);
 if(target.add(0x338).readU8()!==0)throw new Error('NATIVE_WINDOW_NOT_CLOSED');
 return {event_id:id,option_index:index,original_window_handler_called:true,window_active_after:0,scope:'queued_once_not_yet_confirmed_removed'};
}
let pending=null,running=false;
function receive(){recv('request',message=>{if(pending!==null)send({kind:'result',request:message.payload.request,error:'BROKER_BUSY'});else pending=message.payload;receive();});}receive();
const user32=Process.getModuleByName('user32.dll');
Interceptor.attach(user32.getExportByName('PeekMessageW'),{onEnter(){
 if(running||pending===null||Process.getCurrentThreadId()!==pending.thread)return;
 const req=pending;pending=null;running=true;
 try{if(ticks().toNumber()>req.deadline)throw new Error('REQUEST_EXPIRED');const snap=snapshot(req);const value=req.operation==='events.observe'?inspect(snap):req.operation==='events.choose'?choose(snap,req.event_id,req.option_index,req.deadline):(()=>{throw new Error('OPERATION_NOT_ALLOWED');})();send({kind:'result',request:req.request,ok:true,value});}
 catch(e){send({kind:'result',request:req.request,ok:false,error:String(e)});}finally{running=false;}
}});
send({kind:'ready',pid:Process.id,scope:'typed_events_on_existing_game_thread'});
