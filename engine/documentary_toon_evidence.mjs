import {ease, label, line, shape, vignette} from './documentary_centralia_proof.mjs';
import {stepProgress} from './documentary_explanation.mjs';
import {box, oval} from './documentary_field_art.mjs';
import {paintCaption} from './landscape_captions.mjs';

const W = 1920, H = 1080;

function paper(ctx, x, y, w, h, words, color) {
    box(ctx, '#1e1c2980', x + 7, y + 9, w, h);
    box(ctx, color, x, y, w, h);
    label(ctx, words, x + 16, y + 42, Math.min(27, (w - 29) / (words.length * .58)), '#3c3646');
    for (let i = 0; y + 60 + i * 17 < y + h - 12; i++) {
        box(ctx, '#51435960', x + 17, y + 60 + i * 17, w - 48 - i * 29 % 40, 3);
    }
}

function camera(ctx, x, y) {
    box(ctx, '#181a27b0', x + 3, y + 13, 213, 131);
    box(ctx, '#252a38', x, y, 213, 125);
    box(ctx, '#626b7d', x, y, 213, 36);
    box(ctx, '#3c4154', x + 39, y - 19, 50, 22);
    box(ctx, '#171e2b', x + 16, y + 13, 34, 14);
    box(ctx, '#929bad', x + 170, y + 13, 28, 14);
    oval(ctx, '#171e2a', x + 117, y + 72, 65, 61);
    oval(ctx, '#8597a8', x + 117, y + 72, 55, 51);
    oval(ctx, '#304257', x + 117, y + 72, 43, 41);
    oval(ctx, '#171f30', x + 117, y + 72, 28, 25);
    oval(ctx, '#aad9de91', x + 103, y + 58, 14, 8);
    for (let i = 1; i < 11; i++) box(ctx, '#59617458', x + 17, y + 39 + 7 * i, 31, 2);
}

function ring(ctx, x, y) {
    oval(ctx, '#34252eb0', x + 3, y + 10, 44, 25);
    ctx.strokeStyle = '#b99c72';
    ctx.lineWidth = 11;
    ctx.beginPath();
    ctx.ellipse(x, y, 36, 25, -.36, 0, Math.PI * 2);
    ctx.stroke();
    oval(ctx, '#d9ba86', x + 15, y - 14, 25, 18);
    oval(ctx, '#716080', x + 16, y - 16, 18, 12);
    oval(ctx, '#d6b6ab75', x + 12, y - 19, 8, 4);
}

function paintDesk(ctx, style) {
    const lamp = ctx.createRadialGradient(1000, 410, 45, 1000, 410, 860);
    lamp.addColorStop(0, style === 'receipt' ? '#918276' : '#a17d68');
    lamp.addColorStop(.64, '#4e414d');
    lamp.addColorStop(1, '#202939');
    box(ctx, lamp, 0, 0, W, H);
    for (let i = 0; i < 22; i++) {
        const y = i * 51 - 20;
        line(ctx, [[0, y + 44], [750, y + 20], [W, y]], '#ccaf9a28', 3);
        line(ctx, [[0, y + 50], [750, y + 28], [W, y + 7]], '#1f1f2a64', 4);
    }
    for (let i = 0; i < 105; i++) {
        const x = i * 107.31 % W, y = i * 151.72 % H;
        box(ctx, '#f1bc8b1f', x, y, 12 + i % 45, 2);
    }
    oval(ctx, '#29233489', 1172, 315, 85, 24);
    oval(ctx, '#62595d', 1165, 305, 73, 19);
    line(ctx, [[1162, 301], [1162, 196], [1123, 162]], '#292a37', 11);
    shape(ctx, [[1075, 157], [1169, 157], [1205, 210], [1041, 210]], '#3f5250');
    box(ctx, '#ffd69b', 1041, 211, 164, 7);
}

function arrange(ctx, {object, subject, detail}, progress) {
    const [first, second, result] = progress;
    ctx.save();
    ctx.translate(957, 535);
    if (object === 'camera') {
        if (first) camera(ctx, -233 + first * 56, -61);
        if (second) paper(ctx, 61, -3 - 78 * second, 187, 212, detail, '#e6c69f');
        if (result) paper(ctx, -187, 114 - 34 * result, 327, 98, subject, '#dcc29d');
    } else if (object === 'receipt') {
        if (first) paper(ctx, -188 - 63 * (1 - first), -88, 202, 221, 'PHARMACY RECEIPT', '#e6d0aa');
        if (second) ring(ctx, 169 + 66 * (1 - second), -16);
        if (result) {
            paper(ctx, -191, 141 - 32 * result, 218, 83, subject, '#dbc4a5');
            paper(ctx, 55, 141 - 32 * result, 199, 83, detail, '#dbc4a5');
        }
    } else {
        if (first) {
            box(ctx, '#493b4c9f', -244, -91, 366, 246);
            paper(ctx, -251, -103, 337, 239, subject, '#e6cdab');
            line(ctx, [[-245, -92], [-245, 141]], '#65556a', 8);
        }
        if (second) paper(ctx, 78 + 86 * (1 - second), -31, 168, 99, 'RETURN', '#e7c89c');
        if (result) paper(ctx, 67 + 32 * (1 - result), 85, 178, 99, 'ONE WAY', '#d6b598');
    }
    ctx.restore();
}

export function installTreatment(canvas, data) {
    const ctx = canvas.getContext('2d'), shot = data.shots[0], {toon} = data.rebuild;
    const portrait = canvas.height > canvas.width;
    const base = document.createElement('canvas');
    base.width = W;
    base.height = H;
    paintDesk(base.getContext('2d'), toon.object);
    window.render = time => {
        const at = Math.max(shot.start_frame, Math.min(shot.end_frame - 1, Math.round(time * data.fps)));
        const {reveal, action, result} = data.explanation;
        const progress = [reveal, action, result].map(frame => ease(stepProgress(at, frame - 1, frame + 12)));
        const scale = Math.max(canvas.width / W, canvas.height / H) * (portrait ? 1 : 1.25);
        ctx.save();
        ctx.translate(canvas.width / 2 - 955 * scale, canvas.height / 2 - 521 * scale);
        ctx.scale(scale, scale);
        ctx.drawImage(base, 0, 0);
        arrange(ctx, toon, progress);
        ctx.restore();
        vignette(ctx, canvas);
        label(ctx, 'ILLUSTRATIVE RECONSTRUCTION', portrait ? 58 : 98, portrait ? 110 : 72, 29);
        const cue = data.hostCues.find(c => at >= c.start_frame && at < c.end_frame);
        if (cue && portrait) paintCaption(ctx, cue, at, canvas.width, {maxWidth: 865, baseline: 1661});
        else if (cue) paintCaption(ctx, cue, at, canvas.width);
    };
}
