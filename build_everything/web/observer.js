const canvas = document.querySelector('canvas');
const hud = document.querySelector('output');
const status = document.querySelector('.status');
const hudText = hud.firstChild;
const radians = Math.PI / 180;
const query = new URLSearchParams(location.search);
const diagnostics = query.has('metrics');
const filtered = !diagnostics || query.get('filter') !== 'nearest';
const frameLog = [];
const gl = canvas.getContext('webgl2', { alpha: true, antialias: true, powerPreference: 'high-performance' });

const vertexSource = `#version 300 es
layout(location=0) in vec3 position;
layout(location=1) in vec3 normal;
layout(location=2) in vec2 uv;
layout(location=3) in vec3 tint;
layout(location=4) in vec2 tile;
uniform vec3 eye, rightAxis, upAxis, forwardAxis;
uniform vec2 projection;
out vec2 texCoord;
out vec3 vertexTint;
out vec3 surfaceNormal;
flat out vec2 textureTile;
void main() {
    vec3 delta = position - eye;
    float z = dot(delta, forwardAxis);
    gl_Position = vec4(projection.x * dot(delta, rightAxis),
                       projection.y * dot(delta, upAxis),
                       z - 0.1, z);
    texCoord = uv;
    vertexTint = tint;
    surfaceNormal = normal;
    textureTile = tile;
}
`;

const fragmentSource = `#version 300 es
precision highp float;
uniform highp sampler2DArray atlas;
uniform bool alphaPass, coverage;
in vec2 texCoord;
in vec3 vertexTint;
in vec3 surfaceNormal;
flat in vec2 textureTile;
out vec4 color;
void main() {
    if ((textureTile.y == 1.0) != alphaPass) discard;
    vec4 texel = texture(atlas, vec3(texCoord, textureTile.x));
    if (texel.a < (coverage || alphaPass ? 0.02 : 0.50)) discard;
    const vec3 sun = vec3(-0.355, 0.743, 0.567);
    float sunlit = 0.56 * max(dot(surfaceNormal, sun), 0.0);
    float sky = 0.64 + 0.15 * surfaceNormal.y + 0.035 * surfaceNormal.z;
    vec3 light = sky * vec3(0.96, 1.01, 1.11) + sunlit * vec3(1.12, 1.015, 0.86);
    color = vec4((texel.rgb / texel.a) * light * pow(max(vertexTint, vec3(0.0)), vec3(0.68)), texel.a);
}
`;

function shader(type, source) {
    const result = gl.createShader(type);
    gl.shaderSource(result, source);
    gl.compileShader(result);
    if (!gl.getShaderParameter(result, gl.COMPILE_STATUS)) {
        throw new Error(gl.getShaderInfoLog(result));
    }
    return result;
}

