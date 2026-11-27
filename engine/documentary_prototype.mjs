// Original documentary graphics. Flight diagrams and telemetry are illustrative.
const ink = '#e9eee9';
const blue = '#79b5c7';
const amber = '#fac77b';
const muted = '#a2b1ba';
const dark = '#0e1823';
const mix = (a, b, t) => a + (b - a) * t;
const clamp = (x) => Math.min(1, Math.max(0, x));

function text(ctx, words, x, y, size, color = ink, mono = false) {
    ctx.fillStyle = color;
    ctx.font = `bold ${size}px ${mono ? 'monospace' : 'Arial'}`;
    ctx.fillText(words, x, y, 1696);
}

function rect(ctx, x, y, w, h, color) {
    ctx.fillStyle = color;
    ctx.fillRect(x, y, w, h);
}

function line(ctx, points, color, width = 4) {
    ctx.strokeStyle = color;
    ctx.lineWidth = width;
    ctx.beginPath();
    ctx.moveTo(...points[0]);
    for (const point of points.slice(1)) ctx.lineTo(...point);
    ctx.stroke();
}

function dot(ctx, x, y, radius, color) {
    ctx.fillStyle = color;
    ctx.beginPath();
    ctx.arc(x, y, radius, 0, 2 * Math.PI);
    ctx.fill();
}

function grid(ctx) {
    for (let x = 112; x <= 1810; x += 106) line(ctx, [[x, 250], [x, 865]], '#213242', 2);
    for (let y = 250; y <= 865; y += 68) line(ctx, [[112, y], [1808, y]], '#213242', 2);
}

function rocket(ctx, v, p, active, study) {
    const y = mix(685, 345, p);
    const guide = [[580, 843], [580, 300]];
    line(ctx, guide, '#355469', 5);
    if (study) {
        for (let x = 300; x < 900; x += 80) {
            line(ctx, [[x, 825], [x + 90, 345]], '#39505d', 3);
        }
    }
    ctx.fillStyle = ink;
    ctx.beginPath();
    ctx.moveTo(547, y + 110);
    ctx.lineTo(547, y);
    ctx.lineTo(580, y - 73);
    ctx.lineTo(613, y);
    ctx.lineTo(613, y + 110);
    ctx.closePath();
    ctx.fill();
    rect(ctx, 547, y + 30, 66, 28, '#253643');
    line(ctx, [[560, y + 113], [580, Math.min(865, y + 230)], [600, y + 113]], amber, 9);
    if (active) {
        line(ctx, [[332, y - 81], [447, y - 19], [411, y + 11], [543, y + 73]], blue, 6);
        if (!study) line(ctx, [[798, y - 45], [713, y + 17], [749, y + 43], [614, y + 86]], amber, 5);
    }
    text(ctx, v.before, 970, 476, 55, blue);
    if (active) text(ctx, v.after, 970, 574, 55, amber);
}

function clock(ctx, v, p, active) {
    line(ctx, [[200, 673], [1720, 673]], '#7892a0', 6);
    for (let i = 0; i <= 12; i++) {
        const x = 200 + i * 126.5;
        line(ctx, [[x, 651], [x, 696]], '#7892a0', 4);
    }
    const stop = v.before.includes('52.0') ? 1517 : 1125;
    const x = mix(200, stop, clamp(p * 1.4));
    line(ctx, [[x, 594], [x, 697]], amber, 7);
    text(ctx, v.before, 190, 484, 109, ink, true);
    if (active) text(ctx, v.after, 193, 799, 52, amber);
}

function cards(ctx, v, p, active, path) {
    for (const x of [128, 1040]) {
        rect(ctx, x, 362, 752, 350, '#1b2b38');
        rect(ctx, x, 362, 752, 8, x === 128 ? blue : amber);
    }
    text(ctx, path ? 'INPUT' : 'OBSERVATION', 173, 446, 37, blue, true);
    text(ctx, v.before, 173, 579, 45);
    text(ctx, path ? 'OUTPUT' : 'CONSEQUENCE', 1085, 446, 37, amber, true);
    if (active) text(ctx, v.after, 1085, 579, 42);
    if (path) {
        line(ctx, [[878, 536], [1038, 536]], muted, 5);
        dot(ctx, mix(878, 1038, (p * 3) % 1), 536, 15, blue);
    } else if (active) {
        line(ctx, [[185, 773], [mix(185, 1740, p), 773]], amber, 6);
    }
}

function orbit(ctx, v, p, active) {
    dot(ctx, 466, 532, 129, '#305d77');
    dot(ctx, 1450, 532, 72, '#56636d');
    ctx.strokeStyle = blue;
    ctx.lineWidth = 5;
    ctx.beginPath();
    ctx.moveTo(466, 720);
    ctx.bezierCurveTo(710, 180, 1190, 190, 1450, 456);
    ctx.stroke();
    const x = mix(550, 1450, p);
    dot(ctx, x, mix(700, 456, p) - 230 * Math.sin(Math.PI * p), 16, amber);
    text(ctx, v.before, 238, 828, 54, blue);
    if (active) text(ctx, v.after, 1130, 828, 54, amber);
}

function telemetry(ctx, v, t, active, restored) {
    rect(ctx, 128, 270, 1664, 548, '#172824');
    for (let y = 296; y < 807; y += 9) rect(ctx, 143, y, 1632, 2, '#223a33');
    const points = Array.from({length: 60}, (_, i) => {
        const carrier = Math.sin(i * .22 - t * 2);
        const noise = Math.sin(i * 7.1 + t * 1.7) * Math.sin(i * 4.1);
        return [176 + i * 25.3, 533 + (active && restored ? carrier * 28 : carrier * 37 + noise * 98)];
    });
    line(ctx, points, active && !restored ? amber : '#99cfaf', 6);
    text(ctx, active ? v.after : v.before, 178, 749, 52, '#9bd3af', true);
}

export function installTreatment(canvas, data) {
    const ctx = canvas.getContext('2d');
    const base = window.render;
    window.render = time => {
        const frame = Math.max(0, Math.min(data.duration_frames - 1, Math.round(time * data.fps)));
        const shot = data.shots.find(s => frame >= s.start_frame && frame < s.end_frame);
        const v = data.documentaryVisuals[shot.id];
        const p = clamp((frame - shot.start_frame) / Math.max(1, shot.end_frame - shot.start_frame - 1));
        const t = frame / data.fps;
        const active = t >= shot.action;
        ctx.save();
        if (v.kind === 'toon') {
            base(t);
            rect(ctx, 0, 0, canvas.width, 202, '#0e1823ee');
            rect(ctx, 0, 940, canvas.width, 140, '#0e1823ee');
        } else {
            rect(ctx, 0, 0, canvas.width, canvas.height, dark);
            if (v.kind !== 'crt') grid(ctx);
            if (v.kind === 'rocket') rocket(ctx, v, p, active, shot.id === 'plume');
            else if (v.kind === 'clock') clock(ctx, v, p, active);
            else if (v.kind === 'split' || v.kind === 'path') cards(ctx, v, p, active, v.kind === 'path');
            else if (v.kind === 'orbit') orbit(ctx, v, p, active);
            else if (v.kind === 'crt') telemetry(ctx, v, t, active, shot.id === 'return');
        }
        text(ctx, v.label, 112, 90, 34, muted, true);
        text(ctx, v.heading, 112, 166, 60);
        line(ctx, [[112, 919], [1808, 919]], '#4b6574', 3);
        text(ctx, 'SUBJECT ZERO  /  APOLLO 12', 112, 999, 37, blue, true);
        ctx.restore();
    };
}
