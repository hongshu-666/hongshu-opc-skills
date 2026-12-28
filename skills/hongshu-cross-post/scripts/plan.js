import path from "node:path";
import {realpath} from "node:fs/promises";
import {home,root,outside} from "./runtime.js";
import {read,check,taskOf,binding as readBinding,fail,preferencesFile,livePolicy} from "./control.js";
import {checkedPrefs,prefKeys,interval,validateChoices,conflicts,localSlots} from "./config.js";
export {pref,conflicts} from "./config.js";
import {bookingTime,validMinute} from "./platforms.js";
export {validMinute} from "./platforms.js";
import {readAssets,assetHash,videoFields,platformAssets,digest} from "./material.js";
import {boundAccount} from "./account.js";
const switches=["original","music","declaration"];
const fields=[...switches,"includeTitle","acceptOriginalTerms"];
const itemType=(item,input)=>item.type||({photo:"photo","single-now":"video"})[input.mode];
const supports=(scope,f)=>prefKeys[scope]?.includes(f)||scope==="xhs-photo"&&f==="acceptOriginalTerms";
const targets=(input,item)=>item.targets===undefined?input.targets:item.targets;
const actionFor=(k,a)=>k==="mp"&&a==="publish"?"broadcast":a;
function intent(input,item,raw,type){
  const t=typeof raw==="string"?{platform:raw}:{...raw},scope=t.platform+"-"+type;
  const inherited=item.targets===undefined;
  const directDraft=item.action==="draft"&&t.action&&t.action!=="draft";
  // 篇覆盖批，同篇冲突须核。
  const conflict=directDraft&&(!inherited||t.scheduleAt!=null||t.action==="schedule")||
    item.action==="schedule"&&t.action&&["publish","broadcast"].includes(t.action);
  if(directDraft||!t.action&&item.action)t.action=item.action;
  if(directDraft&&inherited)delete t.scheduleAt;
  for(const f of fields){
    if(!supports(scope,f)){
      if(Object.hasOwn(t,f))fail(scope+" 不支持"+(f==="music"?"配乐":f));
      continue;
    }
    if(item[f]!==undefined&&(inherited||t[f]===undefined))t[f]=item[f];
    if(input.items&&input[f]===false&&(t[f]===undefined||inherited))t[f]=false;
    if(f!=="includeTitle"&&t[f]!==undefined&&t[f]!==false&&(item[f]===false||input[f]===false))
      fail(f+" 与当次关闭指令冲突");
  }
  const explicit=item.explicit===false?false:t.explicit??item.explicit;
  const consent=type==="photo"?t.acceptOriginalTerms:t.declaration?.acceptOriginalTerms;
  if(consent===true&&(t.original===false||item.declaration?.acceptOriginalTerms===false||raw.declaration?.acceptOriginalTerms===false||raw.acceptOriginalTerms===false))
    fail("原创条款授权冲突");
  const when=t.scheduleAt??item.scheduleAt??input.scheduleAt;
  const requested=raw.action??(targets(input,item).length===1?item.action:null);
  return {t,scope,when,conflict,explicit,consent,requested};
}
// 覆盖前验原字段。
function inspect(obj,root,target=false){
  const valid="请提供有效的平台清单 targets";
  if(target&&typeof obj==="string")return;
  check(obj&&typeof obj==="object"&&!Array.isArray(obj),valid);
  if(target)check(typeof obj.platform==="string"&&!("targets" in obj),valid);
  if(obj!==root){
    check(!("profile" in obj),"账号组只能在清单顶层指定");
    check(!("mode" in obj||"testBatch" in obj),"mode 仅支持写在清单顶层，testBatch 同理");
  }
  for(const f of ["testBatch","explicit","original","acceptOriginalTerms"])
    if(f in obj)check(typeof obj[f]==="boolean",f+" 需为布尔值");
  check(!("originalFromPref" in obj),"原创来源仅由本地偏好确定");
  const terms=obj.declaration?.acceptOriginalTerms;
  if(terms!==undefined)check(typeof terms==="boolean"&&(!target||["xhs","channels"].includes(obj.platform)),"原创条款授权字段无效");
  if("scheduleAt" in obj)check(validMinute(obj.scheduleAt),"预约时刻无效，立即发布请省略 scheduleAt");
  if("action" in obj)check(["draft","publish","broadcast","schedule"].includes(obj.action),"动作 action 无效");
  if("targets" in obj){
    check(Array.isArray(obj.targets)&&obj.targets.length,valid);
    for(const t of obj.targets)inspect(t,root,true);
  }
}
function applicable(obj,choices){
  for(const f of fields)if(f in obj)check(choices.some(c=>supports(c.scope,f)),f+" 无适用目标");
}
export function checkTiming(input){
  inspect(input,input);
  const batch="items" in input,items=batch?input.items:[input];
  check(Array.isArray(items),"请提供作品清单 items");
  if("mode" in input)check(["single-now","photo","scheduled"].includes(input.mode),"任务模式无法识别");
  if(batch)for(const f of [...fields,"explicit","action"])
    if(f in input)check(switches.includes(f)&&input[f]===false,f+" 请写到对应篇目或目标");
  const resolved=items.map(item=>{
    if(batch)inspect(item,input);
    const type=itemType(item,input);
    const choices=(targets(input,item)||[]).map(raw=>intent(input,item,raw,type));
    applicable(item,choices);
    if(item.declaration?.acceptOriginalTerms!==undefined)
      check(choices.filter(c=>["xhs-video","channels-video"].includes(c.scope)).length===1,"请核对条款授权平台");
    if(type==="video"&&batch)check(input.original!==false&&input.declaration!==false,"视频声明须逐篇核对");
    return choices;
  });
  const all=resolved.flat();
  if(batch)applicable(input,all);
  if(input.mode==="scheduled"||input.scheduleAt||items.some(i=>i.scheduleAt)||all.some(({t})=>t.scheduleAt||t.action==="schedule"))
    check(all.every(({t})=>t.platform!=="mp"||!t.scheduleAt&&t.action==="draft"),"公众号预约未接入，请明确指定存草稿 draft");
  return resolved;
}
function selection({t,scope,when},index,input,accounts,preferences,save){
  const k=t.platform,key=(index+1)+"-"+scope;
  const binding=accounts[k],account=t.account?.value||binding?.display;
  const id=JSON.stringify([scope,account]),saved=preferences[id]||{};
  if(save)save[id]=saved;
  else checkedPrefs(scope,saved);
  const booked=when||input.mode==="scheduled";
  const applied=Object.fromEntries(Object.entries(saved).filter(([f])=>
    !(f in t)&&!(scope==="xhs-photo"&&f==="action"&&booked)));
  return {k,key,binding,account,applied};
}
export function gate(row,input,...policies){
  const i=Number(row.key.split("-")[0])-1,k=row.platform;
  const item=input.items?input.items[i]:input,list=item&&targets(input,item);
  const matching=Array.isArray(list)&&list.filter(x=>(x.platform??x)===k);
  const raw=matching.length===1&&matching[0];
  if(!raw||item.type&&item.type!==row.type)fail("原清单未授权此目标");
  const {t,scope,when,conflict,explicit,consent,requested}=intent(input,item,raw,row.type),task=taskOf(row).t;
  if(conflict||t.action==="draft"&&row.action!=="draft")fail("当篇动作与目标发表指令冲突，请核对目标");
  if(row.action==="draft"&&!(row.type==="photo"&&["xhs","mp"].includes(k)))fail("该目标不支持存稿，未发表");
  if(t.action&&row.action!==actionFor(k,t.action))fail("原动作与计划不符");
  if(row.action!=="draft"&&((row.at??null)!==(when??null)||!!when!==(row.action==="schedule")))fail("原预约与计划不符");
  for(const f of fields)if(t[f]!==undefined&&(task[f]===undefined||digest(t[f])!==digest(task[f])))fail(f+" 与本次指令不符");
  if(k==="mp"&&row.action!=="draft"&&(input.testBatch||row.action!=="broadcast"||!["publish","broadcast"].includes(requested)))
    fail("请明确公众号存草稿或发表，未授权群发");
  if(task.platform!==k||task.account?.value!==row.account||task.action!==row.action||task.scheduleAt!==undefined&&task.scheduleAt!==row.at)fail("执行动作与计划不一致");
  const rules=policies.flatMap(({gates}={})=>[gates?.[row.type],gates?.[k],gates?.[scope]]);
  if(rules.includes("deny")||rules.includes("draft")&&row.action!=="draft")fail("本组限制该体裁或仅允许草稿");
  if((rules.includes("explicit")||row.type==="video")&&explicit!==true)fail("此体裁须本人明确指令");
  if((task.acceptOriginalTerms===true||task.declaration?.acceptOriginalTerms===true)&&consent!==true)
    fail("缺少本次原创条款授权");
}
export async function guard(t,input,plan,ledger,remote,warn){
  if(t.blocked)fail(t.blocked);
  const frozen=plan.policy||{};
  const recheck=async()=>{
    const current=await livePolicy(t.platform),binding=current.binding;
    gate(t,input,frozen,current);
    if(!binding||binding.display!==t.account||t.platform==="bilibili"&&"/"+binding.uid!==t.accountId)
      fail("账号与批次绑定不符，停止");
    return interval(current,t.platform);
  };
  const live=await recheck();
  if(!t.at)return;
  bookingTime(t.at,t.platform);
  const peers=plan.rows.filter(r=>r.key!==t.key).concat(localSlots(t,ledger));
  const initial=interval(frozen,t.platform),rules=[initial];
  const tighten=rule=>{
    if(rule.mode==="block"&&!rules.some(r=>r.mode==="block"&&r.minMinutes>=rule.minMinutes)){
      conflicts(t,peers,rule,warn);
      rules.unshift(rule);
    }
  };
  tighten(live);
  conflicts(t,peers,initial,warn);
  if(initial.backend||live.backend){
    const rows=await remote();
    tighten(await recheck());
    for(const rule of rules)conflicts(t,rows,rule,warn);
  }
  bookingTime(t.at,t.platform);
}
export async function protectSources(input){
  async function canonical(dir){
    try{return await realpath(dir);}catch(e){
      if(e.code!=="ENOENT"||path.dirname(dir)===dir)throw e;
      return path.join(await canonical(path.dirname(dir)),path.basename(dir));
    }
  }
  for(const item of input.items??[input]){
    const folder=await realpath(item.folder);
    for(const dir of [home,root,input.receiptDir].filter(d=>d!=null)){
      check(path.isAbsolute(dir),"回执目录需要绝对路径");
      check(outside(folder,await canonical(dir)),"素材目录只读，请改用独立工作及回执目录");
    }
  }
}
export async function preferenceSnapshot(input,resolved=checkTiming(input)) {
  const saved=await read(preferencesFile())||{}, {gates,schedule}=saved.$group||{};
  const snap={preferences:{},accounts:{},effective:[],policy:{gates,schedule}};
  for(const [i,choices] of resolved.entries()){
    for(const choice of choices){
      const k=choice.t.platform;
      check(Object.hasOwn(prefKeys,choice.scope),"目标平台或体裁无效");
      if(!(k in snap.accounts))snap.accounts[k]=await readBinding(k);
      const {key,account,applied}=selection(choice,i,input,snap.accounts,saved,snap.preferences);
      if(Object.keys(applied).length)snap.effective.push({key,account,values:applied});
    }
  }
  return snap;
}
async function compile(choice,idx,item,input,snapshot,assetsForItem,used){
  const {t,scope,when}=choice,{type}=item,photo=type==="photo";
  const {k,key,binding,account,applied}=selection(choice,idx,input,snapshot.accounts,snapshot.preferences);
  check(!used.has(k),key+" 平台重复");used.add(k);
  const draft=t.action==="draft";
  const at=k==="mp" || draft ? null : when;
  if(draft && t.scheduleAt!=null)fail(key+" 同一目标不能同时存草稿和预约");
  if((input.mode==="scheduled" && k!=="mp" && !draft || t.action==="schedule") && !at)fail(key+" 缺少预约时间");
  if(!account)fail(key+" 首次使用请先核对并绑定账号");
  if(t.account && binding?.display && t.account.value!==binding.display)fail(key+" 账号与本机绑定不符");
  const accountId=k==="bilibili"?(t.account?.selfPath||"/"+(binding?.uid||"")):account;
  Object.assign(t,applied);
  for(const f of ["music","includeTitle","declaration"]){
    if(photo&&t[f]!==undefined&&t[f]!==false)checkedPrefs(scope,{[f]:t[f]});
  }
  if(applied.original===true)t.originalFromPref=true;
  t.account=!photo || at ? await boundAccount(k,t.account||{value:account}) : {value:account};
  const action=actionFor(k,t.action??(k==="mp"?"pending":at?"schedule":"publish"));
  if(k==="mp"?!["draft","broadcast","pending"].includes(action):action!==(at?"schedule":"publish") && !(action==="draft" && !at))fail(key+" 动作与预约意图冲突");
  if(action==="broadcast"&&input.testBatch)fail("测试批次公众号仅存草稿");
  t.action=action;
  if(photo)validateChoices(t,true);
  else videoFields(t,item);
  const assets=photo?assetsForItem:platformAssets(assetsForItem,k);
  const compiled={...t};
  if(at){
    Object.assign(compiled,{media:type,title:photo?assets.title:t.title,scheduleAt:at});
    if(k==="douyin"){
      compiled.captionPrefix=(photo?assets.body:t.body||"").trim().slice(0,12);
      if(photo && !t.includeTitle)compiled.title=assets.body.split("\n")[0].slice(0,18);
    }
    check(compiled.title,"预约稿缺标题或可核对的正文开头");
  }
  // 沿用审批键序，仅预约含 job。
  const {testBatch,receiptDir}=input;
  let approval;
  if(at){
    const source={...item,targets:[t]};
    delete source.scheduleAt;delete source.items;
    if(!photo)source.video??=assets.video.name;
    const job={testBatch,receiptDir,mode:"scheduled",scheduleAt:at,items:[source]};
    approval=digest({job,assets:[photo?assets.signature:assets.video.sha256]});
  }else if(photo){
    approval=digest({mode:"photo",targets:[t],title:assets.title,caption:assets.caption,signature:assets.signature,testBatch,receiptDir});
  }else approval=digest({targets:[t],assets,durationSeconds:item.durationSeconds,testBatch});
  if(photo&&k==="douyin")compiled.includeTitle=Boolean(t.includeTitle);
  return {key,platform:k,type,accountId,account,at:at||null,action,t:compiled,assets,approval,signature:assetHash(assets),applied};
}
export async function makePlan(input,snapshot) {
  const items=input.items ?? [{...input,type:itemType(input,input)}];
  if(!Array.isArray(items)||!items.length)fail("请提供作品清单 items");
  const resolved=checkTiming(input);
  snapshot??=await preferenceSnapshot(input,resolved);
  const rows=[],warnings=[];
  for(const [idx,item] of items.entries()){
    const {type}=item;
    if(!["photo","video"].includes(type)||!resolved[idx].length||!path.isAbsolute(item.folder||""))fail("每篇需指定体裁、素材目录绝对路径和平台");
    if(item.videoPath && !path.isAbsolute(item.videoPath))fail("videoPath 需为绝对路径");
    const used=new Set();
    const assets=await readAssets({...item,targets:resolved[idx].map(choice=>choice.t)});
    for(const choice of resolved[idx]){
      rows.push(await compile(choice,idx,item,input,snapshot,assets,used));
    }
  }
  for(const t of rows){
    try{
      gate(t,input,snapshot.policy);
      if(t.at){
        conflicts(t,rows.filter(r=>r.key!==t.key),interval(snapshot.policy,t.platform),w=>warnings.push(w));
      }
    }catch(e){t.blocked=e.message;}
  }
  return {rows,warnings,policy:snapshot.policy};
}
