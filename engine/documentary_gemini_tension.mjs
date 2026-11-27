import {agena, gemini, horizon, label, sideWindow, smooth} from './documentary_gemini_opening.mjs';
import {paintCaption} from './landscape_captions.mjs';

function exterior(ctx, shot, frame, fps) {
    const docking = shot.id === 'dock';
    const p = docking
        ? smooth((frame - shot.action * fps) / Math.max(1, (shot.hit - shot.action) * fps))
        : smooth((frame - shot.start_frame) / (shot.end_frame - shot.start_frame - 1));
    const distance = docking ? 327 - 51 * p : 515 - 188 * p;
    ctx.fillStyle = '#0b1421';
    ctx.fillRect(0, 0, 1920, 1080);
    horizon(ctx, 960, 706 + 15 * p, -.15);
    ctx.save();
    const scale = docking ? 2.0 : 1.34;
    ctx.translate(docking ? 585 : 533, 487);
    ctx.scale(scale, scale);
    gemini(ctx, 0, 0, 0);
    agena(ctx, distance, 0, 1);
    ctx.restore();
}

export function rollAt(shot, frame, fps, contact) {
    const start = shot.action * fps;
    if (shot.id === 'quiet') return 0;
    if (shot.id === 'drift') return .33 * smooth((frame - start) / (shot.end_frame - 1 - start));
    if (shot.id === 'correct') return .33 * (1 - smooth((frame - contact) / 12));
    return .42 * smooth((frame - start) / 78);
}

function rollTrend(ctx, amount) {
    ctx.fillStyle = '#112228';
    ctx.fillRect(1250, 614, 528, 236);
    label(ctx, 'ILLUSTRATIVE ROLL TREND', 1278, 658, 26, '#daeee8');
    ctx.beginPath();
    ctx.moveTo(1278, 796);
    ctx.lineTo(1745, 796);
    ctx.lineWidth = 2;
    ctx.strokeStyle = '#557075';
    ctx.stroke();
    ctx.beginPath();
    ctx.moveTo(1278, 786);
    ctx.lineTo(1457, 786);
    for (let x = 1; x <= 30; x++) {
        const p = x / 30;
        ctx.lineTo(1457 + p * 288, 786 - 224 * amount * p ** 1.65);
    }
    ctx.lineWidth = 6;
    ctx.strokeStyle = '#fac77b';
    ctx.stroke();
}

export function installTreatment(canvas, data) {
    const ctx = canvas.getContext('2d');
    const drawScene = window.render;
    window.render = time => {
        const frame = Math.max(0, Math.min(data.duration_frames - 1, Math.round(time * data.fps)));
        const shot = data.shots.find(s => frame >= s.start_frame && frame < s.end_frame);
        ctx.save();
        if (shot.id === 'approach' || shot.id === 'dock') {
            exterior(ctx, shot, frame, data.fps);
        } else {
            drawScene(frame / data.fps);
            const edge = ctx.createRadialGradient(960, 507, 290, 960, 507, 1120);
            edge.addColorStop(0, '#07132108');
            edge.addColorStop(1, '#071321dc');
            ctx.fillStyle = edge;
            ctx.fillRect(0, 0, 1920, 1080);
            const angle = rollAt(shot, frame, data.fps, data.contactFrame);
            const scott = shot.id === 'quiet' || shot.id === 'drift';
            sideWindow(ctx, scott ? 128 : 1250, angle);
            if (shot.id === 'return' && frame >= Math.ceil(shot.hit * data.fps)) rollTrend(ctx, angle);
        }
        label(ctx, 'GEMINI VIII  /  STYLIZED REENACTMENT', 104, 82, 26, '#f3e1b9');
        const cue = data.tensionCues.find(c => frame >= c.start_frame && frame < c.end_frame);
        if (cue) paintCaption(ctx, cue, frame, canvas.width);
        ctx.restore();
    };
}
