import path from "node:path";
import {randomUUID} from "node:crypto";
import {stat} from "node:fs/promises";
import {setTimeout as delay} from "node:timers/promises";
import {privateDir,loadJson,home,root,slot,launch,backgroundTab,busyHint} from "./runtime.js";
import {runOptions,read,save,digest,taskOf,batchFiles,ledger,worker,message as errorText,fail,check} from "./control.js";
import {isDeepStrictEqual} from "node:util";
import {alive,withLease} from "./lease.js";
const resumable=["partial","paused","failed","interrupted"];
const terminal=new Set(["done","busy",...resumable]);
export function nextOperation(row,record) {
  if(record?.state==="receipt"&&record.verified!==false || record?.state==="removed" || row.state==="done")return "skip";
  if(record?.state==="needs_user"&&!row.clicked)return "prepare";
  if(record || row.clicked || row.state==="uncertain")return "recover";
  return "prepare";
}
const message=e=>errorText(e).slice(0,500);
const appliedPreferences=plan=>(plan?.rows||[]).filter(t=>Object.keys(t.applied).length).map(t=>({key:t.key,account:t.account,values:t.applied}));
function groupPreferences(entries){
  // 批次单组。按原序还原交错的偏好。
  const groups=[];
  for(const [index,{key,account,values}] of entries.entries()){
    const scope=key.slice(key.indexOf("-")+1);
    let group=groups.find(g=>g.scope===scope&&g.account===account&&isDeepStrictEqual(g.values,values));
    if(!group){
      group={profile:slot,scope,account,values,tasks:[]};
      groups.push(group);
    }
    group.tasks.push([index,key]);
  }
  return groups;
}
function browser(){
  let ctx,keeper;
  return {
    async get(visible=false){
      ctx??=await launch({visible});
      keeper=ctx.pages()[0]||await backgroundTab(ctx);
      return ctx;
    },
    async reset(close=false){
      if(!ctx)return;
      if(close){await ctx.close();ctx=null;}
      else for(const tab of ctx.pages())if(tab!==keeper)await tab.close().catch(()=>{});
    }
  };
}
function publicView(id,state,plan) {
  const targets=new Map(plan?.rows?.map(t=>[t.key,t]));
  const results=Object.entries(state.items||{}).map(([key,r])=>{
    const {receipt}=r,target=targets.get(key);
    let result=r.reason||receipt?.status||receipt?.state||"";
    if(r.state==="done" && receipt?.state==="receipt" && receipt.scheduleAt){
      result=receipt.verified===true && receipt.scheduledAt
        ? "已核实定时发布 · "+receipt.scheduledAt : "预约分钟待核实";
    }
    if(receipt?.location)result+=" · "+receipt.location;
    if(receipt?.note)result=(result?result+"；":"")+receipt.note;
    return {key,account:target?.account,scheduledAt:target?.at,action:receipt?.action||target?.action,state:r.state,result,next:r.next||""};
  });
  return {batchId:id,status:state.status,active:state.active,reason:state.reason,
    ...(resumable.includes(state.status)?{resumeCommand:"run --resume "+id}:{}),
    warnings:[...(plan?.warnings||[]),...(state.warnings||[])],preferences:appliedPreferences(plan),results};
}
async function batchState(files){
  const state=await read(files.state)||{status:"starting"};
  const owner=await read(files.owner);
  if(state.status==="starting" && !owner && Date.now()-(await stat(files.input)).mtimeMs>15000){
    state.status="interrupted";state.reason="任务尚未获得后台进程，使用 run --resume";
  }
  if(["running","login"].includes(state.status) && (!owner||Date.now()-owner.heartbeat>6000) && !await alive(owner)){
    state.status="interrupted";state.reason="后台进程已退出，使用 run --resume，已点击项只续查";
  }
  return state;
}
// 仅供增量显示，与执行无关。
async function progress(view,first){
  const file=path.join(root,"runs",view.batchId+"-progress.json");
  const counts={},marks={},results=[];
  try{
    const prior=first?null:await read(file);
    for(const r of view.results){
      counts[r.state]=(counts[r.state]||0)+1;
      marks[r.key]=digest(r);
      if(r.key===view.active && view.status==="login" ||
         marks[r.key]!==prior?.[r.key] && (prior?.[r.key] || r.state!=="pending" || r.result || r.next))results.push(r);
    }
    if(JSON.stringify(marks)!==JSON.stringify(prior)){
      await privateDir(path.dirname(file));
      await save(file,marks);
    }
    return {...view,delta:true,counts,results};
  }catch{return view;}
}
async function waitStatus(id,seconds,attempt){
  const files=batchFiles(id),end=Date.now()+seconds*1000;
  if(!await read(files.input))fail("找不到批次 "+id);
  for(;;){
    const state=await batchState(files),notice=attempt&&await read(files.file(attempt));
    const ready=(!attempt||notice)&&(terminal.has(state.status)||state.status==="login");
    if(ready||notice?.error||notice?.busy||Date.now()>=end){
      const result=publicView(id,state,await read(files.plan));
      if(notice?.error)return {...result,status:"failed",reason:notice.error};
      if(notice?.busy)return {...result,status:notice.same?result.status:"busy",reason:notice.message};
      return seconds&&!terminal.has(state.status)?progress(result,!!attempt):result;
    }
    await delay(Math.min(500,Math.max(1,end-Date.now())));
  }
}
async function start(id,mode,seconds){
  const attempt=randomUUID();
  await worker("batch-worker",id,mode,attempt);
  return waitStatus(id,seconds,attempt);
}
async function writeOnce(file,value) {
  try{await save(file,value,{exclusive:true});return true;}
  catch(e){if(e.code!=="EEXIST")throw e;await read(file);return false;}
}
const execute=async(...args)=>(await import("./item.js")).execute(...args);
async function runRows(files,state,mode,session,checkpoint){
  const {checkTiming,protectSources,makePlan}=await import("./plan.js");
  const input=await read(files.input);
  let plan=await read(files.plan),unsafe;
  if(plan){
    // 复核旧批空时间及群发意图。
    try{checkTiming(input);await protectSources(input);}catch(e){unsafe=e;}
  }else{
    await protectSources(input);
    const snapshot=await read(files.preferences);
    check(snapshot,"缺少原批偏好快照，请核实后再新建任务");
    plan=await makePlan(input,snapshot);
    for(const t of plan.rows)state.items[t.key]={session:randomUUID(),state:"pending"};
    await checkpoint();await save(files.plan,plan);
  }
  const logins=new Map(); // null 已切窗，文字为同号暂缓原因
  for(const t of plan.rows){
    const r=state.items[t.key],scope=JSON.stringify([t.platform,t.accountId]);
    const latest=async()=> (await ledger()).find(e=>e.session===r.session);
    let actionWindow=false,actionTried=false;
    const login=(message,next)=>{
      state.status="login";r.reason=message;r.next=next;
      return checkpoint();
    };
    const done=receipt=>{
      r.state="done";r.clicked=true;r.receipt=receipt||r.receipt;
      delete r.reason;delete r.next;
    };
    try{
      for(;;){
        const prior=await latest(),op=nextOperation(r,prior);
        if(op==="skip"){done(prior);break;}
        if(op==="prepare" && unsafe)throw unsafe;
        if(logins.get(scope)){r.state="needs_login";r.reason=logins.get(scope);r.next="resume";break;}
        if(actionWindow && op!=="prepare"){await session.reset(true);actionWindow=false;continue;}
        if(r.state==="needs_login"){
          r.state=op==="recover"?"uncertain":"pending";delete r.reason;delete r.next;
        }
        state.active=t.key;await checkpoint();
        try{
          const result=await execute(t,input,plan,{
            id:r.session,context:()=>session.get(actionWindow),recover:op==="recover",
            warn(warning,immediate){
              state.warnings??=[];
              if(plan.warnings.includes(warning)||state.warnings.includes(warning))return;
              state.warnings.push(warning);
              if(immediate)return checkpoint();
            },
            onQr:message=>login(message,"请在官网扫码"),
            onSubmit(){r.state="submitting";return checkpoint();}
          });
          if(result.next==="recover"||result.state==="uncertain"||result.verified===false)
            fail(result.reason||result.error||"已点击，待核实");
          const actual=await latest();
          check(actual?.state==="receipt","尚无作品管理或草稿回执");
          done(actual);break;
        }catch(e){
          if(mode!=="resume" || e.handoff?.status!=="needs_user")throw e;
          if(e.handoff.kind==="action_qr"){
            check(nextOperation(r,await latest())==="prepare","已点击发表，仅可续查");
            if(actionTried)throw e;
            await session.reset(true);
            actionTried=actionWindow=true;
            continue;
          }
          if(logins.has(scope)){
            e.message="登录态未能复用，请核对官网验证状态后续跑";
            throw e;
          }
          await session.reset(true);
          actionWindow=false;
          try{
            const ctx=await session.get(true);
            logins.set(scope,null);
            r.state="needs_login";await login(e.message,"请在官网验证");
            try{await (await import("./account.js")).verify(ctx,t.platform,taskOf(t).t.account,{login:true,photo:t.type==="photo"});}
            catch(err){err.handoff={status:"needs_user"};throw err;}
          }finally{await session.reset(true);}
          state.status="running";delete r.reason;delete r.next;
        }
      }
    }catch(e){
      const record=await latest();
      r.clicked=Boolean(record && record.state!=="needs_user")||r.clicked===true;
      if(e.handoff?.status==="needs_user"){
        if(e.handoff.kind!=="action_qr")logins.set(scope,"同账号暂停："+message(e));
        r.state="needs_login";r.next=r.clicked?"resume 只续查":"resume";
      }else {r.state=r.clicked?"uncertain":"failed";r.next=r.clicked?"query / resume 只续查":"修正后续接";}
      r.reason=message(e);
    }finally{
      await session.reset(actionWindow);
      state.status="running";delete state.active;await checkpoint();
    }
  }
  const entries=Object.values(state.items);
  state.status=entries.some(r=>r.state==="needs_login")?"paused":entries.every(r=>r.state==="done")?"done":"partial";
}
async function work(id,mode,attempt) {
  const files=batchFiles(id);
  if(!/^[0-9a-f-]{36}$/.test(attempt)||!["new","resume"].includes(mode))fail("批次启动参数无效");
  const notice=files.file(attempt);
  try {await withLease("profile",async owner=>{
    const state=await read(files.state)||{items:{}};
    if(state.status==="done" || mode==="new" && state.status && state.status!=="busy"){
      await save(notice,{attached:true});return;
    }
    const session=browser();
    let timer,pulse=Promise.resolve();
    const checkpoint=()=>save(files.state,state);
    try{
      await save(files.owner,owner);
      timer=setInterval(()=>{pulse=pulse.then(()=>save(files.owner,{...owner,heartbeat:Date.now()})).catch(()=>{});},2000);
      state.status="running";delete state.reason;await checkpoint();await save(notice,{started:true});
      try{await runRows(files,state,mode,session,checkpoint);}
      finally{await session.reset(true);}
    }catch(e){state.status="failed";state.reason=message(e);}
    finally{
      clearInterval(timer);await pulse;delete state.active;
      await checkpoint();await save(files.owner,{...owner,heartbeat:Date.now(),released:true});
    }
  });}catch(e){
    if(e.code!=="BUSY"){
      await writeOnce(files.state,{status:"failed",reason:message(e),items:{}});
      await save(notice,{error:message(e)});return;
    }
    const owner=await read(files.owner);
    const same=await alive(owner);
    if(!same)await writeOnce(files.state,{status:"busy",reason:busyHint,items:{}});
    await save(notice,{busy:true,same,message:same?e.message:busyHint});
  }
}
async function preview(input){
  const {protectSources,makePlan}=await import("./plan.js");
  await protectSources(input);
  const plan=await makePlan(input);
  return withLease("profile",async()=>{
    const session=browser(),results=[],warnings=[...plan.warnings];
    const warn=w=>{if(!warnings.includes(w))warnings.push(w);};
    try{
      for(const t of plan.rows){
        const row={key:t.key,account:t.account};
        try{
          const ready=await execute(t,input,plan,{id:randomUUID(),context:session.get,preview:true,warn});
          results.push({...row,state:"previewed",...ready});
        }catch(e){
          results.push({...row,state:e.handoff?.status==="needs_user"?"needs_login":"failed",reason:message(e)});
        }finally{await session.reset();}
      }
    }finally{await session.reset(true);}
    return {preview:true,warnings,preferences:appliedPreferences(plan),results};
  });
}
export const batchId=(input,group=slot)=>digest(group==="default"?input:[group,input]).slice(0,24);
export async function command(cmd,args,document){
  await privateDir(home);
  if(cmd==="query")return (await import("./query.js")).query(args);
  if(cmd==="batch-worker")return work(...args);
  const {options,seconds,compact}=runOptions(args);
  const view=await run(options,seconds,document,compact);
  if(compact)view.preferences=groupPreferences(view.preferences);
  return view;
}
async function run(options,seconds,document,compact){
  let [op,arg]=options;
  if(op==="--preview"){
    check(options.length===2,"run --preview 任务.json");
    return preview(document??await loadJson(arg));
  }
  if(op==="--status"||op==="--resume"){
    check(options.length===2,"请给出批次号");
    if(op==="--status")return waitStatus(arg,seconds);
    const current=await waitStatus(arg,0);
    if(current.status==="done")return current;
    const owner=await read(batchFiles(arg).owner);
    if(await alive(owner))return waitStatus(arg,seconds);
    return start(arg,"resume",seconds);
  }
  if(options.length!==1 || !op || op!=="-"&&op.startsWith("-"))fail("run 任务.json | run --preview 任务.json | run --status 批次 | run --resume 批次");
  const input=document??await loadJson(op),id=batchId(input),files=batchFiles(id);
  const {checkTiming,protectSources,preferenceSnapshot}=await import("./plan.js");
  const resolved=checkTiming(input);await protectSources(input);
  await privateDir(files.dir);
  if(!await read(files.preferences)&&!await read(files.input))await writeOnce(files.preferences,await preferenceSnapshot(input,resolved));
  const created=await writeOnce(files.input,input);
  const {effective=[]}=await read(files.preferences)||{};
  if(effective.length)process.stderr.write("本批实际采用的本机偏好 "+JSON.stringify(compact?groupPreferences(effective):effective)+"\n");
  if(!created){
    const current=await waitStatus(id,0);
    if(current.resumeCommand)return current;
  }
  return start(id,"new",seconds);
}
