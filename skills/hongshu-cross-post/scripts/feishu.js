import {check,digest,native} from "./control.js";
import {spawnSync} from "node:child_process";
import {mpLink} from "./collect.js";
import {title,status,values,totals} from "./ledger.js";

const links={
  douyin:a=>"https://www.douyin.com/"+(a.media==="video"?"video/":"note/")+a.workId,
  xhs:a=>"https://www.xiaohongshu.com/explore/"+a.workId,
  bilibili:a=>"https://www.bilibili.com/video/"+a.workId
};
const metrics=["播放／阅读","点赞","转粉"];
const summary=["月份","在架作品数量",...metrics],detail=["发布日期","作品标题",...metrics,"状态"];
const object=v=>v&&typeof v==="object"&&!Array.isArray(v);
export function validate(out){
  const seen=new Set();
  check(object(out.targets)&&Object.keys(out.targets).length&&Object.keys(out).length===2,"请指定飞书 targets");
  for(const [k,t] of Object.entries(out.targets)){
    check(k==="mp"||Object.hasOwn(links,k),"该平台无已核实的永久公开链接，请使用本地导出");
    check(object(t)&&Object.keys(t).length===3&&typeof t.account==="string"&&t.account.trim(),"目标平台或账号不明");
    const tabs=object(t.detail)?Object.entries(t.detail):[["all",t.detail]];
    check(tabs.length&&tabs.every(([m])=>m==="all"&&tabs.length===1||/^20\d\d-(0[1-9]|1[012])$/.test(m)),"月份映射无效");
    for(const ref of [t.home,...tabs.map(t=>t[1])]){
      check(typeof ref==="string"&&/^[\w-]+\/[\w-]+$/.test(ref)&&!seen.has(ref),"请核对子表，禁止复用");
      seen.add(ref);
    }
  }
}
function call(ref,op,args=[],writes){
  const [book,id]=ref.split("/");
  for(let n=0;n<2;n++){
    const r=spawnSync("lark-cli",["sheets","+"+op,"--as","user","--spreadsheet-token",book,
      ...(["workbook-info","cells-set"].includes(op)?[]:["--sheet-id",id]),...args],
      {encoding:"utf8",input:JSON.stringify(writes),maxBuffer:16777216,timeout:30000});
    let result;
    try{result=JSON.parse(r.stdout);}catch{}
    const d=result?.data;
    if(r.status===0&&result?.ok&&result.identity==="user"&&object(d)&&!d.has_more&&!d.truncated)return d;
    const reason=String(r.error?.code||result?.error?.message||result?.msg||r.stderr||
      (d?"回读不完整":"未收到有效结果")).replace(/https?:\S+|[\w-]{22,}/g,"[已隐藏]").slice(0,180);
    if(writes||n||!/timeout|ETIMEDOUT|ECONNRESET|EAI_AGAIN|超时|\b(?:429|50[234])\b/i.test(reason))
      throw Error(op+" "+reason);
  }
}
const column=n=>n?column(Math.floor((n-1)/26))+String.fromCharCode(65+(n-1)%26):"";
const filled=c=>c.rich_text?.length||c.multiple_values?.length||c.value!=null&&c.value!=="";
function grid(ref,head,books){
  const [book,id]=ref.split("/");
  if(!books.has(book))books.set(book,call(ref,"workbook-info").sheets);
  const tabs=books.get(book).filter(t=>t.sheet_id===id),t=tabs[0];
  const info=call(ref,"sheet-info",["--include","hidden_rows,hidden_cols,merges"]);
  check(tabs.length===1&&!t.is_hidden&&Number.isInteger(t.column_count)&&t.column_count>=head.length&&t.row_count>=1&&
    !(t.merged_cells_count>0)&&[info.hidden_rows,info.hidden_columns,info.hidden_cols,info.merged_cells,info.merges]
      .every(v=>v===undefined||Array.isArray(v)&&!v.length),"请核对子表列数、隐藏行列或合并格");
  // 读满物理列，右侧空列不参与写入和对账。
  const rows=[],width=t.column_count,step=Math.max(1,Math.floor(12000/width));
  for(let n=1;n<=t.row_count;n+=step){
    const end=Math.min(n+step-1,t.row_count),area="A"+n+":"+column(width)+end;
    const [b]=call(ref,"cells-get",["--range",area,"--include","value,formula,style","--max-chars","5000000"]).ranges;
    check(!b.truncated&&b.actual_range===area&&b.col_indices.length===width&&
      b.col_indices.every((c,i)=>c===column(i+1))&&b.cells.length===end-n+1,"飞书读页不完整");
    b.cells.forEach((r,i)=>{
      check(b.row_indices[i]===n+i&&r.length===width&&!r.some(c=>c.formula),"行号或公式冲突");
      check(!r.slice(head.length).some(filled),"飞书右侧有多余列内容");
      rows.push(r.slice(0,head.length));
    });
  }
  check(head.every((v,i)=>rows[0][i].value===v),"飞书表头不符");
  return rows;
}
function url(a){
  if(a.platform==="mp")return mpLink(a.link);
  if(native(a.platform,a.workId))return links[a.platform]?.(a);
}
const cell=v=>typeof v==="number"?{value:v,cell_styles:{number_format:"#,##0"}}:{value:v??""};
const label=value=>({value,cell_styles:{number_format:"@"}});
const link=c=>c.rich_text?.length===1&&c.rich_text[0].link;
const sameNumber=(v,n)=>v===n||v===String(n)||v===String(n).replace(/\B(?=(\d{3})+$)/g,",");
function changes(ref,head,expected,rows,startMonth){
  const home=head===summary,existing=new Map(),patch=[],sid=ref.split("/")[1];
  let tail=1;
  rows.slice(1).forEach((r,i)=>{
    if(!r.some(filled))return;
    const key=home?r[0].value:link(r[1]);
    const archived=home&&typeof key==="string"&&key<startMonth&&/^\d{4}-(0[1-9]|1[012])$/.test(key);
    check(key&&!existing.has(key)&&(archived||expected.has(key)&&expected.get(key)[0].value===r[0].value),"链接、月份或作品身份冲突，待核实");
    existing.set(key,i+2);tail=i+2;
  });
  for(const [key,cells] of expected){
    const n=existing.get(key)||++tail;
    check(n<=rows.length,"子表空间不足，请先扩行");
    const before=rows[n-1];
    const same=cells.every((c,i)=>{
      const old=before[i];
      if(c.rich_text)return link(old)===key&&old.rich_text[0].text===c.rich_text[0].text;
      return (typeof c.value==="number"?sameNumber(old.value,c.value):(old.value??"")===c.value)&&
        (!c.cell_styles||old.cell_styles?.number_format===c.cell_styles.number_format);
    });
    if(!same)patch.push({sheet_id:sid,range:"A"+n+":"+column(head.length)+n,cells:[cells]});
  }
  return patch;
}
export function sync(out,data,keys,accounts,startMonth){
  const tasks=[],heads=[],missing=[];
  for(const k of new Set(keys)){
    const t=out.targets[k];
    check(t&&accounts[k]===t.account,"飞书目标未绑定或账号不符 "+k);
    const pending=data.pending.filter(a=>a.platform===k);
    if(pending.length)throw Error("存在待核实项 "+k+"（"+pending.length+" 条："+pending[0].reason+"）");
    const months=new Map(),links=new Set(),home=new Map();
    for(const a of data.rows.filter(a=>a.platform===k&&["published","deleted"].includes(a.state))){
      const m=a.time.slice(0,7),u=url(a);
      check(a.account===t.account&&u&&!links.has(u),"账号、链接或编号冲突");
      links.add(u);
      if(!months.has(m))months.set(m,[]);
      months.get(m).push(a);
    }
    const tabs=object(t.detail)?t.detail:{all:t.detail};
    for(const [m,list] of months){
      if(!tabs.all&&!tabs[m]){missing.push([k,m]);continue;}
      if(!startMonth||m>=startMonth)home.set(m,[label(m),...totals(list).map(cell)]);
    }
    for(const [m,ref] of Object.entries(tabs)){
      const expected=new Map();
      for(const a of m==="all"?[...months.values()].flat():months.get(m)||[]){
        const u=url(a);
        expected.set(u,[label(a.time.slice(0,10)),{rich_text:[{type:"link",link:u,text:title(a)}]},...values(a).map(cell),cell(status(a))]);
      }
      tasks.push([ref,detail,expected]);
    }
    heads.push([t.home,summary,home]);
  }
  if(missing.length)return {error:"missing_month_sheet",missing};
  // 全部预检通过才写，明细核对成功后再写首页。部分成功靠下一次差量对账恢复。
  const books=new Map(),tables=[];
  let updated=0,stage="preflight";
  try{
    const plan=[...tasks,...heads].map(([ref,head,expected])=>{
      const before=grid(ref,head,books),diff=rows=>changes(ref,head,expected,rows,startMonth);
      const info={sheet:ref.split("/")[1],updated:0};
      tables.push(info);
      return {ref,head,diff,before,patch:diff(before),info};
    });
    for(const {ref,head,diff,before,patch,info} of plan){
      for(let i=0;i<patch.length;i+=100){
        stage="concurrency";
        const current=grid(ref,head,new Map());
        check(!i?digest(current)===digest(before):digest(current)===info.checked,"飞书数据发生变化，请重新对账");
        const batch=patch.slice(i,i+100);
        stage="write";call(ref,"cells-set",["--writes","-"],batch);
        stage="readback";
        const after=grid(ref,head,new Map());
        check(digest(diff(after))===digest(patch.slice(i+100)),"飞书回读不符，请重新对账");
        info.checked=digest(after);
        info.updated+=batch.length;
        updated+=batch.length;
      }
      delete info.checked;
    }
    return {updated,tables};
  }catch(e){throw Object.assign(e,{stage,tables});}
}
