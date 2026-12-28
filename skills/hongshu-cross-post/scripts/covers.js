import {fail} from "./control.js";
import {exactButton,visible,exactText,visibleText,waitHidden,waitAttached} from "./page.js";
import {readFile} from "node:fs/promises";
import path from "node:path";
import {capture,compareImages,pixels,thumbnail} from "./evidence.js";
import {hashBytes} from "./runtime.js";

const boardSelector=".cover-editor-panel-canvas";
const biliSlots=[["landscape",".editor_4_3",4/3],["wide",".editor_16_9",16/9]];
const previewHash=async panel=>{
  const data=await panel.locator("canvas.lower-canvas").evaluate(e=>e.toDataURL("image/png"));
  return hashBytes(data);
};
async function bilibiliCovers(page,assets){
  const board=page.locator(boardSelector);
  if(!await board.isVisible()){
    const add=exactText(page,"添加主封面");
    if(await add.isVisible())await add.click();else await page.locator(".cover-slot .cover-img").click();
  }
  let firstHash;
  for(const [role,selector] of biliSlots){
    const panel=board.locator(selector);
    await panel.click();
    const active=board.locator(".active").filter({has:page.locator(selector)});
    await active.waitFor();
    const sync=active.locator(".sync-checkbox");
    const enabled=()=>sync.evaluate(e=>e.classList.contains("bcc-checkbox-checked"));
    if(await enabled())await sync.click();
    if(await enabled())fail("双比例同步仍开启");
    await page.locator(".cover-editor-panel-select .cover-upload input[type=file]").setInputFiles(assets[role].file);
    await page.waitForTimeout(800);
    let last=await previewHash(panel);
    for(let i=0;i<12;i++){
      await page.waitForTimeout(250);
      const current=await previewHash(panel);
      if(current===last)break;
      if(i===11)fail("封面预览仍在变化");
      last=current;
    }
    if(role==="landscape")firstHash=last;
  }
  if(firstHash!==await previewHash(board.locator(biliSlots[0][1])))fail("设置个人空间封面后首页推荐封面发生变化，请重新核对两张原图");
  await exactText(page,"完成").click();
  await waitHidden(board);
}

async function waitForCover(page,canvas,file,ratio){
  const original=await readFile(file,"base64");
  const end=Date.now()+10000;
  let score;
  do{
    const preview=(await canvas.screenshot({animations:"disabled"})).toString("base64");
    score=await page.evaluate(compareImages,{mode:"crop",original,preview,ratio});
    if(score<.105)return;
    await page.waitForTimeout(200);
  }while(Date.now()<end);
  fail("封面画布与对应原图不一致，差值 "+score.toFixed(3));
}

const dySlots=[["portrait","竖封面3:4"],["landscape","横封面4:3"]];
const channelTile=".vertical-img-wrap img.cover-img-vertical",xhsTile=".default--ai-cover-layout";
export async function fillCovers(page,platform,assets) {
  if(platform==="bilibili")return bilibiliCovers(page,assets);
  if(platform==="channels"){
    await page.locator(channelTile).click();
    const dialog=page.locator(".edit-cover-dialog .weui-desktop-dialog:visible");
    await dialog.locator('input[type=file][accept*="image"]').setInputFiles(assets.portrait.file);
    await dialog.locator(".single-cover-uploader-wrap .finish-wrap img").waitFor();
    await exactButton(dialog,"确认").click();
    return waitHidden(dialog);
  }
  if(platform==="xhs"){
    const tip=exactText(page,"我知道了");
    if(await tip.isVisible() && await page.getByText(/视频可以PK封面啦/).isVisible())await tip.click();
    const tile=page.locator(xhsTile);
    await tile.hover();await exactText(page,"编辑封面").click();
    const preview=page.locator(".single-note img.cover:visible").first();
    await preview.evaluate(el=>el.decode());
    const previous=await preview.evaluate(el=>el.currentSrc);
    const uploaded=page.locator(".uploaded-thumbnail");
    if(await uploaded.isVisible()) await uploaded.locator(".uploaded-thumbnail-clear").click();
    await page.locator('.upload-btn input[type=file][accept*="image/jpeg"]').setInputFiles(assets.portrait.file);
    await uploaded.waitFor();
    await uploaded.click();
    await uploaded.locator("img").evaluate(el=>el.decode());
    await page.waitForFunction(previous=>Array.from(document.querySelectorAll(".single-note img.cover")).some(el=>
      el.getBoundingClientRect().width>0 && el.currentSrc.startsWith("blob:") &&
      el.currentSrc!==previous && el.complete && el.naturalWidth>0),previous,{timeout:12000});
    await preview.evaluate(el=>el.decode());
    const done=exactButton(page,"完成");
    await done.click();await waitHidden(done);await page.locator(".cover-plugin-title").hover();
    return;
  }
  if(platform!=="douyin")fail("此平台未接入封面编辑");
  const panel=page.locator('[class*=selectArea]:visible input.semi-upload-hidden-input');
  for(const [role,label] of dySlots){
    const prompt=page.locator(".dy-creator-content-modal-wrap:visible").filter({hasText:"设置横封面获更多流量"});
    if(role==="landscape" && await prompt.isVisible())await exactButton(prompt,"设置横封面").click();
    else await exactText(page,label).locator("xpath=../..").click();
    await waitAttached(panel);await panel.setInputFiles(assets[role].file);
    const done=visibleText(page,"完成");
    await done.waitFor();
    const canvas=done.locator("xpath=ancestor::*[.//canvas][1]").locator("canvas.lower-canvas:visible");
    await waitForCover(page,canvas,assets[role].file,role==="portrait"?3/4:4/3);
    await done.click();
    if(role==="portrait")await Promise.race([prompt.waitFor({timeout:8000}),waitHidden(done,8000)]);
    else await waitHidden(done);
  }
}

