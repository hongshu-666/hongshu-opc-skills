import path from "node:path";
import {randomBytes} from "node:crypto";
import {readFile,realpath,mkdir,lstat} from "node:fs/promises";
import {createFile,replaceFile,loadJson,here,outside,base,home,slot,privateDir,slotDir} from "./runtime.js";
import {check,read,save,digest,fail,accountFile,binding,registryFile,preferencesFile,registry,platforms,canonical,unique,route} from "./control.js";
import {withLease} from "./lease.js";
import {cst,minuteEpoch,validMinute} from "./platforms.js";

async function saveRegistry(groups){
  const stored=await read(registryFile)??{};
  for(const [id,g] of Object.entries(groups))stored[id]={...(stored[id]||{name:g.name}),accounts:g.accounts};
  await save(registryFile,stored);
}
export async function register(discovered){
  await withLease("groups",async()=>{
    const groups=await registry(),g=groups[slot];
    for(const [k,a] of discovered){
      const value=a.uid||a.display;
      unique(groups,slot,k,value);
      if(g.accounts[k] && canonical(g.accounts[k])!==canonical(value))fail(k+" 与原绑定不同，请另建账号组");
      g.accounts[k]=value;
    }
    await privateDir(path.join(home,"accounts"));
    for(const [k,a] of discovered){
      const target=accountFile(k),old=await binding(k);
      if(old?.display!==a.display||old?.uid!==a.uid)await save(target,a);
    }
    await saveRegistry(groups);
  },base);
}
function validName(groups,id,name){
  if(typeof name!=="string"||!/^[\p{L}\p{N} _-]{1,40}$/u.test(name)||name.trim()!==name||name.startsWith("-")||/^[a-f0-9]{16}$/i.test(name)||
     canonical(name)==="default"||Object.entries(groups).some(([key,g])=>key!==id&&canonical(g.name)===canonical(name)))fail("请使用唯一、非空的账号组备注名");
  return name;
}
export async function profiles([op,arg,...rest],specified){
  if(op==="list"&&!arg)return registry();
  if(!arg||rest.length||!["add","set"].includes(op))fail("profile list | add 备注 | set 配置文件");
  if(op==="set")return configure(["set",arg],"profile",specified);
  return withLease("groups",async()=>{
    const groups=await registry(),id=randomBytes(8).toString("hex"),dir=slotDir(id);
    const name=validName(groups,id,arg);
    await privateDir(path.dirname(dir));
    if((await lstat(path.dirname(dir))).isSymbolicLink())fail("账号组目录异常");
    await mkdir(dir,{mode:0o700});
    groups[id]={name,accounts:{}};
    await saveRegistry(groups);return {id,...groups[id]};
  },base);
}

export const prefKeys={"douyin-photo":["music","declaration","includeTitle"],"xhs-photo":["original","action"],"mp-photo":["action"],
  "xhs-video":["declaration"],"channels-video":["declaration"],"bilibili-video":["declaration"],"douyin-video":[]};
const fields=["name","media","platforms","rules","output","gates","schedule","clock","management","stats","startMonth"];
const platformOf=scope=>scope.split("-")[0];
const scopes=Object.keys(prefKeys);
const text=s=>typeof s==="string"&&!!s.trim();
function keys(o,allowed){
  check(o&&typeof o==="object"&&!Array.isArray(o),"配置需为对象");
  for(const k of Object.keys(o))check(allowed.includes(k),"不支持的配置项 "+k);
  return Object.entries(o);
}
export function musicRequest(value){
  if(value===false||value==null||value==="")return null;
  const v=typeof value==="string"?{title:value}:value;
  keys(v,["title","source","artist","duration","fallback","exclude","onMissing"]);
  const m={source:"search",fallback:[],exclude:[],onMissing:"pause",...v};
  check(text(m.title)&&(!("artist" in m)||text(m.artist))&&["favorites","search"].includes(m.source)&&
    ["pause","silent"].includes(m.onMissing),"请核对歌名、歌手、来源和缺曲处理");
  check(Array.isArray(m.fallback)&&Array.isArray(m.exclude)&&(!m.fallback.length||m.duration),"备选需指定首选时长");
  const versions=[...("duration" in m?[m.duration]:[]),...m.fallback,...m.exclude];
  check(versions.every(d=>typeof d==="string"&&/^\d\d:[0-5]\d$/.test(d)&&d!=="00:00")&&
    new Set(versions).size===versions.length,"配乐时长需用 mm:ss，首选、备选与禁用不可重复");
  return {...m,title:m.title.trim(),...(m.artist?{artist:m.artist.trim()}:{})};
}
export const biliOriginal = "内容为自制：未经作者允许，禁止转载";

