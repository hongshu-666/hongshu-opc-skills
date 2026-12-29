import {privateDir,home,slot,launch,backgroundTab,busyHint,runOptions,read,save,digest,taskOf,
  batchFiles,submissionIndex,replace,worker,message as errorText,fail,check,alive,withProfile,
  randomUUID,stat,delay} from "./control.js";
import {isDeepStrictEqual} from "node:util";
const resumable=["partial","paused","failed","interrupted"];
const terminal=new Set(["done","busy",...resumable]);
const holder=async files=>(await read(files.state))?.lease??read(files.owner);
export function nextOperation(row,record) {
  if(record?.state==="receipt"&&record.verified!==false || record?.state==="removed" || row.state==="done")return "skip";
  if(record?.state==="needs_user"&&!row.clicked)return "prepare";
  return record||row.clicked||row.state==="uncertain"?"recover":"prepare";
}
const message=e=>errorText(e).slice(0,500);
const appliedPreferences=plan=>(plan?.rows||[]).flatMap(({key,account,applied:values})=>Object.keys(values||{}).length?[{key,account,values}]:[]);
function groupPreferences(entries){
  // 批次单组。按原序还原交错的偏好。
  const groups=[];
  for(const [index,{key,account,values}] of entries.entries()){
    const scope=key.slice(key.indexOf("-")+1);
    let group=groups.find(g=>g.scope===scope&&g.account===account&&isDeepStrictEqual(g.values,values));
    if(!group)groups.push(group={profile:slot,scope,account,values,tasks:[]});
    group.tasks.push([index,key]);
  }
  return groups;
}
// 全量和增量共用一遍结果投影，不记录跨会话游标。
function publicView(id,{status,active,reason,items={},warnings=[]},plan,delta,before){
  const targets=new Map(plan?.rows.map(t=>[t.key,t])),results=[],counts={};
  for(const [key,r] of Object.entries(items)){
    const {state,receipt:a,next=""}=r,t=targets.get(key),old=before?.[key];
    let result=r.reason||a?.status||a?.state||"";
    if(state==="done"&&a?.state==="receipt"&&a.scheduleAt)
      result=a.verified===true&&a.scheduledAt?"已核实定时发布 · "+a.scheduledAt:"预约分钟待核实";
    if(a?.location)result+=" · "+a.location;
    if(a?.note)result=result?result+"；"+a.note:a.note;
    if(delta){
      counts[state]=(counts[state]||0)+1;
      if(key!==active&&(isDeepStrictEqual(old,r)||!old&&state==="pending"&&!result&&!next))continue;
    }
    results.push({key,account:t?.account,scheduledAt:t?.at,action:a?.action||t?.action,state,result,next});
  }
  const view={batchId:id,status,active,reason,warnings:[...plan?.warnings||[],...warnings],preferences:appliedPreferences(plan),results};
  if(resumable.includes(status))view.resumeCommand="run --resume "+id;
  return delta?{...view,delta,counts}:view;
}
async function batchState({state,owner,input}){
  const value=await read(state)||{status:"starting"};
  const current=value.lease??await read(owner);
  let reason;
  if(value.status==="starting"&&!current&&Date.now()-(await stat(input)).mtimeMs>15000)
    reason="任务尚未获得后台进程，使用 run --resume";
  if(["running","login"].includes(value.status)&&!await alive(current))
    reason="后台进程已退出，使用 run --resume，已点击项只续查";
  return reason?{...value,status:"interrupted",reason}:value;
}
async function waitStatus(id,seconds,attempt){
  const files=batchFiles(id),end=Date.now()+seconds*1000;
  let first;
  if(!await read(files.input))fail("找不到批次 "+id);
  for(;;){
    const state=await batchState(files),notice=attempt&&await read(files.file(attempt));
    first??=state;
    const full=terminal.has(state.status)||!!(notice?.error||notice?.busy);
    if((!attempt||notice)&&(full||state.status==="login")||Date.now()>=end){
      const view=publicView(id,state,await read(files.plan),!!seconds&&!full,!attempt&&first.items);
      if(notice?.error)return {...view,status:"failed",reason:notice.error};
      if(notice?.busy)return {...view,status:notice.same?view.status:"busy",reason:notice.message};
      return view;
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
// 预览和执行共用计划、占位索引与浏览器。预览不进提交、续查和登录分支。
async function runRows(input,files,state,mode,checkpoint=async()=>{}){
  const preview=!files,results=[];
  let ctx,keeper;
  async function context(visible){
    if(ctx)return ctx;
    ctx=await launch({visible});
    keeper=ctx.pages()[0]||await backgroundTab(ctx);
    return ctx;
  }
  async function reset(close=true){
    if(!ctx)return;
    if(close){await ctx.close();ctx=null;}
    else for(const p of ctx.pages())if(p!==keeper)await p.close().catch(()=>{});
  }
  const {checkTiming,protectSources,makePlan}=await import("./plan.js");
  let plan=files&&await read(files.plan),unsafe;
  if(plan){
    // 复核旧批空时间及群发意图。
    try{checkTiming(input);await protectSources(input);}catch(e){unsafe=e;}
  }else{
    await protectSources(input);
    const snapshot=files&&await read(files.preferences);
    check(preview||snapshot,"缺少原批偏好快照，请核实后再新建任务");
    plan=await makePlan(input,snapshot);
    if(!preview){
      for(const t of plan.rows)state.items[t.key]={session:randomUUID(),state:"pending"};
      await checkpoint();await save(files.plan,plan);
    }
  }
  const book=await submissionIndex(),logins=new Map(),{execute}=await import("./item.js");
  const warn=(w,now)=>{
    const warnings=state.warnings??=[];
    if(plan.warnings.includes(w)||warnings.includes(w))return;
    warnings.push(w);
    if(now)return checkpoint();
  };
  async function run(t,r){
    const scope=t.platform+":"+t.accountId,id=preview?randomUUID():r.session;
    const latest=()=>!preview&&book.latest(id);
    function login(reason,next){
      state.status="login";
      Object.assign(r,{reason,next});
      return checkpoint();
    }
    let visible=false,tried=false;
    try{
      for(;;){
        const prior=latest(),op=nextOperation(r,prior),recover=op==="recover";
        if(op==="skip")return finish(r,prior);
        if(!recover&&unsafe)throw unsafe;
        if(logins.get(scope))return Object.assign(r,{state:"needs_login",reason:logins.get(scope),next:"resume"});
        if(visible&&recover){await reset();visible=false;}
        if(r.state==="needs_login"){
          r.state=recover?"uncertain":"pending";
          delete r.reason;delete r.next;
        }
        state.active=t.key;await checkpoint();
        try{
          const result=await execute(t,input,plan,{book,id,preview,recover,warn,context:()=>context(visible),
            onQr:msg=>login(msg,"请在官网扫码"),onSubmit(){r.state="submitting";return checkpoint();}});
          if(preview)return Object.assign(r,{state:"previewed"},result);
          if(result.next==="recover"||result.state==="uncertain"||result.verified===false)
            fail(result.reason||result.error||"已点击，待核实");
          const actual=latest();
          check(actual?.state==="receipt","尚无作品管理或草稿回执");
          return finish(r,actual);
        }catch(e){
          if(mode!=="resume"||e.handoff?.status!=="needs_user")throw e;
          await reset();
          visible=e.handoff.kind==="action_qr";
          if(visible){
            if(tried)throw e;
            check(nextOperation(r,latest())==="prepare","已点击发表，仅可续查");
            tried=true;
            continue;
          }
          if(logins.has(scope))throw Object.assign(e,{message:"登录态未能复用，请核对官网验证状态后续跑"});
          logins.set(scope,null);
          const {verify}=await import("./account.js");
          r.state="needs_login";await login(e.message,"请在官网验证");
          try{await verify(await context(true),t.platform,taskOf(t).t.account,{login:true,photo:t.type==="photo"});}
          catch(err){throw Object.assign(err,{handoff:{status:"needs_user"}});}
          finally{await reset();}
          state.status="running";
        }
      }
    }catch(e){
      const prior=latest(),login=e.handoff?.status==="needs_user";
      r.reason=message(e);
      r.state=login?"needs_login":"failed";
      if(preview)return;
      r.clicked=!!prior&&prior.state!=="needs_user"||r.clicked===true;
      if(login&&e.handoff.kind!=="action_qr")logins.set(scope,"同账号暂停："+r.reason);
      if(!login&&r.clicked)r.state="uncertain";
      r.next=login?r.clicked?"resume 只续查":"resume":r.clicked?"query / resume 只续查":"修正后续接";
    }finally{await reset(visible);}
  }
  try{
    for(const t of plan.rows){
      const r=preview?{key:t.key,account:t.account}:state.items[t.key];
      await run(t,r);
      if(preview)results.push(r);
      else{state.status="running";delete state.active;await checkpoint();}
    }
  }finally{await reset();}
  if(preview)return {preview,warnings:plan.warnings.concat(state.warnings||[]),preferences:appliedPreferences(plan),results};
  const states=Object.values(state.items).map(r=>r.state);
  state.status=states.includes("needs_login")?"paused":states.every(s=>s==="done")?"done":"partial";
}
function finish(r,receipt){
  Object.assign(r,{state:"done",clicked:true,receipt:receipt||r.receipt});
  delete r.reason;delete r.next;
}
async function work(id,mode,attempt) {
  const files=batchFiles(id);
  if(!/^[0-9a-f-]{36}$/.test(attempt)||!["new","resume"].includes(mode))fail("批次启动参数无效");
  const notice=files.file(attempt);
  try {await withProfile(async owner=>{
    const state=await read(files.state)||{items:{}};
    if(state.status==="done"||mode==="new"&&state.status&&state.status!=="busy")return save(notice,{attached:true});
    state.lease=owner;
    const checkpoint=()=>replace(files.state,state);
    try{
      state.status="running";delete state.reason;await checkpoint();await save(notice,{started:true});
      await runRows(await read(files.input),files,state,mode,checkpoint);
    }catch(e){state.status="failed";state.reason=message(e);}
    finally{
      delete state.active;delete state.lease;await checkpoint();
    }
  });}catch(e){
    const busy=e.code==="BUSY",same=busy&&await alive(await holder(files));
    const reason=busy?busyHint:message(e);
    if(!same)await writeOnce(files.state,{status:busy?"busy":"failed",reason,items:{}});
    await save(notice,busy?{busy,same,message:same?e.message:reason}:{error:reason});
  }
}
export const batchId=(input,group=slot)=>digest(group==="default"?input:[group,input]).slice(0,24);
export async function command(cmd,args,document){
  await privateDir(home);
  if(cmd==="batch-worker")return work(...args);
  const opts=runOptions(args),view=await run(opts,document);
  if(opts.compact)view.preferences=groupPreferences(view.preferences);
  return view;
}
async function run({op,arg,seconds,compact},input){
  if(op==="--preview")return withProfile(()=>runRows(input,null,{items:{}},"preview"));
  if(op==="--status")return waitStatus(arg,seconds);
  if(op==="--resume"){
    const current=await waitStatus(arg,0);
    if(current.status==="done")return current;
    const files=batchFiles(arg);
    if(await alive(await holder(files)))return waitStatus(arg,seconds);
    return start(arg,"resume",seconds);
  }
  const id=batchId(input),files=batchFiles(id);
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