function atlasTiles(data, indices, rgba, width, height) {
    // The verified vanilla atlas stores 16×16 tiles with a one-pixel gutter.
    // Each GPU layer has its own mip levels and clamped edges.
    const tileSize = 16, pitch = 18, columns = Math.floor(width / pitch);
    const layers = new Map();
    const model = new Float32Array(data);
    const tiles = new Float32Array(data.length / 11 * 2);
    const pixels = [];
    let translucent = false;
    for (let i = 0; i < model.length; i += 11) {
        const x = Math.round(model[i + 6] * width);
        const y = Math.round(model[i + 7] * height);
        const tx = Math.floor(x / pitch), ty = Math.floor(y / pitch);
        const u = x - tx * pitch - 1, v = y - ty * pitch - 1;
        if (u < 0 || u > tileSize || v < 0 || v > tileSize
            || tx * pitch + tileSize >= width || ty * pitch + tileSize >= height) {
            throw new Error('场景纹理坐标超出可采样图块');
        }
        const id = ty * columns + tx;
        if (!layers.has(id)) {
            const layer = new Uint8Array(tileSize * tileSize * 4);
            let transparent = false;
            for (let row = 0; row < tileSize; row++) {
                const source = ((ty * pitch + 1 + row) * width + tx * pitch + 1) * 4;
                for (let col = 0; col < tileSize * 4; col += 4) {
                    const alpha = rgba[source + col + 3];
                    const offset = row * tileSize * 4 + col;
                    for (let c = 0; c < 3; c++) {
                        layer[offset + c] = Math.round(rgba[source + col + c] * alpha / 255);
                    }
                    layer[offset + 3] = alpha;
                    transparent ||= alpha >= 24 && alpha < 254;
                }
            }
            translucent ||= transparent;
            layers.set(id, [pixels.length, Number(transparent)]);
            pixels.push(layer);
        }
        model[i + 6] = u / tileSize;
        model[i + 7] = v / tileSize;
        tiles.set(layers.get(id), i / 11 * 2);
    }
    for (let i = 0; i < indices.length; i += 3) {
        const layer = tiles[2 * indices[i]];
        if (!Number.isFinite(layer) || layer !== tiles[2 * indices[i + 1]]
            || layer !== tiles[2 * indices[i + 2]]) {
            throw new Error('场景三角形跨越多个纹理图块');
        }
    }
    const uploadPixels = new Uint8Array(Math.max(1, pixels.length) * tileSize * tileSize * 4);
    pixels.forEach((layer, i) => uploadPixels.set(layer, i * layer.length));
    return { model, tiles, translucent, pixels: uploadPixels, tileSize };
}

