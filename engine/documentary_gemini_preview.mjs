import {agena, gemini, horizon, label, sideWindow, smooth} from './documentary_gemini_opening.mjs';
import {paintCaption} from './landscape_captions.mjs';

function exterior(ctx, mode, p, labels) {
    const separating = mode.startsWith('separate');
    const agenaX = separating ? 1035 + 515 * p : mode === 'approach' ? 1490 - 455 * p : 1035;
    horizon(ctx, 960, 746 + 40 * p, -.14);
    gemini(ctx, 730, 472, separating ? .36 * p : 0);
    agena(ctx, agenaX, 472 - (separating ? 85 * p : 0), 1);
    if (mode === 'separate_labeled') {
        label(ctx, labels[0], 515, 300, 35);
        label(ctx, labels[1], Math.min(agenaX - 135, 1360), 237 - 48 * p, 35, '#a5d9da');
    }
}

function evidence(ctx, mode, p) {
    if (mode === 'radio_gap') {
        horizon(ctx, 960, 686, 0);
        const craftX = 680 + 541 * p;
        const signal = 1 - smooth((p - .25) / .4);
        ctx.save();
        ctx.globalAlpha = signal;
        ctx.setLineDash([12, 12]);
        ctx.beginPath();
        ctx.moveTo(460, 708);
        ctx.lineTo(craftX, 395);
        ctx.strokeStyle = '#a5d9da';
        ctx.lineWidth = 4;
        ctx.stroke();
        ctx.restore();
        gemini(ctx, craftX, 397, 0);
        label(ctx, 'TRACKING NETWORK  /  SCHEMATIC', 190, 777, 35);
        if (p >= .65) label(ctx, 'OUT OF RADIO RANGE', 725, 230, 41, '#fac77b');
        return;
    }
    if (mode === 'water') {
        horizon(ctx, 960, 577, 0);
        gemini(ctx, 960, 622 + 3 * Math.sin(p * Math.PI * 3), -.7);
        return;
    }
    if (mode === 'recovery_map') {
        ctx.fillStyle = '#183843';
        ctx.fillRect(132, 260, 1656, 509);
        ctx.strokeStyle = '#90c8c7';
        ctx.lineWidth = 5;
        ctx.beginPath();
        ctx.moveTo(420, 592);
        ctx.quadraticCurveTo(930, 360, 1450, 590);
        ctx.stroke();
        ctx.fillStyle = '#fac77b';
        ctx.beginPath();
        ctx.arc(420 + 1030 * p, 592 - 432 * p * (1 - p), 12, 0, Math.PI * 2);
        ctx.fill();
        label(ctx, 'WESTERN PACIFIC  /  SCHEMATIC', 186, 331, 42);
        label(ctx, 'RECOVERY AREA', 1290, 653, 33);
        return;
    }
    gemini(ctx, 960, 465, 0);
    const rows = mode === 'systems'
        ? [['MANEUVERING SYSTEM', 'Ordinary control in orbit'], ['REENTRY CONTROL', 'Independent reserve system']]
        : [['REENTRY RESERVE', 'Used during roll recovery'], ['EARLY RETURN', 'Spacewalk and repeat dockings canceled']];
    for (const [index, [title, detail]] of rows.entries()) {
        const x = index ? 1150 : 146;
        ctx.fillStyle = '#172936';
        ctx.fillRect(x, 583, 635, 162);
        label(ctx, title, x + 24, 646, 37, index ? '#fac77b' : '#a5d9da');
        label(ctx, detail, x + 24, 707, 29);
    }
}

function cabin(ctx, canvas, stage, shot, frame, fps, draw) {
    draw(frame / fps);
    const edge = ctx.createRadialGradient(960, 507, 290, 960, 507, 1120);
    edge.addColorStop(0, '#07132108');
    edge.addColorStop(1, '#071321dc');
    ctx.fillStyle = edge;
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    const p = smooth((frame - shot.start_frame) / (shot.end_frame - shot.start_frame - 1));
    let angle = 0;
    switch (stage.mode) {
        case 'opening':
        case 'correct':
            angle = .33 * (1 - smooth((frame - stage.contact) / 12));
            if (stage.mode === 'opening') angle += .26 * smooth((frame - Math.max(stage.contact + 32, shot.hit * fps)) / 30);
            break;
        case 'drift': angle = .38 * p; break;
        case 'roll': angle = .2 + .92 * p; break;
        case 'stabilize': angle = .83 * (1 - smooth((frame - stage.contact) / 72)); break;
    }
    sideWindow(ctx, stage.leftWindow ? 128 : 1250, angle);
    if (stage.mode === 'trend') {
        ctx.fillStyle = '#112228';
        ctx.fillRect(1250, 620, 528, 226);
        label(ctx, 'ILLUSTRATIVE ROLL TREND', 1280, 668, 26);
        ctx.beginPath();
        ctx.moveTo(1280, 795);
        ctx.lineTo(1450, 795);
        ctx.quadraticCurveTo(1620, 795, 1745, 795 - 105 * p);
        ctx.strokeStyle = '#fac77b';
        ctx.lineWidth = 5;
        ctx.stroke();
    }
}

export function installTreatment(canvas, data, paintExplanation) {
    const ctx = canvas.getContext('2d');
    const draw = window.render;
    window.render = time => {
        const frame = Math.max(0, Math.min(data.duration_frames - 1, Math.round(time * data.fps)));
        const shot = data.shots.find(s => frame >= s.start_frame && frame < s.end_frame);
        const stage = data.geminiVisuals[shot.id];
        const p = smooth((frame - shot.start_frame) / (shot.end_frame - shot.start_frame - 1));
        ctx.save();
        ctx.fillStyle = '#0b1421';
        ctx.fillRect(0, 0, canvas.width, canvas.height);
        if (!paintExplanation?.(ctx, shot, frame)) {
            if (stage.kind === 'cabin') cabin(ctx, canvas, stage, shot, frame, data.fps, draw);
            else if (stage.kind === 'exterior') exterior(ctx, stage.mode, p, data.craftLabels);
            else evidence(ctx, stage.mode, p);
        }
        label(ctx, stage.kind === 'evidence' ? 'GEMINI VIII  /  ILLUSTRATION' : 'GEMINI VIII  /  STYLIZED REENACTMENT',
            104, 82, 26, '#f3e1b9');
        const cue = data.geminiCues.find(c => frame >= c.start_frame && frame < c.end_frame);
        if (cue) paintCaption(ctx, cue, frame, canvas.width);
        ctx.restore();
    };
}
