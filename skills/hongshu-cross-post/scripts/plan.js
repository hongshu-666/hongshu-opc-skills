import path from "node:path";
import {home} from "./runtime.js";
import {read,save} from "./control.js";
import {withLease} from "./lease.js";
import {bookingTime} from "./schedule.js";
import {material,platformAssets,digest} from "./material.js";
import {photoMaterial} from "./photo-material.js";
import {boundAccount} from "./account.js";
import {validateFields,platformBody,bodyTopics} from "./editor.js";
import {validateChoices} from "./original.js";

const prefsFile=path.join(home,"preferences.json");
const supported={photo:["douyin","xhs","mp"], video:["douyin","xhs","channels","bilibili"]};
const prefKeys={"douyin-photo":["music","declaration","includeTitle"],"xhs-photo":["original","action"],"mp-photo":["action"]};

function checkedPrefs(scope, values) {
  if (!values || Array.isArray(values) || typeof values!=="object") throw Error("偏好需要 JSON 对象");
  for (const [key,v] of Object.entries(values)) {
    if (!prefKeys[scope]?.includes(key)) throw Error("该平台不支持偏好 "+key);
    if (key==="action" && v!=="draft") throw Error("发布动作偏好只可记住存草稿");
    if (["original","includeTitle"].includes(key) && typeof v!=="boolean") throw Error("偏好需要 true 或 false");
    if (key==="declaration" && (typeof v!=="string" || !v.trim())) throw Error("声明需为平台选项原文");
    if (key==="music" && !(typeof v==="string" && v.trim() || v && typeof v.title==="string" && v.title.trim())) throw Error("配乐缺曲名");
  }
  return values;
}
function applyItemChoices(target,item,scope){
  const t={...target};
  for(const field of prefKeys[scope]||[])if(!Object.hasOwn(t,field) && Object.hasOwn(item,field))t[field]=item[field];
  if(scope==="xhs-photo" && !Object.hasOwn(t,"acceptOriginalTerms") && Object.hasOwn(item,"acceptOriginalTerms"))t.acceptOriginalTerms=item.acceptOriginalTerms;
  return t;
}
// Inspect the original request, before defaults or a previously compiled plan can hide intent.
export function checkTiming(input){
  const batch=Object.hasOwn(input,"items");
  const items=batch?input.items:[input];
  if(!Array.isArray(items))throw Error("请提供作品清单 items");
  if(batch && Object.hasOwn(input,"action"))throw Error("批量清单请将 action 写到对应篇目或平台目标");
  for(const entry of batch?[input,...items]:items){
    if(!entry || entry.targets!=null && !Array.isArray(entry.targets))throw Error("请提供有效的平台清单 targets");
    if(entry!==input && Object.hasOwn(entry,"profile") || entry.targets?.some(t=>t && Object.hasOwn(t,"profile")))throw Error("账号组只能在清单顶层指定");
    if(entry!==input && Object.hasOwn(entry,"mode"))throw Error("mode 仅支持写在清单顶层，单篇预约请填写 scheduleAt");
    for(const obj of [entry,...(entry.targets??[])]){
      if(obj==null)throw Error("请提供有效的平台清单 targets");
      if(Object.hasOwn(obj,"scheduleAt") && (typeof obj.scheduleAt!=="string" || !obj.scheduleAt.trim()))
        throw Error("预约时刻无效，立即发布请省略 scheduleAt");
      if(Object.hasOwn(obj,"action") && !["draft","publish","broadcast","schedule"].includes(obj.action))
        throw Error("动作 action 无效，请填写明确动作或省略该字段");
    }
  }
  const targets=i=>i.targets??input.targets??[];
  const scheduled=input.mode==="scheduled" || input.scheduleAt!=null ||
    items.some(i=>i.scheduleAt!=null || targets(i).some(t=>t.scheduleAt!=null || t.action==="schedule"));
  if(!scheduled)return;
  for(const item of items)for(const t of targets(item)){
    if((t.platform??t)!=="mp")continue;
    const action=Object.hasOwn(t,"action")?t.action:item.action;
    if(t.scheduleAt!=null || action!=="draft")
      throw Error("公众号预约未接入，预约清单请明确指定存草稿 draft，立即发表请单独指定");
  }
}
function usablePrefs(choices,saved,scope,scheduled){
  return Object.fromEntries(Object.entries(saved).filter(([field])=>
    !Object.hasOwn(choices,field) && !(scope==="xhs-photo" && field==="action" && scheduled)
  ));
}
export async function pref([op="show",scope,json]) {
  if(!["show","set","clear"].includes(op))throw Error("pref show | set | clear");
  if(op==="show" && !scope)return await read(prefsFile)||{};
  if (!Object.hasOwn(prefKeys,scope)) throw Error("请选择支持偏好的平台-体裁");
  const account=(await read(path.join(home,"accounts",scope.split("-")[0]+".json")))?.display;
  if(!account) throw Error("请先绑定当前平台账号");
  const key=JSON.stringify([scope,account]);
  if(op==="show")return {scope,account,values:(await read(prefsFile))?.[key]||{}};
  return withLease("preferences",async()=>{
    const p=await read(prefsFile)||{};
    if(op==="set")p[key]={...p[key],...checkedPrefs(scope,JSON.parse(json))};
    else delete p[key];
    await save(prefsFile,p);return {scope,account,values:p[key]||{}};
  });
}
function scheduleChecks(rows) {
  const last=new Map(),warnings=[];
  for(const row of rows.filter(r=>r.at).sort((a,b)=>a.at.localeCompare(b.at))){
    const key=JSON.stringify([row.platform,row.accountId]);
    const prior=last.get(key);
    if(prior?.at===row.at)throw Error(prior.key+" 与 "+row.key+" 同账号同一分钟预约冲突");
    if(prior && Date.parse(row.at.replace(" ","T")+":00+08:00")-Date.parse(prior.at.replace(" ","T")+":00+08:00")<7200000)
      warnings.push(prior.key+" 与 "+row.key+" 排期相邻不足两小时");
    last.set(key,row);
  }
  return warnings;
}
export async function readAssets(item) {
  return item.type==="photo"?photoMaterial(item):material(item);
}
export function assetHash(a) {
  return a.photos ? digest([a.signature,a.title,a.caption]) : digest(Object.entries(a).map(([role,v])=>[role,v.sha256]));
}
export async function preferenceSnapshot(input) {
  const saved=await read(prefsFile)||{},snap={preferences:{},accounts:{},effective:[]};
  for(const [index,item] of (input.items??[input]).entries()){
    const type=item.type||({photo:"photo","single-now":"video"})[input.mode];
    for(const target of item.targets??input.targets??[]){
      const t=typeof target==="string"?{platform:target}:target;
      if(!supported[type]?.includes(t.platform))throw Error("目标平台或体裁无效");
      const scope=t.platform+"-"+type;
      const binding=await read(path.join(home,"accounts",t.platform+".json"));
      snap.accounts[t.platform]=binding;
      const account=t.account?.value||binding?.display;
      const key=JSON.stringify([scope,account]);
      snap.preferences[key]=saved[key]||{};
      const choices=applyItemChoices(t,item,scope);
      const scheduled=(choices.scheduleAt??item.scheduleAt??input.scheduleAt)!=null || input.mode==="scheduled";
      const values=usablePrefs(choices,snap.preferences[key],scope,scheduled);
      if(Object.keys(values).length)snap.effective.push({key:(index+1)+"-"+scope,account,values});
    }
  }
  return snap;
}
export async function makePlan(input,snapshot=undefined) {
  if(input.mode && !["single-now","photo","scheduled"].includes(input.mode))throw Error("任务模式无法识别");
  const items=input.items ?? [{...input,type:input.type||({photo:"photo","single-now":"video"})[input.mode]}];
  if(!Array.isArray(items)||!items.length)throw Error("请提供作品清单 items");
  checkTiming(input);
  const preferences=snapshot?.preferences||await read(prefsFile)||{}, rows=[];
  for(const [idx,item] of items.entries()){
    const type=item.type,photo=type==="photo",targets=item.targets??input.targets;
    if(!supported[type]||!Array.isArray(targets)||!targets.length||!path.isAbsolute(item.folder||""))throw Error("每篇需指定体裁、素材目录绝对路径和平台");
    if(item.videoPath && !path.isAbsolute(item.videoPath))throw Error("videoPath 需为绝对路径");
    const used=new Set();
    const assetsForItem=await readAssets({...item,targets:targets.map(t=>typeof t==="string"?{platform:t}:t)});
    for(const raw of targets){
      const supplied=typeof raw==="string"?{platform:raw}:raw;
      const t=applyItemChoices(supplied,item,supplied.platform+"-"+type);
      const k=t.platform, scope=k+"-"+type, key=(idx+1)+"-"+scope;
      if(!supported[type].includes(k)||used.has(k))throw Error(key+" 平台重复或不支持此体裁");used.add(k);
      const inherited=t.scheduleAt??item.scheduleAt??input.scheduleAt;
      const xhsDraft=scope==="xhs-photo" && t.action==="draft";
      const at=k==="mp" || xhsDraft ? null : inherited;
      if(xhsDraft && t.scheduleAt!=null)throw Error(key+" 同一目标不能同时存草稿和预约");
      if((input.mode==="scheduled" && k!=="mp" && !xhsDraft || t.action==="schedule") && !at)throw Error(key+" 缺少预约时间");
      const binding=snapshot ? snapshot.accounts[k] : await read(path.join(home,"accounts",k+".json"));
      const account=t.account?.value||binding?.display;
      if(!account)throw Error(key+" 首次使用请先核对并绑定账号");
      if(t.account && binding?.display && t.account.value!==binding.display)throw Error(key+" 账号与本机绑定不符");
      const accountId=k==="bilibili"?(t.account?.selfPath||"/"+(binding?.uid||"")):account;
      const saved=checkedPrefs(scope,preferences[JSON.stringify([scope,account])]||{});
      const applied=usablePrefs(t,saved,scope,inherited!=null || input.mode==="scheduled");
      Object.assign(t,applied);
      if(applied.original===true)t.originalFromPref=true;
      t.account=!photo || at ? await boundAccount(k,t.account||{value:account}) : {value:account};
      if(k==="bilibili"){
        const url=new URL(t.account.url),self=t.account.selfPath;
        if((at || url.hostname==="space.bilibili.com") && !/^\/\d+$/.test(self||"") || at && url.pathname!==self)throw Error("需要本人空间 UID");
      }
      const rawAction=t.action??(k==="mp"?(input.testBatch?"draft":"broadcast"):at?"schedule":"publish");
      const action=k==="mp"&&rawAction==="publish"?"broadcast":rawAction;
      if(k==="mp"?!["draft","broadcast"].includes(action):action!==(at?"schedule":"publish") && !(scope==="xhs-photo" && action==="draft" && !at))throw Error(key+" 动作与预约意图冲突");
      if(action==="broadcast"&&input.testBatch)throw Error("测试批次公众号仅存草稿");
      t.action=action;
      if(photo)validateChoices(t,true);
      else{
        for(const f of ["title","body","topics","durationSeconds","shortTitle","declaration","options"])t[f]??=item[f];
        t.topics??=[];t.body??="";
        if(!t.title?.trim()||typeof t.body!=="string")throw Error(key+" 缺少视频标题或正文");
        if(["douyin","xhs"].includes(k)){
          const present=bodyTopics(t.body), missing=[...new Set(t.topics)].filter(n=>!present.has(n));
          t.body=[t.body,...missing.map(n=>"#"+n)].filter(Boolean).join(" ");
        }
        if(k==="channels")t.body=[t.title,t.topics.map(n=>"#"+n).join(" ")].filter(Boolean).join("\n");
        validateFields(t);t.body=platformBody(t);
        if(k==="xhs"&&[...t.title].length>20||k==="douyin"&&[...t.title].length>30||["xhs","douyin"].includes(k)&&[...t.body].length>1000)throw Error(k+" 标题或正文超限");
      }
      const assets=photo?assetsForItem:platformAssets(assetsForItem,k);
      if(photo && k!=="douyin" && !assets.title)throw Error(key+" 缺标题");
      const compiled={...t};
      if(at){
        bookingTime(at,k);
        Object.assign(compiled,{media:type,title:photo?assets.title:t.title,scheduleAt:at});
        if(k==="douyin"){
          compiled.captionPrefix=(photo?assets.body:t.body||"").trim().slice(0,12);
          if(photo && !t.includeTitle)compiled.title=assets.body.split("\n")[0].slice(0,18);
        }
        if(!compiled.title)throw Error("预约稿缺标题或可核对的正文开头");
      }
      const source={...item,targets:[t]}; delete source.scheduleAt;delete source.items;
      if(!photo)source.video??=assets.video.name;
      const common={testBatch:input.testBatch,receiptDir:input.receiptDir};
      const job=at?{...common,mode:"scheduled",scheduleAt:at,items:[source]}:{...source,...common,mode:photo?"photo":"single-now"};
      const taskKey=at?scope:k, sig=photo?assets.signature:assets.video.sha256;
      const approval=at?digest({job,assets:[sig]}):photo?
        digest({mode:job.mode,targets:[compiled],title:assets.title,caption:assets.caption,signature:assets.signature,testBatch:job.testBatch,receiptDir:job.receiptDir}):
        digest({targets:[compiled],assets,durationSeconds:job.durationSeconds,testBatch:job.testBatch});
      // Execution metadata must not change approval hashes for existing plans.
      if(photo && k==="douyin")compiled.includeTitle=Boolean(t.includeTitle);
      const execution={tasks:[{key:taskKey,t:compiled,photo,index:0,assets,signature:sig}],approval};
      rows.push({execution,key,platform:k,type,accountId,account,at:at||null,action,job,signature:assetHash(assets),applied});
    }
  }
  return {rows,warnings:scheduleChecks(rows)};
}
