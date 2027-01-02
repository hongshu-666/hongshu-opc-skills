const {execFileSync} = require('node:child_process');
const {mkdirSync, readFileSync, renameSync, statSync, unlinkSync, utimesSync, writeFileSync} = require('node:fs');
const {randomUUID, createHash} = require('node:crypto');
const {homedir, tmpdir} = require('node:os');
const {dirname, join, resolve} = require('node:path');
const {setTimeout: wait} = require('node:timers/promises');


const loopback = new Set(['127.0.0.1', 'localhost', '[::1]']);
const platformOf = url => /(?:^|\.)douyin\.com$/.test(url.hostname) ? 'douyin'
    : /(?:^|\.)xiaohongshu\.com$/.test(url.hostname) ? 'xiaohongshu' : '';
const shortHost = new Set(['v.douyin.com', 'xhslink.com', 'xhslink.cn', 'www.xhslink.com', 'www.xhslink.cn']);
const workId = (url, platform) => (
    platform === 'douyin' ? /^\/(?:video|note)\/(\d{15,22})\/?$/
        : /^\/(?:explore|discovery\/item|user\/profile\/[a-f0-9]{24})\/([a-f0-9]{24})\/?$/i
).exec(url.pathname)?.[1];
const homePattern = {
    douyin: /^\/user\/[^/]+\/?$/,
    xiaohongshu: /^\/user\/profile\/[a-f0-9]{24}\/?$/i,
};
const defaultVerifyUrl = 'data:text/html;charset=utf-8,%3Ctitle%3Ehongshu-env-verify%3C%2Ftitle%3E%3Cmain%20id%3Dok%3EREADY%3C%2Fmain%3E';

async function webPage(input, mode) {
    let url = new URL(input);
    for (let i = 0; i < 5 && shortHost.has(url.hostname) && url.protocol === 'https:'; i++) {
        const response = await fetch(url, {redirect: 'manual', signal: AbortSignal.timeout(8000)});
        await response.body?.cancel();
        const location = response.headers.get('location');
        if (!location) break;
        url = new URL(location, url);
    }
    if (url.protocol === 'https:' && url.hostname === 'www.iesdouyin.com') {
        const shared = /^\/share\/(user|video|note)\/([\w-]+)\/?$/.exec(url.pathname);
        if (shared) url = new URL('/' + shared[1] + '/' + shared[2], 'https://www.douyin.com');
    }
    if (url.protocol === 'https:' && platformOf(url) === 'xiaohongshu' && url.pathname === '/login') {
        const desktopPath = url.searchParams.get('redirectPath');
        if (desktopPath) {
            const desktop = new URL(desktopPath, url.origin);
            if (desktop.origin === url.origin) url = desktop;
        }
    }
    const platform = platformOf(url);
    const match = mode === 'list' ? homePattern[platform]?.test(url.pathname) : workId(url, platform);
    if (url.protocol !== 'https:' || !platform || !match || url.username || url.password) {
        throw new Error('请提供 HTTPS 主页或作品网页链接');
    }
    return {url, platform};
}

async function listHistory(path, {url, platform}) {
    const text = readFileSync(path, 'utf8').replace(/^\uFEFF/, '');
    const parts = text.split(/^---[ \t]*\r?$/m);
    const yaml = !parts[0].trim() && parts.length > 1;
    if (yaml && parts.length < 3) throw new Error('清单属性缺少结束行');
    const xhs = platform === 'xiaohongshu';
    const home = u => u.host.replace(/^www\./, '') + (xhs ? u.pathname.toLowerCase() : u.pathname).replace(/\/$/, '');
    for (const [, key, raw] of (yaml ? parts[1] : '').matchAll(/^[ \t]*(平台|原文链接):[ \t]*(.*?)[ \t]*$/gm)) {
        const scalar = /^("(?:[^"\\]|\\.)*"|'(?:[^']|'')*'|[^'"].*?)(?:[ \t]+#.*)?$/.exec(raw)?.[1] ?? raw;
        const value = (scalar.startsWith('"') ? JSON.parse(scalar) : scalar.replace(/^'|'$/g, '')).trim();
        const matches = key === '平台' ? value === (xhs ? '小红书' : '抖音')
            : !value || home((await webPage(value, 'list')).url) === home(url);
        if (!matches) throw new Error('增量清单与目标主页不符');
    }
    const ids = new Set();
    for (const link of (yaml ? parts.slice(2).join('\n') : text).match(/https:\/\/[^\s<>\[\])|]+/g) || []) {
        const target = URL.parse(link);
        const id = target && platformOf(target) === platform && workId(target, platform);
        if (id && !target.username && !target.password && !target.port) ids.add(id.toLowerCase());
    }
    return ids;
}

function readJsonFile(filePath) {
    try {
        const data = JSON.parse(readFileSync(filePath, 'utf8'));
        return data && typeof data === 'object' && !Array.isArray(data) && Object.keys(data).length ? data : null;
    } catch { return null; }
}

function readReadyStamp() {
    const cache = join(homedir(), '.cache');
    return readJsonFile(join(cache, 'hongshu-shared', 'state', 'hongshu-content-collect.json'))
        || readJsonFile(join(cache, 'reach-tools', 'env-ready.json'));
}

function persistentAppDir() {
    const home = homedir();
    return process.platform === 'darwin'
        ? join(home, 'Library', 'Application Support', 'HongshuCollect')
        : process.platform === 'win32'
            ? join(process.env.LOCALAPPDATA || join(home, 'AppData', 'Local'), 'HongshuCollect')
            : join(home, '.local', 'share', 'hongshu-collect');
}

function dedicatedChromeProfiles(stamp) {
    const root = persistentAppDir();
    const recorded = readJsonFile(join(root, 'launcher-meta.json'))?.profile;
    return [...new Set([stamp?.chrome_profile, join(root, 'chrome-profile'), recorded].filter(Boolean))];
}

function browserError(code, message) {
    return Object.assign(new Error(message), {code});
}

function requireMachineReady() {
    const stamp = readReadyStamp();
    if (stamp?.browser_verified !== true) {
        return {status: 'needs_env_ready', missing: ['browser_verify'],
            message: '首次使用须先完成浏览器读写与固定中文短音频转写验收'};
    }
    const cache = join(homedir(), '.cache');
    const backend = process.platform === 'darwin' ? 'mlx-audio' : 'sherpa-onnx';
    const records = [stamp, readJsonFile(join(cache, 'hongshu-shared', 'state', 'asr-ready.json')),
        readJsonFile(join(cache, 'reach-tools', 'env-ready.json'))];
    if (!records.some(r => {
        const smoke = r?.asr_smoke;
        const has = key => [r, r?.tools, r?.resolved_tools].some(t => t?.[key] || (key === 'asr_python' && t?.asr_runtime));
        return r?.backend === backend && r.asr_smoke_verified === true && smoke && smoke.passed !== false
            && (smoke.passed === true || (typeof smoke.text === 'string' && smoke.text.trim()))
            && ['asr_python', 'model_path', 'aligner_or_vad_path'].every(has);
    })) {
        return {status: 'asr_upgrade_required', message: '保留浏览器验收，仅升级转写组件并验证中文短音频'};
    }
    return null;
}

async function chromeEndpoint() {
    const explicit = process.env.HONGSHU_CHROME_URL || process.env.REACH_CHROME_URL;
    const profiles = dedicatedChromeProfiles(readReadyStamp());
    const profilesByPort = new Map(), dedicated = new Set(), rejected = new Map();
    for (const profileDir of profiles) {
        try {
            const [port, ws] = readFileSync(join(profileDir, 'DevToolsActivePort'), 'utf8').split(/\r?\n/).map(s => s.trim()).filter(Boolean);
            if (!/^\d{1,5}$/.test(port)) continue;
            if (!profilesByPort.has(port)) profilesByPort.set(port, new Set());
            if (ws?.startsWith('/devtools/browser/')) profilesByPort.get(port).add(ws);
        } catch {}
    }
    if (process.platform !== 'win32') {
        try {
            const processes = execFileSync('ps', ['-axo', 'command='], {encoding: 'utf8', timeout: 1500, stdio: ['ignore', 'pipe', 'ignore']});
            for (const line of processes.split('\n')) {
                if (!/^\s*(?:\/(?:Applications|Users\/[^/\n]+\/Applications)\/Google Chrome\.app\/Contents\/MacOS\/Google Chrome|\/\S+\/(?:google-chrome(?:-stable)?|chromium|chrome))(?:\s|$)/.test(line)) continue;
                const port = /--remote-debugging-port(?:=|\s+)(\d+)/.exec(line)?.[1];
                if (!port || !Number(port)) continue;
                if (/\s--no-sandbox(?:\s|$)/.test(line)) rejected.set(port, '关闭了安全保护（--no-sandbox），请正常退出旧实例再从安全入口打开');
                else if (profiles.some(dir => line.includes(dir))) dedicated.add(port);
                else if (!rejected.has(port)) rejected.set(port, '被其他浏览器占用，专用目录不符，未连接');
            }
        } catch {}
    }
    const addresses = explicit ? [explicit] : [...new Set([...profilesByPort.keys(), ...dedicated])].map(p => 'http://127.0.0.1:' + p);
    let sandboxBlocked = false;
    let occupiedDetail = '';
    for (const address of addresses) {
        try {
            const url = new URL(address);
            if (url.protocol !== 'http:' || !loopback.has(url.hostname) || !url.port || url.username || url.password) continue;
            const reply = await fetch(new URL('/json/version', url), {redirect: 'error', signal: AbortSignal.timeout(1200)});
            const info = await reply.json();
            if (reply.ok && /^(?:Chrome|Chromium)\//.test(info.Browser) && info.webSocketDebuggerUrl) {
                const wsPath = new URL(info.webSocketDebuggerUrl).pathname;
                const paths = profilesByPort.get(url.port);
                const matched = paths?.size ? paths.has(wsPath) : dedicated.has(url.port);
                if (!matched || rejected.has(url.port)) {
                    occupiedDetail = '端口 ' + url.port + ' ' + (rejected.get(url.port) || '被其他浏览器占用，专用目录不符，未连接');
                    continue;
                }
                return {origin: url.origin, browser: info.Browser, wsUrl: info.webSocketDebuggerUrl};
            }
        } catch (error) {
            const code = error?.cause?.code || error?.code || '';
            if (code === 'EPERM' || code === 'EACCES') sandboxBlocked = true;
        }
    }
    if (sandboxBlocked) throw browserError('needs_permission', '连接专用浏览器受阻（EPERM），请申请本机执行权限后重试，无需重开');
    if (occupiedDetail) throw browserError('port_occupied', occupiedDetail);
    throw browserError('needs_launch', '请用统一入口打开专用采集浏览器');
}