function upload(payload) {
    const [vertices, triangles, atlasWidth, atlasHeight] = new Uint32Array(payload, 0, 6);
    const vertexSize = vertices * 44;
    const indexSize = triangles * 12;
    if (payload.byteLength !== 24 + vertexSize + indexSize + atlasWidth * atlasHeight * 4) {
        throw new Error('场景网格长度错误');
    }
    const vertexData = new Float32Array(payload, 24, vertexSize / 4);
    const indices = new Uint32Array(payload, 24 + vertexSize, indexSize / 4);
    const rgba = new Uint8Array(payload, 24 + vertexSize + indexSize);
    const { model, tiles, translucent, pixels, tileSize } =
        atlasTiles(vertexData, indices, rgba, atlasWidth, atlasHeight);
    const layerCount = pixels.length / (tileSize * tileSize * 4);
    if (layerCount > gl.getParameter(gl.MAX_ARRAY_TEXTURE_LAYERS)) {
        throw new Error('场景纹理数量超出当前 GPU 限制');
    }
    const program = gl.createProgram();
    const vertexShader = shader(gl.VERTEX_SHADER, vertexSource);
    const fragmentShader = shader(gl.FRAGMENT_SHADER, fragmentSource);
    gl.attachShader(program, vertexShader);
    gl.attachShader(program, fragmentShader);
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(program));
    gl.deleteShader(vertexShader);
    gl.deleteShader(fragmentShader);
    gl.useProgram(program);
    const vao = gl.createVertexArray();
    gl.bindVertexArray(vao);
    const vertexBuffer = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, vertexBuffer);
    gl.bufferData(gl.ARRAY_BUFFER, model, gl.STATIC_DRAW);
    for (const [location, count, offset] of [[0, 3, 0], [1, 3, 12], [2, 2, 24], [3, 3, 32]]) {
        gl.enableVertexAttribArray(location);
        gl.vertexAttribPointer(location, count, gl.FLOAT, false, 44, offset);
    }
    const tileBuffer = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, tileBuffer);
    gl.bufferData(gl.ARRAY_BUFFER, tiles, gl.STATIC_DRAW);
    gl.enableVertexAttribArray(4);
    gl.vertexAttribPointer(4, 2, gl.FLOAT, false, 8, 0);
    const indexBuffer = gl.createBuffer();
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, indexBuffer);
    gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, indices, gl.STATIC_DRAW);
    const atlas = gl.createTexture();
    const target = gl.TEXTURE_2D_ARRAY;
    gl.bindTexture(target, atlas);
    gl.texParameteri(target, gl.TEXTURE_MIN_FILTER, filtered ? gl.LINEAR_MIPMAP_LINEAR : gl.NEAREST);
    gl.texParameteri(target, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
    gl.texParameteri(target, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(target, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    gl.texImage3D(target, 0, gl.RGBA8, tileSize, tileSize, layerCount,
                  0, gl.RGBA, gl.UNSIGNED_BYTE, pixels);
    if (filtered) gl.generateMipmap(target);
    const coverage = filtered && gl.getParameter(gl.SAMPLES) > 0;
    gl.enable(gl.DEPTH_TEST);
    gl.blendFuncSeparate(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA, gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    if (gl.getError() !== gl.NO_ERROR) throw new Error('浏览器无法上传场景网格');
    const uniform = Object.fromEntries(
        ['eye', 'rightAxis', 'upAxis', 'forwardAxis', 'projection', 'alphaPass', 'coverage']
            .map(key => [key, gl.getUniformLocation(program, key)])
    );
    function draw(pose) {
        gl.useProgram(program);
        gl.bindVertexArray(vao);
        gl.bindTexture(target, atlas);
        gl.uniform1i(uniform.coverage, coverage);
        const [x, y, z, yaw, pitch, fov] = pose;
        const width = canvas.clientWidth;
        const height = canvas.clientHeight;
        const ratio = Math.min(devicePixelRatio, 2, Math.sqrt(2073600 / (width * height)));
        const pixelsX = Math.max(1, Math.round(width * ratio));
        const pixelsY = Math.max(1, Math.round(height * ratio));
        if (canvas.width !== pixelsX || canvas.height !== pixelsY) {
            canvas.width = pixelsX;
            canvas.height = pixelsY;
            gl.viewport(0, 0, pixelsX, pixelsY);
        }
        const sy = Math.sin(yaw * radians), cy = Math.cos(yaw * radians);
        const sp = Math.sin(pitch * radians), cp = Math.cos(pitch * radians);
        const scale = 1 / Math.tan(fov * radians / 2);
        gl.uniform3f(uniform.eye, x, y, z);
        gl.uniform3f(uniform.rightAxis, cy, 0, sy);
        gl.uniform3f(uniform.upAxis, -sy * sp, cp, cy * sp);
        gl.uniform3f(uniform.forwardAxis, sy * cp, sp, -cy * cp);
        gl.uniform2f(uniform.projection, scale * pixelsY / pixelsX, scale);
        gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
        gl.uniform1i(uniform.alphaPass, 0);
        if (coverage) gl.enable(gl.SAMPLE_ALPHA_TO_COVERAGE);
        gl.drawElements(gl.TRIANGLES, triangles * 3, gl.UNSIGNED_INT, 0);
        if (coverage) gl.disable(gl.SAMPLE_ALPHA_TO_COVERAGE);
        if (translucent) {
            gl.depthMask(false);
            gl.enable(gl.BLEND);
            gl.uniform1i(uniform.alphaPass, 1);
            gl.drawElements(gl.TRIANGLES, triangles * 3, gl.UNSIGNED_INT, 0);
            gl.disable(gl.BLEND);
            gl.depthMask(true);
        }
    }
    function dispose() {
        gl.deleteProgram(program);
        gl.deleteVertexArray(vao);
        gl.deleteTexture(atlas);
        for (const buffer of [vertexBuffer, tileBuffer, indexBuffer]) gl.deleteBuffer(buffer);
    }
    return { draw, dispose };
}

const keys = new Set();
const movementKeys = new Set(['KeyW','KeyA','KeyS','KeyD','KeyE','KeyQ',
    'ArrowUp','ArrowDown','ArrowLeft','ArrowRight','ShiftLeft','ShiftRight']);
const signed = (positive, negative) => Number(keys.has(positive)) - Number(keys.has(negative));
const wrap = angle => (angle % 360 + 360) % 360;
const clampPitch = angle => Math.min(90, Math.max(-90, angle));

function bookmark(fallback) {
    const values = new URLSearchParams(location.hash.slice(1)).get('pose')?.split(',').map(Number);
    if (values?.length !== 6 || values.some(v => !Number.isFinite(v) || Math.abs(v) > 30000000)
        || Math.abs(values[4]) > 90 || values[5] < 15 || values[5] > 130) return fallback;
    values[3] = wrap(values[3]);
    return values;
}

async function get(path, method, signal) {
    const response = await fetch(path, { cache:'no-store', signal });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return response[method]();
}

function highlight(rows) {
    const groups = [[], [], []];
    for (const [x,y,z,old,value] of rows) {
        const kind = old === 'minecraft:air' ? 0 : value === 'minecraft:air' ? 1 : 2;
        if (![x,y,z].every(Number.isInteger)) throw new Error('差异坐标不合法');
        groups[kind].push([x,y,z]);
    }
    const entries = [], largeOutlines = [];
    for (const [kind, positions] of groups.entries()) {
        if (positions.length <= 3000) {
            for (const [x,y,z] of positions) entries.push(x+.5,y+.5,z+.5,kind);
            continue;
        }
        const key = point => point.join(',');
        const filled = new Set(positions.map(key));
        const seen = new Set();
        const edges = [];
        for (const point of positions) for (let axis=0;axis<3;axis++) {
            const a=(axis+1)%3, b=(axis+2)%3;
            for (let u=0;u<2;u++) for (let v=0;v<2;v++) {
                const edge=[...point];
                edge[a]+=u; edge[b]+=v;
                const id=axis+':'+key(edge);
                if (seen.has(id)) continue;
                seen.add(id);
                const adjacent=[];
                for (let j=-1;j<=0;j++) for (let k=-1;k<=0;k++) {
                    const block=[...edge];
                    block[a]+=j; block[b]+=k;
                    adjacent.push(Number(filled.has(key(block))));
                }
                const count=adjacent.reduce((sum,value)=>sum+value,0);
                const diagonal=count===2 && Boolean(adjacent[0]*adjacent[3]+adjacent[1]*adjacent[2]);
                if (count!==1 && count!==3 && !diagonal) continue;
                const end=[...edge];
                end[axis]++;
                edges.push(...edge,...end);
            }
        }
        largeOutlines.push({kind,edges});
    }
    const program = gl.createProgram();
    const vert = shader(gl.VERTEX_SHADER,`#version 300 es
    layout(location=0) in vec3 offset;
    layout(location=1) in vec4 block;
    uniform vec3 eye, rightAxis, upAxis, forwardAxis;
    uniform vec2 projection;
    flat out float kind;
    void main() {
        vec3 delta = block.xyz + offset - eye;
        float z = dot(delta, forwardAxis);
        gl_Position = vec4(projection.x*dot(delta,rightAxis),projection.y*dot(delta,upAxis),z-0.1,z);
        kind = block.w;
    }`);
    const frag = shader(gl.FRAGMENT_SHADER,`#version 300 es
    precision highp float;
    flat in float kind;
    out vec4 color;
    void main() {
        vec3 rgb = kind < .5 ? vec3(.28,1.,.42) : kind < 1.5 ? vec3(1.,.30,.34) : vec3(1.,.80,.22);
        color = vec4(rgb,1.);
    }`);
    gl.attachShader(program,vert);
    gl.attachShader(program,frag);
    gl.linkProgram(program);
    gl.deleteShader(vert);
    gl.deleteShader(frag);
    if (!gl.getProgramParameter(program,gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(program));
    const vao = gl.createVertexArray();
    gl.bindVertexArray(vao);
    const corners = Array.from({length:8},(_,i)=>[0,1,2].map(axis=>(i & (1<<axis)) ? .485 : -.485));
    const lines = corners.flatMap((corner,i)=>[1,2,4].flatMap(bit=>i & bit ? [] : [...corner,...corners[i|bit]]));
    const boxBuffer = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER,boxBuffer);
    gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(lines),gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0,3,gl.FLOAT,false,0,0);
    const positions = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER,positions);
    gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(entries),gl.STATIC_DRAW);
    gl.enableVertexAttribArray(1);
    gl.vertexAttribPointer(1,4,gl.FLOAT,false,0,0);
    gl.vertexAttribDivisor(1,1);
    const shells = largeOutlines.map(({kind,edges}) => {
        const vao = gl.createVertexArray(), buffer = gl.createBuffer();
        gl.bindVertexArray(vao);
        gl.bindBuffer(gl.ARRAY_BUFFER,buffer);
        gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(edges),gl.STATIC_DRAW);
        gl.enableVertexAttribArray(0);
        gl.vertexAttribPointer(0,3,gl.FLOAT,false,0,0);
        return {vao,buffer,kind,length:edges.length/3};
    });
    const u = Object.fromEntries(['eye','rightAxis','upAxis','forwardAxis','projection']
        .map(key=>[key,gl.getUniformLocation(program,key)]));
    function draw(pose) {
        const [x,y,z,yaw,pitch,fov] = pose;
        const sy=Math.sin(yaw*radians),cy=Math.cos(yaw*radians);
        const sp=Math.sin(pitch*radians),cp=Math.cos(pitch*radians);
        const scale=1/Math.tan(fov*radians/2);
        gl.useProgram(program);
        gl.bindVertexArray(vao);
        gl.uniform3f(u.eye,x,y,z);
        gl.uniform3f(u.rightAxis,cy,0,sy);
        gl.uniform3f(u.upAxis,-sy*sp,cp,cy*sp);
        gl.uniform3f(u.forwardAxis,sy*cp,sp,-cy*cp);
        gl.uniform2f(u.projection,scale*canvas.height/canvas.width,scale);
        gl.disable(gl.DEPTH_TEST);
        for (const shell of shells) {
            gl.bindVertexArray(shell.vao);
            gl.vertexAttrib4f(1,0,0,0,shell.kind);
            gl.drawArrays(gl.LINES,0,shell.length);
        }
        gl.bindVertexArray(vao);
        gl.drawArraysInstanced(gl.LINES,0,lines.length/3,entries.length/4);
        gl.enable(gl.DEPTH_TEST);
    }
    function dispose() {
        gl.deleteProgram(program);
        gl.deleteVertexArray(vao);
        gl.deleteBuffer(boxBuffer);
        gl.deleteBuffer(positions);
        for (const shell of shells) {
            gl.deleteVertexArray(shell.vao);
            gl.deleteBuffer(shell.buffer);
        }
    }
    return {draw,dispose,count:entries.length/4+shells.reduce((sum,shell)=>sum+shell.length/2,0)};
}

