import {fail,hashBytes,
  readFile} from "./control.js";
import {exactButton,visible,exactText,visibleText,waitHidden,waitAttached} from "./page.js";
import {capture,compareImages,pixels,thumbnail} from "./evidence.js";

const boardSelector=".cover-editor-panel-canvas";
const biliSlots=[["landscape",".editor_4_3",4/3],["wide",".editor_16_9",16/9]];
const dySlots=[["portrait","竖封面3:4",3/4],["landscape","横封面4:3",4/3]];
const channelTile=".vertical-img-wrap img.cover-img-vertical",xhsTile=".default--ai-cover-layout";
const mainTile=".cover-slot:not(.cover-add-pk) .cover-img";
const slots={
  channels:[["portrait",channelTile,9/16]],
  xhs:[["portrait",xhsTile,3/4]],
  douyin:dySlots.map(([role,label,r])=>[role,'div[class^="coverControl-"]:has-text("'+label+'") img',r])
};
const canvasImage=node=>node.evaluate(e=>e.toDataURL("image/png").split(",")[1]);
const canvasHash=async panel=>hashBytes(await canvasImage(panel.locator("canvas.lower-canvas")));
async function waitFor(p,ms,step,probe,reason){
  const end=Date.now()+ms;
  do{
    const value=await probe();
    if(value)return value;
    await p.waitForTimeout(step);
  }while(Date.now()<end);
  fail(reason());
}
async function bilibiliCovers(p,assets){
  const board=p.locator(boardSelector);
  if(!await board.isVisible()){
    const add=exactText(p,"添加主封面");
    if(await add.isVisible())await add.click();else await p.locator(".cover-slot .cover-img").click();
  }
  let firstHash;
  for(const [role,selector] of biliSlots){
    const panel=board.locator(selector);
    await panel.click();
    const active=board.locator(".active").filter({has:p.locator(selector)});
    await active.waitFor();
    const sync=active.locator(".sync-checkbox");
    const enabled=()=>sync.evaluate(e=>e.classList.contains("bcc-checkbox-checked"));
    if(await enabled())await sync.click();
    if(await enabled())fail("双比例同步仍开启");
    await p.locator(".cover-editor-panel-select .cover-upload input[type=file]").setInputFiles(assets[role].file);
    await p.waitForTimeout(800);
    let last;
    const hash=await waitFor(p,3250,250,async()=>{
      const current=await canvasHash(panel);
      if(current===last)return current;
      last=current;
    },()=>"封面预览仍在变化");
    firstHash??=hash;
  }
  if(firstHash!==await canvasHash(board.locator(biliSlots[0][1])))fail("设置空间封面后首页封面变化，请核对原图");
  await exactText(p,"完成").click();
  await waitHidden(board);
}

export async function fillCovers(p,platform,assets) {
  if(platform==="bilibili")return bilibiliCovers(p,assets);
  if(platform==="channels"){
    await p.locator(channelTile).click();
    const dialog=p.locator(".edit-cover-dialog .weui-desktop-dialog:visible");
    await dialog.locator('input[type=file][accept*="image"]').setInputFiles(assets.portrait.file);
    await dialog.locator(".single-cover-uploader-wrap .finish-wrap img").waitFor();
    await exactButton(dialog,"确认").click();
    return waitHidden(dialog);
  }
  if(platform==="xhs"){
    const tip=exactText(p,"我知道了");
    if(await tip.isVisible() && await p.getByText(/视频可以PK封面啦/).isVisible())await tip.click();
    await p.locator(xhsTile).hover();
    await exactText(p,"编辑封面").click();
    const preview=p.locator(".single-note img.cover:visible").first();
    const previous=await preview.evaluate(async el=>{await el.decode();return el.currentSrc;});
    const uploaded=p.locator(".uploaded-thumbnail");
    if(await uploaded.isVisible()) await uploaded.locator(".uploaded-thumbnail-clear").click();
    await p.locator('.upload-btn input[type=file][accept*="image/jpeg"]').setInputFiles(assets.portrait.file);
    await uploaded.waitFor();
    await uploaded.click();
    await uploaded.locator("img").evaluate(el=>el.decode());
    await p.waitForFunction(previous=>Array.from(document.querySelectorAll(".single-note img.cover")).some(el=>
      el.getBoundingClientRect().width>0 && el.currentSrc.startsWith("blob:") &&
      el.currentSrc!==previous && el.complete && el.naturalWidth>0),previous,{timeout:12000});
    await preview.evaluate(el=>el.decode());
    const done=exactButton(p,"完成");
    await done.click();await waitHidden(done);await p.locator(".cover-plugin-title").hover();
    return;
  }
  if(platform!=="douyin")fail("此平台未接入封面编辑");
  const panel=p.locator('[class*=selectArea]:visible input.semi-upload-hidden-input');
  const prompt=p.locator(".dy-creator-content-modal-wrap:visible").filter({hasText:"设置横封面获更多流量"});
  for(const [role,label,ratio] of dySlots){
    if(role==="landscape" && await prompt.isVisible())await exactButton(prompt,"设置横封面").click();
    else await exactText(p,label).locator("xpath=../..").click();
    await waitAttached(panel);await panel.setInputFiles(assets[role].file);
    const done=visibleText(p,"完成");
    await done.waitFor();
    const canvas=done.locator("xpath=ancestor::*[.//canvas][1]").locator("canvas.lower-canvas:visible");
    await compareSlot(p,canvas,assets,role,ratio,"crop");
    await done.click();
    if(role==="portrait")await Promise.race([prompt.waitFor({timeout:8000}),waitHidden(done,8000)]);
    else await waitHidden(done);
  }
}