async function openSocket(debug, timeoutMs = 4000) {
    const socket = new WebSocket(debug);
    return new Promise((resolve, reject) => {
        const fail = message => {
            clearTimeout(timer);
            socket.close();
            reject(new Error(message));
        };
        const timer = setTimeout(() => fail('标签页连接超时'), timeoutMs);
        const onError = () => fail('标签页连接失败');
        socket.addEventListener('error', onError, {once: true});
        socket.addEventListener('open', () => {
            clearTimeout(timer);
            socket.removeEventListener('error', onError);
            resolve(socket);
        }, {once: true});
    });
}

function socketCaller(socket, timeoutMs = 7000) {
    let serial = 0;
    return (method, params) => new Promise((resolve, reject) => {
        const msgId = ++serial;
        const timeout = setTimeout(() => finish(new Error('浏览器动作超时')), timeoutMs);
        function finish(error, result) {
            clearTimeout(timeout);
            socket.removeEventListener('message', onMessage);
            socket.removeEventListener('close', onClose);
            if (error) reject(error);
            else resolve(result);
        }
        function onClose() { finish(new Error('浏览器连接已断开')); }
        function onMessage(event) {
            const reply = JSON.parse(event.data);
            if (reply.id === msgId) finish(reply.error && new Error('浏览器动作失败：' + method), reply.result);
        }
        socket.addEventListener('message', onMessage);
        socket.addEventListener('close', onClose);
        try { socket.send(JSON.stringify({id: msgId, method, params})); }
        catch { onClose(); }
    });
}

async function createBackgroundTarget(browserWsUrl, background) {
    let socket;
    try {
        const debug = new URL(browserWsUrl);
        if (debug.protocol !== 'ws:' || !loopback.has(debug.hostname)) return '';
        socket = await openSocket(debug, 3000);
        const result = await socketCaller(socket, 3000)('Target.createTarget', {url: 'about:blank', background});
        return result?.targetId || '';
    } catch { return ''; } finally { socket?.close(); }
}

async function chromeTab(endpoint, resumeId = '', browserWsUrl = '', background = true, strictBackground = false) {
    const request = (path, method = 'GET') => fetch(endpoint + path, {
        method, redirect: 'error', signal: AbortSignal.timeout(5000),
    });
    const findTab = async id => {
        try {
            const listed = await request('/json/list');
            const tabs = listed.ok ? await listed.json() : [];
            return tabs.find(tab => tab?.id === id && tab.type === 'page' && tab.webSocketDebuggerUrl);
        } catch { return null; }
    };
    let target = resumeId ? await findTab(resumeId) : null;
    if (resumeId && !target) throw browserError('tab_expired', '原采集页已失效，保留批次，未重新开页');
    const reused = Boolean(target);
    const created = !target && browserWsUrl && await createBackgroundTarget(browserWsUrl, background);
    if (created) {
        for (let attempt = 0; attempt < 5 && !target; attempt++) {
            target = await findTab(created);
            if (!target) await wait(200);
        }
        if (!target) throw new Error('未查到已开的采集页，保留现场，不重复开页');
    }
    if (!target) {
        if (background && strictBackground) throw new Error('静默开页失败，未转前台，请重试或传已有任务 --tab');
        const response = await request('/json/new?about:blank', 'PUT');
        if (!response.ok) throw new Error('专用 Chrome 无法新建临时标签页');
        target = await response.json();
    }
    const {id, webSocketDebuggerUrl} = target;
    const closeTab = async () => { try { await request('/json/close/' + encodeURIComponent(id)); } catch {} };
    let socket;
    try {
        const debug = new URL(webSocketDebuggerUrl);
        if (debug.protocol !== 'ws:' || !loopback.has(debug.hostname) || debug.port !== new URL(endpoint).port
            || debug.pathname !== '/devtools/page/' + id) throw new Error('标签页连接地址无效');
        socket = await openSocket(debug);
    } catch (error) {
        socket?.close();
        if (!reused) await closeTab();
        throw error;
    }
    const call = socketCaller(socket);
    const tabGuard = `(() => {
        const bad = /^(?:bytedance|snssdk\\d*|aweme|xhsdiscover|bilibili|weixin):/i;
        const mute = m => { if (m && 'muted' in m) { try { m.muted = true; m.volume = 0; } catch {} } };
        const origPlay = HTMLMediaElement.prototype.play;
        HTMLMediaElement.prototype.play = function(...a) { mute(this); return origPlay.apply(this, a); };
        for (const ev of ['play', 'playing', 'loadedmetadata', 'volumechange']) {
            document.addEventListener(ev, e => { if (e.target && !e.target.muted) mute(e.target); }, true);
        }
        const desc = Object.getOwnPropertyDescriptor(HTMLIFrameElement.prototype, 'src');
        if (desc?.set) Object.defineProperty(HTMLIFrameElement.prototype, 'src', {
            configurable: true, enumerable: true, get: desc.get,
            set(v) { if (!bad.test(String(v || ''))) return desc.set.call(this, v); },
        });
        const origAttr = Element.prototype.setAttribute;
        Element.prototype.setAttribute = function(k, v) {
            if ((k === 'src' || k === 'href') && bad.test(String(v || ''))) return;
            return origAttr.call(this, k, v);
        };
        const origClick = HTMLAnchorElement.prototype.click;
        HTMLAnchorElement.prototype.click = function(...a) {
            if (bad.test(String(this.href || this.getAttribute('href') || ''))) return;
            return origClick.apply(this, a);
        };
    })();`;
    return {
        id,
        reused,
        call,
        async guard() {
            await call('Page.enable').catch(() => {});
            await call('Page.addScriptToEvaluateOnNewDocument', {source: tabGuard}).catch(() => {});
        },
        async evaluate(fn, ...args) {
            const value = await call('Runtime.evaluate', {
                expression: '(' + fn + ')(...' + JSON.stringify(args) + ')',
                returnByValue: true,
            });
            if (value.exceptionDetails) {
                const {exception, lineNumber} = value.exceptionDetails;
                const kind = /^[A-Za-z]+Error$/.test(exception?.className || '') ? exception.className : 'Error';
                throw browserError('page_script_error', `页面脚本异常（${kind}，页内脚本第 ${lineNumber + 1} 行）`);
            }
            return value.result.value;
        },
        disconnect() { socket.close(); },
        async close() { socket.close(); await closeTab(); },
    };
}

function pageGate() {
    const href = location.href;
    const text = (document.body?.innerText || '').trim();
    const douyin = /(?:^|\.)douyin\.com$/i.test(location.hostname);
    const visibleBlocking = selector => [...document.querySelectorAll(selector)].some(el => {
        const rect = el.getBoundingClientRect();
        return el.getClientRects().length > 0 && rect.width >= 120 && rect.height >= 80;
    });
    const xhs = /(?:^|\.)xiaohongshu\.com$/i.test(location.hostname);
    const notice = pattern => (!document.querySelector('.note-content, [data-e2e="video-desc"], article') && pattern.test(text)) || [...document.querySelectorAll('[role="alert"], [role="dialog"], [class*="error" i], [class*="empty" i], [class*="unavailable" i]')]
        .some(el => el.getClientRects().length && !el.closest('.note-content, [data-e2e="video-desc"], [data-e2e="comment-list"]')
            && pattern.test((el.innerText || '').trim()));
    const missingNote = xhs && notice(/^(?:当前|该|此)?笔记(?:暂时无法浏览|不存在|已删除|已被删除)(?:[，。！\n]|$)/);
    if ((!missingNote && /(?:^|\/)website-login\/error(?:\/|$)/i.test(location.pathname))
        || ((douyin || xhs) && notice(/^(?:平台安全限制|安全访问限制|访问受限|异常访问|检测到异常访问|当前访问异常|当前网络环境存在风险)(?:[，。：！\n].*)?$/s))) {
        return {gate: 'site_restricted', href, detail: '平台限制访问'};
    }
    if (/(?:^|\/)(?:verify|captcha|secsdk)(?:\/|$)/i.test(location.pathname)
        || visibleBlocking('.captcha_verify_container, #captcha_container, .red-captcha, [id*="captcha"], [class*="captcha"], iframe[src*="captcha"], iframe[src*="verify"], iframe[src*="secsdk"]')) {
        return {gate: 'needs_verification', href};
    }
    if (xhs) {
        const login = window.__INITIAL_STATE__?.user?.loggedIn;
        const loggedOut = (login?.value ?? login) === false;
        const profile = /^\/user\/profile\/[a-f0-9]{24}\/?$/i.test(location.pathname);
        const note = '#noteContainer, .note-container, .note-content, .note-detail-mask';
        const limit = '电脑设备登录超限';
        const dialogs = '[role="dialog"], [aria-modal="true"], .login-modal, .login-container, [class*="login-mask"], #login-pannel';
        const visible = el => el.getClientRects().length && getComputedStyle(el).visibility === 'visible';
        if (text.includes(limit) && [...document.querySelectorAll('h1,h2,h3,[role="heading"],p,span,div')].some(el => !el.closest(note) && !el.querySelector(note) && visible(el)
            && (el.closest(dialogs) || (profile && loggedOut)) && /^电脑设备登录超限(?:[，,。！!]?请重新登录)?$/.test((el.innerText || '').replace(/\s+/g, '')))) {
            return {gate: 'needs_login', href, detail: limit + '，可能与其他浏览器同号互挤'};
        }
        if (profile && loggedOut) {
            const root = document.querySelector('#userPostedFeeds, .user-posted-feeds')
                || document.querySelector('section.note-item a.cover[href]')?.closest('.feeds-container');
            const cards = [...(root?.querySelectorAll('section.note-item') || [])].filter(visible);
            if (cards.length && cards.every(card => !card.getAttribute('data-note-id')?.trim())) {
                return {gate: 'needs_login', href, detail: '小红书主页仅显示未登录预览'};
            }
        }
    }
    if (href === 'about:blank' || (!text && !document.querySelector('img,video,iframe,canvas'))) return {gate: 'blank_page', href};
    if (/(?:^|\/)(?:login|signin|passport)(?:\/|$)/i.test(location.pathname)
        || visibleBlocking('.login-modal, .login-container, [class*="login-mask"], #login-pannel, [data-e2e="login-modal"]')
        || (douyin && [...document.querySelectorAll('[role="dialog"], [class*="login"], [id*="login"], [class*="modal"]')].some(el => {
            const rect = el.getBoundingClientRect();
            return el.getClientRects().length > 0 && getComputedStyle(el).visibility === 'visible'
                && rect.width >= 180 && rect.height >= 160
                && /扫码登录|验证码登录|手机号登录|登录后即可|请先登录|微信扫码/.test(el.innerText || '');
        }))) {
        return {gate: 'needs_login', href};
    }
    if (missingNote || (douyin && notice(/^(?:(?:抱歉[，,])?(?:该|此)?(?:视频|作品)(?:已被(?:作者)?删除|已删除|不存在|已设(?:置)?为私密|为私密(?:视频|作品)|仅作者可见|私密不可看)|私密不可看|已删除)(?:[，。！\n]|$)/)))
        return {gate: 'not_found', href};
    const works = douyin && document.querySelector('[data-e2e="user-post-list"], [data-e2e="user-post-list-container"]');
    const serviceError = '服务异常，重新刷新拉取数据';
    if (works && !works.querySelector('a[href*="/video/"], a[href*="/note/"]')
        && [works, ...works.querySelectorAll('div, p, span')].some(el =>
            el.getClientRects().length && (el.innerText || '').replace(/\s+/g, '') === serviceError)) {
        return {gate: 'service_error', href, detail: serviceError};
    }
    return {gate: 'none', href};
}

