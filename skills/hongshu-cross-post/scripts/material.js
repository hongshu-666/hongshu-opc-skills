import path from "node:path";
import { readdir, readFile, open, realpath, stat } from "node:fs/promises";
import { createReadStream } from "node:fs";
import { createHash } from "node:crypto";

import {hashBytes,absent} from "./runtime.js";
import {digest,check,fail} from "./control.js";
import {validateChoices} from "./config.js";
export {digest};

const photoExt=/\.(png|jpe?g|webp)$/i,videoExt=/\.(mp4|mov|m4v|webm)$/i;
const clean=text=>String(text??"").replace(/^\uFEFF/,"").replace(/\r\n?/g,"\n").trim();
const optional=async file=>clean(await readFile(file,"utf8").catch(absent));
const png=Buffer.from("89504e470d0a1a0a","hex"),jpg=Buffer.from("ffd8ff","hex");
function format(b){
  if(b.subarray(0,8).equals(png))return "png";
  if(b.subarray(0,3).equals(jpg))return "jpg";
  if(b.toString("ascii",0,4)==="RIFF"&&b.toString("ascii",8,12)==="WEBP")return "webp";
}
function dimensions(buf){
  const kind=format(buf);
  if(kind==="png"&&buf.length>=24)return [buf.readUInt32BE(16),buf.readUInt32BE(20)];
  if(kind==="webp"&&buf.length>=30){
    const code=buf.toString("ascii",12,16);
    if(code==="VP8X")return [1+buf.readUIntLE(24,3),1+buf.readUIntLE(27,3)];
    if(code==="VP8 "&&buf.readUIntBE(23,3)===0x9d012a)return [buf.readUInt16LE(26)&16383,buf.readUInt16LE(28)&16383];
    if(code==="VP8L"&&buf[20]===47){
      const bits=buf.readUInt32LE(21);
      return [(bits&16383)+1,((bits>>>14)&16383)+1];
    }
  }
  if(kind==="jpg")for(let i=2;i+9<buf.length&&buf[i]===255;){
    const marker=buf[i+1];
    if(marker===255){i++;continue;}
    if(marker>=192&&marker<=207&&![196,200,204].includes(marker))return [buf.readUInt16BE(i+7),buf.readUInt16BE(i+5)];
    const len=buf.readUInt16BE(i+2);
    if(len<2)break;
    i+=len+2;
  }
}
async function aspect(file){
  const fd=await open(file,"r");
  try{
    const {buffer,bytesRead}=await fd.read(Buffer.alloc(512*1024));
    const [w,h]=dimensions(buffer.subarray(0,bytesRead))||[];
    const pair=[[4,3],[16,9],[9,16],[3,4]].find(([x,y])=>Math.abs(w*y/(h*x)-1)<=.008);
    return pair?.join(":");
  }finally{await fd.close();}
}
const sourceHashes=new Map();
async function fingerprint(file){
  const {dev,ino,size,ctimeNs,mtimeNs}=await stat(file,{bigint:true});
  return [dev,ino,size,ctimeNs,mtimeNs].join("/");
}
async function sourceHash(file){
  const token=await fingerprint(file),cached=sourceHashes.get(file);
  if(cached?.token===token)return cached.hash;
  const hash=createHash("sha256");
  for await(const block of createReadStream(file))hash.update(block);
  check(token===await fingerprint(file),"读取期间素材发生变化");
  const result=hash.digest("hex");
  sourceHashes.set(file,{token,hash:result});
  return result;
}
async function asset(raw,folder,name){
  const file=await realpath(raw),st=await stat(file);
  check(st.isFile()&&st.size,"无效或空文件 "+raw);
  let sha256;
  if(folder){
    check(path.dirname(file)===folder,"正式图不在选定素材目录 "+name);
    check(st.size<=10000000,"单张图片超过 10 MB "+name);
    const data=await readFile(file);
    check(format(data)&&data.length===st.size,"图片格式或大小异常 "+name);
    sha256=hashBytes(data);
  }else sha256=await sourceHash(file);
  return {file,name:name??path.basename(file),bytes:st.size,sha256};
}
const coverRoles={douyin:["portrait","landscape"],xhs:["portrait"],channels:["portrait"],bilibili:["landscape","wide"]};
export function platformAssets(assets,k){
  return Object.fromEntries(Object.entries(assets).filter(([role])=>role==="video"||coverRoles[k].includes(role)));
}
async function videoMaterial(job,folder){
  const entries=(await readdir(folder,{withFileTypes:true})).filter(e=>e.isFile()&&!e.name.startsWith(".")).map(e=>e.name);
  const videos=entries.filter(n=>videoExt.test(n)),images=[];
  const name=job.video??(videos.length===1?videos[0]:undefined);
  check(job.videoPath&&path.isAbsolute(job.videoPath)||videos.includes(name),"未找到选定视频文件");
  const video=job.videoPath||path.join(folder,name);
  check(videoExt.test(video),"视频格式无法识别");
  const selected={video:await asset(video)};
  for(const n of entries.filter(n=>photoExt.test(n)))images.push({name:n,ratio:await aspect(path.join(folder,n))});
  const roles=new Set(job.targets.flatMap(t=>coverRoles[t.platform]));
  for(const [role,ratios] of Object.entries({portrait:["9:16","3:4"],landscape:["4:3"],wide:["16:9"]})){
    if(!roles.has(role))continue;
    for(const ratio of ratios){
      const same=images.filter(i=>i.ratio===ratio&&(!job[role]||job[role]===i.name)).sort((a,b)=>a.name.length-b.name.length);
      if(!same.length)continue;
      if(same.length>1){
        const hashes=await Promise.all(same.map(i=>sourceHash(path.join(folder,i.name))));
        check(new Set(hashes).size===1,role+" 封面有不同版本，请指定 "+same.map(i=>i.name).join("、"));
      }
      selected[role]=await asset(path.join(folder,same[0].name));
      break;
    }
    check(selected[role],role+" 需要 "+ratios.join(" 或 ")+" 的原图，请核实像素尺寸");
  }
  return selected;
}

