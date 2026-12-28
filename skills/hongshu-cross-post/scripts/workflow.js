import {fail} from "./control.js";
import path from "node:path";
import {config,social,receiptDate,normalizedDate,titleCards} from "./platforms.js";
import {rowKey,socialProof} from "./photo-receipt.js";
import {topics,declaration,channelBody,bilibiliDescription,douyinBody,xhsBody} from "./editor.js";
import {capture,copyProof} from "./evidence.js";
import {enterEditor,appears,compactText,displayText,readText,goto,exactText,visibleText,immediateStatus,waitAttached} from "./page.js";

export {declaration};
const layouts={
  douyin:['input[placeholder*="填写作品标题"]',douyinBody,'重新上传'],
  xhs:['input[placeholder*="填写标题"]',xhsBody,'重新上传'],
  bilibili:['input[placeholder="请输入稿件标题"]',bilibiliDescription.css,'上传完成'],
  channels:[".post-short-title-wrap input",channelBody,'封面预览']
};
export async function verifyText(page,t){
  const [title,body]=layouts[t.platform];
  if((await page.locator(title).inputValue())!==(t.shortTitle&&t.platform==="channels"?t.shortTitle:t.title))fail("标题变化");
  const core=s=>compactText(displayText(s));
  if(core(await readText(page.locator(body)))!==core(t.body))fail("成稿正文与清单不同");
  await topics(page,t,true);
}
export async function entry(p,k) {
  if(k!=="channels"){await goto(p,config(k).edit);return p;}
  await goto(p,config(k).home);
  const button=visibleText(p,"发表视频");
  await button.first().waitFor();
  if(await button.count()!==1)fail("视频号首页投稿入口不唯一");
  const editor=await enterEditor(p,button,2500,true);
  await waitAttached(editor.locator('input[type=file][accept*="video"]').first());
  return editor;
}
async function uploadVideo(page,k,assets,dir){
  const ready=layouts[k][2];
  const video=page.locator(k==="bilibili"?'.bcc-upload-wrapper input[type=file][accept*=".mp4"]':'input[type=file][accept*="mp4" i],input[type=file][accept*="video" i]').first();
  await video.setInputFiles(assets.video.file,{timeout:45000});
  try { await visibleText(page,ready).first().waitFor({timeout:assets.video.bytes<15000000?45000:300000}); }
  catch { const hints=await visibleText(page,/上传失败|重新上传|上传中|上传完成|继续编辑|上次|重新选择|重试/).allTextContents();
    const modal=visibleText(page,"继续编辑");
    let dialog="";
    if(await modal.count()===1)dialog=await modal.evaluate(n=>n.parentElement.parentElement.innerText.slice(0,320));
    await page.screenshot({path:path.join(dir,"上传未完成.png")}).catch(()=>{});
    fail("等待上传完成超时："+hints.map(v=>v.slice(0,90)).slice(-5).join(" ")+" "+dialog); }
}
export async function prepare(page,t,assets,dir){
  const k=t.platform,[title,body]=layouts[k],input=page.locator(title);
  const {fillCovers,verifyFinalCovers}=await import("./covers.js");
  await uploadVideo(page,k,assets,dir);
  if(k==="channels")await fillCovers(page,k,assets);
  await input.fill(k==="channels"?t.shortTitle:t.title);
  if(k==="channels"){
    await input.press("Tab");
    if(await input.inputValue()!==t.shortTitle)fail("视频号短标题与清单不同");
    const error=(await page.locator(".post-short-title-wrap").innerText()).trim();
    if(error)fail("视频号短标题："+error);
  }
  if(k==="bilibili"||!t.topics.length)await page.locator(body).fill(t.body);
  await topics(page,t);
  await declaration(page,t,true);
  if(k!=="channels")await fillCovers(page,k,assets);
  const checks=await verifyFinalCovers(page,k,assets,dir);
  const tiles=checks.map(c=>c.tile).filter(Boolean);
  const proof=await capture(page,tiles[0],path.join(dir,k+"-covers.png"),tiles.length>1?tiles[0].or(tiles[1]):undefined);
  proof.slots=checks.map(({tile,...scores})=>scores);
  await verifyText(page,t);
  return {proof,url:page.url()};
}
export async function baseline(page,t){
  await goto(page,config(t.platform).list);
  await page.locator(config(t.platform).listCard).first().waitFor({timeout:9000}).catch(async()=>{
    await visibleText(page,/暂无作品|暂无相关视频|没有找到相关笔记|一个稿件都没有|暂无稿件|暂无笔记/).first().waitFor({timeout:4000});
  });
  const group=titleCards(page,t.platform,t.title);
  if(social(t.platform)){
    const states=await Promise.all((await group.all()).map(row=>immediateStatus(row,t.platform)));
    return states.map(r=>r.time).filter(Boolean);
  }
  return (await group.allInnerTexts()).map(s=>s.match(receiptDate)?.[0]).filter(Boolean);
}
export async function playerReceipt(page,row,runDir) {
  await row.locator("img.thumb").click();
  try {
    const player = page.locator(".full-screen-body:visible");
    await player.waitFor();
    const seconds=await player.locator("video").evaluate(async video=>{
      if (video.readyState < 1) await new Promise((ok,fail)=>{
        const timer=setTimeout(()=>fail(Error("播放器尚未载入时长")),8000);
        video.addEventListener("loadedmetadata",()=>{clearTimeout(timer);ok();},{once:true});
      });
      return video.duration;
    });
    if (!Number.isFinite(seconds) || seconds<=0) fail("官方播放器未提供有效时长");
    return {seconds,image:await capture(page,player,path.join(runDir,"channels-player.png"))};
  } finally {
    await page.reload({waitUntil:"domcontentloaded"});
    await row.waitFor();
  }
}