function differences(invalidate) {
    const hud = document.querySelector('.diff');
    const [label,add,remove,change] = hud.querySelectorAll('span');
    let current, index, layer, request, on = false;
    function refresh() {
        request?.abort();
        layer?.dispose();
        layer = null;
        hud.hidden = !on;
        invalidate();
        if (!on || !current) return;
        label.textContent = index === 0 ? 'v1 基线' : `v${index+1} 比 v${index}`;
        add.textContent = '+ ' + current.added;
        remove.textContent = '− ' + current.removed;
        change.textContent = '~ ' + current.changed;
        const task = new AbortController();
        request = task;
        get('/versions/'+encodeURIComponent(current.run)+'/diff.json','json',task.signal)
            .then(rows => {
                if (task.signal.aborted) return;
                layer = highlight(rows);
                invalidate();
            })
            .catch(error => {
                if (!task.signal.aborted) label.textContent += ' · 载入失败 ' + error.message;
            });
    }
    addEventListener('keydown', event => {
        if (event.key.toLowerCase() !== 'h' || event.repeat) return;
        event.preventDefault();
        on = !on;
        refresh();
    });
    return {
        version(version, nextIndex) {current=version; index=nextIndex; refresh();},
        draw(pose) {layer?.draw(pose);},
        state() {return {enabled:on, outlines:layer?.count || 0};},
    };
}

