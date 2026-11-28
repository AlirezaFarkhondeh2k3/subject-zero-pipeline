import {installTreatment as installPreview} from './documentary_gemini_preview.mjs';
import {horizon, label} from './documentary_gemini_opening.mjs';
import {stepProgress} from './documentary_explanation.mjs';

function circle(ctx, x, y, radius, color) {
    ctx.fillStyle = color;
    ctx.beginPath();
    ctx.arc(x, y, radius, 0, Math.PI * 2);
    ctx.fill();
}

function stroke(ctx, points, color, width) {
    ctx.beginPath();
    ctx.moveTo(...points[0]);
    for (const point of points.slice(1)) ctx.lineTo(...point);
    ctx.strokeStyle = color;
    ctx.lineWidth = width;
    ctx.stroke();
}

function thrust(ctx, frame, marks) {
    const identified = frame >= marks.reveal;
    const firing = frame >= marks.action;
    const rotation = .84 * stepProgress(frame, marks.action, marks.result) ** 2
        + .4 * stepProgress(frame, marks.result, marks.exit);
    horizon(ctx, 960, 688, 0);
    stroke(ctx, [[960, 280], [960, 350]], '#a1bac3', 5);
    label(ctx, 'SCHEMATIC END VIEW', 109, 169, 36, '#a5d9da');
    label(ctx, 'Fixed horizon reference', 106, 750, 34);
    if (identified) {
        label(ctx, 'Thruster 8', 119, 361, 50, '#f3d294');
        if (!firing) stroke(ctx, [[392, 345], [630, 345], [926, 374]], '#d8b476', 4);
    }
    if (firing) label(ctx, 'Exhaust stays on', 119, 421, 38, '#f3d294');
    if (frame >= marks.result) label(ctx, 'Capsule keeps turning', 1275, 457, 41);

    ctx.save();
    ctx.translate(960, 522);
    ctx.rotate(rotation);
    circle(ctx, 0, 0, 166, '#a9b7b0');
    circle(ctx, 0, 0, 156, '#4e626b');
    circle(ctx, 0, 0, 124, '#263b46');
    circle(ctx, 0, 0, 90, '#536976');
    stroke(ctx, [[0, -132], [0, -78]], '#ece1c1', 15);
    stroke(ctx, [[-96, 59], [96, 59]], '#738f95', 8);
    if (identified) circle(ctx, 0, -148, 17, '#e3b976');
    if (firing) {
        stroke(ctx, [[-16, -148], [-130, -148]], '#ffd69b', 12);
        stroke(ctx, [[-103, -170], [-133, -148], [-103, -126]], '#ffd69b', 10);
    }
    ctx.restore();
}

export function installTreatment(canvas, data) {
    const marks = data.explanation;
    installPreview(canvas, data, (ctx, shot, frame) => {
        if (shot.id !== marks.shot) return false;
        thrust(ctx, frame, marks);
        return true;
    });
}