export async function receipt(page,t,record,dir,expectedSeconds){
  const k=t.platform;
  const until=Date.now()+45000,clicked=Date.parse(record.utc);
  let checkPublished=false;
  do{
    await page.reload({waitUntil:"domcontentloaded"});
    let publishedTab;
    if(k==="bilibili"){
      const published=page.locator(".secondTabs a.txt-item").filter({hasText:/^已发布(?:\s*\d+)?$/});
      if(checkPublished){
        await published.click();
        publishedTab=published.and(page.locator(".current"));
        await publishedTab.waitFor();
      }
      const search=page.getByPlaceholder("搜索稿件",{exact:true});
      await search.fill(t.title);
      await search.press("Enter");
      checkPublished=!checkPublished;
    }
    const group=titleCards(page,k,t.title);
    await appears(group.first(),2500);
    for(const row of await group.all()){
      const current=social(k)?await immediateStatus(row,k):null;
      const s=await row.innerText(),lines=s.split("\n").map(v=>v.trim());
      const time=current?current.time:s.match(receiptDate)?.[0];
      let status=current?.status||s.match(/原创审核中|审核中|已发布|已发表|已声明原创|转码中/)?.[0];
      if(k==="bilibili"){
        if(!lines.includes(t.title))continue;
        if(publishedTab && await publishedTab.isVisible() && await row.locator('a[href*="BV"]').count() && await exactText(row,"数据").isVisible())status="已发布";
        else if(!lines.includes(status))continue;
      }
      if(!time||record.baseline.includes(time)||(!current && !status))continue;
      const localDate=normalizedDate(time).replace(/\s+(\d{1,2}):/,(_,h)=>"T"+h.padStart(2,"0")+":");
      const created=Date.parse(localDate);
      if(!Number.isFinite(created)||created<clicked-60000||created>Date.now()+60000)continue;
      const duration=lines.find(v=>/^(?:\d\d:)?\d\d:\d\d$/.test(v));
      const seconds=duration?.split(":").reduce((total,v)=>total*60+Number(v),0);
      if(k!=="channels" && (!seconds || (expectedSeconds && Math.abs(seconds-expectedSeconds)>1)))continue;
      const file=path.join(dir,k+"-receipt.png");
      if(current){
        if(current.failed)fail(current.reason);
        if(!current.ok)continue;
        const proof=await socialProof(page,row,k,file,current);
        return {...proof,match:time,duration};
      }
      const region=publishedTab&&status==="已发布"?publishedTab.or(row):undefined;
      const image=await capture(page,row,file,region);
      const player=k==="channels"?await playerReceipt(page,row,dir):undefined;
      if(expectedSeconds && player && Math.abs(player.seconds-expectedSeconds)>1)continue;
      return {key:await rowKey(row,k),time,match:time,status,duration:player?.seconds??duration,image,player};
    }
    await page.waitForTimeout(750);
  }while(Date.now()<until);
  fail("作品管理未查到本次新记录；已保留点击记录，只能续查");
}

export async function videoReceipt(list,t,record,dir,out,id,seconds){
  if(list.url().split("#")[0]==="about:blank")await goto(list,config(t.platform).list);
  const row=await receipt(list,t,record,dir,seconds);
  const stem=path.join(out,id+"-"+t.platform);
  row.desktop=[await copyProof(row.image,stem+"-receipt.png")];
  if(row.player)row.desktop.push(await copyProof(row.player.image,stem+"-player.png"));
  return {...row,media:"video"};
}