function liveHistory(onView, focus) {
    const label = document.querySelector('.version');
    let versions = [], current, wanted, pending, error = '';
    let following = true, retryAfter = 0;
    label.hidden = false;
    document.querySelector('.controls').firstChild.data += ' · [ / ] 回看 · L 跟随 · F 定位 · H 差异';

    function display() {
        const index = versions.findIndex(v => v.run === current?.run);
        const text = index < 0
            ? `等待版本 · 最新 v${versions.length}`
            : `当前 v${index + 1} / 最新 v${versions.length} · ${following ? '自动跟随' : '回看'} · ${current.blocks} 方块 · +${current.added} −${current.removed} ~${current.changed}`;
        const message = text + (error ? ' · ' + error : '');
        if (label.textContent !== message) label.textContent = message;
    }

    function select(version) {
        const same = (a, b) => a?.run === b?.run && a?.mesh_sha256 === b?.mesh_sha256;
        if (!version || same(version, wanted) && (pending || performance.now() < retryAfter)) return;
        if (same(version, current)) {
            if (pending) pending.abort();
            pending = null;
            wanted = version;
            error = '';
            return;
        }
        if (pending) pending.abort();
        const task = new AbortController();
        pending = task;
        wanted = version;
        const route = '/versions/' + encodeURIComponent(version.run) + '/mesh.bin';
        get(route, 'arrayBuffer', task.signal).then(payload => {
            if (task.signal.aborted) return;
            onView(payload,version,versions.findIndex(entry=>entry.run===version.run));
            current = version;
            error = '';
        }).catch(failure => {
            if (task.signal.aborted) return;
            error = '版本载入失败，保留当前画面 (' + failure.message + ')';
            retryAfter = performance.now() + 3000;
        }).finally(() => {
            if (pending === task) {
                pending = null;
                display();
            }
        });
    }

    async function poll() {
        try {
            const incoming = (await get('/history', 'json')).versions;
            if (!Array.isArray(incoming)) throw new Error('版本索引格式错误');
            versions = incoming;
            select(following ? versions.at(-1) : wanted);
            display();
        } catch (failure) {
            error = '暂时读不到版本索引，保留当前画面';
            display();
        } finally {
            setTimeout(poll, 500);
        }
    }

    addEventListener('keydown', event => {
        const key = event.key.toLowerCase();
        if (event.repeat || !['[',']','l','f'].includes(key)) return;
        event.preventDefault();
        if (key === 'f') {
            if (Array.isArray(current?.focus)) focus(current.focus);
            return;
        }
        if (key === 'l') {
            following = true;
            retryAfter = 0;
            select(versions.at(-1));
        } else {
            following = false;
            const index = Math.max(0, versions.findIndex(v => v.run === (wanted || current)?.run));
            const next = Math.min(versions.length - 1, Math.max(0, index + (key === '[' ? -1 : 1)));
            retryAfter = 0;
            select(versions[next]);
        }
        display();
    });
    poll();
    return () => ({current:current?.run, count:versions.length, following, error});
}