// 画布比裁剪，保存后比最差区块，主编辑页再核可见区域和两次稳定来源。
async function compareSlot(p,tile,assets,role,ratio,kind="main"){
  const original=await readFile(assets[role].file,"base64");
  const compare=(preview,mode)=>p.evaluate(compareImages,{mode,original,preview,ratio});
  const threshold=ratio>1 ? .082 : ratio>.7 ? .067 : .051;
  let previous,source,raw,distance;
  return waitFor(p,kind==="crop"?10000:7500,200,async()=>{
    let preview,surfaceDistance,method="reopened-saved-canvas";
    if(kind==="saved")preview=await canvasImage(tile);
    else{
      if(kind==="main"){
        const src=await displayedSource(tile);
        if(src!==source)raw=await thumbnail(p,tile,src,true).catch(()=>null);
        source=src;
      }
      const png=await tile.screenshot({animations:"disabled"}),screen=png.toString("base64");
      if(kind==="crop"){
        distance=await compare(screen,"crop");
        return distance<.105;
      }
      const {width,height}=await pixels(p,png);
      if(Math.min(width,height)<32)fail("最终封面缩略图太小");
      preview=raw||screen;
      method=raw?"final-slot-image+screen":"final-slot-screenshot";
      surfaceDistance=await compare(screen,"visible");
    }
    distance=await compare(preview,"blocks");
    const stable=kind==="saved"||surfaceDistance<=.12&&source===await displayedSource(tile);
    const identity=stable&&distance<=threshold&&(source||method);
    if(identity&&identity===previous)return {role,distance,threshold,method,surfaceDistance,tile:kind==="main"?tile:undefined};
    previous=identity;
  },()=>(kind==="crop"?"画布":kind==="saved"?"B站重开":"主编辑页")+role+" 封面与原图不符，差值 "+distance.toFixed(3)+"，未提交");
}

async function displayedSource(tile){
  return tile.evaluate(el=>{
    const imgs=el.matches("img")?[el]:[...el.querySelectorAll("img")].filter(n=>n.getBoundingClientRect().width>0);
    if(imgs.length===1 && imgs[0].complete && imgs[0].naturalWidth>0)return imgs[0].currentSrc;
    const bg=getComputedStyle(el).backgroundImage.match(/^url\(["']?(.*?)["']?\)$/);
    return bg?.[1]||null;
  });
}
export async function verifyFinalCovers(p,k,assets,dir){
  const main=async(role,selector,ratio)=>{
    const tile=visible(p,selector);
    if(await tile.count()!==1)fail("最终封面槽位缺失或不唯一："+role);
    const box=await tile.boundingBox();
    if(k==="bilibili"&&(!box||Math.abs(box.width/box.height/ratio-1)>=.05))fail("B站主编辑页未见已保存的 4:3 首页封面");
    return compareSlot(p,tile,assets,role,k==="channels"&&box?box.width/box.height:ratio);
  };
  if(k==="bilibili"){
    const board=visible(p,boardSelector),entry=visible(p,mainTile),pair=[];
    if(await board.count()||await entry.count()!==1)fail("B站主封面入口不唯一或弹窗未关闭");
    await entry.click();
    await board.waitFor();
    try{
      for(const [role,selector,ratio] of biliSlots){
        const tile=board.locator(selector+" canvas.lower-canvas:visible");
        await tile.waitFor();
        pair.push(await compareSlot(p,tile,assets,role,ratio,"saved"));
      }
      if(dir)pair[1].evidence=await capture(board,dir,"bilibili-saved-pair");
    }finally{
      await exactText(p.locator(".cover-editor-content-right:visible"),"取消").click();
      await waitHidden(board);
    }
    return [{...await main("landscape",mainTile,4/3),savedEditor:pair[0]},pair[1]];
  }
  const result=[];
  for(const slot of slots[k])result.push(await main(...slot));
  return result;
}