function numbered(names){
  const entries=names.filter(n=>photoExt.test(n)&&!n.includes("总览")).map(name=>({
    name,n:Number(path.parse(name).name.match(/(\d+)(?:页)?$/u)?.[1])
  }));
  if(entries.length>1 && (entries.some(e=>Number.isNaN(e.n))||new Set(entries.map(e=>e.n)).size!==entries.length))
    fail("请提供正式图片页序，文件名无法唯一排序");
  entries.sort((a,b)=>a.n-b.n);
  if(entries.some((e,i)=>i&&e.n!==entries[i-1].n+1))fail("正式图页码不连续，请核对缺页");
  return entries.map(e=>e.name);
}
export async function readAssets(job){
  const folder=await realpath(job.folder);
  if(job.type!=="photo")return videoMaterial(job,folder);
  const names=await readdir(folder),raw=await optional(path.join(folder,"制作记录.json"));
  const spec=raw?JSON.parse(raw):{},txt=await optional(path.join(folder,"发布文案.txt"));
  const separator=raw?"\n\n":"\n";
  const split=txt.indexOf(separator);
  const metaTitle=clean(spec.publish_title||spec.title),metaBody=clean(spec.publish_copy);
  const titleFromTxt=split>=0?txt.slice(0,split):(raw?"":txt);
  const hasHeader=titleFromTxt && (!metaTitle || titleFromTxt===metaTitle);
  const textBody=hasHeader?(split<0?"":txt.slice(split+separator.length)):txt;
  if(metaBody&&txt&&metaBody!==clean(textBody))fail("发布文案.txt 与制作记录的标题或正文不一致");
  const title=clean(job.title??(metaTitle||titleFromTxt)),body=clean(job.body??(metaBody||textBody));
  const topics=job.topics??[],caption=withTopics(body,topics,true);
  const head=[...title].length,total=[...caption].length;
  if(head>20||total>1000)fail("标题或含话题的正文超限："+head+"/20，"+total+"/1000");
  if(job.targets?.some(t=>t.platform!=="douyin")&&!title)fail("小红书或公众号贴图缺标题");
  const pages=spec.result?.pages;
  if(raw && (!Array.isArray(pages)||!pages.length))fail("制作记录缺正式页清单，请核对 result.pages");
  const filename=p=>String(p.file??"").split(/[\\/]/).pop();
  const fallback=raw&&pages.some(p=>p.reused&&!names.includes(filename(p)))?numbered(names):null;
  const ordered=raw?pages.map((p,i)=>{
    if(p.physical_page!=null && p.physical_page!==i+1)fail("制作记录页序冲突");
    const rawName=filename(p);
    const n=p.reused&&!names.includes(rawName)&&fallback?.length===pages.length?fallback[i]:rawName;
    if(!n||!photoExt.test(n)||n.includes("总览"))fail("正式页记录包含无效文件或总览图");return n;
  }):numbered(names);
  if(ordered.length<1||ordered.length>18||new Set(ordered).size!==ordered.length)fail("正式图需为1–18张且无重复页名");
  const photos=[];
  for(const name of ordered)photos.push(await asset(path.join(folder,name),folder,name));
  return {title,body,caption,topics,photos,signature:digest(photos.map(p=>p.sha256))};
}

