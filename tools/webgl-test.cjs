const {chromium} = require('playwright-core');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const base = process.argv[2] || 'http://127.0.0.1:8757/';
const output = process.argv[3];
if (!output) {
    console.error('Usage: node tools/webgl-test.cjs URL OUTPUT_DIR');
    process.exit(2);
}
fs.mkdirSync(output, {recursive:true});
const paths = {
    continuousTurn: [[7,63,20,-38,0,70], 'ArrowRight', 4000],
    nearWall: [[11.5,61.65,13.055,-10,0,70], 'ArrowRight', 3400],
    passThrough: [[11.5,61.65,22,0,0,70], 'w', 3750],
    interior: [[11.5,61.65,7,335,-12,70], 'ArrowRight', 4100],
};
const requests = [];
const failures = [];
const shortcuts = [];
function stats(frames) {
    const intervals = frames.slice(1).map((frame, i) => frame - frames[i]);
    const sorted = [...intervals].sort((a,b) => a-b);
    const percent = p => Number(sorted[Math.ceil(sorted.length * p) - 1].toFixed(2));
    const total = frames.at(-1) - frames[0];
    let belowTime = 0, longest = 0, segment = 0;
    for (const duration of intervals) {
        segment = duration > 1000 / 30 + 0.05 ? segment + duration : 0;
        if (segment) belowTime += duration;
        longest = Math.max(longest, segment);
    }
    return {
        frames: frames.length, fps: Number((1000*intervals.length/total).toFixed(2)),
        p50ms: percent(.5), p95ms: percent(.95),
        below30ms: Number(belowTime.toFixed(2)), longestBelow30ms: Number(longest.toFixed(2)),
    };
}

(async () => {
    const metadataResponse = await fetch(new URL('/meta', base));
    assert(metadataResponse.ok);
    const metadata = await metadataResponse.json();
    const browser = await chromium.launch({channel:'chrome',headless:false,
        args:['--window-size=1440,900','--window-position=15,30']});
    try {
        const cdp = await browser.newBrowserCDPSession();
        const system = await cdp.send('SystemInfo.getInfo');
        const context = await browser.newContext({viewport:{width:1280,height:760},deviceScaleFactor:2});
        const page = await context.newPage();
        page.on('pageerror', error => failures.push(error.message));
        page.on('request', request => requests.push([request.method(), new URL(request.url()).pathname]));
        const reports = {};
        const url = pose => base + '?metrics=1#pose=' + pose.join(',');
        async function load(pose) {
            await page.goto('about:blank');
            await page.goto(url(pose), {waitUntil:'networkidle'});
            await page.bringToFront();
            await page.waitForFunction(() => window.observerMetrics?.().frames.length);
            assert.equal(await page.evaluate(() => document.visibilityState), 'visible');
            return page.locator('output').textContent();
        }
        for (const [name,[pose,key,duration]] of Object.entries(paths)) {
            const beforeText = await load(pose);
            const before = await page.evaluate(() => observerMetrics());
            const requestOffset = requests.length;
            await page.keyboard.down(key);
            await page.waitForTimeout(duration);
            await page.keyboard.up(key);
            await page.waitForTimeout(100);
            const result = await page.evaluate(() => observerMetrics());
            const afterText = await page.locator('output').textContent();
            const frames = result.frames.slice(before.frames.length);
            assert(frames.length > 30, name);
            assert.notEqual(beforeText, afterText, name);
            assert.deepEqual(requests.slice(requestOffset).filter(route => route !== '/history'), [], name);
            assert.equal(result.visible, 'visible');
            reports[name] = {...stats(frames), width:result.width,height:result.height,
                renderer:result.renderer, vendor:result.vendor, startPose:before.pose,
                endPose:result.pose, beforeHud:beforeText, afterHud:afterText};
            if (name === 'passThrough') assert(result.pose[2] < 10 && result.pose[2] > 2, result.pose);
        }
        for (const [name,pose] of Object.entries({
            outside:[11.5,61.65,22,-2,0,70], crossing:[11.5,61.65,12.85,0,0,70],
            inside:[11.5,61.65,7,335,-12,70],
        })) {
            await load(pose);
            await page.screenshot({path:path.join(output,name+'.png')});
        }
        for (const key of ['2','3','4','5','1']) {
            await page.keyboard.press(key);
            await page.waitForTimeout(70);
            const state = await page.evaluate(() => observerMetrics());
            const hud = await page.locator('output').textContent();
            shortcuts.push({key, pose:state.pose, hud});
            if (key==='4' || key==='5') await page.screenshot({path:path.join(output,'view-'+key+'.png')});
        }
        assert.deepEqual(shortcuts.map(s => s.pose[0]), [7,7.5,14.5,-0.5,36]);
        assert.deepEqual(failures, []);
        const info = {
            scene_sha256:metadata.scene_sha256, triangles:metadata.triangles,
            browser:browser.version(), display:'headed visible foreground Chrome, fresh Playwright profile',
            gpuDevices:system.gpu.devices, gpuWebGL2:system.gpu.featureStatus.webgl2 || system.gpu.featureStatus.webgl,
            gpuInfo:system.gpu.auxAttributes.glRenderer, browserRequests:requests, shortcuts, reports,
        };
        fs.writeFileSync(path.join(output,'webgl-evidence.json'), JSON.stringify(info,null,2)+'\n');
        console.log(JSON.stringify({renderer:info.gpuInfo,status:info.gpuWebGL2,reports},null,2));
    } finally {
        await browser.close();
    }
})().catch(error => { console.error(error); process.exitCode = 1; });
