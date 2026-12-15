const canvas = document.querySelector('canvas');
const hud = document.querySelector('output');
const status = document.querySelector('.status');
const hudText = hud.firstChild;
const radians = Math.PI / 180;
const diagnostics = new URLSearchParams(location.search).has('metrics');
const frameLog = [];
const gl = canvas.getContext('webgl2', { alpha: true, antialias: true, powerPreference: 'high-performance' });

const vertexSource = `#version 300 es
layout(location=0) in vec3 position;
layout(location=1) in vec3 normal;
layout(location=2) in vec2 uv;
layout(location=3) in vec3 tint;
uniform vec3 eye, rightAxis, upAxis, forwardAxis;
uniform vec2 projection;
out vec2 texCoord;
out vec3 vertexTint;
out vec3 surfaceNormal;
void main() {
    vec3 delta = position - eye;
    float z = dot(delta, forwardAxis);
    gl_Position = vec4(projection.x * dot(delta, rightAxis),
                       projection.y * dot(delta, upAxis),
                       z - 0.1, z);
    texCoord = uv;
    vertexTint = tint;
    surfaceNormal = normal;
}
`;

const fragmentSource = `#version 300 es
precision highp float;
uniform sampler2D atlas;
uniform bool alphaPass;
in vec2 texCoord;
in vec3 vertexTint;
in vec3 surfaceNormal;
out vec4 color;
void main() {
    vec4 texel = texture(atlas, texCoord);
    if (texel.a < 0.094 || (texel.a < 0.996) != alphaPass) discard;
    const vec3 sun = vec3(-0.355, 0.743, 0.567);
    float sunlit = 0.56 * max(dot(surfaceNormal, sun), 0.0);
    float sky = 0.64 + 0.15 * surfaceNormal.y + 0.035 * surfaceNormal.z;
    vec3 light = sky * vec3(0.96, 1.01, 1.11) + sunlit * vec3(1.12, 1.015, 0.86);
    color = vec4(texel.rgb * light * pow(max(vertexTint, vec3(0.0)), vec3(0.68)), texel.a);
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

function upload(payload) {
    const [vertices, triangles, atlasWidth, atlasHeight] = new Uint32Array(payload, 0, 6);
    const vertexSize = vertices * 44;
    const indexSize = triangles * 12;
    if (payload.byteLength !== 24 + vertexSize + indexSize + atlasWidth * atlasHeight * 4) {
        throw new Error('场景网格长度错误');
    }
    const maxAtlas = gl.getParameter(gl.MAX_TEXTURE_SIZE);
    if (atlasWidth > maxAtlas || atlasHeight > maxAtlas) {
        throw new Error('纹理图集超出当前 GPU 限制');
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
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(payload, 24, vertexSize / 4), gl.STATIC_DRAW);
    for (const [location, count, offset] of [[0, 3, 0], [1, 3, 12], [2, 2, 24], [3, 3, 32]]) {
        gl.enableVertexAttribArray(location);
        gl.vertexAttribPointer(location, count, gl.FLOAT, false, 44, offset);
    }
    const indexBuffer = gl.createBuffer();
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, indexBuffer);
    gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, new Uint32Array(payload, 24 + vertexSize, indexSize / 4), gl.STATIC_DRAW);
    const atlas = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, atlas);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    const texels = new Uint8Array(payload, 24 + vertexSize + indexSize);
    const translucent = texels.some((value, index) => index % 4 === 3 && value >= 24 && value < 254);
    const atlasPixels = texels.length ? texels : new Uint8Array(4);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, atlasWidth || 1, atlasHeight || 1,
                  0, gl.RGBA, gl.UNSIGNED_BYTE, atlasPixels);
    gl.enable(gl.DEPTH_TEST);
    gl.blendFuncSeparate(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA, gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    if (gl.getError() !== gl.NO_ERROR) throw new Error('浏览器无法上传场景网格');
    const uniform = Object.fromEntries(
        ['eye', 'rightAxis', 'upAxis', 'forwardAxis', 'projection', 'alphaPass']
            .map(key => [key, gl.getUniformLocation(program, key)])
    );
    return (pose) => {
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
        gl.drawElements(gl.TRIANGLES, triangles * 3, gl.UNSIGNED_INT, 0);
        if (translucent) {
            gl.depthMask(false);
            gl.enable(gl.BLEND);
            gl.uniform1i(uniform.alphaPass, 1);
            gl.drawElements(gl.TRIANGLES, triangles * 3, gl.UNSIGNED_INT, 0);
            gl.disable(gl.BLEND);
            gl.depthMask(true);
        }
    };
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

async function start() {
    if (!gl) throw new Error('当前浏览器无法启动 WebGL2');
    const [meta, raw] = await Promise.all([
        fetch('/meta').then(response => response.json()),
        fetch('/mesh.bin').then(response => response.arrayBuffer()),
    ]);
    const draw = upload(raw);
    const pose = bookmark(meta.pose);
    const shortcuts = meta.shortcuts || {};
    if (Object.keys(shortcuts).length) {
        document.querySelector('.controls').firstChild.data += ' · 1–5 观测站机位';
    }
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
        const distance = dt * (keys.has('ShiftLeft') || keys.has('ShiftRight') ? 14 : 4);
        const forward = signed('KeyW','KeyS') * distance;
        const strafe = signed('KeyD','KeyA') * distance;
        pose[0] += Math.sin(yaw) * Math.cos(pitch) * forward + Math.cos(yaw) * strafe;
        pose[1] += Math.sin(pitch) * forward + signed('KeyE','KeyQ') * distance;
        pose[2] += -Math.cos(yaw) * Math.cos(pitch) * forward + Math.sin(yaw) * strafe;
        draw(pose);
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
    if (diagnostics) {
        const info = gl.getExtension('WEBGL_debug_renderer_info');
        window.observerMetrics = () => ({
            pose: Array.from(pose), frames: frameLog.slice(),
            width: canvas.width, height: canvas.height,
            renderer: gl.getParameter(info ? info.UNMASKED_RENDERER_WEBGL : gl.RENDERER),
            vendor: gl.getParameter(info ? info.UNMASKED_VENDOR_WEBGL : gl.VENDOR),
            visible: document.visibilityState,
        });
    }
    status.hidden = true;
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