export function assetHash(a) {
  return a.photos ? digest([a.signature,a.title,a.caption]) : digest(Object.entries(a).map(([role,v])=>[role,v.sha256]));
}

// URL 不拆，连写标签只需首个边界。
export function topicParts(text) {
  return text.split(/(https?:\/\/\S+|(?<![\p{L}\p{N}\p{M}_/#])(?:#[^\s#，。！？、；：,.!?;:（）【】《》]+(?:\.[^\s#，。！？、；：,.!?;:（）【】《》]+)*)+)/giu)
    .flatMap((s,i)=>i%2 && s.startsWith("#")?s.slice(1).split("#").map(name=>({name,s:"#"+name})):[{s}]);
}
function bodyTopics(text){
  return new Set(topicParts(text).map(part=>part.name).filter(Boolean));
}
// 图文与视频号按空白分词。
const plainTopics=body=>new Set(Array.from(body.matchAll(/(?:^|\s)#([^\s#，。！？、]+)/gu),m=>m[1]));
function namesOf(topics,photo=false){
  check(Array.isArray(topics)&&topics.every(n=>typeof n==="string"&&n&&n.trim()===n&&!n.startsWith("#")&&
    (!photo||!/[#\s]/u.test(n))),"请逐项填写裸话题名，无话题用空数组");
  const names=[...new Set(topics)];
  check(!photo||names.length===topics.length,"图文话题不能重复");
  return names;
}
function withTopics(body,topics,photo=false){
  const present=photo?plainTopics(body):bodyTopics(body);
  const missing=namesOf(topics,photo).filter(n=>!present.has(n)).map(n=>"#"+n);
  return [body,missing.join(" ")].filter(Boolean).join(photo?"\n\n":" ");
}
export function topicNames(t,editing=false) {
  const names=namesOf(t.topics);
  const actual=t.platform==="channels"?plainTopics(t.body):t.platform==="bilibili"?[]:bodyTopics(t.body);
  if(editing&&t.platform==="xhs"&&names.some(n=>!actual.has(n)))fail("请核对正文与话题名");
  for(const name of actual)if(!names.includes(name))fail("正文中有未核对的话题 "+name);
  return names;
}
function biliBody(t) {
  if(!t.topics.length)return t.body;
  const names = t.topics.slice().sort((a,b) => b.length-a.length)
    .map(name => name.replace(/[.*+?^$(){}|[\]\\]/g, "\\$&"));
  // 只去完整已选标签，保留 URL。
  const tag = "#(?:" + names.join("|") + ")(?=$|[\\s#，。！？、；：,.!?;:）】》])";
  const token = new RegExp("https?://[^\\s]+|(?<![A-Za-z0-9_/#])(?:" + tag + ")+", "gu");
  return t.body.split(/\r?\n/).flatMap(line => {
    let prose = "", end = 0, removed = false;
    for (const match of line.matchAll(token)) {
      if (!match[0].startsWith("#")) continue;
      removed = true;
      prose += line.slice(end, match.index);
      end = match.index + match[0].length;
      if (!prose.trim() || /[ \t]$/.test(prose))
        while (end < line.length && /[ \t]/.test(line[end])) end++;
    }
    if (!removed) return [line];
    prose = (prose + line.slice(end)).trimEnd();
    return prose && !/^[\s，、,；;]+$/u.test(prose) ? [prose] : [];
  }).join("\n").trim();
}

export function videoFields(t,item){
  for(const f of ["title","body","topics","durationSeconds","shortTitle","options"])t[f]??=item[f];
  t.topics??=[];t.body??="";
  const k=t.platform;
  check(t.title?.trim()&&typeof t.body==="string","缺少视频标题或正文");
  validateChoices(t,false);
  if(k==="channels"){
    check(typeof t.shortTitle==="string"&&t.shortTitle.trim(),"请提供视频号短标题");
    t.body=[t.title,t.topics.map(n=>"#"+n).join(" ")].filter(Boolean).join("\n");
  }else if(k!=="bilibili"){
    t.body=withTopics(t.body,t.topics);
    check([...t.title].length<=(k==="xhs"?20:30)&&[...t.body].length<=1000,k+" 标题或正文超限");
  }
  topicNames(t);
  if(k==="bilibili"){
    t.body=biliBody(t);
    for(const match of t.body.matchAll(/(?:^|\s)#([\p{L}\p{N}_]+)(?=$|[\s#，。！？、；：,.!?;:])/gu))
      fail("请把「"+match[1]+"」加入 B站独立标签");
  }
  if(k==="douyin"&&t.declaration!=null)check(typeof t.declaration.value==="string"&&t.declaration.value.trim(),"请核对视频声明");
}