async function start() {
    if (!gl) throw new Error('当前浏览器无法启动 WebGL2');
    const meta = await get('/meta', 'json');
    let renderer = meta.live ? null : upload(await get('/mesh.bin', 'arrayBuffer'));
    let versionsState, diff;
    const pose = bookmark(meta.pose);
    const shortcuts = meta.shortcuts || {};
    if (Object.keys(shortcuts).length) {
        document.querySelector('.controls').firstChild.data += ' · ' + (meta.shortcutLabel || '1–5 观测站机位');
    }
    const [walkSpeed, fastSpeed] = meta.speeds || [4, 14];
    let queued = false, previous = 0;
    function invalidate() {
        if (!queued) {
            queued = true;
            requestAnimationFrame(tick);
        }
    }
    function tick(now) {
        queued = false;
        const dt = previous ? Math.min(.05, (now - previous) / 1000) : 0;
        pose[3] = wrap(pose[3] + signed('ArrowRight','ArrowLeft') * 100 * dt);
        pose[4] = clampPitch(pose[4] + signed('ArrowUp','ArrowDown') * 100 * dt);
        const yaw = pose[3] * radians;
        const pitch = pose[4] * radians;
        const distance = dt * (keys.has('ShiftLeft') || keys.has('ShiftRight') ? fastSpeed : walkSpeed);
        const forward = signed('KeyW','KeyS') * distance;
        const strafe = signed('KeyD','KeyA') * distance;
        pose[0] += Math.sin(yaw) * Math.cos(pitch) * forward + Math.cos(yaw) * strafe;
        pose[1] += Math.sin(pitch) * forward + signed('KeyE','KeyQ') * distance;
        pose[2] += -Math.cos(yaw) * Math.cos(pitch) * forward + Math.sin(yaw) * strafe;
        renderer?.draw(pose);
        diff?.draw(pose);
        hudText.data = '相机坐标 ' + pose.map((v, i) =>
            ['X','Y','Z','yaw','pitch','FOV'][i] + ' ' + v.toFixed(i < 3 ? 2 : 1)).join('  ');
        if (diagnostics && frameLog.length < 12000) frameLog.push(now);
        previous = now;
        if ([...keys].some(key => !key.startsWith('Shift'))) invalidate();
        else previous = 0;
    }
    addEventListener('keydown', event => {
        const preset = shortcuts[event.key];
        if (Array.isArray(preset) && !event.repeat) {
            event.preventDefault();
            pose.splice(0, pose.length, ...preset);
            invalidate();
        }
        if (movementKeys.has(event.code)) {
            event.preventDefault();
            keys.add(event.code);
            invalidate();
        }
    });
    addEventListener('keyup', event => keys.delete(event.code));
    addEventListener('blur', () => keys.clear());
    addEventListener('resize', invalidate);
    viewContextEvents();
    canvas.addEventListener('wheel', event => {
        if (event.ctrlKey || event.metaKey) return;
        event.preventDefault();
        pose[5] = Math.max(15, Math.min(130, pose[5] + event.deltaY * .05));
        invalidate();
    }, { passive: false });
    canvas.addEventListener('click', () => {
        canvas.focus();
        canvas.requestPointerLock?.()?.catch?.(() => {});
    });
    addEventListener('mousemove', event => {
        if (document.pointerLockElement === canvas) {
            pose[3] = wrap(pose[3] + event.movementX * .16);
            pose[4] = clampPitch(pose[4] - event.movementY * .16);
            invalidate();
        }
    });
    if (meta.live) {
        diff = differences(invalidate);
        versionsState = liveHistory((payload,version,index) => {
            const replacement = upload(payload);
            renderer?.dispose();
            renderer = replacement;
            diff.version(version,index);
            status.hidden = true;
            invalidate();
        }, ([x,y,z]) => {
            const pitch = Math.atan2(-4, Math.hypot(7,8)) / radians;
            const yaw = wrap(Math.atan2(-7,8) / radians);
            pose.splice(0, pose.length, x+7, y+4, z+8, yaw, pitch, pose[5]);
            invalidate();
        });
    } else {
        status.hidden = true;
    }
    if (diagnostics) {
        const info = gl.getExtension('WEBGL_debug_renderer_info');
        window.observerMetrics = () => ({
            pose: Array.from(pose), frames: frameLog.slice(),
            width: canvas.width, height: canvas.height,
            renderer: gl.getParameter(info ? info.UNMASKED_RENDERER_WEBGL : gl.RENDERER),
            vendor: gl.getParameter(info ? info.UNMASKED_VENDOR_WEBGL : gl.VENDOR),
            visible: document.visibilityState,
            versions: versionsState?.(),
            difference: diff?.state(),
        });
    }
    invalidate();
}

function viewContextEvents() {
    canvas.addEventListener('webglcontextlost', () => {
        status.hidden = false;
        status.textContent = '图形设备已断开，请刷新以重新加载场景';
    });
}

start().catch(error => {
    status.hidden = false;
    status.textContent = error.message;
});
