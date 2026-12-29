export const mpHome="https://mp.weixin.qq.com/";
export const platforms = {
  douyin: {
    photo:["music","declaration","includeTitle"],video:[],covers:["portrait","landscape"],
    pattern:/^抖音号[:：]\s*\S+$/,
    label: "抖音",
    home: "https://creator.douyin.com/",
    edit: "/creator-micro/content/upload",
    list: "/creator-micro/content/manage",
    listCard: "[class^=\"video-card-\"][class*=\" video-card-new-\"],article[class*=\"creator-work-card-\"]",
  },
  xhs: {
    photo:["original","action"],video:["declaration"],covers:["portrait"],
    pattern:/^小红书账号[:：]\s*\S+$/,
    label: "小红书",
    home: "https://creator.xiaohongshu.com/new/home",
    edit: "/publish/publish",
    list: "/new/note-manager",
    listCard: ".note-card",
  },
  mp: {
    photo:["action"],
    label:"公众号",
    broadcast:".publish_record_history .weui-desktop-mass__content",
    draft:".weui-desktop-card[data-appid]",
    home:mpHome,edit:mpHome,
    identity:".weui-desktop-account__info .acount_box-nickname, .weui-desktop-person_info .weui-desktop_name"
  },
  bilibili: {
    video:["declaration"],covers:["landscape","wide"],
    identity:"视角：我自己",
    label: "B站",
    home: "https://member.bilibili.com/platform/home",
    edit: "/platform/upload/video/frame",
    list: "/platform/upload-manager/article",
  },
  channels: {
    video:["declaration"],covers:["portrait"],
    pattern:/^sph[\w-]{6,}$/,
    label: "微信视频号",
    home: "https://channels.weixin.qq.com/",
    edit: "/platform/post/create",
    list: "/platform/post/list",
  },
};
export const platformNames=Object.keys(platforms),prefKeys={};
for(const [k,p] of Object.entries(platforms)){
  for(const type of ["photo","video"])if(p[type])prefKeys[k+"-"+type]=p[type];
  const {hostname,origin}=new URL(p.home);
  p.hosts=[hostname];
  if(p.list){
    p.edit=origin+p.edit;
    p.list=origin+p.list;
  }
}
platforms.bilibili.hosts.push("space.bilibili.com");
export function config(key) {
  if(!platformNames.includes(key))throw Error("未知平台，请用 "+platformNames.join("、"));
  return platforms[key];
}

export const receiptDate=/20\d\d(?:年|-)\d{1,2}(?:月|-)\d{1,2}日?\s+\d{1,2}:\d{2}(?::\d{2})?/;

export function normalizedDate(text){
  return text.replace(/(?<!\d)(20\d\d)[年./-](\d{1,2})[月./-](\d{1,2})日?(?!\d)/g,
    (_,y,m,d)=>y+"-"+m.padStart(2,"0")+"-"+d.padStart(2,"0"));
}

export const receiptTime=text=>(text.match(receiptDate)??normalizedDate(text).match(receiptDate))?.[0];
export const actualTitle=(t,m)=>t.platform==="douyin"&&!t.includeTitle?"":m.title;
export const social=k=>k==="douyin"||k==="xhs";

export const statusAreas={
  douyin:'[class^="creator-work-card__publish-"],[class^="info-op-left-"]',
  xhs:'.note-card__row--time',
};
export const statusConflict=/(?:发布|发表|预约|审核|投稿|提交|定时|转码)?(?:失败|未通过(?:审核)?|不通过|不成功|被拒)|(?:已|被)(?:驳回|退回|取消|撤回|下架)|冲突|待确认|尚?未确认|待复核/;
export const cst=(ms=Date.now())=>new Date(ms+28800000).toISOString().slice(0,16).replace("T"," ");
export const minuteEpoch=at=>Date.parse(at.replace(" ","T")+":00+08:00");
export function validMinute(at){
  if(typeof at!=="string"||!dayPattern.test(at))return false;
  const ms=minuteEpoch(at);
  return Number.isFinite(ms)&&cst(ms)===at;
}
const dayPattern = /^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$/;

export function bookingTime(value,k,now=Date.now()) {
  if (typeof value !== "string" || !dayPattern.test(value)) throw Error("请填写北京时间 YYYY-MM-DD HH:mm");
  if(!validMinute(value))throw Error("预约日期或时刻无效");
  const epoch=minuteEpoch(value),minutes=(epoch-now)/60000;
  if (minutes<=0) throw Error("预约时间已过");
  if (k==="douyin"&& (minutes<120 || minutes>14*1440)) throw Error("抖音允许预约 2 小时后至 14 天内");
  if (k==="bilibili"&& (minutes<5 || minutes>15*1440 || Number(value.slice(-2))%5)) throw Error("B站当前可选 5 分钟至 15 天，分钟按 5 分钟选择");
  return epoch;
}

export const norm=s=>String(s??"").replace(/[\s\u200b]+/g," ").trim();
export function minute(v){
  if(/^\d{10}(?:\d{3})?$/.test(v))return cst(+v*(v<1e12?1000:1));
  const m=normalizedDate(norm(v)).match(/(20\d\d-\d\d-\d\d)(?: ([01]?\d|2[0-3]):([0-5]\d))?/);
  return m?.[2]?m[1]+" "+m[2].padStart(2,"0")+":"+m[3]:m?.[1]||"";
}
const ids={
  douyin:/^[1-9]\d{15,21}$/,xhs:/^[a-f0-9]{24}$/,bilibili:/^BV[a-zA-Z0-9]{10}$/,
  channels:/^[\w/+=-]{20,256}$/
};
export const native=(k,id)=>typeof id==="string"&&Object.hasOwn(ids,k)&&ids[k].test(id);
export function platformAssets(assets,k){
  return Object.fromEntries(Object.entries(assets).filter(([role])=>role==="video"||platforms[k].covers.includes(role)));
}
