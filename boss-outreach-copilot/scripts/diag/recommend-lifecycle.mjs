// boss-cli-fork 0.7.2 needs the pipe-release hook below. Version 0.8.13
// already releases and unrefs the pipes itself, so its reviewed module is
// loaded without the compatibility patch.
import fs from 'node:fs';
import { createHash } from 'node:crypto';
import { registerHooks } from 'node:module';
import { fileURLToPath, pathToFileURL } from 'node:url';
import path from 'node:path';

const audited = new Map([
    ['e59d8b0ae4c5d8ced51b21ce15401f892d560158e78b73dbdfce59b9c045c420', closeChromePipes],
    ['15592c5c5ecbd5d4a8fe61ee15a6788623019d94f6c66dff6081429f4e8c1709', source => source],
]);
const anchor = 'export function clearSpawnedChromeProcessRef() {\n    spawnedChromeChild = null;\n}';

export function closeChromePipes(source) {
    if (source.split(anchor).length !== 2) throw new Error('无法核对 Chrome 管道交还入口');
    return source.replace(anchor, `export function clearSpawnedChromeProcessRef() {
    const child = spawnedChromeChild;
    spawnedChromeChild = null;
    if (child) {
        child.stdout?.destroy();
        child.stderr?.destroy();
        child.unref();
    }
}`);
}

export function managesBrowserHandoff(command, entry) {
    return ['recommend', 'list'].includes(command) && Boolean(entry) &&
        /[\\/]boss-cli-fork[\\/]dist[\\/]cli[\\/]index\.js$/.test(entry);
}

export function reviewedBrowserSource(raw) {
    const review = audited.get(createHash('sha256').update(raw).digest('hex'));
    return review ? review(raw.toString('utf8').replace(/\r\n/g, '\n')) : null;
}

const entry = process.argv[1];
if (managesBrowserHandoff(process.argv[2], entry)) {
    const vendor = pathToFileURL(path.resolve(path.dirname(entry), '../browser/cdp_browser.js')).href;
    const raw = fs.readFileSync(fileURLToPath(vendor));
    const patched = reviewedBrowserSource(raw);
    if (patched === null) {
        throw new Error('推荐或列表命令的浏览器版本未审查，已停止启动');
    }
    registerHooks({
        load(url, context, next) {
            return url === vendor
                ? { format: 'module', source: patched, shortCircuit: true }
                : next(url, context);
        },
    });
}
