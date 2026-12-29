import {object,home,root,outside,read,check,taskOf,binding,fail,preferencesFile,livePolicy,platformAssets,
  prefKeys,bookingTime,validMinute,
  isAbsolute,dirname,join,basename,realpath} from "./control.js";
import {checkedPrefs,interval,validateChoices,conflicts,localSlots} from "./config.js";
export {conflicts};
import {readAssets,assetHash,videoFields,digest} from "./material.js";
import {boundAccount} from "./account.js";
const switches=["original","music","declaration"],terms="acceptOriginalTerms";
const fields=[...switches,"includeTitle",terms],invalid="平台清单 targets 无效";
const send=a=>["publish","broadcast"].includes(a);
// 覆盖前验原值。账号、模式和测试标记只能由顶层给出。
function validate(o,root,target=false){
  if(target&&typeof o==="string")return;
  check(object(o),invalid);
  if(target)check(typeof o.platform==="string"&&!("targets" in o),invalid);
  if(o!==root)check(!["profile","mode","testBatch"].some(f=>f in o),"账号组、模式、测试标记仅限顶层");
  for(const f of ["testBatch","explicit","original",terms])
    if(f in o)check(typeof o[f]==="boolean",f+" 需为布尔值");
  check(!("originalFromPref" in o),"禁指定原创偏好来源");
  const grant=o.declaration?.[terms];
  if(grant!==undefined)check(typeof grant==="boolean"&&(!target||["xhs","channels"].includes(o.platform)),"原创条款授权字段无效");
  if("scheduleAt" in o)check(validMinute(o.scheduleAt),"预约时刻无效，立即发布请省略 scheduleAt");
  if("action" in o)check(send(o.action)||["draft","schedule"].includes(o.action),"动作 action 无效");
  if("targets" in o){
    check(Array.isArray(o.targets)&&o.targets.length,invalid);
    for(const v of o.targets)validate(v,root,true);
  }
}
export function checkTiming(input){
  validate(input,input);
  const {mode}=input,batch="items" in input,rows=[],used=new Set();
  if("mode" in input)check(["single-now","photo","scheduled"].includes(mode),"任务模式无法识别");
  if(batch)for(const f of [...fields,"explicit","action"])
    if(f in input)check(switches.includes(f)&&input[f]===false,f+" 请写到篇目或目标");
  const items=batch?input.items:[{...input,type:input.type||({photo:"photo","single-now":"video"})[mode]}];
  check(Array.isArray(items)&&items.length,"请提供作品清单 items");
  for(const [idx,item] of items.entries()){
    if(batch)validate(item,input);
    const {type,action}=item,photo=type==="photo",inherit=!item.targets;
    const list=item.targets||input.targets,seen=new Set(),allowed=new Set(),targets=[];
    check(list&&isAbsolute(item.folder||""),"每篇需素材目录绝对路径和平台");
    if(item.videoPath)check(isAbsolute(item.videoPath),"videoPath 需为绝对路径");
    if(!photo&&batch)check(!("original" in input||"declaration" in input),"视频声明须逐篇核对");
    for(const raw of list){
      const t=typeof raw==="string"?{platform:raw}:{...raw},k=t.platform,scope=k+"-"+type,key=(idx+1)+"-"+scope;
      check(prefKeys[scope]&&!seen.has(k),key+" 目标无效或重复");
      seen.add(k);targets.push(t);
      const draft=action==="draft"&&t.action&&t.action!=="draft";
      const conflict=draft&&(!inherit||t.scheduleAt||t.action==="schedule")||action==="schedule"&&send(t.action);
      if(draft||!t.action&&action)t.action=action;
      if(draft&&inherit)delete t.scheduleAt;
      for(const f of fields){
        if(!prefKeys[scope].includes(f)&&!(scope==="xhs-photo"&&f===terms)){
          check(!(f in t),scope+" 不支持 "+f);
          continue;
        }
        allowed.add(f);used.add(f);
        if(inherit||!(f in t)){
          if(batch&&input[f]===false)t[f]=false;
          else if(f in item)t[f]=item[f];
        }
        if(f!=="includeTitle"&&(item[f]===false||input[f]===false)&&t[f]!==false)fail(f+" 与关闭指令冲突");
      }
      const consent=photo?t[terms]:t.declaration?.[terms];
      if(consent&&[t.original,item.declaration?.[terms],raw.declaration?.[terms],raw[terms]].includes(false))fail("原创条款授权冲突");
      const explicit=item.explicit!==false&&(t.explicit??item.explicit);
      const broadcast=send(raw.action??(list.length===1&&action))&&!input.testBatch;
      const when=t.scheduleAt??item.scheduleAt??input.scheduleAt;
      rows.push({idx,item,targets,t,k,key,scope,photo,when,conflict,explicit,consent,broadcast});
    }
    for(const f of fields)if(f in item)check(allowed.has(f),f+" 无适用目标");
    if(item.declaration?.[terms]!==undefined)check(!photo&&seen.has("xhs")!==seen.has("channels"),"请核对条款授权平台");
  }
  if(batch)for(const f of switches)if(f in input)check(used.has(f),f+" 无适用目标");
  if(mode==="scheduled"||rows.some(c=>c.when||c.t.action==="schedule"))
    check(rows.every(({k,t})=>k!=="mp"||!t.scheduleAt&&t.action==="draft"),"预约批公众号须明确 draft");
  return rows;
}
// 偏好只在新批取值，续跑沿用原快照。
export async function preferenceSnapshot(input,rows,prior){
  const saved=prior?prior.preferences:await read(preferencesFile())||{};
  const {gates,schedule}=saved.$group||{};
  const snap=prior??{preferences:{},accounts:{},effective:[],policy:{gates,schedule}};
  for(const c of rows){
    const {k,t,key,scope,when}=c;
    if(!prior&&!(k in snap.accounts))snap.accounts[k]=await binding(k);
    const account=t.account?.value||snap.accounts[k]?.display,id=JSON.stringify([scope,account]);
    const prefs=checkedPrefs(scope,saved[id]||{}),applied={};
    for(const [f,v] of Object.entries(prefs))
      if(!(f in t)&&!(scope==="xhs-photo"&&f==="action"&&(when||input.mode==="scheduled")))applied[f]=v;
    Object.assign(c,{account,applied});
    if(!prior){
      snap.preferences[id]=prefs;
      if(Object.keys(applied).length)snap.effective.push({key,account,values:applied});
    }
  }
  return snap;
}
const actionFor=(k,a,at)=>k==="mp"&&a!=="draft"?(a?"broadcast":"pending"):a??(at?"schedule":"publish");
function gate(row,c,...policies){
  const {type,platform:k,at,action,account}=row,task=taskOf(row).t;
  check(c&&c.k===k&&c.item.type===type,"原清单未授权此目标");
  const {t,scope,when}=c,draft=action==="draft";
  if(c.conflict)fail("当篇动作与目标冲突");
  if(draft&&!prefKeys[scope].includes("action"))fail("该目标不支持存稿，未发表");
  if(k==="mp"&&!draft&&(!c.broadcast||action!=="broadcast"))fail("请明确公众号动作，未授权群发");
  if(!draft&&((at??null)!==(when??null)||!!when!==(action==="schedule")))fail("原预约与计划不符");
  check((!t.action||actionFor(k,t.action,at)===action)&&task.platform===k&&task.account?.value===account&&
    task.action===action&&(task.scheduleAt===undefined||task.scheduleAt===at),"执行目标、动作与计划不符");
  for(const f of fields)if(f in t)check(f in task&&digest(t[f])===digest(task[f]),f+" 与本次指令不符");
  const rules=policies.flatMap(p=>[type,k,scope].map(s=>p?.gates?.[s]));
  if(rules.includes("deny")||rules.includes("draft")&&!draft)fail("本组限制该体裁或仅允许草稿");
  if((rules.includes("explicit")||!c.photo)&&!c.explicit)fail("此体裁须本人明确指令");
  if((task[terms]||task.declaration?.[terms])&&!c.consent)fail("缺少本次原创条款授权");
}
export async function guard(t,input,plan,ledger,remote,warn){
  if(t.blocked)fail(t.blocked);
  const k=t.platform,initial=interval(plan.policy,k);
  let enforced=initial.mode==="block"?initial.minMinutes:-1;
  const peers=t.at&&plan.rows.filter(r=>r.key!==t.key).concat(localSlots(t,ledger));
  const recheck=async()=>{
    const current=await livePolicy(k),{binding}=current;
    gate(t,checkTiming(input).find(c=>c.key===t.key),plan.policy,current);
    check(binding&&binding.display===t.account&&(k!=="bilibili"||"/"+binding.uid===t.accountId),"账号与批次绑定不符，停止");
    const live=interval(current,k);
    if(t.at&&live.mode==="block"&&live.minMinutes>enforced){
      conflicts(t,peers,live,warn);
      enforced=live.minMinutes;
    }
    return live.backend;
  };
  const backend=await recheck();
  if(!t.at)return;
  bookingTime(t.at,k);
  conflicts(t,peers,initial,warn);
  if(initial.backend||backend){
    const rows=await remote();
    await recheck();
    if(enforced>=0)conflicts(t,rows,{mode:"block",minMinutes:enforced},warn);
    if(initial.mode!=="block")conflicts(t,rows,initial,warn);
  }
  bookingTime(t.at,k);
}
export async function protectSources(input){
  async function canonical(dir){
    try{return await realpath(dir);}catch(e){
      if(e.code!=="ENOENT"||dirname(dir)===dir)throw e;
      return join(await canonical(dirname(dir)),basename(dir));
    }
  }
  for(const item of input.items??[input]){
    const folder=await realpath(item.folder);
    for(const dir of [home,root,input.receiptDir].filter(d=>d!=null)){
      check(isAbsolute(dir),"回执目录需要绝对路径");
      check(outside(folder,await canonical(dir)),"素材目录只读，请改用独立工作及回执目录");
    }
  }
}
async function compile(c,input,snap,all){
  const {idx,item,scope,k,key,photo,when,account,applied}=c,{type}=item;
  const t={...c.t,...applied},saved=snap.accounts[k],draft=t.action==="draft";
  const at=k==="mp"||draft?null:when??null;
  if(draft&&t.scheduleAt!=null)fail(key+" 同一目标不能同时存草稿和预约");
  if((input.mode==="scheduled"&&k!=="mp"&&!draft||t.action==="schedule")&&!at)fail(key+" 缺少预约时间");
  if(!account)fail(key+" 首次使用请先核对并绑定账号");
  if(t.account&&saved?.display&&t.account.value!==saved.display)fail(key+" 账号与本机绑定不符");
  const accountId=k==="bilibili"?(t.account?.selfPath||"/"+(saved?.uid||"")):account;
  if(applied.original===true)t.originalFromPref=true;
  t.account=photo&&!at?{value:account}:await boundAccount(k,t.account||{value:account});
  const action=t.action=actionFor(k,t.action,at);
  if(!draft&&k!=="mp"&&action!==(at?"schedule":"publish"))fail(key+" 动作与预约意图冲突");
  if(action==="broadcast"&&input.testBatch)fail("测试批次公众号仅存草稿");
  if(photo){
    for(const f of ["music","includeTitle","declaration"])if(t[f]!==undefined&&t[f]!==false)checkedPrefs(scope,{[f]:t[f]});
    validateChoices(t,true);
  }else videoFields(t,item);
  const assets=photo?all:platformAssets(all,k);
  // 沿用审批键序，仅预约含 job。
  const {testBatch,receiptDir}=input,targets=[t];
  let approval;
  if(at){
    const source={...item,targets};
    delete source.scheduleAt;delete source.items;
    if(!photo)source.video??=assets.video.name;
    const job={testBatch,receiptDir,mode:"scheduled",scheduleAt:at,items:[source]};
    approval=digest({job,assets:[photo?assets.signature:assets.video.sha256]});
  }else if(photo){
    approval=digest({mode:"photo",targets,title:assets.title,caption:assets.caption,signature:assets.signature,testBatch,receiptDir});
  }else approval=digest({targets,assets,durationSeconds:item.durationSeconds,testBatch});
  if(at){
    Object.assign(t,{media:type,title:photo?assets.title:t.title,scheduleAt:at});
    if(k==="douyin"){
      t.captionPrefix=(photo?assets.body:t.body||"").trim().slice(0,12);
      if(photo&&!t.includeTitle)t.title=assets.body.split("\n")[0].slice(0,18);
    }
    check(t.title,"预约稿缺标题或可核对的正文开头");
  }
  if(photo&&k==="douyin")t.includeTitle=Boolean(t.includeTitle);
  return {key,platform:k,type,accountId,account,at,action,t,asset:idx,approval,signature:assetHash(assets),applied};
}
export async function makePlan(input,snapshot){
  const choices=checkTiming(input),snap=await preferenceSnapshot(input,choices,snapshot);
  const rows=[],warnings=[],assets=[];
  for(const c of choices){
    const {idx,item,targets}=c;
    assets[idx]??=await readAssets({...item,targets});
    rows.push(await compile(c,input,snap,assets[idx]));
  }
  for(const [i,t] of rows.entries())try{
    gate(t,choices[i],snap.policy);
    if(t.at)conflicts(t,rows.filter(r=>r!==t),interval(snap.policy,t.platform),w=>warnings.push(w));
  }catch(e){t.blocked=e.message;}
  return {assets,rows,warnings,policy:snap.policy};
}
