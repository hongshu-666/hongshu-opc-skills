import {createFile,loadJson,here,outside,base,home,slot,privateDir,slotDir,check,read,replace,digest,
  fail,accountFile,binding,registryFile,preferencesFile,registry,platformNames as platforms,canonical,
  uint,object,validMedia,unique,route,withLease,prefKeys,social,cst,minuteEpoch,validMinute,
  join,dirname,resolve,realpath,lstat} from "./control.js";
import {randomBytes} from "node:crypto";
import {mkdir} from "node:fs/promises";

const withGroups=fn=>withLease("groups",fn,base);
async function saveRegistry(groups){
  const stored=await read(registryFile)??{};
  for(const [id,g] of entries(groups))stored[id]={...(stored[id]||{name:g.name}),accounts:g.accounts};
  await replace(registryFile,stored);
}
export async function register(discovered){
  await withGroups(async()=>{
    const groups=await registry(),g=groups[slot];
    for(const [k,a] of discovered){
      const value=a.uid||a.display;
      unique(groups,slot,k,value);
      if(g.accounts[k] && canonical(g.accounts[k])!==canonical(value))fail(k+" 与原绑定不同，请另建账号组");
      g.accounts[k]=value;
    }
    await privateDir(join(home,"accounts"));
    for(const [k,a] of discovered){
      const old=await binding(k);
      if(old?.display!==a.display||old?.uid!==a.uid)await replace(accountFile(k),a);
    }
    await saveRegistry(groups);
  });
}
function validName(groups,id,name){
  if(typeof name!=="string"||!/^[\p{L}\p{N} _-]{1,40}$/u.test(name)||name.trim()!==name||name.startsWith("-")||/^[a-f0-9]{16}$/i.test(name)||
     canonical(name)==="default"||entries(groups).some(([key,g])=>key!==id&&canonical(g.name)===canonical(name)))fail("请使用唯一、非空的账号组备注名");
  return name;
}
export async function profiles([op,arg,...rest],specified){
  if(op==="list"&&!arg)return registry();
  if(!arg||rest.length||!["add","set"].includes(op))fail("profile list | add 备注 | set 配置文件");
  if(op==="set")return configure(["set",arg],"profile",specified);
  return withGroups(async()=>{
    const groups=await registry(),id=randomBytes(8).toString("hex"),dir=slotDir(id);
    const name=validName(groups,id,arg);
    await privateDir(dirname(dir));
    if((await lstat(dirname(dir))).isSymbolicLink())fail("账号组目录异常");
    await mkdir(dir,{mode:0o700});
    groups[id]={name,accounts:{}};
    await saveRegistry(groups);return {id,...groups[id]};
  });
}

const fields=["name","media","platforms","rules","output","gates","schedule","clock","management","stats","startMonth"];
const platformOf=scope=>scope.split("-")[0];
const scopes=Object.keys(prefKeys),entries=Object.entries;
const text=s=>typeof s==="string"&&!!s.trim();
function keys(o,allowed){
  check(object(o),"配置需为对象");
  const pairs=entries(o);
  for(const [k] of pairs)check(allowed.includes(k),"不支持的配置项 "+k);
  return pairs;
}
export function musicRequest(value){
  if(value===false||value==null||value==="")return null;
  const v=typeof value==="string"?{title:value}:value;
  keys(v,["title","source","artist","duration","fallback","exclude","onMissing"]);
  const m={source:"search",fallback:[],exclude:[],onMissing:"pause",...v};
  check(text(m.title)&&(!("artist" in m)||text(m.artist))&&["favorites","search"].includes(m.source)&&
    ["pause","silent"].includes(m.onMissing),"请核对歌名、歌手、来源和缺曲处理");
  check(Array.isArray(m.fallback)&&Array.isArray(m.exclude)&&(!m.fallback.length||m.duration),"备选需指定首选时长");
  const versions=[...m.fallback,...m.exclude];
  if("duration" in m)versions.push(m.duration);
  check(versions.every(d=>typeof d==="string"&&/^\d\d:[0-5]\d$/.test(d)&&d!=="00:00")&&
    new Set(versions).size===versions.length,"配乐时长需用 mm:ss，首选、备选与禁用不可重复");
  m.title=m.title.trim();
  if(m.artist)m.artist=m.artist.trim();
  return m;
}
export const biliOriginal = "内容为自制：未经作者允许，禁止转载";