function accountStep(platform, home, pull) {
    const hidden = Boolean(document.hidden);
    if (location.protocol !== 'https:' || location.hostname !== home.host
        || location.pathname.replace(/\/$/, '') !== home.path) return {pending: true, hidden};
    const xhs = platform === 'xiaohongshu';
    const postLink = xhs ? 'section.note-item a.cover[href]' : 'a[href*="/video/"], a[href*="/note/"]';
    const first = document.querySelector(postLink);
    const root = xhs ? document.querySelector('#userPostedFeeds, .user-posted-feeds') || first?.closest('.feeds-container')
        : document.querySelector('[data-e2e="user-post-list"], [data-e2e="user-post-list-container"]') || first?.closest('ul');
    if (!root) return {pending: true, hidden};
    const douyinScroller = xhs ? null : root.closest('.route-scroll-container');
    let scroller = root;
    while (scroller && scroller !== document.body && !(
        /auto|scroll/.test(getComputedStyle(scroller).overflowY) && scroller.scrollHeight > scroller.clientHeight + 2
    )) scroller = scroller.parentElement;
    if (douyinScroller?.scrollHeight > douyinScroller?.clientHeight) scroller = douyinScroller;
    if (!scroller || scroller === document.body) scroller = document.scrollingElement;
    const {scrollTop, scrollHeight, clientHeight} = scroller;
    const end = scrollTop + clientHeight >= scrollHeight - 3;
    const links = root.querySelectorAll(postLink), hasCards = links.length > 0;
    if (window.__hongshuCards?.path !== home.path || (home.first && !scrollTop))
        window.__hongshuCards = {path: home.path, seen: new WeakMap(), pending: new WeakMap()};
    const {seen, pending} = window.__hongshuCards;
    const textOf = node => node?.textContent?.trim() || '';
    const metric = value => /^(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?\s*[万亿kw]?\+?$/i.test(value) ? value : '';
    const records = [];
    let playCounts = false;
    for (const link of links) {
        const card = xhs ? link.closest('section.note-item') : link.closest('li') || link;
        const id = xhs ? card?.getAttribute('data-note-id') : /^\/(?:video|note)\/(\d+)\/?$/.exec(link.pathname)?.[1];
        if (!id || seen.get(card) === id || !link.getClientRects().length) continue;
        const url = new URL(link.href, location.href);
        if (url.origin !== location.origin || !url.pathname.replace(/\/$/, '').endsWith('/' + id)) continue;
        let title = textOf(card.querySelector(xhs ? '.title span, .title' : '[data-e2e="video-desc"], p'))
            || link.getAttribute('title') || link.querySelector('img[alt]')?.getAttribute('alt')
            || link.innerText.split('\n').map(s => s.trim()).find(s => s && !metric(s)) || '';
        if (/^(未知|待补|.+于\d{8}发布的作品)$/.test(title.trim())) title = '';
        const like = xhs ? card.querySelector('.like-wrapper .count') : card.querySelector('[data-e2e="video-like-count"], [aria-label^="点赞"], .author-card-user-video-like');
        const likes = metric(textOf(like)) || metric(like?.getAttribute('aria-label')?.replace(/^点赞\s*/, '') || '');
        const plays = !xhs && !like && card.querySelector('[aria-label^="播放量"], [data-e2e="video-play-count"]')?.getClientRects().length;
        if (plays) playCounts = true;
        const prior = pending.get(card);
        if (title && (likes || plays) || prior?.id === id) {
            seen.set(card, id);
            pending.delete(card);
        } else pending.set(card, {id, title, likes});
        if (prior?.id === id && !(title && !prior.title || likes && !prior.likes)) continue;
        const coverUrl = [...(xhs ? card : link).querySelectorAll(xhs ? 'a.cover img[src]' : 'img, video[poster]')]
            .filter(el => !el.closest('[class*="avatar" i],[class*="icon" i],[data-e2e*="avatar"]')
                && !(el.naturalWidth && (el.naturalWidth < 60 || el.naturalHeight < 60)))
            .flatMap(el => el.tagName === 'VIDEO' ? [el.poster] : [el.currentSrc, el.src, el.dataset?.src])
            .find(src => /^https:\/\//i.test(src) && !/avatar|transparent|placeholder|spacer|\/icons?\/|\.svg(?:[?#]|$)/i.test(src));
        records.push({
            id, url: url.href, title,
            pinned: home.incremental && (!!card.querySelector('[aria-label*="置顶"]') || card.getAttribute('aria-label')?.includes('置顶')
                || [...card.querySelectorAll('*')].some(el => /^(已)?置顶$/.test(textOf(el)))),
            ...(likes ? {likes_display: likes, evidence: {likes: '作品卡片点赞'}} : {}),
            ...(coverUrl ? {cover_url: coverUrl} : {}),
        });
    }
    const profile = xhs ? null : document.querySelector('[data-e2e="user-info"]')?.cloneNode(true);
    profile?.querySelectorAll('br, [aria-label^="认证徽章"], [title^="认证徽章"], [data-e2e="verify-badge"], [data-e2e="verify-info"]').forEach(node => node.replaceWith('\n'));
    const accountName = xhs
        ? (textOf(document.querySelector('.user-name, .info-part .user-nickname')) || document.title.replace(/\s*[-_|｜]\s*小红书\s*$/, '').trim())
        : (textOf(profile?.querySelector('[data-e2e="user-nickname"]')) || textOf(profile?.querySelector('h1'))
            || document.title.replace(/\s*的抖音\s*[-_|｜]\s*抖音\s*$/, '').replace(/\s*[-_|｜]\s*抖音\s*$/, '').trim());
    const countText = textOf(document.querySelector('[data-e2e="user-tab-post"], [data-e2e="user-post-tab"]'))
        || [...document.querySelectorAll('button, [role="tab"], span')].map(textOf).find(text => /^作品\s*\d+$/.test(text))
        || '';
    const count = /作品\s*([0-9]+)$/.exec(countText)?.[1] || null;
    const footer = end ? [...root.parentElement.querySelectorAll('span, p, div, [aria-busy="true"]')].filter(node =>
        !node.closest('li, section.note-item') && node.getClientRects().length && !node.childElementCount) : [];
    const loading = footer.some(node => /^加载中[.。…]*$/.test(textOf(node)) || node.matches('[aria-busy="true"], .loading'));
    const endText = footer.some(node => /^[-—–\s]*(?:你到底啦[！!~～]?|没有更多(?:作品|笔记)?(?:了)?|已经到底了|THE\s+END)[-—–\s]*$/i.test(textOf(node)));
    if (hasCards) scroller.scrollTop += Math.floor(clientHeight * (pull ? -0.45 : 0.8));
    return {records, hasCards, scrollTop, count, accountName, end, endText, loading, playCounts, scrollHeight, hidden};
}

function playerEvidence(platform, targetHost, expectedId) {
    if (location.protocol !== 'https:' || location.hostname !== targetHost
        || !location.pathname.replace(/\/$/, '').endsWith('/' + expectedId)) return null;
    const xhs = platform === 'xiaohongshu';
    const noteScope = xhs && document.querySelector('#noteContainer, .note-container, .note-detail-mask');
    if (xhs && !noteScope) return {reason: 'page_pending'};
    const pageNote = xhs && window.__INITIAL_STATE__?.note?.noteDetailMap?.[expectedId]?.note;
    const note = pageNote?.noteId === expectedId ? pageNote : null;
    const imageNote = note?.type === 'normal' && noteScope?.getClientRects().length > 0;
    const host = xhs ? /(?:^|\.)(?:xhscdn\.com|xiaohongshu\.com)$/ : /(?:^|\.)(?:douyinvod\.com|douyin\.com)$/;
    const mediaUrl = (value, upgrade = false) => {
        if (typeof value !== 'string') return null;
        try {
            const u = new URL(upgrade ? value.replace(/^http:/, 'https:') : value);
            return u.protocol === 'https:' && host.test(u.hostname) && !u.username && !u.password ? u : null;
        }
        catch { return null; }
    };
    const detail = !xhs && document.querySelector('[data-e2e="video-detail"]');
    const main = !xhs && (document.querySelector('.video-detail-container.video_' + expectedId)
        || detail?.querySelector('[data-e2e="player-container"], .video-detail-container'));
    const metric = v => {
        const value = String(v ?? '').replace(/(?<=\d),(?=\d{3}(?:\D|$))/g, '');
        const match = /(?:^|\s)(\d+(?:\.\d+)?\s*[万亿wWkK]?\+?)(?:\s|$)/.exec(value);
        return match ? match[1].replace(/\s+/g, '') : '';
    };
    const otherWork = u => u.searchParams.getAll('__vid').some(id => id !== expectedId);
    const likeSelector = '[data-e2e="detail-video-digg-count"], [data-e2e="video-like-count"], [data-e2e="video-player-digg"], [aria-label^="点赞"]';
    const nickname = el => {
        const copy = el.cloneNode(true);
        const badges = copy.querySelectorAll('br, [aria-label^="认证徽章"], [title^="认证徽章"], [data-e2e="verify-badge"], [data-e2e="verify-info"]');
        if (!badges.length) return (el.innerText || el.textContent || '').trim();
        badges.forEach(node => node.replaceWith('\n'));
        return copy.textContent.trim();
    };
    let authorText = '';
    const publishSelector = '[data-e2e="detail-video-publish-time"], [data-e2e="video-publish-time"]';
    const likesOf = el => metric(el?.textContent) || metric(el?.getAttribute('aria-label')?.replace(/^点赞\s*/, ''));
    const dateOf = raw => /(\d{4})[-/.年](\d{1,2})[-/.月](\d{1,2})/.exec(raw)
        ?.slice(1).map(n => n.padStart(2, '0')).join('-') || '';
    if (!xhs) {
        const notePath = location.pathname.startsWith('/note/');
        const scope = (notePath && document.querySelector('main[data-e2e="note-detail"]'))
            || main?.closest('[data-e2e="video-detail"], [data-e2e="note-detail"]') || detail || main;
        const belongs = el => {
            if (!el || el.closest('.noteSideBarContainer, #detailrelatedVideoCard, #related-card-list-container, [data-e2e*="related"], [data-e2e*="recommend"], [data-e2e*="comment"], [data-e2e^="ad-"], [class*="recommend" i], [class*="related" i], .swiper-slide-duplicate, .slick-cloned, [data-clone="true"]')) return false;
            for (let n = el; n; n = n.parentElement) {
                const id = n.dataset.awemeId || n.dataset.itemId || n.dataset.noteId || /\bvideo_(\d+)\b/.exec(n.className)?.[1];
                if (id && id !== expectedId) return false;
                if (n === scope) return true;
            }
            return false;
        };
        const matches = (sel, root = scope) => [...(root?.querySelectorAll(sel) || [])].filter(belongs);
        const pick = (sel, root) => matches(sel, root)[0];
        const nameOf = sel => matches(sel).map(nickname).find(Boolean);
        authorText = nameOf('[data-e2e="detail-video-author-name"]')
            || nameOf('[data-e2e="detail-video-info"] [data-e2e="user-nickname"]');
        const player = pick('[data-e2e="player-container"]') || (belongs(main) ? main : scope);
        const gallery = pick('[data-e2e="note-image-list"], [data-e2e="image-list"], [data-e2e="photo-slide"], .xgplayer-playswitch-images', player);
        if (notePath || gallery?.getClientRects().length) {
            const pending = {reason: 'page_pending'};
            if (!scope?.getClientRects().length || !/^\/(note|video)\/\d+\/?$/.test(location.pathname)) return pending;
            const slides = [...(gallery || player).querySelectorAll('.dySwiperSlide, [data-swiper-slide-index], .swiper-slide, [data-e2e="image-item"]')].filter(belongs);
            const nodes = slides.length ? slides : gallery?.querySelectorAll('img') || [];
            const images = [];
            for (const node of nodes) {
                let src;
                for (const img of node.tagName === 'IMG' ? [node] : node.querySelectorAll('img')) {
                    if (!belongs(img) || img.closest('[class*="avatar" i], [class*="icon" i], [data-e2e*="avatar"], [data-e2e*="icon"]')) continue;
                    src = [img.dataset.original, img.dataset.src, img.currentSrc, img.src].find(v => {
                        if (v === img.currentSrc && img.naturalWidth && Math.min(img.naturalWidth, img.naturalHeight) < 60) return false;
                        if (!/^https:\/\//i.test(v) || /avatar|placeholder|transparent|spacer|\/icons?\/|\.svg(?:[?#]|$)/i.test(v)) return false;
                        const u = URL.parse(v);
                        return u && !u.username && !u.password && !otherWork(u);
                    });
                    if (src) break;
                }
                if (!src && slides.length) return pending;
                if (!src) continue;
                const i = Number(node.dataset.swiperSlideIndex ?? node.dataset.index ?? images.length);
                if (!Number.isInteger(i) || i < 0 || i > nodes.length || (images[i] && images[i] !== src)) return pending;
                images[i] = src;
            }
            const urls = [...new Set(images.slice(images[0] ? 0 : 1))];
            const read = el => (el?.innerText || el?.textContent || '').trim();
            const text = sel => matches(sel).map(read).find(Boolean) || '';
            const count = /(?:^|\n)\s*\d+\s*\/\s*(\d+)\s*(?:\n|$)/.exec(player.innerText)?.[1]
                || gallery?.dataset.imageCount || scope.dataset.imageCount || slides[0]?.getAttribute('aria-setsize') || text('.swiper-pagination-total')
                || /\d+\s*\/\s*(\d+)/.exec(text('[data-e2e="image-count"], .swiper-pagination'))?.[1] || urls.length;
            if (!urls.length || urls.includes(undefined) || urls.length !== Number(count)) return pending;
            const stamp = [...scope.querySelectorAll('*')].find(n => !n.childElementCount && /^发布时间[：:]\s*\d{4}[-/.年]\d{1,2}[-/.月]\d{1,2}/.test(n.textContent.trim()) && belongs(n));
            const published = dateOf(read(stamp) || text(publishSelector + ', [data-e2e="note-publish-time"]'));
            const caption = pick('[data-e2e="note-desc"], [data-e2e="video-desc"], [data-e2e="detail-video-desc"]');
            const desc = [caption, stamp?.parentElement?.previousElementSibling]
                .filter(n => belongs(n) && n.tagName !== 'H1').map(read).find(Boolean) || '';
            const author = authorText || nameOf('[data-e2e="note-author"], [data-e2e="user-nickname"]')
                || nameOf('[data-e2e="user-info"] [data-click-from="title"]') || nameOf('[data-e2e="user-info"] a[href*="/user/"]')
                || nameOf('a[href*="/user/"]') || '';
            return {url: location.href, content_type: '图文', text: desc, title: text('h1, [data-e2e="note-title"]') || desc,
                author, published, like_count: likesOf(pick('[data-e2e="video-player-digg"]') || pick(likeSelector)),
                expected_image_count: urls.length, image_urls: urls};
        }
    }
    const fullUrl = u => u && !otherWork(u) && ![...u.searchParams.keys()]
        .some(key => /^(?:bytestr|range)$/.test(xhs ? key : key.toLowerCase()));
    const dyCdn = u => /(?:^|\.)douyinvod\.com$/.test(u.hostname) && (u.pathname.includes('/video/tos/')
        || (u.hostname.endsWith('.douyinvod.com') && u.protocol === 'https:' && !u.port && !u.username && !u.password
            && /^\/[0-9a-f]{32}\/[0-9a-f]{8}\//i.test(u.pathname) && u.searchParams.has('__vid') && fullUrl(u)));
    const dyDirect = u => fullUrl(u) && (dyCdn(u) || u.pathname.includes('/aweme/v1/play/'));
    const isVideo = u => /\/media-video[^/]*\/?$/.test(u.pathname);
    const playable = v => Number.isFinite(v.duration) && v.duration > 0 && v.getBoundingClientRect().height >= 80;
    const noteDur = [note?.video?.capa?.duration, note?.video?.media?.video?.duration]
        .map(Number).find(d => Number.isFinite(d) && d > 0) || null;
    const variants = Object.values(note?.video?.media?.stream || {}).filter(Array.isArray).flat()
        .map(v => ({...v, url: mediaUrl(v?.masterUrl, true)?.href}))
        .filter(v => v.url && (!v.format || v.format === 'mp4') && Number(v.audioBitrate) > 0);
    let videos = [], bound = [], perfAudio = [], videoUrls = [], duration = noteDur, douyinFast = false;
    if (variants.length) {
        const estimate = v => Number(v.size) || Number(v.avgBitrate) * (noteDur || 1) / 8 || Infinity;
        const readable = v => Number(Math.min(v.width, v.height) >= 720);
        variants.sort((a, b) => readable(b) - readable(a) || estimate(a) - estimate(b));
        bound = [...new Set(variants.map(v => v.url))];
    } else if (!imageNote) {
        const sources = v => [v.currentSrc, ...[...v.querySelectorAll('source[src]')].map(s => s.src)].map(u => mediaUrl(u)).filter(Boolean);
        const players = [...((xhs ? noteScope : main)?.querySelectorAll('video') || [])].filter(v => {
            if (xhs) return playable(v);
            if (v.closest('[data-e2e^="ad-"], [data-e2e^="video-ad"], [data-e2e="advertisement"], [data-ad-id], .xgplayer-ad, [class*="ad-container"], [class*="ad-player"]')) return false;
            const urls = sources(v);
            return !urls.some(otherWork) && (playable(v) || urls.some(dyDirect));
        });
        if (players.length !== 1) return {reason: players.length ? 'ambiguous_stream' : 'player_pending'};
        const player = players[0];
        const current = sources(player).filter(u => xhs || dyDirect(u));
        const direct = [...new Set(current.filter(u => xhs || !isVideo(u)).map(u => u.href))];
        duration = Number.isFinite(player.duration) && player.duration > 0 ? player.duration : noteDur;
        videos = [{src: direct[0] || (player.currentSrc.startsWith('blob:') ? player.currentSrc : ''),
            duration, active: !player.paused, sources: direct}];
        bound = direct;
        if (!direct.length || !xhs) {
            const resources = [...new Set(performance.getEntriesByType('resource').map(r => r.name))]
                .map(u => mediaUrl(u)).filter(fullUrl);
            if (xhs) {
                const paths = new Map(resources.filter(u => /\/stream\/|\.mp4(?:$|\?)/.test(u.href)).map(u => [u.pathname, u.href]));
                if (paths.size !== 1) return {reason: paths.size ? 'ambiguous_stream' : 'player_pending'};
                bound = [...paths.values()];
            } else {
                const isAudio = u => /media-audio/.test(u.pathname);
                const audio = resources.filter(isAudio);
                const directIds = new Set(current.map(u => u.searchParams.get('video_id')).filter(Boolean));
                const linked = u => direct.includes(u.href) || directIds.has(u.searchParams.get('video_id'))
                    || (u.searchParams.get('__vid') === expectedId && (!directIds.size || !u.searchParams.has('video_id')));
                const attributed = [...current, ...resources.filter(u => linked(u) && (dyDirect(u) || isAudio(u)))];
                let candidates = attributed.filter(u => dyDirect(u) && !isAudio(u));
                perfAudio = attributed.filter(u => !isVideo(u) && !direct.includes(u.href)).map(u => u.href);
                if (!attributed.length && duration && audio.length === 1 && !audio[0].searchParams.has('video_id')) {
                    perfAudio = [audio[0].href];
                    const key = audio[0].searchParams.get('l');
                    const video = resources.filter(u => isVideo(u) && dyCdn(u) && !u.searchParams.has('video_id') && !u.searchParams.has('__vid'));
                    candidates = video.filter(u => key ? u.searchParams.get('l') === key
                        : !u.searchParams.get('l') && video.length === 1);
                }
                const bitrate = u => Number(u.searchParams.get('br') || Infinity);
                videoUrls = [...new Set(candidates.sort((a,b) => bitrate(a)-bitrate(b)).map(u => u.href))];
                if (!direct.length && !perfAudio.length) return {reason: audio.length > 1 ? 'ambiguous_stream' : 'player_pending'};
                douyinFast = candidates.some(dyCdn);
            }
        }
    }
    const textOf = (sel, scope = document) => (scope?.querySelector(sel)?.textContent || '').trim();
    const bodyText = document.body?.innerText || '';
    const meta = {};
    if (platform === 'douyin') {
        const rawTitle = textOf('[data-e2e="detail-video-info"] h1, [data-e2e="video-desc"], h1') || document.title.replace(/\s*[-_|｜]\s*抖音\s*$/, '').trim();
        if (rawTitle) meta.title = rawTitle;
        const metaDesc = document.querySelector('meta[name="description"]')?.getAttribute('content') || '';
        const beforePub = /([\s\S]+?)于\d{8}发布在抖音/.exec(metaDesc)?.[1] || '';
        const metaSegs = beforePub.split(/\s+-\s+/).map(s => s.trim()).filter(Boolean);
        const metaTail = metaSegs.length >= 2 ? metaSegs[metaSegs.length - 1] : '';
        const metaAuthor = (metaTail && metaTail.length <= 40 && !/[，。！？!?：:；;、]/.test(metaTail)) ? metaTail : '';
        const author = authorText || metaAuthor
            || [...(detail?.querySelectorAll('[data-e2e="related-video"] > [data-e2e="user-info"] a[href*="/user/"]') || [])]
                .map(nickname).find(Boolean);
        if (author) meta.author = author;
        const pubRaw = textOf(publishSelector)
            || (/发布时间[：:]\s*(\d{4}[-/.年]\d{1,2}[-/.月]\d{1,2}(?:日)?(?:\s+\d{1,2}:\d{2})?)/.exec(bodyText)?.[1] || '');
        const published = dateOf(pubRaw);
        if (published) meta.published = published;
        const likes = likesOf(document.querySelector(likeSelector));
        if (likes) meta.like_count = likes;
    } else {
        const firstText = (...selectors) => selectors.map(sel => (noteScope || document).querySelector(sel))
            .map(el => el?.getClientRects().length && (el.innerText || el.textContent || '').trim()).find(Boolean) || '';
        const shanghaiDate = v => {
            const n = Number(v), ms = n >= 1e11 ? n : n * 1000;
            if (!Number.isFinite(ms) || ms < 946684800000 || ms > 4102444800000) return '';
            return new Date(ms + 8 * 3600000).toISOString().slice(0, 10);
        };
        const docTitle = document.title.replace(/\s*[-_|｜]\s*小红书\s*$/, '').trim();
        const rawTitle = firstText('#detail-title', '.note-content .title', 'h1') || String(note?.title || '').trim() || (/^小红书(?:\s*[-_|｜]\s*(?:你的生活兴趣社区|标记我的生活))?$/.test(docTitle) ? '' : docTitle);
        if (rawTitle) meta.title = rawTitle;
        const desc = firstText('#detail-desc', '.note-content .desc');
        if (desc) meta.text = desc;
        const author = firstText('.author-wrapper .username', '.author-container .username', '.user-info .username');
        if (author) meta.author = author;
        const pubRaw = firstText('.bottom-container .date', '.note-content .date');
        if (pubRaw) meta.published_display = pubRaw;
        const pubTime = shanghaiDate(note?.time), editTime = !pubTime && shanghaiDate(note?.lastUpdateTime);
        if (pubTime || editTime) Object.assign(meta, {published: pubTime || editTime, date_kind: pubTime ? 'published' : 'edited'});
        else if (pubRaw) {
            const dm = /^((?:\d{4}|\d{2})[-/.]\d{1,2}[-/.]\d{1,2}|\d{1,2}-\d{1,2})(?:\s+[\u4e00-\u9fa5A-Za-z]+)?$/.exec(pubRaw.replace(/^(?:编辑于|发布于)\s*/, '').trim());
            if (dm) meta.published = dm[1];
            meta.date_kind = /^编辑于(?:\s|$)/.test(pubRaw) ? 'edited' : (dm ? 'published' : 'unknown');
        }
        const likes = metric(firstText('.engage-bar .like-wrapper .count', '.interact-container .like-wrapper .count', '.engage-bar-container .like-wrapper .count')) || metric(note?.interactInfo?.likedCount);
        if (likes) meta.like_count = likes;
    }
    if (imageNote) {
        const images = note.imageList || [], slides = new Map();
        for (const el of noteScope.querySelectorAll('[data-swiper-slide-index]')) {
            const index = el.getAttribute('data-swiper-slide-index'), img = el.querySelector('img');
            const url = mediaUrl(img?.currentSrc, true) || mediaUrl(img?.src, true);
            if (/^(0|[1-9]\d*)$/.test(index) && !slides.get(+index)) slides.set(+index, url?.href);
        }
        const count = images.length || slides.size;
        if ([...slides.keys()].some(i => i >= count)) return {reason: 'page_pending'};
        const urls = Array.from({length: count}, (_, i) =>
            (mediaUrl(images[i]?.urlDefault, true) || mediaUrl(images[i]?.urlPre, true))?.href || slides.get(i));
        if (!count || urls.some(url => !url)) return {reason: 'page_pending'};
        return {url: location.href, ...meta, content_type: '图文', expected_image_count: count, image_urls: urls};
    }
    return {url: location.href, ...meta, videos, duration,
        ...(xhs ? {content_type: '视频', stream_urls: bound, note_stream_count: variants.length} : {audioUrls: perfAudio, videoUrls, douyinFast})};
}

function save(path, result) {
    mkdirSync(dirname(path), {recursive: true});
    const temp = join(dirname(path), '.' + randomUUID() + '.tmp');
    try {
        writeFileSync(temp, JSON.stringify(result, null, 2) + '\n', {flag: 'wx', mode: 0o600});
        renameSync(temp, path);
    } catch (error) {
        if (error.code !== 'EEXIST') try { unlinkSync(temp); } catch {}
        throw error;
    }
}

const digest = (...values) => createHash('sha256').update(JSON.stringify(values)).digest('hex');

async function gateReply(tab, gate, input) {
    if (tab.reused && !await tab.onTask()) throw browserError('tab_mismatch', '登录页归属不明，保留现场');
    const url = new URL(gate.href);
    tab.gateHash = digest(url.href);
    await tab.call('Page.bringToFront').catch(() => {});
    const restricted = gate.gate === 'site_restricted';
    const code = url.searchParams.get('error_code');
    const missing = restricted && input ? !input.searchParams.get('xsec_token')?.trim() : undefined;
    const guidance = missing ? '小红书限制了本次访问；链接缺 xsec_token，请先用原清单完整带参链接重试，暂不能判断账号受限'
        : restricted ? '请暂停本平台，留页人工核查'
        : gate.gate === 'needs_login' ? '请完成登录，确认后带原标签页继续' : '请完成平台验证后带原标签页继续';
    return {
        status: gate.gate,
        browser_connected: true,
        page_accessible: false,
        platform_logged_in: gate.gate === 'needs_login' ? false : null,
        tab_id: tab.id,
        tab_kept_open: true,
        url: url.origin + url.pathname,
        ...(restricted && /^\d{1,10}$/.test(code) ? {error_code: code} : {}),
        missing_xsec_token: missing,
        detail: gate.detail,
        message: missing ? guidance : [gate.detail, guidance].filter(Boolean).join('。'),
    };
}

function pageInterruption(tab, gate, input) {
    if (gate.gate === 'not_found') return {status: gate.gate, page_accessible: false, message: '作品不存在、已删或暂不可见，单列后继续'};
    if (['needs_login', 'needs_verification', 'site_restricted'].includes(gate.gate)) return gateReply(tab, gate, input);
    return null;
}

async function verifyBrowser(tab, endpointInfo, output, customUrl) {
    const target = new URL(customUrl || defaultVerifyUrl);
    if (customUrl && (target.protocol !== 'https:' || target.username || target.password))
        throw new Error('校验链接仅支持正常 HTTPS 网页');
    const nav = await tab.call('Page.navigate', {url: target.href});
    if (nav.errorText) throw new Error('校验页未加载：' + nav.errorText);
    for (let attempt = 0; attempt < 10; attempt++) {
        await wait(350);
        const snap = await tab.evaluate(() => ({
            readyState: document.readyState,
            title: document.title || '',
            text: (document.body?.innerText || '').trim().slice(0, 120),
        }));
        const matched = customUrl ? Boolean(snap.title || snap.text) : (snap.title === 'hongshu-env-verify' && snap.text.includes('READY'));
        if (!matched || snap.readyState === 'loading') continue;
        const proof = {
            status: 'verified', channel: 'cdp-script', browser_connected: true,
            page_read_ok: true, file_write_ok: true, endpoint: endpointInfo.origin, browser: endpointInfo.browser,
            url_checked: customUrl || 'self-contained-html', page_title: snap.title, verified_at: new Date().toISOString(),
        };
        save(output, proof);
        const readback = readJsonFile(output);
        if (readback?.status !== proof.status || readback.page_title !== snap.title) throw new Error('校验文件写回核对失败');
        return proof;
    }
    throw new Error('浏览器未能读回校验页内容');
}

function cleanDouyinAuthor(value) {
    const name = String(value ?? '').trim().replace(/^@/, '').trim().split(/[\r\n\u2028\u2029]/, 1)[0].trim();
    const badge = name.indexOf('认证徽章');
    return badge > 0 ? name.slice(0, badge).trimEnd() : name;
}

async function collect(tab, address, platform, mode, output, limit, expectMin = 0, deadline = Date.now() + 480000, inputUrl = address.href, knownIds = new Set()) {
    const accessible = {browser_connected: true, page_accessible: true, platform_logged_in: null};
    if (mode === 'media') {
        const maxAttempts = 16;
        const id = workId(address, platform);
        const input = platform === 'xiaohongshu' ? address : null;
        let reason = 'player_pending', scriptError, playbackSeen;
        for (let attempt = 0; attempt < maxAttempts; attempt++) {
            let result;
            try {
                result = await tab.evaluate(playerEvidence, platform, address.hostname, id);
            } catch (error) {
                if (error.code !== 'page_script_error') throw error;
                reason = error.code;
                scriptError = error.message;
            }
            if (platform === 'douyin' && result?.author) result.author = cleanDouyinAuthor(result.author);
            const sameWork = result?.url && workId(new URL(result.url), platform) === id;
            const mediaReady = sameWork && (result.content_type === '图文' || (platform === 'xiaohongshu'
                ? (result.content_type !== '视频' || result.note_stream_count || attempt >= 5)
                : (result.douyinFast || attempt - (playbackSeen ??= attempt) >= 5 || attempt + 1 === maxAttempts)));
            const metadataReady = result?.title && result.author && (result.published || result.published_display)
                && result.like_count != null;
            if (mediaReady || attempt >= 5) {
                const blocked = pageInterruption(tab, await tab.evaluate(pageGate), input);
                if (blocked) return blocked;
            }
            if (mediaReady && (metadataReady || result.content_type === '图文' || attempt >= 9)) {
                delete result.douyinFast;
                save(output, result);
                return {status: 'ready', ...accessible, path: output};
            }
            if (result?.reason && reason !== 'page_script_error') reason = result.reason;
            await wait(500);
        }
        const gated = await tab.evaluate(pageGate);
        const blocked = pageInterruption(tab, gated, input);
        if (blocked) return blocked;
        if (gated.gate === 'blank_page') throw new Error('页面为空白页，未能加载目标作品');
        const failures = {
            page_script_error: scriptError,
            ambiguous_stream: '找到多条播放资源，无法确认归属当前作品',
            player_pending: '播放器尚未就绪或暂无同篇播放资源',
            page_pending: '图文正文或图序尚未加载',
        };
        throw browserError(reason, failures[reason]);
    }
    const home = {incremental: knownIds.size > 0, host: address.hostname, path: address.pathname.replace(/\/$/, '')};
    let batch;
    try {
        batch = JSON.parse(readFileSync(output, 'utf8'));
        if (batch.source?.url !== address.href || !Array.isArray(batch.records)) {
            throw new Error('批次不符，请换路径');
        }
    } catch (error) {
        if (error.code !== 'ENOENT') throw error;
        batch = {source: {url: address.href, column: '账号作品', observed_at: new Date().toISOString(), evidence: '主页作品卡片'}, records: []};
    }
    const {source} = batch;
    if (inputUrl !== address.href && shortHost.has(new URL(inputUrl).hostname)) source.input_url = inputUrl;
    const captured = new Map(batch.records.map(item => [item.id, item]));
    const previousIds = new Set(captured.keys());
    let nonPinnedSeen = 0, knownStreak = 0, hidden = false;
    let displayed, resumedInPlace, changes = 0;
    const seen = new Set(); // 新页只计本轮实见。
    const checkpoint = (reason, complete) => {
        if (platform === 'douyin' && source.account_name)
            source.account_name = cleanDouyinAuthor(source.account_name);
        const ids = resumedInPlace ? captured.keys()
            : limit || knownIds.size ? seen : new Set([...seen, ...previousIds]);
        const records = [...ids].slice(0, limit || undefined).map(id => captured.get(id));
        batch.records = records;
        batch.coverage = {displayed, complete: !!complete, observed: records.length, seen_this_run: seen.size, reason};
        if (knownIds.size) Object.assign(batch.coverage, {mode: 'incremental', known_list_count: knownIds.size,
            new_vs_known: records.filter(row => !knownIds.has(String(row.id).toLowerCase())).length});
        const cardLikesAbsent = complete != null && platform === 'douyin' && records.length > 0 && records.every(missingLikes);
        if (cardLikesAbsent) batch.notes = {...(typeof batch.notes === 'string' ? {general: batch.notes} : batch.notes),
            likes: '作品卡片未显示点赞' + (playCounts ? '，观察到播放量控件' : '')};
        save(output, batch);
        return cardLikesAbsent;
    };
    const delta = () => ({new_count: batch.records.filter(row => !previousIds.has(row.id)).length,
        resumed_in_place: !!resumedInPlace});
    const interrupt = async gate => {
        const reply = await pageInterruption(tab, gate);
        if (!reply) return null;
        if (seen.size) checkpoint(gate.gate);
        return {...reply, ...delta(), stop_reason: gate.gate, ...(seen.size || resumedInPlace ? {partial_count: batch.records.length, path: output} : {})};
    };
    let stableEnd = 0, stale = 0;
    let reached = false, reason = 'step_limit', scrollHeight = 0;
    let retriedServiceError = false, playCounts = false, pull = false, checks = 0, wakes = 0, idle = 0;
    let belowHistory = false;
    for (let step = 0; step < 1200 && Date.now() < deadline; step++) {
        const page = await tab.evaluate(accountStep, platform, {...home, first: resumedInPlace == null}, pull);
        if (page.hasCards) resumedInPlace ??= Boolean(tab.samePage && page.scrollTop > 0);
        hidden ||= page.hidden;
        playCounts ||= Boolean(page.playCounts);
        const previousCount = seen.size;
        for (const {pinned, ...item} of page.records || []) {
            if (knownIds.size && !pinned && !seen.has(item.id)) {
                nonPinnedSeen++;
                knownStreak = knownIds.has(item.id.toLowerCase()) ? knownStreak + 1 : 0;
            }
            seen.add(item.id);
            const {title, title_reviewed, title_generated, ...prior} = captured.get(item.id) || {};
            const reviewed = title_reviewed === true && !/^(未知|待补|.+于\d{8}发布的作品)?$/.test(String(title || '').trim());
            const current = {...prior, ...item};
            if (reviewed || !item.title) Object.assign(current, {title: title || '', title_reviewed, title_generated});
            const previous = prior.url && URL.parse(prior.url), next = new URL(item.url);
            if (!next.search && previous?.search && platformOf(previous) === platform
                && workId(previous, platform) === item.id && workId(next, platform) === item.id) current.url = prior.url;
            captured.set(item.id, current);
        }
        source.account_name ||= page.accountName;
        if (page.count) displayed = Number(page.count);
        const grew = page.scrollHeight > scrollHeight;
        scrollHeight = page.scrollHeight ?? scrollHeight;
        const progress = resumedInPlace ? captured.size : seen.size;
        const short = n => progress < n * 0.9 && n - progress >= 10;
        belowHistory = (!displayed || progress < displayed) && short(expectMin);
        const fresh = seen.size > previousCount;
        if (fresh) checks = wakes = 0;
        idle = fresh ? 0 : idle + 1;
        stale = fresh || grew || pull ? 0 : stale + 1;
        stableEnd = stale && page.end && page.hasCards ? stableEnd + 1 : 0;
        pull = false;
        if (limit && progress >= limit) reason = 'limit_reached';
        else if (nonPinnedSeen >= 30 && knownStreak >= 15) reason = 'incremental_caught_up';
        else if (stableEnd >= 3 && progress && (displayed ? progress >= displayed : !belowHistory && page.endText))
            reason = displayed ? 'count_reached' : 'explicit_end';
        reached = reason !== 'step_limit';
        if (reached) break;
        if (stale >= 4) {
            const gated = await tab.evaluate(pageGate);
            const blocked = await interrupt(gated);
            if (blocked) return blocked;
            if (gated.gate === 'service_error' && !progress && !retriedServiceError) {
                retriedServiceError = true;
                stale = 0;
                if (tab.reused && !await tab.onTask()) throw browserError('tab_mismatch', '清单页已切换，保留现场');
                await tab.call('Page.reload', {ignoreCache: true}).catch(() => {});
                await wait(1500);
                continue;
            }
        }
        if (page.records?.length && ++changes % 12 === 1) checkpoint();
        const long = Math.max(progress, displayed || 0, expectMin) > 300;
        if (long && stale === 4 && !page.end && page.hasCards && wakes < 2) {
            pull = true;
            wakes++;
            continue;
        }
        const bottom = stableEnd >= (checks ? 3 : displayed && progress < displayed ? 12 : 5);
        if (bottom && checks < 2 + Number(belowHistory)) {
            pull = true;
            checks++;
            await wait(page.loading ? 1500 : 350);
            continue;
        }
        if (bottom || idle >= 60 || (stale >= (long ? 16 : 12) && (!page.end || !page.hasCards))) {
            reason = bottom && !short(displayed) && !belowHistory ? 'bottom_stable' : 'stalled_before_bottom';
            break;
        }
        await wait(fresh ? 550 : 750);
    }
    const finalGate = await tab.evaluate(pageGate);
    const blocked = await interrupt(finalGate);
    if (blocked) return blocked;
    if (!seen.size && !(resumedInPlace && captured.size)) {
        if (finalGate.gate === 'service_error') throw new Error('页面提示' + finalGate.detail + '，请稍后重试或在专用浏览器刷新确认');
        if (finalGate.gate === 'blank_page') throw new Error('目标主页空白');
        throw new Error('作品栏未就绪或主页不符');
    }
    const cardLikesAbsent = checkpoint(reason, reached);
    const progress = delta();
    const keep = reason === 'step_limit';
    const observed = resumedInPlace ? `续采累计实收 ${captured.size}` : `本轮实收 ${seen.size}`;
    const count = observed + (displayed ? '/' + displayed : '') + ' 条';
    const obscured = hidden && reason === 'stalled_before_bottom';
    const message = reached ? '范围完成，核题导出。'
        : reason === 'bottom_stable' ? `已到底，${count}，未证实全量。直接导出，勿重跑或探查。`
        : keep ? count + (resumedInPlace && !progress.new_count ? '，续采无新增，停报。' : '，达上限，获准后原批 --tab 续采。')
        : `${count}，未证实到底${belowHistory ? '，明显少于历史 ' + expectMin + ' 条' : ''}，先交付已有结果。`;
    return {
        ...progress, ...(keep ? {tab_id: tab.id, tab_kept_open: true} : {}),
        card_likes_absent: cardLikesAbsent || undefined,
        status: reached ? 'complete' : 'partial', ...accessible,
        reason, coverage: batch.coverage, count: batch.records.length, account_name: source.account_name, path: output,
        page_hidden: obscured || undefined,
        message: (knownIds.size ? '增量，沿用历史。' : '') + message
            + (obscured ? '页面曾处于后台/被遮挡，请保持专用 Chrome 窗口可见后重试。' : ''),
    };
}

const missingLikes = row => row.likes_display == null || String(row.likes_display).trim() === '';

function likeBatch(path) {
    const batch = JSON.parse(readFileSync(path, 'utf8'));
    const home = new URL(batch?.source?.url || 'about:blank');
    const valid = url => platformOf(url) === 'douyin' && url.protocol === 'https:' && !url.port && !url.username && !url.password;
    if (!Array.isArray(batch?.records) || Object.hasOwn(batch, 'payload_sha256')
        || !valid(home) || !homePattern.douyin.test(home.pathname)
        || batch.records.some(row => {
            const url = new URL(row.url);
            return typeof row.id !== 'string' || !valid(url) || workId(url, 'douyin') !== row.id;
        })) throw new Error('补点赞只接受普通抖音主页过程批次及同篇作品链接');
    return {batch, home};
}

async function collectLikes(tab, path, deadline, {batch, home}) {
    const todo = batch.records.filter(missingLikes);
    const unread = [];
    let filled = 0, saved = 0;
    const checkpoint = () => {
        if (filled !== saved) { save(path, batch); saved = filled; }
    };
    const stats = () => ({path, filled, remaining: todo.length - filled, unread_ids: unread,
        unread_count: unread.length, not_attempted: todo.length - filled - unread.length});
    const hasTime = () => Date.now() + 20000 < deadline; // 留出两次浏览器调用和关页的时间。
    try {
        for (const row of todo) {
            if (!hasTime()) break;
            if (tab.reused && !await tab.onTask()) throw browserError('tab_mismatch', '补赞页已切换，保留现场');
            home.searchParams.set('modal_id', row.id);
            let read = '';
            try {
                const nav = await tab.call('Page.navigate', {url: home.href});
                for (let i = 0; !nav.errorText && i < 16 && hasTime(); i++) {
                    await wait(180);
                    read = await tab.evaluate((origin, path, id) => {
                        if (location.origin !== origin || location.pathname.replace(/\/$/, '') !== path
                            || new URLSearchParams(location.search).get('modal_id') !== id) return '';
                        const el = document.querySelector('[data-e2e="feed-active-video"][data-e2e-vid="' + id + '"] [data-e2e="video-player-digg"]');
                        if (!el?.getClientRects().length) return '';
                        return [el.innerText, el.getAttribute('aria-label')].map(s => (s || '').trim().replace(/^点赞\s*[：:]?\s*/, ''))
                            .find(s => /^(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?\s*[万亿kw]?\+?$/i.test(s)) || '';
                    }, home.origin, home.pathname.replace(/\/$/, ''), row.id);
                    if ((read || i >= 4) && hasTime()) {
                        const blocked = pageInterruption(tab, await tab.evaluate(pageGate));
                        if (blocked?.status === "not_found") { read = ""; break; }
                        if (blocked) { checkpoint(); return {...await blocked, ...stats()}; }
                    }
                    if (read && hasTime()) break;
                    read = '';
                }
            } catch (error) {
                if (error.message !== '浏览器动作超时') throw error;
                read = '';
            }
            if (!read) { unread.push(row.id); continue; }
            row.likes_display = read;
            row.evidence = {...row.evidence, likes: '主页作品弹层点赞'};
            if (++filled % 8 === 0) checkpoint();
        }
        return {status: filled === todo.length ? 'complete' : 'partial', ...stats()};
    } finally { checkpoint(); }
}

async function renderCoverSheets(tab, batchPath, outDir, ids, batchSize = 16) {
    const raw = JSON.parse(readFileSync(resolve(batchPath), 'utf8'));
    const records = Array.isArray(raw?.records) ? raw.records : (Array.isArray(raw?.payload?.records) ? raw.payload.records : []);
    const covers = new Map(records.map(r => [String(r.id), r.cover_url]));
    const valid = id => /^https:\/\//.test(covers.get(id));
    const selected = ids.filter(valid), missingIds = ids.filter(id => !valid(id));
    mkdirSync(resolve(outDir), {recursive: true});
    const sheets = [];
    const esc = s => String(s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
    for (let offset = 0; offset < selected.length; offset += batchSize) {
        const chunk = selected.slice(offset, offset + batchSize);
        const tilesHtml = chunk.map((id, i) =>
            `<div class="tile"><div class="hdr">#${offset + i + 1} · ${esc(id)}</div><div class="box"><img src="${esc(covers.get(id))}" referrerpolicy="no-referrer" /></div></div>`).join('');
        const html = `<!doctype html><html><head><meta charset="utf-8"><style>
            body{margin:0;padding:12px;background:#111;font:12px/1.3 -apple-system,BlinkMacSystemFont,sans-serif;color:#fff;}
            .grid{display:grid;grid-template-columns:repeat(4,280px);gap:10px;}
            .tile{background:#222;border:1px solid #444;border-radius:6px;overflow:hidden;display:flex;flex-direction:column;}
            .hdr{padding:5px 8px;background:#d92d20;color:#fff;font-weight:700;font-size:12px;word-break:break-all;}
            .box{position:relative;width:280px;height:360px;background:#1a1a1a;display:flex;align-items:center;justify-content:center;}
            .box img{max-width:100%;max-height:100%;object-fit:contain;display:block;}
            .err{color:#fca5a5;font-size:13px;padding:12px;text-align:center;}
        </style></head><body><div class="grid">${tilesHtml}</div></body></html>`;
        const {frameTree} = await tab.call('Page.getFrameTree');
        await tab.call('Page.setDocumentContent', {frameId: frameTree.frame.id, html});
        for (let t = 0; t < 23; t++) {
            if (await tab.evaluate(() => [...document.images].every(img => img.complete))) break;
            await wait(450);
        }
        const loaded = await tab.evaluate(() => [...document.images].map(img => {
            const ok = img.complete && img.naturalWidth > 0;
            if (!ok) img.replaceWith(Object.assign(document.createElement('div'), {className:'err', textContent:'封面加载失败'}));
            return ok;
        }));
        const shot = await tab.call('Page.captureScreenshot', {format: 'png', captureBeyondViewport: true});
        const sheetNum = String(sheets.length + 1).padStart(2, '0');
        const sheetPath = join(resolve(outDir), `covers-${sheetNum}.png`);
        writeFileSync(sheetPath, Buffer.from(shot.data, 'base64'));
        const items = chunk.map((id, i) => ({id, index: offset + i + 1, loaded: Boolean(loaded[i])}));
        sheets.push({path: sheetPath, items});
    }
    return {status: 'ready', sheets, missing_ids: missingIds};
}

function parseCli(argv) {
    const string = {type: 'string'};
    const {values, positionals: positional} = require('node:util').parseArgs({
        args: argv, allowPositionals: true,
        options: {tab: string, ids: string, 'batch-size': string, 'expect-min': string, 'since-list': string, 'strict-background': {type: 'boolean'}},
    });
    if (values.tab && !['list', 'likes', 'media'].includes(positional[0]))
        throw browserError('tab_mismatch', '仅清单、补赞或单篇采集可续用原任务页');
    if (values.tab === '' || values.ids === '') throw new Error('--tab 或 --ids 缺少 ID');
    const ids = (values.ids || '').split(/[\s,]+/).filter(Boolean);
    const batchSize = Number(values['batch-size'] ?? 16);
    if (!Number.isInteger(batchSize) || batchSize < 1 || batchSize > 24) throw new Error('--batch-size 须为 1–24 的整数');
    const min = values['expect-min'];
    if (min != null && (!/^\d+$/.test(min) || !Number.isSafeInteger(+min))) throw new Error('--expect-min 须为非负整数');
    const strictBackground = values['strict-background']
        || (process.env.HONGSHU_STRICT_BACKGROUND?.trim() || process.env.REACH_STRICT_BACKGROUND?.trim()) === '1';
    const sinceList = values['since-list'];
    if (sinceList === '' || ((min != null || sinceList) && positional[0] !== 'list')) throw new Error('请在 list 传清单参数');
    return {positional, sinceList, tabId: values.tab, ids, batchSize, strictBackground, expectMin: Number(min || 0)};
}

async function acquireBrowserLock(mode, scope = 'active-tab') {
    const uid = process.getuid?.() ?? 'user';
    const lockName = `hongshu-reach-chrome-${scope}-${uid}.lock`;
    const fallbackLockDir = join(homedir(), '.cache', 'hongshu-shared', 'state');
    const dirs = new Set(process.platform === 'win32'
        ? [tmpdir(), fallbackLockDir]
        : ['/tmp', tmpdir(), fallbackLockDir]);
    const deadline = Date.now() + 180000;
    const abandoned = (path, age = 15000) => Date.now() - (statSync(path, {throwIfNoEntry: false})?.mtimeMs ?? Date.now()) > age;
    const isAlive = (pid, path) => {
        if (!Number.isInteger(pid) || pid <= 0) return false;
        try { process.kill(pid, 0); return true; }
        catch (err) {
            return err.code === 'EPERM' ? !abandoned(path, 600000) : err.code !== 'ESRCH';
        }
    };
    for (const lockDir of dirs) {
        const lockPath = join(lockDir, lockName);
        const claim = lockPath + '.check';
        try { mkdirSync(lockDir, {recursive: true}); } catch { continue; }
        while (Date.now() < deadline) {
            try {
                writeFileSync(lockPath, JSON.stringify({pid: process.pid, mode, started_at: Date.now()}) + '\n', {flag: 'wx', mode: 0o600});
                const owned = action => {
                    if (readJsonFile(lockPath)?.pid !== process.pid) return;
                    try { action(lockPath); } catch {}
                };
                const heartbeat = setInterval(() => owned(file => utimesSync(file, new Date(), new Date())), 30000).unref();
                return () => {
                    clearInterval(heartbeat);
                    owned(unlinkSync);
                };
            } catch (err) {
                if (err?.code !== 'EEXIST') break;
                // 串行复核持有者，防止并发清退误删新锁。
                try {
                    writeFileSync(claim, '', {flag: 'wx', mode: 0o600});
                    try {
                        const holder = readJsonFile(lockPath);
                        if (holder ? !isAlive(holder.pid, lockPath) : abandoned(lockPath)) {
                            unlinkSync(lockPath);
                            continue;
                        }
                    } finally { unlinkSync(claim); }
                } catch (e) {
                    if (e.code === 'ENOENT') continue;
                    if (e.code === 'EEXIST' && abandoned(claim))
                        try { unlinkSync(claim); } catch {}
                }
                await wait(400);
            }
        }
        if (Date.now() >= deadline) throw new Error('等待浏览器采集任务超时，请稍后重试');
    }
    throw browserError('needs_permission', '无法建立浏览器采集锁，请检查临时目录权限');
}

async function visitTab(info, tabId, url, background, strictBackground, settle, visit, mode, output, likeTask) {
    const ticket = id => join(tmpdir(), 'hongshu-work', 'hongshu-content-collect', digest(info.wsUrl, id) + '.json');
    const key = u => u.origin + u.pathname.replace(/\/$/, '');
    const task = digest(mode, output, url && key(url), likeTask?.batch.records.map(row => row.id));
    const held = tabId && readJsonFile(ticket(tabId));
    if (tabId && (!url || held?.task !== task))
        throw browserError('tab_mismatch', '原页与任务不符或留页凭证失效，未操作该页');
    const tab = await chromeTab(info.origin, tabId, info.wsUrl, background, strictBackground);
    const target = u => u && !u.username && !u.password && key(u) === key(url)
        && (!u.searchParams.has('modal_id') || (mode === 'likes' && u.searchParams.getAll('modal_id').length === 1
            && likeTask.batch.records.some(row => row.id === u.searchParams.get('modal_id'))));
    const locationKind = async gate => {
        const current = URL.parse(await tab.evaluate(() => location.href).catch(() => null));
        if (target(current)) return 'target';
        if (!current || current.username || current.password || current.origin !== url.origin || gate !== digest(current.href)
            || !/^\/(login|signin|passport|verify|captcha|secsdk|website-login\/login)(\/|$)/i.test(current.pathname)) return false;
        const back = [...current.searchParams].filter(([k]) => /^(redirect(?:_?(?:path|url|uri))?|return_?url)$/i.test(k));
        return back.length === 1 && /^(?:\/|https:\/\/)/i.test(back[0][1])
            && target(URL.parse(back[0][1], current.origin)) && 'gate';
    };
    let outcome;
    try {
        if (tab.reused) {
            tab.onTask = () => locationKind(held.gate);
            const kind = await tab.onTask();
            if (!kind) throw browserError('tab_mismatch', '原页与任务不符，未操作该页');
            tab.samePage = kind === 'target';
        }
        await tab.guard();
        if (tab.reused && !await tab.onTask()) throw browserError('tab_mismatch', '任务页已切换，保留现场');
        if (url && mode !== 'likes' && !tab.samePage) {
            const result = await tab.call('Page.navigate', {url: url.href});
            if (result.errorText) throw new Error('指定网页未能在桌面打开：' + result.errorText);
            await wait(settle);
        }
        outcome = await visit(tab);
        if (outcome?.tab_kept_open) {
            save(ticket(tab.id), {task, gate: ['needs_login', 'needs_verification'].includes(outcome.status) && tab.gateHash});
        }
        return outcome;
    } finally {
        if (outcome?.tab_kept_open || (tab.reused && (!outcome || !await locationKind().catch(() => false)))) tab.disconnect();
        else {
            await tab.close();
            if (tab.reused) try { unlinkSync(ticket(tab.id)); } catch {}
        }
    }
}

function failure(error, fallback = 'failed') {
    process.exitCode = 1;
    const status = /^[a-z][a-z0-9_]{0,48}$/.test(error?.code || '') ? error.code : fallback;
    const message = String(error?.message || '浏览器采集失败')
        .replace(/(?:https?|wss?):\/\/\S+|(?<=["'])(?:[a-z]:)?[/\\][^"'\r\n]+|(?<![\p{L}\p{N}_/\\])(?:[a-z]:)?[/\\]\S+/giu, '[已隐藏]')
        .replace(/(?:cookie|authorization|token|secret|signature|password|api[_ -]?key)["']?\s*[:=：]\s*\S.*|\bBearer\s+\S+/gi, '[敏感信息已隐藏]')
        .replace(/\s+/g, ' ').slice(0, 300);
    return {status, message};
}

async function main() {
    if (typeof WebSocket !== 'function') throw new Error('直连桌面 Chrome 需要支持 WebSocket 的 Node.js 22+');
    const {positional, sinceList, tabId, ids, batchSize, strictBackground, expectMin} = parseCli(process.argv.slice(2));
    const [mode, arg1, arg2, arg3] = positional;
    if (mode === 'probe') {
        const attempts = arg1 === 'wait' ? 10 : 1;
        for (let i = 0; i < attempts; i++) {
            if (attempts > 1) await wait(800);
            try {
                const {origin, browser} = await chromeEndpoint();
                return {status: 'connected', browser_connected: true, endpoint: origin, browser};
            } catch (error) {
                if (error.code === 'needs_launch' && i + 1 < attempts) continue;
                return {...failure(error, 'needs_launch'), browser_connected: false};
            }
        }
    }
    if (mode === 'verify') {
        if (!arg1) throw new Error('用法：browser_collect.js verify <校验凭证.json> [HTTPS校验页]');
        const info = await chromeEndpoint();
        return visitTab(info, '', null, true, strictBackground, 0, tab => verifyBrowser(tab, info, resolve(arg1), arg2 || ''));
    }
    const covers = mode === 'covers', likes = mode === 'likes';
    if (likes) {
        if (!arg1 || arg2 || ids.length) throw new Error('用法：browser_collect.js likes <过程批次.json> [--tab <tabId>]');
        const {batch} = likeBatch(resolve(arg1));
        if (!batch.records.some(missingLikes)) {
            return {status: 'complete', path: resolve(arg1), filled: 0, remaining: 0, unread_count: 0, unread_ids: [], not_attempted: 0};
        }
    } else if (covers) {
        if (!arg1 || !arg2 || !ids.length) throw new Error('用法：covers <批次JSON> <输出目录> --ids <id1,id2,...> [--batch-size 16]');
    } else if (!['list', 'media'].includes(mode) || !arg1 || !arg2 || (arg3 && (mode !== 'list' || !/^[1-9]\d*$/.test(arg3)))) {
        throw new Error('用法：probe | verify <凭证.json> [URL] | list|media <网页链接> <输出 JSON> [条数] [--tab <tabId>] | covers | likes');
    }
    const notReady = requireMachineReady();
    if (notReady) {
        process.exitCode = 2;
        return notReady;
    }
    const media = mode === 'media';
    const target = covers || likes ? null : await webPage(arg1, mode);
    const knownIds = sinceList ? await listHistory(sinceList, target) : undefined;
    const info = await chromeEndpoint();
    const background = !likes && (media || strictBackground);
    const releaseLock = await acquireBrowserLock(mode, media ? 'media-' + target.platform : 'active-tab');
    try {
        const deadline = Date.now() + 480000;
        const output = likes ? resolve(arg1) : covers ? null : resolve(arg2);
        const likeTask = likes ? likeBatch(output) : null;
        return await visitTab(info, tabId, likeTask?.home || target?.url, background, strictBackground || media, 650, tab => {
            if (likes) return collectLikes(tab, output, deadline, likeTask);
            if (covers) return renderCoverSheets(tab, arg1, arg2, ids, batchSize);
            return collect(tab, target.url, target.platform, mode, output, Number(arg3) || null, expectMin, deadline, arg1, knownIds);
        }, mode, output, likeTask);
    } finally { releaseLock(); }
}

main().catch(failure).then(result => console.log(JSON.stringify(result)));
