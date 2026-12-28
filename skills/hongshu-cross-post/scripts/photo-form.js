import {fail,check} from "./control.js";
import {musicRequest} from "./config.js";
import {readFile} from "node:fs/promises";
import {topics,douyinBody,xhsBody,typeRichText} from "./editor.js";
import {compareImages,thumbnail} from "./evidence.js";
import {originalSwitch} from "./original.js";
import {fitPhotoPage} from "./account.js";
import {config,actualTitle} from "./platforms.js";
import {editorStep,enterEditor,editorOrigin,exactButton,appears,readText,displayText,goto,exactText,waitHidden,waitAttached} from "./page.js";

const fields={
  douyin:{title:'input[placeholder="添加作品标题"]',body:douyinBody,thumb:'[class^="img-"] > img',file:'input[multiple][type=file][accept*="image/png"]'},
  xhs:{title:'input[placeholder*="填写标题"]',body:xhsBody,thumb:'.format-img .img.preview',file:'input.upload-input[multiple][type=file]'},
  mp:{title:'.title-editor__input .ProseMirror',body:'.share-text__input .ProseMirror',thumb:'.image-selector__bottom-list-item',file:'.js_upload_btn_container input[type=file][multiple][accept*="image/bmp"]'}
};
const coreLines=s=>String(s).replace(/[\u200b\ufeff]/g,"").split(/\r?\n/).map(displayText).filter(Boolean);
function mpImages({selector,count,diagnose}){
  const visible=e=>{
    const rect=e.getBoundingClientRect(),style=getComputedStyle(e);
    return rect.width>0 && rect.height>0 && style.display!=="none" && !["hidden","collapse"].includes(style.visibility) && style.opacity!=="0";
  };
  const busy=n=>[...n.querySelectorAll(".weui-desktop-loading")].some(visible);
  const es=[...document.querySelectorAll(selector)],cov=[...document.querySelectorAll(".js_appmsg_thumb_new")];
  const cover=!cov.length||cov.some(e=>/mmbiz\.qpic\.cn/.test(getComputedStyle(e).backgroundImage));
  const loading=es.some(busy)||[...document.querySelectorAll(".image-selector__preview-center")].some(busy);
  const ready=es.filter(e=>{
    const bg=getComputedStyle(e).backgroundImage;
    return /^url\(["']?https?:\/\//.test(bg)&&!/undefined|null|loading/i.test(bg)&&!busy(e);
  }).length;
  return diagnose?{ready,loading,cover:!cov.length?"无独立封面":cover?"就绪":"未就绪"}:
    cover&&!loading&&es.length===count&&ready===count;
}
export async function checkImages(p,k,m,stage="上传后核对"){
  const selector=fields[k].thumb,nodes=p.locator(selector),count=m.photos.length;
  try{
    await waitAttached(nodes.nth(count-1),40000);
    check(await nodes.count()===count,"页面图片张数与清单不同");
    if(k==="mp")await p.waitForFunction(mpImages,{selector,count},{polling:500,timeout:60000});
  }catch(e){
    if(k!=="mp" || e.name!=="TimeoutError")throw e;
    const s=await p.evaluate(mpImages,{selector,count,diagnose:true}).catch(()=>null);
    fail("公众号图文 · "+stage+"超时，已就绪 "+(s?.ready??"未知")+"/"+count+"，封面"+(s?.cover??"未知")+"，可见加载提示"+(!s?"未知":s.loading?"有":"无")+(stage==="草稿重开核对"?"，已点击保存，仅可续查":"，尚未点击保存"));
  }
  const uris=await nodes.evaluateAll(es=>es.map(e=>e.currentSrc||e.src||getComputedStyle(e).backgroundImage.match(/^url\(["']?(.+?)["']?\)$/)?.[1]));
  const thumbs=[],crops=[];
  for(const [index,uri] of uris.entries()){
    check(uri,"有一张预览未生成");
    const node=nodes.nth(index);
    let bytes=await thumbnail(p,node,uri),crop=null;
    if(!bytes){
      await node.scrollIntoViewIfNeeded();
      const {width,height}=await node.boundingBox();
      crop={width,height};
      bytes=(await node.screenshot({scale:"css",animations:"disabled"})).toString("base64");
    }
    thumbs.push(bytes);crops.push(crop);
  }
  const originals=await Promise.all(m.photos.map(f=>readFile(f.file,"base64")));
  const scores=await p.evaluate(compareImages,{mode:"batch",originals,thumbs,crops});
  if(scores.some((r,i)=>r[i]>.12||r.some((s,j)=>i!==j&&m.photos[i].sha256!==m.photos[j].sha256&&s<=r[i])))fail("官网预览与原图逐页比对失败："+JSON.stringify(scores.map(r=>r.map(s=>+s.toFixed(3)))));
  return {count:scores.length,distances:scores.map((r,i)=>+r[i].toFixed(4))};
}
export function chooseMusic(rows,m,complete){
  if(!complete&&(!m.artist||!m.duration))fail("音乐列表不完整，无法确认唯一版本");
  const named=rows.filter(r=>r.title===m.title);
  if(named.some(r=>!r.artist||!/^\d\d:[0-5]\d$/.test(r.duration)))fail("配乐作者或时长无法核实");
  const candidates=named.filter(r=>(!m.artist||r.artist===m.artist)&&!m.exclude.includes(r.duration));
  if(!m.artist&&new Set(candidates.map(r=>r.artist)).size>1)fail("同名音乐作者不唯一");
  for(const d of m.duration?[m.duration,...m.fallback]:[null]){
    const hits=candidates.filter(r=>!d||r.duration===d);
    if(hits.length>1)fail("音乐版本不唯一");
    if(hits.length===1)return hits[0];
    check(complete,"当前音乐列表不完整，不能判定版本缺失");
  }
  if(m.onMissing==="silent")return null;
  fail("当前来源没有允许的配乐版本，请核对");
}
function musicField(p) {
  return p.locator('[class^="content-child-"]').filter({
    has:p.locator('span[class^="action-"]').filter({hasText:/^(选择|修改)音乐$/})
  });
}
function declarationField(p) {
  return p.locator("section").filter({has:exactText(p,"自主声明")}).locator('[class^="selectBox-"]');
}
export async function selectMusic(p,request) {
  const field=musicField(p);
  await field.locator('span[class^="action-"]').click();
  const box=p.getByPlaceholder("搜索音乐",{exact:true});
  const sheet=p.locator(".semi-sidesheet:visible").filter({has:box});
  const favorites=request.source==="favorites";
  const tab=sheet.getByRole("tab",{name:"收藏",exact:true}),search=sheet.locator(box);
  const control=favorites?tab:search;
  const container='[class^="music-collection-container-"]',card='[class^="card-wrapper-"]';
  const last=/^(?:没有更多了?|已加载全部|暂无音乐|暂无搜索结果|已到底了?)$/;
  if(favorites){
    if(await tab.getAttribute("aria-selected")!=="true")await tab.click();
  }else{
    await search.fill(request.title);await search.press("Enter");
    await waitHidden(tab,6500);
  }
  const id=await control.getAttribute("aria-controls");
  if(!id||!/^[A-Za-z0-9_:.-]+$/.test(id))fail("无法确认音乐来源与列表的对应关系");
  const root='[id="'+id+'"]',panel=sheet.locator(root);
  // 只排除面板内独立区域。
  const nested=root+' :is(aside,[role=complementary],[role=tabpanel],[role=region],section[aria-label],[aria-label*="推荐"])';
  const source=root+" *:not("+nested+","+nested+" *)",owned=p.locator(source);
  const results=panel.and(sheet.locator(container)).or(panel.locator(container).and(owned)).filter({visible:true});
  const cards=results.locator(card+":visible").and(owned);
  const end=results.getByText(last).and(owned).filter({visible:true});
  const busy=panel.locator('[aria-busy=true]:visible,.semi-spin-spinning:visible').and(owned);
  async function ready(){
    await busy.first().waitFor({state:"hidden",timeout:3500});
    check(await control.getAttribute("aria-controls")===id&&await panel.count()===1&&await results.count()===1&&
      await panel.getAttribute("aria-busy")!=="true"&&(favorites?await tab.getAttribute("aria-selected")==="true":
        await search.inputValue()===request.title&&!await tab.isVisible()),"音乐来源不明确或仍在加载");
  }
  await cards.or(end).first().waitFor({timeout:6500});
  await ready();
  for(let i=0;i<12&&!await end.count();i++){
    const count=await cards.count();
    if(!count)break;
    await cards.last().scrollIntoViewIfNeeded();
    if(!await appears(cards.nth(count).or(end).first(),1800))break;
  }
  const fields={title:'[class^="song-name-"]',artist:".song-author",duration:".song-duration"};
  const readRows=loc=>loc.evaluateAll((es,{card,source,fields})=>es.map(e=>{
    const field=sel=>{
      const nodes=e.querySelectorAll(sel);
      if(nodes.length!==1||!nodes[0].matches(source)||!nodes[0].getClientRects().length||nodes[0].closest(card)!==e)throw Error("音乐卡片字段不唯一");
      return nodes[0].innerText.trim();
    };
    return Object.fromEntries(Object.entries(fields).map(([key,sel])=>[key,field(sel)]));
  }),{card,source,fields});
  async function atEnd(){
    if(!await end.count())return false;
    check(await end.count()===1&&!await end.evaluate((el,card)=>!!el.closest(card),card),"音乐列表末尾归属不明");
    return true;
  }
  await ready();
  const rows=await readRows(cards),complete=await atEnd(),chosen=chooseMusic(rows,request,complete);
  if(!chosen){
    await sheet.locator(".semi-sidesheet-close").click();await waitHidden(sheet);
    return {silent:true};
  }
  // 悬停可能重绘，只复核目标卡及其按钮。
  const row=cards.nth(rows.indexOf(chosen));
  await row.hover();
  const button=await exactButton(row,"使用").elementHandle({timeout:2500});
  await button.hover({timeout:2500});
  await ready();
  const [live]=await readRows(row);
  check(live&&Object.keys(fields).every(k=>live[k]===chosen[k])&&complete===await atEnd()&&
    await button.isEnabled()&&await row.evaluate((el,{button,card,source})=>
      button.matches(source)&&button.closest(card)===el,{button,card,source}),"所选音乐或按钮归属改变");
  await button.click({timeout:2500});
  await waitHidden(sheet);
  await field.locator('[class^="sub-desc-title-"]').and(exactText(p,chosen.title)).waitFor();
  await verifyDouyinOptions(p,{music:request},{music:chosen});
  return {music:chosen};
}
async function selectDeclaration(p,value){
  const field=declarationField(p);
  await field.scrollIntoViewIfNeeded();
  await field.click();
  const modal=p.locator(".semi-modal:visible").filter({has:exactText(p,"请选择声明类型（单选）")});
  const row=modal.locator("label.semi-radio").filter({has:exactText(p,value)});
  await modal.waitFor();
  if(await row.count()!==1)fail("官网声明列表没有唯一匹配项："+value);
  await row.scrollIntoViewIfNeeded();
  await row.click();
  await waitAttached(row.locator('input[type="radio"]:checked'));
  await exactButton(modal,"确定").click();
  await waitHidden(modal);
}
export async function verifyDouyinOptions(p,t,prepared){
  const request=musicRequest(t.music),field=musicField(p);
  const title=field.locator('[class^="sub-desc-title-"]'),duration=field.locator('[class^="sub-desc-duration-"]');
  const declaration=t.declaration!=null&&declarationField(p);
  const options={};
  if(request&&!prepared?.silent){
    options.music={title:(await title.innerText()).trim(),duration:(await duration.innerText()).trim()};
    const expectedDuration=prepared?.music?.duration ?? request.duration;
    if(options.music.title!==request.title || request.exclude.includes(options.music.duration) ||
       request.duration&&![request.duration,...request.fallback].includes(options.music.duration)||
       expectedDuration&&options.music.duration!==expectedDuration)
      fail("编辑页已选音乐与清单不同");
  }else if(await title.count()||await duration.count())fail("本次未指定配乐，编辑页已有音乐，请核对");
  if(prepared?.silent)options.silent=true;
  if(t.declaration===false&&await declaration.count()&&(await declaration.innerText()).trim())
    fail("请核对编辑页是否已关闭自主声明");
  if(t.declaration){
    options.declaration=(await declaration.innerText()).trim();
    check(options.declaration===t.declaration,"编辑页已选自主声明与清单不同");
  }
  return options;
}

export async function verifyCopy(p,t,m,prepared){
  const f=fields[t.platform],title=await readText(p.locator(f.title)),value=await readText(p.locator(f.body));
  check(displayText(title)===actualTitle(t,m),"官网标题与本次清单不同");
  const actual=coreLines(value),expected=coreLines(m.caption);
  if(JSON.stringify(actual)!==JSON.stringify(expected)){
    const lengths=rows=>JSON.stringify(rows.map(s=>s.length));
    fail("官网正文或分段与清单不同："+lengths(actual)+" / "+lengths(expected));
  }
  if(t.platform!=="mp"&&m.topics.length)await topics(p,{...t,topics:m.topics,body:m.caption},true);
  if(t.platform==="douyin")return editorStep("回读配乐与自主声明",()=>verifyDouyinOptions(p,t,prepared));
  if(t.platform==="xhs"&&t.original===false)
    await originalSwitch(p,t,false,true);
  if(t.platform==="xhs"&&t.original===true)return prepared?.skipped?{skipped:prepared.skipped}:editorStep("回读原创声明",()=>originalSwitch(p,t,false,true),"小红书图文");
}
export async function entry(p,k){
  if(k!=="mp")await goto(p,config(k).edit);
  const label=k==="mp"?"贴图":k==="douyin"?"发布图文":"上传图文";
  const candidates=exactText(p,label);await waitAttached(candidates.first(),15000);
  const hit=async node=>node.evaluate(e=>{
    const b=e.getBoundingClientRect(), h=document.elementFromPoint(b.x+b.width/2,b.y+b.height/2);
    return h&&(e===h||e.contains(h));
  });
  let chosen;
  if(k==="mp"){
    // 等入口显示再滚动。
    const tiles=candidates.filter({visible:true});
    await tiles.first().waitFor({timeout:15000});
    check(await tiles.count()===1,"公众号首页贴图入口不唯一");
    chosen=tiles.first();
    await chosen.scrollIntoViewIfNeeded();
  }else for(const node of await candidates.all())if(await hit(node)){chosen=node;break;}
  if(!chosen)fail("未找到可点击的"+label+"入口");
  if(k==="mp"){
    const editor=await enterEditor(p,chosen,4000);
    if(editor!==p){p=editor;await fitPhotoPage(p,k);}
    await p.waitForLoadState("domcontentloaded");
  }else await chosen.click();
  editorOrigin(p,k);
  return p;
}
export async function prepare(p,t,m){
  const k=t.platform,f=fields[k],title=p.locator(f.title);
  if(k==="mp"){await p.waitForLoadState("load",{timeout:15000}).catch(()=>{});await title.waitFor();await p.waitForTimeout(1000);}
  await p.locator(f.file).setInputFiles(m.photos.map(f=>f.file));
  await title.waitFor();
  if(k==="xhs"){
    const guide=exactText(p.locator(".feature-guide:visible"),"我知道了");
    if(await guide.isVisible())await guide.click();
  }
  const imageCheck=await checkImages(p,k,m);
  const ed=p.locator(f.body);
  if(k!=="douyin"||t.includeTitle)await title.fill(actualTitle(t,m));
  if(k==="mp"||!m.topics.length){await ed.fill("");await ed.focus();await typeRichText(p,ed,m.caption);}
  else await topics(p,{...t,topics:m.topics,body:m.caption});
  let orig=k==="xhs"&&t.original!==undefined?await editorStep("原创声明",()=>originalSwitch(p,t,true,true),"小红书图文"):null;
  if(k==="douyin"){
    const request=musicRequest(t.music);
    if(request)orig=await editorStep("选择音乐",()=>selectMusic(p,request));
    if(t.declaration)await editorStep("选择自主声明",()=>selectDeclaration(p,t.declaration));
  }
  const options=await verifyCopy(p,t,m,orig);
  return {...imageCheck,...options};
}