async function compareSlot(page,tile,assets,role,ratio,canvas=false){
  const original=await readFile(assets[role].file,"base64");
  const threshold=ratio>1 ? 0.082 : ratio>0.7 ? 0.067 : 0.051;
  const end=Date.now()+7500;
  let previous,source,raw,distance;
  do{
    const compare=(preview,mode)=>page.evaluate(compareImages,{mode,original,preview,ratio});
    let stable=true,surfaceDistance,preview,method="reopened-saved-canvas";
    if(canvas)preview=await tile.evaluate(n=>n.toDataURL("image/png").split(",")[1]);
    else{
      const src=await displayedSource(tile);
      if(src!==source){
        raw=await thumbnail(page,tile,src,true).catch(()=>null);
        source=src;
      }
      const png=await tile.screenshot({animations:"disabled",scale:"device"});
      const {width,height}=pixels(png);
      if(width<32||height<32)fail("最终封面缩略图太小");
      const rendered=png.toString("base64");
      preview=raw||rendered;
      method=raw?"final-slot-image+screen":"final-slot-screenshot";
      surfaceDistance=await compare(rendered,"visible");
    }
    distance=await compare(preview,"blocks");
    if(!canvas)stable=surfaceDistance<=.12&&source===await displayedSource(tile);
    const identity=source||method;
    if(stable&&distance<=threshold){
      if(previous===identity){
        const result={role,distance,threshold,method};
        return canvas?result:{...result,surfaceDistance,tile};
      }
      previous=identity;
    }else previous=null;
    await page.waitForTimeout(200);
  }while(Date.now()<end);
  fail((canvas?"B站重开":"主编辑页")+role+" 封面与原图不符，差值 "+distance.toFixed(3)+"，未提交");
}

// B站主页仅见首页封面，须重开核两槽。
async function savedBilibiliCovers(page,main,assets,dir) {
  const board=page.locator(boardSelector+":visible");
  if(await board.count() || await main.count()!==1)fail("B站已保存的主封面入口不唯一或弹窗尚未关闭");
  await main.click();
  await board.waitFor();
  try {
    const pair={};
    for(const [role,selector,ratio] of biliSlots) {
      const canvas=board.locator(selector+" canvas.lower-canvas:visible");
      await canvas.waitFor();
      pair[role]=await compareSlot(page,canvas,assets,role,ratio,true);
    }
    if(dir)pair.wide.evidence=await capture(page,board,path.join(dir,"bilibili-saved-pair.png"));
    return pair;
  }finally{
    await exactText(page.locator(".cover-editor-content-right:visible"),"取消").click();
    await waitHidden(board);
  }
}
async function displayedSource(tile){
  return tile.evaluate(el=>{
    const imgs=el.matches("img")?[el]:[...el.querySelectorAll("img")].filter(n=>n.getBoundingClientRect().width>0);
    if(imgs.length===1 && imgs[0].complete && imgs[0].naturalWidth>0)return imgs[0].currentSrc;
    const bg=getComputedStyle(el).backgroundImage.match(/^url\(["']?(.*?)["']?\)$/);
    return bg?.[1]||null;
  });
}
export async function verifyFinalCovers(page,k,assets,dir){
  const check=async(role,selector,ratio)=>{
    const tile=visible(page,selector);
    if(await tile.count()!==1)fail("最终封面槽位缺失或不唯一："+role);
    const bounds=await tile.boundingBox();
    if(k==="bilibili"&&(!bounds||Math.abs(bounds.width/bounds.height/ratio-1)>=.05))
      fail("B站主编辑页未见已保存的 4:3 首页封面");
    if(k==="channels"&&bounds)ratio=bounds.width/bounds.height;
    return compareSlot(page,tile,assets,role,ratio);
  };
  if(k==="bilibili"){
    const selector=".cover-slot:not(.cover-add-pk) .cover-img";
    const pair=await savedBilibiliCovers(page,page.locator(selector+":visible"),assets,dir);
    const main=await check("landscape",selector,4/3);
    return [{...main,savedEditor:pair.landscape},pair.wide];
  }
  if(k==="channels")return [await check("portrait",channelTile,9/16)];
  if(k==="xhs")return [await check("portrait",xhsTile,3/4)];
  const checks=[];
  for(const [role,label] of dySlots){
    const selector='div[class^="coverControl-"]:has-text("'+label+'") img';
    checks.push(await check(role,selector,role==="portrait"?3/4:4/3));
  }
  return checks;
}