const selfMade=["自制",biliOriginal], originalNames=["原创","原创声明","声明原创"];

// 禁按声明外的文字操作。
export function validateChoices(t,photo){
  const k=t.platform,d=t.declaration;
  if(k==="bilibili"){
    check(selfMade.includes(d?.value),"B站当前仅支持自制视频，不支持转载");
    check(text(d.category)&&d.category!==biliOriginal,"请补齐B站必填创作声明类别");
  }
  const original=["xhs","channels"].includes(k);
  if(original && !photo && !originalNames.includes(d?.value))fail("请核对本次原创声明意愿");
  if(!photo && t.options!=null){
    const allowed=k==="bilibili"?selfMade:original?originalNames:[];
    check(Array.isArray(t.options)&&t.options.every(v=>allowed.includes(v)),"视频 options 仅可重复已选原创或自制声明");
  }
  if(!original)return;
  if(photo && t.original!==undefined && typeof t.original!=="boolean")fail("原创 original 必须为布尔值");
  const terms=photo?t.acceptOriginalTerms:d?.acceptOriginalTerms;
  if(terms!==undefined && typeof terms!=="boolean")fail("接受原创条款 acceptOriginalTerms 必须为布尔值");
}

export function checkedPrefs(scope,values){
  check(Object.hasOwn(prefKeys,scope),"请选择支持偏好的平台-体裁");
  for(const [k,v] of keys(values,prefKeys[scope])){
    if(k==="action")check(v==="draft","只能记住草稿动作");
    if(["original","includeTitle"].includes(k))check(typeof v==="boolean","偏好需要布尔值");
    if(k==="music")check(v===false||musicRequest(v),"配乐缺曲名");
    if(k==="declaration"){
      if(scope==="douyin-photo")check(text(v),"声明需为平台选项原文");
      else{
        const platform=platformOf(scope);
        keys(v,platform==="bilibili"?["value","category"]:["value"]);
        validateChoices({platform,declaration:v},false);
      }
    }
  }
  return values;
}
async function validate(group,groups,backup=false){
  for(const [k,v] of keys(group,fields)){
    if(k==="name")validName(groups,slot,v);
    if(k==="media")check(["both","photo","video"].includes(v),"体裁无效");
    if(k==="platforms")check(Array.isArray(v)&&v.length&&v.every(p=>platforms.includes(p)),"平台无效");
    if(k==="management")check(["builtin","external"].includes(v),"数据管理方式无效");
    if(k==="clock")check(["ask","next"].includes(v),"日期策略无效");
    if(k==="stats")for(const [f,x] of keys(v,["media","minAgeDays","platforms"]))
      check(f==="platforms"?Array.isArray(x)&&x.length&&x.every(p=>platforms.includes(p)):
        f==="media"?["both","photo","video"].includes(x):Number.isSafeInteger(x)&&x>=0,"统计范围或入表日龄无效");
    if(k==="startMonth")(await import("./clean.js")).validateRules({startMonth:v});
    if(k==="rules"&&!(v===null&&!backup))(await import("./clean.js")).validateRules(v);
    if(k==="output"&&!(v===null&&!backup)){
      if(backup)check(!Object.hasOwn(v,"dir")&&v.format!=="feishu","本机去向须另行指定");
      await (await import("./ledger.js")).validateOutput(v);
    }
    if(k==="gates")for(const [s,a] of keys(v,["photo","video",...platforms,...scopes])){
      check(["allow","explicit","deny"].includes(a)||a==="draft"&&["mp","mp-photo","xhs","xhs-photo"].includes(s),"体裁授权策略无效");
    }
    if(k==="schedule")for(const [s,rule] of keys(v,["all",...platforms.filter(p=>p!=="mp")])){
      for(const [f,n] of keys(rule,["minMinutes","mode","backend"])){
        check(f==="mode"?["warn","block"].includes(n):f==="minMinutes"?Number.isSafeInteger(n)&&n>=0&&n<=525600:
          typeof n==="boolean"&&(!n||["douyin","xhs"].includes(s)),"排期策略无效，后台核查仅支持抖音和小红书");
      }
    }
  }
}
const cstDay=ms=>cst(ms).slice(0,10);
export function resolveTimes(times,clock,tomorrow,now=Date.now()){
  check(times.length&&times.every(t=>/^(?:[01]\d|2[0-3]):[0-5]\d$/.test(t)),"请填写 HH:mm");
  check(tomorrow||clock==="next","请确认预约日期");
  const dates=times.map(t=>cstDay(now+(tomorrow||minuteEpoch(cstDay(now)+" "+t)<=now?86400000:0))+" "+t);
  check(new Set(dates.map(x=>x.slice(0,10))).size===1&&dates.every((d,i)=>!i||d>=dates[i-1]),"连排跨日，请明确日期");
  return dates;
}
function portable(g){
  return Object.fromEntries(fields.filter(k=>g[k]!=null).map(k=>[k,g[k]]));
}
export function interval(policy,k){
  return {minMinutes:120,mode:"warn",backend:false,...policy?.schedule?.all,...policy?.schedule?.[k]};
}
export function localSlots(t,ledger){
  const local=ledger.filter(r=>r.scheduleAt&&r.platform===t.platform&&r.account===t.account&&!["removed","needs_user"].includes(r.state))
    .map(r=>({key:(r.title||r.file)+" ["+r.state+"]",at:r.scheduleAt,accountId:t.accountId,platform:t.platform}));
  if(local.some(r=>!validMinute(r.at)))fail("本机预约时间无法核实");
  return local;
}
export function conflicts(t,others,rule,warn,block=fail){
  for(const r of others){
    if(!r.at||t.platform!==r.platform||t.accountId!==r.accountId)continue;
    const gap=Math.abs(minuteEpoch(t.at)-minuteEpoch(r.at))/60000;
    if(!gap||gap<rule.minMinutes){
      const msg=t.key+" "+t.at+" 与 "+r.key+" "+r.at+(gap?" 间隔不足 "+rule.minMinutes+" 分钟":" 同账号同一分钟预约冲突")+"，请核实或改期";
      if(!gap||rule.mode==="block")block(msg);
      else warn(msg);
    }
  }
}
function mergePolicy(group,patch){
  if(patch.gates)patch.gates={...group.gates,...patch.gates};
  if(patch.schedule){
    for(const [k,v] of Object.entries(patch.schedule))patch.schedule[k]={...group.schedule?.[k],...v};
    patch.schedule={...group.schedule,...patch.schedule};
  }
}
async function restore(changes,args,doc,{group,identities,preferences},{patch,values,skipped}){
  keys(changes,["version","group","identities","preferences"]);
  const {version,group:source,identities:from}=changes;
  check(version===1&&source?.name,"备份版本或备注无效");
  await validate(source,{},true);
  for(const [,v] of keys(from,platforms))check(text(v),"身份提示无效");
  const take=flag=>args[0]===flag&&!!args.shift();
  const copy=take("--copy"),whole=take("--group"),replace=take("--policy");
  const {name,...rest}=source;
  const matches=p=>identities[p]&&from[p]&&(copy||identities[p]===from[p]);
  const local=Object.keys(identities);
  const complete=local.length>0&&local.length===Object.keys(from).length&&local.every(matches);
  for(const [s,v] of keys(changes.preferences,scopes)){
    checkedPrefs(s,v);
    const p=platformOf(s);
    check(from[p],"备份缺身份提示");
    if(!matches(p))skipped.push(s);
    else values[s]=v;
  }
  const groupImpact=[],policyChanges=[];
  function allowed(key,before,requested,impact){
    if(before===undefined||before===requested)return true;
    policyChanges.push({key,before,requested,impact});
    if(!replace)skipped.push(key);
    return replace;
  }
  for(const [k,v] of Object.entries(rest)){
    const neutral=["media","platforms","clock"].includes(k);
    if(k!=="gates"&&k!=="schedule"){
      if(neutral?complete||!local.length:whole&&complete){
        patch[k]=v;groupImpact.push(k);
      }else skipped.push(k);
      continue;
    }
    // 先核各平台，再核仍继承全组间隔的平台。默认硬间隔也受保护。
    for(const scope of Object.keys(v).sort((a,b)=>(a==="all")-(b==="all"))){
      const p=platformOf(scope),global=!platforms.includes(p),key=k+"."+scope;
      if(global?!(whole&&complete):!matches(p)){skipped.push(key);continue;}
      if(global)groupImpact.push(key);
      const prior=group[k]?.[scope],value=v[scope];
      if(k==="gates"){
        if(allowed(key,prior,value))(patch.gates??={})[scope]=value;
        continue;
      }
      for(const [f,x] of Object.entries(value)){
        const impact=[];
        if(f==="minMinutes")for(const platform of global?platforms:[p]){
          if(platform==="mp"||global&&(patch.schedule?.[platform]?.minMinutes??group.schedule?.[platform]?.minMinutes)!=null)continue;
          const before=interval(group,platform);
          if(before.mode==="block"&&x<before.minMinutes)impact.push({platform,before,requested:{...before,minMinutes:x}});
        }
        const old=prior?.[f]??group.schedule?.all?.[f]??impact[0]?.before[f];
        if(allowed(key+"."+f,old,x,impact))((patch.schedule??={})[scope]??={})[f]=x;
      }
    }
  }
  mergePolicy(group,patch);
  const diff={source:name,target:slot,name:group.name,from,local:identities,copy,whole,complete,
    groupImpact,replace,policyChanges,skipped,changes:[]};
  for(const [k,v] of Object.entries({...patch,...values})){
    const before=group[k]??preferences[k]??null,after=k in values?{...before,...v}:v;
    if(digest(before)!==digest(after))diff.changes.push({key:k,before,after});
  }
  return {...diff,approval:digest([home,changes,diff,doc,group])};
}
async function commit(doc,prior){
  const file=preferencesFile(),expected=prior+JSON.stringify(doc)+"\n";
  await replaceFile(file,async tmp=>{
    await createFile(tmp,prior);
    await save(tmp,doc);
    check(await readFile(tmp,"utf8")===expected,"配置预写校验失败");
  });
  check(await readFile(file,"utf8")===expected,"配置回读失败");
}
export const pref=args=>configure(args,"pref");
export const configure=([op="show",arg,...args],mode,profile)=>withLease("groups",async()=>{
  const capture={},groups=await registry(capture);
  if(mode)await route(mode,[op],groups,profile);
  const {doc:previous,accounts}=capture[slot],doc=previous||{},g=groups[slot];
  const prior=previous?JSON.stringify(previous)+"\n":"";
  const accountFor=s=>accounts[platformOf(s)]?.display;
  function keyFor(s){
    const account=accountFor(s);
    check(account,"请先绑定当前平台账号");
    return JSON.stringify([s,account]);
  }
  const pref=mode==="pref"?arg:null;
  const view=()=>({scope:pref,account:accountFor(pref),values:doc[keyFor(pref)]||{}});
  if(mode==="pref"){
    check(args.length<=1&&["show","set","clear"].includes(op),"pref show | set | clear");
    if(op==="show"&&!pref){const {$group,...values}=doc;return values;}
    check(scopes.includes(pref),"请选择支持偏好的平台-体裁");
    if(op==="show")return view();
    if(op==="set")arg={[pref]:JSON.parse(args[0])};
    args=[];
  }
  const group=portable(g);
  if(op==="times"){
    const times=[arg,...args],tomorrow=times.at(-1)==="--tomorrow";
    if(tomorrow)times.pop();
    return resolveTimes(times,g.clock,tomorrow);
  }
  check(op==="import"||!args.length||op==="set"&&args.length===2&&args[0]==="--confirm","参数过多");
  const preferences={},identities={};
  if(["show","export","import"].includes(op))for(const s of scopes){
    const p=platformOf(s),a=accounts[p];
    if(!a?.display)continue;
    identities[p]=p==="bilibili"?a.display+" / "+a.uid:a.display;
    const value=doc[keyFor(s)];
    if(value)preferences[s]=op==="export"?checkedPrefs(s,value):value;
  }
  const current={group,identities,preferences};
  if(op==="show"){
    if(!arg)return {id:slot,...current};
    check(Object.hasOwn(prefKeys,arg),"请选择平台-体裁");
    const {media,platforms,gates,schedule,clock}=g;
    return {media,platforms,gates,schedule,clock,values:preferences[arg]||{}};
  }
  check(arg&&["set","clear","export","import"].includes(op),"config show | set 文件 | clear 项 | export 文件 | import 文件 --profile 组");
  if(op==="export"){
    const parent=await realpath(path.dirname(path.resolve(arg)));
    for(const root of [base,path.dirname(here)])
      check(outside(await realpath(root),parent),"请在配置和安装目录外备份");
    const omitted=group.output?.dir||group.output?.format==="feishu"?["output"]:[];if(omitted.length)delete group.output;
    await validate(group,{},true);
    await createFile(arg,JSON.stringify({version:1,...current},null,2));
    return {exported:slot,omitted};
  }
  const changes=op==="clear"?{}:typeof arg==="string"?await loadJson(arg):arg;
  let patch=changes;
  const values={},skipped=[];
  if(op==="import"){
    patch={};
    const diff=await restore(changes,args,doc,current,{patch,values,skipped});
    if(!args.length)return diff;
    check(args.length===2&&args[0]==="--apply"&&args[1]===diff.approval,"恢复范围、绑定或配置变化，请重新预览");
  }else if(op==="set"){
    keys(patch,[...fields,...scopes]);
    for(const s of scopes)if(Object.hasOwn(patch,s)){values[s]=checkedPrefs(s,patch[s]);delete patch[s];}
    await validate(patch,groups);
    if(patch.output?.format==="feishu"){
      const approval=digest([slot,g,changes,values]);
      for(const [k,t] of Object.entries(patch.output.targets))check(g.accounts[k]===t.account,"飞书目标与绑定不符");
      if(!args.length)return {needs_confirmation:true,targets:patch.output.targets,approval};
      check(args[1]===approval,"请重新确认飞书目标");
    }else check(!args.length,"仅绑定飞书时使用 --confirm");
    mergePolicy(g,patch);
  }else{
    const [s,k,...rest]=arg.split(".");
    check(!rest.length&&k!=="","请指定单项");
    if(fields.includes(s)&&s!=="name"&&!k)patch[s]=null;
    else{
      check(Object.hasOwn(prefKeys,s)&&(!k||prefKeys[s].includes(k)),"请指定可清除项");
      const key=keyFor(s);
      if(!k)delete doc[key];else if(doc[key])delete doc[key][k];
    }
  }
  for(const [s,v] of Object.entries(values)){
    const key=keyFor(s);
    doc[key]={...doc[key],...v};
  }
  doc.$group={...doc.$group,...patch};
  await commit(doc,prior);
  if(pref)return view();
  return mode==="profile"?{id:slot,...g,...patch}:{id:slot,updated:op==="clear"?[arg]:[...Object.keys(patch),...Object.keys(values)],skipped};
},base);