const original=["原创","原创声明","声明原创"],selfMade=["自制",biliOriginal];
export function validateChoices({platform:k,declaration:d,options,...t},photo){
  const allowed=k==="bilibili"?selfMade:k==="xhs"||k==="channels"?original:[];
  if(allowed===selfMade){
    check(allowed.includes(d?.value),"B站仅支持自制视频");
    check(text(d.category)&&d.category!==biliOriginal,"请补齐B站创作声明类别");
  }
  if(allowed===original){
    if(!photo)check(allowed.includes(d?.value),"请核对本次原创声明意愿");
    const terms=(photo?t:d)?.acceptOriginalTerms;
    check(!photo||t.original===undefined||typeof t.original==="boolean","original 必须为布尔值");
    check(terms===undefined||typeof terms==="boolean","acceptOriginalTerms 必须为布尔值");
  }
  if(!photo&&options!=null)check(Array.isArray(options)&&options.every(v=>allowed.includes(v)),"options 仅可重复已选原创或自制声明");
}
export function checkedPrefs(scope,values){
  check(scopes.includes(scope),"请选择支持偏好的平台-体裁");
  const platform=platformOf(scope);
  for(const [k,v] of keys(values,prefKeys[scope])){
    if(k==="action")check(v==="draft","只能记住草稿动作");
    else if(k==="music")check(v===false||musicRequest(v),"配乐缺曲名");
    else if(k!=="declaration")check(typeof v==="boolean","偏好需要布尔值");
    else if(platform==="douyin")check(text(v),"声明需为平台选项原文");
    else{
      keys(v,platform==="bilibili"?["value","category"]:["value"]);
      validateChoices({platform,declaration:v},false);
    }
  }
  return values;
}
const list=v=>Array.isArray(v)&&v.length&&v.every(p=>platforms.includes(p));
async function validate(group,groups){
  for(const [k,v] of keys(group,fields)){
    if(k==="name")validName(groups||{},slot,v);
    if(k==="media")check(validMedia(v),"体裁无效");
    if(k==="platforms")check(list(v),"平台无效");
    if(k==="management")check(["builtin","external"].includes(v),"数据管理方式无效");
    if(k==="clock")check(["ask","next"].includes(v),"日期策略无效");
    if(k==="stats")for(const [f,x] of keys(v,["media","minAgeDays","platforms"]))
      check(f==="media"?validMedia(x):f==="platforms"?list(x):uint(x),"统计范围或入表日龄无效");
    if(k==="startMonth"||k==="rules"&&(v!==null||!groups))
      (await import("./clean.js")).validateRules(k==="rules"?v:{startMonth:v});
    if(k==="output"&&(v!==null||!groups)){
      if(!groups)check(!Object.hasOwn(v,"dir")&&v.format!=="feishu","本机去向须另行指定");
      await (await import("./ledger.js")).validateOutput(v);
    }
    if(k==="gates")for(const [s,a] of keys(v,["photo","video",...platforms,...scopes]))
      check(["allow","explicit","deny"].includes(a)||a==="draft"&&/^(mp|xhs)(-photo)?$/.test(s),"体裁授权策略无效");
    if(k==="schedule")for(const [s,rule] of keys(v,["all",...scheduled]))
      for(const [f,n] of keys(rule,["minMinutes","mode","backend"]))
        check(f==="mode"?["warn","block"].includes(n):f==="minMinutes"?uint(n)&&n<=525600:
          typeof n==="boolean"&&(!n||social(s)),"排期策略无效，后台核查仅支持抖音和小红书");
  }
}
const scheduled=platforms.filter(p=>p!=="mp");
const cstDay=ms=>cst(ms).slice(0,10);
export function resolveTimes(times,clock,tomorrow,now=Date.now()){
  check(times.length&&times.every(t=>/^(?:[01]\d|2[0-3]):[0-5]\d$/.test(t)),"请填写 HH:mm");
  check(tomorrow||clock==="next","请确认预约日期");
  const today=cstDay(now),next=cstDay(now+86400000);
  const dates=times.map(t=>(tomorrow||minuteEpoch(today+" "+t)<=now?next:today)+" "+t);
  check(dates.every((d,i)=>!i||d>=dates[i-1]&&d.startsWith(dates[0].slice(0,10))),"连排跨日，请明确日期");
  return dates;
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
// set 与 import 使用相同的逐字段更新。排期先处理平台，再处理全组继承项。
function merge(g,patch){
  for(const k of ["stats","gates","schedule"])if(patch[k]){
    if(k==="schedule")for(const p in patch[k])patch[k][p]={...g[k]?.[p],...patch[k][p]};
    patch[k]={...g[k],...patch[k]};
  }
}
async function restore(src,args,doc,{group:g,identities:local,preferences},patch,values,skipped){
  keys(src,["version","group","identities","preferences"]);
  const {group,identities:from}=src;
  check(src.version===1&&group?.name,"备份版本或备注无效");
  await validate(group);
  for(const [,v] of keys(from,platforms))check(text(v),"身份提示无效");
  const take=f=>args[0]===f&&!!args.shift();
  const copy=take("--copy"),whole=take("--group"),replace=take("--policy");
  const same=p=>from[p]&&local[p]&&(copy||local[p]===from[p]);
  const ids=Object.keys(local),complete=!!ids.length&&ids.length===Object.keys(from).length&&ids.every(same);
  const groupImpact=[],policyChanges=[],changes=[];
  function inScope(key,p,neutral=false){
    const bound=platforms.includes(p);
    if(bound?same(p):neutral?!ids.length||complete:whole&&complete){
      if(!bound)groupImpact.push(key);
      return true;
    }
    skipped.push(key);
  }
  for(const [s,v] of keys(src.preferences,scopes)){
    const p=platformOf(s);
    check(from[p],"备份缺身份提示");
    checkedPrefs(s,v);
    if(inScope(s,p))values[s]=v;
  }
  function policy(key,before,requested,impact){
    if(before===undefined||before===requested)return true;
    policyChanges.push({key,before,requested,impact});
    if(!replace)skipped.push(key);
    return replace;
  }
  const {name,gates={},schedule={},...rest}=group;
  for(const [k,v] of entries(rest))if(inScope(k,null,["media","platforms","clock"].includes(k)))patch[k]=v;
  for(const [s,v] of entries(gates)){
    const key="gates."+s;
    if(inScope(key,platformOf(s))&&policy(key,g.gates?.[s],v))(patch.gates??={})[s]=v;
  }
  for(const p of [...scheduled,"all"]){
    const key="schedule."+p;
    if(!schedule[p]||!inScope(key,p))continue;
    for(const [f,v] of entries(schedule[p])){
      const impact=[];
      if(f==="minMinutes")for(const platform of p==="all"?scheduled:[p]){
        if(p==="all"&&(patch.schedule?.[platform]?.minMinutes??g.schedule?.[platform]?.minMinutes)!=null)continue;
        const before=interval(g,platform);
        if(before.mode==="block"&&v<before.minMinutes)impact.push({platform,before,requested:{...before,minMinutes:v}});
      }
      const prior=g.schedule?.[p]?.[f]??g.schedule?.all?.[f]??impact[0]?.before[f];
      if(policy(key+"."+f,prior,v,impact))((patch.schedule??={})[p]??={})[f]=v;
    }
  }
  merge(g,patch);
  for(const [key,v] of entries({...patch,...values})){
    const before=g[key]??preferences[key]??null,after=key in values?{...before,...v}:v;
    if(digest(before)!==digest(after))changes.push({key,before,after});
  }
  const diff={source:name,target:slot,name:g.name,from,local,copy,whole,complete,groupImpact,replace,policyChanges,skipped,changes};
  return {...diff,approval:digest([home,src,diff,doc,g])};
}
export const configure=([op="show",arg,...args],mode,profile)=>withGroups(async()=>{
  const active={},groups=await registry(active);
  if(mode)await route(mode,[op],groups,profile);
  const g=groups[slot],{accounts,doc:stored}=active[slot],doc=stored||{};
  const display=s=>accounts[platformOf(s)]?.display;
  const key=s=>JSON.stringify([s,display(s)||fail("请先绑定当前平台账号")]);
  const scope=mode==="pref"&&arg;
  const view=()=>({scope,account:display(scope),values:doc[key(scope)]||{}});
  // 旧 pref 只转换参数和返回值。
  if(mode==="pref"){
    check(args.length<=1&&["show","set","clear"].includes(op),"pref show | set | clear");
    if(op==="show"&&!scope){const {$group,...all}=doc;return all;}
    check(scopes.includes(scope),"请选择平台-体裁");
    if(op==="show")return view();
    if(op==="set")arg={[scope]:JSON.parse(args.shift())};
    args=[];
  }
  if(op==="times"){
    const times=[arg,...args],tomorrow=times.at(-1)==="--tomorrow";
    return resolveTimes(tomorrow?times.slice(0,-1):times,g.clock,tomorrow);
  }
  check(op==="import"||!args.length||op==="set"&&args.length===2&&args[0]==="--confirm","参数过多");
  const preferences={},identities={},group={},current={group,identities,preferences};
  for(const k of fields)if(g[k]!=null)group[k]=g[k];
  for(const [k,a] of entries(accounts))identities[k]=k==="bilibili"?a.display+" / "+a.uid:a.display;
  for(const s of scopes)if(display(s)&&doc[key(s)])preferences[s]=doc[key(s)];
  if(op==="show"){
    if(!arg)return {id:slot,...current};
    check(scopes.includes(arg),"请选择平台-体裁");
    const {media,platforms,gates,schedule,clock}=g;
    return {media,platforms,gates,schedule,clock,values:preferences[arg]||{}};
  }
  check(arg&&["set","clear","export","import"].includes(op),"config show | set 文件 | clear 项 | export 文件 | import 文件 --profile 组");
  if(op==="export"){
    const parent=await realpath(dirname(resolve(arg)));
    for(const dir of [base,dirname(here)])check(outside(await realpath(dir),parent),"请在配置和安装目录外备份");
    const omitted=group.output?.dir||group.output?.format==="feishu"?["output"]:[];
    if(omitted.length)delete group.output;
    for(const [s,v] of entries(preferences))checkedPrefs(s,v);
    await validate(group);
    await createFile(arg,JSON.stringify({version:1,...current},null,2));
    return {exported:slot,omitted};
  }
  const patch={},values={},skipped=[];
  if(op==="clear"){
    const [s,f,...rest]=arg.split(".");
    check(!rest.length&&f!=="","请指定单项");
    if(arg==="stats.platforms"){patch.stats={...g.stats};delete patch.stats.platforms;}
    else if(fields.includes(s)&&s!=="name"&&!f)patch[s]=null;
    else{
      check(scopes.includes(s)&&(!f||prefKeys[s].includes(f)),"请指定可清除项");
      const id=key(s);
      if(f)delete doc[id]?.[f];else delete doc[id];
    }
  }else{
    const src=typeof arg==="string"?await loadJson(arg):arg;
    if(op==="import"){
      const diff=await restore(src,args,doc,current,patch,values,skipped);
      if(!args.length)return diff;
      check(args.length===2&&args[0]==="--apply"&&args[1]===diff.approval,"恢复范围、绑定或配置变化，请重新预览");
    }else{
      for(const [k,v] of keys(src,[...fields,...scopes])){
        if(scopes.includes(k))values[k]=checkedPrefs(k,v);
        else patch[k]=v;
      }
      await validate(patch,groups);
      if(patch.output?.format==="feishu"){
        const {targets}=patch.output,approval=digest([slot,g,patch,values]);
        for(const [k,t] of entries(targets))check(g.accounts[k]===t.account,"飞书目标与绑定不符");
        if(!args.length)return {needs_confirmation:true,targets,approval};
        check(args[1]===approval,"请重新确认飞书目标");
      }else check(!args.length,"仅绑定飞书时使用 --confirm");
      merge(g,patch);
    }
  }
  for(const [s,v] of entries(values)){
    const id=key(s);
    doc[id]={...doc[id],...v};
  }
  doc.$group={...doc.$group,...patch};
  await replace(preferencesFile(),doc);
  if(scope)return view();
  if(mode==="profile")return {id:slot,...g,...patch};
  return {id:slot,updated:op==="clear"?[arg]:Object.keys({...patch,...values}),skipped};
});
